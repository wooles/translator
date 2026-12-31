# -*- coding: utf-8 -*-
"""
Local Japanese Speech Recognition Engine Module (Speech-to-Text).
Uses optimized faster-whisper (CTranslate2) for direct
transcription of audio dialogue into Japanese (Kanji / Kana), enabling
translation directly from the original voice track without reliance on flawed English subs.
"""

import os
import re
import sys
import wave
import warnings
import logging
import threading
from pathlib import Path
from typing import Optional, Dict, List, Tuple, Any
import numpy as np
from pipeline_logger import report_degradation

os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
warnings.filterwarnings("ignore", category=UserWarning, module="huggingface_hub")
warnings.filterwarnings("ignore", category=FutureWarning)
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

logger = logging.getLogger("whisper_engine")

# Ensure NVIDIA CUDA/cuBLAS/cuDNN runtime DLLs from pip wheels are visible to Windows CTranslate2
if sys.platform == "win32":
    for p in sys.path:
        if "site-packages" in p:
            nvidia_base = os.path.join(p, "nvidia")
            if os.path.exists(nvidia_base):
                for root, dirs, files in os.walk(nvidia_base):
                    if any(f.endswith(".dll") for f in files):
                        try:
                            os.add_dll_directory(root)
                            if root not in os.environ.get("PATH", ""):
                                os.environ["PATH"] = root + ";" + os.environ.get("PATH", "")
                        except Exception:
                            pass

try:
    from faster_whisper import WhisperModel
    FASTER_WHISPER_AVAILABLE = True
except ImportError:
    FASTER_WHISPER_AVAILABLE = False


DEFAULT_JAPANESE_WHISPER_MODEL = "kotoba-tech/kotoba-whisper-v2.0-faster"

MODEL_ALIASES = {
    "kotoba": "kotoba-tech/kotoba-whisper-v2.0-faster",
    "kotoba-v2": "kotoba-tech/kotoba-whisper-v2.0-faster",
    "kotoba-whisper": "kotoba-tech/kotoba-whisper-v2.0-faster",
    "turbo": "large-v3-turbo",
    "large-turbo": "large-v3-turbo",
    "large-v3-turbo": "large-v3-turbo",
    "large-v3": "large-v3",
    "anime": "quantumcookie/anime-whisper-ct2",
}


def _load_pcm16_wav_as_float32(wav_path: str) -> Optional[np.ndarray]:
    """
    Loads a standard 16 kHz, mono, 16-bit PCM WAV directly via stdlib wave + numpy,
    returning float32 normalized by / 32768.0 (bypassing PyAV / av.open).
    Returns None for non-matching formats or read errors so callers can safely fall back.
    """
    if not wav_path or not os.path.exists(wav_path):
        return None
    try:
        with wave.open(wav_path, "rb") as wf:
            if (
                wf.getframerate() != 16000
                or wf.getnchannels() != 1
                or wf.getsampwidth() != 2
                or wf.getcomptype() != "NONE"
            ):
                return None
            raw_bytes = wf.readframes(wf.getnframes())
        if not raw_bytes:
            return np.zeros(0, dtype=np.float32)
        return np.frombuffer(raw_bytes, dtype="<i2").astype(np.float32) / 32768.0
    except Exception:
        return None


_SIGN_WHISPER_STYLE_RE = re.compile(
    r"(?:^|[\s_\-/\(\)\[\]])(?:sign|signs|sign_basic|ep\s*title|eptitle|title|titles|caption|captions|typeset|typesetting|overlay|credits|staff|napis|napisy|szyld|szyldy)(?:$|[\s_\-/\(\)\[\]])",
    re.IGNORECASE,
)


def _is_sign_whisper_event(ev: Any) -> bool:
    """Returns True for on-screen sign, title, caption, or credits events excluded from spoken ASR."""
    if getattr(ev, "is_sign", False):
        return True
    st_clean = re.sub(r"\bsubtitles?\b", "", str(getattr(ev, "style", "") or ""), flags=re.IGNORECASE).strip()
    nm_clean = re.sub(r"\bsubtitles?\b", "", str(getattr(ev, "name", None) or getattr(ev, "actor", None) or ""), flags=re.IGNORECASE).strip()
    if st_clean and _SIGN_WHISPER_STYLE_RE.search(st_clean):
        return True
    if nm_clean and _SIGN_WHISPER_STYLE_RE.search(nm_clean):
        return True
    return False


def _build_whisper_subwindows(
    spoken_events: List[Tuple[int, Any]],
    max_window_ms: int = 28000,
    gap_split_ms: int = 1200,
) -> List[Tuple[int, int, List[Tuple[int, Any]]]]:
    """
    Partitions spoken subtitle events into natural sub-windows of <= max_window_ms,
    splitting at inter-line silence gaps >= gap_split_ms or when adding the next line
    would exceed max_window_ms. Keeps every window safely within a single 30s Whisper
    encoder frame without decoding long inter-scene gaps.
    """
    if not spoken_events:
        return []
    ordered = sorted(spoken_events, key=lambda item: (int(item[1].start), int(item[1].end)))
    windows: List[Tuple[int, int, List[Tuple[int, Any]]]] = []
    cur_events: List[Tuple[int, Any]] = [ordered[0]]
    cur_start = int(ordered[0][1].start)
    cur_end = max(cur_start, int(ordered[0][1].end))

    for item in ordered[1:]:
        ev = item[1]
        ev_start = int(ev.start)
        ev_end = max(ev_start, int(ev.end))
        gap_ms = ev_start - cur_end
        projected_end = max(cur_end, ev_end)
        projected_span = projected_end - cur_start
        if gap_ms >= gap_split_ms or projected_span > max_window_ms:
            windows.append((cur_start, cur_end, cur_events))
            cur_events = [item]
            cur_start = ev_start
            cur_end = ev_end
        else:
            cur_events.append(item)
            cur_end = projected_end

    windows.append((cur_start, cur_end, cur_events))
    return windows


class JapaneseWhisperEngine:
    def __init__(
        self,
        model_size: str = DEFAULT_JAPANESE_WHISPER_MODEL,
        device: str = "auto",
        compute_type: str = "auto",
        download_root: Optional[str] = None
    ):
        """
        Initializes the Japanese Whisper engine.
        Default model: 'kotoba-tech/kotoba-whisper-v2.0-faster' (SOTA for Japanese speech, ReazonSpeech).
        Aliases: 'kotoba', 'turbo', 'large-v3', 'anime'
        device: 'cuda' (GPU), 'cpu' or 'auto'
        """
        clean_key = model_size.lower().strip()
        self.model_size = MODEL_ALIASES.get(clean_key, model_size)
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root or str(Path(__file__).parent / ".models")
        self.model: Optional[Any] = None
        self._is_initialized = False
        self._init_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self.last_error: Optional[str] = None
        self.failed_batches_count: int = 0
        self._error_warning_emitted: bool = False

    @staticmethod
    def is_available() -> bool:
        """Checks if faster-whisper package is available in the environment."""
        return FASTER_WHISPER_AVAILABLE

    def _initialize_model(self):
        """Lazy loading of Whisper model on first invocation (Thread-Safe)."""
        if self._is_initialized:
            return

        with self._init_lock:
            if self._is_initialized:
                return

            if not FASTER_WHISPER_AVAILABLE:
                raise RuntimeError(
                    "Package 'faster-whisper' is not installed! "
                    "To enable local audio transcription, run: pip install faster-whisper"
                )

            # Device selection (GPU CUDA or CPU)
            selected_device = self.device
            selected_compute = self.compute_type

            if selected_device == "auto":
                has_cuda = False
                try:
                    import ctranslate2
                    if ctranslate2.get_cuda_device_count() > 0:
                        has_cuda = True
                except Exception:
                    pass
                if not has_cuda:
                    try:
                        import torch
                        if torch.cuda.is_available():
                            has_cuda = True
                    except Exception:
                        pass

                if has_cuda:
                    selected_device = "cuda"
                    if selected_compute == "auto":
                        selected_compute = "float16"
                else:
                    selected_device = "cpu"
                    if selected_compute == "auto":
                        selected_compute = "int8"

            if selected_compute == "auto":
                selected_compute = "int8" if selected_device == "cpu" else "float16"

            try:
                os.makedirs(self.download_root, exist_ok=True)
                self.model = WhisperModel(
                    self.model_size,
                    device=selected_device,
                    compute_type=selected_compute,
                    download_root=self.download_root
                )
                self._is_initialized = True
                dev_label = f"GPU (CUDA {selected_compute.upper()})" if selected_device == "cuda" else f"CPU ({selected_compute.upper()})"
                print(f"  [Lokalny Silnik Audio Kotoba-Whisper]: Załadowano model {self.model_size} na {dev_label}.")
            except Exception as e:
                # Fallback 1: Try CPU INT8 on GPU driver failure
                if selected_device != "cpu":
                    try:
                        self.model = WhisperModel(
                            self.model_size,
                            device="cpu",
                            compute_type="int8",
                            download_root=self.download_root
                        )
                        self._is_initialized = True
                        print(f"  [Lokalny Silnik Audio Kotoba-Whisper]: Załadowano model {self.model_size} na CPU (INT8 fallback).")
                        return
                    except Exception:
                        pass

                # Fallback 2: If Kotoba model cannot be loaded, fallback to large-v3-turbo on CPU INT8
                if self.model_size != "large-v3-turbo":
                    try:
                        logger.info("[Whisper Engine]: Fallback to standard large-v3-turbo model (CPU INT8)...")
                        self.model = WhisperModel(
                            "large-v3-turbo",
                            device="cpu",
                            compute_type="int8",
                            download_root=self.download_root
                        )
                        self.model_size = "large-v3-turbo"
                        self._is_initialized = True
                        return
                    except Exception:
                        pass

                raise e

    def transcribe_audio_slice(self, wav_path: str) -> str:
        """
        Transcribes a short audio slice (16kHz WAV) to Japanese text.
        Returns clean Japanese string (Kanji/Kana).
        """
        if not wav_path or not os.path.exists(wav_path):
            return ""

        if not FASTER_WHISPER_AVAILABLE:
            return ""

        try:
            self._initialize_model()
            audio_input: Any = _load_pcm16_wav_as_float32(wav_path)
            if audio_input is None:
                audio_input = wav_path
            with self._infer_lock:
                segments, info = self.model.transcribe(
                    audio_input,
                    language="ja",
                    beam_size=1,
                    vad_filter=True,
                    vad_parameters=dict(min_silence_duration_ms=200)
                )
                transcribed_parts = [segment.text.strip() for segment in segments if segment.text.strip()]
            return "".join(transcribed_parts).strip()
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            self.failed_batches_count = int(getattr(self, "failed_batches_count", 0)) + 1
            report_degradation("whisper_engine", type(e).__name__, str(e))
            logger.warning(f"Whisper transcription error for {wav_path}: {e}")
            if not getattr(self, "_error_warning_emitted", False):
                self._error_warning_emitted = True
                print(
                    f"  [Ostrzeżenie Kotoba-Whisper]: Błąd transkrypcji audio "
                    f"({type(e).__name__}: {e}) — fallback bez transkrypcji."
                )
            return ""

    def transcribe_batch_scene(
        self,
        scene_wav_path: str,
        batch_start_ms: int,
        events: List[Tuple[int, Any]],
        initial_prompt: Optional[str] = None
    ) -> Dict[int, str]:
        """
        Transcribes entire batch scene audio (30-60s) in a SINGLE PASS.
        Returns dictionary {batch_id: transcribed_jp_text}.
        Runs 20x-50x faster!
        """
        if not scene_wav_path or not os.path.exists(scene_wav_path) or not FASTER_WHISPER_AVAILABLE:
            return {}

        try:
            self._initialize_model()
            is_distil_or_kotoba = any(k in str(self.model_size).lower() for k in ("kotoba", "distil"))
            use_word_ts = (os.getenv("WHISPER_WORD_TIMESTAMPS", "0") == "1") if is_distil_or_kotoba else (os.getenv("WHISPER_WORD_TIMESTAMPS", "1") == "1")
            transcribe_kwargs = {
                "language": "ja",
                "beam_size": 1,
                "vad_filter": True,
                "vad_parameters": dict(min_silence_duration_ms=140, speech_pad_ms=80),
                "condition_on_previous_text": False,
                "repetition_penalty": 1.2,
                "no_repeat_ngram_size": 3,
                "compression_ratio_threshold": 2.4,
                "word_timestamps": use_word_ts
            }
            if initial_prompt and not is_distil_or_kotoba:
                transcribe_kwargs["initial_prompt"] = initial_prompt

            audio_input: Any = _load_pcm16_wav_as_float32(scene_wav_path)
            if audio_input is None:
                audio_input = scene_wav_path

            sample_rate = 16000
            spoken_events = [(b_id, ev) for b_id, ev in events if not _is_sign_whisper_event(ev)]
            spoken_span_ms = (
                max(int(ev.end) for _, ev in spoken_events) - min(int(ev.start) for _, ev in spoken_events)
                if spoken_events
                else 0
            )
            use_subchunks = (
                is_distil_or_kotoba
                and isinstance(audio_input, np.ndarray)
                and len(audio_input) > 35 * sample_rate
                and bool(spoken_events)
                and spoken_span_ms > 35000
            )

            chunk_outputs: List[Tuple[int, List[Tuple[int, Any]], List[Any]]] = []
            if use_subchunks:
                pad_ms = 250
                total_samples = len(audio_input)
                subwindows = _build_whisper_subwindows(spoken_events, max_window_ms=28000, gap_split_ms=1200)
                with self._infer_lock:
                    for win_start_ms, win_end_ms, win_events in subwindows:
                        rel_start_ms = max(0, (win_start_ms - pad_ms) - batch_start_ms)
                        rel_end_ms = max(rel_start_ms, (win_end_ms + pad_ms) - batch_start_ms)
                        start_sample = min(total_samples, int((rel_start_ms / 1000.0) * sample_rate))
                        end_sample = min(total_samples, int((rel_end_ms / 1000.0) * sample_rate))
                        if end_sample <= start_sample:
                            continue
                        sub_audio = audio_input[start_sample:end_sample]
                        sub_start_ms = batch_start_ms + int(round((start_sample / float(sample_rate)) * 1000.0))
                        sub_segments, _ = self.model.transcribe(
                            sub_audio,
                            **transcribe_kwargs
                        )
                        chunk_outputs.append((sub_start_ms, win_events, list(sub_segments)))
            else:
                with self._infer_lock:
                    segments, info = self.model.transcribe(
                        audio_input,
                        **transcribe_kwargs
                    )
                    chunk_outputs.append((batch_start_ms, events, list(segments)))

            result_words: Dict[int, List[str]] = {b_id: [] for b_id, _ in events}
            result_segs: Dict[int, List[str]] = {b_id: [] for b_id, _ in events}

            for chunk_start_ms, chunk_events, segments_list in chunk_outputs:
                for seg in segments_list:
                    nsp_raw = getattr(seg, "no_speech_prob", None)
                    alp_raw = getattr(seg, "avg_logprob", None)
                    nsp = float(nsp_raw) if isinstance(nsp_raw, (int, float)) and not isinstance(nsp_raw, bool) else None
                    alp = float(alp_raw) if isinstance(alp_raw, (int, float)) and not isinstance(alp_raw, bool) else None
                    if (nsp is not None and nsp > 0.85) or (
                        nsp is not None and alp is not None and nsp > 0.75 and alp < -1.2
                    ):
                        continue
                    seg_text = seg.text.strip()
                    if not seg_text:
                        continue
                    # Segment timestamp in milliseconds in episode timeline
                    seg_start_abs = chunk_start_ms + int(seg.start * 1000)
                    seg_end_abs = chunk_start_ms + int(seg.end * 1000)
                    seg_dur = max(1, seg_end_abs - seg_start_abs)

                    seg_words = getattr(seg, "words", None) or []
                    if seg_words:
                        for w in seg_words:
                            w_text = getattr(w, "word", "")
                            if not w_text:
                                continue
                            w_start_abs = chunk_start_ms + int(getattr(w, "start", 0.0) * 1000)
                            w_end_abs = chunk_start_ms + int(getattr(w, "end", 0.0) * 1000)
                            w_mid_abs = (w_start_abs + w_end_abs) // 2
                            w_dur = max(1, w_end_abs - w_start_abs)

                            for b_id, ev in chunk_events:
                                if _is_sign_whisper_event(ev):
                                    continue
                                overlap_w_start = max(ev.start, w_start_abs)
                                overlap_w_end = min(ev.end, w_end_abs)
                                overlap_w_dur = max(0, overlap_w_end - overlap_w_start)
                                if (ev.start - 120 <= w_mid_abs <= ev.end + 120) or (overlap_w_dur / w_dur >= 0.5):
                                    result_words[b_id].append(w_text)
                    else:
                        matched_candidates: List[Tuple[int, Any, int, float, str]] = []
                        for b_id, ev in chunk_events:
                            # Sign isolation: signs receive empty ASR transcription
                            if _is_sign_whisper_event(ev):
                                continue
                            # Strict event boundary checking [start, end]
                            event_dur = max(1, ev.end - ev.start)
                            overlap_start = max(ev.start, seg_start_abs)
                            overlap_end = min(ev.end, seg_end_abs)
                            overlap_dur = overlap_end - overlap_start
                            if overlap_dur > 80 and (overlap_dur >= 0.25 * event_dur or overlap_dur >= 0.35 * seg_dur or (ev.start <= seg_start_abs and ev.end >= seg_end_abs)):
                                raw_spk = str(getattr(ev, "name", None) or getattr(ev, "actor", None) or "")
                                norm_spk = re.sub(r"\s*\([^)]*\)", "", raw_spk).strip().lower()
                                matched_candidates.append((b_id, ev, overlap_dur, overlap_dur / float(event_dur), norm_spk))
                        if len(matched_candidates) > 1 and len({c[4] for c in matched_candidates}) > 1:
                            best_cand = max(matched_candidates, key=lambda c: (c[2], c[3]))
                            if seg_text not in result_segs[best_cand[0]]:
                                result_segs[best_cand[0]].append(seg_text)
                        else:
                            for b_id, _, _, _, _ in matched_candidates:
                                if seg_text not in result_segs[b_id]:
                                    result_segs[b_id].append(seg_text)

            final_res: Dict[int, str] = {}
            for b_id, _ in events:
                if result_words[b_id]:
                    final_res[b_id] = "".join(result_words[b_id]).strip()
                elif result_segs[b_id]:
                    final_res[b_id] = "".join(result_segs[b_id]).strip()
            return final_res
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            self.failed_batches_count = int(getattr(self, "failed_batches_count", 0)) + 1
            report_degradation("whisper_engine", type(e).__name__, str(e))
            logger.warning(f"Batch Whisper transcription error: {e}")
            if not getattr(self, "_error_warning_emitted", False):
                self._error_warning_emitted = True
                print(
                    f"  [Ostrzeżenie Kotoba-Whisper]: Błąd transkrypcji paczki audio "
                    f"({type(e).__name__}: {e}) — fallback bez transkrypcji dla paczki."
                )
            return {}
