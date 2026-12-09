# Raport wdrożenia — Standard 12.3.1 (Wydanie naprawcze po Fazie 2)

**Data:** 2026-12-09  
**Baza startowa:** `103c6ca` (`Standard 12.3.0`, Faza 2 zamknięta `5/5`)  
**Budżet API:** `0.00 PLN` (100% offline, deterministyczny kod i testy Z1-pure, zero wywołań LLM)  
**Rejestr otwarty (`OBS-46`, `OBS-47`):** **`2 → 0`** (`0` otwartych obserwacji klasy `L1`)  
**Autoryzacja architektoniczna:** Wariant 1 zatwierdzony przez Operatora — formalny **`Z16-amendment #20`** z `-AllowZ16Amendment` ograniczony ściśle do `avt_linter.py:_run_phase_7_hygiene` i `verifier.py:verify_batch`.

---

## 1. Sekwencja `5` atomowych commitów (`103c6ca..HEAD`) i zamknięta lista `8` plików (`T8`)

| Commit | Hash | Zakres i cel | Zmodyfikowane / dodane pliki |
|---|---|---|---|
| **`[1/5]`** | `3ee1956` | `K15` (`DramaticSequence` guard `D6`/`D8`/`D9` w F1/F2) + `K13` (dwukierunkowe `OBS-42` w `_is_speaker_change_lowercase`) | `translator.py` |
| **`[2/5]`** | `5ce4668` | **`OBS-46`** (strip `\{\i1}`/`\{\i0}` z `\`, ochrona `\Nie`, `[RED] STRAY_BACKSLASH`) + **`OBS-47`** (naprawa `\N\t`/`\N\r`/`\N\b`/`\N\f` w F1/F2 `json.loads` i post-parse z wpisem diagnostycznym) — **`Z16-amendment #20`** | `translator.py`, `verifier.py`, `avt_linter.py`, `tools/audit_e1_gate.py` |
| **`[3/5]`** | `bb86713` | `K14` (whitelista rzeczowników `-ałem`/`-łem` + przyimki narzędnikowe w `audit_e1_gate.py`) + `K16` (granice słów `(?<!\w)...(?!\w)` w glosariuszu i scorerze F2) | `tools/audit_e1_gate.py`, `translator.py` |
| **`[4/5]`** | `8c0ec79` | `K12` (sufit `max_cps=22.0` w `snap_subtitles_to_shot_cuts`) + `K17` (wycofanie `\N` przed przyimek/spójnik przy przesunięciu nazwy własnej z polskimi wielkimi literami) | `avt_formatter.py`, `avt_linter.py`, `translator.py`, `tools/audit_e1_gate.py` |
| **`[5/5]`** | `HEAD` | `19` nietautologicznych testów Z1-pure (`tests/test_standard_12_3_1.py`), wpis `ARB-096` w `PROJECT_MEMORY.md` oraz raport wdrożenia `12.3.1` | `tests/test_standard_12_3_1.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.1.md` |

Łącznie zmodyfikowano/utworzono dokładnie **`8` plików listy `T8`** (`episode_quality_gate.py` pominięte jako nieistniejące — klasa `EpisodeQualityGate` jest zdefiniowana w `avt_linter.py`).  
Bezwzględne **`0 B` diffu** w `103c6ca..HEAD` zachowano na: `scene_discourse.py` (`DEF-02`), `translator.py:_resolve_line_addressee` (`Z16-amendment #19`), pozostałych `28/30` plikach chronionych Z16 oraz wszystkich `20/20` bazach `series_memory/*_bible.json`.

---

## 2. Audyt 5 warstw i wdrożone naprawy źródłowe (`8/8`)

1. **Warstwa 1–2 (Topologia sceny i dyskursu w `translator.py` — `K15`):** `_apply_k15_dramatic_sequence_telemetry_guard` spina telemetrię F1 (`_prepare_batch_prompt`) i F2 (`pass1_items` / `telemetry_tag`) z aktywną sekwencją `DramaticSequence`:
   - `D6`: w mieszanej sekwencji (`female_only_scene == False`) ze zweryfikowanym `MALE` w `characters_present` usuwa sztuczne `Adresat: Grupa Kobiet` i wymusza `Grupa_2os_lm: VIRILE`.
   - `D8`: w ścisłej dyadzie (`topology_type == "DYAD"`, `2` uczestników) blokuje eskalację sceny do `POLYLOGUE` i `Grupa_2os_lm: VIRILE`, utrzymuje `Scena: DYAD` i odzyskuje potwierdzonego rozmówcę z `SeriesBible` także wtedy, gdy wcześniejszy fallback wygenerował generyczną kategorię sceny.
   - `D9`: w mieszanym polilogu przy wzorcach `we/we'd/we'll/we're/we've/our/us` wymusza `Grupa_1os_lm: VIRILE` bez usuwania indywidualnego adresata kobiety.
   - `female_only_scene == True`: zachowuje pełne `NON_VIRILE`.
2. **Warstwa 3 (Kontrakt F1/F2 i glosariusz — `K13`, `K16`, `OBS-47` F1):**
   - `K13`: dwukierunkowe `OBS-42` (`Default/Main ↔ Italics/Flashback_Italics`) po zakończeniu zdania `.`/`!`/`?` lub zmianie warstwy `Flashback`, bez fałszywych flag na kontynuacjach po przecinku/wielokropku w tym samym stylu i z izolacją pasm `top`/`bottom`.
   - `K16`: granice słów `(?<!\w)...(?!\w)` w `_term_preserved_in_candidate`, `enforce_locked_glossary_terms` (z bezpieczną fleksją krótkich rzeczowników PL blokującą kolizję `"aut"` vs `"autobus"`), przypinaniu F1 i scorerze F2 `canonical_glossary_term`.
   - `OBS-47` F1: naprawa `\\N\t`/`\\N\r`/`\\N\b`/`\\N\f` przed `json.loads` i w `sanitize_sub_text`.
3. **Warstwa 4 (`Z16-amendment #20` w `verifier.py` i `avt_linter.py` + `avt_formatter.py` — `OBS-46`, `OBS-47`, `K12`, `K17`):**
   - `verifier.py:verify_batch`: naprawa `\\N\t`/`\\N\r`/`\\N\b`/`\\N\f` przed `json.loads` oraz post-parse przywracanie znaków kontrolnych po `\N` przed normalizacją końców linii i zachowanie wpisu diagnostycznego `[OBS-47: przywrócono znak kontrolny po \N]` mimo późniejszego `normalize_phase2_line_and_reason`.
   - `avt_linter.py:_run_phase_7_hygiene`: phonotaktyczny guard `\N` + samogłoska dla polskich wyrazów (`\Nie`, `\Nikt`, `\Na`, `\No`) przed strippingiem `^\\N+`, czyszczenie wiszących `\` poza `{...}`, oraz `K17` (wycofanie `\N` przed osierocony przyimek/spójnik po przesunięciu terminu wielowyrazowego).
   - `avt_formatter.py:snap_subtitles_to_shot_cuts`: sufit `max_cps = 22.0` blokujący skracające dociągnięcia cięć scen powyżej `22.0 CPS`.
4. **Warstwa 5 (Bramka offline i testy `Z1`-pure — `audit_e1_gate.py`, `tests/test_standard_12_3_1.py`):**
   - `tools/audit_e1_gate.py`: reguła `[RED] STRAY_BACKSLASH` (`OBS-46`) + whitelista rzeczowników `-ałem`/`-łem` i przyimki narzędnikowe w `GENDER_1P_MISMATCH` (`K14`).
   - `tests/test_standard_12_3_1.py`: `19` nietautologicznych testów `Z1`-pure (`19/19 PASSED` przed commitem `[5/5]`).

---

## 3. Weryfikacja przed Commitem `[5/5]` i replay na danych Fazy 2 (`0.00 PLN`)

| Sprawdzenie przed `[5/5]` | Wynik | Status |
|---|---|---|
| `pytest tests/test_standard_12_3_1.py -v` | **`19 passed in 8.13s`** | **PASS** |
| `verify_purity.py` (`Z1` AST / meta-język) | **`12/12 CZYSTY`** | **PASS** |
| Replay `K15` z realnym `SeriesBible`: *Kusuriya ep10 #308* (`D6+D9`) | brak `Grupa Kobiet`, `Grupa_1os_lm=VIRILE`, `Grupa_2os_lm=VIRILE` | **PASS** |
| Replay `K15` z realnym `SeriesBible`: *Chitose P2-09 #49* (`D8`) | `Scena: DYAD`, `Grupa_2os_lm=None`, `Adresat: Haru Aomi (FEMININE)` | **PASS** |
| Replay `K15` z realnym `SeriesBible`: *Sasaki S2-10 #21* (`D9`) | `Grupa_1os_lm=VIRILE`, zachowany `Adresat: Shizuka (FEMININE)` | **PASS** |
| Replay `audit_e1_gate.py` na korpusie `Artefakty\Tłumaczenia` (`10` odc.) | **`CERTIFIED 1/1 GREEN`**, `drifts=0`, **`CORPUS VERDICT: PASS`** (*Hyouken S2-09*: `4/4` `STRAY_BACKSLASH`, *Kusuriya ep10*: `#203 nabiałem` usunięty, `#243 Zastanawiałem` utrzymany) | **PASS** |
| Replay `K17`: *Sasaki S2-10 #6* przez `EpisodeQualityGate` | `'wejdzie\Nw Prąd Kuroshio tuż przy wybrzeżu.'` | **PASS** |

*Finalny 9-krokowy pakiet akceptacyjny (`git diff --stat`, `check_z16_lock.ps1 -AllowZ16Amendment @('avt_linter.py','verifier.py')`, `audit_diff.ps1`, `4/4` bramki CI/CD, pełny `pytest tests/`, `test_system.py -m "not slow"`, `verify_historical_corpus.py`) zostaje wykonany na docelowym `HEAD` niezwłocznie po zatwierdzeniu Commitu `[5/5]`.*
