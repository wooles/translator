# RAPORT WDROŻENIA STANDARD 12.2.7 (NAPRAWA ŹRÓDŁOWA `OBS-34..37` + `Z16-AMENDMENT #18` + BRAMKA `tools/audit_e1_gate.py`)

- **Data wdrożenia:** `2026-11-29`
- **Baza startowa (`main`):** `d9c18a1` (`d9c18a1f054655b295017e219daff7b23e184c6b` — `Standard 12.2.6 + S2`)
- **Status:** `FIXED IN 12.2.7 / AWAITING AUDIT` (rejestr `OBS-34..37` doprowadzony do **`0`** otwartych obserwacji po naprawach źródłowych; Faza 1 planu „Audyt Opcjonalny” wdrożona jako `tools/audit_e1_gate.py`)
- **Koszt API Gemini:** **`0.00 PLN`** (`0` wywołań sieciowych API; 100% deterministyczne testy i offline replay na zapisanych artefaktach)
- **Autoryzacja Z16:** **`Z16-amendment #18`** na `avt_linter.py:6701–6712` wewnątrz `EpisodeQualityGate.normalize_ass_tags_and_sign_layout`

---

## 1. Łańcuch 5 atomowych commitów i tabela 9 dozwolonych plików (`d9c18a1..HEAD`)

| Krok | Commit Hash | Opis atomowego commitu |
| :--- | :--- | :--- |
| `[1/5]` | `0353b99` | `fix(memory): 12.2.7 [1/5] — remove gender-biased ^young prefix rule, block reverse age-variant inheritance, and filter institutional nouns in H2 (OBS-35, OBS-37)` |
| `[2/5]` | `8e5976e` | `fix(pipeline): 12.2.7 [2/5] — add Honorific/Title Pleonasm & Case Guard in GlossaryManager, fix kusuriya canon keys, and protect \move/\an sign tags (OBS-34, OBS-36B)` |
| `[3/5]` | `0562018` | `fix(linter): 12.2.7 [3/5] — Z16-amendment #18: parenthesis-depth-aware ASS tag tokenizer in normalize_ass_tags_and_sign_layout (OBS-36A)` |
| `[4/5]` | `9d2767d` | `feat(audit): 12.2.7 [4/5] — add offline E1 gate script tools/audit_e1_gate.py and non-tautological Z1-pure tests (OBS-34..37)` |
| `[5/5]` | `HEAD` | `docs(release): 12.2.7 [5/5] — PROJECT_MEMORY (ARB-090, Z16-amendment #18, OBS-34..37 fixed, watch items updated) & Raport_wdrozenia_12.2.7` |

### Zamknięta lista zmodyfikowanych / utworzonych plików (dokładnie `9`)

| Nr | Ścieżka pliku | Zakres / Rola | Status izolacji Z16 / DEF-02 |
| :-: | :--- | :--- | :--- |
| 1 | `series_memory.py` | Naprawa źródłowa `OBS-35` + `OBS-37` | Poza Z16 / `0 B` poza zadaniem |
| 2 | `glossary_manager.py` | Systemowy `Honorific/Title Pleonasm & Case Guard` (`OBS-34`) | Poza Z16 |
| 3 | `manga_canon/kusuriya_no_hitorigoto.json` | Przywrócenie gołych kluczy imion + jawne klucze tytularne (`OBS-34`) | Kanon serii JSON (dozwolony) |
| 4 | `translator.py` | Helper `_apply_sign_region_prefix` chroniący `\move` / `\an` (`OBS-36B`) | **`0 B` diffu w `_resolve_line_addressee`** |
| 5 | `avt_linter.py` | Skaner tagów ASS zliczający głębokość nawiasów (`OBS-36A`) | **`Z16-amendment #18` ściśle w `L6701–6712`** |
| 6 | `tools/audit_e1_gate.py` | Nowa deterministyczna bramka offline E1 (`0.00 PLN`, `Z1`-pure) | Nowy plik narzędziowy |
| 7 | `tests/test_standard_12_2_7.py` | 6 nietautologicznych testów `Z1`-pure (`OBS-34..37` + E1) | Nowy plik testowy |
| 8 | `PROJECT_MEMORY.md` | Sekcja 1 + `ARB-090` + `Z16-amendment #18` + `OBS-34..37` + `watch items` | Dokumentacja |
| 9 | `Artefakty/Raport_wdrozenia_12.2.7.md` | Niniejszy raport wdrożenia | Nowy raport |

### Dowód bezwzględnej izolacji `0 B` diffu
- **29/30 pozostałych plików Z16:** `0 B` diffu (`verifier.py`, `client_factory.py`, `rules.py`, `test_system.py`, `verify_purity.py`, `pricing_guard.py`, `main.py`, `context_cache.py`, `series_memory/.onomastic_lexicon.json` oraz wszystkie **`20/20` plików `series_memory/*_bible.json`** na dysku).
- **`scene_discourse.py` (`DEF-02`):** `0 B` diffu (weryfikacja bez `-AllowSceneDiscourse`).
- **`translator.py:_resolve_line_addressee`:** `0 B` diffu (jedyne hunki w `translator.py` to definicja `_apply_sign_region_prefix` wokół `L3125` i jej wywołanie wokół `L11083`).
- **`avt_linter.py` poza `L6701–6712`:** `0 B` diffu (jedynie blok tokenizera w `EpisodeQualityGate.normalize_ass_tags_and_sign_layout`, z zachowaniem `attr_map` dla tagów statycznych i unikalnych kluczy `\t#idx` dla wielu animacji `\t(...)`).

---

## 2. Szczegóły napraw źródłowych (`OBS-34..37`), `Z16-amendment #18` i `tools/audit_e1_gate.py`

1. **`OBS-35` (`series_memory.py` — kaskadowe zatrucie płci przez `Young <Imię>`):**
   - Usunięto `|^young\s+` z detekcji `is_confirmed_male` (`L5734`), dzięki czemu neutralny wiekowo prefiks `Young ` nigdy samodzielnie nie promuje nieznanej postaci na `MALE`.
   - Zdefiniowano `_AGE_STATE_PREFIXES` (`young, old, child, little, kid, teen, adult, elder, baby, past, młody, młoda, stary, stara`); w `multi_token_p0` pomijane są warianty rozpoczynające się od prefiksu wiekowego (blokada wstecznego nadpisania `Young X -> X`).
   - Zablokowano nadpisywanie zweryfikowanej płci `P0` / `has_verified_gender` przeciwną płcią rodzica w pętli dziedziczenia oraz wdrożono jednokierunkowe dziedziczenie `X (P0) -> <AgePrefix> X` w `_inherit_age_variant_gender_from_base()` wywoływanym zarówno w `_sanitize_loaded_bible_in_ram()`, jak i `_reconcile_registry_gender_in_memory()`.
   - Dodano `"nałożnica"`, `"powiernica"`, `"małżonka"` do `FEMALE_TITLES`, reguł ról relacyjnych (z wyrównaniem `gender="FEMALE"` / `grammatical_gender="FEMININE"`) oraz `FEMALE_ROLE_NOUNS`.
2. **`OBS-37` (`series_memory.py` — fantomowe postacie z wielowyrazowych tytułów instytucjonalnych w operacji H2):**
   - W sekcji *0d. Propagacja aliasów i płci z terminology i glossary* dodano `_INSTITUTIONAL_TITLE_NOUNS` oraz dynamiczny zbiór `locational_glossary_tokens`.
   - Całkowicie pomijana jest automatyczna rejestracja tokenów z fraz opisowych typu *„Pani `<Instytucji>`”*, a każdy kandydat `c_tok` musi przejść przez filtr `_INSTITUTIONAL_TITLE_NOUNS`, `locational_glossary_tokens` i `not self.is_non_character_entity(c_tok)`. Prawdziwe imiona po tytule (np. *„Cesarzowa Selene”*) nadal rejestrują się bez przeszkód.
3. **`OBS-34` (`glossary_manager.py`, `manga_canon/kusuriya_no_hitorigoto.json`):**
   - W `GlossaryManager.apply_deterministic_overrides` dodano systemowy `Honorific/Title Pleonasm & Case Guard` (`HONORIFIC_TITLE_PREFIX_STEMS`, `_NON_ADJECTIVAL_WORDS`, `_OBLIQUE_RELATIONAL_BEFORE`, `_OBLIQUE_PREPOSITIONS`). Dla wpisów typu `src -> "<Prefiks> <src>"` przed podstawieniem sprawdzany jest znormalizowany kontekst przed dopasowaniem (ze stripowaniem spacji, `\N` oraz `{...}`): obecność rdzenia tytułu/honoryfikatywu, określenia przymiotnikowego w przypadku zależnym lub apozycji z przyimkiem/przecinkiem blokuje wklejenie mianownikowego prefiksu. Zwykłe zamiany słownikowe działają w 100% bez zmian.
   - W `manga_canon/kusuriya_no_hitorigoto.json` przywrócono gołym imionom mapowanie tożsamościowe (`"Gyokuyou": "Gyokuyou"`, `"Lihua": "Lihua"`, `"Ah-Duo": "Ah-Duo"`, `"Lishu": "Lishu"`) oraz dodano jawne klucze tytularne (`Consort ...`, `Empress Gyokuyou`, `Lady ...`, `Concubine Lishu`).
4. **`OBS-36B` (`translator.py` — eksport napisów ekranowych z `\move` / `\an`):**
   - Wydzielono funkcję `_apply_sign_region_prefix(ts_prefix_applied, item_region, target_style=None)`, która wykrywa jawne `\pos`, `\move`, `\org` oraz `\an[1-9]` i zwraca oryginalny prefiks bez wstrzykiwania `{\an8}` ani usuwania istniejącego wyrównania, zachowując obsługę `item_region` dla napisów niepozycjonowanych.
5. **`OBS-36A` (`avt_linter.py:6701–6712` — `Z16-amendment #18`):**
   - W `EpisodeQualityGate.normalize_ass_tags_and_sign_layout` *(adnotacja: metoda w `avt_linter.py` zdefiniowana jest w klasie `EpisodeQualityGate`, nie `AVTLinter`)* płaski regex `\([^)]*\)` ucinający zagnieżdżone `\clip(...)` wewnątrz `\t(...)` zastąpiono skanerem zliczającym głębokość nawiasów (`paren_depth == 0`) i przydzielającym unikalne klucze `\t#idx` dla wielu animacji `\t(...)`.
6. **`tools/audit_e1_gate.py` (Faza 1 planu „Audyt Opcjonalny”):**
   - Deterministyczne CLI (`--events`, `--pl`, `--en`, `--json`, kody wyjścia `0=GREEN`, `2=AMBER-SPOT`, `1=RED`) oraz funkcja `evaluate_episode_e1(events_path, pl_path, en_path)` sprawdzająca 9 reguł `RED` (`LINE_COUNT_MISMATCH`, `HTML_TAG_LEAK`, `FLASH_FALLBACK`, `HIGH_ANONYMOUS_RATIO`, `F0_FEMININE_CONFLICT`, `GENDER_1P_MISMATCH` z ochroną form czasu teraźniejszego na `-am` i rzeczowników narzędnikowych na `-łem`, `DOUBLE_OR_BROKEN_TITLE`, `UNBALANCED_ASS_PARENS`, `PROFILER_BIBLE_GENDER_CONTRADICTION`) i 7 reguł `AMBER-SPOT` (`CPL_OVER_42`, `CPS_OVER_22`, `ORPHAN_LINE_BREAK`, `BAD_ELLIPSIS`, `DOUBLE_NEWLINE`, `NONHUMAN_PERSONAL_FORM`, `MODERATE_ANONYMOUS_RATIO`).

---

## 3. Obowiązkowy Audyt 5 Warstw (`CORNERSTONE.md` Prawo 12)

| Warstwa | Zakres w potoku | Zmiana i niezmiennik w `12.2.7` | Weryfikacja |
| :---: | :--- | :--- | :--- |
| **W1** | `profiler.py`, `metadata.py`, `speaker_diarizer.py` | `0 B` diffu — `EpisodeProfiler` zachowuje czyste ekstrakcje P0; `audit_e1_gate.py` wykrywa sprzeczności `profile_prepass` vs `series_bible` oraz konflikty `F0 <= 135 Hz` | Replay *Kusuriya-56* wykrył `Ah-Duo: profiler=FEMALE vs bible=MALE` i brak fałszywych konfliktów w *Tensei S3-10* |
| **W2** | `series_memory.py`, `scene_discourse.py` | Naprawa źródłowa `OBS-35` i `OBS-37` w `SeriesBible`; bezwzględne `0 B` diffu w `scene_discourse.py` (`DEF-02`) | `tests/test_series_memory.py` `91 passed`; `test_standard_12_2_7.py` `OBS-35/37` PASS |
| **W3** | `translator.py`, `glossary_manager.py`, `manga_canon/kusuriya_no_hitorigoto.json` | Systemowy `Honorific/Title Pleonasm & Case Guard` w `GlossaryManager` + poprawa kanonu *Kusuriya* (`OBS-34`) + `_apply_sign_region_prefix` (`OBS-36B`); `0 B` w `_resolve_line_addressee` | `73 passed` w `test_translator` + `11.2.28` + `12.0.0`; replay `0/17` korupcji w *Kusuriya-56* |
| **W4** | `avt_linter.py`, `verifier.py`, `pricing_guard.py` | `Z16-amendment #18` ściśle w `avt_linter.py:6701–6712` (`OBS-36A`); `0 B` diffu w pozostałych 29/30 plikach Z16 | `tests/test_avt_linter.py` `59 passed`; `check_z16_lock.ps1` PASS; `ASS#1–2` zbalansowane |
| **W5** | `tests/test_standard_12_2_7.py`, `tools/audit_e1_gate.py`, bramki CI/CD | 6 nietautologicznych testów `Z1`-pure + deterministyczna bramka offline E1 (`0.00 PLN`) | `6/6 PASSED`; `4/4` bramki CI/CD PASS; `audit_diff.ps1` `VICTORY CONFIRMED` |

---

## 4. Offline Replay (`0.00 PLN`) na zapisanych logach i napisach

1. **`OBS-34` (*Kusuriya no Hitorigoto - 56*, `17` zidentyfikowanych linii `ASS#12, 29, 45, 48, 191, 198, 227, 229, 267–270, 307, 318, 325–327`):**
   - Przepuszczenie czystych polskich kandydatów przez `GlossaryManager.apply_deterministic_overrides` z zaktualizowanym kanonem `manga_canon/kusuriya_no_hitorigoto.json`:
   - Wynik: **`0/17` uszkodzeń** (zero podwojonych lub złamanych przypadkowo tytułów), **`0`× `CPL > 42`** (`max_cpl=40`), **`0`× `CPS > 22`** (`max_cps=18.4`).
2. **`OBS-35` & `OBS-37` (*Kusuriya no Hitorigoto - 56*, dane z `events.jsonl` ładowane do `SeriesBible` w pamięci RAM/tmp bez zapisu do repozytorium):**
   - Stan przed naprawą w logu: `Ah-Duo = MALE`, `Young Ah-Duo = MALE`, obecne fantomy `['Domu', 'Werigrysu']`.
   - Stan po `_sanitize_loaded_bible_in_ram()`: `Ah-Duo == FEMALE`, `Young Ah-Duo == FEMALE`, relacja `Lishu -> Ah-Duo` zawiera `[KOBIETA (Adresat)`, **`0` fantomów `Domu` / `Werigrysu`** przy obecności `"Madam": "Pani Domu Werigrysu"` i `"Verdigris House": "Dom Werigrysu"` w glosariuszu.
3. **`OBS-36A` & `OBS-36B` (*Kusuriya no Hitorigoto - 56*, źródłowe `EN[0]`, `EN[1]`, `EN[53]`):**
   - `ASS#1` i `ASS#2` po `EpisodeQualityGate.normalize_ass_tags_and_sign_layout`: zbalansowana liczba nawiasów `(` == `)`, pełne zachowanie zagnieżdżonego `\t(773,4485,\clip(210,15,430,44))` i `\t(400,4902,\clip(210,15,430,44))`.
   - `ASS#54` (`{\an2\fs22\bord2\3c&HFFFFFF&\move(212,214,260,358)}Li`) po `_apply_sign_region_prefix(..., item_region="bottom_left")`: zachowane `\an2` oraz `\move(212,214,260,358)`, brak wymuszonego `{\an8}`.
4. **Weryfikacja `tools/audit_e1_gate.py` na artefaktach produkcyjnych i replice w tmp:**
   - **Stare artefakty *Kusuriya no Hitorigoto - 56* (`d9c18a1`):** `E1 GATE: RED (exit_code=1) | RED=23 | AMBER-SPOT=2 | Dialogues PL=333/EN=333 | max_CPS=23.08 | max_CPL=43` (wykryte wszystkie oczekiwane klasy: `PROFILER_BIBLE_GENDER_CONTRADICTION` dla `Ah-Duo`, `5`× `GENDER_1P_MISMATCH`, `2`× `UNBALANCED_ASS_PARENS` na `ASS#1–2`, `15`× `DOUBLE_OR_BROKEN_TITLE`, `2`× `AMBER-SPOT` na `ASS#229` i `ASS#325`).
   - **Skorygowana replika *Kusuriya no Hitorigoto - 56* w katalogu tymczasowym (`12.2.7`):** `E1 GATE: GREEN (exit_code=0) | RED=0 | AMBER-SPOT=0 | Dialogues PL=333/EN=333 | max_CPS=21.33 | max_CPL=42`.
   - **Artefakty *Tensei Kizoku S3 - 10*:** `E1 GATE: AMBER-SPOT (exit_code=2) | RED=0 | AMBER-SPOT=1 | Dialogues PL=387/EN=387 | max_CPS=23.89 | max_CPL=39` — dokładnie **`1`** flaga: `CPS_OVER_22` na `ASS#364: 23.9 CPS (43ch/1.80s) | wszystko to dowodzi, jak bardzo się przyda!`.

---

## 5. Wyniki testów, bramek CI/CD i audytu diffu (`d9c18a1..HEAD`)

| Sprawdzenie | Komenda | Dokładny zaobserwowany wynik |
| :--- | :--- | :--- |
| Nowe testy `12.2.7` | `.\.venv\Scripts\python.exe -m pytest tests/test_standard_12_2_7.py -v` | **`6 passed in 3.21s`** (`6/6 PASSED`) |
| Testy `SeriesBible` | `.\.venv\Scripts\python.exe -m pytest tests/test_series_memory.py -q` | **`91 passed in 15.63s`** |
| Testy `AVTLinter/EQG` | `.\.venv\Scripts\python.exe -m pytest tests/test_avt_linter.py -q` | **`59 passed in 108.76s`** |
| Pełny katalog `tests/` | `.\.venv\Scripts\python.exe -m pytest tests/ -q` | **`562 passed, 4 failed in 290.58s`** — `562/562` testy kodu i wszystkich standardów `PASS`; `4` porażki wyłącznie w `tests/test_hygiene.py::test_t10_6_2_prompt_files_present` z powodu pre-existing usunięcia historycznych plików `Artefakty/Prompt_10.2..10.5` w roboczym working copy przed startem `12.2.7` |
| Szybki `test_system.py` | `.\.venv\Scripts\python.exe -m pytest test_system.py -m "not slow" -q` | **`1 failed, 70 passed, 153 deselected in 25.93s`** (`1` znany pre-existing `FAIL`: `TEST 81` `test_batch_coalescence_ssot_prompt_and_cot_streamlining_guard @ L6394` wobec Z16-zamrożonego `verifier.py`) |
| Bramka czystości AST | `.\.venv\Scripts\python.exe verify_purity.py` | **`12/12 PASS`** (`ZERO INSTANCJI I ZERO ŁAT`) |
| Bramka 8 poprawek | `.\.venv\Scripts\python.exe verify_8_fixes.py` | **`8/8 PASS`** |
| Bramka 12 punktów | `.\.venv\Scripts\python.exe verify_12_fixes.py` | **`12/12 PASS`** |
| Bramka Ultimate | `.\.venv\Scripts\python.exe verify_ultimate_pipeline.py` | **`15/15 PASS`** |
| Blokada Z16 i DEF-02 | `powershell -ExecutionPolicy Bypass -File .\tools\check_z16_lock.ps1 -BaseRef "d9c18a1..HEAD" -AllowZ16Amendment "avt_linter.py:6701-6712"` | **`EXIT 0 / PASS`** (`0 B` poza autoryzowanym `avt_linter.py:6701-6712`) |
| Audyt śledczy AST | `powershell -ExecutionPolicy Bypass -File .\audit_diff.ps1 -BaseRef "d9c18a1"` | **`VICTORY CONFIRMED -- KOD CZYSTY I UOGOLNIONY`** (`4/4 PASS`) |

---

## 6. Hotfix 12.2.7a (zamknięcie `DEF-12.2.7-1` i `DEF-12.2.7-2` na bazie `8f545d8`)

- **Commity (`8f545d8..HEAD`):**
  - `[1/2]` `a2bd8c8`: `fix(pipeline): 12.2.7a [1/2] — normalize \N/ASS tags before title guard in GlossaryManager and isolate speaker segment in audit_e1_gate F0 check (DEF-12.2.7-1, DEF-12.2.7-2)`
  - `[2/2]` `HEAD`: `docs(release): 12.2.7a [2/2] — update ARB-090 in PROJECT_MEMORY & Raport_wdrozenia_12.2.7 with DEF-12.2.7-1/2 fixes and clean 566+ test run`
- **Zamknięta lista 5 plików (`8f545d8..HEAD`):** `glossary_manager.py`, `tools/audit_e1_gate.py`, `tests/test_standard_12_2_7.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.2.7.md` (`0 B` diffu na wszystkich `30/30` plikach chronionych Z16 w tym `avt_linter.py`, `0 B` w `scene_discourse.py`, `translator.py`, `series_memory.py` i `manga_canon/*.json`).
- **Zmiany w kodzie (`git diff --stat 8f545d8..HEAD` dla `[1/2]`):** `glossary_manager.py | 2 +-`, `tools/audit_e1_gate.py | 6 +++-`, `tests/test_standard_12_2_7.py | 79 +++++++++++` (`3 files changed, 85 insertions(+), 2 deletions(-)`).
  1. **`DEF-12.2.7-1` (`glossary_manager.py:336`):** W `_sub_target(m)` pełna normalizacja znaczników `\N`/`\n` i bloków `{...}` w całym `raw_before` (`re.sub(r"(?:\\[Nn]|\{[^}]*\})", " ", raw_before).rstrip()`) zapobiega sklejaniu `N` ze słowem tytułu (np. `\NMałżonki`, `\NGenerała`, `\NKsiężniczkę`, `{\i1}Małżonki`).
  2. **`DEF-12.2.7-2` (`tools/audit_e1_gate.py:344–349`):** W detekcji `F0_FEMININE_CONFLICT` sprawdzany jest wyłącznie pierwszy segment mówcy (`first_seg = tel_upper.split("|", 1)[0]` z wymogiem `"MÓWCA"/"MOWCA"` oraz `"KOBIETA"/"FEMININE"/"FEMALE"`), co eliminuje fałszywe alarmy na parach mówca `MASCULINE` → adresat `FEMININE`.
- **Weryfikacja i offline replay (`12.2.7a`, `0.00 PLN`):**
  - Przywrócenie brakujących plików historycznych `Artefakty/Prompt_10.2_minimalizacja_filarow.md`, `Artefakty/Prompt_10.3_dopelnienie_filarow.md`, `Artefakty/Prompt_10.4.md`, `Artefakty/Prompt_10.5.md` w kopii roboczej przed pełnym testem higieny.
  - `.\.venv\Scripts\python.exe -m pytest tests/test_standard_12_2_7.py -v` → **`7 passed in 3.97s`** (`7/7 PASSED`)
  - `.\.venv\Scripts\python.exe -m pytest tests/ -q` → **`567 passed in 283.58s`** (**`0 failed`**)
  - `4/4` bramki CI/CD (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`) → **`PASS`**
  - `tools/check_z16_lock.ps1 -BaseRef "8f545d8..HEAD"` → **`EXIT 0 / PASS`** (bez `-AllowZ16Amendment`)
  - `tools/check_z16_lock.ps1 -BaseRef "d9c18a1..HEAD" -AllowZ16Amendment "avt_linter.py:6701-6712"` → **`EXIT 0 / PASS`**
  - `audit_diff.ps1 -BaseRef "8f545d8"` → **`VICTORY CONFIRMED -- KOD CZYSTY I UOGOLNIONY`**
  - **Offline replay (`0.00 PLN`):**
    * `GlossaryManager.apply_deterministic_overrides` ze starym słownikiem bare-name (`{"Gyokuyou": "Małżonka Gyokuyou", "Lihua": "Małżonka Lihua", "Ah-Duo": "Małżonka Ah-Duo", "Lishu": "Małżonka Lishu"}`) na wszystkich `17` liniach *Kusuriya-56* (w tym `ID 28` / `ASS#29` `\NMałżonki Ah-Duo.`): **`0/17` uszkodzeń**.
    * `tools/audit_e1_gate.py`: *Kusuriya-56* → **`RED`** (`exit_code=1`, `23 RED`, `2 AMBER-SPOT`), *Tensei Kizoku S3-10* → **`AMBER-SPOT`** (`exit_code=2`, `1` flaga `ASS#364: 23.9 CPS`), archiwalny log *Chitose-kun P2-07* (sprzed `12.2.5`) → **`0` fałszywych `F0_FEMININE_CONFLICT`** na liniach `Mówca: SAKU (MASCULINE) | Adresat: HARU (FEMININE)` *(pozostałe `14` trafień w archiwalnym logu to linie `HARU (FEMININE)` / `YUZUKI (FEMININE)` bez pola `speaker_gender_source` wprowadzonego dopiero w `12.2.5`)*.
