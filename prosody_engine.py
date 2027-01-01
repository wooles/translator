# -*- coding: utf-8 -*-
"""
Local Audio Prosody & Emotion Analysis Module (Prosody & Tone Engine).
100% local, zero-cost audio waveform analysis (RMS amplitude, dynamics, speech tempo)
allowing the model to distinguish whisper, shout, trembling voice, and rapid monologue.
"""

import logging
import os
import re
import wave
import math
from typing import Dict, List, Tuple, Any, Optional
import numpy as np
from pipeline_logger import report_degradation

logger = logging.getLogger("prosody_engine")

class AudioProsodyEngine:
    last_error: Optional[str] = None
    error_count: int = 0
    _warning_emitted: bool = False

    def __init__(self):
        pass

    @staticmethod
    def _classify_rms_label(rms_val: float, median_rms: float) -> str:
        """
        Klasyfikuje obniżony poziom energii RMS jako cichy głos/szept lub spokojną replikę,
        zabezpieczając przed błędną interpretacją cichej mowy jako monologu wewnętrznego (Hotfix 10.1.1, 2B.1).
        """
        if median_rms > 0 and rms_val < median_rms * 0.45:
            return "cichy głos / obniżona energia głosu (szept lub spokojna replika)"
        return ""

    @staticmethod
    def read_wav_segment(wav_path: str, start_ms: int, end_ms: int) -> Optional[np.ndarray]:
        """Reads audio waveform segment from WAV file (16kHz mono)."""
        if not wav_path or not os.path.exists(wav_path):
            return None

        try:
            with wave.open(wav_path, "rb") as wf:
                framerate = wf.getframerate()
                nchannels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                
                # Compute frame positions
                start_frame = int((start_ms / 1000.0) * framerate)
                duration_frames = int(((end_ms - start_ms) / 1000.0) * framerate)
                
                if duration_frames <= 0:
                    return None

                wf.setpos(min(start_frame, max(0, wf.getnframes() - 1)))
                raw_bytes = wf.readframes(duration_frames)
                
                if not raw_bytes:
                    return None

                # Convert to int16 numpy array
                if sampwidth == 2:
                    audio_data = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
                elif sampwidth == 1:
                    audio_data = (np.frombuffer(raw_bytes, dtype=np.uint8).astype(np.float32) - 128) * 256.0
                else:
                    return None

                if nchannels > 1:
                    audio_data = audio_data.reshape(-1, nchannels).mean(axis=1)

                return audio_data
        except Exception as exc:
            AudioProsodyEngine.last_error = f"{type(exc).__name__}: {exc}"
            AudioProsodyEngine.error_count += 1
            report_degradation("prosody_engine", type(exc).__name__, str(exc))
            logger.warning("Błąd odczytu segmentu WAV dla analizy prozodii (%s): %s", type(exc).__name__, exc)
            if not AudioProsodyEngine._warning_emitted:
                AudioProsodyEngine._warning_emitted = True
                print(f"  [Ostrzeżenie AudioProsodyEngine]: Błąd odczytu WAV ({type(exc).__name__}: {exc}).")
            return None

    @classmethod
    def detect_intra_line_pause(cls, samples: np.ndarray, min_pause_ms: int = 600) -> Optional[int]:
        """
        Detects significant suspense/breath pauses (silence gap >= min_pause_ms)
        within an ongoing spoken dialogue line. Returns pause duration in ms or None.
        """
        if samples is None or len(samples) < 16000 * 1.5:  # Requires at least 1.5s duration
            return None

        window_size = 800  # 50ms at 16kHz
        if len(samples) < window_size * 4:
            return None

        chunks = [samples[i:i+window_size] for i in range(0, len(samples), window_size)]
        chunk_energies = [np.sqrt(np.mean(c**2)) for c in chunks if len(c) == window_size]
        if not chunk_energies:
            return None

        max_energy = max(chunk_energies)
        if max_energy < 5.0:
            return None

        # Silence threshold: 12% of peak energy or background floor
        silence_threshold = max(2.0, max_energy * 0.12)
        is_silence = [e < silence_threshold for e in chunk_energies]

        # Ignore initial 200ms and final 200ms
        trim_start = 4
        trim_end = len(is_silence) - 4
        if trim_end <= trim_start:
            return None

        middle_silence = is_silence[trim_start:trim_end]
        
        # Count longest consecutive silence block in the middle
        max_consecutive = 0
        current_consecutive = 0
        for s in middle_silence:
            if s:
                current_consecutive += 1
                if current_consecutive > max_consecutive:
                    max_consecutive = current_consecutive
            else:
                current_consecutive = 0

        pause_ms = max_consecutive * 50
        if pause_ms >= min_pause_ms:
            return pause_ms

        return None

    @classmethod
    def analyze_scene_prosody(
        cls,
        wav_path: str,
        batch_start_ms: int,
        events: List[Tuple[int, Any]]
    ) -> Dict[int, str]:
        """
        Analyzes phonic characteristics (RMS dBFS, dynamics, tempo, emotion, breath pauses)
        for all dialogue events in a batch.
        Returns a dictionary: {batch_id: 'tone_description'}
        """
        if not wav_path or not os.path.exists(wav_path):
            return {}

        try:
            from whisper_engine import _is_sign_whisper_event
        except Exception:
            def _is_sign_whisper_event(ev_obj: Any) -> bool:  # type: ignore[misc]
                return bool(getattr(ev_obj, "is_sign", False))

        # Load full PCM audio ONCE into RAM (avoids 2*N disk opens per batch)
        try:
            with wave.open(wav_path, "rb") as wf:
                framerate = wf.getframerate()
                nchannels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                total_frames = wf.getnframes()
                raw_bytes = wf.readframes(total_frames)
                if not raw_bytes:
                    return {}
                if sampwidth == 2:
                    full_audio = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
                elif sampwidth == 1:
                    full_audio = (np.frombuffer(raw_bytes, dtype=np.uint8).astype(np.float32) - 128) * 256.0
                else:
                    return {}
                if nchannels > 1:
                    full_audio = full_audio.reshape(-1, nchannels).mean(axis=1)
        except Exception as exc:
            cls.last_error = f"{type(exc).__name__}: {exc}"
            cls.error_count += 1
            report_degradation("prosody_engine", type(exc).__name__, str(exc))
            logger.warning("Błąd odczytu pliku WAV w analyze_scene_prosody (%s): %s", type(exc).__name__, exc)
            return {}

        def _slice_pcm(rel_start_ms: int, rel_end_ms: int) -> Optional[np.ndarray]:
            s_idx = int((rel_start_ms / 1000.0) * framerate)
            e_idx = int((rel_end_ms / 1000.0) * framerate)
            if e_idx <= s_idx or s_idx >= len(full_audio):
                return None
            seg = full_audio[s_idx:min(e_idx, len(full_audio))]
            return seg if len(seg) > 0 else None

        def _is_non_dialogue_ev(ev_obj: Any) -> bool:
            return bool(
                getattr(ev_obj, "is_sign", False)
                or getattr(ev_obj, "is_song", False)
                or _is_sign_whisper_event(ev_obj)
            )

        results = {}
        prev_dbfs: Optional[float] = None

        # Compute median RMS across spoken dialogue events for relative dynamics
        scene_rms_vals = []
        for _, ev_item in events:
            if _is_non_dialogue_ev(ev_item):
                continue
            r_start = max(0, ev_item.start - batch_start_ms)
            r_end = max(r_start + 200, ev_item.end - batch_start_ms)
            seg_s = _slice_pcm(r_start, r_end)
            if seg_s is not None and len(seg_s) >= 400:
                seg_rms = float(np.sqrt(np.mean(seg_s ** 2)))
                if seg_rms > 1.0:
                    scene_rms_vals.append(seg_rms)
        median_rms = float(np.median(scene_rms_vals)) if scene_rms_vals else 0.0

        for b_id, ev in events:
            if _is_non_dialogue_ev(ev):
                continue
            # Relative timestamp in WAV slice
            rel_start = max(0, ev.start - batch_start_ms)
            rel_end = max(rel_start + 200, ev.end - batch_start_ms)

            samples = _slice_pcm(rel_start, rel_end)
            if samples is None or len(samples) < 400:
                continue

            # Compute RMS (Root Mean Square) energy
            rms = np.sqrt(np.mean(samples ** 2))
            if rms <= 1.0:
                continue

            # Convert to decibels dBFS (maximum for 16-bit is 32767)
            dbfs = 20 * math.log10(rms / 32767.0)

            # Peak amplitude
            peak = np.max(np.abs(samples))
            peak_dbfs = 20 * math.log10(max(1.0, peak) / 32767.0)

            # Detect tone characteristics and emotional expression
            tags = []
            low_energy_lbl = cls._classify_rms_label(rms, median_rms)
            if dbfs < -34.0 or low_energy_lbl:
                tags.append(low_energy_lbl or "cichy głos / obniżona energia głosu (szept lub spokojna replika)")
            elif dbfs > -12.0 or peak_dbfs > -1.0:
                tags.append("krzyk bojowy / silne wzburzenie emocjonalne")

            # Filar CLXXVIII: Detect sudden affective collapse / shock shift (drop >= 12 dBFS or shout -> whisper)
            if prev_dbfs is not None and cls.detect_affective_shock_shift(prev_dbfs, dbfs):
                tags.append("pęknięcie afektywne / nagły szok lub zamilknięcie (Ac=SHOCK_DROP)")

            # Analyze speech duration and energy variance (trembling / rapid / calm sarcasm)
            duration_s = (ev.end - ev.start) / 1000.0
            if duration_s > 0:
                window_size = 800  # 50ms at 16kHz
                if len(samples) > window_size * 2:
                    chunks = [samples[i:i+window_size] for i in range(0, len(samples), window_size)]
                    chunk_energies = [np.sqrt(np.mean(c**2)) for c in chunks if len(c) == window_size]
                    if chunk_energies:
                        mean_chunk_energy = float(np.mean(chunk_energies))
                        energy_std = float(np.std(chunk_energies)) / (mean_chunk_energy + 1e-5)
                        if (
                            duration_s >= 1.2
                            and len(chunk_energies) >= 12
                            and energy_std > 1.45
                            and dbfs > -26.0
                            and "krzyk" not in str(tags)
                        ):
                            tags.append("emocjonalne drżenie głosu / płacz")
                        elif energy_std < 0.28 and -28.0 <= dbfs <= -18.0:
                            tags.append("chłodny sarkazm / opanowany dystans")

            # Detect intra-line dramatic breath pause (suspense)
            pause_ms = cls.detect_intra_line_pause(samples, min_pause_ms=650)
            if pause_ms:
                tags.append(f"dramatyczna pauza oddechowa seiyuu (~{pause_ms}ms)")

            # Calculate Mouth-Pacing syllable budget for concise lip synchrony
            syllable_limit = cls.calculate_syllable_budget(duration_s, dbfs)
            if duration_s <= 0.7:
                tags.append(f"Mouth-Pacing: max {syllable_limit} sylaby (mowa seiyuu trwa tylko {duration_s:.1f}s - KONDENSUJ!)")
            elif duration_s <= 1.2:
                tags.append(f"Mouth-Pacing: max {syllable_limit} sylab ({duration_s:.1f}s)")

            if tags:
                results[b_id] = " | ".join(tags)

            prev_dbfs = dbfs

        return results

    @classmethod
    def detect_affective_shock_shift(cls, prev_dbfs: float, curr_dbfs: float) -> bool:
        """
        Detects sudden affective collapse / shock shift (Filar CLXXVIII).
        Triggers when acoustic energy plunges by >= 12 dBFS between consecutive turns
        or transitions from a shout/high-energy state (>-18 dBFS) directly into near-whisper (<-30 dBFS).
        """
        if prev_dbfs - curr_dbfs >= 12.0:
            return True
        if prev_dbfs > -18.0 and curr_dbfs < -30.0:
            return True
        return False

    @classmethod
    def calculate_syllable_budget(cls, duration_s: float, dbfs: float = -20.0) -> int:
        """
        Calculates recommended maximum Polish syllable budget based on seiyuu speech duration (Mouth-Pacing).
        Enforces concise dubbing/subtitling synchrony, preventing cognitive overload when character lips close early.
        """
        if duration_s <= 0.4:
            return 2
        elif duration_s <= 0.7:
            return 3
        elif duration_s <= 1.0:
            return 5
        elif duration_s <= 1.5:
            return 8
        elif duration_s <= 2.0:
            return 11
        else:
            return int(duration_s * 5.5)

    # Multi-Script Affective Tokens (Aksjomat 3 & Dyrektywa 2)
    HARD_PANIC_TOKENS = {
        "tasukete", "助けて", "たすけて", "タスケテ",
        "yamete", "やめて", "ヤメテ",
        "kowai", "怖い", "こわい", "コワイ",
        "h-hi", "ひっ", "u...", "うっ"
    }

    CONTEXTUAL_PANIC_TOKENS = {
        "sonna", "そんな", "ソンナ",
        "nande", "なんで", "何で", "ナンデ",
        "iya", "いや", "嫌", "イヤ"
    }

    NEUTRAL_CALM_FILLERS = {
        "はい", "うん", "ああ", "ええ", "そう", "そうか", "そうです", "なるほど",
        "わかった", "了解", "よし", "いくぞ", "行くぞ",
        "hai", "un", "aa", "ee", "sou", "souka", "sou desu", "hai, sou desu",
        "wakatta", "yoshi", "ok", "yes", "yeah",
    }

    AFFECTIVE_BREAKDOWN_CUES = (
        "泣", "助", "怖", "嫌", "やめ", "待って", "やだ", "いやだ",
        "ごめん", "許して", "こわい", "たすけて", "うそ", "嘘", "いや",
        "だめ", "ダメ", "痛い", "いたい", "苦しい", "ひどい",
        "naki", "tasuke", "kowa", "yame", "matte", "gomen", "yurushite",
        "uso", "dame", "itai",
    )

    _SHORT_GASP_PANIC_TOKENS = {"うっ", "ひっ"}
    _SHORT_GASP_PANIC_RE = re.compile(
        r"(?:^|[\s、。,.!?！？…「『\(])(?:うっ|ひっ)(?=$|[\s、。,.!?！？…\-ー」』\)])"
    )
    _VERB_TE_PANIC_TOKENS = {
        "助けて", "たすけて", "タスケテ", "tasukete",
        "やめて", "ヤメテ", "yamete",
    }
    _VERB_TE_PANIC_RE = re.compile(
        r"(?:(?:助けて|たすけて|タスケテ|やめて|ヤメテ)|\b(?:tasukete|yamete))"
        r"(?!\s*(?:やる|やり|やら|やっ|あげ|上げ|もら|貰|くれ|呉れ|ほし|欲し|おき|おく|おい|おこ|おか|おけ|しま|い[るたて]|み[るたて]|yaru|yari|yatte|age|mora|kure|hoshi|oku|oki|oko|oi|shima))"
    )
    _SPECIAL_HARD_PANIC_TOKENS = _SHORT_GASP_PANIC_TOKENS | _VERB_TE_PANIC_TOKENS

    @classmethod
    def detect_emotional_breakdown(
        cls,
        prosody_tag: str = "",
        whisper_text: str = "",
        energy_std: Optional[float] = None
    ) -> Optional[str]:
        """
        Detects affective breakdowns (crying, sobbing, terror, panic) from phonic cues and Whisper markers.
        Establishes Dynamic Affective Primacy over static character personas from Series Bible.
        Distinguishes HARD_PANIC from CONTEXTUAL_PANIC to prevent false alarms on continuous speech (Dyrektywa 2).
        """
        prosody_lower = (prosody_tag or "").lower()
        whisper_lower = (whisper_text or "").lower()

        has_fonic_tremble = "płacz" in prosody_lower or "drżenie głosu" in prosody_lower or (energy_std is not None and energy_std > 1.15)

        # 1. HARD_PANIC_TOKENS: semantically unambiguous panic triggers
        # Standard 16.1a: Short gasps require standalone/interjection boundaries (never mid-word substrings)
        # Standard 16.1b: -te verb forms exclude benefactive/aspectual auxiliaries via negative lookahead
        has_hard_panic = (
            any(k in whisper_lower for k in cls.HARD_PANIC_TOKENS if k not in cls._SPECIAL_HARD_PANIC_TOKENS)
            or bool(cls._SHORT_GASP_PANIC_RE.search(whisper_lower))
            or bool(cls._VERB_TE_PANIC_RE.search(whisper_lower))
            or any(whisper_lower.startswith(w) for w in ["h-hi", "h-h-", "u-wa", "a-a-", "k-kya"])
        )

        # 2. CONTEXTUAL_PANIC_TOKENS: ambiguous words (sonna, nande, iya, dame)
        # Qualified as panic ONLY if:
        # a) Standalone micro-utterance: len <= 2 words for spaced, or token constitutes entire utterance (len <= len(w)+1) for unspaced Japanese
        # b) Directly neighbors emotional punctuation (! or … or ?!)
        has_contextual_panic = False
        clean_txt = whisper_lower.strip(" .!?…~-‥！")
        words = whisper_lower.split()
        is_spaced = len(words) > 1

        for w in cls.CONTEXTUAL_PANIC_TOKENS:
            if w in whisper_lower:
                if w in {"iya", "いや", "嫌", "イヤ"}:
                    # Korekta 3 & Dyrektywa 6: obsługa wariantu ze spacją 'iya da' oraz japońskich wykrzykników
                    has_emphatic = bool(re.search(r"(?:嫌だ|イヤだ|iyada|iya\s+da|いやだ)", whisper_lower))
                    has_exclamation = bool(
                        re.search(rf"{re.escape(w)}\s*[!！]+", whisper_lower) or
                        re.search(rf"[!！]+\s*{re.escape(w)}", whisper_lower)
                    )
                    if has_emphatic or has_exclamation:
                        has_contextual_panic = True
                        break
                    continue

                if is_spaced:
                    is_short_utterance = len(words) <= 2 and len(clean_txt) <= len(w) + 3
                else:
                    is_short_utterance = len(clean_txt) <= len(w) + 1

                # Korekta 3: obsługa pełnoszerokościowego '！' oraz japońskiego dwukropka poziomego '‥'
                has_excl_or_ellipsis = bool(
                    re.search(rf"{re.escape(w)}\s*([!！…‥]+|\.{{2,}})", whisper_lower) or
                    re.search(rf"([!！…‥]+|\.{{2,}})\s*{re.escape(w)}", whisper_lower)
                )
                if is_short_utterance or has_excl_or_ellipsis:
                    has_contextual_panic = True
                    break

        if has_fonic_tremble and not has_hard_panic and not has_contextual_panic:
            whisper_stripped = whisper_lower.strip()
            if not whisper_stripped:
                # Standard 16.1a: Heuristic 'drżenie głosu' alone with empty Whisper and no explicit 'płacz' / energy_std > 1.15
                if "płacz" not in prosody_lower and not (energy_std is not None and energy_std > 1.15):
                    return None
            else:
                calm_filler_norm = whisper_stripped.strip(" \t\r\n.。,、~ー-")
                has_panic_punct = bool(re.search(r"(?:\.{2,}|…|‥|[!！])", whisper_stripped))
                if not has_panic_punct and calm_filler_norm in cls.NEUTRAL_CALM_FILLERS:
                    return None
                has_affective_cue = any(cue in whisper_stripped for cue in cls.AFFECTIVE_BREAKDOWN_CUES)
                if len(whisper_stripped) >= 6 and not has_panic_punct and not has_affective_cue:
                    return None

        if has_fonic_tremble or has_hard_panic or has_contextual_panic:
            return (
                "[🚨 PRYMAT AFEKTU / ZAŁAMANIE EMOCJONALNE: Fizjologia głosu seiyū i markery audio wskazują na panikę/płacz! "
                "UCHYLA SIĘ statyczny profil chłodu z Series Bible! Wymóg: histeryczna składnia, urwane słowa, pełna ekspresja rozpaczy]"
            )
        return None


