# Raport wdrożenia — Standard 12.2.8 (`GAP-1..5` + `OBS-40` + `P1..P3` — `0.00 PLN`, `0 B` Z16, `0 B` DEF-02)

- **Baza startowa (`main`):** `910d736b306db6df3c73825361701835885e7aed` (`910d736`, Standard `12.2.7 + 12.2.7a`)
- **Doktryna i metryka docelowa `D5`:** `Jakość > Koszt`, `Źródło > Objaw`; dla odcinków `02+` znanych serii `.ass` z `raw_actor`: `>= 95%` czysty `GREEN`, `>= 99%` `GREEN + AMBER-SPOT`, `0%` `RED`.
- **Koszt API Gemini:** **`0.00 PLN`** (100% deterministyczna implementacja i weryfikacja offline).
- **Otwarte obserwacje (`OBS-34..40`):** **`0`** (wszystkie `OBS-34`, `OBS-35`, `OBS-37`, `OBS-38`, `OBS-39`, `OBS-40` zamknięte u źródła po `OBS-36` z `12.2.7`).

---

## 1. Łańcuch 4 atomowych commitów i granice modyfikacji (`7` plików)

Wdrożenie wykonano w ściśle uporządkowanej sekwencji `1 -> 2 -> 3 -> 4` na dokładnie `7` dozwolonych plikach:

| Commit | Etap | Pliki w commicie | Zakres zmian źródłowych |
| :--- | :---: | :--- | :--- |
| `0008cf0` | `[1/4]` | [glossary_manager.py](../glossary_manager.py), [series_memory.py](../series_memory.py) | `GAP-1/OBS-34`: męski wołacz `panie\|` i normalizacja `\h` obok `\N`/`\n` w `Honorific/Title Pleonasm & Case Guard`. `GAP-2/OBS-35 + P1`: prefiksy `"future"`, `"przyszły"`, `"przyszła"` w `age_prefixes` / `_AGE_STATE_PREFIXES` oraz izolacja tokenu `kid` wyłącznie do konstrukcji posesywnej (`'s kid`). |
| `8866607` | `[2/4]` | [series_memory.py](../series_memory.py) | `GAP-3/OBS-37`: zastąpienie statycznej listy rzeczowników instytucjonalnych skompilowanym `7`-przypadkowym matcherem rdzeni (`_INSTITUTIONAL_TITLE_RE`) obejmującym sci-fi, mechę, fantasy, tytuły historyczne i szkolne oraz końcówki narzędnika/miejscownika przy ochronie imion osobowych. |
| `bde67cb` | `[3/4]` | [audit_e1_gate.py](../tools/audit_e1_gate.py) | `GAP-4/OBS-39 + P2`: niezależny od kolejności segmentów skan `MÓWCA` dla `F0_FEMININE_CONFLICT` + fallback `P2` do aliasów `P0` w `series_bible` wyłącznie przy starych logach bez `speaker_gender_source`. `GAP-5/OBS-38`: clutter-aware `LINE_COUNT_MISMATCH` (`_CLUTTER_WORDS`, `_is_isolated_paralinguistic_clutter`, `dropped_clutter_count`). |
| `HEAD` | `[4/4]` | [translator.py](../translator.py), [test_standard_12_2_8.py](../tests/test_standard_12_2_8.py), [PROJECT_MEMORY.md](../PROJECT_MEMORY.md), `Artefakty/Raport_wdrozenia_12.2.8.md` | `OBS-40 + P3`: wyliczanie `"pl_cps"` w `_process_phase1_only`, `_compute_item_pl_cps` i `_compute_obs40_cps_bonus` (bez podwójnego naliczania z `cps_extreme`), kontrolowany overflow `obs40_max_cap = min(hard_half_cap, episode_line_cap, batch_cap + 4)` z ochroną `is_sign` / par `A-1` / `spk_ch` i tagiem `[Kondensacja AVT: przekroczono 22 CPS]` w `_select_hydrogen_phase2_candidates`; `6` nie-tautologicznych testów `Z1`-pure + dokumentacja. |

### Dowód nienaruszalności granic (`910d736..HEAD`)
- **`30/30` plików chronionych Z16:** **`0 B` diffu** (BEZ żadnego `-AllowZ16Amendment` i BEZ `-AllowSceneDiscourse`).
- **[scene_discourse.py](../scene_discourse.py):** **`0 B` diffu**.
- **[translator.py](../translator.py) (`_resolve_line_addressee`):** **`0 B` diffu**.
- **`series_memory/*_bible.json` (`20/20`) oraz `manga_canon/*.json`:** **`0 B` diffu**.

---

## 2. Audyt 5-warstwowy zastosowanych poprawek (`GAP-1..5` + `OBS-40` + `P1..P3`)

1. **Warstwa 1 (Metadane i ekstrakcja — bez zmian w profilerze):** Nie dotknięto profilera ani parsera; `OBS-40` w `translator.py` wykorzystuje rzeczywisty czas ekspozycji napisu PL i dokładną długość wizualną polską bez tagów ASS (`pl_cps`).
2. **Warstwa 2 (Pamięć serii i ontologia — [series_memory.py](../series_memory.py)):**
   - W `H2` statyczną listę `_INSTITUTIONAL_TITLE_NOUNS` zastąpiono pełnym `7`-przypadkowym wzorcem rdzeni (`_INSTITUTIONAL_TITLE_RE`), eliminując wyciek fantomów instytucjonalnych do `characters` przy pełnej ochronie prawdziwych imion własnych w testach pozytywnych (`Radosława`, `Dominika`, `Selene`).
   - Warianty temporalne (`"future"`, `"przyszły"`, `"przyszła"`) dziedziczą zweryfikowaną płeć `P0` z bazowego bytu nawet przy wcześniejszym zatruciu rekordu, a `"kid"` nie wyzwala już fałszywego dopasowania prefiksowego bez formy dzierżawczej `'s kid`.
3. **Warstwa 3 (Kanon mangowy i kontrakt F1/F2 — [glossary_manager.py](../glossary_manager.py), [translator.py](../translator.py)):**
   - `Honorific/Title Pleonasm & Case Guard` rozpoznaje męski wołacz `panie|` oraz twardą spację `\h` i znaki `\N`/`\n` bezpośrednio przed tytułem lub nazwą własną, zapobiegając duplikacji prefiksów typu `Panie Lord ...` i `Pani\h...`.
   - `_select_hydrogen_phase2_candidates` kieruje linie dialogowe `> 22.0 PL CPS` do F2 przez `_compute_obs40_cps_bonus` (`+0` gdy `cps_extreme` już naliczono, co chroni banery `is_sign` przed wypchnięciem poza `batch_cap`, oraz kontrolowany nadmiar `batch_cap + 4` respektujący `episode_line_cap=115` i budżet LOW `2048`) z dyrektywą `[Kondensacja AVT: przekroczono 22 CPS]`.
4. **Warstwa 4 (Deterministyczna bramka lokalna — [audit_e1_gate.py](../tools/audit_e1_gate.py)):**
   - Skanowanie segmentowe wyizolowuje segment `MÓWCA` w dowolnym miejscu nagłówka `[...| Mówca: ...]` bez zanieczyszczenia płcią adresata; fallback `P2` do `bible_alias_p0_gender` działa wyłącznie dla historycznych logów bez `speaker_gender_source`.
   - `LINE_COUNT_MISMATCH` zlicza pominięte odosobnione wykrzyknienia paralingwistyczne (`_CLUTTER_WORDS`) w `dropped_clutter_count`, odróżniając celową higienę od rzeczywistych brakujących linii dialogowych (`RED`).
5. **Warstwa 5 (Tarcza regresyjna `Z1`-pure — [test_standard_12_2_8.py](../tests/test_standard_12_2_8.py)):**
   - `6` atomowych testów syntetycznych bez nazw własnych produkcji: `test_gap1_obs34_vocative_panie_blocks_male_title_duplication`, `test_gap2_obs35_future_and_kid_prefixes_inherit_female_gender_without_breaking_possessive`, `test_gap3_obs37_institutional_stems_cover_mecha_scifi_and_all_seven_polish_cases`, `test_gap4_obs39_audit_gate_f0_check_finds_speaker_segment_in_any_position`, `test_gap5_obs38_audit_gate_allows_intentional_clutter_drop_but_flags_real_missing_line`, `test_obs40_cps_over_22_dialogue_guaranteed_f2_entry_above_batch_cap`.

---

## 3. Weryfikacja automatyczna przed commitem `[4/4]` (`0.00 PLN`)

| Zakres / Narzędzie | Wynik po finalnej edycji kodu `.py` | Uwagi |
| :--- | :--- | :--- |
| `tests/test_standard_12_2_8.py` + regresja celowana (`12.0.0`, `12.1.0`, `12.2.0`, `12.2.3`, `context_cache_guard`, `translator`) | **`133 passed in 87.78s` (`0 failed`)** | Zweryfikowano również ochronę banera `is_sign` w `test_bug3_ab_harness_reconstructs_full_events_jsonl_and_accumulates_live_tokens`. |
| Pełny katalog `.\.venv\Scripts\python.exe -m pytest tests/ -q` | **`573 passed in 259.27s` (`0 failed`)** | `0` pominiętych testów w katalogu `tests/`. |
| Dowód całodomenowy (`GAP-1..5` + `OBS-40`, `>= 240` wymagań) | **`503 / 503 PASS (100.0%)`** | `GAP-1`: `370/370` (`108` plików `manga_canon`, `91` wpisów `bare->prefix` + `6` wołaczy `Panie`), `GAP-2`: `67/67`, `GAP-3`: `34/34`, `GAP-4`: `9/9`, `GAP-5`: `19/19`, `OBS-40`: `4/4`. Finalny dowód `T12` powtarzany jest również bezpośrednio na `HEAD` po commicie `[4/4]`. |

---

## 4. Replay na rzeczywistych artefaktach odcinków (`audit_e1_gate.py` + `OBS-40`)

1. ***Hyouken no Majutsushi ga Sekai wo Suberu S2 - 06*:** `GREEN (exit_code=0)` — `0 RED`, `0 AMBER-SPOT`, `PL=519/EN=519`, `max_CPS=20.57`, `max_CPL=40`.
2. ***Tensei Kizoku S3 - 08*:** `GREEN (exit_code=0)` — `0 RED`, `0 AMBER-SPOT`, `PL=265/EN=265`, `max_CPS=16.88`, `max_CPL=37`.
3. ***Chitose-kun wa Ramune Bin no Naka P2 - 07*:** `AMBER-SPOT (exit_code=2)` — **`0 RED`** (wyeliminowano fałszywe `F0_FEMININE_CONFLICT` i `LINE_COUNT_MISMATCH`), `2 AMBER-SPOT` (`CPS_OVER_22`), `PL=313/EN=314`, `dropped_clutter_count=1`, `max_CPS=24.46`, `max_CPL=41`.
4. ***Sasaki to Pii-chan S2 - 08*:** `AMBER-SPOT (exit_code=2)` — **`0 RED`**, `1 AMBER-SPOT` (`CPS_OVER_22`), `PL=327/EN=327`, `max_CPS=22.55`, `max_CPL=41`.
5. ***Tensei Kizoku S3 - 10*:** `AMBER-SPOT (exit_code=2)` — **`0 RED`**, `1 AMBER-SPOT` (`ASS#364: 23.9 CPS`), `PL=387/EN=387`, `max_CPS=23.89`, `max_CPL=39`.
   - **Symulacja `OBS-40` na realnym batchu `7` (`n=43`):** linia `ID 363` (`ASS#364`) wybrana do F2 (`selected=True`), powód `['cps_over_22:+40']`, instrukcja `[Kondensacja AVT: przekroczono 22 CPS]` wstrzyknięta do kontekstu F2.
6. ***Chii Fuyo - 08* (`DA40984E`):** zewnętrzne pliki `.ass` / `.en.ass` nie występują w katalogu źródłowym na dysku (dostępne są `01..04.ass` oraz `05..08.mkv` wyłącznie ze ścieżką angielską w strumieniu napisów), dlatego wykonano deterministyczny replay zapisanych `425` rekordów `line_evolution` (`linter_pl` sprzed EQG line-wrap) z pliku `*_events.jsonl`: **`0 RED`** (`425/425`, `46` historycznych wpisów pre-wrap `AMBER-SPOT`).
7. ***Kusuriya no Hitorigoto - 56* (historyczne artefakty sprzed `12.2.7` z `d9c18a1`):** `RED (exit_code=1)` — `23 RED`, `2 AMBER-SPOT`, `333/333` — potwierdzono, że bramka nadal jednoznacznie wykrywa historyczne regresje.

---

## 5. Sekwencja weryfikacji końcowej na finalnym `HEAD` (wykonywana po commicie `[4/4]`)

Po utworzeniu commitu `[4/4]` na finalnym `HEAD` uruchamiany jest obowiązkowy komplet bramek końcowych (`T12`) przed wypchnięciem `main` na `origin`:
1. `.\.venv\Scripts\python.exe -m pytest tests/test_standard_12_2_8.py -v` i pełny `tests/` (`573 passed, 0 failed`)
2. `.\.venv\Scripts\python.exe -m pytest test_system.py -m "not slow" -q`
3. `4/4` bramki CI/CD (`verify_purity.py`, `verify_8_fixes.py`, `verify_12_fixes.py`, `verify_ultimate_pipeline.py`)
4. `powershell -ExecutionPolicy Bypass -File .\tools\check_z16_lock.ps1 -BaseRef "910d736..HEAD"` (bez flag wyjątków)
5. `powershell -ExecutionPolicy Bypass -File .\audit_diff.ps1 -BaseRef "910d736"`
6. Dowód całodomenowy (`>= 240` uruchomień offline + replaye realnych artefaktów) na finalnym `HEAD`
