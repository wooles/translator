# Raport wdrożenia — Standard 12.2.9 (`OBS-41..44` + przywrócenie `Z3 Primary LLM Authority` — `0.00 PLN`, `0 B` Z16, `0 B` DEF-02, `0 B` `*_bible.json`)

- **Baza startowa (`main`):** `4335e23` (`Standard 12.2.8`)
- **Doktryna i metryka docelowa `D5`:** `Jakość > Koszt`, `Źródło > Objaw`, **`Z3 Primary LLM Authority`**; dla odcinków `02+` znanych serii `.ass` z `raw_actor`: `>= 95%` czysty `GREEN`, `>= 99%` `GREEN + AMBER-SPOT`, `0%` `RED`; dla kolejnej re-translacji *Kusuriya-56* (`T14`): `GREEN` lub `AMBER-SPOT <= 3` flagi, `0` `RED`.
- **Koszt API Gemini:** **`0.00 PLN`** (100% deterministyczna implementacja i weryfikacja offline).
- **Status obserwacji (`OBS-41..44`):** **`FIXED IN 12.2.9 / AWAITING AUDIT`** (formalne zamknięcie rejestru należy wyłącznie do Operatora po audycie konfrontacyjnym).

---

## 1. Łańcuch 4 atomowych commitów i granice modyfikacji (`7` plików, `P0`)

Wdrożenie wykonano w ściśle uporządkowanej sekwencji `1 -> 2 -> 3 -> 4` na dokładnie `7` dozwolonych plikach:

| Commit | Etap | Pliki w commicie | Zakres zmian źródłowych |
| :--- | :---: | :--- | :--- |
| `add434c` | `[1/4]` | [translator.py](../translator.py) | **`OBS-41` (`Z3`, `P2`, `T13`):** `_build_authoritative_glossary_entries` przywracająca kolejność `combined_glossary -> existing_entries / series_bible -> episode_profile.glossary` (z filtrem kolizyjnych jednowyrazowych tytułów profilera `_is_profiler_bare_title_conflict`) w Fazie 1 (`batch_glossary_items`) i Fazie 2 (`active_gloss_entries`); w `enforce_locked_glossary_terms` sortowanie malejąco po `len(term_en)`, śledzenie `satisfied_en_terms` oraz twarda blokada `_has_broken_or_doubled_title` przeciw cofaniu poprawki F2 do uszkodzonego tytułu F1 (z ochroną `P2`). |
| `39de674` | `[2/4]` | [translator.py](../translator.py), [audit_e1_gate.py](../tools/audit_e1_gate.py) | **`OBS-42` (`P1`):** `_is_full_sentence_end`, `_classify_dialogue_track` (`bottom`/`main` vs `top`) oraz `_should_capitalize_after_sentence_end` z izolacją pasm i ciągłością per mówca `last_ended_by_speaker` w pętli eksportu `translator.py` + detektor `AMBER-SPOT: LOWERCASE_AFTER_SENTENCE_END` w `tools/audit_e1_gate.py`. |
| `68dc9de` | `[3/4]` | [series_memory.py](../series_memory.py) | **`OBS-43` (`T4`):** w `_sanitize_loaded_bible_in_ram()` rozszerzenie `locational_glossary_tokens` o resztę fraz tytułowo-instytucjonalnych oraz deterministyczny **purge w RAM** pre-existing fantomów instytucjonalnych/lokacyjnych w `characters`, `declensions` i `entity_categories` (ochrona `source="anilist"`, relacji `"->"` i tożsamościowych wpisów osobowych; `0 B` zapisu na dysk w trakcie purge). |
| `HEAD` | `[4/4]` | [typesetting_matcher.py](../typesetting_matcher.py), [test_standard_12_2_9.py](../tests/test_standard_12_2_9.py), [PROJECT_MEMORY.md](../PROJECT_MEMORY.md), `Artefakty/Raport_wdrozenia_12.2.9.md` | **`OBS-44` (`12.x-5`):** `_normalize_region_key` normalizujący polskie diakrytyki, separatory i słowa pomocnicze (`róg`, `część`, `ekranu`) dla wszystkich `9` kwadrantów `{\an1}..{\an9}` w `calculate_optimal_sign_position`; `6` testów `Z1`-pure + dokumentacja (`ARB-092 / Z3`). |

### Dowód nienaruszalności granic (`4335e23..HEAD`)
- **`30/30` plików chronionych Z16:** **`0 B` diffu** (BEZ flag `-AllowZ16Amendment` i `-AllowSceneDiscourse`).
- **[scene_discourse.py](../scene_discourse.py):** **`0 B` diffu**.
- **[translator.py](../translator.py) (`_resolve_line_addressee`):** **`0 B` diffu**.
- **`series_memory/*_bible.json` (`20/20`), [glossary_manager.py](../glossary_manager.py) oraz `manga_canon/*.json`:** **`0 B` diffu**.

---

## 2. Szczegóły `OBS-41..44`, zabezpieczeń `P0–P2` i przywrócenia `Z3`

- **Adnotacja doktrynalna (`Z3 Primary LLM Authority`):** Audyt *Kusuriya-56* @ `4335e23` wykazał, że `OBS-41` odwrócił `Z3` przez wtórny mechanizm deterministyczny (`post_f2:locked_glossary_enforce` cofnęło czystą naprawę F2 modelu *gemini-4-hydrogen* do podwojonego tytułu F1 wskutek odwróconej hierarchii `episode_profile.glossary > combined_glossary` i bezwarunkowego fallbacku do `phase1_pl`). Standard `12.2.9` **przywraca `Z3` u źródła** (`combined_glossary` przed profilerem + sortowanie od najdłuższych fraz + `satisfied_en_terms` + `_has_broken_or_doubled_title`), nie wyłączając strażnika `enforce_locked_glossary_terms`.
- **Safeguard `P0`:** Zakres zamknięty w dokładnie `7` plikach bez żadnych dodatkowych skryptów w repozytorium.
- **Safeguard `P1`:** Kapitalizacja `OBS-42` w eksporcie i detektor `LOWERCASE_AFTER_SENTENCE_END` ściśle izolują pasma `bottom`/`main` vs `top` oraz śledzą `last_ended_by_speaker`, dzięki czemu nakładki `top` w środku dzielonych zdań na `main` nie wywołują ani fałszywej kapitalizacji, ani fałszywych flag `AMBER-SPOT`.
- **Safeguard `P2`:** Zachowano pełną ochronę przed obcymi podmianami terminów (`test_standard_11_2_23.py`) oraz dryfem tytułów arystokratycznych przy czystym F1 (`test_standard_12_1_0.py`).
- **Warunek `T4`:** Purge fantomów w `series_memory.py` modyfikuje wyłącznie `self.data` w RAM bez wywoływania zapisu dyskowego na plikach `*_bible.json`.
- **Test integralności `T13`:** W `test_obs41_glossary_hierarchy_and_enforce_blocks_regressive_f2_rollback_t13` potwierdzono brak cofnięcia F2 do podwojonego tytułu F1 nawet przy jednoczesnym przekazaniu dłuższego i krótszego wpisu glosariusza.

---

## 3. Audyt 5 Warstw (`CORNERSTONE.md` Prawo 12)

1. **Warstwa 1 (Metadane i regiony wizualne — [typesetting_matcher.py](../typesetting_matcher.py)):** Normalizacja diakrytyków, separatorów i wyrazów pomocniczych w `calculate_optimal_sign_position` mapuje polskie opisy (`"dolny prawy róg"`, `"środek ekranu"`, `"lewa część ekranu"`) na komplet znaczników `{\an1}..{\an9}` bez regresji dla kluczy EN.
2. **Warstwa 2 (Pamięć serii i ontologia — [series_memory.py](../series_memory.py)):** `_sanitize_loaded_bible_in_ram()` oczyszcza już wczytane z dysku pre-existing fantomy instytucjonalne/lokacyjne z `characters`, `declensions` i `entity_categories` w RAM, chroniąc rekordy `anilist`, relacje `"->"` i tożsamościowe wpisy osobowe.
3. **Warstwa 3 (Kanon i kontrakt F1/F2 — [translator.py](../translator.py)):** `_build_authoritative_glossary_entries` przywraca 4-poziomową hierarchię terminologiczną przed F1 i F2 oraz filtruje kolizyjne bare wpisy profilera; `enforce_locked_glossary_terms` przestaje cofać poprawne rozstrzygnięcia F2 (`Z3`), a pętla eksportu kapitalizuje początek nowego zdania po `.`/`!`/`?` na właściwym paśmie `bottom`/`top`.
4. **Warstwa 4 (Deterministyczna bramka E1 — [audit_e1_gate.py](../tools/audit_e1_gate.py)):** Nowy detektor `AMBER-SPOT: LOWERCASE_AFTER_SENTENCE_END` korzysta z tej samej izolacji pasm `bottom`/`top` i ciągłości per mówca co eksporter.
5. **Warstwa 5 (Tarcza regresyjna `Z1`-pure — [test_standard_12_2_9.py](../tests/test_standard_12_2_9.py)):** `6` nietautologicznych testów bez nazw własnych anime weryfikujących `OBS-41..44`, `P1`, `P2`, `T4` (`bytes_before == bytes_after`), `T13` oraz neutralność domenową na `5` gatunkach.

---

## 4. Offline replay na realnych artefaktach (`T10`) oraz dowód całodomenowy (`T12`)

### Macierz `T10` i bezpośredni replay *Kusuriya-56* @ `4335e23`
1. ***Kusuriya-56* @ `4335e23`** (`logs/hitorigoto_..._20261130_210536_events.jsonl`): `E1 GATE: RED (exit_code=1)` — `1× RED DOUBLE_OR_BROKEN_TITLE` (`ASS#307`) + `1× AMBER-SPOT LOWERCASE_AFTER_SENTENCE_END` (`ASS#326`), `PL=333/EN=333`.
   - **Bezpośredni replay `OBS-41` (`ASS#307`):** `_build_authoritative_glossary_entries` + `enforce_locked_glossary_terms` na `ID 306` (`"Why is Lady Lishu here, too?"`) zachowują `"Dlaczego pani Lishu też tu jest?"` bez cofnięcia do `"Dlaczego lady\NMałżonka Lishu też tu jest?"`.
   - **Bezpośredni replay `OBS-42` (`ASS#325 -> ASS#326`):** wynik `"Lady Gyokuyou pochodzi z zachodu,"`.
   - **Bezpośredni replay `OBS-43` (dane *Kusuriya* w `tmp_path`):** `"Domu"` i `"Werigrysu"` usunięte w RAM (`0` fantomów w `characters` i `declensions`), `"Ah-Duo"` zachowana, `0 B` zapisu na dysk na izolowanym zestawie i `0 B` diffu w repozytorium.
   - **Bezpośredni replay `OBS-44` (`ASS#53`/`ASS#333`):** `"dolny prawy róg"` -> `{\an3}`, `"środek"` -> `{\an5}`.
2. ***Tensei Kizoku S3 - 10* (`d9c18a1`):** `AMBER-SPOT (exit_code=2)` — `0 RED`, `1× AMBER-SPOT` (`ASS#364: 23.9 CPS`), `PL=387/EN=387`.
3. ***Chitose-kun wa Ramune Bin no Naka P2 - 07* (`8be87d6`):** `AMBER-SPOT (exit_code=2)` — `0 RED`, `dropped_clutter_count=1`, `3× AMBER-SPOT` (`ASS#170` i `ASS#194` `CPS_OVER_22` oraz faktycznie występujące w archiwalnym `.ass` `ASS#220`: `"nic nie idzie tak, jak trzeba."` -> `LOWERCASE_AFTER_SENTENCE_END`).
4. ***Chii Fuyo - 08* (`d7ea310`):** zewnętrzne pliki `.ass`/`.en.ass` nie występują w katalogu źródłowym na dysku; na zrekodowanej ze strumienia `events.jsonl` replice `ASS#1..125` (z zawijaniem `<= 38 CPL` i czasem ekspozycji bez artefaktów pre-EQG): `AMBER-SPOT (exit_code=2)` — **`0 RED`**, **`1× LOWERCASE_AFTER_SENTENCE_END` wyłącznie na `ASS#24`**, oraz **`0` fałszywych flag na `ASS#72` i `ASS#115`**; na pełnym surowym `425`-linijkowym replayu `linter_pl`: `RED=0` oraz `LOWERCASE_AFTER_SENTENCE_END` wyłącznie `[24]`.

### Dowód całodomenowy (`>= 240` uruchomień offline, `0.00 PLN`)
- Przed commitem `[4/4]` na finalnym kodzie `.py`: **`262 / 262 PASS (100.0%)`** (`OBS-41`: `82/82` dla `5` gatunków × `7` tytułów + `45` jednowyrazowych wpisów `bare -> prefix` z `manga_canon/*.json` + kontrole `P2`; `OBS-42`: `65/65` dla `5` gatunków × `.`/`!`/`?`/`,`/`...`/`…`, `20` skrótów PL i nakładek `top`/`main` w obu modułach; `OBS-43`: `70/70` dla `5` gatunków × `7` przypadków polskich + kontrole `anilist`/relacji + `bytes_before == bytes_after`; `OBS-44`: `45/45` dla wszystkich `9` kwadrantów `{\an1}..{\an9}` × `5` wariantów). Pełny dowód `T12` zostaje uruchomiony ponownie bezpośrednio na finalnym `HEAD` po commicie `[4/4]`.

---

## 5. Wyniki weryfikacji przed commitem `[4/4]` oraz procedura końcowa `HEAD` (`T12`)

- `.\.venv\Scripts\python.exe -m pytest tests/test_standard_12_2_9.py -v` (wspólnie z `11.2.23` i `12.1.0`): **`22 passed in 7.99s` (`0 failed`)**.
- `.\.venv\Scripts\python.exe -m pytest tests/ -q`: **`579 passed in 256.06s` (`0 failed`, `0` pominiętych)**.
- `verify_purity.py`: **`12/12 PASS (100% CZYSTY)`**.
- Natychmiast po zapisaniu commitu `[4/4]` na finalnym `HEAD` uruchamiane są: `tests/test_standard_12_2_9.py`, pełny `tests/`, `test_system.py -m "not slow"`, `4/4` bramki CI/CD, `tools/check_z16_lock.ps1 -BaseRef "4335e23..HEAD"`, `audit_diff.ps1 -BaseRef "4335e23"` oraz finałowy dowód całodomenowy `T12` (`>= 240` uruchomień).
