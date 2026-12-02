# Raport wdrożenia — Standard 12.3.0

**Data:** 2026-12-02  
**Baza startowa (`T1`):** `766bc6b` (`Standard 12.2.9`)  
**Budżet API (`T9`/`T10`):** `0.00 PLN` (100% offline, bez wywołań LLM ani tłumaczeń odcinków)  
**Rejestr otwarty:** `OBS-45` zamknięte (`1 → 0`), domknięcie `10/10` elementów deterministycznych wynikających z Fazy 1 (`5/5` + test ślepy `2.5`: `0` fałszywych `GREEN`, `0` luk audytu, `OBS-40` `5/5` na `1693` liniach)

---

## 1. Sekwencja `5` atomowych commitów (`T11`) i granica `13` plików (`T8`)

| Commit | Hash | Zakres i cel | Zmodyfikowane / dodane pliki |
|---|---|---|---|
| **`[1/5]`** | `74d5ef0` | `OBS-45` (`en_text`, dłuższy klucz, wołacz/przypadek zależny tytułów), `OBS-43` RAM purge, `12.x-6` regiony `{\an5}`, `K3` telemetria `"heuristic"` | `glossary_manager.py`, `series_memory.py`, `typesetting_matcher.py`, `translator.py` |
| **`[2/5]`** | `72e8a82` | **`Z16-amendment #19`** (`_resolve_line_addressee`: `D2` prymat `scene_discourse` + `D1` izolacja torów `top`/`bottom`) oraz `G1` (`whisper_marker` 2-dowodowa bramka) | `translator.py` |
| **`[3/5]`** | `83e1692` | `K9` podwójny strażnik `CPL <= 42` (`F2` + wrapper bez sierot) oraz `OBS-42` rozszerzone `B2`/`K10` + izolacja torów `P1` | `translator.py`, `avt_formatter.py`, `tools/audit_e1_gate.py` |
| **`[4/5]`** | `bb77c88` | `G2` deduplikacja i ostrzeżenia `.srt` + poprawki bramki E1, narzędzia korpusu historycznego `W1–W3`, nakładka pamięciowa `G4` i `.gitignore` | `extract.py`, `translator.py`, `series_memory.py`, `tools/audit_e1_gate.py`, `tools/import_to_corpus.py`, `tools/verify_historical_corpus.py`, `.gitignore` |
| **`[5/5]`** | `HEAD` | `12` testów `Z1`-pure (`test_standard_12_3_0.py`), wpis `ARB-094` w `PROJECT_MEMORY.md` oraz niniejszy raport wdrożeniowy | `tests/test_standard_12_3_0.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.0.md` |

Łącznie w historii `766bc6b..HEAD` zmodyfikowano/dodano dokładnie **`13` dozwolonych plików (`T8`)**, z zachowaniem **`0 B` diffu (`T2–T5`)** na wszystkich `30/30` plikach chronionych `Z16`, `scene_discourse.py`, chronionych metodach `translator.py` (poza autoryzowanymi `2` zmianami `Z16-amendment #19` w `_resolve_line_addressee`) oraz `20/20` plikach `series_memory/*_bible.json`.

---

## 2. Zestawienie wdrożonych elementów (`10/10` + `OBS-45`)

1. **`OBS-45` (`glossary_manager.py`):** Obsługa parametru `en_text` w `apply_deterministic_overrides`, pierwszeństwo dopasowania dłuższego klucza (`longer-key containment/stem guard`) zapobiegające częściowemu rozbiciu złożonego tytułu przez krótszy wpis oraz ochrona form odmienionych po tytułach (`_TITULAR_VOC_OBLIQUE_WORDS`, `_ROYAL_STYLE_NOUNS`).
2. **`Z16-amendment #19` (`translator.py:_resolve_line_addressee`):** Zmiana (a) `D2`: wykorzystanie `scene_discourse.turns.target` przy pewności `>= 0.95` z blokadą kolizji międzytorowej; Zmiana (b) `D1`: izolacja torów `"top"` vs `"bottom"` (`_ev_track`) w pętlach wstecznych i progresywnych.
3. **`G1` (`translator.py:_arbitrate_speaker_gender`):** Przy `anon_ratio >= 0.5` lub pustym mówcy `whisper_marker` wymaga `2` niezależnych dowodów (granica morfologiczna zaimka JA + potwierdzające F0 `<= 165 Hz` / powtórne trafienie / męski mówca F1 bez sprzeczności akustycznej `> 240 Hz` lub żeńskich zaimków JA).
4. **`K9` (`translator.py` + `avt_formatter.py`):** `_compute_k9_cpl_bonus` oraz podpięcie `high_cpl_positions` i `obs40_max_cap` w `_select_hydrogen_phase2_candidates` (priorytet dla `OBS-40` `high_cps_positions`), plus ochrona poprawnych podziałów `<= 42` bez sierot i wymiana `> 42` na najlepszy podział `<= 42` w `avt_formatter.py`.
5. **`OBS-42` `B2`/`K10` + `P1` (`translator.py:_is_speaker_change_lowercase`, `tools/audit_e1_gate.py`):** Wykrywanie zmiany wypowiedzi/linii przy `...`/`…` (`gap > 1000 ms`, wielka litera EN — `B2`) oraz przejściu `Italics -> Default` tego samego mówcy z wielką literą EN (`K10`), z izolacją torów `top`/`bottom` (`P1`).
6. **`OBS-43` RAM Purge (`series_memory.py`):** Rozszerzenie czyszczenia wyłącznie w RAM (`_OBS43_ASCII_TRANS`, `_OBS43_LOC_GENERIC_RE`, `0 B` zapisu na dysku) o jedno- i wielowyrazowe byty lokacyjne/generyczne (`zamek`, `pałac`/`palac`, `sala`, `obszar`, `kraina`, `wieża`/`wieza`, `czarodziejka`/`czarodziejki`).
7. **`12.x-6` regiony (`typesetting_matcher.py`):** Rozszerzenie `_REGION_NOISE_WORDS` (`"ekran"`, `"plansza"`, `"planszy"`, `"kadr"`, `"kadru"`, `"napis"`, `"napisu"`) oraz mapowanie `"okladka"` / `"cover"` na `{\an5}`.
8. **`K3` telemetria (`translator.py`):** Przypisywanie źródła `"heuristic"` na gałęzi `"mówca_sceny="`/`"baza_wiedzy_scena="` przy braku zweryfikowanego mówcy P0 (z zachowaniem `"scene_female_only"` dla `baza_wiedzy_scena=żeńska`).
9. **`G2` sanityzacja `.srt` i poprawki bramki E1 (`extract.py`, `translator.py`, `tools/audit_e1_gate.py`):** `merge_adjacent_duplicate_srt_dialogues` (`max_gap_ms=150`) oraz `scan_en_quality_warnings` (`double_comma`, `unpaired_quote`, `ocr_artifact`, `stray_catchphrase_marker`) podpięte w `translator.py` dla `if not is_ass:`; korekta `.srt` `LINE_COUNT_MISMATCH` (`srt_split_extra` + `srt_dedup_extra`) i `le_entry is None` dla szyldów `{\an[135789]}` w `tools/audit_e1_gate.py`.
10. **Korpus historyczny `W1–W3` i nakładka `G4` (`tools/import_to_corpus.py`, `tools/verify_historical_corpus.py`, `series_memory.py`, `tools/audit_e1_gate.py`, `.gitignore`):** Deterministyczny importer i weryfikator korpusu `Artefakty/Tłumaczenia/` (w `.gitignore`) oraz lokalna nakładka `series_memory_overrides/` wczytywana wyłącznie do RAM (obsługa BOM `utf-8-sig`, `0 B` zmian w `*_bible.json`).

---

## 3. Wyniki weryfikacji przed commitem `[5/5]` (`0.00 PLN`)

| Zakres sprawdzenia | Wynik przed commitem `[5/5]` | Status |
|---|---|---|
| `verify_purity.py` (`Z1` AST / czystość meta-języka) | **`12/12 CZYSTY`** | **PASS** |
| `tests/test_standard_12_3_0.py` + `tests/test_hygiene.py` | **`24 passed in 5.60s`** (`12/12` + `12/12`) | **PASS** |
| Weryfikacje po commitach `[1/5]..[4/5]` | `[1/5]` `122 passed`; `[2/5]` `197 passed` + `check_z16_lock.ps1 -BaseRef 74d5ef0..HEAD` PASS; `[3/5]` `73 passed` + `test_system.py -k "formatter or obs_40"` `2 passed`; `[4/5]` `110 passed` + `verify_historical_corpus.py --corpus-root "Artefakty\Tłumaczenia"` `PASS` | **PASS** |

*Uwaga (`T11`): Finalna pełna weryfikacja `W1–W5` (`check_z16_lock.ps1`, pełny `pytest`, bramki CI, `verify_historical_corpus.py` oraz deterministyczne replaye `OBS-45` i `Sasaki S2-09`) zostaje uruchomiona bezpośrednio na finalnym `HEAD` natychmiast po zatwierdzeniu commitu `[5/5]` (bez tworzenia szóstego commitu).*

---

## 4. Kontrola zgodności z warunkami twardymi `T1–T14` (stan przed `W1–W5`)

| Warunek | Wymóg | Zrealizowano |
|---|---|---|
| `T1` | Baseline `766bc6b` | `TAK` (start z `766bc6b`) |
| `T2–T5` | `0 B` Z16 (poza Z16-#19 `_resolve_line_addressee`), `0 B` `scene_discourse.py`, `0 B` `*_bible.json` | `TAK` (`0 B` poza `Z16-#19`) |
| `T6–T7` | Brak `Z1` wycieków (`verify_purity.py`), `series_memory_overrides/` w `.gitignore` i tylko RAM | `TAK` |
| `T8` | Zamknięta lista `13` plików w `766bc6b..HEAD` | `TAK` |
| `T9–T11` | `0.00 PLN`, bez wywołań LLM, dokładnie `5` commitów `[1/5]..[5/5]` | `TAK` |
| `T12–T14` | `test_standard_12_3_0.py` (`12` testów `Z1`-pure) + replaye `OBS-45` / `Sasaki S2-09` na `HEAD` | W toku (`12/12 PASS`; finalne `W1–W5` po `[5/5]`) |
