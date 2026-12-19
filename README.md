# Multimodal English-to-Polish Anime Subtitle Translator

![Python](https://img.shields.io/badge/Python-3.10--3.13-blue.svg)
![Google Gemini](https://img.shields.io/badge/LLM-Google%20Gemini%20API-4285F4.svg)
![ASR](https://img.shields.io/badge/ASR-Faster--Whisper-teal.svg)
![Media](https://img.shields.io/badge/Media-FFmpeg%20%2F%20FFprobe-green.svg)
![Metadata](https://img.shields.io/badge/Metadata-AniList%20GraphQL-02A9FF.svg)
![License](https://img.shields.io/badge/License-MIT-lightgrey.svg)

Automated multimodal CLI pipeline for translating English anime subtitles (`.ass`, `.srt`, or embedded tracks inside `.mkv` / `.mp4` containers) into natural Polish `.ass` subtitles while preserving original styling, typesetting, vector drawings, song tracks, and timing.

The pipeline combines **local offline media analysis** (FFmpeg/FFprobe extraction, shot-cut and keyframe detection, 2x2 visual contact sheets, Faster-Whisper Japanese speech recognition, acoustic prosody/pitch analysis, discourse topology, and Polish morphological post-processing) with **structured two-stage Google Gemini API inference**.

---

## 1. End-to-End Architecture

```mermaid
flowchart TD
    subgraph S1["1. Media Ingestion & Classification"]
        A["Input: .mkv / .mp4 / .ass / .srt / Season Folder"] --> B["extract.py<br/>(FFprobe stream inspection, FFmpeg extraction, pysubs2)"]
        B --> C["style_matrix.py<br/>(Bottom/Top Dialogue, Signs, Songs, Credits, Vector Drawings)"]
    end

    subgraph S2["2. Knowledge Bases & Narrative Context"]
        D["metadata.py<br/>(AniList GraphQL API: Synopsis, Tags, Cast & Genders)"]
        E["manga_canon/ (108 JSONs) & fansub_miner.py<br/>(Canonical Polish Terms, 42 Lexicons, SQLite TM)"]
        F["series_memory.py<br/>(Persistent Series Bible & 7-Case Polish Declension Engine)"]
        G["profiler.py<br/>(Full-Episode Pre-Pass: Era, Tone, Dossiers, Catchphrases, Idioms)"]
        H["scene_discourse.py<br/>(Speaker Turns, Dyad/Polylogue Addressees, Plural Gender)"]
    end

    subgraph S3["3. Local Audio & Video Signal Extraction (Offline)"]
        I["whisper_engine.py + pykakasi<br/>(Faster-Whisper Japanese ASR + Romaji + Pragmatic Cues)"]
        J["prosody_engine.py + speaker_diarizer.py<br/>(FFmpeg + NumPy / librosa: RMS Loudness, Pauses, Speech Rate, F0 Pitch)"]
        K["contact_sheet_builder.py<br/>(FFmpeg + Pillow: 960x540 2x2 JPEG Frame Grids with L# Badges)"]
        L["scene_snapper.py<br/>(FFmpeg Shot Cuts, Black Frames, Silence & I-Frames)"]
    end

    subgraph S4["4. Two-Stage Multimodal LLM Inference (Gemini API)"]
        M["Stage 1: Batched Multimodal Translation — translator.py<br/>(Adaptive Scene Batches, Pydantic Schemas, Multi-Key Pool,<br/>Flex Tier -50%, Cost Ceiling Guard, Atomic Checkpoints)"]
        N["Risk-Weighted Selector<br/>(CPS, CPL, Calques, Glossary, Register, Gender Mismatch)"]
        O["Stage 2: Selective Editorial Verification — verifier.py<br/>(Targeted Contextual Polish Refinement + Regression Guards)"]
    end

    subgraph S5["5. Deterministic Post-Processing, Sync & Export (Offline)"]
        P["sign_detector.py & typesetting_matcher.py<br/>(Gap Sign Detection, Screen Regions, Color Contrast Guard)"]
        Q["avt_linter.py & avt_formatter.py<br/>(ASS Tag Hygiene, PWN Prepositions w/we z/ze,<br/>Syntactic 2-Line Wrapping <= 42 CPL, CPS <= 22)"]
        R["scene_snapper.py<br/>(Shot-Cut & Keyframe Timing Alignment)"]
        S["Final Polish .ass Subtitles<br/>+ JSONL / Trace Logs + Offline Quality Validator"]
    end

    C --> D
    D --> F
    E --> F
    F --> G
    C --> H
    L --> H
    F --> H
    B --> I
    B --> J
    B --> K
    B --> L
    G --> M
    H --> M
    I --> M
    J --> M
    K --> M
    M --> N
    N --> O
    N --> P
    O --> P
    P --> Q
    L --> R
    Q --> R
    R --> S
```

---

## 2. Translation Pipeline Step-by-Step

### Stage 1 — Media Extraction & Event Classification (`extract.py`, `style_matrix.py`)
1. **Container inspection (`FFprobe`):** Lists available subtitle and audio tracks inside `.mkv` / `.mp4` files (supports automatic track selection or interactive prompt on multi-track containers).
2. **Subtitle & audio extraction (`FFmpeg` + `pysubs2`):** Extracts the selected subtitle track and prepares 16 kHz mono audio segments for local speech and prosody analysis.
3. **Role classification (`style_matrix.py`):** Categorizes every subtitle event into bottom dialogue, top dialogue, locational/overlay on-screen signs, song lyrics, or staff credits. ASS vector drawings (`\p1`–`\p9`), song tracks, and staff metadata are isolated and preserved verbatim throughout the entire pipeline.

### Stage 2 — Metadata, Knowledge Bases & Episode Profiling (`metadata.py`, `series_memory.py`, `manga_canon.py`, `profiler.py`)
1. **AniList GraphQL lookup (`metadata.py`):** Queries `https://graphql.anilist.co` using normalized series titles (with diacritic folding, franchise fallback, and circuit-breaker retry handling) to retrieve synopsis, genre tags, character cast, and verified character genders.
2. **Canonical terminology & translation memory (`manga_canon.py`, `fansub_miner.py`, `memory.py`, `glossary_manager.py`):** Merges:
   - `108` tracked Polish manga/light-novel terminology registries (`manga_canon/`),
   - `42` extracted fansub lexicons (`series_memory/fansub_lexicons/`),
   - persistent per-series knowledge bases (`series_memory/*_bible.json`) storing character genders, aliases, character-to-character formal/informal address registers, and locked glossary terms,
   - a local SQLite Translation Memory (`memory.py`) and optional manual-edit feedback (`user_feedback.py`).
3. **Offline Polish declension engine (`series_memory.py`):** Generates 7-case Polish inflection paradigms (Nominative through Vocative) for character names and titles, distinguishing declinable names from invariable East Asian and feminine consonant-final names.
4. **Full-episode pre-pass (`profiler.py`):** Analyzes the full episode script once before batch translation to produce a structured episode manifest: setting and historical era, dialogue stylization, dramatic sequences, character dossiers and idiolects, recurring catchphrases, wordplays, relationship shifts, and idiomatic traps.

### Stage 3 — Local Audio, Acoustic & Visual Telemetry (Zero API Cost)
1. **FFmpeg video structural analysis (`scene_snapper.py`):** Detects camera shot cuts (`select='gt(scene,0.38)'`), fade-to-black intervals (`blackdetect`), silence windows (`silencedetect`), and video keyframes (I-frames).
2. **Discourse & addressee graph (`scene_discourse.py`):** Groups dialogue into speaker turns bounded by shot cuts, resolves dyad vs. polylogue scenes, tracks direct addressees via vocative cues and turn alternation, isolates signs and internal monologues from spoken address chains, splits dual-speaker turns, and computes Polish plural grammatical gender (masculine-personal vs. non-masculine-personal) for group references.
3. **Japanese speech recognition (`whisper_engine.py`, `whisper_disambiguator.py`):** Runs `faster-whisper` (`CTranslate2`, automatic CUDA `float16` or CPU `int8`, `language="ja"`, `beam_size=1`, `vad_filter=True`, default checkpoint `kotoba-tech/kotoba-whisper-v2.0-faster`) and converts output to romaji via `pykakasi`. Extracts Japanese pragmatic cues (first-person pronouns, kinship terms, honorific levels, sentence-final particles) while filtering ASR hallucination loops.
4. **Acoustic prosody & pitch (`prosody_engine.py`, `speaker_diarizer.py`):** Computes per-line RMS loudness relative to episode median (whisper vs. shout detection), intra-line breath pauses, speech tempo/syllable budgets (`NumPy`), and optional fundamental frequency ($F_0$) voice register estimation (`librosa.pyin`).
5. **Visual 2x2 contact sheets (`contact_sheet_builder.py`):** For 2nd-person dialogue in mixed-gender or ambiguous scenes, `FFmpeg` extracts exact video frames and `Pillow` assembles them into `960x540` 2x2 JPEG grids (up to 4 sheets / 16 tiles per batch) stamped with high-contrast `L#<id>` badges so the multimodal LLM can verify speaker/addressee identity directly from the frame.

### Stage 4 — Two-Stage Multimodal LLM Translation (`translator.py`, `verifier.py`)
1. **Adaptive scene-aligned batching:** Splits subtitles into batches of ~24–34 lines aligned with shot cuts and sentence boundaries so compound sentences are not torn across API calls.
2. **Stage 1 — Initial translation (`translator.py`):** Sends each batch with its episode brief, locked glossary, character genders/registers, Japanese ASR transcript, acoustic prosody tags, and 2x2 contact sheets to Google Gemini (`google-genai`) using strict `pydantic` JSON schemas.
   - **Resilience & cost control (`client_factory.py`, `model_resolver.py`, `pricing_guard.py`, `context_cache.py`):** Supports multi-key API rotation, automatic model discovery, optional `flex` service tier (`-50%` token pricing with automatic fallback to standard tier), optional context caching, pre-request session budget ceilings (`4.00 PLN` cached / `6.00 PLN` uncached default), atomic `.checkpoint.json` crash recovery, and targeted gap-healing retries for dropped lines.
3. **Risk-weighted selective routing:** Scores every translated line locally across reading speed (CPS), line length (CPL), calque heuristics, addressee uncertainty, locked glossary terms, register/tone shifts, and verified 1st/2nd-person gender mismatches. Low-risk lines skip Stage 2 to cut latency and cost.
4. **Stage 2 — Editorial verification (`verifier.py`):** Refines only the selected subset with read-only neighboring dialogue context. Deterministic post-edit regression guards validate every change before acceptance, blocking silent lexical drift, accidental gender flips (with Polish morphological exclusions for nouns/non-past verbs ending in `-łem`/`-łam`), formal/informal register drift, catchphrase loss, and broken ASS tags.

### Stage 5 — Deterministic Post-Processing, Visual Sync & Export
1. **Honorific & glossary enforcement (`translator.py`):** Applies `--no-honorifics` suffix adaptation while preserving locked nicknames and hyphenated words, enforces locked glossary terms under a CPS safety guard, and formats simultaneous dual-speaker dashes.
2. **Visual sign detection & contrast protection (`sign_detector.py`, `typesetting_matcher.py`):** Optionally scans subtitle gaps (`>= 3.5s`) for unsubbed hardsubbed signs, assigns screen quadrants (`\an1`–`\an9`), and guarantees readable outline contrast (`\3c`, `\bord`) on dark/borderless signs.
3. **Quality gate & syntactic formatting (`avt_linter.py`, `avt_formatter.py`):**
   - Cleans malformed ASS override tags, control characters, and duplicate line breaks while preserving editorial comments and vector drawings.
   - Applies standard Polish PWN phonetic preposition vocalization (`w` -> `we`, `z` -> `ze` before consonant clusters).
   - Wraps dialogue into at most 2 syntactically balanced lines (`<= 42` characters per line), prevents hanging single-letter prepositions/conjunctions at line ends, applies adaptive widths to positioned signs (`\pos`/`\move`), and flags lines exceeding `22.0` CPS.
4. **Shot-cut & keyframe synchronization (`scene_snapper.py`):** Snaps subtitle start and end timestamps to detected camera cuts and I-frames within safe reading-speed margins to prevent visual flicker across scene transitions.
5. **Output & telemetry (`pipeline_logger.py`, `tools/audit_e1_gate.py`):** Writes the final `.ass` file alongside structured execution traces (`*_events.jsonl`, `*_full_trace.log`). The offline validator (`tools/audit_e1_gate.py`) audits the finished `.ass` against the English source and event trace for CPL, CPS, tag integrity, gender/register concordance, and cost/coverage metrics.

---

## 3. Single Batch Execution Sequence

```mermaid
sequenceDiagram
    participant CLI as "CLI (main.py)"
    participant AV as "Media (FFmpeg + Whisper + Pillow)"
    participant CTX as "Context (AniList + SeriesBible + Profiler + Discourse)"
    participant STG1 as "Stage 1 (Gemini API)"
    participant SEL as "Risk Selector (Offline)"
    participant STG2 as "Stage 2 (Gemini Verifier)"
    participant POST as "Post-Processing (Linter + Formatter + Snapper)"
    participant OUT as "Output (.ass + JSONL)"

    CLI->>AV: Extract subtitle track, 16 kHz audio, shot cuts, I-frames & 2x2 contact sheets
    AV-->>CLI: Events, JP ASR + romaji, RMS/pause/F0 tags, contact sheets, cuts
    CLI->>CTX: Load AniList cast, Manga Canon, Series Bible, Episode Profile & Discourse Graph
    CTX-->>CLI: Verified genders, declensions, locked glossary & turn/addressee map
    CLI->>STG1: Dispatch scene-aligned batch + 2x2 contact sheets + telemetry (Pydantic JSON)
    STG1-->>CLI: Structured Polish draft + atomic .checkpoint.json update
    CLI->>SEL: Score lines (CPS, CPL, calques, glossary, register, gender checks)
    alt Flagged high-risk lines and Stage 2 enabled
        SEL->>STG2: Send flagged subset + read-only neighbor context
        STG2-->>POST: Refined Polish lines + deterministic regression guards
    else Low-risk lines or --no-verify
        SEL-->>POST: Pass Stage 1 translations directly
    end
    POST->>POST: Honorifics, sign contrast, ASS hygiene, PWN w/z, <= 42 CPL wrap, shot snapping
    POST->>OUT: Write final .ass + *_events.jsonl + *_full_trace.log
```

---

## 4. Local Offline Components vs External APIs

```mermaid
flowchart LR
    subgraph EXT["External APIs (Network)"]
        GAPI["Google Gemini API<br/>(Episode Profiling, Stage 1 Translation, Stage 2 Verification)"]
        AL["AniList GraphQL API<br/>(Series Synopsis, Tags, Cast & Character Genders)"]
    end

    subgraph DATA["Local Knowledge Stores"]
        MC["manga_canon/<br/>(108 Polish Canon Glossaries)"]
        SM["series_memory/<br/>(20 Series Bibles, 42 Fansub Lexicons,<br/>Local Overrides & SQLite TM)"]
        LOGS["logs/<br/>(*_events.jsonl, *_full_trace.log)"]
    end

    subgraph OFF["Local Offline Processing (Zero API Cost)"]
        FF["FFmpeg / FFprobe<br/>Extraction, Shot Cuts, I-Frames & Pillow 2x2 Grids"]
        ASR["Faster-Whisper (CTranslate2)<br/>+ pykakasi Romaji + Pragmatic Filter"]
        DSP["NumPy / librosa<br/>RMS Loudness, Breath Pauses & F0 Pitch"]
        DISC["Style Matrix, Discourse Graph,<br/>Declension Engine & Risk Selector"]
        LINT["Regression Guards, AVT Linter,<br/>Syntactic Formatter & Offline Validator"]
    end

    MC --> DISC
    SM --> DISC
    FF --> DISC
    ASR --> DISC
    DSP --> DISC
    AL --> DISC
    DISC --> GAPI
    GAPI --> LINT
    FF --> LINT
    LINT --> LOGS
```

---

## 5. Tech Stack & Dependencies

| Category | Tool / Library | Role in Pipeline | Execution |
|---|---|---|---|
| **Runtime** | `Python 3.10–3.13` | CLI orchestration, batch scheduling, concurrent workers | Local |
| **Audio / Video** | `FFmpeg`, `FFprobe` | Subtitle/audio extraction, shot-cut/black-frame/silence/keyframe detection, frame sampling | Local |
| **LLM Inference** | `google-genai` | Multimodal batched translation, episode profiling, selective Stage 2 verification, Flex tier & caching | API (Google Gemini) |
| **Speech Recognition** | `faster-whisper`, `ctranslate2`, `torch` | Local Japanese ASR (`kotoba-tech/kotoba-whisper-v2.0-faster` default, CUDA `float16` / CPU `int8`) | Local |
| **Transliteration** | `pykakasi` | Japanese kanji/kana to romaji conversion | Local |
| **Signal Processing** | `numpy`, `librosa` *(optional)* | RMS loudness, pause & speech-rate analysis, optional $F_0$ pitch estimation | Local |
| **Subtitles & Imaging** | `pysubs2`, `Pillow` | `.ass`/`.srt` parsing and writing, 2x2 JPEG contact sheet assembly, sign color sampling | Local |
| **Schemas & HTTP** | `pydantic`, `requests` | Strict structured LLM output schemas, AniList GraphQL metadata queries | Local / API |
| **CLI & Config** | `python-dotenv`, `tqdm` | `.env` configuration loading, terminal progress reporting | Local |
| **Testing** | `pytest`, `pytest-mock` | Modular offline unit and corpus regression test suite | Local |

---

## 6. Repository Structure

```text
translator/
├── main.py                      # CLI entrypoint, profile selection, single-file & season batch runner
├── extract.py                   # FFmpeg/FFprobe track extraction, SRT/ASS loading & deduplication
├── style_matrix.py              # Event role classification (dialogue tracks, signs, songs, credits)
├── metadata.py                  # AniList GraphQL client and character gender resolver
├── manga_canon.py               # Loader for tracked Polish manga/light-novel terminology registries
├── fansub_miner.py              # Offline terminology extraction from local reference subtitles
├── series_memory.py             # Persistent Series Bible storage & 7-case Polish declension engine
├── glossary_manager.py          # Multi-source locked glossary aggregation
├── memory.py                    # SQLite-backed Translation Memory
├── user_feedback.py             # Persistent user correction rules
├── profiler.py                  # Whole-episode narrative & character pre-pass profiler
├── scene_discourse.py           # Turn-taking, dyad/polylogue addressee graph & plural gender algebra
├── whisper_engine.py            # Local Faster-Whisper Japanese ASR engine
├── whisper_disambiguator.py     # Japanese pragmatic cue extraction & ASR hallucination filtering
├── romaji_helper.py             # Kanji/kana to romaji helper
├── prosody_engine.py            # Waveform RMS energy, breath pause & speech rate analyzer
├── speaker_diarizer.py          # Optional F0 pitch voice register classifier
├── contact_sheet_builder.py     # 960x540 2x2 JPEG visual contact sheet generator with L# badges
├── translator.py                # Stage 1 multimodal batch translator, risk selector, gap healing, export
├── verifier.py                  # Stage 2 editorial verifier & deterministic post-edit regression guards
├── rules.py                     # Dynamic context-aware translation prompt instruction builder
├── sign_detector.py             # Subtitle gap scanner for unsubbed on-screen signs
├── typesetting_matcher.py       # Screen quadrant alignment & sign color contrast guard
├── avt_linter.py                # Deterministic ASS hygiene, PWN vocalization & Episode Quality Gate
├── avt_formatter.py             # Syntactic 2-line wrapping (<= 42 CPL) & orphan word protection
├── scene_snapper.py             # FFmpeg shot-cut, black-frame, silence & keyframe timing alignment
├── model_resolver.py            # Gemini model discovery, latency probing & Flex tier routing
├── client_factory.py            # Multi-key Gemini API client pool, timeouts & rate limiting
├── context_cache.py             # Gemini Context Cache manager
├── pricing_guard.py             # Token/cost accounting, Flex pricing & budget ceiling guard
├── pipeline_logger.py           # Structured JSONL event trace & readable log recorder
├── tools/
│   ├── audit_e1_gate.py         # Offline post-translation quality & telemetry validator
│   ├── audit_series_bibles.py   # Offline series bible consistency checker
│   ├── consolidate_bibles.py    # Series bible maintenance utility
│   ├── learn_from_edits.py      # Ingest manual subtitle edits into Translation Memory
│   └── verify_historical_corpus.py # Offline batch validation runner across archived translations
├── manga_canon/                 # Tracked Polish terminology JSON registries (108 files)
├── series_memory/               # Tracked series bibles (20 files) & fansub_lexicons/ (42 files)
├── tests/                       # Modular pytest suite (65 test files, 650+ unit tests)
├── translate_drag_and_drop.bat  # Windows drag-and-drop launcher for main.py
├── extract_subs_drag_and_drop.bat # Windows drag-and-drop subtitle extractor
├── .env.example                 # Environment variable template
└── requirements.txt             # Python dependencies
```

---

## 7. Quality Profiles & Configuration (`.env`)

### CLI Profiles (`--profile`)

If `--profile` and explicit model flags are omitted, `main.py` probes live API cluster latency and displays an interactive selector (`[1]`–`[4]`, default `[3]`).

| Profile | Aliases | Stage 1 Model | Stage 2 Model | Stage 2 Enabled |
|---|---|---|---|---|
| `standard` | `1` | `gemini-3.5-flash-lite` | None | No |
| `studio` | `2` | `gemini-3.8-flash` | None | No |
| `master` | `3`, `pro`, `helium`, `helium_master` | `gemini-4-helium` *(fallback: `gemini-4-hydrogen`)* | `gemini-4-helium` *(selective)* | Yes |
| `hydrogen` | `hydrogen_master` | `gemini-4-hydrogen` | `gemini-4-hydrogen` *(selective)* | Yes |
| `cinema` | `4` | `gemini-3.8-flash` | `gemini-3.1-pro-preview` *(selective)* | Yes |

### Environment Variables (`.env`)

| Variable | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | — | Required Google AI Studio API key (supports comma-separated keys for pool rotation) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Stage 1 model override (e.g. `gemini-4-helium`) |
| `GEMINI_MODEL_PHASE2` | `None` | Stage 2 verification model override |
| `AVT_SERVICE_TIER` | `standard` | Inference tier (`standard` or `flex` for 50% lower cost with automatic fallback) |
| `BATCH_SIZE` | `30` | Target dialogue lines per batch |
| `ENABLE_VERIFIER` | `true` | Enable selective Stage 2 editorial verification |
| `KEEP_HONORIFICS` | `true` | Keep Japanese suffixes (`-kun`, `-chan`, `-san`, `-sama`) vs. pure Polish adaptation (`false`) |
| `ENABLE_CONTACT_SHEET_2P` | `true` | Enable 2x2 JPEG visual contact sheets for ambiguous 2nd-person dialogue |
| `CONTACT_SHEET_2P_MAX_SHEETS` | `4` | Maximum 2x2 contact sheets attached per batch (`1`–`8`; 4 sheets = 16 frames) |
| `GEMINI_HTTP_TIMEOUT_SEC` | `90.0` | HTTP request timeout in seconds for Gemini API calls |
| `CONCURRENT_BATCHES` | model-dependent | Maximum concurrent Stage 1 worker threads |

---

## 8. Installation, Usage & Validation

### Prerequisites

- `Python 3.10–3.13`
- `FFmpeg` and `FFprobe` on system `PATH`
- Google AI Studio API key (`GEMINI_API_KEY`)

### Setup (Windows PowerShell)

```powershell
git clone https://github.com/wooles/translator.git
cd translator
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and configure GEMINI_API_KEY (and optional GEMINI_MODEL / AVT_SERVICE_TIER)
```

### Usage

**Windows Drag-and-Drop:**
- Drag any `.mkv`, `.mp4`, `.ass`, `.srt` file or season folder onto **`translate_drag_and_drop.bat`**.
- Drag a `.mkv` / `.mp4` file onto **`extract_subs_drag_and_drop.bat`** to extract embedded subtitle tracks only.

**Command Line (`main.py`):**

```powershell
# Interactive translation of a video container
.\.venv\Scripts\python.exe main.py "episode_01.mkv"

# Non-interactive Master profile (Helium + selective Stage 2) with pure Polish honorifics
.\.venv\Scripts\python.exe main.py "episode_01.mkv" --profile master --no-honorifics --batch-size 30

# External subtitle file paired with its video for visual contact sheets, Whisper ASR and shot snapping
.\.venv\Scripts\python.exe main.py "episode_01.ass" --video "episode_01.mkv" --output "episode_01_pl.ass"

# Fast single-stage run without local Whisper ASR or Stage 2 verification
.\.venv\Scripts\python.exe main.py "episode_01.srt" --profile studio --no-whisper --no-verify

# Translate an entire season directory
.\.venv\Scripts\python.exe main.py "D:\Anime\Season_01" --profile master --no-honorifics
```

### Offline Validation & Test Suite

```powershell
# Run the modular offline unit test suite
.\.venv\Scripts\python.exe -m pytest tests/ -q

# Validate finished Polish subtitles against source subtitles and JSONL trace logs (offline)
.\.venv\Scripts\python.exe tools/audit_e1_gate.py --events "logs\episode_events.jsonl" --pl "episode_pl.ass" --en "episode.en.ass"
```

---

## License

MIT