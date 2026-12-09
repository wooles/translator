# Raport wdrożenia — Standard 12.3.1a (Mikro-hotfix toolingowy `tools/audit_e1_gate.py`)

**Data:** 2026-12-09  
**Baza startowa (`HEAD`):** `56de791` / `2c2816c` (certyfikowany silnik `12.3.1` @ `79b1698` + angielski `README.md` @ `56de791`–`2c2816c`)  
**Budżet API:** **`0,00 PLN`** (100% offline/deterministyczne, zero wywołań LLM)  
**Charakter wydania:** wyłącznie mikro-hotfix toolingowy w bramce offline [audit_e1_gate.py](../tools/audit_e1_gate.py) (`0 B diff` w silniku tłumacza, `Z16`, `DEF-02` i `*_bible.json`).

---

## 1. Granice modyfikacji (`T1`) i nienaruszalność silnika (`T3`–`T6`)

Realizacja przebiegła w **3 lokalnych commitach** (`[1/2]` tooling + testy, `[2/2]` dokumentacja `ARB-097` + raport, `[3/3]` kalibracja `12.3.1a-fix` `Flashback` + `>= 3` `FEMALE`) na zamkniętej liście dokładnie **`4` plików `T1`**:

1. **Commit `[1/2]` (`7c1aa94`):** `tooling(12.3.1a): add 5 E1 gate rules (GENDER_2P, PLURAL_VIRILITY, HONORIFIC, CTRL/EMPTY/EN_LEAK, HEALTH_SUMMARY) + 5 Z1-pure tests`
   - `tools/audit_e1_gate.py`
   - `tests/test_standard_12_3_1a.py` *(nowy plik)*
2. **Commit `[2/2]` (`4ea1ca0`):** `docs(12.3.1a): ARB-097 in PROJECT_MEMORY.md and Raport_wdrozenia_12.3.1a.md`
   - `PROJECT_MEMORY.md` *(wpis `ARB-097`)*
   - `Artefakty/Raport_wdrozenia_12.3.1a.md` *(nowy plik)*
3. **Commit `[3/3]` (`HEAD`):** `fix(12.3.1a): [3/3] skip Flashback styles and >=3 FEMALE 1P plural subgroups in PLURAL_VIRILITY_CONFLICT`
   - `tools/audit_e1_gate.py`
   - `tests/test_standard_12_3_1a.py`
   - `Artefakty/Raport_wdrozenia_12.3.1a.md`

**Weryfikacja granic (`0 B diff`):**
- **`0 B diff` w silniku tłumacza:** `translator.py`, `verifier.py`, `avt_linter.py`, `avt_formatter.py`, `series_memory.py`, `glossary_manager.py`, `profiler.py`, `extract.py`, `typesetting_matcher.py`.
- **`0 B diff` w `Z16 (30/30)`**, **`DEF-02` (`scene_discourse.py`)** oraz **`series_memory/*_bible.json (20/20)`** — brak jakiegokolwiek nowego `Z16-amendment` (`#18`, `#19`, `#20` nietknięte).
- `powershell -ExecutionPolicy Bypass -File .\tools\check_z16_lock.ps1 -BaseRef "56de791..HEAD"` → **`PASS`** bez flagi `-AllowZ16Amendment`.

---

## 2. Specyfikacja wdrożonych `5` reguł w `tools/audit_e1_gate.py`

1. **`GENDER_2P_MISMATCH` (`AMBER-SPOT`):**
   - Ekstrahuje wyłącznie segment `Adresat:` z `telemetry_tag` (`re.search(r"Adresat:\s*([^|\]]+?)\((FEMININE|MASCULINE)\)", tel)`), bez czytania płci z segmentu `Mówca:`.
   - Pomija adresatów zbiorowych (`grupa/dwie/dwaj/para/wszyscy`), linie `Italics` / `is_internal_monologue`, fragmenty w cudzysłowach oraz aliasy ze sprzeczną płcią w `series_bible` (ochrona postaci przebierańców o wspólnym aliasie `MALE`/`FEMALE`, dzięki czemu *Tensei Kizoku-35 `ASS#331`* nie daje fałszywego alarmu).
   - Zgłasza niezgodność 2. os. lp. (`-łeś/-łbyś` do `FEMININE`; `-łaś/-łabyś` do `MASCULINE`) oraz dodatkowo konflikt dyady z 2. os. lm. (`topology_type == "DYAD"` + `jesteście / -liście / -łyście / -libyście / -łybyście`, z opisem `DYAD vs 2. os. lm.`).
2. **`PLURAL_VIRILITY_CONFLICT` (`AMBER-SPOT`):**
   - Parsuje `dramatic_sequences` z `profile_prepass` (`HH:MM:SS - HH:MM:SS` → ms), dopasowując sekwencję do czasu startu linii `.ass` oraz wspierając wyrównywanie `line_evolution` przy liniach usuniętych/posortowanych (`_align_line_evolutions`).
   - **Konflikt A (`12.3.1a-fix`):** `female_only_scene == False` + potwierdzona postać `MALE` w `characters_present` (`series_bible`/`character_dossiers`) + nazwany mówca (`Mówca:` w `telemetry_tag` z wykluczeniem markerów ogólnych lub zweryfikowany `actor` w bazie) + brak stylu retrospekcji (`"flashback" not in style_low`), z rozdzieleniem czasowników 2. os. lm. (`-łyście`/`-łybyście` — bez wyjątku licznościowego, utrzymuje wykrywanie `D6` *Kusuriya ASS#308*) oraz 1. os. lm. (`-łyśmy`/`-łybyśmy` — pomijane przy `>= 3` zweryfikowanych `FEMALE` w `characters_present`, dzięki czemu *Hyouken `ASS#320`* z `5` kobietami spada do `0` flag przy zachowaniu wykrywania `D9` *Sasaki PL#21* z `2` kobietami i ochrony ról bez `Mówca:` jak *Kusuriya `ASS#113`*).
   - **Konflikt B:** `female_only_scene == True` + mówczyni `FEMALE` + czasownik męskoosobowy `-liśmy/-libyśmy/-liście/-libyście`.
3. **`HONORIFIC_LEAK` (`AMBER-SPOT`):**
   - Aktywuje się wyłącznie, gdy `cli_init.payload.cli_args.keep_honorifics is False`, wykrywając `-kun`, `-chan`, `-san`, `-sama` w liniach dialogowych (poza `is_sign`, `is_song`, `Credits`/`STAFF_METADATA`).
4. **`CONTROL_CHAR_LEAK`, `EMPTY_DIALOGUE_LINE`, `EN_LEAK` (`RED`):**
   - **`CONTROL_CHAR_LEAK`:** literalne znaki sterujące `[\x00-\x09\x0b-\x1f\x7f]` w surowym tekście dialogu `.ass`.
   - **`EMPTY_DIALOGUE_LINE`:** pusta linia dialogowa PL po zdjęciu `{...}` przy niepustym EN (`len >= 2`).
   - **`EN_LEAK`:** `len(pl_clean) >= 15`, `pl_clean.lower() == en_clean.lower()`, brak polskich znaków diakrytycznych i `>= 3` słowa alfabetyczne, z pominięciem samych nazw własnych w Title Case.
5. **`HEALTH_SUMMARY` (`INFO`, `T10`):**
   - Pasywne podsumowanie przebiegu (`cost_net_pln` i `savings_ratio` z `quality_gate_pricing.pricing_summary`, `% Flex F1/F2` z `phase1_batch`/`phase2_verifier`, liczba `retry` oraz `K15_guarded=<N>`) zwracane w `result["health_summary"]` / `metrics["health_summary"]` i wypisywane w CLI w drugiej linii pod niezmienionym `E1 GATE: ...`. Zerowy wpływ na `red_flags`, `amber_flags`, `status` i `exit_code`.

---

## 3. Wyniki testów jednostkowych, bramek i replayu offline (`0,00 PLN`)

| Kontrola | Wynik | Status |
|---|---|---|
| `.\.venv\Scripts\python.exe -m pytest tests/test_standard_12_3_1a.py -v` | **`6 passed in 0.44s`** (`100% Z1-pure`) | **PASS** |
| `.\.venv\Scripts\python.exe -m pytest tests/ -q` | **`620 passed, 0 failed`** | **PASS** |
| `.\.venv\Scripts\python.exe verify_purity.py` | **`12/12 CZYSTY`** | **PASS** |
| `tools/check_z16_lock.ps1 -BaseRef "2c2816c..HEAD"` | **`PASS`** (`0 B` diffu w Z16 i DEF-02, bez `-AllowZ16Amendment`) | **PASS** |
| `.\.venv\Scripts\python.exe tools/verify_historical_corpus.py` | **`CORPUS VERDICT: PASS`** (`CERTIFIED 1/1 GREEN`, `drifts=0`, `total=10`) | **PASS** |

### Szczegółowy wynik `tools/audit_e1_gate.py` na `5` odcinkach Fazy 2 + `Chitose-kun P2-08` + logi wsteczne + symulacja `Hyouken`

1. **`Tensei Kizoku-35` (`ep35_103c6ca`):**
   ```text
   E1 GATE: GREEN (exit_code=0) | RED=0 | AMBER-SPOT=0 | Dialogues PL=361/EN=361 | max_CPS=21.59 | max_CPL=38
   [INFO] HEALTH_SUMMARY: cost=2.65 PLN (-38.5%) | Flex F1=4/7 (57.1%) F2=6/7 (85.7%) | retries=11 | K15_guarded=1
   ```
   *(Pozostaje `GREEN`, `0` fałszywych flag na `ASS#331` dzięki strażnikowi dwuznacznych aliasów w `series_bible`.)*

2. **`Chitose-kun P2-08` (`ep08_766bc6b`, `CERTIFIED`):**
   ```text
   E1 GATE: GREEN (exit_code=0) | RED=0 | AMBER-SPOT=0 | Dialogues PL=289/EN=289 | max_CPS=22.0 | max_CPL=42
   [INFO] HEALTH_SUMMARY: cost=2.02 PLN (-47.3%) | Flex F1=6/7 (85.7%) F2=5/7 (71.4%) | retries=11 | K15_guarded=2
   ```

3. **`Kusuriya S3 ep10` (`ep10_103c6ca`, `LEGACY`):**
   ```text
   E1 GATE: RED (exit_code=1) | RED=1 | AMBER-SPOT=1 | Dialogues PL=312/EN=312 | max_CPS=19.25 | max_CPL=42
   [INFO] HEALTH_SUMMARY: cost=2.85 PLN (-40.1%) | Flex F1=5/7 (71.4%) F2=6/7 (85.7%) | retries=7 | K15_guarded=1
   [RED] GENDER_1P_MISMATCH (line_id=242, ass_idx=243): actor=Ah-Duo(FEMALE) word='Zastanawiałem' in Och? Zastanawiałem się, czyją jesteś córką.
   [AMBER-SPOT] PLURAL_VIRILITY_CONFLICT (line_id=307, ass_idx=308): ASS#308 (Aylin): 'mogłybyście' in mixed scene | Czy mogłybyście pomóc nam w ucieczce?
   ```
   *(Wyłapuje defekt `D6` `ASS#308`; **`0` FP na `ASS#113` (`Tailor`: „Czekałyśmy na pani przybycie.”)**).*

4. **`Sasaki S2-10` (`ep10_103c6ca`, `LEGACY`):**
   ```text
   E1 GATE: AMBER-SPOT (exit_code=2) | RED=0 | AMBER-SPOT=2 | Dialogues PL=341/EN=342 | max_CPS=20.85 | max_CPL=39
   [INFO] HEALTH_SUMMARY: cost=2.31 PLN (-47.0%) | Flex F1=7/7 (100.0%) F2=5/7 (71.4%) | retries=8 | K15_guarded=6
   [AMBER-SPOT] ORPHAN_LINE_BREAK (line_id=5, ass_idx=6): wejdzie w\NPrąd Kuroshio tuż przy wybrzeżu.
   [AMBER-SPOT] PLURAL_VIRILITY_CONFLICT (line_id=20, ass_idx=21): ASS#21 (Hoshizaki): 'Namierzyłybyśmy' in mixed scene | Namierzyłybyśmy cię.
   ```
   *(Wyłapuje defekt `D9` `PL#21`; `0` FP na pozostałych liniach.)*

5. **`Chitose-kun P2-09` (`ep09_103c6ca`, `LEGACY`):**
   ```text
   E1 GATE: AMBER-SPOT (exit_code=2) | RED=0 | AMBER-SPOT=3 | Dialogues PL=284/EN=284 | max_CPS=27.05 | max_CPL=40
   [INFO] HEALTH_SUMMARY: cost=2.18 PLN (-39.9%) | Flex F1=4/6 (66.7%) F2=5/6 (83.3%) | retries=10 | K15_guarded=1
   [AMBER-SPOT] CPS_OVER_22 (line_id=18, ass_idx=19): ASS#19: 27.0 CPS (33ch/1.22s) | To było celowe przejście na bazę.
   [AMBER-SPOT] GENDER_2P_MISMATCH (line_id=48, ass_idx=49): ASS#49 (DYAD vs 2. os. lm.): 'jesteście' in Fakt, jesteście silni. Walczycie i nie uciekacie.
   [AMBER-SPOT] CPS_OVER_22 (line_id=156, ass_idx=157): ASS#157: 23.0 CPS (34ch/1.48s) | Mocniejszy fastball niż wcześniej.
   ```
   *(Wyłapuje defekt `D8` `ASS#49` `DYAD vs 2. os. lm.`; `0` FP na pozostałych liniach.)*

6. **`Hyouken S2-09` (`ep09_103c6ca`, `LEGACY`) + symulacja `OBS-47`/`HONORIFIC_LEAK`:**
   ```text
   E1 GATE: RED (exit_code=1) | RED=4 | AMBER-SPOT=1 | Dialogues PL=407/EN=407 | max_CPS=24.32 | max_CPL=39
   [INFO] HEALTH_SUMMARY: cost=4.45 PLN (-9.9%) | Flex F1=0/9 (0.0%) F2=0/9 (0.0%) | retries=36 | K15_guarded=4
   [RED] STRAY_BACKSLASH (line_id=165, ass_idx=166): \Więc obiad i kolacja odpadają.\
   [RED] STRAY_BACKSLASH (line_id=166, ass_idx=167): ie mam doświadczenia\Nw randkowaniu z dżentelmenami.\
   [RED] STRAY_BACKSLASH (line_id=169, ass_idx=170): Ie mogę tak dalej.\
   [RED] STRAY_BACKSLASH (line_id=172, ass_idx=173): \O swoich uczuciach do Raya!\
   [AMBER-SPOT] CPS_OVER_22 (line_id=16, ass_idx=17): ASS#17: 24.3 CPS (18ch/0.74s) | Nie patrz na nich!
   ```
   *(Po dodaniu wyjątku `>= 3` `FEMALE` dla 1. os. lm. w `[3/3]` linia `ASS#320` („Bałyśmy się.” w sekwencji z `5` kobietami) daje **`0` flag**.)*
   - Symulacja w katalogu tymczasowym na *Hyouken S2-09*: wstrzyknięcie literalnego `\t` (`ASS#64`) → `[RED] CONTROL_CHAR_LEAK`; wstrzyknięcie `-kun` przy `keep_honorifics=False` (`ASS#65`) → `[AMBER-SPOT] HONORIFIC_LEAK`.

7. **Odcinki wsteczne (`Chii Fuyo-08` i `Chitose-kun P2-07`, odtworzone w `tmp` z `logs/*_events.jsonl` z powodu braku zewnętrznych `.ass` na tym dysku):**
   - ***Chii Fuyo-08* (`DA40984E`):** `[INFO] HEALTH_SUMMARY: cost=2.69 PLN (-48.0%) | Flex F1=8/9 (88.9%) F2=9/9 (100.0%) | retries=4 | K15_guarded=1`; **`0` flag z wszystkich 5 nowych reguł** (ochrona nazw własnych `'Rein, Lily, Elsie!'` w `EN_LEAK`).
   - ***Chitose-kun P2-07* (`111CED0E`):** `[INFO] HEALTH_SUMMARY: cost=2.37 PLN (-37.3%) | Flex F1=5/6 (83.3%) F2=1/6 (16.7%) | retries=14 | K15_guarded=7`; `0` flag z `GENDER_2P_MISMATCH`, `HONORIFIC_LEAK`, `CONTROL_CHAR_LEAK`, `EMPTY_DIALOGUE_LINE`, `EN_LEAK`. Dla `ASS#251, 253, 254, 256, 257, 258` (`YUZUKI`) pozostaje `6` ostrzeżeń `PLURAL_VIRILITY_CONFLICT`: faktograficznie w logu `111CED0E` linie te zapisano pod stylem **`Default`** (styl `Flashback` zaczyna się dopiero od `line_id=262`), a w `Sekwencja 4` spośród `["Yuzuki Nanase", "Saku Chitose", "Haru Aomi", "Sen", "Yoh", "Zawodniczki koszykówki"]` wyłącznie `2` postacie mają zweryfikowaną płeć `FEMALE` (`Yuzuki Nanase`, `Haru Aomi`), gdyż `SEN` i `YOH` mają tam `gender='UNKNOWN'`.

---

## 4. Gotowość do Fazy 3 (`Poziom A`)

Po certyfikacji Standardu `12.3.1a` obowiązuje tryb operacyjny **`Poziom A`**:
- Mini-Audyt Celowany na seriach `1/5–5/5`,
- zasada **„nowa seria / `Ep01` / `.srt` = pełny audyt AI”**,
- obowiązkowy podgląd kontekstu **`±3` linie** przy każdym zgłoszeniu `AMBER-SPOT`.
