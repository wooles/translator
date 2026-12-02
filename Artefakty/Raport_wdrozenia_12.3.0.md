# Raport wdrożenia — Standard 12.3.0 (`[1/6]..[6/6]`)

**Data:** 2026-12-02  
**Baza startowa (`T1`):** `766bc6b` (`Standard 12.2.9`)  
**Budżet API (`T9`/`T10`):** `0.00 PLN` (100% offline, bez wywołań LLM ani tłumaczeń odcinków)  
**Rejestr otwarty:** `OBS-45` zamknięte (`1 → 0`), domknięcie `10/10` elementów Fazy 1 oraz poprawek audytowych `F1 + F2 + F3` (`Commit [6/6]`)

---

## 1. Sekwencja `6` atomowych commitów (`T11`) i granica `13` plików (`T8`)

| Commit | Hash | Zakres i cel | Zmodyfikowane / dodane pliki |
|---|---|---|---|
| **`[1/6]`** | `74d5ef0` | `OBS-45` (`en_text`, dłuższy klucz, wołacz/przypadek zależny tytułów), `OBS-43` RAM purge, `12.x-6` regiony `{\an5}`, `K3` telemetria `"heuristic"` | `glossary_manager.py`, `series_memory.py`, `typesetting_matcher.py`, `translator.py` |
| **`[2/6]`** | `72e8a82` | **`Z16-amendment #19`** (`_resolve_line_addressee`: `D2` prymat `scene_discourse` + `D1` izolacja torów `top`/`bottom`) oraz `G1` (`whisper_marker` 2-dowodowa bramka) | `translator.py` |
| **`[3/6]`** | `83e1692` | `K9` podwójny strażnik `CPL <= 42` (`F2` + wrapper bez sierot) oraz `OBS-42` rozszerzone `B2`/`K10` + izolacja torów `P1` | `translator.py`, `avt_formatter.py`, `tools/audit_e1_gate.py` |
| **`[4/6]`** | `bb77c88` | `G2` deduplikacja i ostrzeżenia `.srt` + poprawki bramki E1, narzędzia korpusu historycznego `W1–W3`, nakładka pamięciowa `G4` i `.gitignore` | `extract.py`, `translator.py`, `series_memory.py`, `tools/audit_e1_gate.py`, `tools/import_to_corpus.py`, `tools/verify_historical_corpus.py`, `.gitignore` |
| **`[5/6]`** | `cd9cc63` | `12` testów `Z1`-pure (`test_standard_12_3_0.py`), wpis `ARB-094` w `PROJECT_MEMORY.md` oraz raport wdrożeniowy `12.3.0` | `tests/test_standard_12_3_0.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.0.md` |
| **`[6/6]`** | `HEAD` | **`F1 + F2 + F3`**: zawężenie `B2`/`K10`, korekta progu `Z16-#19` (`>= 0.90`), guard `CERTIFIED_REGRESSION`, `Chitose P2-08 CERTIFIED GREEN`, `4` nowe testy `Z1`-pure (`16/16`) i aktualizacja docs | `translator.py`, `tools/audit_e1_gate.py`, `tools/verify_historical_corpus.py`, `tests/test_standard_12_3_0.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.0.md` |

Łącznie w `766bc6b..HEAD` zmodyfikowano/dodano dokładnie **`13` dozwolonych plików (`T8`)**, z zachowaniem **`0 B` diffu (`T2–T7`)** na `30/30` plikach chronionych `Z16`, `scene_discourse.py`, 4 pozostałych chronionych funkcjach `translator.py` oraz `20/20` plikach `series_memory/*_bible.json`.

---

## 2. Zestawienie wdrożonych elementów (`10/10` + `OBS-45` + `F1/F2/F3`)

1. **`OBS-45` (`glossary_manager.py`):** Parametr `en_text`, dopasowanie dłuższego klucza (`longer-key containment/stem guard`) i strażnik tytułów (`_TITULAR_VOC_OBLIQUE_WORDS`, `_ROYAL_STYLE_NOUNS`).
2. **`Z16-amendment #19` + `F2` (`translator.py:_resolve_line_addressee`):** Zmiana `(a)` `D2`: nadrzędność `scene_discourse.turns.target` przy **`conf >= 0.90`** (zgodne z `0.90` w zamrożonym `scene_discourse.py:L2690/L2724`, z blokadą kolizji międzytorowej); Zmiana `(b)` `D1`: izolacja torów `"top"` vs `"bottom"` (`_ev_track`).
3. **`F1` zawężenie `B2`/`K10` (`translator.py:_is_speaker_change_lowercase`, `tools/audit_e1_gate.py`):**
   - `B2` wyzwala się wyłącznie przy `not has_known_pair or spk_prev != spk_curr` (usuwa fałszywe flagi na `Chitose-08 #67`, `Kusuriya-56 #226`, `Boukyaku-02 #123/#204`, `Sasaki-09 #161`; zachowuje `MGRP-09 #265`).
   - `K10` wymaga pełnego zdania EN (`>= 2` wyrazy alfanumeryczne, brak końcowego `...`/`…`, niebędącego spójnikiem `And`/`But`/`Or`/`So` — usuwa `Kusuriya-56 #13`; zachowuje `Sasaki-09 #254` oraz ochronę pasm `P1` na `Chii Fuyo-08 #72/#115` i `Boukyaku-02 #25`).
4. **`F3` (`tools/verify_historical_corpus.py`, lokalny `manifest.json`, `tests/test_standard_12_3_0.py`):** Jawny raport kohort `CERTIFIED` (`GREEN` vs `regressions`) i `LEGACY`, wypisanie `[CERTIFIED_REGRESSION]` + flag i zwrot `exit_code != 0` przy flagach `AMBER-SPOT`/`RED` na `CERTIFIED`, ustawienie `Chitose_kun_P2/ep08_766bc6b` na `CERTIFIED` (`GREEN`, `RED=0, AMBER=0`) oraz rozszerzenie testów do `16` testów `Z1`-pure.
5. **Pozostałe elementy `12.3.0` (`G1`, `K9`, `OBS-43`, `12.x-6`, `K3`, `G2`, `W1–W3`, `G4`):** Bez zmian regresem względem `[1/6]..[5/6]`.

*Uwaga dot. dysku lokalnego (`Kusuriya-56`):* Dla *Kusuriya no Hitorigoto - 56* lokalnie w repozytorium istnieje wyłącznie zapis logu `logs/hitorigoto_ASW__Kusuriya_no_Hitorigoto_-_56__1080p_HEVC__422F4E79__extracted_20261130_221258_events.jsonl` (na dysku `E:\Kusuriya no Hitorigoto` znajdują się wyłącznie odcinki `01–55`). Replay pośredni z `events.jsonl` na `[6/6]` potwierdza `0` flag `LOWERCASE_AFTER_SENTENCE_END` (zarówno `#13`, jak i `#226` zostały wyeliminowane).

---

## 3. Wyniki weryfikacji przed commitem `[6/6]` (`0.00 PLN`)

| Sprawdzenie | Wynik | Status |
|---|---|---|
| `verify_purity.py` (`Z1` AST / meta-język) | **`12/12 CZYSTY`** | **PASS** |
| `tests/test_standard_12_3_0.py` + `tests/test_hygiene.py` | **`28 passed in 7.72s`** (`16/16` + `12/12`) | **PASS** |
| `verify_historical_corpus.py --corpus-root "Artefakty\Tłumaczenia"` | **`CERTIFIED` (`1/1 GREEN`: `Chitose_kun_P2/ep08_766bc6b`), `LEGACY` (`4`), `drifts=0`, `exit 0`** | **PASS** |
| Replay `W5` z realnym `SeriesBible("Sasaki to Pii-chan 2nd Season")` | **`ASS#23 -> Yoshikawa (Mężczyzna)`**, **`ASS#83 (conf=0.9) -> Sasaki (Mężczyzna)`** | **PASS** |
| Poprzedni pełny `tests/` na `cd9cc63` (`[5/5]`) | `591 passed in 303.12s (0 failed)` | **PASS** |

*Po zatwierdzeniu commitu `[6/6]` uruchomiono pełny pakiet weryfikacji końcowej (`git log`, `git diff`, `check_z16_lock`, `audit_diff`, `verify_purity`, `pytest tests/ -q`, `verify_historical_corpus`, `W4`, `W5`, surowy `git diff 766bc6b..HEAD`) na finalnym `HEAD`.*

---

## 4. Kontrola zgodności z warunkami twardymi `T1–T15`

| Warunek | Wymóg | Stan przy `[6/6]` |
|---|---|---|
| `T1–T6` | Start `cd9cc63`, `0 B` Z16 (`avt_linter.py` nietknięty), `0 B` `scene_discourse.py`, `0 B` `*_bible.json`, `0` wycieków `Z1` | **TAK** |
| `T7` | `Z16-#19` wyłącznie `(a)` `conf >= 0.90` + `(b)` izolacja torów; `0 B` w 4 chronionych funkcjach `translator.py` | **TAK** |
| `T8` | Zamknięta lista dokładnie `13` plików w `766bc6b..HEAD` | **TAK** |
| `T9–T11` | `0.00 PLN`, brak tłumaczeń/pusha, `1` commit naprawczy `[6/6]` (`6` łącznie w `766bc6b..HEAD`) | **TAK** |
| `T12–T15` | `16/16 test_standard_12_3_0.py`, `tests/` `>= 595 PASSED`, `W4/W5 PASS`, `CERTIFIED = 100% GREEN` i `0` fałszywych flag na 9 liniach | Finalne potwierdzenie na `HEAD` po `[6/6]` |
