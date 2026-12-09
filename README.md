# Multimodal English-to-Polish Subtitle Translator

![Python](https://img.shields.io/badge/Python-3.10--3.13-blue.svg)
![Google Gemini](https://img.shields.io/badge/LLM-Google%20Gemini%20API-4285F4.svg)
![ASR](https://img.shields.io/badge/ASR-Faster--Whisper-teal.svg)
![Media](https://img.shields.io/badge/Media-FFmpeg%20%2F%20FFprobe-green.svg)
![License](https://img.shields.io/badge/License-MIT-lightgrey.svg)

Automated multimodal CLI pipeline for translating English anime subtitles (`.ass`, `.srt`, or embedded tracks inside `.mkv` / `.mp4`) into Polish `.ass` subtitles while preserving original styling, typesetting tags, and timing. The pipeline pairs local offline media processing (subtitle extraction, Japanese speech recognition, acoustic $F_0$ pitch analysis, shot-cut detection, and video frame sampling) with structured two-stage Google Gemini API inference and deterministic offline post-processing. Outputs are written alongside optional execution traces (`*_events.jsonl`, `*_full_trace.log`) and resumable batch checkpoints (`.checkpoint.json`).

---

## 1. End-to-End Processing Pipeline

```mermaid
flowchart TD
    subgraph IN["1. Input & Extraction"]
        A["Input Media / Subtitles<br/>(.mkv, .mp4, .ass, .srt, Season Dir)"] --> B["extract.py<br/>(FFmpeg / FFprobe + pysubs2)"]
        B --> C["style_matrix.py<br/>(Dialogue Top/Bottom, Signs, Songs, Credits)"]
    end

    subgraph LOCAL["2. Local Signal Extraction (Offline)"]
        D["whisper_engine.py<br/>(faster-whisper / CTranslate2 + pykakasi)"]
        E["prosody_engine.py / speaker_diarizer.py<br/>(librosa.pyin, numpy: F0 Pitch, Pauses, Energy)"]
        F["scene_snapper.py<br/>(FFmpeg Shot Cuts & Fade-to-Black)"]
        G["sign_detector.py / typesetting_matcher.py<br/>(Pillow Frame Sampling & Sign Layout)"]
    end

    subgraph CTX["3. Context, Memory & Discourse"]
        H["metadata.py & manga_canon.py<br/>(AniList GraphQL + 109 Canon JSONs)"]
        I["series_memory.py & memory.py<br/>(20 Series Bibles, 42 Lexicons, Overrides, TM)"]
        J["profiler.py & scene_discourse.py<br/>(Episode Dossiers, Tone & Turn/Gender Graph)"]
    end

    subgraph LLM["4. Two-Stage LLM Inference (Google Gemini API)"]
        K["Stage 1: Initial Translation — translator.py<br/>(Batched Multimodal + Pydantic + client_factory.py<br/>+ pricing_guard.py + model_resolver.py)"]
        L["Atomic Checkpoint & Gap-Healing<br/>(.checkpoint.json + Retry Pass)"]
        M["Risk-Weighted Selector<br/>(CPS, CPL, Glossary, Continuity, Register)"]
        N["Stage 2: Selective Editorial Verification — verifier.py<br/>(Contextual Refinement & Trace Guard)"]
    end

    subgraph OUT["5. Deterministic Post-Processing & Output (Offline)"]
        O["avt_linter.py<br/>(Typography, ASS Tags, Control Chars, Prepositions)"]
        P["avt_formatter.py & scene_snapper.py<br/>(Line Wrapping & Shot-Cut Snapping <= 22 CPS)"]
        Q["Final Polish Subtitles (.ass)<br/>+ pipeline_logger.py (*_events.jsonl, *_full_trace.log)<br/>+ tools/audit_e1_gate.py (Offline Validator)"]
    end

    B --> D
    B --> E
    B --> F
    B --> G
    C --> J
    C --> H
    H --> I
    I --> J
    D --> K
    E --> K
    F --> K
    G --> K
    J --> K
    K --> L
    L --> M
    M --> N
    M --> O
    N --> O
    F --> P
    O --> P
    P --> Q
```

---

## 2. How It Works (Step-by-Step)

1. **Media ingestion & subtitle event classification (`extract.py`, `style_matrix.py`):** Subtitle streams inside `.mkv` or `.mp4` containers are inspected via `ffprobe` and extracted with `ffmpeg` or loaded directly from `.ass`/`.srt` via `pysubs2`. Events are deduplicated, segmented where mixed dialogue/sign lines appear, and classified into bottom/top dialogue tracks, on-screen signs, song lyrics, or staff credits.
2. **Local acoustic & visual telemetry extraction (`whisper_engine.py`, `prosody_engine.py`, `scene_snapper.py`, `sign_detector.py`):** Japanese audio is segmented per subtitle window and transcribed locally using `faster-whisper` (`ctranslate2` with `pykakasi` romaji output). Fundamental frequency ($F_0$), pause boundaries, and energy metrics are computed with `librosa.pyin` and `numpy`, while `ffmpeg` detects video shot boundaries/fades and `Pillow` prepares keyframe crops for signs and visual context.
3. **Knowledge base, metadata & discourse graph construction (`metadata.py`, `manga_canon.py`, `series_memory.py`, `profiler.py`, `scene_discourse.py`):** Series metadata and cast genders are fetched from the AniList GraphQL API and merged with tracked `manga_canon/` registries (`109` JSON files, encoding canonical Polish publishing terminology such as `"Dantōdai no Aura"` -> `"Aura Gilotyna"` attributed to `Martyna Zdonek` and `"Simple Domain"` -> `"Prosta Domena"` attributed to `D. Bruszewska`), persistent `series_memory/` databases (`20` series JSONs, `42` fansub lexicons, optional local `series_memory_overrides/`), and local Translation Memory (`memory.py`). `profiler.py` extracts episode-level narrative sequences, character dossiers, relationships, and a working glossary, while `scene_discourse.py` resolves speaker turns, addressees, and plural grammatical virility across scenes.
4. **Stage 1 — Batched multimodal translation (`translator.py`, `rules.py`, `client_factory.py`, `pricing_guard.py`):** Subtitles are grouped into adaptive batches and translated via `google-genai` using strict `pydantic` schemas, multi-key API rotation (`client_factory.py`), optional `flex` inference tier routing (`model_resolver.py`), and hard pre-request cost limits (`pricing_guard.py`). Any dropped or malformed items trigger a targeted gap-healing retry pass before moving forward.
5. **Risk-weighted selection & Stage 2 — Editorial verification (`translator.py`, `verifier.py`):** A deterministic scoring selector filters translated batches and sends only high-risk lines (excessive reading speed CPS, line length CPL, locked glossary matches, speaker/channel changes, split sentences, or register ambiguity) to `verifier.py` for contextual Polish editorial refinement. Post-edit guards verify formatting consistency, glossary retention, and control-character integrity before applying changes.
6. **Deterministic post-processing & shot-cut synchronization (`avt_linter.py`, `avt_formatter.py`, `scene_snapper.py`):** Unverified drafts or Stage 2 edits pass through deterministic sanitization (`avt_linter.py`) that cleans control bytes (`\N\t`, `\N\r`, `\N\b`, `\N\f`), unescapes broken italic tags, prevents stray backslashes, enforces morphological agreement against verified character gender, and keeps prepositions off line-break edges. `avt_formatter.py` wraps long lines syntactically while `scene_snapper.py` aligns start/end timestamps to shot cuts without exceeding the `22.0` CPS readability ceiling.
7. **Output export, crash recovery & telemetry (`pipeline_logger.py`, `.checkpoint.json`, `tools/audit_e1_gate.py`):** Completed translations are saved as `.ass` files retaining original styles and positioning. Batch progress is persisted atomically via `.checkpoint.json` for crash-safe resumption, `pipeline_logger.py` emits structured JSONL (`*_events.jsonl`) and readable execution logs (`*_full_trace.log`), and `tools/audit_e1_gate.py` runs offline deterministic validation checks across the final subtitles and event logs.

---

## 3. Single Batch Execution Sequence

```mermaid
sequenceDiagram
    participant CLI as "CLI (main.py)"
    participant AV as "Audio/Video (FFmpeg + Whisper + DSP)"
    participant CTX as "Context (SeriesBible + Profiler + Discourse)"
    participant STG1 as "Stage 1 (Gemini API)"
    participant SEL as "Risk Selector"
    participant STG2 as "Stage 2 (Gemini Verifier)"
    participant POST as "Post-Processing (Linter + Formatter + Snapper)"
    participant OUT as "Output (.ass + JSONL)"

    CLI->>AV: Extract subtitle track, audio chunks, shot cuts, frames
    AV-->>CLI: Events, JP transcripts, F0/prosody vectors, cut timestamps
    CLI->>CTX: Load canon, bible, metadata, episode profile, discourse graph
    CTX-->>CLI: Locked glossary, character genders, speaker/addressee telemetry
    CLI->>STG1: Send batch prompt + keyframes + telemetry (Pydantic schema)
    STG1-->>CLI: Structured initial Polish translations + checkpoint write
    CLI->>SEL: Score lines by CPS, CPL, continuity, glossary & register risk
    alt High-risk lines present and Stage 2 enabled
        SEL->>STG2: Dispatch flagged subset + read-only neighbor context
        STG2-->>POST: Refined Polish lines + control-char & glossary guards
    else Low-risk lines or --no-verify
        SEL-->>POST: Pass Stage 1 drafts directly
    end
    POST->>POST: Run typography linter, line wrapper & shot-cut snapper
    POST->>OUT: Write final .ass + *_events.jsonl + *_full_trace.log
```

---

## 4. Tech Stack, Tools & External APIs

| Category | Tool / Library | Role in Pipeline | Execution Mode |
|---|---|---|---|
| **Runtime** | `Python 3.10–3.13` | Core CLI application, batch orchestration, async/threaded workers | Local |
| **Audio / Video** | `FFmpeg`, `FFprobe` | Subtitle extraction from `.mkv`/`.mp4`, audio extraction, frame sampling, shot-cut & fade detection | Local |
| **LLM Inference** | `google-genai` | Multimodal batched translation (Stage 1), episode profiling, editorial verification (Stage 2), optional `flex` tier & Context Cache | API (Google Gemini) |
| **Speech Recognition (ASR)** | `faster-whisper`, `ctranslate2`, `torch` | Local Japanese speech-to-text (`kotoba-tech/kotoba-whisper-v2.0-faster` default) | Local |
| **Phonetic Conversion** | `pykakasi` | Japanese kanji/kana transcription to romaji | Local |
| **Signal Processing & NLP** | `numpy`, `librosa` *(optional)*, `spacy` *(optional)* | $F_0$ pitch estimation (`librosa.pyin`), RMS energy, pause analysis, coreference & syntactic checks | Local |
| **Subtitles & Imaging** | `pysubs2`, `Pillow` | `.ass`/`.srt` parsing, ASS style/tag manipulation, video frame resizing/encoding | Local |
| **Schemas & HTTP** | `pydantic`, `requests` | Strict structured LLM JSON schemas, AniList GraphQL metadata queries | Local / API (AniList) |
| **Configuration & CLI** | `python-dotenv`, `tqdm` | `.env` configuration loading, terminal progress bars | Local |
| **Testing** | `pytest`, `pytest-mock` | Automated unit & offline integration test suite | Local |

### Local Offline Components vs External APIs

```mermaid
flowchart LR
    subgraph EXT["External APIs (Network)"]
        GAPI["Google Gemini API<br/>(Stage 1 Translation, Stage 2 Verification, Profiling)"]
        AL["AniList GraphQL API<br/>(Cast, Metadata & Gender Lookup)"]
    end

    subgraph DATA["Local Data Stores"]
        MC["manga_canon/<br/>(109 JSON Canon Glossaries)"]
        SM["series_memory/<br/>(20 Series Bibles, 42 Lexicons,<br/>series_memory_overrides/)"]
        LOGS["logs/<br/>(*_events.jsonl, *_full_trace.log,<br/>Translation Memory DB)"]
    end

    subgraph OFF["Local Offline Processing (Zero API Cost)"]
        FF["FFmpeg / FFprobe<br/>& Scene Shot Snapper"]
        ASR["Faster-Whisper ASR<br/>+ pykakasi Romaji"]
        DSP["numpy / librosa.pyin<br/>Prosody & F0 Diarization"]
        PIPE["Episode Profiler,<br/>Scene Discourse Graph &<br/>Risk-Weighted Selector"]
        LINT["AVT Linter, Formatter<br/>& tools/audit_e1_gate.py"]
    end

    MC --> PIPE
    SM --> PIPE
    FF --> PIPE
    ASR --> PIPE
    DSP --> PIPE
    AL --> PIPE
    PIPE --> GAPI
    GAPI --> PIPE
    PIPE --> LINT
    LINT --> LOGS
```

---

## 5. Repository Structure

```text
translator/
├── main.py                      # CLI entrypoint, profile resolution, single/batch orchestration
├── extract.py                   # MKV/MP4 track extraction and SRT/ASS ingestion & deduplication
├── translator.py                # Stage 1 multimodal batch translator, risk selector, gap healing, export
├── verifier.py                  # Stage 2 editorial verifier and post-edit regression guards
├── profiler.py                  # Episode-level narrative profiler and acoustic gender triangulation
├── scene_discourse.py           # Turn-taking, addressee resolution, and plural virility graph
├── series_memory.py             # Persistent SeriesBible storage, declension paradigms, RAM overrides
├── memory.py                    # SQLite-backed Translation Memory
├── metadata.py                  # AniList GraphQL client and external character gender resolver
├── manga_canon.py               # Registry loader for tracked manga/light-novel terminology files
├── glossary_manager.py          # Multi-source locked glossary builder and deterministic override guard
├── rules.py                     # Focused AVT linguistic instruction builder for LLM prompts
├── style_matrix.py              # Subtitle event classification (dialogue tracks, signs, songs)
├── sign_detector.py             # Visual frame sign detection and caption matching
├── typesetting_matcher.py       # Screen region alignment tag mapping ({\an1}..{\an9})
├── whisper_engine.py            # Local faster-whisper execution and audio chunking
├── whisper_disambiguator.py     # Japanese pronoun, register, and ASR hallucination heuristics
├── prosody_engine.py            # Acoustic pause, loudness, and speech rate analyzer
├── speaker_diarizer.py          # Local pitch-based speaker register classifier (librosa.pyin)
├── scene_snapper.py             # Shot-cut and fade-to-black extraction and timing synchronization
├── avt_linter.py                # Deterministic post-processing linter and EpisodeQualityGate
├── avt_formatter.py             # Syntactic line wrapping and CPS-bounded shot-cut snapping
├── model_resolver.py            # Gemini model discovery, health probing, and service-tier helpers
├── client_factory.py            # Multi-key Gemini client pool, HTTP timeouts, and rate limiting
├── context_cache.py             # Server-side/implicit context cache helper
├── pricing_guard.py             # Token accounting, Flex rate logic, and session budget ceiling guard
├── pipeline_logger.py           # Structured JSONL event and full-trace flight recorder
├── romaji_helper.py             # Japanese romaji transliteration utility
├── extract_subtitles.py         # Standalone subtitle extractor utility
├── index_baza.py                # Local subtitle library indexer
├── sync_baza_napisow.py         # Reference subtitle database sync utility
├── tools/
│   ├── audit_e1_gate.py         # Offline post-run subtitle & event log validator
│   ├── consolidate_bibles.py    # Series bible maintenance helper
│   ├── import_to_corpus.py      # Offline translation triple importer for local regression corpus
│   ├── learn_from_edits.py      # Translation Memory ingestion from manual subtitle edits
│   └── verify_historical_corpus.py # Batch runner across local regression triples
├── manga_canon/                 # Tracked canonical Polish terminology JSON files (109 files)
├── series_memory/               # Tracked series bibles (20 files) and fansub_lexicons/ (42 files)
├── tests/                       # Modular pytest suite (614 tests across 31 files)
├── translate_drag_and_drop.bat  # Windows drag-and-drop wrapper for main.py
├── extract_subs_drag_and_drop.bat # Windows drag-and-drop wrapper for extract.py
├── .env.example                 # Template environment configuration
└── requirements.txt             # Python dependencies
```

---

## 6. Quality Profiles & Configuration (`.env`)

### CLI Profiles (`--profile`)

When `--profile` is omitted and no explicit model flags are provided, `main.py` probes live API cluster latency and prompts interactively (`[1]`–`[4]`, defaulting to `[3]`).

| Profile | Aliases | Stage 1 Model | Stage 2 Model | Stage 2 Enabled | Default Thinking Budget |
|---|---|---|---|---|---|
| `standard` | `1` | `flash_lite` (`gemini-3.5-flash-lite`) | None | No | `0` |
| `studio` | `2` | `flash` (`gemini-3.8-flash`) | None | No | `0` |
| `master` | `3`, `pro`, `hydrogen`, `hydrogen_master`, `flash_reasoning` | `hydrogen` (`gemini-4-hydrogen`) | `hydrogen` (`gemini-4-hydrogen`) | Yes | `2048` (Stage 2); `--thinking-f1` (`low` default) |
| `cinema` | `4`, `ultra`, `ultra_pro` | `flash` (`gemini-3.8-flash`) | `pro` (`gemini-3.1-pro-preview`) | Yes | `1600` (CLI `--profile cinema`) |

*(Model resolution prefers the highest available version per family reported by Google AI Studio via `model_resolver.py`, falling back to the defaults listed above.)*

### Environment Variables (`.env`)

| Variable | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | — | Required Google AI Studio API key (supports comma-separated keys for multi-key rotation) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Stage 1 model fallback/override (`.env.example` configures `gemini-4-hydrogen`) |
| `GEMINI_MODEL_PHASE2` | `None` | Optional Stage 2 verification model override |
| `BATCH_SIZE` | `30` | Dialogue lines per translation batch |
| `ENABLE_VERIFIER` | `true` | Enable Stage 2 verification (`true` / `false`) |
| `KEEP_HONORIFICS` | `true` | Keep Japanese honorifics (`-kun`, `-chan`, `-san`, `-sama`) vs pure Polish adaptation |
| `AVT_SERVICE_TIER` | `standard` | Service tier (`standard` default; set to `flex` to opt into Flex inference with automatic fallback) |
| `AVT_CONSOLIDATE_F2` | `0` | Stage 2 batch mode (`0` = per-batch verification, `1` = consolidated episode verification) |
| `GEMINI_HTTP_TIMEOUT_SEC` | `90.0` | HTTP request timeout in seconds for Gemini API calls (`>= 150.0` in Stage 2) |
| `CONCURRENT_BATCHES` | model-dependent | Maximum concurrent Stage 1 batch translation threads |

---

## 7. Installation, Usage & Testing

### Prerequisites

- `Python 3.10+` (`3.10–3.13` supported)
- `FFmpeg` and `FFprobe` installed and available on system `PATH`
- Google AI Studio API key (`GEMINI_API_KEY`)

### Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY=...
```

Optional acoustic/NLP extras (`librosa`, `spacy`) can be installed in the same virtual environment if pitch-based $F_0$ analysis or spaCy coreference is required.

### CLI Usage (`main.py`)

```powershell
# Translate a video file interactively (selects track 0 or prompts on multi-track containers)
.\.venv\Scripts\python.exe main.py "episode_01.mkv"

# Run non-interactively with the master profile, pure Polish honorifics, and explicit batch size
.\.venv\Scripts\python.exe main.py "episode_01.mkv" --profile master --no-honorifics --batch-size 30

# Translate an external subtitle file paired with its source video on subtitle track 1
.\.venv\Scripts\python.exe main.py "episode_01.ass" --video "episode_01.mkv" --track 1 --output "episode_01_pl.ass"

# Translate a single stage quickly without Whisper ASR or Stage 2 verification
.\.venv\Scripts\python.exe main.py "episode_01.srt" --profile studio --no-whisper --no-verify

# Batch-translate an entire directory of episodes with Stage 1 medium CoT thinking
.\.venv\Scripts\python.exe main.py "D:\Anime\Season_01" --profile master --thinking-f1 medium --honorifics

# Disable telemetry logs or redirect trace artifacts and open player on completion
.\.venv\Scripts\python.exe main.py "episode_01.mkv" --profile master --trace-dir "logs" --play
.\.venv\Scripts\python.exe main.py "episode_01.mkv" --profile standard --no-trace-log
```

**CLI Flags Summary:**
- `input`: path to one or more video files (`.mkv`, `.mp4`), subtitle files (`.srt`, `.ass`), or season directories
- `-v`, `--video`: companion video path when primary input is `.srt`/`.ass`
- `-s`, `--subs`: explicit subtitle path when primary input is video
- `-t`, `--track`: embedded subtitle track index (default: `0`)
- `-m`, `--model`, `--model-phase2`, `--profile`: model and quality profile selection (`standard`, `studio`, `master`, `cinema`)
- `--thinking-f1`: Stage 1 Hydrogen thinking level (`auto`, `low`, `medium`; default: `low`)
- `--no-whisper`, `--whisper-model`: disable local ASR or choose Whisper checkpoint (default: `kotoba-tech/kotoba-whisper-v2.0-faster`)
- `-b`, `--batch-size`: dialogue lines per batch (default: `30`)
- `--no-verify`: skip Stage 2 verification
- `--honorifics` / `--no-honorifics`: force keeping or stripping Japanese honorific suffixes
- `-o`, `--output`: target Polish subtitle path (single-file mode)
- `-p`, `--play`: launch media player after translation completes
- `--trace-log` / `--no-trace-log`, `--trace-dir`: toggle telemetry recording (default directory: `logs`)

**Windows Drag-and-Drop Helpers:**
- `translate_drag_and_drop.bat`: drag a video file, subtitle file, or episode folder onto the script to launch `main.py`.
- `extract_subs_drag_and_drop.bat`: drag a video container onto the script to extract embedded subtitles via `extract.py`.

### Testing & Offline Subtitle Validation

```powershell
# Run the full modular unit test suite (614 tests across 31 files)
.\.venv\Scripts\python.exe -m pytest tests/ -q

# Validate finished Polish subtitles against source subtitles and JSONL trace logs (offline)
.\.venv\Scripts\python.exe tools/audit_e1_gate.py --events "logs\episode_events.jsonl" --pl "episode_pl.ass" --en "episode.en.ass"
```

---

## License

MIT
