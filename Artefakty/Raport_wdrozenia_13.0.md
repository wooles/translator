# Raport wdrożenia — Standard 13.0 (Faza `13.x`: Pricing Gemini 4 + Systemowa Warstwa Niepewności/Pokrycia + B6/G3 Agresywne `C+`)

**Data:** 2026-12-12  
**Baza startowa (`BaseRef`):** `8eab182` (Standard `12.3.2` @ `35bfd0c` + pre-patch `cacheControl: OFF`)  
**Finalny baseline silnika (`HEAD` kodowy):** `35318c3`  
**Priorytet architektoniczny:** **Eliminacja błędów > koszt odcinka** (Wariant `B+C+`)  
**Budżet API wdrożenia:** **`0,00 PLN`** (`100%` deterministyczne testy offline; koszt operacyjny `13.x-2` w produkcji: `+0,10–0,30 PLN/odc.`)  
**Status:** **ZAMKNIĘTY I CERTYFIKOWANY (`5/5` commitów, `685/685` testów PASS, `Z16 #21` PASS, `DEF-02=0 B`, `Z1=12/12`)**

---

## 1. Metryka Standardu `13.0` (`8eab182..35318c3`)

| Metryka | Wartość |
|---|---|
| Baza startowa → finalny baseline silnika | `8eab182` → **`35318c3`** |
| Kolejność i liczba commitów kodowych | **`5 / 5`** (`13.x-1` → `13.x-4a` → `13.x-4b` → `13.x-4c` → `13.x-2`) |
| Zakres plików kodowych i testowych | **`12` plików** (`7` modułów silnika/bramki + `5` nowych pakietów testowych `Z1-pure`) |
| Testy automatyczne (`pytest tests/ -q`) | **`685 passed, 0 failed`** (`666 → 685`, **`+19`** nowych testów `Z1-pure`) |
| Bramka `Z16` (`30/30` plików chronionych) | **`PASS`** — autoryzowany **`Z16-amendment #21`** (wyłącznie `pricing_guard.py`, `verifier.py`); pozostałe `28/30` = **`0 B diff`** (`558c454..35318c3` = `0 B diff` bez flag!) |
| Bramka `DEF-02` (`scene_discourse.py`) | **`PASS` — `0 B diff`** (bez `-AllowSceneDiscourse`) |
| Zasada `Zero-Cosmetic` (`series_memory/*_bible.json`) | **`PASS` — `0 B diff`** |
| Czystość kodu `Z1` (`verify_purity.py`) | **`PASS` — `12/12` bramek (`100% CZYSTY`)** |
| Korpus historyczny (`verify_historical_corpus.py`) | **`PASS` — `1/1 CERTIFIED GREEN` (`0 regressions`, `total=16`), `G4 drifts=0`** |
| Polityka kontroli jakości po `13.0` | **Tarcza anty-dryfowa `1/5` (`0/5`) + `4` automatyczne triggery pełnego audytu 5-warstwowego** |
| Cel liczbowy w produkcji (mierzalny) | **`< 1%`** linii z jakimkolwiek defektem, **`< 0,1%`** z `L1`/`L2`, **`0` `L1`** (monitorowane przez `COVERAGE_SUMMARY`) |

---

## 2. Motywacja systemowa (analiza 5 wymiarów po *Kusuriya - 59* @ `8eab182`)

Audyt produkcyjny #1 na bazie `8eab182` (*Kusuriya no Hitorigoto - 59*, `ACCEPT WARUNKOWY`) oraz pomiar pokrycia na `5` pełnych przebiegach (`1 851` zdarzeń, `1 401` linii mówionych, `355` linii EN `2P`) wykazały, że źródłem powtarzalnych defektów nie był brak reguł, lecz **ciche znikanie niepewności (*Silent Uncertainty Drop*)**:
- **`47,6%`** linii EN `you/your*` (`169/355`) nie miało etykiety `Adresat:` w telemetrii (`57` z `conf=0,0` + `91` wyciętych przez `OBS-13c < 0,90`),
- **`42,9%`** polskich czasowników 2. os. lp. (w `Kusuriya - 59`: `100%` = `0/2`) znajdowało się w ślepej plamie bramki `GENDER_2P_MISMATCH`,
- **`91,5%`** linii `2P` nie otrzymywało podpowiedzi `a3_tv_hint`, a bramka miała `0%` pokrycia dla dryfu rejestru `T-V` (`pan/pani → ty`),
- jednoliterowy zaimek angielski `"I—"` (`PL#122`) uruchamiał fałszywy `ALL CAPS` (`is_sign=True` + `{\an5}JA...`).

Standard `13.0` zastępuje punktowe łatanie architekturą **`uncertainty-first` + wizyjną weryfikacją `2×2` (`B+C+`)**.

---

## 3. Tabela atomowych commitów (`8eab182..35318c3`)

| Kolejność | Etap | Commit | Zmienione pliki (`+ / -`) | Pakiet testowy (`Z1-pure`) | Kontrakt `Z16` / `DEF-02` |
|---:|---|---|---|---|---|
| **1** | **`13.x-1`** | `558c454` | `pricing_guard.py`, `verifier.py` + test (`+429/-12`) | `tests/test_standard_13_x_1_pricing.py` (`5/5`) | `Z16 #21` (`2/30`), `DEF-02 = 0 B` |
| **2** | **`13.x-4a`** | `3a2d12e` | `tools/audit_e1_gate.py` + test (`+991/-22`) | `tests/test_standard_13_x_4a_coverage_gate.py` (`3/3`) | `0 B` / `0 B` |
| **3** | **`13.x-4b`** | `f930367` | `profiler.py`, `translator.py` + test (`+1728/-21`) | `tests/test_standard_13_x_4b_uncertainty.py` (`4/4`) | `0 B` / `0 B` |
| **4** | **`13.x-4c`** | `ffd18cb` | `style_matrix.py`, `translator.py` + test (`+235/-9`) | `tests/test_standard_13_x_4c_allcaps_guard.py` (`3/3`) | `0 B` / `0 B` |
| **5** | **`13.x-2`** | `35318c3` | `contact_sheet_builder.py`, `translator.py` + test (`+830/-0`) | `tests/test_standard_13_x_2_contact_sheets.py` (`4/4`) | `0 B` / `0 B` |

---

## 4. Specyfikacja wdrożonych mechanizmów

### 4.1. `13.x-1` (`558c454`) — Gotowość na Gemini 4 Paid Cache Writes (`2027-01-12`, `Z16-amendment #21`)
- **`pricing_guard.py`:** dodano `GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE = date(2027, 1, 12)`, `GEMINI_4_CACHE_WRITE_MULTIPLIER = 1.25` oraz `PricingGuard.is_gemini4_paid_cache_writes_active(as_of_date=None)` (z obsługą override `.env` `GEMINI4_PAID_CACHE_WRITES`). Rozliczanie `1.25x` na zapisach cache aktywuje się deterministycznie od `2027-01-12` wyłącznie dla modeli Gemini 4 / Hydrogen (z obsługą jawnego `cache_write_tokens` / `cache_write_token_count`, `flex_cache_write`, konserwatywnego fallbacku `1.25x` oraz wyłączenia przy `cache_control_mode="OFF"`). Modele Gemini 3 pozostają bez zmian.
- **`verifier.py`:** dodano symetryczny 2-liniowy przełącznik `.env` `GEMINI_CACHE_CONTROL_F2` (domyślnie `"auto"` — bez zmiany dotychczasowego zachowania F2) oraz bezpieczny odczyt `cache_write_token_count` / `cache_creation_input_tokens` z `usage_metadata`.

### 4.2. `13.x-4a` (`3a2d12e`) — Metryka pokrycia i strażniki ślepych plam w `tools/audit_e1_gate.py`
- **`[INFO] COVERAGE_SUMMARY`:** raportuje `1P_gender_cov`, `2P_gender_cov`, `2P_blind` (z rozbiciem `conf0`/`obs13c_suppressed`) oraz `TV_hint_cov` w `result["coverage_summary"]`, `metrics["coverage_summary"]` i na stdout pod `[INFO] HEALTH_SUMMARY:` (bez wpływu na status/exit_code).
- **`[AMBER-SPOT] UNVERIFIED_2P_GENDER`:** wykrywa niezweryfikowane rodzajowe formy 2. os. lp. (w tym tryb przypuszczający `żebyś/gdybyś/abyś/obyś/jakbyś + ... + -ł/-ła`) na ślepych liniach bez `Adresat:` w mieszanych scenach nie-DYAD (z ochroną spójnego `sd_slot` `conf >= 0.80` i lokalnej diady `±15 s`). Na historycznym `Kusuriya - 59` wykryła precyzyjnie **`PL#172`** i **`PL#175`**.
- **`[AMBER-SPOT] TV_REGISTER_DRIFT`:** wykrywa przeskok `pan/pani → ty` (`a3_formal`, `formal_pair`, `sole_formal_speaker`) z ochroną `generic you`, form formalnych i mówców o mieszanych relacjach. Na historycznym `Kusuriya - 59` wykryła dokładnie **`PL#80, #83, #88, #89`** (`0` FP na `Basen`/`Jinshi`).

### 4.3. `13.x-4b` (`f930367`) — Warstwa Niepewności, `Entity-Mention Cast Enrichment` i `Cross-Batch Sticky T-V`
- **`profiler.py`:** `EpisodeProfiler.enrich_sequences_with_entity_mentions(...)` (RAM-only) dopisuje do `dramatic_sequences[i].characters_present` zweryfikowane antroponimy z `SeriesBible` wspomniane w tekście EN sekwencji, chroniąc `female_only_scene` przed wzmianką o nieobecnym mężczyźnie spoza okna `boundary_grace_ms`.
- **`translator.py`:**
  - `_collect_local_addressee_candidates(...)` buduje listę kandydatów z lokalnego okna (`mentioned_nearby` z uwzględnieniem `italics` → `recent_speaker` → `sequence_cast`) wraz z zachowaniem słabej hipotezy `OBS-13c` (`0.80 <= conf < 0.90`, etykieta `hipoteza_niska`).
  - Zamiast cichego wycięcia `OBS-13c`, F1 otrzymuje pod `📡 TELEMETRIA:` linię `🧭 Adresat_2os: UNCERTAIN (kandydaci w oknie: ...)` (bez naruszania czystości `format_dry_telemetry_tag`), a F2 otrzymuje tag `[CHECK_2P_GENDER: ...]`.
  - Automatyczna eskalacja `L1` do F2: szkice z niepewną formą 2. os. lp. (`unverified_2p_gender`) lub dryfem formalnego `T-V` (`tv_register_drift`) otrzymują `is_crit=True`, bonus `+p90_weight` i priorytet `0` (ochrona przed wyparciem z F2).
  - `Cross-Batch Sticky T-V Memory` (`_resolve_sticky_tv_directive`) utrzymuje formalny rejestr `pan/pani` ponad granicą paczek i po przerywnikach trzecich osób (ścieżka bezpośrednia `conf >= 0.90` → sticky w sekwencji i `<= 45 s` nad granicą → fallback `sole_formal_speaker`, z ochroną jawnego wołacza do innej postaci).

### 4.4. `13.x-4c` (`ffd18cb`) — Structural Invariant `ALL CAPS` (wchłonięte `13.x-3`)
- Kanoniczny detektor `is_structural_all_caps_sign(...)` w `style_matrix.py`, zsynchronizowany z `translator.py` (`detect_event_visual_type` i `_deduplicate_episode_signs`): wyklucza jednoliterowy zaimek angielski `"I"` z interpunkcją (`"I—"`, `"I..."`, `"I?!"`) oraz 1-literowe kwestie w stylu dialogowym / z nazwanym aktorem bez tagów przestrzennych znaku, zachowując 100% prawdziwych plansz `ALL CAPS` i 1-literowych szyldów (`Sign` / `SIGN` / `\pos`).

### 4.5. `13.x-2` (`35318c3`) — `B6`/`G3` Agresywne `C+`: Kontaktówki `ffmpeg 2×2` z nadrukiem `L#id`
- Nowy moduł `contact_sheet_builder.py` (sterowany `.env`: `ENABLE_CONTACT_SHEET_2P=true`, `CONTACT_SHEET_2P_MAX_SHEETS=4` → do `16` klatek `2P` na paczkę):
  - `select_2p_contact_sheet_targets(...)` w trybie agresywnym **`C+`** wybiera **wszystkie** nie-monologowe, nie-generyczne linie `2P` w scenach mieszanych niezależnie od `target_confidence`, gwarantując priorytet `0` dla `uncertain_2p_mixed`.
  - `build_2x2_contact_sheets(...)` montuje arkusze `960×540` JPEG `2×2` z wysokokontrastową etykietą `L#<id> [<speaker>]` na każdym kadrze, natychmiast usuwa klatki pośrednie i bezpiecznie degraduje przy błędzie pojedynczej klatki.
  - `format_contact_sheet_prompt_index(...)` dopisuje indeks wizyjny **wyłącznie na końcu `prompt_text`** (po dynamicznych liniach paczki, z 100% zachowaniem *Stable Prefix Contract* dla Prompt Cache).

---

## 5. Kontrakty twarde i walidacja końcowa (`8eab182..35318c3`)

| Bramka / Kontrakt | Polecenie weryfikacyjne | Wynik na `35318c3` |
|---|---|---|
| `Z16` (`#21` + pozostałe `28/30`) | `check_z16_lock.ps1 -BaseRef "8eab182..HEAD" -AllowZ16Amendment @('pricing_guard.py','verifier.py')` oraz `-BaseRef "558c454..HEAD"` (bez flag) | **`PASS`** (`Z16_RC=0`, `0 B diff` poza `#21`) |
| `DEF-02` (`scene_discourse.py`) | jw. | **`PASS`** (`0 B diff`, bez `-AllowSceneDiscourse`) |
| `Zero-Cosmetic` (`*_bible.json`) | `git diff --stat 8eab182..HEAD` | **`PASS`** (`0 B diff`) |
| `Z1` (`verify_purity.py`) | `.\.venv\Scripts\python.exe verify_purity.py` | **`PASS`** (`12/12 CZYSTY`) |
| Pełna regresja (`pytest`) | `.\.venv\Scripts\python.exe -m pytest tests/ -q` | **`685 passed, 0 failed`** (`300.04s`) |
| Korpus historyczny + `G4` | `.\.venv\Scripts\python.exe tools\verify_historical_corpus.py --corpus-root "Artefakty\Tłumaczenia"` | **`PASS`** (`1/1 CERTIFIED GREEN`, `15 LEGACY`, `drifts=0`) |

---

## 6. Stan operacyjny po wdrożeniu Standardu `13.0`

- **Tarcza anty-dryfowa:** **`1/5` (`0/5`)** + `4` automatyczne triggery pełnego audytu 5-warstwowego (`RED`, `UNVERIFIED_2P_GENDER`, `TV_REGISTER_DRIFT`, pierwszy odcinek po wdrożeniu `13.x-4`/`13.x-2`).
- **Następny krok:** pierwszy odcinek produkcyjny na bazie `35318c3` z pełnym audytem 5-warstwowym, weryfikującym na żywo `COVERAGE_SUMMARY`, realny koszt i skuteczność kontaktówek `2×2` (`B6`/`G3`) oraz cel liczbowy (`< 1%` defektów, `< 0,1%` `L1`/`L2`, **`0` `L1`**).
