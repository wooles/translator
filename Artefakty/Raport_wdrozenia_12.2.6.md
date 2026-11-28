# Raport wdrożenia Standard 12.2.6 (Domknięcie Rejestru Otwartego: `OBS-26`, `OBS-27`, `OBS-29`, `OBS-30`, `OBS-31`, `OBS-33` + zamknięcie `OBS-25` / `OBS-32` oraz mapy `12.x` — `0.00 PLN`, `0 B` Z16, `0 B` DEF-02)

**Data:** `2026-11-28`  
**Baza startowa (`main`):** `d7ea310bcd407a6c492638deaa1746ff57f04585` (`d7ea310`, Standard `12.2.5`)  
**Status:** `CERTIFIED IN TESTS / AWAITING AUDIT` (`0.00 PLN` wydatku na API; `0` otwartych obserwacji w rejestrze `OBS-25..33`; cała mapa `12.x` zamknięta w stanie `CLOSED — ACCEPT`; bezwzględne `0 B` diffu na wszystkich `30` plikach Z16, `scene_discourse.py` oraz `translator.py:_resolve_line_addressee`)

---

## 1. Zakres zmian, łańcuch commitów i izolacja plików (`d7ea310..HEAD`)

W ramach wdrożenia Standardu `12.2.6` zrealizowano dokładnie `4` atomowe commity na gałęzi `main`:

1. `60590e9` — `fix(memory): 12.2.6 [1/4] — allow AniList verified gender to override stale quality_gate records in RAM (OBS-27)`
2. `68a0c5c` — `fix(pipeline): 12.2.6 [2/4] — mixed song/dialogue lines, clutter-drop capitalization, overlap lowercase trigger, and K3/OBS-33 gender guards (OBS-26, OBS-29, OBS-31, OBS-33)`
3. `0e3ccd6` — `test(pipeline): 12.2.6 [3/4] — non-tautological Z1-pure tests for OBS-26, OBS-27, OBS-29, OBS-31, OBS-33`
4. `[4/4]` — `docs(release): 12.2.6 [4/4] — PROJECT_MEMORY (OBS-25..33 closed, 12.x CLOSED, OBS-30 sync) & Raport_wdrozenia_12.2.6`

Zmodyfikowano / utworzono wyłącznie `7` dozwolonych plików:

- [series_memory.py](../series_memory.py) *(`OBS-27`: nadpisywanie przestarzałych wpisów `quality_gate` / `EpisodeQualityGate` w RAM przez `AniList` + normalizacja `gender_raw` + ochrona `source == "anilist"` w `_reconcile_registry_gender_in_memory`)*
- [whisper_disambiguator.py](../whisper_disambiguator.py) *(`OBS-33`: metoda `_match_sentence_final_particle` dla `FEMALE_SENTENCE_PARTICLES` i `MALE_SENTENCE_PARTICLES`)*
- [translator.py](../translator.py) *(`OBS-26` w `is_song_line`, `OBS-29` w pętli eksportu + `_capitalize_leading_dialogue_char`, `OBS-31` w `_is_speaker_change_lowercase`, `OBS-33` w `_actor_has_verified_gender`, `_prepare_batch_prompt`, `_process_phase1_only`, `_record_batch_results`, `_arbitrate_speaker_gender`; **`0 B` diffu w `_resolve_line_addressee`**)*
- [test_standard_12_2_6.py](../tests/test_standard_12_2_6.py) *(`5` nietautologicznych testów `100% Z1-pure`)*
- [PROJECT_MEMORY.md](../PROJECT_MEMORY.md) *(`OBS-30` synchronizacja do `12.2.6` / `560 passed`, zamknięcie `12.2.4` / `12.2.5` / `12.x`, korekta `E2`, domknięcie `OBS-25..33`, wpis `ARB-089`)*
- [Raport_wdrozenia_12.2.5.md](Raport_wdrozenia_12.2.5.md) *(`OBS-30` — korekta błędnego opisu odrzuconego `E2` w `L49`)*
- [Raport_wdrozenia_12.2.6.md](Raport_wdrozenia_12.2.6.md) *(niniejszy raport)*

**Bezwzględne `0 B` diffu:** wszystkie `30` plików chronionych Z16 (`avt_linter.py`, `verifier.py`, `client_factory.py`, `rules.py`, `test_system.py`, `verify_purity.py`, `pricing_guard.py`, `main.py`, `context_cache.py`, `series_memory/.onomastic_lexicon.json`, wszystkie `20` plików `series_memory/*_bible.json` na dysku — brak `-AllowZ16Amendment`), `scene_discourse.py` (`DEF-02` — brak `-AllowSceneDiscourse`), `translator.py:_resolve_line_addressee`, `speaker_diarizer.py`, `profiler.py`, `pipeline_logger.py`, `model_resolver.py`, `sign_detector.py`, `metadata.py` oraz `README.md`.

---

## 2. Specyfikacja poprawek (`OBS-26`, `OBS-27`, `OBS-29`, `OBS-30`, `OBS-31`, `OBS-33`) i zamknięcia rejestru

### 2.1. `OBS-26` — [translator.py](../translator.py) (`is_song_line`)
- W `is_song_line(ev, text)` przy detekcji symboli muzycznych (`♪`, `♫`, `🎶`, `♬`) tekst rozbijany jest na niepuste wiersze (`\\N|\\n|\n`), po czym wykrywany jest dwugłos z myślnikami dialogowymi (`len(rows) >= 2`, każdy wiersz po pominięciu tagów `{...}` i białych znaków zaczyna się od `-`/`–`/`—`).
- Gdy w dwugłosie co najmniej jeden wiersz nie zawiera symbolu muzycznego (`- ♪ Verse ♪\N- Spoken dialogue`), `is_song_line` zwraca **`False`**, dzięki czemu kwestia trafia do tłumaczenia F1/F2, nie jest pomijana przy eksporcie `.ass` i nie otrzymuje nadmiarowego owinięcia `♪ ... ♪`.
- Czyste wiersze piosenek (1-wierszowe `♪ ... ♪`, wielowierszowe bez myślników `♪ Line 1\NLine 2 ♪`, duety `- ♪ ... ♪\N- ♪ ... ♪` oraz zdarzenia ze stylem `OP/ED/Song/Karaoke`) nadal zwracają **`True`**.

### 2.2. `OBS-27` — [series_memory.py](../series_memory.py) (`synchronize_from_metadata_and_profile`, `_reconcile_registry_gender_in_memory`)
- W `synchronize_from_metadata_and_profile`:
  - `gen_norm` obsługuje teraz zarówno `gender_raw` (`Female`/`Male`), jak i polskie etykiety `gender` (`kobieta / dziewczyna`, `mężczyzna / chłopak`) emitowane przez `metadata.py`.
  - Flaga `is_stale_qg` wykrywa zarówno jawne `"source": "quality_gate"`, jak i historyczne rekordy bez klucza `"source"` zawierające `"zweryfikowano przez EpisodeQualityGate"` w opisie (rzeczywisty stan bazy *MGRP* na dysku), nadpisując je wyłącznie **w pamięci RAM** do zweryfikowanego rekordu `source="anilist"` (`gender`, `grammatical_gender`, `confidence=0.95`, `priority="P0"`). Rekordy kanoniczne `source == "anilist"` lub bez adnotacji `quality_gate` pozostają chronione; pliki `*_bible.json` na dysku nie są modyfikowane (`0 B`).
- W `_reconcile_registry_gender_in_memory`: zweryfikowane rekordy `source == "anilist"` nie mogą zostać nadpisane z powrotem przez historyczny tag relacji (`[MĘŻCZYZNA (Adresat)...]`); zamiast tego nieaktualny tag w relacji (`relations`/`relationships` w RAM) zostaje wyrównany do płci `AniList`.

### 2.3. `OBS-29` — [translator.py](../translator.py) (`_capitalize_leading_dialogue_char` + eksport `final_subs.events`)
- Dodano czystą funkcję `_capitalize_leading_dialogue_char(text: str) -> str`, która pomija wiodące tagi ASS `{...}`, białe znaki oraz opcjonalny myślnik dialogowy `- `, po czym kapitalizuje pojedynczą pierwszą małą literę (`ch.islower()`), z bezwzględną ochroną wielokropków (`...` i `…`).
- W pętli eksportującej `final_subs.events` stan `dropped_prev_clutter` jest ustawiany na `True` po odrzuceniu kwestii przez `is_isolated_paralinguistic_clutter` (`continue`) i konsumowany/resetowany na kolejnej zachowanej kwestii dialogowej (`not is_sign_flag` i nie `is_staff_flag`/`is_song_line`).

### 2.4. `OBS-31` — [translator.py](../translator.py) (`_is_speaker_change_lowercase`)
- `_resolve_spk` w `_is_speaker_change_lowercase` odczytuje kolejno pola `"speaker_name"`, `"speaker"`, `"actor"`, `"raw_actor"`, ignorując wartości z `_UNKNOWN_SPK` (`{"", "unknown", "/", "postać"}`) — eliminacja ślepej plamy, gdy F1 zwróci `"Postać"` lub `""` dla znanego `raw_actor` typu `CUSTOMER A`.
- W gałęzi nieznanego mówcy obliczana jest **znakowa** różnica czasu `signed_gap_ms` (bez przedwczesnego `max(0, ...)`): zmianę mówcy wyzwala przerwa `signed_gap_ms >= 3500` **lub** wyraźna nakładka czasowa `signed_gap_ms <= -300` (np. `-650 ms`). Reguła wielokropków (`...`, `…`) pozostaje nienaruszona.

### 2.5. `OBS-33` — [whisper_disambiguator.py](../whisper_disambiguator.py) & [translator.py](../translator.py)
- **Część 1 (`whisper_disambiguator.py`):** Wprowadzono `_match_sentence_final_particle` dla `FEMALE_SENTENCE_PARTICLES` i `MALE_SENTENCE_PARTICLES` zamiast dopasowania gołych podciągów (`m in jp_lower`). Tokeny CJK dopasowywane są wyłącznie na końcu zdania lub przed znakiem interpunkcyjnym/klauzulą (`(?=$|[\s.,。、！？!?…」』\)\]~〜])`), a tokeny ASCII/romaji z dodatkową lewą granicą frazy (`(?:^|[\s,、。!?！？])`). Eliminuje to fałszywe trafienia wewnątrz słów (`のよ` w `のように`, `こと` w `のことを`, `わ` w `わかる`, `wa` w `watashi`, `kai` w `sekai`).
- **Część 2 (`translator.py`):**
  - `_actor_has_verified_gender` wymaga potwierdzonej płci `MALE`/`FEMALE` w `SeriesBible`, `character_registry` lub `actor_gender_consensus` — sam wpis `gender="UNKNOWN"` (np. `ELDER A` / `OLD PERSON`) nie ustawia `has_named_rec=True` i nie dostaje fałszywego `speaker_gender_source == "p0_bible"`.
  - `_prepare_batch_prompt` oraz `_process_phase1_only` nie przekazują `scene_female_only=True` do `arbitrate_event_telemetry` dla aktora bez płci `MALE`/`FEMALE`, jeśli aktywna sekwencja w `dramatic_sequences` ma `female_only_scene == False`.
  - `_record_batch_results` blokuje nadpisywanie `self.episode_scene_genders[orig_idx]` przez `infer_scene_cast_from_text` wewnątrz sekwencji mieszanych (`female_only_scene == False` i `male_only_scene == False`).
  - `_arbitrate_speaker_gender` (wraz z użyciem `_match_sentence_final_particle` i `_match_jp_token` dla `jp_female_marker`) i `_process_phase1_only` rozdzielają alert `prymat_akustyczny` od `"p0_bible"`, mapując go deterministycznie na `"whisper_marker"` albo `"f0_audio"`.

### 2.6. `OBS-30` & Formalne Zamknięcie `OBS-25..33` (`0` otwartych obserwacji)
- **`OBS-30` (`FIXED IN 12.2.6 / AWAITING AUDIT`):** Zsynchronizowano przestarzałe etykiety `12.2.4` / `549 passed` w [PROJECT_MEMORY.md](../PROJECT_MEMORY.md) do stanu `12.2.6` / `560 passed`, odnotowano `12.2.4 (S2) CLOSED — PASS` i `12.2.5 CLOSED — ACCEPT`, zamknięto mapę `12.x` (`CLOSED — ACCEPT`) oraz skorygowano błędny opis odrzuconego **`E2`** w `PROJECT_MEMORY.md` i `Raport_wdrozenia_12.2.5.md:49` na rzeczywisty: *deterministyczny gate `F0 < 135 Hz` w `avt_linter.py` (wymagałby `Z16-amendment #18`)*.
- **`OBS-25` (`CLOSED — ACCEPTED RISK`):** Przy `2` kluczach API na produkcji mechanizm dysponuje pełnymi `2` próbami `standard`; zmiana wymagałaby `Z16-amendment #18` na `verifier.py`; wznowienie wyłącznie przy zejściu do `1` klucza API.
- **`OBS-32` (`CLOSED — WONTFIX`):** Jednorazowy wybór leksykalny LLM na linii obejrzanej przez `F2 score=210`; deterministyczne łatanie złamałoby reguły `Z1`/`Z3`.

---

## 3. Obowiązkowy Audyt 5 Warstw (`CORNERSTONE.md` Prawo 12)

| Warstwa | Moduły | Zakres wdrożenia / weryfikacja izolacji | Status |
| --- | --- | --- | --- |
| **Warstwa 1 (Whisper / Sygnał)** | [whisper_disambiguator.py](../whisper_disambiguator.py), [speaker_diarizer.py](../speaker_diarizer.py), [metadata.py](../metadata.py) | Granice końcowozdaniowe `_match_sentence_final_particle` dla `FEMALE_SENTENCE_PARTICLES` / `MALE_SENTENCE_PARTICLES`; `0 B` diffu w `speaker_diarizer.py`, `metadata.py` i `profiler.py`. | `PASS` |
| **Warstwa 2 (Pamięć Serii & Dyskurs)** | [series_memory.py](../series_memory.py), [scene_discourse.py](../scene_discourse.py) | Nadpisywanie przestarzałych wpisów `quality_gate` / `EpisodeQualityGate` w RAM przez `AniList` (`gender_raw` + `gender`) oraz ochrona `source == "anilist"` w `_reconcile_registry_gender_in_memory`; **`0 B` diffu** w `scene_discourse.py` oraz wszystkich `20` plikach `*_bible.json` na dysku. | `PASS` |
| **Warstwa 3 (Kontrakt F1/F2 & Kanon)** | [translator.py](../translator.py), [rules.py](../rules.py), [verifier.py](../verifier.py) | Odblokowanie mieszanych linii `♪` + dialog (`is_song_line`), strażnik aktora `UNKNOWN` w sekwencji mieszanej (`_actor_has_verified_gender`, `_prepare_batch_prompt`, `_process_phase1_only`, `_record_batch_results`), rozdzielenie `prymat_akustyczny` na `whisper_marker`/`f0_audio`, `_is_speaker_change_lowercase` z `raw_actor` i nakładką `<= -300 ms`; **`0 B` diffu** w `rules.py`, `verifier.py` i `_resolve_line_addressee`. | `PASS` |
| **Warstwa 4 (Eksport, Linter & Bramka)** | [translator.py](../translator.py), [avt_linter.py](../avt_linter.py), [pipeline_logger.py](../pipeline_logger.py) | Kapitalizacja pierwszej litery po dropie `is_isolated_paralinguistic_clutter` przy eksporcie `.ass` (`_capitalize_leading_dialogue_char`) z ochroną `...`/`…`; **`0 B` diffu** w `avt_linter.py`, `pipeline_logger.py`, `pricing_guard.py` i `main.py`. | `PASS` |
| **Warstwa 5 (Tarcza Regresyjna CI/CD & Docs)** | [test_standard_12_2_6.py](../tests/test_standard_12_2_6.py), [PROJECT_MEMORY.md](../PROJECT_MEMORY.md), [Raport_wdrozenia_12.2.5.md](Raport_wdrozenia_12.2.5.md), [Raport_wdrozenia_12.2.6.md](Raport_wdrozenia_12.2.6.md) | `5/5` testów `Z1-pure` w `test_standard_12_2_6.py`, `560/560` w `tests/`, `4/4` bramki CI/CD (`12/12`, `8/8`, `12/12`, `15/15`), offline replay `4` serii, synchronizacja `OBS-30` i zamknięcie `OBS-25..33` + `12.x`. | `PASS` |

---

## 4. Wyniki Offline Replay na 4 seriach (`0.00 PLN`, zero wywołań API)

*(Replay wykonano w pamięci RAM na historycznych logach `logs/*_events.jsonl`, śladach `*_full_trace.log` oraz bazach `series_memory/*_bible.json` bez zapisu na dysk i przy koszcie API równym `0.00 PLN`.)*

1. **MGRP: Restart S01E08 (`OBS-26` + `OBS-27`):**
   - **Przed (`full_trace.log:3766–3767`, `series_memory/Mahou_Shoujo_Ikusei_Keikaku_restart_bible.json`):** `Linia #138` (`"- ♪ Stricken by the loss of love ♪\N- We were having fun at karaoke,"`) oraz `Linia #139` (`"- ♪ The jealousy of Twenty Faces ♪\N- and suddenly it ended."`) były pomijane jako piosenki, a w bazie `Magical Daisy` i `Nokkochan` posiadały wpis `MALE` / `MĘŻCZYZNA (zweryfikowano przez EpisodeQualityGate)` (dodatkowo relacja `Nokkochan -> Magical Daisy` zawierała `[MĘŻCZYZNA (Adresat)]`).
   - **Po `12.2.6` (RAM):** `is_song_line` dla obu mieszanych kwestii zwraca **`False` / `False`**, a `SeriesBible.synchronize_from_metadata_and_profile` przy zachowaniu `0 B` diffu na dysku zmienia w RAM `Magical Daisy` → `FEMALE / FEMININE (source=anilist)`, `Nokkochan` → `FEMALE / FEMININE (source=anilist)` oraz aktualizuje relację `Nokkochan -> Magical Daisy` do `[KOBIETA (Adresat) - W 2. os. lp. 'ty' wymóg form żeńskich: byłaś / zrobiłaś / jesteś pewna]`.
2. **Chitose-kun Part 2 - 07 (`OBS-29` — `logs/chitose..._-_07..._events.jsonl`):**
   - **Przed:** `ID 219` (`"Man…"` → `"Ech…"`) zostało usunięte przez anty-clutter, pozostawiając `ID 220` (`"Nothing's going right."` → `"nic nie idzie tak, jak trzeba."`) z małej litery.
   - **Po `12.2.6`:** `ID 219` zostaje odrzucone (`is_isolated_paralinguistic_clutter == True`), po czym kolejna zachowana linia `ID 220` eksportuje się jako **`"Nic nie idzie tak, jak trzeba."`**.
3. **Chii Fuyo - 08 (`OBS-31` + `OBS-33` — `logs/chii_fuyo..._-_08..._events.jsonl`):**
   - **Przed:** `ID 23` (`actor=""`, `raw_actor="CUSTOMER A"`, nakładka `-650 ms` po `ELSIE` kończącym się na `64880 ms`, `linter_pl="posłuchaj nowej teorii!"`) nie wyzwalało strażnika małej litery; `OLD PERSON` `ID 37–39` dostawało `(FEMININE)` (w `ID 38` również `speaker_gender_source="p0_bible"`) wskutek trafień `"のよ"` w `"のように"` i `"こと"` w `"のことを"`.
   - **Po `12.2.6`:** `MultimodalTranslator._is_speaker_change_lowercase` na rzeczywistym rekordzie `ID 22 -> ID 23` zwraca **`True`**, a `WhisperDisambiguator.disambiguate_line` na `ID 37` (`"口癖のように言っていたらしい"`), `ID 38` (`"グレンダを慕う半分と彼に伴って応獣の牙を抜けた集団のことを"`) oraz `ID 39` (`"...集団のことを..."`) zwraca wyłącznie `speaker_gender=None` (wraz z testem integracyjnym `_process_phase1_only` dla aktora `UNKNOWN` w scenie mieszanej potwierdzającym brak `FEMININE` i brak `p0_bible`).
4. **Sasaki S2-08 & Hyouken S2-08 (`0` regresji):**
   - **Sasaki S2-08:** `9/9` kwestii `Peeps` zachowuje w `SceneDiscourseGraph.arbitrate_event_telemetry` **`MASCULINE`** (`9/9` w logu i `9/9` w replayu), a spośród `326` linii dialogowych `0` dostaje fałszywe `is_song_line == True`.
   - **Hyouken S2-08:** spośród `489` linii dialogowych `0` dostaje fałszywe `is_song_line == True`, a kontrolny zestaw czystych wersów `OP_Romaji` / `ED_Kanji` / dwuwiersza bez myślników / duetu `♪`+`♪` zachowuje `4/4 True`.

---

## 5. Wyniki testów, bramek CI/CD i statystyka diffu (`d7ea310..HEAD`)

- **Nowe testy `12.2.6` ([test_standard_12_2_6.py](../tests/test_standard_12_2_6.py)):** **`5 passed in 5.50s`** (`0 failed`):
  - `test_obs26_mixed_song_and_dialogue_line_is_not_skipped_while_pure_songs_stay_preserved`
  - `test_obs27_anilist_verified_gender_overrides_stale_quality_gate_in_ram_without_overriding_anilist`
  - `test_obs29_clutter_drop_capitalizes_following_lowercase_line_but_preserves_ellipsis`
  - `test_obs31_speaker_change_lowercase_uses_raw_actor_and_negative_overlap`
  - `test_obs33_whisper_midword_particles_and_unknown_actor_never_emit_false_feminine_or_p0_bible`
- **Pełny katalog `tests/`:** **`560 passed in 279.72s (0:04:39)`** (`0 failed`).
- **Pakiet `test_system.py -m "not slow" -q`:** **`70 passed, 1 failed, 153 deselected in 26.55s`**:
  - `1` pre-existing `FAIL`: `TEST 81` (`test_batch_coalescence_ssot_prompt_and_cot_streamlining_guard` @ `test_system.py:6394` — brak literalnego nagłówka `"THE 3-STAGE EDITORIAL FUNNEL"` wewnątrz Z16-zamrożonego `verifier.py:verify_batch`; `git diff d7ea310..HEAD -- verifier.py test_system.py` = `0 B`).
- **4 bramki kwalifikacyjne CI/CD (`100% PASS`):**
  - [verify_purity.py](../verify_purity.py): **`12/12 PASS`**
  - [verify_8_fixes.py](../verify_8_fixes.py): **`8/8 PASS`**
  - [verify_12_fixes.py](../verify_12_fixes.py): **`12/12 PASS`**
  - [verify_ultimate_pipeline.py](../verify_ultimate_pipeline.py): **`15/15 PASS`**
- **Statystyka diffu kodu i testów przed commitem `[4/4]` (`git diff --stat d7ea310..0e3ccd6`):**
  - `series_memory.py`: `58` linii (`50+ / 8-`)
  - `translator.py`: `237` linii (`198+ / 39-`, w tym `0 B` w `_resolve_line_addressee`)
  - `whisper_disambiguator.py`: `34` linie (`31+ / 3-`)
  - `tests/test_standard_12_2_6.py`: `455` nowych linii (`100% Z1-pure`)
  - Z commitem `[4/4]` (`PROJECT_MEMORY.md`, `Raport_wdrozenia_12.2.5.md`, `Raport_wdrozenia_12.2.6.md`) łączny diff `d7ea310..HEAD` obejmuje dokładnie `7` dozwolonych plików przy `0 B` diffu na wszystkich `30` plikach Z16 oraz `scene_discourse.py`.
