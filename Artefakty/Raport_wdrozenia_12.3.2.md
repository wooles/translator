# Raport wdrożenia — Standard 12.3.2 (Zamknięcie `9/9` pozycji z Fazy 3, `OBS-48 CLOSED`, aktywacja operacyjna tarczy `1/10`)

**Data:** 2026-12-11  
**Baza startowa (`BaseRef`):** `675c9ac` (Standard `12.3.1a`, zamrożony baseline Fazy 3)  
**Finalny baseline produkcyjny (`HEAD` silnika):** `670cd4d`  
**Budżet API:** **`0,00 PLN`** (`100%` deterministyczne, offline, zero wywołań LLM)  
**Status:** **ZAMKNIĘTY I CERTYFIKOWANY (`9/9` commitów, `662/662` testów PASS, `OBS=0`, tarcza `1/10` operacyjna)**

---

## 1. Metryka Standardu `12.3.2`

| Metryka | Wartość |
|---|---|
| Baza startowa → finalny baseline silnika | `675c9ac` (`12.3.1a`) → **`670cd4d`** (`12.3.2`) |
| Liczba pozycji i commitów kodowych | **`9 / 9`** atomowych commitów (`#7 → #9 → #2 → #5 → #1 → #8 → #3 → #4 → #6`) |
| Zakres diffu (`675c9ac..670cd4d`) | **`17` plików** (`8` modułów silnika/bramki + `9` nowych pakietów testowych), **`+6 331 / -255`** linii |
| Testy automatyczne (`pytest tests/ -q`) | **`662 passed, 0 failed`** (`620 → 662`, **`+42`** nowe testy `Z1-pure`) |
| Bramka `Z16` (`30/30` plików chronionych) | **`PASS` — `0 B diff`** (bez `-AllowZ16Amendment`) |
| Bramka `DEF-02` (`scene_discourse.py`) | **`PASS` — `0 B diff`** (bez `-AllowSceneDiscourse`) |
| Zasada `Zero-Cosmetic` (`series_memory/*_bible.json`) | **`PASS` — `0 B diff`** (sanityzacja wyłącznie w RAM) |
| Czystość kodu `Z1` (`verify_purity.py`) | **`PASS` — `12/12` bramek (`100% CZYSTY`)** |
| Korpus historyczny (`verify_historical_corpus.py`) | **`PASS` — `1/1 CERTIFIED GREEN` (`0 regressions`), `G4 drifts=0`** |
| Rejestr `OBS` | **`0`** (`OBS-48`: `OPEN → CLOSED` @ `4a4daa6`) |
| Koszt API całego wdrożenia | **`0,00 PLN`** |
| Tryb operacyjny po wdrożeniu | **Powrót do `Poziomu A + B` + tarcza anty-dryfowa `1/10` (`0/10`)** |

---

## 2. Tabela atomowych commitów (`675c9ac..670cd4d`)

| Kolejność | Pozycja | Commit | Zmienione pliki (`+ / -`) | Pakiet testowy (`Z1-pure`) | `Z16` / `DEF-02` / `Z1` |
|---:|---|---|---|---|---|
| **1** | **`#7`** | `4a4daa6` | `avt_formatter.py`, `scene_snapper.py`, `translator.py`, `tools/audit_e1_gate.py` + test (`+707/-7`) | `tests/test_standard_12_3_2_obs48.py` (`5/5`) | `0 B` / `0 B` / `PASS` |
| **2** | **`#9`** | `9365214` | `whisper_disambiguator.py`, `translator.py`, `tools/audit_e1_gate.py` + test (`+1353/-55`) | `tests/test_standard_12_3_2_disambig.py` (`5/5`) | `0 B` / `0 B` / `PASS` |
| **3** | **`#2`** | `16fd62f` | `metadata.py`, `series_memory.py`, `translator.py` (`+4`) + test (`+783/-59`) | `tests/test_standard_12_3_2_ext_gender.py` (`5/5`) | `0 B` / `0 B` / `PASS` |
| **4** | **`#5`** | `95c4036` | `series_memory.py` + test (`+891/-72`) | `tests/test_standard_12_3_2_aliases.py` (`5/5`) | `0 B` / `0 B` / `PASS` |
| **5** | **`#1`** | `b958749` | `translator.py` + test (`+555/-0`) | `tests/test_standard_12_3_2_b5.py` (`5/5`) | `0 B` / `0 B` / `PASS` |
| **6** | **`#8`** | `c82dd14` | `style_matrix.py`, `translator.py`, `series_memory.py`, `tools/audit_e1_gate.py` + test (`+598/-22`) | `tests/test_standard_12_3_2_pack8.py` (`4/4`) | `0 B` / `0 B` / `PASS` |
| **7** | **`#3`** | `58a9720` | `tools/audit_e1_gate.py` + test (`+543/-18`) | `tests/test_standard_12_3_2_gate_virility.py` (`5/5`) | `0 B` / `0 B` / `PASS` |
| **8** | **`#4`** | `67d4fc2` | `style_matrix.py`, `translator.py` + test (`+301/-21`) | `tests/test_standard_12_3_2_pack4.py` (`3/3`) | `0 B` / `0 B` / `PASS` |
| **9** | **`#6`** | `670cd4d` | `translator.py` + test (`+605/-6`) | `tests/test_standard_12_3_2_k15_subgroup.py` (`5/5`) | `0 B` / `0 B` / `PASS` |

---

## 3. Specyfikacja wdrożonych mechanizmów (`#7 → #6`)

1. **`#7` (`4a4daa6`) — Zamknięcie `OBS-48`: pass-through `0-touch` wektorów ASS `\p[1-9]` + `[RED] VECTOR_DRAWING_CORRUPTED`**
   - Kanoniczny detektor `ASS_VECTOR_DRAWING_RE` (`r"\{[^}]*\\p[1-9]\d*(?=[\\}])"`) oraz `is_ass_vector_drawing(text)` w `avt_formatter.py`.
   - Bezwzględny pass-through `0-touch` w 5 punktach potoku: (P1) wykluczenie z `_deduplicate_episode_signs` przed F1/F2, (P2) rekompozycja `1:1` z kotwicą `_vector_drawing_verbatim`, (P3) bypass w `avt_formatter.split_subtitle_syntactically` i blokada przesuwania `start`/`end` w `scene_snapper.py`, (P4) tarcza restytucji po `EpisodeQualityGate` (przed `eqg_diffs`, `0 B diff` w `avt_linter.py`) oraz bypass w `synchronize_ass_event_metadata_and_styles` / `split_oversized_ass_events`, (P5) wykluczenie z `_auto_ingest_episode_to_tm`.
   - Reguła `[RED] VECTOR_DRAWING_CORRUPTED` w `tools/audit_e1_gate.py` (przed `_is_sign_or_song_event`), wykrywająca 4 tryby uszkodzeń (`line_break_in_vector_payload`, `missing_p0_closer`, `vector_text_mutated`, `vector_drawing_missing`) z fallbackiem czasowo-payloadowym w oknie `<= 5000 ms`.
   - Weryfikacja na korpusie: `ep03` (`7/7` `RED` → `0` po naprawie `1:1`), `ep05` (`12/12` `RED` → `0` po naprawie `1:1`) — łącznie `19/19` linii `\p1`.

2. **`#9` (`9365214`) — `EN Ambiguous Pronoun & Number Disambiguator` (`#9a–#9e`)**
   - **`#9a`:** Wydzielenie 3. os. lm. (`aitsura`, `koitsura`, `soitsura`, `karera`, `kanojora` + zapisy JP) do `THIRD_PERSON_PLURAL_MARKERS`, oczyszczenie `PLURAL_MARKERS` z 3. os. lm. i gołego `tachi`/`たち`/`達`/`domo`/`ども`/`共`, ochrona kanji `"皆": r"皆(?!無|既|殺)"` i ujednolicenie dopasowań `_match_jp_token`.
   - **`#9b`:** 5-stopniowa kaskada disambiguacji EN `you`/`your`/imperatyw/`we`/`they` w `translator.py`: (P1) JP audio ground truth + propagacja liczby w ciągłej turze mówcy (`_propagate_turn_addressee_number`, `<= 4500 ms`), (P2) jawne znaczniki EN (`your futures`, ochrona `you all(?! right)`), (P3) detektor `is_generic_impersonal_you`, (P4) dyada głosowa z odfiltrowaniem monologów `*/I`, (P5) adnotacja `Liczba_2os: AMBIGUOUS` pod `📡 TELEMETRIA:` bez naruszania kontraktu `format_dry_telemetry_tag`.
   - **`#9c`:** Reguła `[AMBER-SPOT] NUMBER_2P_MISMATCH` w `tools/audit_e1_gate.py` z parsowaniem `scene_discourse.turns` oraz białą listą `-cie` (`ep04_675c9ac`: `ASS#363` wykryte, `0` FP na `7` dualach/pluralach).
   - **`#9d`:** Strażnik pauzy `> 8000 ms` po wielokropku u tego samego mówcy (`ep04 ASS#239` przy `13 250 ms`, brak regresji na `6470 ms` w `test_standard_12_3_0.py`) + `_strip_spurious_leading_ellipsis_on_speaker_change`.
   - **`#9e`:** Deterministyczne usuwanie nadmiarowych nawiasów `(...)` na pozycjonowanych napisach `\pos`/`\move` bez nawiasów w EN (`16` w `ep04` + `14` w `ep05` = `30` napisów).

3. **`#2` (`16fd62f`) — Przebudowa `ExternalGenderResolver` (`metadata.py`, `series_memory.py`, `translator.py`)**
   - `Page(page: 1, perPage: 10) { characters(search: $search) }` z kompatybilnością wsteczną legacy `Character` i niezmienionymi nagłówkami HTTP.
   - `HTTP 404` wyłączone z Circuit Breakera; pre-filtr `is_unresolvable_role` blokujący role bezimienne/techniczne (`0` HTTP); pierwszeństwo lokalnej obsady `anilist_meta` w pamięci RAM (`0 B diff` na dysku).

4. **`#5` (`95c4036`) — Sanityzacja aliasów `SeriesBible` w RAM (`series_memory.py`, `Zero-Cosmetic`)**
   - Czarna lista `POISONED_SINGLE_WORD_ALIASES` (`no`, `right`, `left`, `person`, `haha`, `dragon` itd.) + `_is_possessive_kinship_label`.
   - Rozszerzone `_inherit_age_variant_gender_from_base` + izolacja wariantów wieku (`LITTLE`/`YOUNG <NAME>`) w `_sanitize_aliases_in_ram` i `_rebuild_actor_aliases_index` + usunięcie auto-`self.save()` z `_sanitize_loaded_bible_in_ram()` (`0 B diff` na dysku).

5. **`#1` (`b958749`) — Strażnik `B5` (`you all right` false-plural guard w `translator.py`)**
   - Post-topologiczna naprawa `_repair_false_plural_you_all_right_topology` (`0 B diff` w `scene_discourse.py`) zerująca fałszywy plural z `"Are you all right?"` i przywracająca pojedynczego adresata z poprzedzającego wołacza (`<= 4500 ms`) lub dyady (`<= 3500 ms`).

6. **`#8` (`c82dd14`) — Pakiet kalibracyjny `#8a–#8d`**
   - (`#8a`) `Overlap` → `DIALOGUE_TOP`/`DIALOGUE_BOTTOM`; (`#8b`) `_enforce_locked_glossary_with_cps_guard(..., max_cps=22.0)`; (`#8c`) fallback sluga `G4` `<Slug>_TV.json ↔ <Slug>.json` + synchronizacja wariantów wieku w bramce (`ep05 ASS#467` i `ep03 ASS#60` → `0` FP); (`#8d`) `_strip_inflected_jp_honorifics` usuwający odmienione honoryfikatory (`-chana`/`-chanie`/`-chanowi`/`-chanem`).

7. **`#3` (`58a9720`) — Kalibracja `PLURAL_VIRILITY_CONFLICT` w `tools/audit_e1_gate.py`**
   - Wykluczenie mówcy `MALE` ze zbioru słuchaczy w 2. os. lm. (`-łyście`/`-łybyście`): `Chii_Fuyo/ep10_675c9ac` `2 → 0` FP (`ASS#20`, `#275`), przy zachowaniu detekcji `D6` (*Kusuriya `ASS#308`*) i `D9` (*Sasaki `ASS#21`*).

8. **`#4` (`67d4fc2`) — Tarcza `ALL CAPS` po EQG + ochrona `italics {\an8}` (`style_matrix.py`, `translator.py`)**
   - (`#4a`) `_restore_all_caps_signs_after_eqg` (`0 B diff` w `avt_linter.py`); (`#4b`) `italics`/`flashback`/`thoughts`/`internal`/`monologue` z `{\an8}` jako `DIALOGUE_TOP` (z pierwszeństwem znaków `Sign Italics`/`EPTITLE`) + `_SONG_STYLE_RE`.

9. **`#6` (`670cd4d`) — Kalibracja `K15` (`D9`) dla podgrupy żeńskiej w `translator.py`**
   - Detektor `_is_exclusive_female_subgroup_we` (Sygnały A1/A2/A3) + Sygnał B (`>= 3` zweryfikowane kobiety → neutralizacja wymuszania `VIRILE` do `None` + podpowiedź `🧭 Podgrupa 1. os. lm.`), z pełnym zachowaniem `D9` dla układu `2K + 1M` (`19/19 PASS` w `test_standard_12_3_1.py`).

---

## 4. Kontrakty twarde (`675c9ac..670cd4d`)

| Bramka / Kontrakt | Polecenie weryfikacyjne | Wynik na `670cd4d` |
|---|---|---|
| `Z16` (`30/30` plików chronionych) | `powershell -ExecutionPolicy Bypass -File .\tools\check_z16_lock.ps1 -BaseRef "675c9ac..HEAD"` | **`PASS`** (`0 B diff`, bez `-AllowZ16Amendment`) |
| `DEF-02` (`scene_discourse.py`) | jw. | **`PASS`** (`0 B diff`, bez `-AllowSceneDiscourse`) |
| `Zero-Cosmetic` (`series_memory/*_bible.json`) | `git diff --stat 675c9ac..HEAD` + testy RAM `5a–5d` | **`PASS`** (`0 B diff`) |
| `Z1` (`Zero-Literal`, czystość AST) | `.\.venv\Scripts\python.exe verify_purity.py` | **`PASS`** (`12/12`, `100% CZYSTY`) |
| Pełna regresja jednostkowa i E2E | `.\.venv\Scripts\python.exe -m pytest tests/ -q` | **`662 passed, 0 failed`** (`284.36s`) |
| Korpus historyczny + `G4` | `.\.venv\Scripts\python.exe tools\verify_historical_corpus.py --corpus-root "Artefakty\Tłumaczenia"` | **`PASS`** (`1/1 CERTIFIED GREEN`, `14 LEGACY`, `drifts=0`) |

---

## 5. Rejestr `OBS`

| ID | Opis | Stan przed `12.3.2` | Stan po `12.3.2` | Zamknięcie |
|---|---|---|---|---|
| **`OBS-48`** | Korupcja wektorów rysowania ASS `\p1` (`\N` w payloadzie, `\bord0 → \bord3`, ścięte `{\p0}` + brak detekcji w bramce) | `OPEN` (`ep03` ×7, `ep05` ×12) | **`CLOSED`** | Commit `4a4daa6` (`#7`), zweryfikowane `19/19` linii `\p1` `1:1` z `.en.ass` + `[RED] VECTOR_DRAWING_CORRUPTED` |

**Łączna liczba otwartych `OBS`: `0`.**

---

## 6. Tarcza anty-dryfowa `1/10` i powrót do `Poziomu A + B`

- Warunek formalny aktywacji tarczy został spełniony w Fazie 3 (`5/5` odcinków, `0` krytycznych fałszywych `GREEN`: `1/1 GREEN` z `0 L1` + `0/4 AMBER` z `L1`).
- Wraz z zamknięciem `12.3.2 @ 670cd4d` tarcza `1/10` przechodzi w **stan operacyjny (`0/10`)**.
- **Tryb produkcyjny od pierwszego odcinka na `670cd4d`:** `GREEN` → Mini-Audyt Celowany (`Poziom A`) + inkrementacja tarczy (`10.` `GREEN` → pełny audyt 5-warstwowy); `AMBER-SPOT` → spot-check `±3` linie (`Poziom B`); `RED` / nowa seria / `Ep01` / `.srt` → pełny audyt 5-warstwowy.

---

## 7. Kolejka addytywna `13.x`

- **`B6` / `G3`** (kontaktówki `ffmpeg 2×2` z nadrukiem `L#id` na cięciach scenicznych `2P`/`lm.`, szacowany koszt `+0,04–0,12 PLN/odcinek`): zaplanowane **addytywnie** po pierwszym odcinku produkcyjnym na baseline `670cd4d`.

---

## 8. Wnioski empiryczne z zamkniętej Fazy 3 (`5/5` @ `675c9ac`, `Zero-Cosmetic`)

| Odcinek (`02+`) | Linie | Czas | Koszt netto (`gr/l`, vs Std) | Bramka `12.3.1a` | Defekty (`L1 / L2 / L3`) | Kohorta |
|---|---:|---:|---:|---|---|---|
| `1/5` *Hyouken S2 - 10* | `403` | `16m 54s` | `4,60 PLN` (`1,14 gr/l`, `0,0%`) | `AMBER-SPOT` (`0R / 1A` FP) | `0 / 0 / 1` | `LEGACY` |
| `2/5` *Chii Fuyo - 10* | `391` | `15m 47s` | `2,29 PLN` (`0,59 gr/l`, `-50,4%`) | `AMBER-SPOT` (`0R / 3A` FP) | `0 / 3 / 5` | `LEGACY` |
| `3/5` *Boukyaku Battery - 03* | `470` | `14m 19s` | `3,04 PLN` (`0,65 gr/l`, `-40,2%`) | `AMBER-SPOT` (`0R / 3A`) | `1` (`OBS-48`) / `6` / `4` | `LEGACY` |
| `4/5` *Boukyaku Battery - 04* | `368` | `10m 20s` | `2,47 PLN` (`0,67 gr/l`, `-45,7%`) | `GREEN` (`0R / 0A`) | `0 / 4 / 4` | `LEGACY` |
| `5/5` *Boukyaku Battery - 05* | `488` | `15m 21s` | `2,47 PLN` (`0,51 gr/l`, `-49,3%`) | `AMBER-SPOT` (`0R / 2A`) | `1` (`OBS-48`) / `5` / `4` | `LEGACY` |
| **RAZEM (`5/5`, `3` serie)** | **`2 120`** | **`72m 41s`** | **`14,87 PLN` (`0,70 gr/l`, `-37,3%`)** | **`1 GREEN`, `4 AMBER`, `0 RED`** | **`2× OBS-48` / `18× L2` / `18× L3`** | **`5/5 LEGACY`** |

1. **Stabilność Flex + `Hydrogen`:** `0/80` zejść na Flash (`51` retry), średni koszt `2,97 PLN/odcinek` (ostatnie 4 odcinki z Flexem: `2,57 PLN` / `0,60 gr/l`, `-46,3%`, rekord `0,51 gr/l`).
2. **Płeć gramatyczna `1P/2P/lm.`:** `0` błędów na wszystkich `2 120` liniach Fazy 3.
3. **Domknięcie źródłowe w `12.3.2`:** oba incydenty `L1` (`2× OBS-48`, `19× \p1`) i powtarzalne klasy `L2`/`L3` zamknięte deterministycznie w `670cd4d` za `0,00 PLN`.
