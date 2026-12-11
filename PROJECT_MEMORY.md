# 🧠 PAMIĘĆ PROJEKTU I STANU SESJI ANTIGRAVITY (PROJECT MEMORY & OPERATIONAL TELEMETRY)

Dokument ten stanowi zsynchronizowany rejestr stanu operacyjnego potoku, telemetrii CI/CD, historii incydentów oraz most wiedzy pomiędzy komputerami roboczymi (PC 1 i PC 2). Zasady normatywne definiuje wyłącznie `AGENTS.md` (Standard 9.1).

---

## 🎯 1. AKTUALNY STATUS POTOKU (Stan na 2026-12-09 — Standard 12.3.1a: Mikro-hotfix toolingowy bramki offline `tools/audit_e1_gate.py` na bazie `56de791` / `2c2816c`, `0 B` diffu w silniku i Z16)
- **Aktualny certyfikowany standard produkcyjny:** `Standard 12.3.1a (mikro-hotfix toolingowy bramki tools/audit_e1_gate.py [GENDER_2P_MISMATCH, PLURAL_VIRILITY_CONFLICT, HONORIFIC_LEAK, CONTROL_CHAR_LEAK / EMPTY_DIALOGUE_LINE / EN_LEAK, HEALTH_SUMMARY INFO] + 5/5 test_standard_12_3_1a.py PASSED; 619/619 tests/ PASSED; verify_purity.py 12/12 CZYSTY; 0.00 PLN; 0 B diffu w silniku tłumacza, Z16 [30/30], DEF-02 [scene_discourse.py] oraz series_memory/*_bible.json [20/20]; Poziom A gotowy na start Fazy 3)`
- **Commit certyfikacji kodu:** `7c1aa94` (`12.3.1a [1/2]` tooling + testy) + `HEAD` (`12.3.1a [2/2]` dokumentacja `ARB-097` i raport; na bazie certyfikowanego silnika `12.3.1` @ `79b1698` i angielskiego `README.md` @ `56de791`/`2c2816c` w dokładnie `4` plikach listy `T1`)
- **Commity implementacyjne 11.1:** `5b7306d` (Commit 1), `5b17ea7` (Commit 2), `2b4bc7d` (Commit 3), `8b72887` (Commit 4), `8a7dd31` (Commit 5), `218af2e` (Commit 6)
- **Commity Hotfixu 11.1.1:** `328729f` (Commit 1), `9de0b83` (Commit 2), `07c4684` (Commit 3), `96acac7` (Commit 4)
- **Commity Hotfixu 11.1.2:** `74766d8` (Commit 1), `1b540e3` (Commit 2), `8313658` (Commit 3), `326b7e0` (Commit 4)
- **Commity Hotfixu 11.1.2a:** `d310969` (Commit 1), `a928569` (Commit 2)
- **Commity Hotfixu 11.1.3:** `25e9300` (Commit 1), `ed9dc5f` (Commit 2), `879fb04` (Commit 3)
- **Commity Hotfixu 11.1.3a:** `4be5ab0` (Commit 1), `842b9e9` (Commit 2), `7011407` (Commit 3)
- **Commity Hotfixu 11.1.4:** `a6d40bb` (Commit 1), `38ad629` (Commit 2), `3057e97` (Commit 3)
- **Commity Hotfixu 11.1.4a:** `1b4d52a` (Commit 1), `d4a456c` (Commit 2), `4eb863c` (Commit 3)
- **Commity Hotfixu 11.1.4b:** `03db100` (Commit 1), `bd52c4c` (Commit 2), `dd950ba` (Commit 3)
- **Commity Hotfixu 11.1.5:** `13afb42` (Commit 1), `3c70a55` (Commit 2), `79f6e69` (Commit 3)
- **Commity Hotfixu 11.1.6:** `d69d3f3` (Commit 1), `0651e17` (Commit 2), `79e5960` (Commit 3)
- **Commity Hotfixu 11.1.7:** `854a4b3` (Commit 1), `a733c06` (Commit 2), `928fa55` (Commit 3)
- **Commity Standardu 11.2.0:** `c197db7` (Commit 1), `b113308` (Commit 2), `1772034` (Commit 3)
- **Commity Hotfixu 11.2.1:** `bf03d84` (Commit 1), `5e11cc9` (Commit 2), `208388c` (Commit 3)
- **Commity Hotfixu 11.2.2:** `bacb2d9` (Commit 1), `1c18bef` (Commit 2), `24b4a51` (Commit 3)
- **Commity Hotfixu 11.2.3:** `2ae94bf` (Commit 1), `d6f7355` (Commit 2), `0132db0` (Commit 3)
- **Commity Standardu 11.2.5:** `dcbbe50` (Commit 1), `37029a4` (Commit 2), `f132841` (Commit 3)
- **Commity Standardu 11.2.6:** `c0361b8` (Commit 1), `35aefe9` (Commit 2), `9e5c8e6` (Commit 3)
- **Commity Standardu 11.2.7:** `e501090` (Commit 1), `e63204e` (Commit 2), `ef6f884` (Commit 3)
- **Commity Standardu 11.2.8:** `fcffa05` (Commit 1), `097054a` (Commit 2), `dfb73ad` (Commit 3)
- **Commity Standardu 11.2.9:** `e17e563` (Commit 1), `792cb97` (Commit 2), `a4f8f30` (Commit 3)
- **Commity Standardu 11.2.10:** `195f151` (Commit 1), `4a5620b` (Commit 2), `d3ccbbb` (Commit 3), `4373b99` (Commit 4), `3539a8a` (Commit 5), `3394289` (Commit 6)
- **Commity Standardu 11.2.11:** `b1536fd` (Commit 1), `93cc90b` (Commit 2), `252aee4` (Commit 3)
- **Commity Standardu 11.2.12:** `88e771f` (Commit 1), `6875bdb` (Commit 2), `518ea55` (Commit 3)
- **Commity Standardu 11.2.13:** `b08c42e` (Commit 1), `d3fe0ec` (Commit 2), `7414ae2` (Commit 3)
- **Commity Standardu 11.2.14:** `6f25edc` (Commit 1), `61b1a9f` (Commit 2), `402f86a` (Commit 3)
- **Commity Standardu 11.2.15:** `0e42387` (Commit 1), `74f65b4` (Commit 2), `ba52095` (Commit 3)
- **Commity Standardu 11.2.16:** `bef0e51` (Commit 1), `6d65ba0` (Commit 2), `3dcb70c` (Commit 3)
- **Commity Standardu 11.2.17:** `e6e3161` (Commit 1), `0175847` (Commit 2), `4948cb9` (Commit 3)
- **Commity Standardu 11.2.18:** `90ddeb7` (Commit 1), `b536d22` (Commit 2), `8d80bf1` (Commit 3)
- **Commity Standardu 11.2.19:** `be13cb6` (Commit 1), `9f8ea35` (Commit 2), `7b73a2c` (Commit 3)
- **Commity Standardu 11.2.20:** `5f04bac` (Commit 1), `a2594f9` (Commit 2), `9a9d88e` (Commit 3)
- **Commity Standardu 11.2.21:** `376e7f4` (Commit 1), `feaa9a0` (Commit 2), `5df315d` (Commit 3)
- **Commity Hotfixu 11.2.21a:** `9650713` (Commit 1)
- **Commity Standardu 11.2.22:** `f021602` (Commit 1), `f1b7349` (Commit 2), `16f574b` (Commit 3)
- **Commity Standardu 11.2.23:** `44a61cf` (Commit 1), `c33e220` (Commit 2), `4aae11a` (Commit 3)
- **Commity Hotfixu 11.2.23a:** `5f0ba5a` (Commit 1), `d0e23dd` (Commit 2), `e595b52` (Commit 3)
- **Commity Standardu 11.2.24:** `0910539` (Commit 1), `6b500a2` (Commit 2), `6852a5a` (Commit 3)
- **Commity Standardu 11.2.25:** `e4bdf85` (Commit 1), `22ddc18` (Commit 2), `0961c31` (Commit 3)
- **Commity Standardu 11.2.26:** `96f5730` (Commit 1), `58a362d` (Commit 2), `a5eee94` (Commit 3)
- **Commity Standardu 11.2.27:** `5b940f2` (Commit 1), `ffa8bdb` (Commit 2), `6f1b310` (Commit 3)
- **Commity Standardu 11.2.28:** `22cbbd1` (Commit 1), `0933e73` (Commit 2), `d853d79` (Commit 3)
- **Commity Mikro-Hotfixu 11.2.28a:**
  * Commit 1 (`56cebbf`): `fix(pipeline): Hotfix 11.2.28a — BUG #1 (OBS-15c quotes), BUG #2 (OBS-15b rich desc), scene_snapper ev.name (0 B diff Z16)`
  * Commit 2 (`818f1ec`): `test(pipeline): Hotfix 11.2.28a — regression tests for BUG #1, BUG #2, OBS-09 negative (LUKA #4) & ev.name` — **NOWY COMMIT CERTYFIKACJI KODU**
  * Commit 3 (`365e260`): `docs(release): Hotfix 11.2.28a — sync OBS-03..OBS-15 & KNOWN GAP registry in PROJECT_MEMORY & Raport_wdrozenia_11.2.28`
- **Commity Standardu 12.0.0 (Etap 1):**
  * Commit 1 (`8979eb3`): `fix(ingestion): 12.0.0 [1/6] — clean prosody/Whisper/StyleMatrix signals & RAM hygiene (A-1, A-2, A-3, E-1, E-2)`
  * Commit 2 (`0de71c0`): `feat(profiler): 12.0.0 [2/6] — stylistic data bridge, sequence tone & Bible glossary feed (B-1, B-2, B-3, D-1)`
  * Commit 3 (`93b1f5c`): `perf(prompts): 12.0.0 [3/6] — Zero-Cache SSOT dedup, episode SIGN dedup & stylistic F2 scoring (F-2/C-1, F-3, D-2)`
  * Commit 4 (`8f0c0bc`): `perf(phase2): 12.0.0 [4/6] — consolidated F2 batches, thread-safe retry observer (OBS-06) & A/B harness (F-1, H-3)`
  * Commit 5 (`bc5c5f2`): `feat(learning): 12.0.0 [5/6] — TM quality_tier auto-ingestion & user-edit diff CLI (G-1, G-2)` — **NOWY COMMIT CERTYFIKACJI KODU**
  * Commit 6 (`1ebbea1`): `docs(release): Standard 12.0.0 — PROJECT_MEMORY (ARB-081), Raport_wdrozenia_12.0.0 & link hygiene`
- **Commity Mikro-Hotfixu 12.0.0a:**
  * Commit 1 (`db12547`): `fix(pipeline): Hotfix 12.0.0a — BUG #1 (A-1 2-tuple), BUG #2 (F-1 scene_diagnosis), BUG #3 (A/B harness), BUG #4 (G-1 anime_title), BUG #5 (F-3 ASS tags)`
  * Commit 2 (`23290c7`): `test(pipeline): Hotfix 12.0.0a — regression tests for BUG #1..#5 in tests/test_standard_12_0_0.py` — **NOWY COMMIT CERTYFIKACJI KODU**
  * Commit 3 (`b7112d7`): `docs(release): Hotfix 12.0.0a — update PROJECT_MEMORY (ARB-081) & Raport_wdrozenia_12.0.0`
- **Commity domykające 12.0.0 (Tools & Hotfix 12.0.0b):**
  * `0ab2d94`: `fix(tools): add visual_type for is_sign, load profile_brief & .env in verify_f2_consolidation_ab.py`
  * `e6116ee` (`12.0.0b`): `fix(12.0.0b): default AVT_CONSOLIDATE_F2=0 after A/B rollback & align Zero-Cache Lean CostGovernance ceiling to 6.00 PLN` *(formalna adnotacja Z16: zmiana sufitu `4.00 → 6.00 PLN` dla Hydrogen Zero-Cache Lean w `pricing_guard.py` zatwierdzona przez Operatora)*
- **Commity Standardu 12.1.0 (Pakiet A):**
  * Commit 1 (`6a4bbce`): `fix(pipeline): 12.1.0 [1/4] — F2 split-sentence & echo pair consistency guard (A-1)`
  * Commit 2 (`74b8820`): `fix(pipeline): 12.1.0 [2/4] — directional T-V register pinning, aristocratic title lock & spoken numeric expansion (A-3, A-4, A-5)`
  * Commit 3 (`bfc9b58`): `test(pipeline): 12.1.0 [3/4] — non-tautological production-schema tests for A-1, A-3, A-4, A-5 in tests/test_standard_12_1_0.py`
  * Commit 4 (`287400d`): `docs(release): 12.1.0 [4/4] — PROJECT_MEMORY (OBS-16, D-1 REJECTED, 12.0.0b, ARB-082) & Raport_wdrozenia_12.1.0`
- **Commit Mikro-Hotfixu 12.1.0a:**
  * `bd4c76b`: `fix(12.1.0a): fix A-3 'Ty / Tytuł' T-V classification, A-1 modal rollback without period & A-5 ellipsis dot preservation`
- **Commity Standardu 12.2.0:**
  * Commit 1 (`7f897cd`): `fix(discourse): 12.2.0 [1/6] — OBS-13a local-window polylogue Z2 addressee guard & 6-8 line F1 history`
  * Commit 2 (`0581d27`): `fix(discourse): 12.2.0 [2/6] — OBS-13b collective/chorus speaker F0 shield & default VIRILE group`
  * Commit 3 (`bbdcbdb`): `fix(pipeline): 12.2.0 [3/6] — OBS-13c real target_confidence 0.90 Z2 gate & C-1 read-only F2 neighbors`
  * Commit 4 (`9947688`): `fix(z16): 12.2.0 [4/6] — Z16-amendment #16: genre-adaptive F2 tone (C-2) & Filar CLXXI numerical parser (A-2)`
  * Commit 5 (`e58358b`): `test(pipeline): 12.2.0 [5/6] — non-tautological production-schema tests for OBS-13a/b/c, C-1, C-2, A-2 & DEF-02/A-3`
  * Commit 6 (`11bafcf`): `docs(release): 12.2.0 [6/6] — PROJECT_MEMORY (ARB-083, Z16-amendment #16, OBS-13 CLOSED, D-1 REJECTED) & Raport_wdrozenia_12.2.0`
- **Commit Mikro-Hotfixu 12.2.0a:** `de4aeb2` — `fix(12.2.0a): align F1 header with 0.90 Z2 gate, preserve dyadic/ping-pong T-V at 0.80 fallback, keep female-only collectives NON_VIRILE & word-safe C-2 truncation`
- **Docs Commit 12.2.0b:** `1bb868c` — `docs(release): 12.2.0b — benchmark metrics, OBS-17/OBS-18 registry, final 12.x closure`
- **Commit Bramki Z16/DEF-02:** `53751a4` — `feat(tools): add deterministic Z16 & DEF-02 diff lock gate (check_z16_lock.ps1)`
- **Commity Mikro-Hotfixu 12.2.1 (`OBS-19..OBS-23`):**
  * Commit 1 (`e06c224`): `fix(pipeline): 12.2.1 [1/3] — OBS-19 + OBS-20 (typografia F2: kropki po kursywie i wielowierszowa kursywa)`
  * Commit 2 (`05798bc`): `fix(pipeline): 12.2.1 [2/3] — OBS-21 + OBS-22 (guard '/' w rejestrze/kolektywach + glosariusz i filtr bliskości Sign OCR)`
  * Commit 3 (`40053a2`): `fix(pipeline): 12.2.1 [3/3] — OBS-23 (priorytet catchphrases, scoring F2 literówek/zapowiedzi) + tests + docs`
- **Commit Mikro-Hotfixu 12.2.1a (`BUG #1–#3`):** `d16b869` — `fix(12.2.1a): eliminate false positives in OBS-23 typo & announcement F2 detectors + sync 12.2.1a docs`
- **Commity Mikro-Hotfixu 12.2.2 (`U1–U8`):**
  * Commit 1 (`193810f`): `feat(logger): 12.2.2 [1/2] — U1–U8 observability upgrade (F2 score breakdown, line_ids/rules/A-1/A-3/C-1 telemetry, f2_raw/post_f2/EQG diffs, whisper_tags/acoustics batch_id, atomic checkpoint, A/B off-by-one fix)`
  * Commit 2 (`2611a3a`): `test(logger): 12.2.2 [2/2] — non-tautological U1–U8 observability tests + PROJECT_MEMORY & Raport_wdrozenia_12.2.2`
- **Commit Mikro-Hotfixu 12.2.2a (`BUG #1 w U2`):** `21d64c3` — `fix(12.2.2a): propagate A-1/C-1 notes from F2 selector to line_evolution and match real C-1 tags`
- **Commity Standardu 12.2.3 (`Q1 + Q3 + Q4 + Q2 Faza 1`) + `12.2.3a`:**
  * Commit 1 (`58ef381`): `fix(pipeline): 12.2.3 [1/5] — adaptive F2 cap (Q1)`
  * Commit 2 (`90edb34`): `fix(pipeline): 12.2.3 [2/5] — CPS>25 priority boost (Q3) + OBS-18 scene-cut uppercase guard (Q4)`
  * Commit 3 (`1229bb9`): `feat(pipeline): 12.2.3 [3/5] — opt-in Gemini Flex Inference for F1 (Q2 Phase 1)`
  * Commit 4 (`fc61e5e`): `test(pipeline): 12.2.3 [4/5] — non-tautological tests for Q1/Q3/Q4/Q2`
  * Mikro-Hotfix (`0f2c60b`): `fix(pipeline): 12.2.3a — preserve complex long visual sign priority alongside CPS>25 boost`
  * Commit 5 (`de8efcd`): `docs(release): 12.2.3 [5/5] — PROJECT_MEMORY & Raport_wdrozenia_12.2.3`
- **Commity Standardu 12.2.4 (`S2` + `Z16-amendment #17`):**
  * Commit 1 (`c30f5d0`): `fix(z16): 12.2.4 [1/4] — Z16-amendment #17: opt-in Gemini Flex Inference & 2x 503 fallback in verifier.py (S2)`
  * Commit 2 (`a8cbb3c`): `fix(z16): 12.2.4 [2/4] — Z16-amendment #17: Flex 0.5x rate accounting in pricing_guard.py + flex token counters in translator.py`
  * Commit 3 (`67e50f9`): `test(pipeline): 12.2.4 [3/4] — non-tautological HTTP & billing tests for S2 (verifier Flex + PricingGuard Flex)`
  * Commit 4 (`84a431b`): `docs(release): 12.2.4 [4/4] — PROJECT_MEMORY (Z16-amendment #17, Q2 PASS, R1 REJECT, OBS-25..27) & Raport_wdrozenia_12.2.4 (5-layer audit)`
- **Commity korekty README.md (`12.2.4`):** `7730826`, `8be87d6`
- **Commity Standardu 12.2.5 (`OBS-28` + `OBS-07` + `librosa.pyin` + E4-bis + E3):**
  * Commit 1 (`69a2a5a`): `fix(acoustics): 12.2.5 [1/5] — replace raw autocorrelation with filtered librosa.pyin in speaker_diarizer.py (E4-bis.3)`
  * Commit 2 (`e3a4e16`): `fix(profiler): 12.2.5 [2/5] — tighten female_only_scene reconciliation & non-human voice directive in profiler.py (E4-bis.2)`
  * Commit 3 (`5866f77`): `fix(pipeline): 12.2.5 [3/5] — block scene_female_only & high-F0 female forcing on anonymous/non-human speakers + E3 rule + logger fields (E4-bis.1/4, OBS-28, OBS-07)`
  * Commit 4 (`68924d9`): `test(pipeline): 12.2.5 [4/5] — non-tautological tests for OBS-28, OBS-07, librosa.pyin diarizer, and logger observability`
  * Commit 5 (`d7ea310`): `docs(release): 12.2.5 [5/5] — PROJECT_MEMORY (OBS-28/OBS-07/E1) & Raport_wdrozenia_12.2.5 (5-layer audit + 4-series offline replay)`
- **Commity Standardu 12.2.6 (`OBS-26`, `OBS-27`, `OBS-29`, `OBS-30`, `OBS-31`, `OBS-33` + zamknięcie rejestru otwartego):**
  * Commit 1 (`60590e9`): `fix(memory): 12.2.6 [1/4] — allow AniList verified gender to override stale quality_gate records in RAM (OBS-27)`
  * Commit 2 (`68a0c5c`): `fix(pipeline): 12.2.6 [2/4] — mixed song/dialogue lines, clutter-drop capitalization, overlap lowercase trigger, and K3/OBS-33 gender guards (OBS-26, OBS-29, OBS-31, OBS-33)`
  * Commit 3 (`0e3ccd6`): `test(pipeline): 12.2.6 [3/4] — non-tautological Z1-pure tests for OBS-26, OBS-27, OBS-29, OBS-31, OBS-33`
  * Commit 4 (`d9c18a1`): `docs(release): 12.2.6 [4/4] — PROJECT_MEMORY (OBS-25..33 closed, 12.x CLOSED, OBS-30 sync) & Raport_wdrozenia_12.2.6`
- **Commity Standardu 12.2.7 (`OBS-34..37` + `Z16-amendment #18` + `tools/audit_e1_gate.py`):**
  * Commit 1 (`0353b99`): `fix(memory): 12.2.7 [1/5] — remove gender-biased ^young prefix rule, block reverse age-variant inheritance, and filter institutional nouns in H2 (OBS-35, OBS-37)`
  * Commit 2 (`8e5976e`): `fix(pipeline): 12.2.7 [2/5] — add Honorific/Title Pleonasm & Case Guard in GlossaryManager, fix kusuriya canon keys, and protect \move/\an sign tags (OBS-34, OBS-36B)`
  * Commit 3 (`0562018`): `fix(linter): 12.2.7 [3/5] — Z16-amendment #18: parenthesis-depth-aware ASS tag tokenizer in normalize_ass_tags_and_sign_layout (OBS-36A)`
  * Commit 4 (`9d2767d`): `feat(audit): 12.2.7 [4/5] — add offline E1 gate script tools/audit_e1_gate.py and non-tautological Z1-pure tests (OBS-34..37)`
  * Commit 5 (`8f545d8`): `docs(release): 12.2.7 [5/5] — PROJECT_MEMORY (ARB-090, Z16-amendment #18, OBS-34..37 fixed, watch items updated) & Raport_wdrozenia_12.2.7`
- **Commity Mikro-Hotfixu 12.2.7a (`DEF-12.2.7-1`, `DEF-12.2.7-2` na bazie `8f545d8`):**
  * Commit 1 (`a2bd8c8`): `fix(pipeline): 12.2.7a [1/2] — normalize \N/ASS tags before title guard in GlossaryManager and isolate speaker segment in audit_e1_gate F0 check (DEF-12.2.7-1, DEF-12.2.7-2)`
  * Commit 2 (`910d736`): `docs(release): 12.2.7a [2/2] — update ARB-090 in PROJECT_MEMORY & Raport_wdrozenia_12.2.7 with DEF-12.2.7-1/2 fixes and clean 566+ test run`
- **Commity Standardu 12.2.8 (`GAP-1..5` + `OBS-40` + `P1..P3` na bazie `910d736`):**
  * Commit `[1/4]` (`0008cf0`): `fix(pipeline): 12.2.8 [1/4] — add vocative panie and \h to title guard, add future age-prefix, and scope kid to possessive only (GAP-1/OBS-34, GAP-2/OBS-35)` (`glossary_manager.py`, `series_memory.py`)
  * Commit `[2/4]` (`8866607`): `fix(memory): 12.2.8 [2/4] — replace static institutional noun list with 7-case stem matcher covering sci-fi/mecha in H2 (GAP-3/OBS-37)` (`series_memory.py`)
  * Commit `[3/4]` (`bde67cb`): `fix(audit): 12.2.8 [3/4] — order-independent MÓWCA F0 check with legacy P0 alias fallback and clutter-aware line count in audit_e1_gate (GAP-4/OBS-39, GAP-5/OBS-38)` (`tools/audit_e1_gate.py`)
  * Commit `[4/4]` (`4335e23`): `feat(pipeline): 12.2.8 [4/4] — guarantee F2 entry for CPS > 22 dialogue lines (OBS-40), add Z1-pure tests, and update PROJECT_MEMORY & Raport_wdrozenia_12.2.8` (`translator.py`, `tests/test_standard_12_2_8.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.2.8.md`)
- **Commity Standardu 12.2.9 (`OBS-41..44` + przywrócenie `Z3` na bazie `4335e23`):**
  * Commit `[1/4]` (`add434c`): `fix(pipeline): 12.2.9 [1/4] — restore combined_glossary precedence over profiler and block regressive F2 rollback in enforce_locked_glossary_terms (OBS-41, P2, Z3)` (`translator.py`)
  * Commit `[2/4]` (`39de674`): `fix(pipeline): 12.2.9 [2/4] — capitalize dialogue starts after full sentence end with main/top track isolation and add LOWERCASE_AFTER_SENTENCE_END to audit_e1_gate (OBS-42, P1)` (`translator.py`, `tools/audit_e1_gate.py`)
  * Commit `[3/4]` (`68dc9de`): `fix(memory): 12.2.9 [3/4] — purge preexisting institutional and locational phantoms in RAM during _sanitize_loaded_bible_in_ram without modifying disk bibles (OBS-43, T4)` (`series_memory.py`)
  * Commit `[4/4]` (`766bc6b`): `feat(pipeline): 12.2.9 [4/4] — normalize Polish screen_region descriptions in TypesettingColorMatcher (OBS-44), add Z1-pure tests, and update PROJECT_MEMORY (ARB-092/Z3) & Raport_wdrozenia_12.2.9` (`typesetting_matcher.py`, `tests/test_standard_12_2_9.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.2.9.md`)
  * Standard `12.3.0` na bazie `766bc6b` (`6` atomowych commitów `[1/6]..[6/6]` na dokładnie `13` dozwolonych plikach `T8`, `0.00 PLN`):
  * Commit `[1/6]` (`74d5ef0`): `fix(12.3.0): OBS-45 glossary vocative/longer-key guard, OBS-43 locational RAM purge, 12.x-6 regions, K3 telemetry` (`glossary_manager.py`, `series_memory.py`, `typesetting_matcher.py`, `translator.py`)
  * Commit `[2/6]` (`72e8a82`): `fix(12.3.0): Z16-amendment #19 _resolve_line_addressee (D1/D2) and G1 whisper_marker 2-evidence guard` (`translator.py`)
  * Commit `[3/6]` (`83e1692`): `fix(12.3.0): K9 dual CPL<=42 guard (F2 + wrapper) and OBS-42 extended B2/K10 lowercase detection` (`translator.py`, `avt_formatter.py`, `tools/audit_e1_gate.py`)
  * Commit `[4/6]` (`bb77c88`): `feat(12.3.0): G2 SRT dedup/warnings and gate fixes, W1-W3 historical corpus tools, G4 local series_memory_overrides` (`extract.py`, `translator.py`, `series_memory.py`, `tools/audit_e1_gate.py`, `tools/import_to_corpus.py`, `tools/verify_historical_corpus.py`, `.gitignore`)
  * Commit `[5/6]` (`cd9cc63`): `test(12.3.0): 12 Z1-pure standard 12.3.0 tests, ARB-094 and implementation report` (`tests/test_standard_12_3_0.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.0.md`)
  * Commit `[6/6]` (`103c6ca`): `fix(12.3.0): F1 narrow B2/K10, F2 Z16-#19 threshold 0.90, F3 certified corpus regression guard` (`translator.py`, `tools/audit_e1_gate.py`, `tools/verify_historical_corpus.py`, `tests/test_standard_12_3_0.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.0.md`)
- **Commity Standardu 12.3.1 (`K15`, `OBS-46`, `OBS-47`, `K12..K17`, `Z16-amendment #20` na bazie `103c6ca`):**
  * `3ee1956`..`79b1698` (`[1/5]..[5/5]`): `K15` (`D6`/`D8`/`D9` w `translator.py`), `K13`, `OBS-46`/`OBS-47` (`2 → 0`), `Z16-amendment #20` (`avt_linter.py`, `verifier.py`), `K12`, `K14`, `K16`, `K17`, `19` testów `Z1`-pure + `ARB-096`.
- **Commity Dokumentacji `README.md`:** `56de791` (`docs: rewrite README.md in English...`), `2c2816c` (`docs: fix tracked file list and manga_canon count in README.md`).
- **Commity Mikro-Hotfixu Toolingowego 12.3.1a (`tools/audit_e1_gate.py` na bazie `56de791` / `2c2816c`):**
  * Commit `[1/2]` (`7c1aa94`): `tooling(12.3.1a): add 5 E1 gate rules (GENDER_2P, PLURAL_VIRILITY, HONORIFIC, CTRL/EMPTY/EN_LEAK, HEALTH_SUMMARY) + 5 Z1-pure tests` (`tools/audit_e1_gate.py`, `tests/test_standard_12_3_1a.py`)
  * Commit `[2/2]` (`HEAD`): `docs(12.3.1a): ARB-097 in PROJECT_MEMORY.md and Raport_wdrozenia_12.3.1a.md` (`PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.1a.md`)
- **Commity Standardu 12.3.1 (Wydanie naprawcze po Fazie 2 na bazie `103c6ca`, `5` commitów na `8` plikach `T8`, `0.00 PLN`):**
  * Commit `[1/5]` (`3ee1956`): `fix(12.3.1): K15 (DramaticSequence topology guard D6/D8/D9) + K13 (bidirectional OBS-42)` (`translator.py`)
  * Commit `[2/5]` (`5ce4668`): `fix(12.3.1): OBS-46 (escaped italic strip + \Nie guard + RED STRAY_BACKSLASH) + OBS-47 (JSON control chars guard)` (`translator.py`, `verifier.py`, `avt_linter.py`, `tools/audit_e1_gate.py`) — **autoryzowany `Z16-amendment #20`**
  * Commit `[3/5]` (`bb86713`): `fix(12.3.1): K14 (-ałem noun whitelist + prepositions) + K16 (word boundaries in glossary enforcement and scorer)` (`tools/audit_e1_gate.py`, `translator.py`)
  * Commit `[4/5]` (`8c0ec79`): `fix(12.3.1): K12 (snap_subtitles_to_shot_cuts <= 22.0 CPS guard) + K17 (proper-noun \N shift orphan guard)` (`avt_formatter.py`, `avt_linter.py`, `translator.py`, `tools/audit_e1_gate.py`)
  * Commit `[5/5]` (`HEAD`): `test(pipeline): 12.3.1 [5/5] — 19 Z1-pure tests (test_standard_12_3_1.py), ARB-096 in PROJECT_MEMORY & Raport_wdrozenia_12.3.1` (`tests/test_standard_12_3_1.py`, `PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.3.1.md`)
- **Decyzje strategiczne i zamknięcia (`12.x` `CLOSED — ACCEPT` + `12.2.7/12.2.7a` + `12.2.8` + `12.2.9`):**
  * **`D-1 (Flash F1/F2)` — `REJECTED BY OPERATOR`:** flagowym modelem pozostaje wyłącznie `gemini-4-hydrogen` (`AVT_CONSOLIDATE_F2="0"`).
  * **`Q2` Faza 1 (Opt-in Gemini Flex F1) — `CLOSED — PASS`:** potwierdzone produkcyjnym rachunkiem Google Cloud (`3,17 PLN` netto vs `4,21 PLN` standard; `-45,7%` kosztu F1).
  * **`12.2.4 (S2)` — `CLOSED — PASS`:** Spend Google Cloud potwierdzony na poziomie `2,55 PLN` netto w szczycie (`-32,5%`) oraz `2,69 PLN` poza szczytem (`-48,0%`), `9/9` Flex F2 w *Chii Fuyo - 08*.
  * **`12.2.5` — `CLOSED — ACCEPT`:** *Chii Fuyo - 08* `FULL PRODUCTION PASS` (`448/448` linii, `0` błędów płci, `0` CPL/CPS, `1` czysty niski ton F0 z `librosa.pyin`).
  * **`R1` — `CLOSED — REJECT`:** odrzucone empirycznie (`Recall 20%` przy `FPR 9,99%`, silny bias anty-AVT).
  * **`AVT_SERVICE_TIER` (domyślnie `"standard"`):** Flex wyłącznie jako opt-in (`AVT_SERVICE_TIER=flex`), a fallback `2× 503/timeout -> standard` na tym samym Hydrogen poprzedza jakikolwiek fallback modelu.
  * **Doktryna `D5` (`Jakość > Koszt`, `Źródło > Objaw`, `Z3 Primary LLM Authority`):** dla odcinków `02+` znanych serii `.ass` z `raw_actor` próg docelowy wynosi `>= 95%` czysty `GREEN`, `>= 99%` `GREEN + AMBER-SPOT`, `0%` `RED`; dla kolejnej re-translacji *Kusuriya-56* cel `T14`: `GREEN` lub `AMBER-SPOT <= 3` flagi, `0` `RED`.
- **Status 12.3.0:** **`FIXED IN 12.3.0 [6/6] / AWAITING FINAL CONFRONTATION AUDIT`** (domknięcie wszystkich `10/10` deterministycznych elementów Fazy 1 + poprawek `F1–F3`: `F1` zawężenie `B2`/`K10` eliminujące fałszywe flagi na `Chitose-08 #67`, `Kusuriya-56 #13/#226`, `Boukyaku-02 #123/#204`, `Sasaki-09 #161` z zachowaniem `MGRP #265` i `Sasaki #254`; `F2` próg Z16-amendment `#19` `>= 0.90` naprawiający `Sasaki-09 ASS#83 -> Sasaki (Mężczyzna)` przy realnym `SeriesBible`; `F3` rygor `CERTIFIED_REGRESSION` + `Chitose_kun_P2/ep08_766bc6b` w kohorcie `CERTIFIED` = `GREEN (0 RED, 0 AMBER)`; zamknięcie `OBS-45 [1 → 0]`; względem `766bc6b` bezwzględne **`0 B` diffu** na wszystkich **`30/30` plikach Z16**, `scene_discourse.py`, chronionych metodach `translator.py` oraz `20/20` `series_memory/*_bible.json`).
- **Kierunek post-12.3.0:** Bramki końcowe `W1–W5` + surowy `git diff 766bc6b..HEAD` na finalnym `HEAD` (`0.00 PLN`) do audytu konfrontacyjnego przed Fazą 2.
- **Commit ochrony Depuracji Legacy 1.0 (Z16):** `c197db73c3dabf887dddbf2337dc3a1d8cff598c` (`c197db7` + Z16-amendment #15..#19; w Standardzie `12.3.0` obowiązuje `Z16-amendment #19` w `translator.py:_resolve_line_addressee` [Zmiana (a) `D2`: `scene_discourse.turns.target` `conf >= 0.90`; Zmiana (b) `D1`: izolacja torów `top`/`bottom`] oraz **bezwzględne `0 B` diffu względem `766bc6b` na wszystkich `30/30` plikach Z16**, `scene_discourse.py`, pozostałych chronionych metodach `translator.py` i `20/20` `series_memory/*_bible.json`).
- **Stan metryk (`12.2.9` -> `12.3.0`):** Poprzedni `12.2.9`: `579 passed` w `tests/`. Na `cd9cc63` (`12.3.0 [5/5]`): **`591 passed in 303.12s (0 failed)`** w `tests/`, `661 passed, 1 failed (pre-existing TEST 81)` w pełnym `pytest -q`; w `[6/6]` rozszerzono `test_standard_12_3_0.py` z `12` do `16` testów (`28 passed` z `test_hygiene.py`, `verify_purity.py 12/12 CZYSTY`; pełny przebieg `tests/` po commicie `[6/6]`).
- **Status CI/CD:** `STATUS: STANDARD 12.3.0 [6/6] IMPLEMENTOWANY I TESTOWANY (16/16 test_standard_12_3_0.py + 12/12 test_hygiene.py PASSED, verify_purity.py 12/12 CZYSTY, Chitose P2-08 CERTIFIED GREEN, Z16-#19 conf>=0.90, 0 B Z16/scene_discourse/*_bible.json vs 766bc6b) - AWAITING POST-COMMIT FINAL GATE`
- **Zasada utrzymaniowa post-12.3.0:** Wszelkie przyszłe prace rozwojowe startują z baseline'u `Standard 12.3.0` (`766bc6b..HEAD`) i podlegają nienaruszalnym zasadom `Z1`, `Z2`, `Z3` (`Primary LLM Authority`), `Z4` oraz `Z16`.
- **Gałąź i Architektura:** `main` (Standard `12.2.9`: `12.2.0..12.2.8` + `OBS-41..44`, hierarchia `_build_authoritative_glossary_entries`, blokada regresywnego rollbacku F2, kapitalizacja `OBS-42` z izolacją `main`/`top` + detektor `LOWERCASE_AFTER_SENTENCE_END`, purge fantomów w RAM w `series_memory.py` `T4`, normalizacja polskich opisów regionów `{\an1}..{\an9}` w `typesetting_matcher.py` przy domyślnym `AVT_SERVICE_TIER=standard`, `gemini-4-hydrogen` i `AVT_CONSOLIDATE_F2=0`).
- **Środowisko:** Python 3.13 (`.venv`), Windows PowerShell, `ffmpeg` (PATH), `librosa.pyin`, `soundfile`, `pysubs2`, `spaCy en_core_web_sm` (100% offline 0.00 PLN), bezpośrednie klucze Google AI Studio API (`use_vertex = 0`).
- **Dyrektywa Wykonawcza Testów:**
  * Testy przyrostowe podczas kodowania (< 2 s): `.\.venv\Scripts\python.exe -m pytest -k "<nazwa_testu>"`
  * Szybki pakiet regresyjny: `.\.venv\Scripts\python.exe -m pytest tests/ -q` (`579 passed, 0 failed`)
  * Audyt śledczy diffu i blokada Z16: `powershell -ExecutionPolicy Bypass -File .\tools\check_z16_lock.ps1 -BaseRef "4335e23..HEAD"` oraz `powershell -ExecutionPolicy Bypass -File .\audit_diff.ps1 -BaseRef "4335e23"`
  * Bramka offline po tłumaczeniu odcinka (0.00 PLN): `.\.venv\Scripts\python.exe tools/audit_e1_gate.py --events <events.jsonl> --pl <out.ass> --en <src.ass>`
  * 4 bramki kwalifikacyjne: `python verify_purity.py`, `python verify_8_fixes.py`, `python verify_12_fixes.py`, `python verify_ultimate_pipeline.py`

---

## 🔄 2. PROCEDURA SYNCHRONIZACJI WIELOSTANOWISKOWEJ (PC 1 <-> PC 2)
- **Inicjalizacja na drugim PC:**
  `git add . ; git commit -m "Zapis przed pobraniem" ; git pull --no-rebase origin main --no-edit`
- **Codzienna praca:** `POBIERZ_ZMIANY_Z_CHMURY.bat` (pull) oraz `WYSLIJ_ZMIANY_DO_CHMURY.bat` (commit & push).

---

## 📋 3. REJESTR ROZWIĄZANYCH INCYDENTÓW I WDROŻEŃ ARCHITEKTONICZNYCH

### 🔹 INC-AVT-001 (*Mahou Shoujo Ikusei Keikaku: Restart*)
- **Naprawa:** Topologia sceny i concordancja żeńska w `profiler.py`, nieodmienność obcych imion żeńskich na spółgłoskę w `series_memory.py`, `QuoteShield` chroniący cytaty w `avt_linter.py` (Testy 139–142, 142/142 PASSED).

### 🔹 INC-AVT-002 (*Sasaki to Pii-chan S2*)
- **Naprawa:** Obsługa ról numerowanych (`Boy A`, `Girl A`) z priorytetem P0 przeciw wysokiemu F0 seiyū, odmaskowanie monarchów w `is_non_character_entity()`, kanon PWN tytulatury monarszej (*Wasza Wysokość*), wykluczenie fałszywego solilokwium w stylu `Italics` przy obecności markerów 2. osoby (`has_2nd_person_marker`), korekta rządu `o tobie` (Test 155, 155/155 PASSED).

### 🔹 INC-AVT-003 (*Hyouken no Majutsushi ga Sekai wo Suberu S2*)
- **Naprawa:** Fallback sezonowy `strip_season_suffix()` w `metadata.py` (eliminacja błędów 404 AniList dla `S2/Season 2`), ścisła separacja slotu mówcy (idx=0) od adresata (idx=1) w `update_from_episode_profile()`, blokada nadpisywania zweryfikowanej płci P0 przez heurystyki relacyjne (Test 156, 156/156 PASSED).

### 🔹 INC-AVT-004 (*Tensei Kizoku, Kantei Skill de Nariagaru 3rd Season*)
- **Naprawa:** Ochrona granic nazw własnych przy podziałach linii ASS `(?:^|\\[Nnh]|[^\w])`, klasyfikacja toponimów i ochrona przyimka pochodzenia `z` przed fałszywym narzędnikiem (`ci z [Toponym]`), dziedziczenie płci dla prefiksów wiekowych (`Young/Child/Kid X`) oraz etykiet relacyjnych (`X's Kid`), harmonizacja liczby mnogiej adresata w turze mówcy (`SpeakerTurn`) oraz blokada wołacza męskiego (`Vocative-Predicate Lock`) dla form 2. osoby: czasowników, przymiotników (`nie bądź naiwny`) i rzeczowników predykatywnych (`moim najlepszym uczniem`).

### 🔹 INC-AVT-005 (Architektura Rdzenia: *Epistemiczna Triangulacja, Automat Diegetyczny i Fleksja PWN*)
- **Wdrożenie 4 Filarów Systemowych (Offline 0.00 PLN):**
  1. *Epistemiczna Triangulacja Płci (`profiler.py`):* Ekstrakcja japońskiej ścieżki FFmpeg, oszczędne próbkowanie `librosa.pyin` (<= 10 s, filtr szumu std(F0) > 50 Hz), twardy determinizm męski dla F0 <= 135 Hz i zerowa waga akustyki dla F0 > 135 Hz, rekonstrukcja akapitowa i izolacja podmiotu `nsubj` w `spaCy`.
  2. *Odporny Parsing Napisów (`scene_discourse.py`):* Ochrona japońskich cudzysłowów mowy głośnej `「 」`/`『 』` i tagów skilli `【 】`/`《 》`, wycinanie notek `[TL: ...]`, dwuwarstwowa bramka `is_internal_monologue()` (priorytet nawiasów `( )`/`（ ）` nad `target_speaker` oraz rygorystyczna bramka bezpieczeństwa dla samej kursywy `{\i1}`).
  3. *Automat Tożsamości Diegetycznej (`series_memory.py`, `scene_discourse.py`):* Interwały `PersonaInterval` powiązane z `episode_index` (Out-of-Order Safety), ochrona maski `apparent_gender` w dialogu publicznym, aktywacja `true_gender` w myślach i z powiernikiem (`knows_secret`), detekcja dekonspiracji (`EP_RUPTURE`) ze skoku fazowego anaforyki.
  4. *Deterministyczna Fleksja Nazw Własnych (`series_memory.py`, `translator.py`, `avt_linter.py`):* Zamrożona matryca 7 przypadków `DeclensionParadigm`, detektor japońskich mor CV `-e` (brak apostrofu dla wymawianego `-e`, ochrona dla angielskiego niemego `-e` w *White'a*), końcówka `-u` w Miejscowniku i Wołaczu dla tematów na afrykaty i spółgłoski stwardniałe (`-tz, -c, -cz, -sz`), pełny kontrakt i korektor 1. oraz 2. osoby (Testy 155–160, 160/160 PASSED; rozszerzenie do Testów 161–167).

### 🔹 INC-AVT-006 (Architektura Standardu 4.9: *Stylistic Freedom, World-State Telemetry, Set Algebra & Isomorphic Defense*)
- **Wdrożenie 6 Modułów Systemowych (Offline 0.00 PLN):**
  1. *Stylistic Freedom Invariance & World-State Telemetry (`translator.py`):* Pełna swoboda stylistyczna LLM (elipsa, inwersja, czas teraźniejszy, ruchome końcówki). Generowanie mikro-tagu `format_dry_telemetry_tag` przy progu pewności >= 0.80 bez emitowania wartości pustych lub niejednoznacznych.
  2. *Voiced-Frame Pooling & Directional Consensus Purity (`profiler.py`):* Agregacja >= 25 ramek dźwięcznych `librosa.pyin` z filtracją `IQR/median > 0.35` i `std > 50 Hz`. Tłumienie pewności < 0.95 (do 0.70) przy `purity < 0.65` i podnoszenie do >= 0.85 przy czystym konsensusie 1.0. Neutralność formalnych zaimków JA (*watakushi* = 0.0).
  3. *SubTurn Pivot Partitioning & Ściana Cięcia Sceny (`scene_discourse.py`):* Automatyczny podział ciągłej tury na pod-segmenty (SubTurn) przy zmianie adresata, spójnikach przeciwstawnych lub zmianie rejestru mowy/myśli. Niewidzialność monologu wewnętrznego dla dyskursu zewnętrznego.
  4. *Symetryczny Rachunek Zbiorów We_Group i Trójstanowa Virility (`scene_discourse.py`):* `We_Group = scene_participants - excluded_addressee`. Odjęcie zewnętrznego adresata w 2. os. zachowuje formy niemęskoosobowe (`NON_VIRILE`, *-łyśmy*) dla grup kobiecych. Wykluczenie Narratora i Radio.
  5. *Stem-First Execution Order & Inwariant Morfemu Przeszłego (`avt_linter.py`):* Oboczności samogłosek rdzennych `o:ó` i `ę:ą` przed sufiksami ogólnymi. Ochrona czasu teraźniejszego 1. os. na `-am`/`-em` oraz 3. osoby po zaimkach narzędnikowych i nieokreślonych (`tym, ktoś, coś`) i podmiotach przeczących (`nikt, każdy`).
  6. *Ochrona Onomastyczna i Par Ról (`avt_linter.py`, `series_memory.py`):* Ścisła biała lista dopełniacza instytucji nijakich po `z` (*z biura, z ministerstwa, z miasta*), naprawa wołacza afrykat *-tzie -> -tzu*, ortografia przymiotników *-nki -> ciency*, Strażnik Homonimii Miejscownika w `is_plural_text` (*w powiecie, na świecie*), ochrona rzeczowników metaforycznych (*jesteś moją nadzieją*) i QuoteShield. Rozszerzenie suity testowej do 171 testów (Testy 168–171, 171/171 PASSED).

### 🔹 INC-AVT-007 (Architektura Standardu 7.0: *Zero-Literal Pure Positive Domain Invariant Architecture & Primary LLM Translation Authority*)
- **Wdrożenie 8 Modułów Systemowych (Offline 0.00 PLN):**
  1. *Zero-Literal Pure Positive Domain Invariant Architecture:* Każdy operator systemowy \(T\) w potoku jest zdefiniowany wyłącznie poprzez swoją dziedzinę pozytywną (\(\mathcal{D}_{\text{pos}}\)) opartą na kompletnym, zweryfikowanym stanie ontologicznym P0 (`confidence >= 0.95`, `unknown_count == 0`). Poza dziedziną pozytywną obowiązuje matematyczna funkcja identycznościowa: \(\forall x \notin \mathcal{D}_{\text{pos}}, T(x) = x\).
  2. *Primary LLM Translation Authority:* Model LLM w `translator.py` stanowi autorytatywne źródło przekładu, stylistyki, fleksji i składni. Usunięcie wtórnych kaskad mutujących w pętli post-processingu i na końcu odcinka.
  3. *Declarative World-State Telemetry:* `format_dry_telemetry_tag` (próg pewności >= 0.80), czysto pasywny wektor stanu świata bez imperatywnych zakazów/nakazów, wykrzykników i wartości None, UNKNOWN, AMBIGUOUS w tagu telemetrii.
  4. *CharacterRecord Positive Schema & O(1) In-RAM Alias Index:* Słownik `characters` zawiera wyłącznie byty osobowe (`EntityCategory.ANTHROPONYM`) z polami strukturalnymi (`gender`, `grammatical_gender`, `confidence`, `priority`, `has_verified_gender`, `aliases`) i czystym polem `description` (oczyszczonym z dyrektyw gramatycznych). Separacja relacji skierowanych (\(X \to Y\)) do dedykowanej struktury `relations`. Indeks aliasów w RAM \(\mathcal{O}(1)\).
  5. *Kanoniczna Normalizacja Etykiet Aktora:* `normalize_actor_tag` (odcinanie nawiasów technicznych, ekstrakcja jawnych tagów P0 M/F, normalizacja NFKD).
  6. *Rozłączne Zbiory We_Group i You_Group:* Symetryczna klasyfikacja virility (`VIRILE` / `NON_VIRILE` / `AMBIGUOUS`) z odcięciem mówcy dla You_Group i zewnętrznego adresata dla We_Group.
  7. *Domena Pozytywna DeclensionParadigm:* Ochrona deskrypcji złożonych i wyrazów na polskie sufiksy przymiotnikowe w przypadkach zależnych (\(T(x) = x\)).
  8. *Architektura Odwzorowania Identycznościowego w avt_linter.py:* Automatyczna detekcja trybu produkcyjnego (`is_production`), wyłączenie mutatorów leksykalnych i afektywnych na rzecz ochrony tekstu LLM, ochrona pod osłoną `mask_ass_tags_and_quotes`. Rozszerzenie suity testowej do 174 testów (Testy 172–174, 174/174 PASSED, Zero Regression Lock Standardu 7.0).

### 🔹 INC-AVT-008 (Architektura Standardu 7.1: *Strict Positive Domain Production Routing, Legacy Monolith Bypass & Ontological Normalization*)
- **Wdrożenie 5 Modułów Systemowych (Offline 0.00 PLN):**
  1. *Strict Positive Domain Production Routing:* Potok produkcyjny w `translator.py` (L4104 i L5174) przekazuje `strict_positive_domain=True` do `AVTLinter.lint_and_fix_line` oraz `EpisodeQualityGate.audit_and_fix_entire_episode`.
  2. *Identity Pass-Through for Legacy Monolith:* W trybie `strict_positive_domain=True` Fazy 1–6 monolitu bramki są całkowicie pomijane. Wykonywana jest wyłącznie Faza 0 (higiena ASS) oraz Faza 7 (higiena interpunkcji), a pod osłoną `mask_ass_tags_and_quotes` uruchamiane są wyłącznie zunifikowane operatory czystej domeny pozytywnej D_pos (confidence >= 0.95, unknown_count == 0). Wszelki dialog poza D_pos zachowuje tożsamość \(T(x) = x\).
  3. *Kompatybilność Wsteczna (Backward Compatibility):* Domyślna wartość `strict_positive_domain: bool = False` we wszystkich metodach zapewnia 100% kompatybilności wstecznej dla starszych testów jednostkowych potoku.
  4. *Ontological SeriesBible Normalization & CharacterRegistryDict:* Promocja płci z pola `description` do pól strukturalnych z priorytetem P0 (`confidence >= 0.95`), separacja relacji skierowanych do struktury `relations` z transparentnym fallbackiem `CharacterRegistryDict` oraz automatyczna indeksacja aliasów pierwszych imion w RAM \(\mathcal{O}(1)\).
  5. *Szereg Współrzędny Przymiotników i Pełny Paradygmat Ułomny 'powinien':* Symetryczne uzgadnianie obu członów szeregu współrzędnego przymiotników po łączniku 2. osoby według `target_gender` oraz obsługa pełnego paradygmatu `powinien + był/była/byli/były` (1. i 2. os. lp. oraz 1. i 2. os. lm. VIRILE/NON_VIRILE). Rozszerzenie suity testowej do 178 testów (Testy 175–178, 178/178 PASSED, Zero Regression Lock Standardu 7.1).

---

### 🔹 INC-AVT-009 (Architektura Standardu 8.0: *Full-Codebase Zero-Anime-Literal Invariant, Default strict_positive_domain=True & Dynamic SeriesBible Resolution*)
- **Wdrożenie 4 Modułów Systemowych (Offline 0.00 PLN):**
  1. *Full-File Zero-Anime-Literal Invariant (Linia 1 do Końca):* W żadnym z 9 produkcyjnych plików .py (	ranslator.py, vt_linter.py, series_memory.py, scene_discourse.py, profiler.py, metadata.py, 
ules.py, erifier.py, whisper_disambiguator.py) nie występuje ani jeden literał z 41 zakazanych nazw własnych z anime (dokładnie 0 trafień w kodzie, słownikach, docstringach i komentarzach od linii 1 do EOF).
  2. *Domyślny Tryb Produkcyjny strict_positive_domain: bool = True:* Wszystkie publiczne metody lintera (AVTLinter.lint_and_fix_line, AVTLinter.lint_subtitles, EpisodeQualityGate.audit_and_fix_entire_episode) mają domyślnie ustawioną wartość strict_positive_domain: bool = True. Poza Dziedziną Pozytywną \(D_{\\text{pos}}\) (\(\\text{confidence} \\ge 0.95\)) obowiązuje ścisłe odwzorowanie tożsamościowe \(T(x) = x\) chroniące autonomię modelu LLM.
  3. *Dynamiczny Fallback Sezonowy Baz Wiedzy (SeriesBible._resolve_bible_path):* Automatyczne rozwiązywanie ścieżek wielosezonowych (strip_season_suffix) przy inicjalizacji SeriesBible z tytułów bazowych lub wariantów sezonowych, eliminujące puste bazy przy wielosezonowych tytułach serii.
  4. *Ekwiwalencja Zbiorów Tokenów w Pass 1 (get_character_gender):* Rozpoznawanie tożsamości postaci wieloczłonowych w odwróconym szyku japońskim/zachodnim (Family Given vs Given Family) przez porównanie zbiorów tokenów (	okens_set == clean_tokens_set). Rozszerzenie suity testowej do 179 testów (Test 179, 179/179 PASSED, Zero Regression Lock Standardu 8.0).

---
## INC-AVT-010 (Standard 11.1) — Konflikt Z16-vs-Z3: `f1_starts_lower` w `verifier.py`

**Status:** `RESOLVED (Standard 11.1, Commit 4 — Z16-amendment #3)`
**Zidentyfikowano:** 2026-11-05, raport wykonawczy 10.6.3 (`ed226d0`)
**Zamknięto:** 2026-11-07 (Commit 4 Standardu 11.1, hash `8b72887`)

### Rozwiązanie (11.1)
W ramach autoryzowanego `Z16-amendment #3` usunięto warunek `f1_starts_lower` z warunku 17a w `_guard_phase2_regressions` (`verifier.py`) oraz zsynchronizowano asercję Testu 219 w `test_system.py`, przywracając pełny prymat Primary LLM Authority (Z3) — brak sztucznego wstrzykiwania wielokropka w linii Fazy 1 rozpoczynającej się bez kropek.

### 🔹 INC-AVT-011 (Standard 11.1: Uszczelnienie verify_purity.py — Z16-amendment #1)
- **Status:** `RESOLVED (Standard 11.1, Commit 1 — Z16-amendment #1, hash 5b7306d)`
- **Rozwiązanie:** Rozszerzenie `FILES_TO_AUDIT` (na 30 modułów runtime + testy + narzędzia) oraz uszczelnienie bramek AST w `verify_purity.py` (Bramka 2, 4 i 8).

### 🔹 INC-AVT-012 (Standard 11.1: Neutralizacja Kodu i Zasobów — Z16-amendment #2)
- **Status:** `RESOLVED (Standard 11.1, Commit 3 — Z16-amendment #2, hash 2b4bc7d)`
- **Rozwiązanie:** Całkowite oczyszczenie kodu z nazw własnych, dialektów i prescriptive phrases w `avt_linter.py`, `rules.py`, `series_memory.py`, `fansub_miner.py`, `glossary_manager.py`, `user_feedback.py` oraz `translator.py`. Dynamiczna detekcja dyskursu w `WhisperDisambiguator.detect_batch_discourse_categories` (zamknięcie `N-05`).

### 🔹 INC-AVT-013 (Standard 11.1: Autoryzowana Aktualizacja Testu 219 — Z16-amendment #3)
- **Status:** `RESOLVED (Standard 11.1, Commit 4 — Z16-amendment #3, hash 8b72887)`
- **Rozwiązanie:** Aktualizacja asercji Testu 219 w `test_system.py:19353` pod kątem Primary LLM Authority (Z3) i usunięcia `f1_starts_lower`, ustanawiając nowy nienaruszalny baseline Z16 (`8b72887`).

### 🔹 INC-AVT-014 (Hotfix 11.1.1: Uszczelnienie verify_purity.py — Z16-amendment #4)
- **Status:** `RESOLVED (Hotfix 11.1.1, Commit 1 — Z16-amendment #4, hash 328729f)`
- **Rozwiązanie:** Usunięcie hardkodowanego zbioru `KNOWN_NAMES_LOWER`, dodanie `tests/*.py` do zbioru skanowanych `LOGIC_FILES`, wprowadzenie walidacji AST dla zmiennych onomastycznych w `ast.Assign` i `ast.AnnAssign`, eliminując luki audytowe (Pozycja 23).

### 🔹 INC-AVT-015 (Hotfix 11.1.1: Neutralizacja Modułów Produkcyjnych i Ekstrakcja Leksykonu Onomastycznego — Z16-amendment #5)
- **Status:** `RESOLVED (Hotfix 11.1.1, Commit 2 — Z16-amendment #5, hash 9de0b83)`
- **Rozwiązanie:** Wyeksportowanie 12 zestawów onomastycznych (576 leksemów, w tym klucz fansub_male_roles) do `series_memory/.onomastic_lexicon.json` z dynamicznym ładowaniem `_load_onomastic_lexicon()`, neutralizacja prescriptive phrase w `rules.py` (DYN_7), dynamiczne bazy wiedzy w `profiler.py`, syntetyczne fixtures w `metadata.py`, dynamiczne serie w `user_feedback.py` oraz usunięcie wszystkich plików produkcyjnych z allowlisty migracyjnej (Pozycje 1–18).

### 🔹 INC-AVT-016 (Hotfix 11.1.1: Neutralizacja Pakietu Testów, Nowy Baseline Z16 i Certyfikacja — Z16-amendment #6)
- **Status:** `RESOLVED (Hotfix 11.1.1, Commit 3 — Z16-amendment #6, hash 07c4684)`
- **Rozwiązanie:** Neutralizacja 7 plików testowych na syntetyczne nazwy (`tests/test_metadata.py`, `tests/test_discourse_and_translator.py`, `tests/test_verifier.py`, `tests/test_avt_linter.py`, `tests/test_translator.py`, `tests/test_profiler.py`, `tests/test_series_memory.py`), ekstrakcja `_reset_episode_state_for_file` w `translator.py` i naprawa Testu 2 oraz Testu 4 w `tests/test_pipeline_flow.py`, dodanie pod-przypadku pozytywnego dla wielokropka w Test 219 (`test_system.py:19358`), całkowite opróżnienie `TEMPORARY_11_1_MIGRATION_ALLOWLIST = set()` (0 naruszeń w 42 plikach) oraz ustanowienie nowego nienaruszalnego baseline'u Z16 na hashu `07c46843f354662bb2a9799bad127134f3359ef0` (Pozycje 19–26).

### 🔹 INC-AVT-017 (Hotfix 11.1.2: Neutralizacja Literałów Wykonywalnych — Z16-amendment #7)
- **Status:** `RESOLVED (Hotfix 11.1.2, Commit 1 — Z16-amendment #7, hash 74766d80a06e0dbb880dc75c5d14cecea2afb766)`
- **Rozwiązanie:** Dynamiczna diaryzacja w `avt_linter.py:8620–8642` bez obiektu `self` z zachowaniem Testu 150, dynamiczne reguły dla nieodmiennych toponimów francuskich w `avt_linter.py:1027–1035, 7071` ze zbioru `INDECLINABLE_FRENCH_TOPONYMS` z zachowaniem Testu 107, uogólnienie wyzwalaczy w `rules.py:3077, 3182, 3360` oraz usunięcie tokenu z `series_memory.py:8431, 8500`.

### 🔹 INC-AVT-018 (Hotfix 11.1.2: Rozszerzenie Bramki 2 i Neutralizacja Egzemplifikacji — Z16-amendment #8)
- **Status:** `RESOLVED (Hotfix 11.1.2, Commit 2 — Z16-amendment #8, hash 1b540e30fd2e109aceaa42fc0efcf1457afc42a6)`
- **Rozwiązanie:** Rozszerzenie regexu `RE_EXEMPLAR_INTRODUCERS` w `verify_purity.py:49–51` bez globalnego `re.IGNORECASE` (użycie inline `(?i:...)`), neutralizacja przykładów i imion w regułach `rules.py` (linie 305, 992, 1041–1042, 1118, 1143, 1550–1552, 2239–2242, 2299–2300), komentarzach i etykietach `avt_linter.py` (linie 217, 1045, 2119, 7166, 7174) oraz docstringach i komentarzach `series_memory.py` (linie 2325, 2333, 2341, 3111, 3122, 3548, 3892, 4230–4232, 8388). Ustanowienie nowego baseline'u ochrony Z16 (`1b540e3`).

### 🔹 INC-AVT-019 (Hotfix 11.1.2a: Mikro-domknięcie Literałów Z1 w rules.py — Z16-amendment #9)
- **Status:** `RESOLVED (Hotfix 11.1.2a, Commit 1 — Z16-amendment #9, hash d31096945a977d6a179891d87dcfd2a05c0c5bca)`
- **Rozwiązanie:** Neutralizacja przykładów w `FILAR XXVII` (`rules.py:309, 311, 312` -> `<Nazwisko>-sensei`, `Pani <Nazwisko>`) oraz w `FILAR CXXXII` (`rules.py:1117` -> `[plemię <Nazwa> / kapitana]`) w ramach formalnego `Z16-amendment #9` z re-certyfikacją 5 pułapek Z16 i testem negatywnym Bramki 8. Reklasyfikacja werdyktu Hotfixu 11.1.2 do `ZGODNY Z ZASTRZEŻENIAMI` i ustanowienie nowego baseline'u Z16 (`d31096945a977d6a179891d87dcfd2a05c0c5bca`).

### 🔹 INC-AVT-020 (Hotfix 11.1.3: Naprawa Indeksowania Krotek w log_scene_discourse)
- **Status:** `RESOLVED (Hotfix 11.1.3, Commit 1 — hash 25e93008061e89cf2bb52554e2eb27ef5c9528d2)`
- **Rozwiązanie:** Zastąpienie błędnych indeksów `b[0][3]` oraz `b[-1][4]` w `translator.py:5634–5635` bezpiecznym odczytem właściwości `start` i `end` z obiektu `SSAEvent` (`b[0][1]` oraz `b[-1][1]`), eliminujące wyjątek `IndexError: tuple index out of range` przy rejestracji dyskursu w `EpisodeFlightRecorder`.

### 🔹 INC-AVT-021 (Hotfix 11.1.3: Arbitraż Płci Ról Epizodycznych P2 i Tarcza Krzyku Bojowego)
- **Status:** `RESOLVED (Hotfix 11.1.3, Commit 2 — hash ed9dc5f33c0ea341db5b0a34c73413f135401bda)`
- **Rozwiązanie:** Rozszerzenie `SECONDARY_LEXICAL_MALE_NOUNS` o rzeczowniki ról obozowych i zbrojnych w `series_memory.py`, zachowanie `spk_clean` na czas sprawdzenia `character_registry` i `series_bible` w `translator.py`, zawężenie `tag_is_fem` do sopranu, tarcza krtaniowa F0 <= 135 Hz vs F0 > 135 Hz oraz respektowanie płci męskiej z Fazy 1 przed nadpisaniem wysokim F0 okrzyku bojowego (`weto_krzyku_f0`).

### 🔹 INC-AVT-022 (Hotfix 11.1.3: Rejestracja Czasu Odpowiedzi, Zużycia Tokenów i Podsumowania Stylów)
- **Status:** `RESOLVED (Hotfix 11.1.3, Commit 1 — hash 25e93008061e89cf2bb52554e2eb27ef5c9528d2)`
- **Rozwiązanie:** Przekazywanie `response_time_sec` i `token_usage` do `log_phase1_batch` w `translator.py:3971` z pomiarem czasu `time.perf_counter()` oraz przekazywanie słownikowego zestawienia `style_report.get_summary()` do `log_ingestion` w `translator.py:4994`.

### 🔹 INC-AVT-021a (Hotfix 11.1.3a: Domknięcie P2-1, P3-1 i P3-2 — tarcza F0 <= 135 Hz dla SpeakerVoiceClassifier i izolacja wątkowa tokenów)
- **Status:** `RESOLVED (Hotfix 11.1.3a, Commity 1–2 — certyfikacja kodu: 842b9e945cfed4bab04e2d3864a1cd657e50f832)`
- **Rozwiązanie:** Dopuszczenie przedrostka `"niski tembr"` w `translator.py:2302` odblokowujące tarczę krtaniową F0 <= 135 Hz dla rzeczywistych etykiet `SpeakerVoiceClassifier.classify_pitch_register(f0)` przy `raw_phase1_gender=None`, izolacja wątkowa `_thread_local.last_batch_token_usage` w `translator.py` oraz ujednolicenie testów `T11.1.3_2` i `T11.1.3_4` z rzeczywistymi obiektami potoku.

### 🔹 INC-AVT-023 (Hotfix 11.1.4: Detekcja Yakuwarigo, Code-Switchingu JA/EN i Ochrona Przed Fałszywym Dialektem)
- **Status:** `RESOLVED (Hotfix 11.1.4, Commity 1–2 — certyfikacja kodu: 38ad629ae1ec343d3dfeb9d4e57691339dc2ffb5)`
- **Rozwiązanie:** Usunięcie niezakotwiczonych pojedynczych znaków `"べ"` i `"おら"` z `jp_dialect_tokens` w `whisper_disambiguator.py` eliminujące fałszywą klasyfikację pospolitych czasowników (`述べた`, `比べれば`, `全て`, `直らない`). Rozszerzenie wzorców o formy zakotwiczone oraz rejestry *Yakuwarigo* (`-aru`, `-yaru`, `-desu wa`, `-masu wa`, `-desu koto`, `-ssu`, `-nano`). Dodanie kategorii `CODE_SWITCH_EN` dla hybrydowych zapożyczeń katakanowych z wykluczeniem terminów systemowych i aktywacja wytycznej DYN_1 w `rules.py`.

### 🔹 INC-AVT-024 (Hotfix 11.1.4: Most Idiolektów CharacterDossier -> Lean Brief i Persystencja Speech Register w SeriesBible)
- **Status:** `RESOLVED (Hotfix 11.1.4, Commity 1–2 — certyfikacja kodu: 38ad629ae1ec343d3dfeb9d4e57691339dc2ffb5)`
- **Rozwiązanie:** Przenoszenie `speech_style_pl` i `idiolect_matrix` z profilera do zwięzłego briefu w `profiler.py` (`Styl i idiolekt: ...`), zasilanie metadanych partii `speech_style_pl` i `notes` w `translator.py`, zapis i persystencja pola `speech_register` w `SeriesBible` z formatowaniem `[Rejestr: ...]` w `format_scoped_for_batch` oraz nadpisywanie notki relacji (`wyodrębniono z relacji serii`) przy nadejściu zweryfikowanej tożsamości P0.

### 🔹 INC-AVT-025 (Hotfix 11.1.4: Word-Level ASR Whisper, Deduplikacja Prefiksów i Normalizacja Etykiet @Handle)
- **Status:** `RESOLVED (Hotfix 11.1.4, Commity 1–2 — certyfikacja kodu: 38ad629ae1ec343d3dfeb9d4e57691339dc2ffb5)`
- **Rozwiązanie:** Włączenie `word_timestamps=True` i przypisywanie słów po środkach czasowych `[start, end]` w `whisper_engine.py`, odcinanie powtórzonych prefiksów ASR z poprzedniej linii w pętli sanityzacji `translator.py`, dopuszczenie nazw mówców z prefiksem `@` w normalizatorze majuskuły oraz ochrona wysokiego rejestru dam/ojou-sama przed slangiem gamingowym w promptcie weryfikatora.

### 🔹 INC-AVT-026 (Hotfix 11.1.4a: Priorytetyzacja Rejestru Yakuwarigo -aru/-yaru i Code-Switchingu oraz Synchronizacja Telemetrii do Notes)
- **Status:** `RESOLVED (Hotfix 11.1.4a, Commity 1–2 — certyfikacja kodu: d4a456cf95d7c002bec9c0a18d1eb69070d78424)`
- **Rozwiązanie:** Przeniesienie ewaluacji `-aru/-yaru` oraz `Code-switching JA+EN` przed szorstki żargon z zaimkiem `ore` w `detect_japanese_pragmatic_register` (rozszerzenie leksyki o formy `頼んでるある`, `はずある`, `何やるか`, etc.), a także wczesna ewaluacja audio JP i rejestru socjopragmatycznego w `_process_single_batch` przed wygenerowaniem mikro-tagu `line_dry_telemetry` i doklejeniem do `notes`.

### 🔹 INC-AVT-027 (Hotfix 11.1.4a: Arbitraż Kwantyfikatora Dualnego „you two” / „お二人” w Scenach Mieszanych)
- **Status:** `RESOLVED (Hotfix 11.1.4a, Commity 1–2 — certyfikacja kodu: d4a456cf95d7c002bec9c0a18d1eb69070d78424)`
- **Rozwiązanie:** Wykrywanie wykładników podwójności w 2. osobie (`you two`, `both of you`, `お二人`, `二人とも`) w `_resolve_line_addressee` oraz `_process_single_batch`; weryfikacja płci uczestników sceny w `untranslated_in_batch` i wymuszenie męskoosobowej liczby mnogiej (`line_you_grp = "VIRILE"` i `has_male_addressee_in_line = True`) przy obecności co najmniej jednego mężczyzny i jednej kobiety.

### 🔹 INC-AVT-028 (Hotfix 11.1.4a: Korekta Tokenu Hiragany „やで” w WhisperDisambiguator i Detekcja Plansz Cennika)
- **Status:** `RESOLVED (Hotfix 11.1.4a, Commity 1–2 — certyfikacja kodu: d4a456cf95d7c002bec9c0a18d1eb69070d78424)`
- **Rozwiązanie:** Naprawa literówki w tokenie zachodniojapońskim `"やde"` -> `"やで"` w `WhisperDisambiguator.detect_batch_discourse_categories` oraz dodanie weryfikacji strukturalnej plansz wyliczenia punktowego / cennika (`^\d[\d,.\s]*\s*(?:points?|pts|candies|coins|gold|yen|¥)\s*:\s*\S+`) w `detect_event_visual_type` uniemożliwiającej błędną klasyfikację planszy jako dialogu w stylu Default.

### 🔹 INC-AVT-029 (Hotfix 11.1.4b: Serializacja Inferencji CUDA `_infer_lock` i Ochrona Przed Crashem CTranslate2 align w `whisper_engine.py`)
- **Status:** `RESOLVED (Hotfix 11.1.4b, Commity 1–2 — certyfikacja kodu: bd52c4c88e859b86e864ab9db96b8233a0be7d3e)`
- **Rozwiązanie:** Otoczenie wywołań `model.transcribe` oraz konsumpcji generatora `list(segments)` blokiem `with self._infer_lock:` w `transcribe_audio_slice` oraz `transcribe_batch_scene` (eliminacja kolizji wielowątkowej i błędu Access Violation 0xC0000005 w CTranslate2) oraz wyłączenie `word_timestamps=False` dla modeli o architekturze `kotoba`/`distil` (ochrona przed niestabilną funkcją C++ `Whisper::align` na 2-warstwowym dekoderze Distil-Whisper w float16).

### 🔹 INC-AVT-030 (Hotfix 11.1.5 / INC-AVT-026 z audytu 20261111_211338: Bramkowanie tagów socjolingwistycznych Rejestr: przez profil postaci)
- **Status:** `RESOLVED (Hotfix 11.1.5, Commity 1–2 — certyfikacja kodu: 3c70a557b77ce2b83bf9bcf5875bf6fe57f70db7)`
- **Rozwiązanie:** Wdrożenie deterministycznej metody `WhisperDisambiguator.validate_pragmatic_register_against_speaker` weryfikującej zgodność wykrytych dynamicznych etykiet pragmatycznych z `character_dossiers`, `character_registry` oraz cechami mówcy: blokada `Rejestr dziewczęcy` dla mężczyzn i seniorów, blokada `Szorstki żołnierski / Bojowy` dla rejestru dworskiego bez krzyku bojowego w prozodii, neutralizacja `Feudalny poddańczy / Wasal` dla standardowego keigo bez archaizmów feudalnych oraz walidacja rejestrów gwarowych (0.00 PLN).

### 🔹 INC-AVT-031 (Hotfix 11.1.5 / INC-AVT-027 z audytu 20261111_211338: Filtr składniowy 3. osoby adresata, in-memory sanitacja SeriesBible i ochrona glosariusza)
- **Status:** `RESOLVED (Hotfix 11.1.5, Commity 1–2 — certyfikacja kodu: 3c70a557b77ce2b83bf9bcf5875bf6fe57f70db7)`
- **Rozwiązanie:**
  1. Wdrożenie `_is_third_person_syntactic_context` w `scene_discourse.py` eliminującego fałszywy `lock=True` po zwrotach 3. osoby (`on behalf of`, `under`, `worthy of`, `of`, `to`, dopełniacz saksoński `'s`, orzeczenia 3. os.) oraz filtr obecności w scenie z `dramatic_sequences.characters_present`.
  2. Izolacja napisów ekranowych `is_sign` przed dziedziczeniem adresatów i czysta reprezentacja `SpeakerTurn` (eliminacja `'None'` i `'AMBIGUOUS'`).
  3. Konsensus płci per aktor w odcinku (`compute_actor_gender_consensus`) i egzekwowanie `male_only_scene` / `female_only_scene` z topologii sekwencji dramatycznych.
  4. In-memory reconcyliacja płci (`_reconcile_registry_gender_in_memory`), rewalidacja toponimów (`_sanitize_entity_categories_in_memory`) i wzbogacanie zdegenerowanych paradygmatów (`_enrich_declensions_from_profile`) w `series_memory.py` z zachowaniem 0 B diffu na dysku (Z16).
  5. Normalizacja znaczników `<i>...</i>` i zbędnych tagów kursywy na stylach `Italics` oraz ochrona zablokowanego glosariusza przed dryfem synonimicznym Fazy 2 w `translator.py`.

### 🔹 INC-AVT-032 (Mikro-Hotfix 11.1.7 / BŁĄD-HIST-1: Rozróżnienie tagu monologu Imię(M) od jawnej płci (M))
- **Status:** `RESOLVED (Mikro-Hotfix 11.1.7, Commity 1–2 — certyfikacja kodu: a733c068d2c1bf29af517bbb0a5059826bb7e5c7)`
- **Rozwiązanie:** W `metadata.py` oraz `scene_discourse.py` wprowadzono flagę `is_glued_single_m`, która odróżnia przyklejony sufiks monologu wewnętrznego w nazwie aktora (`Heroine(M)`) od jawnego oznaczenia płci męskiej ze spacją (`Soldier (M)`). Przy `is_glued_single_m` pole `gender` jest ustawiane na `None`, zapobiegając fałszywej maskulinizacji postaci żeńskich i pozwalając na pobranie zweryfikowanej płci z `SeriesBible`. Dodatkowo w Kroku 3 `translator.py` zweryfikowana płeć z bazy ma pierwszeństwo nad surowym `ex_gen`.

### 🔹 INC-AVT-033 (Mikro-Hotfix 11.1.7 / BŁĄD-HIST-2: Deduplikacja Whisper ASR dla kolejnych kwestii tego samego mówcy oraz przecieków >= 3 znaki)
- **Status:** `RESOLVED (Mikro-Hotfix 11.1.7, Commity 1–2 — certyfikacja kodu: a733c068d2c1bf29af517bbb0a5059826bb7e5c7)`
- **Rozwiązanie:** W `whisper_disambiguator.py:sanitize_aligned_whisper_transcripts` rozszerzono algorytm usuwania powtórzonych transkrypcji o deduplikację u tego samego mówcy (`len(speakers) == 1`) przy rozbieżności tekstu angielskiego, wybierając transkrypcję minimalizującą odchylenie od budżetu sylabicznego `_syl_dev`. Dla różnych mówców obniżono próg detekcji z 6 do 3 znaków w sytuacji, gdy teksty angielskie są odmienne.

### 🔹 INC-AVT-034 (Mikro-Hotfix 11.1.7 / BŁĄD-HIST-3: Ochrona intencji pytajnej z source_en i powtórzeń w EpisodeQualityGate — Z16-amendment #12)
- **Status:** `RESOLVED (Mikro-Hotfix 11.1.7, Commity 1–2 — certyfikacja kodu: a733c068d2c1bf29af517bbb0a5059826bb7e5c7)`
- **Rozwiązanie:** W `avt_linter.py` w ramach autoryzowanego `Z16-amendment #12`:
  1. W `audit_and_fix_entire_episode` dodano warunek `and "?" not in src_en_q` blokujący usuwanie pytajnika, gdy występuje on w `source_en`, oraz wykreślono `W porządku` z afirmatywnego strippingu pytajników.
  2. W regułach jąkania `stutter_pat` (linie 1391 i 7599) usunięto opcjonalną spację `\s*`, chroniąc celowe powtórzenia ekspresywne, onomatopeje i wołacze oddzielone spacją (`Imię? Imię?`, `Bum... bum... bum...`).

### 🔹 INC-AVT-035 (Mikro-Hotfix 11.1.7 / BŁĄD-HIST-4: Równowaga tagów stylizacji, wsparcie 3-wyrazowych terminów glosariusza i próg 38 CPL plansz)
- **Status:** `RESOLVED (Mikro-Hotfix 11.1.7, Commity 1–2 — certyfikacja kodu: a733c068d2c1bf29af517bbb0a5059826bb7e5c7)`
- **Rozwiązanie:**
  1. W `translator.py:extract_typesetting_tags` dodano automatyczne równoważenie par `{\i1}...{\i0}`, zapobiegające powstawaniu sierocych znaczników `{\i0}` i niezamkniętych `{\i1}`.
  2. W `translator.py:enforce_locked_glossary_terms` dodano obsługę 3-wyrazowych kanonicznych terminów glosariusza z zachowaniem odmiany rzeczownika nadrzędnego (`[Rzeczownik_odmieniony] [wyraz_środkowy] [dopełniacz]`).
  3. W `avt_linter.py:11450` (Z16-amendment #12) skorygowano próg przełamywania długich linii plansz i tytułów z `> 45` na standardowe `> 38` znaków (CPL <= 38).

---
## 📐 4. METRYKI OPERACYJNE POTOKU
- **Ograniczenia Ekranu ASS:** `CPS_PL <= 17.0` (dyskwalifikacja `> 20.0`), `CPL <= 38`, max 2 wiersze.
- **Podłoga Gęstości Seiyū:** `CPS_target(rho_x) = min(13.5, 7.5 + 0.5 * rho_x)` dla `rho_x >= 9.0 mor/s`.
- **Progi Golden Corpus:** Anchor Scenes = **100.0% PASSED**, Broader Corpus `>= 99.0%`, Atrybucja Płci `>= 99.8%`.
- **Macierz testowa Standardu 11.1.7:** `tests/` = `356 passed`, `test_system.py` = `71 passed, 153 deselected` (łącznie `427 passed` fast unit/integration + `153 deselected` slow/network, `5/5` pułapek Z16 `PASS`, 0 failing, Zero Regression Lock).

---

## 🛡️ 5. REJESTR DŁUGU TECHNICZNEGO I ARBITRAŻY ARCHITEKTONICZNYCH

| Data | ID Decyzji | Obszar | Opis Rozstrzygnięcia | Koszt |
| :--- | :--- | :--- | :--- | :--- |
| **2026-10-03** | `ARB-001` | Płeć / Cytaty | Nieodmienność obcych imion żeńskich na spółgłoskę i `QuoteShield` w Warstwie 4. | 0.00 PLN |
| **2026-10-10** | `ARB-002` | Onomastyka | Pierwszeństwo encji zarejestrowanych w `characters` nad toponimami glosariusza (`is_non_character_entity`). | 0.00 PLN |
| **2026-10-10** | `ARB-003` | Mowa Zapośredniczona | Styl `Italics` z markerami 2. os. lub adresem zewnętrznym traktowany jako dialog, a nie monolog. | 0.00 PLN |
| **2026-10-10** | `ARB-004` | Determinizm Offline | Całkowity zakaz zapytań LLM w Warstwie 4; 100% determinizmu offline. | 0.00 PLN |
| **2026-10-11** | `ARB-005` | Architektura | **Zero-Cosmetic Protocol**: Zakaz łatania JSON/ASS/lintera bez naprawy silnika Pythona. | 0.00 PLN |
| **2026-10-11** | `ARB-006` | Metadane / API | **AniList Season Fallback**: Automatyczne odcinanie sufiksów sezonowych (`S2`, `Season 2`) przy 404. | 0.00 PLN |
| **2026-10-11** | `ARB-007` | Graf Relacji | Separacja slotu mówcy (idx=0) od adresata (idx=1) oraz priorytet P0 dla zweryfikowanej płci. | 0.00 PLN |
| **2026-10-12** | `ARB-008` | Toponimy / ASS `\N` | Granica `(?:^|\\[Nnh]|[^\w])` odporna na `\N`, klasyfikacja `TOPONYM` i blokada narzędnika `-em` po `z` pochodzenia. | 0.00 PLN |
| **2026-10-12** | `ARB-009` | Liczba Mnoga | Detekcja audytorium mnogiego w `SpeakerTurn` (`-cie`, `your + [plural]`, JA `omaera`) i wsteczna harmonizacja `you -> wy/was`. | 0.00 PLN |
| **2026-10-12** | `ARB-010` | Aliasy Wiekowe | Rekurencyjne dziedziczenie `true_gender` dla prefiksów (`Young/Child X`) oraz etykiet relacyjnych (`X's Kid/Son`). | 0.00 PLN |
| **2026-10-12** | `ARB-011` | Druga Osoba / Wołacz | Dyadic Turn-Taking i `Vocative-Predicate Lock` uzgadniający czasowniki, przymiotniki i rzeczowniki predykatywne 2. osoby. | 0.00 PLN |
| **2026-10-13** | `ARB-012` | Triangulacja Płci | Asymetria akustyczna `librosa.pyin` (F0 <= 135 Hz męski bas, F0 > 135 Hz waga 0%) + izolacja podmiotu `nsubj` w `spaCy`. | 0.00 PLN |
| **2026-10-13** | `ARB-013` | Automat Diegetyczny | Interwały `PersonaInterval` z `episode_index`, dwuwarstwowa bramka monologu i ochrona cudzysłowów `「 」`/`『 』`. | 0.00 PLN |
| **2026-10-13** | `ARB-014` | Fleksja PWN | `DeclensionParadigm`: detektor japońskich mor CV `-e` (zakaz apostrofu) vs nieme angielskie `-e`, końcówka `-u` w W/Ms po afrykatach (`-tz -> -tzu`). | 0.00 PLN |
| **2026-10-13** | `ARB-015` | Audyt Śledczy AST | Wdrożenie `Zero-Literal & Stem Leakage` oraz obowiązkowego skanera `audit_diff.ps1` i szybkiej ścieżki `pytest -k`. | 0.00 PLN |
| **2026-10-16** | `ARB-016` | Swoboda Stylistyczna | **Stylistic Freedom Invariance**: Pełna autonomia stylistyczna LLM (elipsa, inwersja, czas teraźniejszy, ruchome końcówki). | 0.00 PLN |
| **2026-10-16** | `ARB-017` | Telemetria | **Modular World-State Telemetry**: `format_dry_telemetry_tag` przy progu >= 0.80, kategoryczny zakaz emitowania None/AMBIGUOUS. | 0.00 PLN |
| **2026-10-16** | `ARB-018` | Akustyka Audio | **Voiced-Frame Pooling**: Agregacja >= 25 ramek voiced `librosa.pyin` z filtracją `IQR/median > 0.35` i `std > 50 Hz`. | 0.00 PLN |
| **2026-10-16** | `ARB-019` | Epistemologia | **Directional Consensus Purity**: Tłumienie pewności < 0.95 przy purity < 0.65; wektor >= 0.85 przy czystym konsensusie 1.0. | 0.00 PLN |
| **2026-10-16** | `ARB-020` | Graf Dyskursu | **SubTurn Pivot Partitioning**: Rozcinanie tury mówcy na niezależne pod-tury przy Addressee Pivot oraz izolacja myśli. | 0.00 PLN |
| **2026-10-16** | `ARB-021` | Liczba Mnoga | **We_Group Set Algebra**: `We_Group = scene_participants - excluded_addressee` z trójstanową virility (VIRILE/NON_VIRILE/AMBIGUOUS). | 0.00 PLN |
| **2026-10-16** | `ARB-022` | Morfosyntaktyka | **Stem-First Execution Order**: Oboczności rdzenne `o:ó` i `ę:ą` przed ogólną podmianą sufiksów fleksyjnych. | 0.00 PLN |
| **2026-10-16** | `ARB-023` | Czas Przeszły | **Inwariant Morfemu Przeszłego `-ł-` / `-l-`**: Ochrona czasu teraźniejszego na `-am`/`-em` przed fałszywą fleksją przeszłą. | 0.00 PLN |
| **2026-10-16** | `ARB-024` | Klitki i Podmioty | **Zamknięta Biała Lista Klitkowa**: `bym/byś/żeś` z ochroną fałszywych klitek (`tym/ktoś/coś`) i podmiotów przeczących (`nikt/każdy`). | 0.00 PLN |
| **2026-10-16** | `ARB-025` | Homonimia PWN | **Strażnik Homonimii Miejscownika**: `w powiecie`, `na świecie`, `w mieście` wykluczone z flagowania jako 2. os. lm. czasownika. | 0.00 PLN |
| **2026-10-17** | `ARB-026` | Architektura | **Zero-Literal Pure Positive Domain Invariant Architecture**: Każdy operator systemowy T zdefiniowany wyłącznie przez D_pos; poza nią T(x) = x. | 0.00 PLN |
| **2026-10-17** | `ARB-027` | Model LLM | **Primary LLM Translation Authority**: Eliminacja wtórnych kaskad mutujących w post-processingu i na końcu odcinka. | 0.00 PLN |
| **2026-10-17** | `ARB-028` | Telemetria | **Declarative World-State Telemetry**: `format_dry_telemetry_tag` przy progu >= 0.80 bez wartości None/UNKNOWN/AMBIGUOUS. | 0.00 PLN |
| **2026-10-17** | `ARB-029` | Pamięć / Ontologia | **CharacterRecord Positive Schema & O(1) Alias Index**: Czyste pole description, separacja relacji skierowanych (X -> Y). | 0.00 PLN |
| **2026-10-17** | `ARB-030` | Normalizacja Etykiet | **Kanoniczna Normalizacja Etykiet Aktora**: `normalize_actor_tag` (odcinanie tagów technicznych, ekstrakcja P0 M/F, NFKD). | 0.00 PLN |
| **2026-10-17** | `ARB-031` | Dyskurs / Zbiory | **Rozłączne Zbiory We_Group & You_Group**: Symetryczna klasyfikacja virility z odcięciem mówcy dla 2. os. i adresata dla 1. os. lm. | 0.00 PLN |
| **2026-10-17** | `ARB-032` | Fleksja PWN | **Domena Pozytywna DeclensionParadigm**: Ochrona deskrypcji złożonych i sufiksów przymiotnikowych w przypadkach zależnych (T(x) = x). | 0.00 PLN |
| **2026-10-17** | `ARB-033` | Jakość / Linter | **Odwzorowanie Identycznościowe w Linterze**: Automatyczne `is_production`, wyłączenie mutatorów afektywnych, ochrona tekstu LLM. | 0.00 PLN |
| **2026-10-17** | `ARB-034` | Routing Potoku | **Strict Positive Domain Production Routing**: `strict_positive_domain=True` w L4104 i L5174 potoku produkcyjnego `translator.py`. | 0.00 PLN |
| **2026-10-17** | `ARB-035` | Monolit Bramki | **Legacy Monolith Bypass & Identity Pass-Through**: Pominięcie Faz 1-6 monolitu bramki i ochrona swobody stylistycznej LLM (\(\forall x \notin \mathcal{D}_{\text{pos}}, T(x) = x\)). | 0.00 PLN |
| **2026-10-17** | `ARB-036` | Ontologia / Pamięć | **Ontological Purification & CharacterRegistryDict**: Promocja płci do P0, separacja `relations` z transparentnym fallbackiem i aliasy pierwszych imion O(1). | 0.00 PLN |
| **2026-10-17** | `ARB-037` | Morfosyntaktyka | **Szereg Współrzędny Przymiotników i Paradygmat Powinien**: Symetryczna concordancja przymiotników i pełna odmiana czasownika ułomnego `powinien` (1. i 2. os., VIRILE/NON_VIRILE). | 0.00 PLN |
| **2026-10-17** | ARB-038 | Higiena Kodu | **Full-Codebase Zero-Anime-Literal Invariant**: Ekstirpacja 41 nazw anime w 9 plikach od linii 1 do EOF. | 0.00 PLN |
| **2026-10-17** | ARB-039 | Architektura | **Domyślny strict_positive_domain=True**: Wymuszenie czystej domeny pozytywnej D_pos i Identity Pass-Through. | 0.00 PLN |
| **2026-10-17** | ARB-040 | Pamięć / Ontologia | **Dynamiczny Fallback Sezonowy i Token-Set Equivalence**: _resolve_bible_path i obsługa szyku japońskiego w P0. | 0.00 PLN |
| **2026-10-18** | ARB-041 | Telemetria | **Pełna Deklaratywna Telemetria**: Zamiana strzałek dyrektywnych `->` i alarmów na czyste deskryptory stanu audio (`Sygnał audio JP: ...`, `Kotwica semantyczna audio JP: ...`, `[TELEMETRIA: ...]`). | 0.00 PLN |
| **2026-10-18** | ARB-042 | Kanon / Zasady | **Ekstirpacja 4 Klastrów Onomastycznych w rules.py**: Całkowite oczyszczenie reguł z literałów dialektów i postaci przy zachowaniu identyfikatorów filarów. | 0.00 PLN |
| **2026-10-18** | ARB-043 | Tarcza Regresyjna | **Synchronizacja Asercji Testowych (Standard 8.0)**: Dopasowanie 61 asercji do deklaratywnej telemetrii (179/179 PASSED, 0 naruszeń we wszystkich 5 bramkach). | 0.00 PLN |
| **2026-10-19** | `ARB-044` | Architektura Wariantu (d) | **Hybrydowa Straż Dowodowa (Standard 9.0)**: Odcięcie mutatorów lintera w produkcji ($T(x) = x$), Narrow Safety Net $P_0 \cap \text{EN}$, pre-translacyjna ingestia AniList $P_0$, aliasy $ph \leftrightarrow f$ w $\mathcal{O}(1)$, eliminacja pętli rewersji w Kroku 18, wołacz tytularny `-tz`, bariera regresji Fazy 2, higiena ASS i stabilne `[ID: event_id]` (183/183 PASSED). | 0.00 PLN |
| **2026-11-08** | `ARB-045` | Higiena Kodu | **Z16-amendment #9**: Neutralizacja ostatnich przykładów Z1 w `rules.py` (`FILAR XXVII` L309–312, `FILAR CXXXII` L1117) i re-certyfikacja baseline'u Z16 (`d310969`). | 0.00 PLN |
| **2026-11-09** | `ARB-046` | Telemetria / Dyskurs | **Telemetria Dyskursu i Arbitraż Ról Epizodycznych P2 (Standard 11.1.3)**: Naprawa indeksowania krotek w `log_scene_discourse` (INC-AVT-020), metryki czasu i zużycia tokenów Fazy 1 (INC-AVT-022), estymator kosztu P3-B (3150 tokenów), arbitraż płci ról epizodycznych P2 z ochroną F0 krzyku bojowego (INC-AVT-021) oraz rozstrzyganie virility diad mieszanych w POLYLOGUE (P3-A). | 0.00 PLN |
| **2026-11-10** | `ARB-047` | Telemetria / Testy | **Domknięcie Hotfixu 11.1.3a (P2-1, P3-1, P3-2)**: Odblokowanie tarczy F0 `<= 135 Hz` dla rzeczywistych etykiet `SpeakerVoiceClassifier`, izolacja wątkowa `_thread_local.last_batch_token_usage` w `translator.py` oraz ujednolicenie testów `T11.1.3_2` i `T11.1.3_4` z rzeczywistymi obiektami potoku. | 0.00 PLN |
| **2026-11-11** | `ARB-048` | Socjolingwistyka / ASR | **Wdrożenie Hotfixu 11.1.4 (P1-1..P1-6)**: Odkotwiczenie fałszywych dopasowań dialektu na czasownikach pospolitych, obsługa rejestru wojowniczki (-aru/-yaru), ojou-sama (-masu wa, -desu koto) oraz dziewczęcego (-nano), detekcja code-switchingu JA/EN (CODE_SWITCH_EN), most idiolektów CharacterDossier -> brief, persystencja speech_register w SeriesBible, word-level ASR Whisper z dedupem prefiksów i ochrona etykiet @Handle w translator.py (Z16-amendment #10). | 0.00 PLN |
| **2026-11-11** | `ARB-049` | Yakuwarigo / Dual / Cennik | **Wdrożenie Mikro-Hotfixu 11.1.4a (P2-RES-01, P2-RES-02, P3-RES-01, P3-RES-02)**: Priorytetyzacja rejestru -aru/-yaru i code-switchingu przed zaimkiem ore, wczesna synchronizacja rejestru do notes, arbitraż virility kwantyfikatora dualnego ('you two' / 'お二人') w diadach mieszanych, korekta tokenu hiragany やで oraz detekcja plansz wyliczeń punktowych w stylu Default (Z16-amendment #11). | 0.00 PLN |
| **2026-11-11** | `ARB-050` | Whisper / CUDA Thread-Safety | **Wdrożenie Mikro-Hotfixu 11.1.4b**: Serializacja inferencji GPU `with self._infer_lock:`, wyłączenie niestabilnego CTranslate2::Whisper::align (`word_timestamps=False`) dla modeli Kotoba/Distil-Whisper i czulszy VAD min_silence_duration_ms=140. | 0.00 PLN |
| **2026-11-11** | `ARB-051` | Dyskurs / Rejestr / Glosariusz | **Wdrożenie Hotfixu 11.1.5 (P1-1..P3-2)**: Bramkowanie telemetrii `Rejestr:` przez profil postaci (INC-AVT-030), in-memory reconcyliacja płci, toponimów i paradygmatów w `series_memory.py` (0 B diff na Z16), filtr składniowy 3. osoby `_is_third_person_syntactic_context` oraz obecności w scenie z `dramatic_sequences.characters_present` (INC-AVT-031), izolacja `is_sign`, konsensus płci aktora w odcinku, normalizacja znaczników `<i>` i ochrona zablokowanego glosariusza przed dryfem Fazy 2. | 0.00 PLN |
| **2026-11-12** | `ARB-052` | Dyskurs / ASR / EQG / Glosariusz | **Wdrożenie Mikro-Hotfixu 11.1.7 (BŁĄD-HIST-1..4 / INC-AVT-032..035)**: Rozróżnienie tagu monologu Imię(M) od jawnej płci (M) ze spacją (INC-AVT-032), deduplikacja Whisper ASR dla kolejnych kwestii tego samego mówcy oraz przecieków >= 3 znaki (INC-AVT-033), ochrona intencji pytajnej z source_en i celowych powtórzeń ze spacją w EQG (INC-AVT-034, Z16-amendment #12), równowaga tagów {\i1}...{\i0} w extract_typesetting_tags, wsparcie 3-wyrazowych terminów glosariusza i próg 38 CPL plansz (INC-AVT-035). | 0.00 PLN |
| **2026-11-13** | `ARB-053` | Modele / Koszt / Schemat | **Aktywna Migracja Profilu [3] Mistrzowski na Gemini 4 Hydrogen (Standard 11.2.0)**: Pełne przejście z `gemini-3.8-flash` na `gemini-4-hydrogen` dla Profilu 3 (`hydrogen` jako model domyślny), aktywacja Implicit Context Caching (-95% zniżki na input tokens), mapowanie budżetów myślenia na natywne `thinking_level="LOW"/"MEDIUM"` (Google GenAI SDK 3.3.0), odchudzenie schematów Pydantic (`LeanBatchTranslationResponse`, `LeanRefinedBatchResponse`) z redukcją tokenów wyjściowych o 40%, powiększenie rozmiaru paczki dialogowej do `--batch-size 30` (12-15 paczek na odcinek) oraz zabezpieczenie niezmiennika kosztowego (3.68 PLN netto za 350 linii) z zachowaniem 0 B diffu na plikach chronionych Z16 (Z16-amendment #13 wyłącznie dla verifier.py). | 0.00 PLN |
| **2026-11-13** | `ARB-054` | Import Scope / CLI Menu | **Likwidacja UnboundLocalError WhisperDisambiguator i Przywrócenie Sondy Menu (Standard 11.2.1 / INC-AVT-036)**: Usunięcie zagnieżdżonych lokalnych importów `WhisperDisambiguator` i `EpisodeProfiler` w `translator.py` zaciemniających importy modułowe, globalny import `_is_whole_line_italic` z `verifier.py`, usunięcie sztucznej listy `old_default_models` w `main.py` na rzecz deterministycznej detekcji jawnej flagi `-m`/`--model` w `sys.argv`, przywrócenie wyświetlania sondy latencji klastrów i tagu `tag_hydrogen` w Profilu 3 oraz równoległe sondowanie 5 modeli (`max_workers=5`). | 0.00 PLN |
| **2026-11-13** | `ARB-055` | Modele / Taryfikacja / Bezpieczeństwo | **Ścisła Izolacja gemini-4-hydrogen od gemini-4-argon i Blokada Wycofanych Modeli 2.x w model_resolver.py (Standard 11.2.2 / INC-AVT-037)**: Ścisła izolacja `hydrogen_candidates` (wymóg `hydrogen` oraz brak `argon`, `carbon`, `pro`), eliminacja kolizji alfabetycznej w Timsort z droższym `gemini-4-argon`, przekierowanie `argon` i `carbon` do `pro_candidates` i taryfikatora `GOOGLE_API_RATES["pro"]` w `pricing_guard.py`, oraz twarda filtracja wycofanych modeli 1.x i 2.x (`score[0] > 0 and score[0] < 3: continue`) eliminująca błędy 404 z `gemini-2.5-pro` z bezpiecznym fallbackiem do stabilnego `defaults["pro"]` (`gemini-3.1-pro-preview`). | 0.00 PLN |

---

## Backlog 11.0 — N-05: Oczyszczenie regexów w `get_focused_rules_for_batch` z japońskich tokenów leksykalnych

**Status:** `RESOLVED (Standard 11.1, Commit 3 — Z16-amendment #2, hash 2b4bc7d)`
**Zaktualizowano:** 2026-11-07 (Commit 4 domykający Standard 11.0)
**Zidentyfikowano:** Standard 10.3 (`9f4df49`), audyt czystości i rzetelności Filarów (`Raport_audytu_czystosci_i_rzetelnosci_filarow_SUPLEMENT.md`, FAZA 0)
**Przeklasyfikowano:** z P1 na P2 przed hotfixem 10.4 (na podstawie analizy semantyki Z4)

### Problem

W funkcji `get_focused_rules_for_batch` (`rules.py`) wewnętrzne wzorce regularne (regex) zawierają japońskie tokeny leksykalne:

- **`DYN_1`** (`en_slang_pat`, `jp_dialect_pat`): `wagahai`, `dechu`, `nyan`, `pyon`, `zura`, `gero`, `dabe`, `akan`, `chau`, `honma`, `yaro`, `seya`, `wakatten`, `shiran`, 8 znaków kana (`やん`, `やろ`, `ほんま`, `ちゃう`, `あかん`, `じゃけん`, `だべ`, `っす`)
- **`DYN_2`** (`archaic_pat`): `ojou`, `washi`, `sessha`, `warawa`, `onushi`, `gozaru`
- **`DYN_3`** (`honorific_pat`): `san`, `sama`, `kun`, `chan`, `sensei`, `senpai`, `dono`
- **`DYN_4`** (`age_gender_pat`): `kanojo-tachi`, `onnatachi`, `shonen`, `baba`, `bba`
- **`DYN_5`** (`combat_affect_pat`): `ottotto`, `kakegoe`
- **`DYN_8`** (`culture_signs_pat`): `tsukkomi`, `boke`, `neta`, `gyagu`, `dajare`, `giongo`, `gitaigo`, `bento`, `onigiri`, `ramen`, `udon`, `soba`, `tempura`, `sushi`, `sake`, `mochi`, `takoyaki`, `okonomiyaki`, `kotatsu`, `yukata`, `kimono`
- **`DYN_9`** (`lyric_high_pat`, `lyric_support_pat`): `namida`, `sayonara`, `sabishii`, `kanashii`, `natsukashii`, `itoshii`

### Dlaczego to NIE jest naruszenie Z4

Regex detekcji to **wewnętrzny mechanizm selekcji** (`True`/`False`), a nie **treść promptu** wysyłanego do LLM. LLM widzi wyłącznie **czysty** tekst reguły. Tokeny japońskie w regexach to **kategorie językowe** (partykuły dialektu, honoryfikatory), nie **instancje** (imiona, tytuły serii). Zasada 4 (Z4) zakazuje **instancji**, nie **kategorii**.

### Rozwiązanie (11.0)

**Opcja A (rekomendowana):** Przenieść japońskie tokeny z `rules.py` do `whisper_disambiguator.py` i przekazywać do `get_focused_rules_for_batch` **gotowe znaczniki** (`[ZNACZNIK_REJESTRU]`, `[ZNACZNIK_HONORYFIKATU]`, `[ZNACZNIK_SLANGU]`, `[ZNACZNIK_KULTUROWY]`, `[ZNACZNIK_EMOCJONALNY]`). Wtedy `rules.py` operuje **wyłącznie** na kategoriach metajęzykowych.

**Opcja B (minimalna):** Zostawić regexy bez zmian, dodać test `T11.0_1`, który dokumentuje istniejący stan (dług) — bez naprawy. Nie rekomendowane (test dokumentujący bug bez naprawy jest bezsensowny).

**Opcja C (odrzucona):** Usunąć japońskie tokeny z regexów bez przeniesienia ich do `whisper_disambiguator.py` — pogorszyłoby to precyzję triggerów (`DYN_1`, `DYN_5`, `DYN_8`, `DYN_9` przestałyby wykrywać japońskie markery).

### Ryzyko

- **Refaktoryzacja (Opcja A):** średnie. Zmiana logiki detekcji może wpłynąć na precyzję triggerów (fałszywe pozytywy/negatywy). Wymaga testów `T11.0_*` weryfikujących, że po refaktoryzacji `DYN_1`, `DYN_5`, `DYN_8`, `DYN_9` aktywują się na tych samych wejściach co przed.
- **Bez naprawy (Opcja B):** zerowe. Kod działa poprawnie, dług jest świadomie zaakceptowany.

### Priorytet

**Niski (P2).** N-05 nie blokuje 10.4 ani kolejnych hotfixów. Może zostać odłożone do 11.0 lub pominięte, jeśli priorytety się zmienią.


## Backlog 11.0 — N-06: Kolizja homonimiczna TOPONYM vs ANTHROPONYM (<NAZWA_SZKOŁY_1>)

**Status:** `RESOLVED (Standard 11.0, commity 941fe44, fb94a02)`
**Zweryfikowano w audycie weryfikacyjnym 11.0:** `Artefakty/Raport_audytu_weryfikacyjnego_11_0_koncowy.md` — werdykt `FIX-C.1 BEZPIECZNA`, `FIX-C.2 BEZPIECZNA`, `FIX-C.3 BEZPIECZNA`
**Zidentyfikowano:** `Raport_audytu_arnold_toponym_i_duplikacji_bible.md` (2026-11-05, Defekt C)

### Problem

W `series_bible` token `<NAZWA_SZKOŁY_1>` istnieje wyłącznie jako jednowyrazowy alias nazwiska rekordu ANTHROPONYM `<NAZWA_POSTACI_1>`, a nie jako osobny wpis TOPONYM w `entity_categories`. W efekcie `is_non_character_entity("<NAZWA_SZKOŁY_1>")` (`series_memory.py:8606–8617`) zwraca `False`, a telemetria w kwestii z `relations with <NAZWA_SZKOŁY_1>` przypisuje `Adresat: <NAZWA_SZKOŁY_1> (FEMININE)`.

### Rozwiązanie (11.0)

Wdrożenie operacji `FIX-C.1` (ekstrakcja nazw instytucji/lokacji ze słownika, kotwic fabularnych i profilu odcinka do `entity_categories` jako `TOPONYM` pod kluczem `institutional_toponyms`, commit `941fe44`), `FIX-C.2` (odpięcie kolidującego jednowyrazowego nazwiska w RAM bez wywoływania zapisu na dysk, commit `941fe44`) oraz `FIX-C.3` (kontekstowa ochrona przyimków lokatywnych/relacyjnych w `is_non_character_entity` i filtr przyimkowy w `_detect_event_vocative`, commit `fb94a02`).


## Backlog 11.0 — N-07: Adresowanie mówców tłumu Mob* i rozbijanie identyfikatorów CamelCase

**Status:** `RESOLVED (Standard 11.0, commit 8c0037f)`
**Zweryfikowano w audycie weryfikacyjnym 11.0:** `Artefakty/Raport_audytu_weryfikacyjnego_11_0_koncowy.md` — werdykt `FIX-E.1 BEZPIECZNA`, `FIX-E.2 BEZPIECZNA`
**Zidentyfikowano:** `Raport_audytu_arnold_toponym_i_duplikacji_bible.md` (2026-11-05, Defekt E)

### Problem

1. `populate_secondary_actor_tags` (`series_memory.py:6941`) używa `re.findall(r"\b\w+\b", clean_tag.lower())`, co nie dzieli identyfikatorów CamelCase (`<GRUPA_TŁUMU_1>` typu `MobMan2`, `MobWoman`, `MeanGirl`), przez co mówcy tłumu otrzymują w `series_bible` `gender: "UNKNOWN"`.
2. W `scene_discourse.py` (`resolve_turn_addressee`) przy braku zweryfikowanej płci poprzedniego mówcy tłumu Forward Lookahead przypisuje jako adresata mówcę kolejnej sceny po cięciu montażowym (`<BYT_KRÓLEWSKI_1>`).

### Rozwiązanie (11.0)

Wdrożenie operacji `FIX-E.1` (rozbijanie granic CamelCase i cyfr w `_split_camel_case_tokens`, aktualizacja rekordów `UNKNOWN` w `populate_secondary_actor_tags`, podział w `resolve_lexical_label_gender` oraz ochrona par z sufiksem liczbowym w kroku `8b`) oraz `FIX-E.2` (izolacja mówców `Mob*`/`Crowd*` w Krokach 3 i 4 `resolve_turn_addressee` oraz filtr deiktyków 3. os. per klauzula w `_detect_event_vocative`).


## Backlog 11.0 — N-08: Historyczne rozszczepienie odcinka S2-02 w pliku bazowym <SERIA_BASE>_bible.json

**Status:** `OPEN` (P3, przeniesione do backlogu 11.1 — poza zakresem 11.0; wymaga uruchomienia `tools/consolidate_bibles.py --migrate-misplaced-season-episodes` lokalnie przez operatora poza reżimem Z16)
**Zaktualizowano:** 2026-11-07 (Commit 4 domykający Standard 11.0)
**Zidentyfikowano:** `Raport_audytu_weryfikacyjnego_10_6_3_defekt_D.md` oraz aneks uzupełniający (2026-11-05)

### Problem

Przed naprawą `_resolve_bible_path` w 10.6.3 (`FIX-D.1`) odcinek `S2 - 02` serii `<SERIA_BASE>` został zapisany w pliku `<SERIA_BASE>_bible.json` (`season_num=None`), podczas gdy odcinek `S2 - 01` zapisał się w `<SERIA_BASE>_2nd_Season_bible.json` (`season_num=2`). Ponieważ oba pliki są śledzone w repozytorium git i objęte ochroną Z16, a `consolidate_split_bibles` celowo nie łączy różnych sezonów (`None` vs `2`, zgodnie z `T10.6.3_7`), wpis ten pozostaje nienaruszony w 10.6.3.

### Rozwiązanie (11.0)

Dodanie w `tools/consolidate_bibles.py` opcjonalnej flagi `--migrate-misplaced-season-episodes` (uruchamianej lokalnie przez operatora poza reżimem Z16), która przenosi wpisy `episodes_translated` i `batch_stats` zawierające jawny znacznik `S2` z pliku `<SERIA_BASE>_bible.json` do `<SERIA_BASE>_2nd_Season_bible.json`.


## 🏛️ ARB-056 / INC-AVT-038..042: Hotfix 11.2.3 — Hybrydowy Context Cache Gemini 4 Hydrogen, Granice Słów Rejestru, Pre-pass Scen, Fleksja Toponimów i Integralność Typograficzna ASS

- **Status:** `RESOLVED (Standard 11.2.3, commity 2ae94bf, d6f7355)`
- **Zidentyfikowano:** Produkcyjny audyt wykonawczy modelu `gemini-4-hydrogen` i logi telemetryczne potoku
- **Commit certyfikacji kodu:** `d6f7355e28e038dea105dd34da57514053395e96` (`d6f7355`)

### Składowe Wdrożenia:
1. **INC-AVT-038 (Hybrydowy Context Cache dla Gemini 4 Hydrogen):**
   W `context_cache.py` wprowadzono pełną obsługę tworzenia i wyszukiwania serwerowego `CachedContent` (`cachedContents/...`) dla modeli `gemini-4-hydrogen` na rzeczywistym kliencie API (`client.caches.create`), z automatycznym awaryjnym fallbackiem do niejawnego tokenu `"__IMPLICIT_CACHE_95__"` w przypadku braku obsługi lub przekroczenia limitów.
2. **INC-AVT-039 (Uszczelnienie Granic Słów \b w Rejestrze Pragmatycznym Yakuwarigo):**
   W `translator.py` dodano rygorystyczne granice słów `\b` dla zaimków i leksemów rejestru żołnierskiego/bojowego (`\b(?:ore|oresama|temee|kisama|yarou|kono\s*yarou)\b`), wycięto fałszywe dopasowania cząstek (`"どうぞ"`, `"想像"`), a w dialekcie południowym wykluczono japońskie formy desideratywne czasowników (`"たい"`). W `whisper_disambiguator.py` zablokowano narzucanie rejestru żołnierskiego dla potwierdzonych postaci żeńskich bez stylu bitewnego.
3. **INC-AVT-042 (Niezmiennik unknown_count == 0 w Pre-passie Scen i Promocja Płci z Tytułów):**
   W `translator.py` (`_precompute_episode_scene_genders`) wprowadzono licznik `unknown_count`, blokując przypisywanie jednolitej płci sceny, gdy chociaż jeden niebędący planszą mówca ma status nieznany. Dodatkowo w `series_memory.py` wprowadzono skanowanie prefiksów tytularnych (księżniczka, królowa, król, książę) w profilu odcinka w RAM.
4. **INC-AVT-040 (7-przypadkowa Fleksja Toponimów Spółgłoskowych w RAM):**
   W `series_memory.py` dodano deterministyczne generowanie 7-przypadkowego paradygmatu dla toponimów jednowyrazowych na spółgłoski twarde i wargowe oraz na `-ia`/`-ja`, integrując je z `DeclensionParadigm` i słownikiem `places` bez zapisu na dysk.
5. **INC-AVT-041 (Ochrona Tagów \clip(...) i Pozycjonowania Plansz):**
   W `translator.py` rozszerzono `sanitize_ts_prefix_for_translation` o parametr `preserve_clip: bool = False`, aktywowany dla plansz wielowarstwowych frame-by-frame (`\pos` + `\clip`). Dodano także ochronę tagu wyrównania górnego `\an8` dla napisów stylizowanych w górnej części ekranu.


## 🏛️ ARB-057 / INC-AVT-043..046: Standard 11.2.5 — Zewnętrzne Ugruntowanie Ontologiczne (AniList GraphQL), Ochrona Łączności Radiowej i Meldunków, Ochrona Eponimów i Sanitacja Ról Zbiorowych

- **Status:** `RESOLVED (Standard 11.2.5, commity dcbbe50, 37029a4)`
- **Zidentyfikowano:** Produkcyjne zgłoszenia awarii ontologicznych, meldunków wojskowych oraz ról zbiorowych
- **Commit certyfikacji kodu:** `37029a4c9713fbe376699512e9100f5599ce7e0a` (`37029a4`)

### Składowe Wdrożenia:
1. **INC-AVT-043 (Zewnętrzne Ugruntowanie Ontologiczne AniList GraphQL & In-Memory Reconcile):**
   W `metadata.py` zaimplementowano klasę `ExternalGenderResolver` odpytującą punkt końcowy AniList Character GraphQL z rygorem `Franchise Matching Guard` (porównanie znormalizowanego sluga franczyzy z tytułami romaji i english powiązanych mediów), buforem dyskowym `series_memory/.external_character_cache.json` z atomowym zapisem, bezpiecznikiem awaryjnym `Circuit Breaker` (3 kolejne błędy otwierają bezpiecznik) oraz flagą środowiskową `ENABLE_EXTERNAL_GENDER_RESOLVER`. W `series_memory.py` rozszerzono `_reconcile_registry_gender_in_memory` o skanowanie `dramatic_summary`, `female_only_scene`, pełną fleksję polskich tytułów tytularnych, dziedziczenie płci wariantów `-like`/`-clone` oraz fallback do `ExternalGenderResolver`.
2. **INC-AVT-044 (Ochrona Łączności Radiowej i Meldunków Wojskowych — Radio & Dispatch Invariance):**
   W `translator.py` zaimplementowano regułę *Radio & Dispatch Invariance* w promptach systemowych Fazy 1 i Fazy 2 (DialogVerifier), nakazującą przekładanie wojskowych potwierdzeń odbioru (`"Roger."`, `"Copy that."`, `"Understood."`, `"Acknowledged."`) w formie bezosobowej (`"Przyjęto."`, `"Zrozumiano."`) lub żeńskiej (`"Przyjęłam."`, `"Zrozumiałam."`), eliminując fałszywą maskulinizację (`"Przyjąłem."`) przy braku zweryfikowanego mężczyzny jako mówcy.
3. **INC-AVT-045 (Ochrona Tożsamości Eponimów i Odblokowanie Paradygmatów TOPONYM):**
   W `series_memory.py` w funkcji `_compute_toponym_declension` zaimplementowano strażnika eponimów: w przypadku wykrycia leksemu należącego do kanonicznych imion męskich (`CANONICAL_MALE_NAMES`) lub spółgłoskowych żeńskich (`FOREIGN_FEMALE_CONSONANT_NAMES`), funkcja zwraca `None` (Identity Pass-Through), zapobiegając błędnej deklinacji imienia jako toponimu. Ponadto w `SeriesBible.get_declension_paradigm` odblokowano kategorię `EntityCategory.TOPONYM` z przeszukiwaniem słowników `places` i `declensions` oraz fallbackiem do `DeclensionParadigm.create_for_name`.
4. **INC-AVT-046 (Sanitacja Ról Zbiorowych i Orszaku — SECONDARY_COLLECTIVE_ROLES):**
   W `series_memory.py` zdefiniowano zbiór `SECONDARY_COLLECTIVE_ROLES` (`torimaki`, `retinue`, `followers`, `servants`, `attendants`, `guards`, `soldiers`, `squad`, `escort`, `unit`, `crowd`). W funkcjach `populate_secondary_actor_tags` oraz pętli relacji `clean_p` zablokowano fałszywą feminizację i maskulinizację orszaku/straży, wymuszając dla bytów zbiorowych stan `gender: "UNKNOWN"`, `priority: "P2"`, `has_verified_gender: False`.


## 🏛️ ARB-058 / INC-AVT-047..050: Standard 11.2.6 — Cost Ceiling Guard, Hybrid Cache Prefix Anchor, In-Batch Deduplication & Phase 2 Flight Recorder Telemetry

- **Status:** `RESOLVED (Standard 11.2.6, commity c0361b8, 35aefe9, 9e5c8e6)`
- **Zidentyfikowano:** Przekroczenia sufitu kosztowego G-Q11, brakujące kotwiczenie prefiksu w konfiguracji cache, redundancję paradygmatów wewnątrz paczki oraz brak granularnej telemetrii Fazy 2.
- **Commit certyfikacji kodu:** `35aefe909faffbe8ee7a400cc778feb99b2e678a` (`35aefe9`)

### Składowe Wdrożenia:
1. **INC-AVT-047 (Sufit Kosztowy G-Q11 i Estymator Obciążenia Roboczego):**
   W `pricing_guard.py` zaimplementowano funkcję `estimate_loaded_workload_cost_pln` wyliczającą łączny koszt tłumaczenia odcinka z uwzględnieniem rabatu Context Cache (-95% dla wejścia) oraz bufora bezpieczeństwa 1.15. Wprowadzono twardą regułę sufitu budżetowego G-Q11: `<= 3.50 PLN netto` dla paczki standardowej 350 linii / 12 paczek oraz `<= 3.80 PLN netto` dla paczki gęstej 518 linii / 19 paczek.
2. **INC-AVT-048 (Kotwiczenie Prefiksu w Konfiguracji Hybrydowego Cache):**
   W `context_cache.py` w klasie `ContextCacheManager.get_or_create_cache` wprowadzono bezpieczne kotwiczenie zawartości `contents=[types.Content(parts=[types.Part.from_text(text=anchor_text)])]` w obiekcie `types.CreateCachedContentConfig`, eliminując błędy odrzucenia pustej konfiguracji przez Google API.
3. **INC-AVT-049 (Wewnątrzpaczkowa Deduplikacja Paradygmatów i Glosariusza):**
   W `translator.py` w metodzie `_prepare_batch_prompt` zaimplementowano zbiory śledzące `seen_paradigms_in_batch` oraz `seen_glossary_in_batch`. Uniemożliwiono wielokrotne powielanie tej samej matrycy deklinacyjnej lub definicji słownikowej dla kolejnych wystąpień postaci/terminu w obrębie 30-liniowej paczki dialogowej, redukując objętość promptu o 25–40%.
4. **INC-AVT-050 (Granularna Telemetria Czasu Odpowiedzi i Tokenów Fazy 2):**
   W `pipeline_logger.py` (`EpisodeFlightRecorder.log_phase2_verifier`) oraz w `translator.py` rozszerzono rejestrację weryfikatora Fazy 2 o `response_time_sec` oraz strukturę `token_usage` (`prompt`, `cached`, `output`, `model`), zapewniając pełną przejrzystość finansowo-wydajnościową w czarnej skrzynce potoku.


## 🏛️ ARB-059 / INC-AVT-055..058: Standard 11.2.8 — Adaptive F1 Thinking, AniList GraphQL Resilience & Lexicon Fallback, Real-Cache UI Telemetry, PricingGuard Sync & Multi-Season Bible Hygiene

- **Status:** `RESOLVED (Standard 11.2.8, commity ad73afd, 18f9000, HEAD)`
- **Zidentyfikowano:** Podatność punktu końcowego AniList GraphQL (HTTP 404/403) na blokady Cloudflare, brak lokalnego fallbacku onomastycznego, pozorne komunikaty rabatu cache w konsoli (Phantom Cache Discount UI), brak automatycznej higieny baz wielosezonowych, potrzebę dynamicznego sterowania poziomem CoT Fazy 1 w zależności od długości odcinka oraz rozbieżność estymatora PricingGuard.
- **Commit certyfikacji kodu:** `18f900066d6772ce442ed7b9d3ac316b205513e8` (`18f9000`)

### Składowe Wdrożenia:
1. **INC-AVT-055 (Luka Ewidencyjna Identyfikatorów INC Standardu 11.2.6):**
   Formalne domknięcie rejestru w `PROJECT_MEMORY.md` poprzez rejestrację bloku ARB-058 obejmującego incydenty INC-AVT-047..050 dla Standardu 11.2.6.
2. **INC-AVT-056 (Odporność AniList GraphQL i Lokalny Fallback Fansub Lexicon):**
   W `metadata.py` w klasie `ExternalGenderResolver.resolve_character_gender` zaktualizowano nagłówki HTTP żądania GraphQL o pełny nagłówek przeglądarkowy `User-Agent` (Chrome/130 na Windows), `Origin: https://anilist.co` oraz `Referer: https://anilist.co/`, eliminując odrzucanie zapytań kodem 403/404 przez węzły brzegowe Cloudflare. Ponadto w przypadku awarii sieciowej (`HTTPError`, `URLError`, timeout) lub aktywnego bezpiecznika `_CIRCUIT_OPEN`, wdrożono deterministyczny fallback lokalny przeszukujący słowniki fansuberskie w `series_memory/fansub_lexicons/*.json` i zapisujący wynik w pamięci RAM pod kluczem `source: local_fansub_lexicon`.
3. **INC-AVT-057 (Likwidacja Pozornego Rabatu Cache w Konsoli — Real-Cache UI Telemetry & Permanent Hydrogen Resolution):**
   - **Status:** RESOLVED (Standard 11.2.9: ominięcie explicit cache dla Hydrogen, Warm-Up Ping per klucz w puli, Canary Warmup Retry na Paczce 0).
   W `context_cache.py` i `translator.py` usunięto przedwczesny komunikat informujący o zablokowaniu rabatu -90%/-95% przed nawiązaniem połączenia z API. Zastąpiono go komunikatem oczekiwania na telemetrię serwerową: `[Context Cache]: Zainicjalizowano konfigurację bufora hybrydowego. Oczekiwanie na telemetrię Paczki 0...`. W `_process_single_batch` zaimplementowano dynamiczny audyt na Paczce 0: w przypadku potwierdzenia `cached_content_token_count >= 32768` emitowany jest komunikat `[Context Cache ACTIVE]`, a w przypadku `0` wyzwalane jest jawne ostrzeżenie konsolowe i logowe `[Context Cache WARN / INC-AVT-057]`. W Standardzie 11.2.9 trwale zlikwidowano cold-start poprzez ominięcie `caches.create`, rejestrację implicit cache w `MultiKeyClientPool`, Warm-Up Ping per klucz w `ensure_cache_ready` oraz automatyczny retry na Paczce 0.
4. **INC-AVT-058 (Dług Weryfikacji Empirycznej i Higiena Baz Wielosezonowych SeriesBible):**
   W `series_memory.py` oraz `translator.py` zaimplementowano metodę `update_after_episode` oraz uszczelniono `_resolve_bible_path` i `save()`: wykrycie w ścieżce pliku lub tytule znacznika kolejnego sezonu (`S2`, `Season 2`, `2nd Season`, `S3` itp.) deterministycznie kieruje do dedykowanej bazy sezonowej, zapobiegając zanieczyszczaniu pól `episodes_translated` i `batch_stats` pliku bazowego (Sezonu 1).
5. **Adaptive F1 Thinking & Synchronizacja PricingGuard:**
   W `main.py` dodano flagę CLI `--thinking-f1` (`auto`, `low`, `medium`), a w `translator.py` zaimplementowano metodę `resolve_f1_thinking_budget`: w trybie `auto` dla odcinków $\le 360$ linii przydzielany jest budżet `3072` (MEDIUM CoT, koszt $\le 3.40$ PLN netto), a dla odcinków $> 360$ linii budżet `0` (LOW CoT). W `pricing_guard.py` zsynchronizowano estymator `estimate_loaded_workload_cost_pln` z parametrem `f1_thinking_level`, gwarantując dokładne wyliczanie kosztów tokenowych F1 (LOW: 1750 tok / ~2.21 PLN netto, MEDIUM: 4822 tok / ~3.32 PLN netto dla 350 linii / 12 paczek oraz ~5.25 PLN netto dla 518 linii / 19 paczek).


## 🏛️ ARB-060 / INC-AVT-057: Standard 11.2.9 — Permanent Resolution of INC-AVT-057 Context Cache HALT on Gemini 4 Hydrogen, MultiKey Implicit Replication & Canary Retry Gate

- **Status:** `RESOLVED (Standard 11.2.9: ominięcie explicit cache dla Hydrogen, Warm-Up Ping per klucz w puli, Canary Warmup Retry na Paczce 0)`
- **Zidentyfikowano:** Model `gemini-4-hydrogen` nie obsługuje jawnego tworzenia zasobów cache (`client.caches.create`), a w trybie buforowania automatycznego (implicit caching) punkt buforowania na serwerach Google jest tworzony dopiero po przetworzeniu pierwszego żądania. Skutkowało to odrzucaniem żądań i wyzwalaniem bezpiecznika kosztowego `_audit_batch0_context_cache`.
- **Komponenty naprawy:**
  1. `context_cache.py`: Natychmiastowe mapowanie `__IMPLICIT_CACHE_95__` w `_LOCAL_CACHE_REGISTRY` dla modeli z rodziny `gemini-4-hydrogen` z pominięciem `client.caches.create`.
  2. `client_factory.py`: Rejestracja `__IMPLICIT_CACHE_95__` w mapie cache `MultiKeyClientPool.init_replicated_cache` dla każdego klucza w puli.
  3. `context_cache.py`: Pre-flight Warm-Up Ping w `ensure_cache_ready` (1-tokenowe mikro-zapytanie z pełnym `system_instruction` rozgrzewające prefiks na każdym kluczu w puli).
  4. `translator.py`: Adaptacyjny Canary Warmup Retry na Paczce 0 w `_process_single_batch` (automatyczne jednorazowe ponowienie zapytania przy `cached_tokens == 0` na modelach Hydrogen przed audytem kosztowym).


## 🏛️ ARB-061 / INC-AVT-059: Standard 11.2.10 — Kompleksowa Architektura Cache (F1 + F2, Key-Affinity, Continuous Sentinel & Savings Ratio Governance)

- **Status:** `RESOLVED (Standard 11.2.10, commity 195f151, 4a5620b, d3ccbbb, 4373b99, 3539a8a, HEAD)`
- **Zidentyfikowano:** Utrata rabatu Context Cache (-95%) w trakcie tłumaczenia pełnego odcinka (koszt rzeczywisty 18.48 PLN zamiast $\le 4.00$ PLN netto). Przyczyny źródłowe:
  1. Zmienny prefiks F1 przez JIT character scoping i wstrzykiwanie reguł/historii przed rejestrem.
  2. Brak key-affinity: losowy round-robin w MultiKeyClientPool kierował paczki na sloty bez rozgrzanego bufora.
  3. Wybiórczy audyt telemetrii (wyłącznie Paczka 0 `b_idx == 0`); brak nadzoru nad paczkami $1..N$ i Fazą 2.
  4. Niekontrolowany wzrost prefiksu F2 w `DialogueVerifier` (akumulacja historii i redundancja promptu systemowego).
- **Commit certyfikacji kodu:** `3539a8a7dbdca5db1cb64b22fec829391104e797` (`3539a8a`)

### Składowe Wdrożenia:
1. **Filar A (Niezmienny Prefiks Promptu Fazy 1 — `translator.py`):**
   Przeniesiono wszystkie statyczne bloki kontekstowe na początek promptu Fazy 1. Zastąpiono zmienny JIT Scoping alfabetycznie posortowanym rejestrem `self.character_registry`, gwarantując stabilny bajtowo prefiks o rozmiarze $\ge 33\,500$ tokenów. Wszystkie elementy zmienne per paczka (`focused_rules_str`, `history_context`, `lookahead_events`) przeniesiono za prefiks do sekcji `DYNAMIC_USER_SUFFIX`.
2. **Filar B (Ciągły Strażnik Bufora — Continuous Cache Sentinel — `translator.py`):**
   Zaimplementowano metodę `_audit_batch_context_cache(b_idx, cached_tokens, phase)` audytującą KAŻDĄ paczkę $0..N$ w Fazie 1 oraz Fazie 2. Usunięto flagę jednorazowości audytu. W przypadku `cached_tokens == 0` na modelach z rodziny Hydrogen uruchamiany jest automatyczny JIT Warmup Retry (1.2 s), a w razie niepowodzenia — natychmiastowe zatrzymanie potoku przez `os._exit(1)`.
3. **Filar C (Deterministyczny Key-Affinity Dispatcher — `client_factory.py`, `context_cache.py`, `translator.py`):**
   W `MultiKeyClientPool.get_client` wprowadzono parametr `affinity_idx`, deterministycznie mapujący paczkę na stały klucz w puli (`available_indices[affinity_idx % len(available_indices)]`). W `context_cache.py` wdrożono sekwencyjny rozgrzewacz Hydrogen pingujący każdy klucz z logowaniem `[MultiKey Warm-Up]`.
4. **Filar D (Niezmienny Prefiks i Sufit Kontekstu F2 — `verifier.py`, `translator.py` / Z16-amendment #14):**
   W `DialogueVerifier.verify_batch` ograniczono `history_context` do ostatnich 4 kwestii dialogowych i usunięto ~2.5k tokenów zduplikowanej doktryny reżyserskiej z `prompt_lines` (pozostawionej w `system_instruction`). Wprowadzono `self._thread_local = threading.local()` do izolacji telemetrii tokenów per wątek roboczy oraz przekazywanie `batch_idx` dla key-affinity.
5. **Filar E / Governance (Audyt Efektywności i Sufit Kosztowy — `pricing_guard.py`, `translator.py`):**
   W `PricingGuard.calculate_actual_cost_breakdown` dodano kalkulację wskaźnika efektywności `savings_ratio = round(savings_pln / max(0.01, standard_net_pln), 4)` oraz logowanie błędu krytycznego przy `savings_ratio < 0.85 and total_net_pln > 4.00`. W banerze końcowym potoku wyświetlana jest precyzyjna efektywność rabatu wraz z alertem nadzorczym.


## 🏛️ ARB-062 / INC-AVT-060: Standard 11.2.11 — Symetria Dekodera Fazy 2 i Obwód F2 Canary JIT Retry

- **Status:** `RESOLVED (Standard 11.2.11, commity b1536fd, 93cc90b, 252aee4)`
- **Zidentyfikowano:** W trakcie rzeczywistego przebiegu odcinka 327 linii F1 uzyskała rabat (94 380 tokenów), ale F2 wywołała HALT na Paczce 0 (cached: 0). Przyczynami były: (1) asymetria sygnatury rozgrzewki pingu weryfikatora (brak thinking_config oraz response_schema w ensure_cache_ready dla tagu "verifier"), co sprawiło, że serwery Google nie dopasowały bufora tekstowego do zlecenia z aktywnym CoT i JSON; (2) brak pętli Canary JIT Retry w Fazie 2, co powodowało natychmiastowy rzut os._exit(1) przy pojedynczym opóźnieniu TPU.
- **Komponenty Naprawy:**
  1. `context_cache.py`: Rozszerzenie `ensure_cache_ready` o parametry `thinking_config`, `response_schema` oraz `response_mime_type`, ujednolicenie `contents=["PING_WARMUP_INIT"]`.
  2. `translator.py`: Zbudowanie i przekazanie pełnej konfiguracji F2 do warm-upu weryfikatora.
  3. `translator.py`: Wdrożenie bloku 1.2s sleep + retry dla Fazy 2 przed rzutem Fail-Fast.
  4. `tests/test_context_cache_guard.py`: Dedykowane testy jednostkowe symetrii i retry F2.


## 🏛️ ARB-063 / INC-AVT-061: Standard 11.2.12 — Likwidacja Cross-Phase Cache Thrashing i Baseline F1 LOW Thinking

- **Status:** `RESOLVED (Standard 11.2.12, commity 88e771f, 6875bdb, 518ea55)`
- **Zidentyfikowano:** W puli wielu kluczy (`MultiKeyClientPool`), gdy Faza 1 i Faza 2 były wywoływane z tym samym indeksem `b_idx`, obie fazy kierowane były na ten sam klucz i slot bufora TPU. Powodowało to wzajemną eksmisję snapshotu bufora tekstowego (cross-phase cache thrashing) w węzłach TPU, skutkując koniecznością powtarzania zapytań przez obwód F2 JIT retry. Dodatkowo, uruchamianie równoległej puli wątków natychmiast po Paczce Kanarkowej nie dawało backendowi Google wystarczającego czasu na zakończenie indeksacji bufora TPU, a domyślny tryb myślenia `auto` dla Fazy 1 alokował 3072 tokeny CoT, generując niepotrzebne koszty.
- **Komponenty Naprawy:**
  1. `translator.py`: Wprowadzenie offsetu indeksu klucza dla Fazy 2: `f2_affinity_idx = b_idx + 1 if hasattr(self, "client_pool") and self.client_pool else b_idx`, co separuje sloty kluczy API i węzły TPU między F1 a F2.
  2. `translator.py`: Wdrożenie pauzy stabilizacyjnej `time.sleep(1.5)` po sekwencyjnej Paczce Kanarkowej przed uruchomieniem równoległego `ThreadPoolExecutor`.
  3. `main.py` & `translator.py`: Przestawienie domyślnego poziomu myślenia CoT Fazy 1 na stały `LOW` (`budget = 0`) w parserze CLI (`--thinking-f1 default="low"`) oraz w `resolve_f1_thinking_budget`.
  4. `tests/test_context_cache_guard.py`: Dedykowane testy jednostkowe `test_f2_affinity_offset_prevents_collision` oraz `test_f1_thinking_default_low`.


## 🏛️ ARB-064 / INC-AVT-062: Standard 11.2.13 — Asymetryczne Partycjonowanie 2:1 i Dwufazowa Bariera Potoku (Fix D.1)

- **Status:** `RESOLVED (Standard 11.2.13, commity b08c42e, d3fe0ec, HEAD)`
- **Zidentyfikowano:** W konfiguracji z równoległym przetwarzaniem paczek w locie (Faza 1 i Faza 2 przeplatające się w czasie na klastrach TPU) dochodziło do zjawiska Cross-Phase Buffer Collision — zlecenia Fazy 2 (Redakcja z CoT i JSON) wysyłane równocześnie z draftingiem Fazy 1 wywoływały rotację i unieważnianie snapshotów bufora tekstowego (prefix cache) na serwerach Google, co skutkowało stratą rabatu -95% i wzrostem kosztu odcinka z oczekiwanych ~3–4 PLN do kilkunastu PLN.
- **Komponenty Naprawy:**
  1. `translator.py:__init__`: Wdrożenie asymetrycznego partycjonowania puli wielu kluczy 2:1. W konfiguracji $\ge 3$ kluczy, $K_0, K_1$ są przypisane wyłącznie do Fazy 1 (`client_pool_f1`), a $K_2$ wyłącznie do Fazy 2 (`client_pool_f2`). Weryfikator (`DialogueVerifier`) otrzymuje bezpośrednio `self.client_pool_f2`.
  2. `translator.py`: Dekompozycja metody `_process_single_batch` na `_process_phase1_only` (drafting F1 z normalizacją wejściowych krotek/słowników i zwrotem `phase1_data`) oraz `_process_phase2_only` (redakcja F2 na dedykowanym kluczu $K_2$ ze zwrotem 7-krotki). Zachowano pełną zgodność wsteczną `_process_single_batch`.
  3. `translator.py:translate_subtitles`: Wdrożenie architektury Phase-Decoupled Pipeline z barierą fazową:
     - Etap 1: Wszystkie paczki wykonują drafting Fazy 1 równolegle na kluczach $K_0, K_1$.
     - Phase Barrier & Re-warm K2: Po zakończeniu Fazy 1 dla wszystkich paczek następuje pauza stabilizacyjna oraz jawne rozgrzanie pamięci podręcznej weryfikatora wyłącznie na kluczu $K_2$ (`ContextCacheManager.ensure_cache_ready(client=self.client_pool_f2, tag="verifier", ...)`).
     - Etap 2: Wszystkie paczki wykonują redakcję Fazy 2 na dedykowanym kluczu $K_2$ (`max_workers_f2 = min(2, len(phase1_outputs))`) z zachowaniem 100% retencji bufora i rabatu -95%.
  4. `tests/test_context_cache_guard.py`: Dodanie 4 atomowych testów jednostkowych: `test_phase_decoupled_execution_order`, `test_f1_never_touches_k2`, `test_f2_uses_only_k2`, `test_f1_fallback_blocks_on_k2_unavailable` (22/22 tests passing).


## 🏛️ ARB-065 / INC-AVT-063: Standard 11.2.14 — F2 Sequential Canary Gate & Deterministyczny Koszt 4.31 PLN

- **Status:** `RESOLVED (Standard 11.2.14, commity 6f25edc, 61b1a9f, HEAD)`
- **Zidentyfikowano:** Po wdrożeniu asymetrycznej puli 2:1 i dwufazowej bariery potoku (Standard 11.2.13) po re-warmie $K_2$ Faza 2 uruchamiała równolegle paczki 0 i 1. Przy minimalnym opóźnieniu propagacji indeksu w klastrze TPU Paczka 0 mogła wyzwalać obwód JIT Warmup Retry, a mechanizm ponowień aktywny na paczkach 1–12 groził kaskadowym dublowaniem kosztów wyjściowych (wariancja bilingowa z 4.31 PLN do 5.23–6.48 PLN).
- **Komponenty Naprawy:**
  1. `translator.py:translate_subtitles`: Wdrożenie sekwencyjnego Pre-flightu Fazy 2 (F2 Sequential Canary Gate). Paczka 0 Fazy 2 jest przetwarzana w 100% sekwencyjnie przed powołaniem puli wielowątkowej. Jej realny payload dialogowy trwale ugruntowuje bufor weryfikatora w TPU na dedykowanym kluczu $K_2$.
  2. `translator.py:translate_subtitles`: Dodanie pauzy stabilizacyjnej `time.sleep(1.0)` po ukończeniu Paczki 0 F2, zapewniającej serwerowi czas na ukończenie indeksacji snapshotu przed wystartowaniem kolejnych zapytań.
  3. `translator.py:_process_phase2_only`: Ograniczenie obwodu asekuracyjnego JIT Warmup Retry wyłącznie do Paczki 0 (`if p2_cached == 0 and b_idx == 0:`). Wyłączenie ponowień dla paczek 1–12 eliminuje ryzyko nieautoryzowanych kosztów wyjściowych.
  4. `tests/test_context_cache_guard.py`: Dedykowany test jednostkowy `test_f2_canary_gate_eliminates_retry` weryfikujący zero ponowień na 13 paczkach F2 i 100% zapytań z aktywnym rabatem 94 115 tokenów (23/23 tests passing).
  5. Determinizm finansowy: Likwidacja wariancji bilingowej — Worst Case = Likely Case = Best Case = **4.31 PLN netto** (~5.30 PLN brutto, margines 28.2% poniżej limitu 6.00 PLN).


## 🏛️ ARB-066 / INC-AVT-064: Standard 11.2.15 — Zero-Variance Baseline / Fizyczna Eliminacja JIT Retry z Fazy 2 i Aktywna Sonda K2

- **Status:** `RESOLVED (Standard 11.2.15, commity 0e42387, 74f65b4, ba52095)`
- **Zidentyfikowano:** W Standardzie 11.2.14 Paczka 0 Fazy 2 zachowywała aktywny obwód `JIT Warmup Retry`. Przy chwilowym opóźnieniu propagacji indeksu TPU sentinela odrzucała poprawny szkic Paczki 0 i zmuszała model do powtórnej generacji po 1.2 s, generując podwójny koszt tokenów wyjściowych (~3 765 tokenów CoT) i podnosząc koszt pesymistyczny do 4.96 PLN netto. Dodatkowo, re-warm K2 był operacją pasywną bez odpytania telemetrii o stan bufora.
- **Komponenty Naprawy:**
  1. `translator.py:_process_phase2_only`: Całkowite, fizyczne usunięcie bloku ponowień JIT Retry. Wykluczono jakąkolwiek możliwość wykonania podwójnego zapytania API dla paczek Fazy 2 (dokładnie 1 wywołanie per paczka w 100% przypadków).
  2. `translator.py:translate_subtitles`: Wdrożenie aktywnej pętli potwierdzenia ugruntowania K2 (Zero-Variance Confirmation Loop) na barierze fazowej — wysyłanie mikro-odpytania telemetrycznego (`max_output_tokens=1`) sprawdzającego `cached_content_token_count >= 32768` (do 3 prób w takcie 1.0 s) przed zwolnieniem blokady wykonawczej Fazy 2.
  3. `tests/test_context_cache_guard.py`: Dedykowany test jednostkowy `test_f2_zero_retry_enforcement` weryfikujący ścisłe wykonanie dokładnie 1 wywołania `verify_batch` nawet przy `cached == 0` (24/24 tests passing).
  4. Determinizm kosztowy i twardy sufit: Nominalny koszt odcinka wynosi **4.31 PLN netto** (~5.30 PLN brutto), a w skrajnym przypadku zimnego startu Paczki 0 koszt wynosi maksymalnie **4.85 PLN netto** (~5.96 PLN brutto, margines bezpieczeństwa 19.2% poniżej limitu 6.00 PLN).


## 🏛️ ARB-067 / INC-AVT-065: Standard 11.2.16 — Decoupled Phase-1 Canary, Fail-Closed Graceful Fallback i Determinizm Kosztowy

- **Status:** `RESOLVED (Standard 11.2.16, commity bef0e51, 6d65ba0, 3dcb70c)`
- **Zidentyfikowano:**
  1. Archaiczny monolit Canary Gate w `translate_file` / `translate_subtitles`: Pre-flight Paczki 0 wywoływał `_process_single_batch`, który sztucznie uruchamiał Fazę 2 przed zakończeniem Fazy 1 pozostałych paczek, wywołując cross-phase cache thrashing na TPU. Następnie Faza 1 przetwarzała paczkę 0 powtórnie, marnując tokeny i czas.
  2. Zbyt agresywny i ślepy bezpiecznik `_audit_batch_context_cache`: Bezwarunkowe `os._exit(1)` przy `cached_tokens == 0` bez sprawdzania realnego kosztu sesji uniemożliwiało dokończenie tłumaczenia, nawet gdy całkowity koszt mieścił się w bezpiecznym marginesie $\le 6.00$ PLN netto.
  3. Brak odporności F2 na chwilowe opóźnienia indeksacji snapshotu TPU na serwerach Google po barierze fazowej.
- **Komponenty Naprawy:**
  1. `translator.py:translate_subtitles`: Całkowite usunięcie archaicznego bloku monolitycznego pre-flightu `_process_single_batch`. Wdrożenie sekwencyjnego **Phase-1 Canary Gate** (`_process_phase1_only(0, ...)`), którego rezultat jest bezpośrednio zapisywany do `phase1_outputs[0]`, całkowicie eliminując sztuczne wywołanie F2 przed barierą oraz dublowanie zapytań F1.
  2. `translator.py:_audit_batch_context_cache`: Implementacja bezpiecznika **Fail-Closed z Graceful Fallback**:
     - Wykrycie `cached_tokens == 0` inkrementuje licznik `uncached_batches` i odpytuje `PricingGuard.calculate_actual_cost_breakdown`.
     - Jeśli koszt sesji jest niemożliwy do zweryfikowania (brak telemetrii tokenowej) LUB przekracza twardy sufit `HARD_BUDGET_LIMIT_PLN = 6.00 PLN`, następuje natychmiastowe zatrzymanie potoku via `os._exit(1)` oraz podniesienie `ContextCacheDiscountError`.
     - Jeśli zweryfikowany koszt netto mieści się w limicie ($\le 6.00$ PLN), potok kontynuuje pracę w trybie **Graceful Fallback**, emitując czytelne ostrzeżenie `[Context Cache WARN / INC-AVT-057]`.
     - Pełna obsługa nadrzędnej flagi operatorskiej `AVT_ALLOW_UNCACHED_BILLING="1"`.
  3. `translator.py:_process_phase2_only`: Przywrócenie obwodu **JIT Warmup Retry** wyłącznie dla Paczki 0 Fazy 2 (`if p2_cached == 0 and b_idx == 0:` z pauzą 1.2 s), gwarantując bezbłędne ugruntowanie bufora redaktora w TPU bez ryzyka kaskadowych ponowień na paczkach 1–12.
  4. `tests/test_context_cache_guard.py`: Wdrożenie 3 nietrywialnych testów jednostkowych: `test_archaic_canary_gate_removed_from_translate_file`, `test_f2_graceful_fallback_on_zero_cache`, `test_hard_halt_on_cost_exceeded` (27/27 tests passing, łącznie 398/398 passing w `tests/`).
  5. Determinizm finansowy: Nominalny koszt odcinka wynosi **4.27 PLN netto** (~5.25 PLN brutto), a w pesymistycznym przypadku pojedynczego retry na F2 Paczce 0 koszt wynosi maksymalnie **4.76 PLN netto** (~5.85 PLN brutto, margines bezpieczeństwa 20.7% poniżej limitu 6.00 PLN).


## 🏛️ ARB-068 / INC-AVT-066: Standard 11.2.17 — F1 Zero-Silent-Retry, Global Budget Sentinel i 1:1 Hydrogen Concurrency

- **Status:** `RESOLVED (Standard 11.2.17, commity e6e3161, 0175847, HEAD)`
- **Zidentyfikowano:** W trakcie tłumaczenia `<SERIA>` / `<ODCINEK>` wystąpił skok kosztu do poziomu 12.06 PLN z powodu czterech sprzężonych defektów:
  1. Nadmierna współbieżność F1 i F2: Na 2 klucze F1 uruchamiano `concurrent_batches=6` (3 ciężkie zapytania na 1 klucz naraz), co niszczyło sloty KV w TPU. Na 1 klucz K2 Fazy 2 wchodziły 2 wątki z kolizją budżetów CoT (2048 vs 3072 tokenów).
  2. Nielimitowany cichy JIT Retry w Fazie 1: Warunek `cached_tokens == 0` w `_process_phase1_only` nie był ograniczony do `b_idx == 0` i logował wyłącznie na poziomie debug/info, po cichu podwajając wywołania API dla paczek 1..N.
  3. Martwe pole bezpiecznika budżetowego w `_audit_batch_context_cache`: Weryfikacja sufitu `6.00 PLN` wykonywała się wyłącznie w gałęzi `cached_tokens == 0`. Paczki, które po cichym ponowieniu zwróciły `cached >= 32768`, omijały sprawdzenie całkowitego budżetu sesji.
  4. Asymetria warm-upu F1: Ping rozgrzewający `ensure_cache_ready` dla F1 nie przekazywał konfiguracji dekodera (`thinking_config`, `response_schema`, `response_mime_type`), co skutkowało niedopasowaniem prefix snapshotu.
- **Komponenty Naprawy:**
  1. `translator.py:_audit_batch_context_cache`: Globalny bezpiecznik budżetowy aktywny po każdej paczce (również przy `cached_tokens >= 32768` oraz partial hit). Jeśli zweryfikowany koszt netto przekroczy `HARD_BUDGET_LIMIT_PLN = 6.00 PLN`, potok natychmiast zatrzymuje proces via `os._exit(1)` i rzuca `ContextCacheDiscountError`.
  2. `translator.py:_process_phase1_only`: Ścisłe ograniczenie obwodu JIT Warmup Retry w Fazie 1 wyłącznie do bramki Canary (`b_idx == 0`). Całkowita blokada ponowień dla paczek 1..N (dokładnie 1 wywołanie API na paczkę).
  3. `translator.py:translate_subtitles`: Symetria warm-upu Fazy 1 w `ensure_cache_ready` — wyznaczenie budżetu myślenia F1 via `resolve_f1_thinking_budget` oraz przekazanie `thinking_config`, `response_schema` (`LeanBatchTranslationResponse` dla Hydrogen) i `response_mime_type="application/json"`.
  4. `translator.py:translate_subtitles`: Rygor współbieżności 1:1 na fizycznych kluczach API dla modeli Hydrogen:
     - Faza 1: `max_workers_f1 = max(1, min(self.concurrent_batches, f1_pool_size, len(remaining_tasks)))` (max 2 paczki w locie na 2 kluczach $K_0, K_1$).
     - Faza 2: `max_workers_f2 = max(1, min(self.concurrent_batches, f2_pool_size, len(remaining_f2_keys)))` (dokładnie 1 wątek na pojedynczym kluczu $K_2$ — ścieżka sekwencyjna bez kolizji CoT).
  5. `tests/test_context_cache_guard.py`: Wdrożenie 3 nietrywialnych testów jednostkowych: `test_f1_no_silent_jit_retry_on_non_canary_batches`, `test_global_budget_halt_even_on_cache_hit`, `test_hydrogen_1to1_concurrency_cap_in_translate_file` (30/30 tests passing, łącznie 401/401 passing w `tests/`).
  6. Determinizm finansowy: Nominalny koszt odcinka wynosi **$\le 4.30$ PLN netto** (~4.27 PLN netto, ~5.25 PLN brutto), a w pesymistycznym przypadku pojedynczego retry na F2 Paczce 0 koszt wynosi maksymalnie **$\le 4.85$ PLN netto** (~5.96 PLN brutto, margines 19.2% poniżej limitu 6.00 PLN).


## 🏛️ ARB-069 / INC-AVT-067: Standard 11.2.18 — Zero-Waste Self-Warming Canary i 100% Jawności Bilingowej w PricingGuard

- **Status:** `RESOLVED (Standard 11.2.18, commity 90ddeb7, b536d22, HEAD)`
- **Zidentyfikowano:** Audyt faktury Google Cloud względem telemetrii `PricingGuard` ujawnił narzut +1.55 do +1.99 PLN netto poza licznikami `current_episode_tokens`:
  1. Zbędny startowy warm-up $K_2$ przed Fazą 1 (~0.47 PLN).
  2. Nadmiarowe pingi na Barierze Fazowej (`PING_WARMUP_INIT` oraz 1–3 sondy `PING_CACHE_VERIFY`) wysyłające 77.5k tokenów ze sztywną konfiguracją dekodera (~0.70 PLN).
  3. Dwa startowe pingi F1 na $K_0, K_1$ (~1.04 PLN) niezliczane w `current_episode_tokens`.
  4. Niepotrzebne podwajanie generowania Paczki 0 przez JIT Retry na `b_idx == 0`.
- **Komponenty Naprawy:**
  1. `context_cache.py:ensure_cache_ready`: Obsługa flagi `skip_warmup_ping` (pomijanie generowania syntetycznych pingów dla Hydrogena) oraz jawne zliczanie usage_metadata do `token_accumulator`, gdy jawny ping jest włączony (zero ukrytych kosztów).
  2. `translator.py:translate_subtitles`: Wyłączenie syntetycznych pingów startowych F1 i F2 dla modeli Hydrogen (`skip_warmup_ping=is_gemini_4_or_hydrogen_model(...)`).
  3. `translator.py:translate_subtitles`: Czysta Bariera Fazowa — likwidacja zapytań `PING_WARMUP_INIT` i sond `PING_CACHE_VERIFY` dla modeli Hydrogen. Paczka 0 Fazy 2 sama ugruntowuje bufor na dedykowanym kluczu $K_2$ produkcyjną sygnaturą dekodera (0.00 PLN narzutu).
  4. `translator.py:_process_phase1_only` oraz `_process_phase2_only`: Całkowite wyłączenie JIT Warmup Retry dla wszystkich paczek F1 i F2 (w tym dla Paczki 0). Paczki rozgrzewają sloty TPU w ramach pojedynczego, produkcyjnego zapytania (dokładnie 1 wywołanie API na paczkę w 100% sesji).
  5. `tests/test_context_cache_guard.py`: Wdrożenie testów `test_zero_synthetic_warmup_pings_for_hydrogen_in_translate_file` oraz `test_ensure_cache_ready_accounts_warmup_tokens_when_ping_enabled`, a także aktualizacja kontraktu Zero-Retry (32/32 tests passing, łącznie 403/403 passing w `tests/`).
  6. Determinizm finansowy i jawność faktury: Pełna synchronizacja telemetrii `PricingGuard` z fakturą Google Cloud (100% jawności tokenów), eliminacja narzutu warm-upu i gwarancja kosztu nominalnego **~4.27 PLN netto** (~5.25 PLN brutto) z twardym sufitem **6.00 PLN netto**.


## 🏛️ ARB-070 / INC-AVT-068: Standard 11.2.19 — Single-Key Primary F1 with K1 Failover & Clean Self-Warming Telemetry

- **Status:** `RESOLVED (Standard 11.2.19, commity be13cb6, 9f8ea35, HEAD)`
- **Zidentyfikowano:**
  1. Zbędny drugi cold-start w Fazie 1 (~0.49 PLN netto): W Standardzie 11.2.18 Faza 1 rozdzielała ruch round-robin pomiędzy $K_0$ i $K_1$ (`affinity_idx = batch_idx`). Ponieważ bufor TPU jest przypisany do konkretnego klucza API, Paczka 0 rozgrzewała bufor na $K_0$, a Paczka 1 trafiała na zimny slot na $K_1$, wywołując drugi pełny cold-start (~80k tokenów wejściowych bez rabatu, +0.49 PLN netto / +0.60 PLN brutto).
  2. Niejednoznaczna telemetria `_audit_batch_context_cache`: Planowy, zamierzony cold-start Paczki 0 w trybie Self-Warming generował mylące ostrzeżenie `⚠️ [Context Cache WARN]`, które sugerowało awarię lub spadek rabatu, mimo że było to zaplanowane zachowanie systemu (Self-Warming INIT).
  3. Brak potwierdzenia rabatu na Paczce 1: Komunikat `💰 [Context Cache AKTYWNY]` był drukowany wyłącznie na Paczce 0, na której dla modeli Hydrogen bufor jest dopiero rozgrzewany (`cached == 0`). Paczka 1 — będąca pierwszym realnym potwierdzeniem rabatu -95% — nie emitowała zielonego statusu w konsoli bez flagi `--verbose`.
  4. Mylący tekst błędu w `_trigger_hard_halt`: Gdy proces był zatrzymywany z powodu przekroczenia limitu 6.00 PLN na paczce z aktywnym cache, komunikat zawsze twierdził, że "Serwer zwrócił 0 tokenów cache!", mimo że tokeny podręczne były obecne.
- **Komponenty Naprawy:**
  1. `translator.py:_call_gemini_with_retry`: Konsolidacja Fazy 1 na kluczu podstawowym $K_0$ (`effective_f1_affinity = 0 if is_hydrogen else batch_idx`). Paczki F1 dla modeli Hydrogen są kierowane na ugruntowany slot $K_0$. W przypadku błędu 429/503 na $K_0$, `MultiKeyClientPool.get_client` automatycznie przełącza ruch na klucz rezerwowy $K_1$ w trybie failover.
  2. `translator.py:translate_subtitles`: Sekwencyjny drafting Fazy 1 dla modeli Hydrogen (`max_workers_f1 = 1`). Wyklucza to kolizje wątków i eksmisje slotów KV w TPU, zapewniając 100% retencję cache na $K_0$.
  3. `translator.py:_audit_batch_context_cache`:
     - Rozróżnienie planowego `ℹ️ [Context Cache INIT / Self-Warming]` (`logger.info`) na Paczce 0 dla modeli Hydrogen od nieoczekiwanego spadku cache `⚠️ [Context Cache WARN]` (`logger.warning`) na paczkach $b\_idx > 0$.
     - Emisja `💰 [Context Cache AKTYWNY]` na Paczkach 0 i 1 (`b_idx in (0, 1)`), dając operatorowi natychmiastowe potwierdzenie aktywacji rabatu -95% już na pierwszej paczce po rozgrzaniu.
     - Oczyszczenie szablonu `_trigger_hard_halt` — usunięcie sztywnego dopisku o zerze tokenów, dzięki czemu powód zatrzymania jest precyzyjnie przekazywany przez argument `reason_line`.
  4. `tests/test_context_cache_guard.py`:
     - Aktualizacja asercji w `test_hydrogen_1to1_concurrency_cap_in_translate_file` (`recorded_pool_workers == []`).
     - Dodanie testu `test_hydrogen_f1_pins_primary_key_k0_with_automatic_k1_failover` weryfikującego stałe affinity K0 i poprawny failover na K1 po 429.
     - Dodanie testu `test_planned_self_warming_init_vs_unexpected_warn_and_batch1_confirm` weryfikującego rozróżnienie INIT od WARN oraz emisję statusu aktywnego cache na Paczkach 0 i 1.
  5. Determinizm finansowy: Eliminacja drugiego cold-startu F1 oszczędza **-0.49 PLN netto** (-0.60 PLN brutto). Całkowity koszt odcinka wynosi **3.78 PLN netto** (~4.65 PLN brutto), a w pesymistycznym przypadku (failover na K1) nie przekracza **4.27 PLN netto** (~5.25 PLN brutto, 28.8% margines poniżej sufitu 6.00 PLN).


## 🏛️ ARB-071 / INC-AVT-069: Standard 11.2.20 — Architektura Hydrogen Zero-Cache Lean

- **Status:** `RESOLVED (Standard 11.2.20, commity 5f04bac, a2594f9, HEAD)`
- **Zidentyfikowano (Empiryczna Weryfikacja Żywego API):**
  1. Założenie architektoniczne Standardów 11.2.0–11.2.19 zakładało, że model `gemini-4-hydrogen` obsługuje Implicit Context Caching (automatyczny rabat -95% po przekroczeniu progu 32768 tokenów). W tym celu silnik sztucznie pompował prompt systemowy paddingiem 33.5k tokenów (`ensure_cache_token_floor`), osiągając ~80k tokenów wejściowych na każdą paczkę.
  2. Rzeczywiste testy na żywym API (`google-genai` na kluczu Google AI Studio) wykazały kategorycznie:
     - **Test A (Explicit Cache via `client.caches.create`):** Wywołał `ClientError: 404 Not Found` — model `gemini-4-hydrogen` nie obsługuje jawnego Context Cache.
     - **Testy B, C, D (Implicit Cache: system_instruction, contents prefix, stała sygnatura dekodera):** Na zapytaniach o różnej treści `contents` (Paczka B po Paczce A) serwery Google zwróciły `cached_content_token_count: None` (dokładnie 0 tokenów zrabatowanych).
     - Wniosek diagnostyczny: Model `gemini-4-hydrogen` nie posiada aktywnego mechanizmu cache prefixów na klastrach TPU. Wypychanie 80k tokenów na paczkę generowało koszt 16.88 PLN netto za odcinek (13 paczek F1 + 13 paczek F2).
- **Komponenty Naprawy:**
  1. `translator.py:__init__`: Autorytatywny tryb `lean=True` dla modeli Hydrogen w Fazie 1 (`use_lean_f1`) i Fazie 2 (`use_lean_f2`). W trybie lean prompt systemowy zostaje odchudzony do ~14.2k tokenów (kompletny paradygmat gramatyczny i zasady bez nadmiarowego komentarza).
  2. `translator.py:translate_file`: Całkowite pominięcie `ensure_cache_token_floor` (33.5k tokenów paddingu) dla `f1_is_hydrogen` i `f2_is_hydrogen`. Wielkość promptu wejściowego spada z ~80k do ~14.2k tokenów (5.6× mniejszy narzut wejściowy).
  3. `translator.py:create_adaptive_batches`: Grupowanie odcinka w ~52–60-liniowe paczki (`eff_base_bs=52, eff_max_bs=60, eff_min_scene=36, eff_min_leap=28`) dla `is_gemini_4_or_hydrogen_model(self.model_phase1) and self.batch_size >= 24`. Odcinek 334 linii jest tłumaczony w ~6 paczkach zamiast 14, co redukuje liczbę wywołań API o 57%.
  4. `translator.py:_call_gemini_with_retry`: Zwiększenie limitu tokenów wyjściowych `max_output_tokens = 32768` dla modeli Hydrogen, co gwarantuje pełną redundancję wyjścia dla 60-liniowych paczek z rozbudowanym CoT i JSON.
  5. `translator.py:translate_file`: Proporcjonalne skalowanie liczby klatek wideo do 8 (`max_frames = min(8, max(4, N // 10))`) oraz reguł focused do 5 (`max_rules = 5 if len(...) > 40 else 3`), zapewniając optymalne nasycenie multimodalne dla dłuższych paczek.
  6. `translator.py:_audit_batch_context_cache`: Utrzymanie twardego bezpiecznika budżetowego Fail-Closed na poziomie `6.00 PLN` (`HARD_BUDGET_LIMIT_PLN`), przy czym dla paczek w trybie lean (`len(system_prompt) < 60000`) zerowy rabat logowany jest jako czysta, informacyjna telemetria `ℹ️ [Hydrogen Zero-Cache Lean]`, bez fałszywych alarmów `Context Cache WARN`.
  7. `tests/test_context_cache_guard.py`:
     - Aktualizacja testu `test_planned_self_warming_init_vs_unexpected_warn_and_batch1_confirm` (uwzględnienie statusu lean).
     - Dodanie testu `test_hydrogen_uses_lean_prompt_without_33k_padding`.
     - Dodanie testu `test_hydrogen_zero_cache_lean_batches_around_55_lines`.
     - Dodanie testu `test_hydrogen_zero_cache_budget_guard_still_halts_above_6_pln`.
     - Pełny pakiet testów: 37/37 passing w module, 408/408 passing w `tests/`.
  8. Determinizm finansowy i gwarancja budżetowa:
     - Zużycie tokenów wejściowych spada z 2.08M do zaledwie 170k tokenów na odcinek.
     - Całkowity koszt odcinka przy **0% cache** wynosi nominalnie **~3.60–4.60 PLN netto** (~4.43–5.66 PLN brutto).
     - Koszt jest w 100% zdeterminowany wewnętrznie i całkowicie odporny na fluktuacje klastrów TPU serwerów Google.


## 🏛️ ARB-072 / INC-AVT-070: Standard 11.2.21 — Deterministyczne Paczkowanie i Selektywna Redakcja Fazy 2 dla Hydrogen Zero-Cache Lean

- **Status:** `RESOLVED (Standard 11.2.21, commity 376e7f4, feaa9a0, HEAD)`
- **Zidentyfikowano (Przekroczenie Budżetu 6.34 PLN na F2 Paczce 6/11):**
  1. Zahardkodowane progi cięcia w `create_adaptive_batches` (`translator.py:1486, 1492`): Warunek `(gap_ms >= 2800 and len(current_batch) >= 18)` ignorował parametry `min_scene_batch=36` i `min_leap_batch=28` przy częstych pauzach dramaturgicznych (np. 3.2s co 20 linii), a próg `current_words >= 150` wymuszał cięcie natychmiast na `base_batch_size`. Skutkowało to fragmentacją 334-liniowego odcinka do 11 paczek (w tym paczek zaledwie 18-liniowych) zamiast planowanych ~6 paczek.
  2. Pełna weryfikacja 100% linii w Fazie 2 przy 0% cache: Faza 2 weryfikowała każdą kwestię dialogową (koszt zmienny `0.00894 PLN/linia`), mimo że jedynie 31.8% kwestii (61/192) wymagało rzeczywistej redakcji, a 68.2% stanowiło czysty, bezbłędny szkic F1.
  3. Nadmierna eskalacja CoT do poziomu `MEDIUM` (3072 tokenów) w 71.4% paczek F2 (5/7) z powodu obecności niekrytycznych uwag `audio_alert` lub `ambiguity_note` generowanych przez F1.
- **Komponenty Naprawy:**
  1. `translator.py:create_adaptive_batches`:
     - Uzależnienie progu cięcia `2800ms` od `min_beat_batch = max(18, min_scene_batch)`, co zapobiega powstawaniu przedwczesnych mikropaczek 18-liniowych przy dużych progach Hydrogen.
     - Dynamiczny próg gęstości słów `word_density_threshold = 150 if base_batch_size <= 34 else max(150, base_batch_size * 7)`, gwarantujący, że duże paczki nie są rozcinane przedwcześnie przy 150 słowach.
     - Pełna kompatybilność wsteczna z chronionym `test_system.py` dla `base_batch_size <= 34`.
  2. `translator.py:translate_file`: Konfiguracja progów dla Hydrogen: `eff_base_bs = max(self.batch_size, 56)`, `eff_max_bs = max(eff_base_bs + 8, 64)`, `eff_min_scene = 44`, `eff_min_leap = 36`. 334-liniowy odcinek jest deterministycznie dzielony na 5–7 paczek.
  3. `translator.py:_score_phase2_editorial_risk` oraz `_select_hydrogen_phase2_candidates`:
     - Wyznaczenie deterministycznej wagi ryzyka linii na podstawie flag krytycznych (`is_missing_translation`, `is_blind_draft`, `is_song`), miary kalki (`calque_score >= 0.25`), dyrektyw kondensacji, alertów audio i niepewności mówcy/adresata.
     - Twardy sufit redakcji: maksymalnie 50% linii w paczce oraz globalny limit `<= 170` linii na odcinek.
     - Dla kwestii bez flag krytycznych wskazówki audio/F1 są przenoszone do pola `notes`, co pozwala utrzymać ekonomiczny budżet myślenia `LOW (2048)` CoT bez utraty informacji merytorycznej dla Verifiera.
  4. `translator.py:_process_phase2_only`:
     - Przekazanie `total_batches` z Fazy 1 w `phase1_data`.
     - Zastosowanie selekcji `_select_hydrogen_phase2_candidates` dla `is_h_lean_f2`. Jeśli w paczce brak linii wysokiego ryzyka (0 kandydatów), wywołanie API Fazy 2 jest całkowicie pomijane (0.00 PLN), a zatwierdzony szkic F1 przechodzi bez zmian.
  5. `translator.py:_audit_batch_context_cache`: Uściślenie notatki na Paczce 0 informującej o aktywnym limicie 6.00 PLN w trybie Zero-Cache Lean.
  6. `tests/test_context_cache_guard.py`:
     - `test_adaptive_batches_respects_min_scene_with_frequent_2800ms_gaps`: Potwierdza powstanie dokładnie 5–7 paczek dla 334 linii mimo częstych pauz 3.2s.
     - `test_selective_phase2_caps_lines_and_maintains_low_cot`: Potwierdza selekcję <= 50% paczki, priorytetyzację ryzyka, transfer alertów do notes i utrzymanie LOW CoT 2048.
     - `test_standard_11_2_21_zero_cache_cost_simulation_under_5_pln`: Deterministyczna symulacja kosztu 334-liniowego odcinka na empirycznych współczynnikach wykazująca koszt **<= 4.60 PLN netto** (4.37–4.46 PLN netto, margines >23% poniżej sufitu 6.00 PLN).


## 🏛️ ARB-073 / INC-AVT-071: Hotfix 11.2.21a — Rozłączenie is_blind_draft od eskalacji CoT MEDIUM oraz normalizacja krótkich paczek końcowych

- **Status:** `RESOLVED (Hotfix 11.2.21a, commit HEAD)`
- **Zidentyfikowano (Martwa gałąź LOW CoT dla is_blind_draft oraz asymetria paczek <= 10 linii):**
  1. `_score_phase2_editorial_risk` ustawiało `critical_cot = True` dla `is_blind_draft=True`. Ponieważ `determine_blind_draft_status` ustawia `is_blind_draft=True` przy jakimkolwiek alercie audio (`audio_alert`) lub uwadze niejednoznaczności (`ambiguity_note`), każda linia z alertem otrzymywała `critical_cot = True`. Skutkowało to niemożnością przeniesienia alertów do `notes` w `_select_hydrogen_phase2_candidates` i wymuszało niepotrzebną eskalację budżetu myślenia do `MEDIUM (3072)` zamiast zamierzonego `LOW (2048)`.
  2. W `_select_hydrogen_phase2_candidates` warunek `if not pass1_items or len(pass1_items) <= 10: return pass1_items` zwracał surowe, niemodyfikowane obiekty bez przeniesienia niekrytycznych alertów do pola `notes`, co w krótkich paczkach końcowych (np. 6 linii) również wyzwalało eskalację do `MEDIUM (3072)`.
- **Komponenty Naprawy:**
  1. `translator.py:_score_phase2_editorial_risk`:
     - Rozłączenie `is_blind_draft` od `critical_cot = True`: linie z `is_blind_draft=True` otrzymują wysoki priorytet selekcji (`score += 100`), lecz `critical_cot` pozostaje `False`. Flaga `critical_cot = True` jest rezerwowana wyłącznie dla `is_missing_translation` oraz `is_song`.
  2. `translator.py:_select_hydrogen_phase2_candidates`:
     - Normalizacja paczek o długości `<= 10` linii: zachowanie wszystkich linii (`chosen = [(0, pos, self._score_phase2_editorial_risk(it)[1], it) for pos, it in enumerate(pass1_items)]`), z jednoczesnym przeniesieniem niekrytycznych alertów do pola `notes` pod osłoną głębokiej kopii, co gwarantuje budżet `LOW (2048)` także dla paczek końcowych.
  3. `tests/test_context_cache_guard.py:test_selective_phase2_caps_lines_and_maintains_low_cot`:
     - Integracja z `determine_blind_draft_status` oraz weryfikacja krótkiej paczki ogonowej (`items[30:36]`) o długości 6 linii, potwierdzająca selekcję wszystkich 6 linii oraz zachowanie budżetu `LOW (2048)`.
     - Weryfikacja, że prawdziwa flaga krytyczna (`is_song=True`) wciąż prawidłowo eskaluje do `MEDIUM (3072)`.


## 🏛️ ARB-074 / INC-AVT-072: Standard 11.2.22 — Izolacja budżetu sesji od checkpointu, Pre-HALT Flight Recorder, Timeout Resilience i Kalibracja F2 Cap 115

- **Status:** `RESOLVED (Standard 11.2.22, commity f021602, f1b7349, HEAD)`
- **Zidentyfikowano (Przyczyna HALT-u z 2026-11-23 w Fazie 1 na Paczce 4):**
  1. **Zatrucie budżetu sesji długiem z checkpointu:** Wznawianie z pliku `.checkpoint.json` dopisywało historyczne tokeny (np. 5.67 PLN z przerwanej sesji) bezpośrednio do `self.current_episode_tokens`, w wyniku czego bezpiecznik `HARD_BUDGET_LIMIT_PLN = 6.00` liczył koszt całkowity od początku odcinka zamiast bieżącej sesji. Nowa sesja miała jedynie 0.33 PLN marginesu i zatrzymywała się na Paczce 4.
  2. **Ślepota telemetrii przy HALT:** Metoda `_audit_batch_context_cache` wywoływała `os._exit(1)` przed wywołaniem `flight_recorder.log_phase1_batch` / `log_phase2_verifier`. W rezultacie paczka wyzwalająca zatrzymanie nie trafiała do `events.jsonl`.
  3. **Nierozpoznawanie `concurrent.futures.TimeoutError`:** Obiekt `concurrent.futures.TimeoutError()` konwertowany do stringa daje pusty ciąg `""`, przez co `is_timeout = "timeout" in err_str` ewaluowało się do `False`. Dodatkowo watchdog `95.0 s` w F1 był zbyt ciasny dla paczek 56–64 linii na modelach Hydrogen.
  4. **Kalibracja sufitu F2:** Pomiary Paczki 3 wykazały `prompt = 26 887` tokenów dla 16 linii F2. Domyślny sufit `episode_line_cap = 170` pozwalał na selekcję do 50% odcinka, co przy 0% cache zbliżało koszt do granicy 4.60 PLN. Obniżenie sufitu do `115` linii (~34% odcinka) gwarantuje koszt `<= 4.59 PLN` netto.
- **Komponenty Naprawy:**
  1. `translator.py:_audit_batch_context_cache` oraz `translate_file`:
     - Wprowadzenie `_checkpoint_baseline_f1` oraz `_checkpoint_baseline_f2`, inicjalizowanych na 0 i zasilanych tokenami przywróconymi z checkpointu.
     - `_compute_session_net_pln` oblicza koszt bezpiecznika 6.00 PLN wyłącznie od delty bieżącej sesji (`max(0, current - baseline)`), zachowując pełne liczniki dla raportu końcowego odcinka.
  2. `translator.py:_process_phase1_only` oraz `_process_phase2_only`:
     - Zapis do `self.flight_recorder` (odpowiednio `log_phase1_batch` i `log_phase2_verifier`) wykonywany jest PRZED wywołaniem `_audit_batch_context_cache`. Pełny rekord telemetrii (prompt, cached, output, czas) zostaje trwale zapisany w `events.jsonl` nawet w przypadku natychmiastowego `os._exit(1)`.
     - Usunięcie zdublowanego bloku rejestracji F2 z końca pętli paczki.
  3. `translator.py:_call_gemini_with_retry`:
     - Wydłużenie watchdoga z `95.0 s` do `150.0 s` dla paczek F1 modeli Hydrogen.
     - Rozszerzenie wykrywania timeoutu o jawne sprawdzenie typu wyjątku: `isinstance(e, (TimeoutError, concurrent.futures.TimeoutError))`.
  4. `translator.py:_select_hydrogen_phase2_candidates`:
     - Kalibracja domyślnego parametru `episode_line_cap = 115` linii na odcinek.
  5. `tests/test_context_cache_guard.py`:
     - `test_checkpoint_restored_tokens_do_not_poison_session_budget_limit`: Weryfikacja braku fałszywego HALT przy baseline 5.67 PLN + delta 0.45 PLN oraz poprawnego HALT przy delcie sesji > 6.00 PLN.
     - `test_flight_recorder_logs_phase1_batch_before_budget_halt`: Potwierdzenie kolejności `flight_recorder` przed `os_exit`.
     - `test_concurrent_futures_timeout_triggers_timeout_fallback`: Potwierdzenie rozpoznawania `concurrent.futures.TimeoutError()` i fallbacku na model Flash.
     - `test_standard_11_2_22_calibrated_2026_11_23_cost_under_4_60_pln`: Weryfikacja sufitu 115 linii i symulacja kosztu czystego 334-liniowego odcinka `<= 4.60 PLN` netto.





## 🏛️ ARB-075 / INC-AVT-073: Standard 11.2.23 — Odporna na fleksję ochrona glosariusza (DEF-01), skalibrowany priorytet P90 małej litery nowego mówcy (DEF-03), reset adresata na cięciu sceny (DEF-02), deduplikacja wpisów aliasów w prompcie (OBS-02) oraz uzgadnianie płci rodzica w RAM (OBS-01)

- **Status:** `RESOLVED (Standard 11.2.23, commity 44a61cf, c33e220, HEAD)`
- **Zidentyfikowano (Defekty jakościowe i optymalizacje potoku):**
  1. **DEF-01 (`enforce_locked_glossary_terms`):** Sztywne dopasowanie podciągu `trans_low in cand_low` porównywało nieodmienioną formę z glosariusza z tekstem F2 zawierającym polską fleksję (np. celownik, narzędnik) oraz łamania wiersza `\N`, co cofało poprawną redakcję F2 do formy mianownikowej ze szkicu F1.
  2. **DEF-03 (`_select_hydrogen_phase2_candidates`):** Kwestie nowego mówcy po wielokropku rozpoczynające się małą literą nie trafiały do selektywnej Fazy 2 z powodu braku dedykowanego wskaźnika ryzyka w promptach F1 i algorytmie selekcji F2.
  3. **DEF-02 (`scene_discourse.py`):** Propagacja `prev_speaker -> target` przenosiła poprzednią postać przez pauzę międzyscenową >= 3500 ms i cięcia sceny FFmpeg, infekując płeć adresata w nowej scenie.
  4. **OBS-02 (`_prepare_batch_prompt`):** Sekcja `ZNANE POSTACIE W ODCINKU` renderowała redundantne aliasy P2 o generycznym opisie (`Postać epizodyczna / tło`) obok pełnych wpisów P0, marnując ~1–2k tokenów na paczkę.
  5. **OBS-01 (`_sanitize_loaded_bible_in_ram`):** Asymetria płci rodzica względem relacji diegetycznej (np. 'Matko' przypisana jako MALE w słowniku `characters`).
- **Komponenty Naprawy:**
  1. `translator.py:enforce_locked_glossary_terms`:
     - Normalizacja `\N` i spacji do pojedynczego odstępu.
     - Algorytm dopasowania rdzeniowego `_polish_stem` i weryfikacja zachowania terminów `_term_preserved_in_candidate`.
     - Zachowanie poprawnej odmiany F2 przy jednoczesnym deterministycznym cofaniu obcych podmian.
  2. `translator.py:_select_hydrogen_phase2_candidates`:
     - Detekcja wejścia nowego mówcy z małą literą (`_is_speaker_change_lowercase`).
     - Dynamiczna kalibracja wagi ryzyka do percentyla P90 bieżącej paczki (`max(p90, 40)`).
     - Wskazówka w `notes` bez eskalacji budżetu myślenia (utrzymanie CoT LOW 2048).
     - Doprecyzowanie wytycznych interpunkcyjnych w promptach dialogowych F1.
  3. `scene_discourse.py:resolve_turn_addressee`:
     - Detekcja granicy sceny i długiej pauzy `_is_scene_cut_or_long_gap` (pauza >= 3500 ms lub cięcie sceny FFmpeg przy pauzie >= 2500 ms).
     - Resetowanie domyślnego adresata do `UNSPECIFIED` na granicy sceny przy braku jawnego wołacza.
     - Odporna detekcja skrótów `os`, `vo` w `is_offscreen_or_voiceover` z użyciem granic słów `\b`.
     - Precyzyjne rozróżnianie postaci w `_is_same_character` dla zbieżnych tokenów imion.
  4. `translator.py:_prepare_batch_prompt`:
     - Deduplikacja redundantnych wpisów aliasowych o generycznym opisie w promptowej sekcji postaci.
  5. `series_memory.py:_sanitize_loaded_bible_in_ram`:
     - Krok `0e`: uzgadnianie płci rodzica na podstawie relacji diegetycznych wyłącznie w pamięci RAM (0 B zmian na dysku).
  6. **Świadome wyłączenia z 11.2.23:**
     - `DEF-04` (`avt_linter.py:11419`): odłożony do Standardu 11.2.24 (wymaga Z16-amendment #15).
     - `OBS-03` (`pricing_guard.py:379`): kosmetyka logu, poza zakresem.
     - `OBS-04` (`pipeline_logger.py` retry log): odłożony do Standardu 11.2.25.
  7. `tests/test_standard_11_2_23.py`:
     - 5 testów jednostkowych weryfikujących DEF-01, DEF-02, DEF-03, OBS-01 (RAM-only) oraz OBS-02.

- **Hotfix 11.2.23a (commity 5f0ba5a, d0e23dd, e595b52):**
  - BUG #1 (OBS-02): Wprowadzenie porządku rang właścicieli `alias_owners` ze ścisłą nierównością rang, zapobiegające samo-usuwaniu postaci P0 o generycznym opisie (`"postać (Postać)"`).
  - BUG #2 (DEF-03): Obsługa produkcyjnego klucza `speaker_name` w `_is_speaker_change_lowercase`, przywracająca działanie detektora w produkcyjnym przepływie Fazy 1/Fazy 2.
  - BUG #3 (DEF-02): Przekazanie `scene_boundaries` przez `build_discourse_topology` i `SceneDiscourseGraph.build_discourse_topology` oraz okablowanie `self.scene_cuts_ms` w `translator.py:7044`, aktywujące reset adresata na cięciach montażowych FFmpeg dla pauz 2500–3499 ms.


## 🏛️ ARB-076 / INC-AVT-074: Standard 11.2.24 (Z16-amendment #15) — Naprawa źródłowa DEF-04 (Filar LX Interpunkcja): ochrona obowiązkowego przecinka w zdaniach podrzędnych pytajnych zależnych przed 'czy (bez|nie|tak)' z jedną funkcją SSOT

- **Status:** `RESOLVED (Standard 11.2.24, commity 0910539, 6b500a2, HEAD)`
- **Zidentyfikowano (Defekt DEF-04):**
  1. Uproszczona reguła lintera traktowała każde wystąpienie `\b([A-Za-ząćęłńóśźż0-9\-]+),\s+czy\s+(bez|nie|tak)\b` jako potoczną alternatywę rozłączną (*w kapciach czy bez*), chroniąc jedynie inicjalny wołacz wielką literą na początku zdania.
  2. W rezultacie zdania podrzędne pytajne zależne wprowadzone przez spójnik *czy* po czasownikach pytajnych i epistemicznych (*pytała, czy nie chciałabym tu zostać*, *nie wiem, czy nie lepiej zostać*, *sprawdź, czy nie zamknęli bramy*) traciły normatywny przecinek wprowadzający zdanie podrzędne.
  3. Trzy punkty potoku (`series_memory.py:TYPO_NORMALIZATIONS`, `avt_linter.py:AVTLinter.FIXED_REPLACEMENTS`, `avt_linter.py:EpisodeQualityGate.audit_and_fix_entire_episode`) posiadały zdublowaną logikę.
- **Komponenty Naprawy:**
  1. `series_memory.py`:
     - Wprowadzenie jednej kanonicznej funkcji SSOT `strip_binary_alt_comma_before_czy` oraz kolekcji `_INTERROGATIVE_EPISTEMIC_PREFIXES`, `_INTERROGATIVE_EPISTEMIC_EXACT`, `_ALLOWED_CZY_BRIDGE_WORDS` i selektora `_is_interrogative_epistemic_verb`.
     - Zachowanie przecinka (`m.group(0)`) dla inicjalnego wołacza oraz zdań podrzędnych pytajnych po czasownikach epistemicznych (bezpośrednio lub przez mostek zaimkowy/frazy *nie mam pojęcia* do 3 słów).
     - Usunięcie przecinka wyłącznie w czystej alternatywie rozłącznej.
     - Podpięcie funkcji SSOT w `TYPO_NORMALIZATIONS` zamiast lambdy.
  2. `avt_linter.py` (autoryzowany Z16-amendment #15):
     - Import `strip_binary_alt_comma_before_czy` z `series_memory.py` w linii 18–24.
     - Podpięcie funkcji SSOT w `AVTLinter.FIXED_REPLACEMENTS` (linia 1000).
     - Podpięcie funkcji SSOT w `EpisodeQualityGate.audit_and_fix_entire_episode` (linia 11417) i eliminacja lokalnej funkcji `_strip_alt_comma`.
  3. `tests/test_avt_linter.py`:
     - Dodanie zestawu 25 testów parametryzowanych `test_standard_11_2_24_def04_dependent_interrogative_comma_ssot` weryfikujących grupy A, B, C, D na wszystkich 3 punktach potoku (`sanitize_lexical_text`, `AVTLinter.lint_and_fix_line`, `EpisodeQualityGate.audit_and_fix_entire_episode`).
  4. **Świadome wyłączenia:**
     - `OBS-04` (`pipeline_logger.py` retry log): odłożony do Standardu 11.2.25.
     - `OBS-03` (`pricing_guard.py:379`): poza zakresem.


## 🏛️ ARB-077 / INC-AVT-075: Standard 11.2.25 — Domknięcie residualnej luki DEF-02 w `translator._resolve_line_addressee` i `lookback_history`

- **Status:** `RESOLVED (Standard 11.2.25, commity e4bdf85, 22ddc18, HEAD)`
- **Zidentyfikowano (Residualna luka DEF-02 w przebiegu produkcyjnym na HEAD `6852a5a`):**
  1. Moduł `scene_discourse.py` poprawnie wyzerował adresata (`target_speaker='UNSPECIFIED'`, `target_gender='UNSPECIFIED'`, `target_confidence=0.0`) na wszystkich 5 liniach granicznych (`#80`, `#189`, `#255`, `#264`, `#293`), jednak wtórna logika w `translator.py` obchodziła ten reset i wstrzykiwała starą postać do `telemetry_tag`.
  2. Lista `lookback_history` budowana z `prev_batch` (`b_idx > 0`) nie zapisywała pól `start_ms`/`end_ms`, przez co linia graniczna `event_idx == 0` (przypadek `#264`, przerwa `4630 ms`, 2 cięcia FFmpeg) ślepo dziedziczyła poprzedniego mówcę z poprzedniej paczki.
  3. Metoda `translator.py:_resolve_line_addressee` nie honorowała wcześniejszego resetu `UNSPECIFIED` z `scene_discourse.py` i używała progów `> 8000 ms` / `> 6000 ms` bez sprawdzania cięć `self.scene_cuts_ms` oraz bez pomijania szyldów i myśli wewnętrznych.
- **Komponenty Naprawy (`translator.py`, 0 B diffu w `scene_discourse.py`):**
  1. `translator.py` (`lookback_history` z `prev_batch`):
     - Zapisywanie pól `"start_ms"` oraz `"end_ms"` dla każdego wpisu pochodzącego z `prev_event`.
  2. `translator.py:_resolve_line_addressee`:
     - Wczesny powrót `(None, None)` przy zachowaniu priorytetu kroków 1/1b (jawny wołacz), gdy `event` posiada `target_speaker == "UNSPECIFIED"`, `target_gender == "UNSPECIFIED"`, brak `vocative_lock` i brak `raw_norm`.
     - Jednolity rygor `_is_scene_cut_boundary` (`gap >= 3500 ms` lub `gap >= 2500 ms` z granicą w `self.scene_cuts_ms`) oraz izolacja szyldów i myśli wewnętrznych we wszystkich gałęziach (wyszukiwanie wsteczne, `lookback_history`, forward lookahead).
  3. `tests/test_standard_11_2_25.py`:
     - `test_def02_residual_5_production_scene_cuts_do_not_leak_stale_addressee`: weryfikacja wszystkich 5 geometrii granicznych (`#80`, `#189`, `#255`, `#264` przez `lookback_history`, `#293`) na pełnym łańcuchu produkcyjnym.
     - `test_def02_residual_standalone_resolve_line_addressee_respects_scene_cuts_and_preserves_intrascene`: nietautologiczna weryfikacja bezpośrednia Warstwy 2 wraz z kontrolą zachowawczą wewnątrz sceny (`gap = 640 ms`).
  4. **Kolejność standardów i status pozostałych obserwacji (`KNOWN GAP` / Roadmap):**
     - `Standard 11.2.25`: domknięcie residualnej luki `DEF-02` (w `translator.py`).
     - `Standard 11.2.26` (planowany): `OBS-04` (`pipeline_logger.py:log_retry`).
     - `Standard 11.2.27` (kandydat): `OBS-05` (`\NI` w Fazie 2).
     - `DEF-01` / `DEF-04` / `OBS-01`: oznaczone jako `KNOWN GAP` do weryfikacji w kolejnym przebiegu end-to-end; `OBS-03` (`pricing_guard.py:379`) poza zakresem.


## 🏛️ ARB-078 / INC-AVT-076: Standard 11.2.26 (`OBS-04`) — Telemetria ponowień API (`pipeline_logger.py:log_retry`) dla Fazy 1 i Fazy 2 przed zakończeniem paczki

- **Status:** `RESOLVED (Standard 11.2.26, commity 96f5730, 58a362d, HEAD)`
- **Zidentyfikowano (`OBS-04` z audytów produkcyjnych):**
  1. W dziennikach `EpisodeFlightRecorder` (`events.jsonl` oraz `full_trace.log`) brakowało rejestrowania zdarzeń ponowień żądań API (`503 UNAVAILABLE`, `429 RESOURCE_EXHAUSTED`, `504 DEADLINE_EXCEEDED`, `TimeoutError`), przez co próby ponowienia oraz czasy oczekiwania przed pomyślnym zapisem `phase1_batch` / `phase2_verifier` były niewidoczne w telemetrii post-mortem.
  2. Chronione pliki Z16 (`verifier.py`, `client_factory.py`) nie mogły zostać zmodyfikowane (rygor 0 B diffu Z16).
- **Komponenty Naprawy:**
  1. `pipeline_logger.py:EpisodeFlightRecorder.log_retry`:
     - Dodano metodę rejestrującą zdarzenia `stage="retry"` w `events.jsonl` z polami top-level (`timestamp_iso`, `stage`, `batch_id`, `line_id`) oraz pełnym ładunkiem (`batch_id`, `phase`, `error_type`, `attempt_number`, `wait_ms`, `timestamp`, `model`, `error_detail` do 300 znaków) i wpisem diagnostycznym w `full_trace.log`.
  2. `translator.py:_classify_retry_error_type` i `_log_retry_telemetry`:
     - Deterministyczna klasyfikacja wyjątków i kodów HTTP (`503`, `429`, `504`, `TimeoutError`, `403`, `404`, `500`) oraz rejestracja przed `time.sleep` na wszystkich 3 ścieżkach ponowień Fazy 1 w `_call_gemini_with_retry`.
  3. `translator.py:_process_phase2_only`:
     - Bezpieczny, czasowo ograniczony (`try...finally`) obserwator na `client_pool_f2.report_error` rejestrujący zdarzenia `phase="F2"` z pełnym przywróceniem oryginalnej metody po wyjściu, zachowując dokładne **0 B diffu** w `verifier.py` i `client_factory.py`.
  4. `tests/test_standard_11_2_26.py`:
     - 3 testy integracyjne oparte o prawdziwy `google.genai.Client` z `httpx.MockTransport` oraz dyskowy zapis `EpisodeFlightRecorder` w `tmp_path`, potwierdzające chronologię `retry` < `phase1_batch` / `phase2_verifier`, brak podwójnego bilingu oraz przywracanie hooka F2.
  5. **Gotowość do przebiegu kontrolnego (§4.4):**
     - Potok gotowy do pełnego przebiegu weryfikacyjnego z pełną obserwowalnością ponowień API (`OBS-04` zamknięty); `OBS-05` (`\NI` w F2) pozostaje kandydatem do `11.2.27`, a `OBS-03` (`pricing_guard.py:379`) poza zakresem.


## 🏛️ ARB-079 / INC-AVT-077: Standard 11.2.27 — Naprawa krytycznego defektu `DEF-05` (warianty glosariusza `/` i `;`), domknięcie case-variant `OBS-02` oraz rejestr `OBS-05`/`OBS-06`

- **Status:** `RESOLVED (Standard 11.2.27, commity 5b940f2, ffa8bdb, HEAD)`
- **Zidentyfikowano (`DEF-05` oraz case-variant `OBS-02`):**
  1. W `translator.py:enforce_locked_glossary_terms` wpisy glosariusza zawierające separator alternatywy `/` lub `;` (np. `"zakląć / wzmocnić"`) były rozbijane przez `.split()` jak fraza 3-wyrazowa w Kroku 2 (`three_word_pat`), niszcząc dialog (linie `#313`/`#314`) lub ryzykując wstrzyknięcie dosłownego separatora `A / B`.
  2. W `translator.py:_prepare_batch_prompt` deduplikacja `OBS-02` indeksowała `entry_meta` znormalizowanym kluczem `c_low`, przez co wersalikowe wpisy tła (np. `"BOHATERKA_A": "Postać epizodyczna / tło"`) nie były wycinane przez bogatszy wpis o innej wielkości liter (`"Bohaterka_A"` lub P0 `"Bohaterka_A Nazwisko"`).
- **Komponenty Naprawy (`translator.py`, 0 B diffu w `verifier.py`, `pipeline_logger.py`, `scene_discourse.py`, `series_memory.py`, `glossary_manager.py`):**
  1. `translator.py:enforce_locked_glossary_terms` (`DEF-05`):
     - Rozpoznawanie separatora alternatywy (`has_variant_sep = bool(re.search(r"[/;]", trans_pl_str))`) i rozbijanie na czyste warianty `pl_variants`.
     - Pomiń kroki 2- i 3-wyrazowych regexów dla wpisów zawierających `/` lub `;`.
     - Krok 3 sprawdza zachowanie któregokolwiek z wariantów `pl_variants` (pozwalając F2 na zmianę jednego kanonicznego wariantu na inny) oraz blokuje fallback do `phase1_pl`, jeśli `phase1_pl` zawiera dosłowny separator `/` lub `;`.
  2. `translator.py:_prepare_batch_prompt` (`OBS-02` case-variant):
     - Indeksowanie `entry_meta` oryginalnym kluczem `c_name`, przechowywanie `(c_name, rank)` w `alias_owners` oraz porównanie `o_raw != name and o_rank > my_rank`.
  3. `tests/test_standard_11_2_27.py`:
     - `test_def05_glossary_slash_and_semicolon_variants_never_inject_separator_or_destroy_dialogue`: przypadki `#313`/`#314`, przełączanie wariantów, bezpiecznik przed skażonym `phase1_pl` oraz kontrola zachowawcza dla terminów 2-wyrazowych.
     - `test_obs02_case_variant_generic_registry_entries_deduplicated_by_rich_p0_entry`: deduplikacja wersalikowych duplikatów przy zachowaniu wpisów P0 i unikalnego tła.
- **Rejestr Obserwacji i Status `KNOWN GAP`:**
  - **`OBS-05`:** `CLOSED (random LLM artifact, 1/71 @ \N, 0.09% all lines; reopen if recurs in 3 consecutive runs)` (bez zmian w chronionym `verifier.py`).
  - **`OBS-06`:** `OPEN (non-blocking observation)` — potencjalny wyścig czasowej podmiany `_v_pool.report_error` w `_process_phase2_only` przy przyszłym zwiększeniu równoległości F2 do `max_workers_f2 >= 2` (obecnie na Hydrogen F2 pracuje sekwencyjnie 1:1; rekomendowane w przyszłości: dispatch przez `threading.local()`, bez zmian w kodzie w `11.2.27`).
  - **`KNOWN GAP` do kolejnego przebiegu kontrolnego:** `DEF-04` (przecinek przed `, czy (bez|nie|tak)` w pytaniach zależnych) oraz `OBS-01` (uzgadnianie płci rodzica w JSON); `DEF-01`, `DEF-02`, `DEF-03` potwierdzone jako zamknięte produkcyjnie; `OBS-03` (`pricing_guard.py:379`) poza zakresem.


## 🏛️ ARB-080 / INC-AVT-078: Standard 11.2.28 + Mikro-Hotfix 11.2.28a — `OBS-12`, `OBS-14`, `OBS-15a/b/c`, `OBS-09`, `OBS-11`, `BUG #1/#2`, `ev.name` oraz Zbiorczy Rejestr `OBS-03 → OBS-15`

- **Status:** `RESOLVED IN CODE — AWAITING PROD VERIFICATION (11.2.28: 22cbbd1, 0933e73, d853d79; 11.2.28a: 56cebbf, 818f1ec, HEAD)`
- **Zidentyfikowano i naprawiono w 4 modułach poza Z16 (`translator.py`, `scene_snapper.py`, `series_memory.py`, `whisper_disambiguator.py`; 0 B diffu w Z16, `avt_linter.py` oraz odroczonym `scene_discourse.py`):**
  1. **`OBS-12` (`WYSOKI`, `translator.py`):** Dodano deterministyczną normalizację cyrylickich homogliffów wizualnych w tekście łacińskim/polskim (`_CYRILLIC_TO_LATIN_HOMOGLYPHS` + `_normalize_cyrillic_homoglyphs_in_latin` wywoływane w `sanitize_sub_text`) dla tokenów mieszanych oraz samotnych jednoliterowych homogliffów (także po `\N`), przy pełnej ochronie prawdziwych cytatów cyrylickich i zapisów JP/EN oraz zachowaniu idempotentności.
  2. **`OBS-14` (`NISKI`, `scene_snapper.py`):** W `SceneShotSnapper.snap_subtitles_to_cuts` dodano wykrywanie napisów ekranowych/górnych (`_is_top_or_sign_event`, rozszerzone w `11.2.28a` o `ev.name`/`ev.actor` zaczynające się od `sign` lub równe `eptitle`) i przycinanie wydłużenia krótkich replik (`min_duration_ms=700`) oraz dosunięcia `cut - 80` do `next_same_layer_start` dla kolejnych niepokrywających się kwestii tej samej warstwy (tolerancja `<= 20 ms`), eliminując sztuczne nakładki na sąsiednim dialogu dolnym (`0 B` diffu w `avt_linter.py`).
  3. **`OBS-15a` (`NISKI`, `series_memory.py`, `translator.py`):** Dodano parametr `overwrite_existing_glossary: bool = True` do `SeriesBible.update_from_episode_profile`; Profiler Tier 3 przekazuje `False` (nie nadpisuje istniejącego Kanonu Mangi Tier 1 ani glosariusza serii), a Kanon Mangi Tier 1 przekazuje `True`.
  4. **`OBS-15b` (`NISKI`, `translator.py` + `BUG #2` w `11.2.28a`):** Rozszerzono `_is_generic_character_desc` w `_prepare_batch_prompt` o ścisłe generyczne opisy wyłącznie płci (`"mężczyzna (postać)"`, `"kobieta (postać)"`, `"mężczyzna/kobieta (postać drugoplanowa|epizodyczna)"`), usuwając w `11.2.28a` nadmiarowe `startswith(("mężczyzna (postać", "kobieta (postać"))` tak, aby bogate opisy P0 (`"mężczyzna (postać), ..."`) pozostawały nienaruszone w prompcie.
  5. **`OBS-15c` (`NISKI`, `series_memory.py`, `translator.py` + `BUG #1` w `11.2.28a`):** Zmieniono placeholder `'Pan / Panie [Imię]'` na `'Pan / Panie <Imię>'` w `_sanitize_character_entry`; w `_strip_hierarchical_relation_leaks` oraz w `_reconcile_registry_gender_in_memory` wyeliminowano bezwarunkowe wycinanie `r"'\s*,"` (`BUG #1` w `11.2.28a`: sprzątanie wyłącznie przy wykrytym wycieku, pochłanianie prowadzącego `',`/`'` przez same reguły wycinające i ograniczenie do `r"\]\s*'(?!\s*\w)"` -> `"]"`), chroniąc poprawne apostrofy i tytuły w RAM przy **0 B diffu na dysku**.
  6. **`OBS-09` (`NISKI`, `whisper_disambiguator.py`):** W `format_compact_ssot_tag` dodano wskazówki rodzaju dla `kinship_role == "WUJ"` (`"Relacja: Wuj/starszy mężczyzna (MĘŻCZYZNA)"`) oraz `"CIOTKA"` (`"Relacja: Ciotka/starsza kobieta (KOBIETA)"`), odporne na filtr `K1`/`K3`, wraz z testem negatywnym w `11.2.28a` (`LUKA #4`).
  7. **`OBS-11` (`NISKI`, `translator.py`):** W `sanitize_sub_text` zwinięto puste `\N\N` / `\N \N` do pojedynczego `\N`, a w `_process_phase2_only` dodano warunkowy pomocnik `_append_phase2_linebreak_hygiene_rule` wstrzykujący regułę higieny łamania linii ASS wyłącznie wtedy, gdy paczka Fazy 2 zawiera `\N`.
- **Rejestr Zbiorczy `OBS-03 → OBS-15` i Status `KNOWN GAP` (`11.2.28a`):**
  - **`OBS-03` (`NISKI`):** `OPEN (non-blocking)` — `pricing_guard.py:379` — kosmetyka logu (Z16, poza zakresem).
  - **`OBS-05` (`NISKI`):** `CLOSED` — 4. czysty przebieg z rzędu (0/25 F2, skumulowanie 1/139 = 0.72% w 6 przebiegach).
  - **`OBS-06` (`NISKI`):** `OPEN (non-blocking)` — współbieżność obserwatora F2 przy `max_workers_f2 >= 2`.
  - **`OBS-07` (`NISKI`):** `FIXED IN 12.2.5 / AWAITING AUDIT` — byty nieludzkie bez rekordu P0 + wysokie F0 (zamknięto w `ARB-088` / Standard `12.2.5`: `_is_nonhuman_speaker_label`, blokada dziedziczenia `INHERENT_MALE_NOUNS` / `allow_generic_nouns=False` oraz tarcza przed Filar CLXXIV i wysokim F0 -> `"UNKNOWN"` / `"nonhuman_deferred"`).
  - **`OBS-08` (`NISKI`):** `CLOSED (zastrzeżenie)` — `DEF-03` przepuszczony przez `batch_cap` — reopen przy `>= 3` wypchniętych liniach `is_spk_ch` w jednym przebiegu.
  - **`OBS-10` (`NISKI`):** `CLOSED` — mutacje `AVTLinter` w `strict_positive_domain=True` — `0/412` w przebiegu kontrolnym, jednorazowy problem starej bazy.
  - **`OBS-09` (`NISKI`):** `OPEN (non-blocking)` — mechanizm wdrożony w `11.2.28`, test negatywny dodany w `11.2.28a`; oczekuje na przebieg produkcyjny z `ojisan`/`obasan` (nie zamykać bez produkcji).
  - **`OBS-11` (`NISKI`):** `OPEN (non-blocking)` — mechanizm wdrożony w `11.2.28`; oczekuje na przebieg produkcyjny z `\N\N` (nie zamykać bez produkcji).
  - **`OBS-12` (`WYSOKI`):** `OPEN (non-blocking)` — homoglif cyrylicki U+043E w F2 — mechanizm wdrożony w `11.2.28`; oczekuje na przebieg produkcyjny z homoglifem (nie zamykać bez produkcji).
  - **`OBS-13a/b/c` (`ŚREDNI`):** `DEFERRED → 11.2.29` — płeć/liczba adresata i chóru — celowe zamrożenie (`0 B` diffu w `scene_discourse.py` oraz `_resolve_line_addressee`).
  - **`OBS-14` (`NISKI`):** `OPEN (non-blocking)` — nakładki po wydłużeniu krótkich replik do `700 ms` — mechanizm wdrożony w `11.2.28` + `ev.name` w `11.2.28a`; replay potwierdził `0 ms` nakładek, ale wymagany przebieg produkcyjny (nie zamykać bez produkcji).
  - **`OBS-15a/b/c` (`NISKI`):** `OPEN (non-blocking)` — dryf terminologii, generyczne duplikaty płci i osierocony ogon `SeriesBible` — mechanizmy wdrożone w `11.2.28` + `BUG #1/#2` w `11.2.28a`; wymagany przebieg produkcyjny (nie zamykać bez produkcji).
  - **`KNOWN GAP` (pełna lista):** **`DEF-04`, `OBS-01`, `OBS-04`, `DEF-05`** — pokryte jednostkowo, wymagają dedykowanych wyzwalaczy w przebiegu produkcyjnym.
- **Testy regresyjne:** `tests/test_standard_11_2_28.py` (**20 / 20 PASSED**: `14` z `11.2.28` + `6` z `11.2.28a`) oraz dokumentacja [Raport_wdrozenia_11.2.28.md](Artefakty/Raport_wdrozenia_11.2.28.md).

---

### 🔹 ARB-081 / INC-AVT-079 — Standard 12.0.0: Architektura Jakości Stylistycznej, Zero-Cache SSOT, Konsolidacja F2 i Pętla Uczenia (Etap 1: 16 usprawnień)
- **Data wdrożenia:** `2026-11-26` (baza startowa: `365e260`; `6` atomowych commitów `8979eb3 .. HEAD`)
- **Zakres kodu poza Z16 (`0 B` diffu na wszystkich 29 plikach Z16, `scene_discourse.py` oraz `_resolve_line_addressee`):**
  1. **Higiena wejścia & RAM (`A-1`, `A-2`, `A-3`, `E-1`, `E-2`):** filtr zdarzeń audio `_filter_dialogue_audio_events` + 1:1 bypass `STAFF_METADATA` (`translator.py`), filtr halucynacji `no_speech_prob` / `avg_logprob` (`whisper_engine.py`), priorytet kluczy napisów końcowych przed `ALL CAPS` (`style_matrix.py`), obcinanie sufików honoryfikatywnych w RAM bez dotykania JSON na dysku (`series_memory.py`) oraz pełna normalizacja 1–4 znakowych słów złożonych z homoglifów cyrylickich (`translator.py`).
  2. **Most stylistyczny & ton sceny (`B-1`, `B-2`, `B-3`, `D-1`):** przekazanie `episode_summary`, `dialogue_stylization`, `domain_expertise`, `key_conventions`, `yojijukugo_and_idioms`, `rels[:20]`, dyrektywy rejestru gatunkowego `D-1` oraz rozwiązanych `relationship_pivots` (`±20000 ms`) w `format_lean_episode_brief` (`profiler.py`), wstrzyknięcie aktywnego tonu sekwencji dramatycznej `_resolve_active_dramatic_sequence` w F1 i F2 (`translator.py`) oraz zasilenie Profilera istniejącym glosariuszem `SeriesBible` przed analizą (`translator.py` + `profiler.py`).
  3. **Zero-Cache SSOT, deduplikacja `SIGN` & scoring F2 (`F-2/C-1`, `F-3`, `D-2`):** kompaktowy widok SSOT `_build_ssot_lean_bible_str`, eliminacja podwójnych bloków w promptach Lean `F1/F2`, odkładanie powtórzonych napisów ekranowych do słownika z zachowaniem indywidualnego timingu i wymuszeniem `ALL CAPS` (`_deduplicate_episode_signs`), oraz scoring ryzyka stylistycznego F2 z priorytetem pivotów dramatycznych/stylistycznych nad trywialnymi replikami `<= 3` słów.
  4. **Konsolidacja F2 & współbieżny obserwator `H-3` (`F-1`, `H-3 / OBS-06`):** bezpieczne łączenie niskonakładowych paczek F2 do docelowo ~2 skonsolidowanych wywołań na odcinek przy zachowaniu bariery spójności (`AVT_CONSOLIDATE_F2=0` jako natychmiastowy rollback), harness offline/live [verify_f2_consolidation_ab.py](tools/verify_f2_consolidation_ab.py) (`Wariant A: 8 wywołań F2, 64 linii` vs `Wariant B: 2 wywołania F2, 64 linii`, szacunek `~0.5100 PLN`; test `--live` oczekuje na uruchomienie Operatora z aktywnym kluczem API) oraz ref-countowany dispatcher `threading.local()` w `_enter_f2_retry_observer` / `_exit_f2_retry_observer`.
  5. **Pętla uczenia (`G-1`, `G-2`):** idempotentna migracja `quality_tier` (`1` = edycja ludzka, `2` = baza legacy, `3` = auto-ingest odcinka AI) w `memory.py`, automatyczny zapis czystych par dialogowych po `final_subs.save` (`_auto_ingest_episode_to_tm` z flagą `AVT_TM_AUTO_INGEST=0`), oraz samodzielne narzędzie CLI [learn_from_edits.py](tools/learn_from_edits.py).
- **Zaktualizowany status rejestru po wdrożeniu 12.0.0:**
  - **`OBS-06` (`NISKI`):** `RESOLVED IN CODE (12.0.0, H-3 threading.local() ref-counted dispatcher)` — wymaga potwierdzenia w równoległym przebiegu produkcyjnym (`max_workers_f2 >= 2`).
  - **`OBS-13a/b/c` (`ŚREDNI`):** `DEFERRED → 12.1.0` — płeć/liczba adresata i chóru celowo zamrożona (`0 B` diffu w `scene_discourse.py` oraz `_resolve_line_addressee`).
  - **`KNOWN GAP` (pełna lista):** **`DEF-04`, `OBS-01`, `OBS-04`, `DEF-05`**, otwarte obserwacje **`OBS-09`, `OBS-11`, `OBS-12`, `OBS-14`, `OBS-15`** oraz nowe mechanizmy **`12.0.0` (`A-1..H-3`)** i benchmark **`F-1 --live`** mają status **`OPEN (non-blocking — awaiting prod benchmark)`**.
- **Testy regresyjne:** `tests/test_standard_12_0_0.py` (**24 / 24 PASSED**: `19` z `12.0.0` + `5` z `12.0.0a`), łącznie `tests/` **496 / 496 PASSED**, `test_system.py` **70 passed, 154 deselected**, `4/4` bramki PASS oraz dokumentacja [Raport_wdrozenia_12.0.0.md](Artefakty/Raport_wdrozenia_12.0.0.md).
- **Mikro-Hotfix `12.0.0a` (domknięcie audytu konfrontacyjnego `12.0.0` — `db12547`, `23290c7`, `HEAD`):**
  1. **`BUG #1` (`A-1`, `translator.py`):** `_filter_dialogue_audio_events` obsługuje produkcyjne 2-krotki `(b_id, SSAEvent)`, 3-krotki i 4-krotki bez `IndexError`, zwracając oryginalny kształt krotek (`prosody_tags` i `speaker_tags` F0 aktywne w produkcji).
  2. **`BUG #2` (`F-1`, `translator.py`):** `_consolidate_phase2_batches` buduje strukturalny słownik `scene_diagnosis` (`dramatic_context`, `dominant_tone`, `dialogue_flow`, `power_dynamic`, ...) oraz dołącza aktywne sekwencje dramatyczne `B-2` bez naruszania chronionego `verifier.py` (`0 B` diffu).
  3. **`BUG #3` (`F-1` A/B harness, `tools/verify_f2_consolidation_ab.py`):** rekonstrukcja pełnych paczek F1 z `scene_discourse` + `line_evolution` + `phase1_batch` (`112/112` kandydatów w logu *Chii Fuyo-07*, `8 -> 3` wywołania F2 bez podwójnej selekcji i bez placeholderów) oraz zliczanie rzeczywistych tokenów z `DialogueVerifier._thread_local.last_batch_token_usage` w trybie `--live`.
  4. **`BUG #4` (`G-1`, `translator.py`):** `_auto_ingest_episode_to_tm` pobiera kanoniczny tytuł serii z `self.series_bible.anime_title`, umożliwiając trafienia `require_same_series=True` w kolejnych odcinkach.
  5. **`BUG #5` (`F-3`, `translator.py`):** dodano `_uppercase_preserving_ass_tags`, dzięki czemu wymuszenie `ALL CAPS` na `SIGN` oszczędza inline tagi `{...}` oraz `\N`, `\n`, `\h`.

---

### 🔹 ARB-082 / INC-AVT-080 — Standard 12.1.0 (Pakiet A): Domknięcie jakości z benchmarku 12.0.0 + `OBS-16`
- **Data wdrożenia:** `2026-11-26` (baza startowa: `e6116ee` / `12.0.0b`; `4` atomowe commity `6a4bbce .. HEAD`)
- **Decyzje zakresu i formalne adnotacje:**
  - **`12.0.0b` (`e6116ee`, zamknięte):** przywrócono domyślne `AVT_CONSOLIDATE_F2=0` w `translator.py` po rollbacku A/B F2 oraz wyrównano sufit `CostGovernance CRITICAL` (`4.00 → 6.00 PLN`) dla modelu `gemini-4-hydrogen` / trybu Zero-Cache Lean w `pricing_guard.py` (`ZERO_CACHE_LEAN_CEILING_PLN = 6.00`) i `translator.py` (formalna adnotacja zatwierdzenia zmiany w `pricing_guard.py` względem `e6116ee`).
  - **`D-1 (Flash F1/F2)` — `REJECTED BY OPERATOR`:** polityka `quality-first`; brak zmiany modelu bazowego w całym horyzoncie `12.x` (flagowym modelem produkcyjnym pozostaje `gemini-4-hydrogen`).
  - **`A-2` (`avt_linter.py` parser liczb Filar CLXXI) & `OBS-13a/b/c`:** przesunięte do wydania **`12.2.0`** (wspólny `Z16-amendment #16`).
- **Izolacja `12.1.0` (`0 B` diffu względem `e6116ee`):** wszystkie `29` plików chronionych Z16 (`avt_linter.py`, `verifier.py`, `client_factory.py`, `rules.py`, `test_system.py`, `verify_purity.py`, `pricing_guard.py`, `main.py`, `context_cache.py`, `series_memory/.onomastic_lexicon.json`, `series_memory/*_bible.json`), oraz `scene_discourse.py`, `scene_snapper.py`, `whisper_disambiguator.py` i `series_memory.py`.
- **Wdrożone mechanizmy w [translator.py](translator.py):**
  1. **`A-1` (Strażnik spójności par międzyliniowych w F2):** `_is_split_sentence_pair` i `_is_lexical_echo_pair` automatycznie parują w `_select_hydrogen_phase2_candidates` kontynuacje zdań rozbitych i krótkie echa między mówcami w oknie `<= 1500 ms` (z zachowaniem sufitu `<= 50%` i adnotacjami `[Para spójności z #...]`), a deterministyczny `_guard_phase2_split_pair_integrity` po F2 usuwa błędnie dopisane kropki lub wycofuje rozbite konflikty modalno-bezokolicznikowe przy niezweryfikowanym następniku.
  2. **`A-3` (Kierunkowy rejestr T-V z rozwiązywaniem aliasów):** `_resolve_tv_address_form` przeszukuje kierunkowe relacje `LHS -> RHS` z `episode_profile.characters` oraz `series_bible.get_relations_snapshot()` przez pełny zbiór aliasów postaci, izolując kierunek asymetryczny (`A -> B` nigdy nie dziedziczy po `B -> A`) i odfiltrowując sufiksy telemetrii `[...]` przed klasyfikacją formalną (`pan/pani`) lub nieformalną (`na ty`); wstrzyknięcie do `_prepare_batch_prompt` (`Rejestr T-V`) i `notes` w `_process_phase1_only` (`[Zwrot T-V: ...]`) bez eskalacji budżetu CoT (`2048` LOW).
  3. **`A-4` (Epizodyczny lock tytułów arystokratycznych w RAM):** `_extract_episode_honorific_title_locks` wykrywa powtarzające się pary `Title + ProperName` (bez nadpisywania Kanonu Mangi i `SeriesBible`) wyłącznie w `self.combined_glossary` w RAM (0 B zmian na dysku) i przekazuje je do `active_gloss_entries` w F2 (`enforce_locked_glossary_terms`).
  4. **`A-5` (Ekspansja skrótów `mln`/`mld`/`tys.` w dialogu mówionym):** `_expand_spoken_numeric_abbreviations` odmienia pełne liczebniki poza tagami ASS `{...}` z ochroną interpunkcji i `is_sign=True` po F2 i przy zapisie końcowym, uzupełnione o zwięzłą regułę F2 `_append_phase2_numeric_hygiene_rule`.
- **Rejestr obserwacji:**
  - **`OBS-16` (`ŚREDNI` — `OPEN (non-blocking)`):** skrypty `.bat` uruchamiające potok nie dziedziczą zmiennych środowiskowych sesji PowerShell; wymagają jawnego `setlocal` + `set VAR=...`, wpisu w `.env` lub przekazania parametrów przez flagi CLI.
- **Testy regresyjne & dokumentacja:** [test_standard_12_1_0.py](tests/test_standard_12_1_0.py) (**8 / 8 PASSED**, rozszerzone w `12.1.0a` `bd4c76b` do **11 / 11 PASSED**), `tests/` (**506 / 506 PASSED**), `test_system.py` (**70 passed, 154 deselected**), `4/4` bramki PASS, `audit_diff.ps1` **VICTORY CONFIRMED** oraz raport [Raport_wdrozenia_12.1.0.md](Artefakty/Raport_wdrozenia_12.1.0.md).

---

### 🔹 ARB-083 / INC-AVT-081 — Standard 12.2.0 (`OBS-13a/b/c`, `C-1`, autoryzowany `Z16-amendment #16`: `C-2`, `A-2`) + `12.2.0a` + `12.2.0b`
- **Data wdrożenia:** `2026-11-26` (baza startowa: `bd4c76b` / `12.1.0 + 12.1.0a`; `6` atomowych commitów `7f897cd .. 11bafcf` + Mikro-Hotfix `12.2.0a` (`de4aeb2`) + Docs Commit `12.2.0b` (`HEAD`))
- **Decyzje zakresu i formalna autoryzacja `Z16-amendment #16`:**
  - **`OBS-13` (`ŚREDNI`):** **`RESOLVED — Standard 12.2.0`** (w pełni rozwiązane i zweryfikowane testowo oraz replayem offline; `OBS-13a/b/c` zrealizowane w całości w `translator.py` z `0 B` diffu w `scene_discourse.py`).
  - **`D-1 (Flash F1/F2)`:** **`REJECTED BY OPERATOR (quality-first policy; no model change in 12.x horizon)`** — flagowym modelem pozostaje wyłącznie `gemini-4-hydrogen` (`AVT_CONSOLIDATE_F2="0"`).
  - **`Z16-amendment #16` (`9947688`) — formalnie autoryzowany wyłącznie w 2 punktach:**
    1. `verifier.py:790` (`+1/-1` poza `system_prompt`): zastąpienie sztywnej frazy „u polskich nastolatków” dyrektywą dostosowaną do gatunku, epoki i charakteru postaci (`C-2`).
    2. `avt_linter.py:7570–7579` (`+10/-2`): normalizacja separatorów tysięcy (`1,500` / `1,250,000` / `1 500`) i czasu wojskowego (`1420 Hours -> 14:20`) w `Numerical Sanity Gate (Filar CLXXI)` przy zachowaniu wyłapywania realnych mutacji (`A-2`).
  - **Audyt 5 warstw `Z16-amendment #16`:**
    * Warstwa 1 (Z1 Zero-Literal): `verify_purity.py` **12/12 PASS**.
    * Warstwa 2 (Z2 Pure Positive Domain): eliminacja zgadywania w polylogu i fałszywych alarmów `Filar CLXXI` bez sztucznych domyślnych płci.
    * Warstwa 3 (Z3 Primary LLM Authority): neutralizacja narzuconego rejestru nastoletniego w `verifier.py:790`, pozytywna wskazówka gatunku i epoki `_append_phase2_genre_tone_rule`.
    * Warstwa 4 (Prefiks Cache & CoT): `0 B` diffu w `rules.py` i `verifier.py:system_prompt`; budżet CoT pozostaje `2048` LOW (również z sąsiadami `C-1`).
    * Warstwa 5 (Integralność regresyjna Z16): `0 B` diffu na pozostałych `27` plikach chronionych Z16 oraz na `scene_discourse.py`, `scene_snapper.py`, `whisper_disambiguator.py`, `series_memory.py` i `profiler.py`; bramki `4/4 PASS`.
- **Wdrożone mechanizmy w [translator.py](translator.py), [verifier.py](verifier.py) i [avt_linter.py](avt_linter.py):**
  1. **`OBS-13a` (`translator.py`):** `_analyze_local_polylogue_window` (okno `6` linii dialogowych w granicach `DEF-02`, wykrywanie wtrąceń 1–2-słownych w polylogu `>= 3` mówców oraz izolacja odwróconego ping-ponga i bezpośrednich pytań 2. os. z natychmiastową odpowiedzią w lokalnej diadzie) w `_resolve_line_addressee`, plus rozszerzenie historii przeszłej F1 do `6` linii (diada) / `8` linii (polylog) z zachowaniem limitu `4` linii w F2 (`test_system.py:6323` i `DEF-02` w 100% chronione).
  2. **`OBS-13b` (`translator.py`):** `_classify_collective_speaker_actor` chroniący etykiety chóralne/zbiorowe (`BROTHERS`, `CROWD`, `ALL`, `STUDENTS`, listy rozdzielone `/ & + |`) przed wysokim F0 żeńskim (z wyłączeniem sufiksów technicznych typu `/ID`) i ustawiający domyślnie `Grupa_1os_lm=VIRILE` (lub `NON_VIRILE` wyłącznie dla potwierdzonych wyłącznie żeńskich grup w `SeriesBible`).
  3. **`OBS-13c` (`translator.py`):** parametr `target_min_confidence: float = 0.80` w `format_dry_telemetry_tag` (zachowujący pełną kompatybilność wsteczną `test_system.py:17342–17348` `TEST 178/178`) wraz z `_compute_effective_target_confidence` propagującym rzeczywistą pewność z `event.target_confidence` / lokalnego polylogu pod progiem produkcyjnym `target_min_confidence=0.90` w `_prepare_batch_prompt` i `_process_phase1_only`.
  4. **`C-1` (`translator.py`):** `_attach_phase2_readonly_neighbor_context` doklejający skróconych sąsiadów `read-only` z tej samej sceny (`DEF-02`) do `notes` wybranych kandydatów F2 bez ruszania `audio_alert` / `ambiguity_note` (`CoT = 2048 LOW`).
  5. **`C-2` (`verifier.py:790` + `translator.py`) & `A-2` (`avt_linter.py:7570–7579`):** neutralny gatunkowo prompt F2 + `_append_phase2_genre_tone_rule` oraz poprawka separatorów tysięcy i czasu wojskowego w `Filar CLXXI`.
- **Testy regresyjne `12.2.0` (`11bafcf`) & dokumentacja:** [test_standard_12_2_0.py](tests/test_standard_12_2_0.py) (**9 / 9 PASSED**), regresja `11.2.23..12.1.0` (**49 / 49 PASSED**), `tests/` (**518 / 518 PASSED**), `test_system.py` (**70 passed, 154 deselected**), `4/4` bramki PASS, `audit_diff.ps1` **VICTORY CONFIRMED** oraz raport [Raport_wdrozenia_12.2.0.md](Artefakty/Raport_wdrozenia_12.2.0.md).
- **Mikro-Hotfix `12.2.0a` (`de4aeb2` — domknięcie 4 defektów z audytu konfrontacyjnego przed płatnym benchmarkiem; `0 B` diffu w Z16 i `scene_discourse.py`):**
  1. `BUG #1` (KRYTYCZNY, `translator.py:5360–5421`): przeniesienie obliczenia `poly_ctx_f1` i `eff_tgt_conf_f1` przed nagłówek `Kwestia [ID: ...]`, usuwając sprzeczność między nagłówkiem a `📡 TELEMETRIA` przy `< 0.90`.
  2. `BUG #2` (WYSOKI, `translator.py:2230–2243`): zachowanie pewności `0.92` (`>= 0.90`) dla potwierdzonego ping-ponga lub czystej lokalnej diady przy fallbacku `0.80` z `scene_discourse.py` (spadek utraconych linii diadycznych na *Chii Fuyo-07*: `37 → 0`, pełna ochrona `A-3` T-V na *Sasaki S2-08*).
  3. `BUG #3` (ŚREDNI, `translator.py:2351–2364, 2430–2431`): wydzielenie `_FEMALE_ONLY_COLLECTIVE_LABELS` (`sisters/girls/women/siostry/dziewczyny/kobiety` → domyślne `NON_VIRILE` nawet bez rekordu w `SeriesBible`).
  4. `BUG #4` (DROBNY, `translator.py:2456–2509`): `_truncate_on_word_boundary(..., 160)` zapobiegające ucinaniu opisu epoki `C-2` w środku wyrazu.
  5. Testy: `tests/test_standard_12_2_0.py` rozszerzone z `9` do **`13 / 13 PASSED`** (`522 / 522` w `tests/`).
- **Finalny Benchmark 2-Odcinkowy na żywo (`2026-11-26`, `de4aeb2`, `gemini-4-hydrogen`, `AVT_CONSOLIDATE_F2=0`):**
  * *Chii Fuyo-07*: `4.59 PLN netto` (`~5.65 PLN brutto`, F1 `2.82` + F2 `1.77`), tryb 1:1 (`8/8` paczek, `CoT 2048 LOW`), `117/386` linii F2 (`29` szlifów), `5 min 12 s`, `0` błędów API/retry, maks. `40` CPL, `0` linii `> 22` CPS, `0` błędów ASS, `0` wycieków `DEF-02`, redukcja niepewnych `Adresat:` `247 → 143`.
  * *Sasaki S2-08*: `3.85 PLN netto` (`~4.74 PLN brutto`, F1 `2.35` + F2 `1.51`), tryb 1:1 (`6/6` paczek, `CoT 2048 LOW`), `123/326` linii F2 (`20` szlifów), `4 min 25 s`, `0` błędów API/retry, maks. `41` CPL, `1` okrzyk `22.5` CPS (`#2`), `0` błędów ASS, `0` wycieków `DEF-02`, redukcja niepewnych `Adresat:` `190 → 133`.
  * **Łącznie:** **`8.44 PLN netto`** (`~10.39 PLN brutto`, średnio `~4.22 PLN/odc.` `<= 6.00 PLN`), czas `9 min 37 s`, **`10/10` punktów kontrolnych PASS** (`A-1` echo `#167–168` i zdanie rozbite `#195–196`, `A-2` `1500 metrów` i `14:20` bez alarmów `Filar CLXXI`, `A-3` `4/4` `pani` na *Sasaki → Shizuka* oraz `100%` `na ty` *Lily → Elsie* / `panie prezesie` *Margaret → CEO*, `A-4` `3/3` `lady Elsa`, `A-5` `500 milionów!`, `OBS-13a` `#322` `obwinialibyście się, gdybyście wiedzieli`, `OBS-13b` `BROTHERS`/`ALL` bez `FEMININE` z `Grupa_1os_lm: VIRILE`, `OBS-13c + C-1 + C-2` `0` wystąpień `u polskich nastolatków` w F2).
- **Rejestr nowych obserwacji produkcyjnych (nieblokujących):**
  * **`OBS-17` (`NISKI` — `OPERATIONAL / NO CODE ACTION`):** `Local series_bible JSON has historical gender distortion (Lily Flambert: MALE); operator-level fix, not code-level` (plik poza repozytorium git; mimo zniekształcenia `0/52` błędów płci mówcy i `0/25` adresata w polskim tekście dzięki profilowi i audio; korekta ręczna w lokalnym pliku JSON Operatora).
  * **`OBS-18` (`NISKI` — `OPEN / MONITOR ONLY`):** `Occasional LLM micro-variants (minor casing/word choice after F2 correction, e.g. #322 lowercase after previous speaker ellipsis, #363 'dojść' vs 'dołączyć'); no code action unless recurring >=3 times per episode`.
- **Retrospektywa Mapy `12.x` (`12.0.0` → `12.2.0b`, dla przyszłego horyzontu `13.x`):**
  * **Co zadziałało (utrzymać jako żelazny standard):**
    1. *Audyt konfrontacyjny na realnych logach przed każdym płatnym benchmarkiem* — wyłapał `BUG #1–#5` w `12.0.0`, `BUG #1–#3` w `12.1.0` oraz `BUG #1–#4` w `12.2.0` (łącznie `12` defektów, które przeszły testy jednostkowe, zanim kosztowałyby choć jedną złotówkę w API).
    2. *Offline replay (`0.00 PLN`)* na `events.jsonl` oraz *twarde bramki A/B* przed zmianą architektury.
    3. *Polityka izolacji Z16 + opcja lekka w `translator.py`* (`0 B` diffu w `scene_discourse.py` przy pełnym rozwiązaniu `OBS-13a/b/c`, zaledwie ~11 chirurgicznych linii w `Z16-amendment #16`).
    4. *Zero-Cache Lean na `gemini-4-hydrogen` w trybie 1:1* — stabilny koszt `~4.22 PLN/odc.` netto, `0` błędów API i `10/10` punktów jakościowych.
  * **Co nie zadziałało / zostało trwale odrzucone (nie powtarzać w `13.x` bez zmiany fundamentów):**
    1. *`F-1` (konsolidacja paczek F2)* — odrzucone na twardych danych A/B (negatywne ROI, utrata lokalnej precyzji reżyserskiej i ryzyko kosztowe na dużych oknach).
    2. *`D-1` (Flash F1/F2)* — `REJECTED BY OPERATOR` (polityka *quality-first*; słabszy draft na `65–73%` linii bez F2, niepewny Context Cache poniżej `32k` tokenów i zbędny dług techniczny w całym horyzoncie `12.x`/`13.x`).
    3. *Zgadywanie `Adresat:` w lokalnych polylogach bez progu pewności `>= 0.90`* oraz bez synchronizacji nagłówka F1 z telemetrią `Z2`.
  * **Status zamknięcia:** łańcuch `e6116ee` (`12.0.0b`) → `bd4c76b` (`12.1.0a`) → `de4aeb2` (`12.2.0a`) → `1bb868c` (`12.2.0b`) — **cała mapa `12.x` `CLOSED — ACCEPT`**.

---

### 🔹 ARB-084 / INC-AVT-082 — Mikro-Hotfix 12.2.1 (`OBS-19..OBS-23` — `0.00 PLN`, `0 B` diff Z16) + `12.2.1a`
- **Data wdrożenia:** `2026-11-27` (baza startowa: `53751a4` / `12.2.0b + check_z16_lock.ps1`; `3` atomowe commity `e06c224 .. 40053a2` + Mikro-Hotfix `12.2.1a` (`d16b869`))
- **Zakres i izolacja (`0 B` diffu w `53751a4..d16b869`):**
  - Wyłącznie [translator.py](translator.py), [sign_detector.py](sign_detector.py), [profiler.py](profiler.py), [test_standard_12_2_1.py](tests/test_standard_12_2_1.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.2.1.md](Artefakty/Raport_wdrozenia_12.2.1.md).
  - Bezwzględne `0 B` diffu na wszystkich `30` plikach Z16, `scene_discourse.py` oraz metodzie `translator.py:_resolve_line_addressee` (`L4444..L4824`).
- **Wdrożone mechanizmy (`OBS-19..OBS-23`):**
  1. **`OBS-19` (deterministyczne, `translator.py`):** `_restore_phase2_trailing_period` sprawdza interpunkcję końcową po zdjęciu tagów `{...}` i wstawia brakującą kropkę przed końcowym blokiem tagów zamykających ASS (np. `{\i0}`), eliminując `{\i0}.` i `....`.
  2. **`OBS-20` (deterministyczne, `translator.py`):** `_has_non_italic_alnum_text` oraz dwuścieżkowa logika w `extract_typesetting_tags` usuwają zarówno `\i1`, jak i `\i0` przy kursywie całoliniowej/dwuwierszowej (`\N`), a zachowują parę `{\i1}...{\i0}` przy kursywie częściowej.
  3. **`OBS-21` (deterministyczne, `translator.py`):** wrapper `is_generic_actor_or_category`, strażnicy w `_register_character_safe` i `L4316` odrzucają tokeny bez znaków alfanumerycznych (`"/"`, `"-"`, `"//"`); `_classify_collective_speaker_actor` zwraca `"DUAL_DIALOGUE"` tłumiący fałszywy podpis `Mówca: POLYLOGUE (FEMININE)` w F1/F2 bez nadpisywania `Grupa_1os_lm`.
  4. **`OBS-22` (deterministyczne, `sign_detector.py` + `translator.py`):** `VisualSignDetector.is_near_existing_sign` (`proximity_ms=3000`) filtruje kolidujące luki przed ekstrakcją klatek i wywołaniem API; `detect_signs_in_gaps` przyjmuje `custom_glossary`, `existing_events` i `sign_proximity_ms`, wstrzykując terminologię kanoniczną i uruchamiając `enforce_locked_glossary_terms`.
  5. **`OBS-23` — część 1 (w 100% deterministyczna, `profiler.py` + `translator.py`):** `_split_catchphrase_variants` i `_map_catchphrase_variant_pairs` rozbijają warianty na `/` i `|`; `resolve_profile_alerts_to_events`, `format_episode_profile_for_prompt` i fallbacki F1/F2 rozwiązują `character_catchphrases` **przed** `danger_lines_prescan` i tłumią sprzeczny tag `pułapka_profilera` przy pokryciu tokenowym (`len >= 4`).
  6. **`OBS-23` — część 2 (półdeterministyczna, `translator.py`):** pozytywna reguła F1 `_append_phase1_official_announcement_rule` (`Bramka 5B`-czysta) oraz detektory `_detect_polish_typo_anomaly` (`+40`) i `_detect_official_announcement_line` (`+30`) w `_score_phase2_editorial_risk`. **Adnotacja architektoniczna:** poprawa promptu F1 oraz scoringu F2 zwiększają prawdopodobieństwo wyłapania literówek i potocznych zapowiedzi przez Fazę 2, ale z natury generacji LLM nie stanowią gwarancji 100% eliminacji każdego błędu F1.
- **Mikro-Hotfix `12.2.1a` (`d16b869`):** usunięcie fałszywych alarmów `BUG #1` w `_detect_polish_typo_anomaly` (usunięcie pętli powtórzeń sylabowych i nieużywanej stałej `_VALID_REPEATED_SYLLABLE_PREFIXES` na rzecz 3 bezkolizyjnych reguł: brak false positives dla rzeczowników `-nienie`, `lilie`/`Szszsz`, imion z powtórzoną sylabą + wykluczenie `is_sign`) oraz `BUG #2` w `_detect_official_announcement_line` / `_score_phase2_editorial_risk` (usunięcie `new students` ze wzorca scoringowego `_EN_OFFICIAL_ANNOUNCEMENT_SCORE_RE` oraz izolacja `not item.get("is_sign")`).
- **Testy i bramki CI/CD:** [test_standard_12_2_1.py](tests/test_standard_12_2_1.py) (**7 / 7 PASSED**), regresja `11.2.23..12.2.1 + test_translator` (**96 / 96 PASSED**), `tests/` (**529 / 529 PASSED**), `test_system.py` (**70 passed, 154 deselected**), `4/4` bramki (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`), `check_z16_lock.ps1 -BaseRef "53751a4..d16b869"` (`PASS`), `audit_diff.ps1` (`VICTORY CONFIRMED`) oraz raport [Raport_wdrozenia_12.2.1.md](Artefakty/Raport_wdrozenia_12.2.1.md).

---

### 🔹 ARB-085 / INC-AVT-083 — Mikro-Hotfix 12.2.2 (`Obserwowalność Loggera U1–U8` — `0.00 PLN`, `0 B` diff Z16) + `12.2.2a`
- **Data wdrożenia:** `2026-11-27` (baza startowa: `d16b869` / `12.2.1 + 12.2.1a`; `2` atomowe commity: `193810f` `[1/2]` + `2611a3a` `[2/2]`, oraz Mikro-Hotfix `12.2.2a` (`HEAD`); status **`CERTIFIED IN TESTS / AWAITING AUDIT`**)
- **Zakres i izolacja (`0 B` diffu w `d16b869..HEAD`):**
  - Wyłącznie `6` plików: [pipeline_logger.py](pipeline_logger.py), [translator.py](translator.py), [verify_f2_consolidation_ab.py](tools/verify_f2_consolidation_ab.py), [test_standard_12_2_2.py](tests/test_standard_12_2_2.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.2.2.md](Artefakty/Raport_wdrozenia_12.2.2.md).
  - Bezwzględne `0 B` diffu na wszystkich `30` plikach Z16 (świadoma decyzja Operatora: brak `Z16-amendment #17` — `thoughts` logujemy wyłącznie w F1 w `translator.py`, bez edycji `verifier.py` i `pricing_guard.py`), `scene_discourse.py`, `series_memory.py`, `profiler.py`, `sign_detector.py` oraz `translator.py:_resolve_line_addressee`. Zero zmian w promptach i wynikach tłumaczenia.
- **Wdrożone usprawnienia obserwowalności (`U1–U8`):**
  1. **`U1` (`translator.py`, `pipeline_logger.py`):** `_score_phase2_editorial_risk_detailed` + delegacja `_score_phase2_editorial_risk`; annotacja in-place w `_select_hydrogen_phase2_candidates` (`f2_score`, `f2_score_reasons`, `f2_selected`, `f2_not_selected_reason` = `None` / `"score_zero"` / `"below_batch_cap"` / `"evicted_for_a1_pair"`, `f2_batch_p90`, `f2_batch_cap`) przekazywana do `line_evolution` i `f2_selection_summary` w `phase2_verifier`.
  2. **`U2` (`pipeline_logger.py`, `translator.py`):** `_prepare_batch_prompt` zapisuje `last_f1_rendered_characters`; `phase1_batch` loguje `line_ids`, `focused_rules`, `locked_glossary_count`, `rendered_characters`; `phase2_verifier` (oba tryby: `1:1` i skonsolidowany) loguje mapę `line_ids` (`local->orig`), `focused_rules`, `locked_glossary_count`, `rendered_characters`; `_extract_line_observability_meta` wypełnia `notes_meta` (`a1_pair_tag`, `a3_tv_hint`, `c1_neighbors`, `obs13c_target_conf`, `obs13c_suppressed`, `scene_tone`) wraz z `batch_id`, `local_id`, `style`, `is_sign`, `is_song`, `is_internal_monologue` w `line_evolution`.
  3. **`U3` (`translator.py`, `pipeline_logger.py`):** zapis surowego `f2_raw_pl`, `f2_changes_made` oraz listy aktywnych etapów `post_f2_fixes` (`italic_style_strip`, `radio_impersonal`, `obs19_trailing_period`, `a5_numeric_expansion`, `locked_glossary_enforce`, `a1_split_pair_guard`); przechwycenie `sign_detector_events` oraz snapshotu przed/po `EpisodeQualityGate` (`eqg_diffs`, `avt_metrics["ass_events_count"]`) w `quality_gate_pricing`.
  4. **`U4` (`pipeline_logger.py`, `translator.py`):** opcjonalny `batch_id` w `log_acoustics_and_whisper` (również w nagłówku `full_trace.log`) oraz zastąpienie martwego `whisper_disambiguation` w `line_evolution` złożeniem `speaker_voice | prosody | pragmatic_register`.
  5. **`U5` (`pipeline_logger.py`, `translator.py`):** dodanie `thoughts` obok `output` w `last_batch_token_usage` F1 (bez zmiany `output` dla `PricingGuard`), `runtime_meta` (`git_head`, `consolidate_f2`, `resumed_from_checkpoint`) w `log_cli_init`, metoda `log_budget_audit` (`stage="budget_audit"`, wspólny helper `_emit_budget_audit` dla `INIT`, `ZERO_CACHE_LEAN`, `ACTIVE`, `PARTIAL_HIT`, `BYPASS`, `WARN`, `HALT` przed `os._exit(1)` oraz `CHECKPOINT_RESUME`) oraz atomowy zapis `.checkpoint.json` (`_write_json_atomic` przez `.tmp` + `fsync` + `os.replace`).
  6. **`U6` (`pipeline_logger.py`, `translator.py`):** `locked_glossary` i `ram_sanitization_notes` w `log_series_bible`.
  7. **`U7` (`translator.py`, `pipeline_logger.py`):** `model_dump(exclude_none=True)` dla `phase1_batch` (`~40%` mniej pól `null`) oraz `_io_error_count` + `_handle_io_error` (jednorazowe `logger.warning`, tryb fail-safe, 100% wstecznej kompatybilności sygnatur `= None`).
  8. **`U8` (`tools/verify_f2_consolidation_ab.py`):** usunięcie błędu `off-by-one` (`(lid - first_id) + 1`) w `load_phase2_items_from_events` dla luk kompresji FBF: wykorzystanie `p1_payload["line_ids"]` w nowych logach oraz `enumerate(present_lids, 1)` w starszych logach (zweryfikowane offline w `logs/` na paczce z brakującym `ID 71`: `orig_idx=70 -> local_id=13`, `orig_idx=72 -> local_id=14`), plus bezpośredni odczyt `is_sign`/`is_song`/`batch_id`/`local_id`/`f2_score`/`notes_meta` z `line_evolution`.
- **Mikro-Hotfix `12.2.2a` (`HEAD` — `BUG #1 w U2`):** usunięto utratę tagów `A-1` i `C-1` między płytką kopią w `_select_hydrogen_phase2_candidates` a `log_line_evolution` (synchronizacja `f2_effective_notes` z `selected_copies` z powrotem do `pass1_items` bez nadpisywania bazowego `orig_it["notes"]`) oraz rozszerzono `_extract_line_observability_meta` o łączenie `notes` + `f2_effective_notes`, wielopasowe dopasowanie `a1_pair_tag` (`re.findall` z deduplikacją) i dopasowanie realnych tagów `[Poprzednia #... (read-only...)]` / `[Następna #... (read-only...)]` obok `[Kontekst sąsiedni...]` (`c1_neighbors`).
- **Testy, replay offline i bramki CI/CD (`12.2.2 + 12.2.2a`):** [test_standard_12_2_2.py](tests/test_standard_12_2_2.py) (**9 / 9 PASSED**), regresja `12.2.x + flight_recorder` (**32 / 32 PASSED**), pełny `tests/` (**538 / 538 PASSED**), `test_system.py` (**70 passed, 154 deselected**), `4/4` bramki (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`), `check_z16_lock.ps1 -BaseRef "d16b869..HEAD"` (`PASS`), `audit_diff.ps1 -BaseRef "2611a3a"` (`VICTORY CONFIRMED`) oraz raport [Raport_wdrozenia_12.2.2.md](Artefakty/Raport_wdrozenia_12.2.2.md).

---

### 🔹 ARB-086 / INC-AVT-084 — Standard 12.2.3 (`Q1 + Q3 + Q4 + Q2 Faza 1 Opt-In Flex` — `0.00 PLN`, `0 B` diff Z16) + `12.2.3a`
- **Data wdrożenia:** `2026-11-28` (baza startowa: `21d64c3` / `12.2.2 + 12.2.2a`; commity `58ef381` `[1/5]`, `90edb34` `[2/5]`, `1229bb9` `[3/5]`, `fc61e5e` `[4/5]`, `0f2c60b` `12.2.3a` + docs `[5/5]`; status **`VICTORY CONFIRMED`**)
- **Zakres i izolacja (`0 B` diffu Z16 i `DEF-02` w `21d64c3..HEAD`):**
  - Wyłącznie `7` dozwolonych plików: [translator.py](translator.py), [model_resolver.py](model_resolver.py), [profiler.py](profiler.py), [sign_detector.py](sign_detector.py), [test_standard_12_2_3.py](tests/test_standard_12_2_3.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.2.3.md](Artefakty/Raport_wdrozenia_12.2.3.md).
  - Bezwzględne `0 B` diffu we wszystkich `30` plikach Z16 (w tym `verifier.py` i `pricing_guard.py`), `scene_discourse.py`, `pipeline_logger.py`, `series_memory.py`, `tools/verify_f2_consolidation_ab.py` oraz `translator.py:_resolve_line_addressee`.
- **Wdrożone mechanizmy (`Q1 + Q3 + Q4 + Q2 Faza 1 + 12.2.3a`):**
  1. **`Q1` (`translator.py`):** `_compute_adaptive_f2_episode_cap(total_lines, base_cap=115, max_cap=170, target_ratio=0.32)` skaluje sufit selektora F2 proporcjonalnie do długości odcinka (`115` dla `<= 360` linii -> płynnie do `170` dla `>= 532` linii); `_process_phase1_only` zapisuje `total_lines`, a `_process_phase2_only` oraz `_consolidate_phase2_batches` przekazują adaptacyjny sufit przy zachowaniu domyślnego `episode_line_cap=115` w `_select_hydrogen_phase2_candidates`.
  2. **`Q3` + `12.2.3a` (`translator.py`):** `_score_phase2_editorial_risk` (współdzielone z `_score_phase2_editorial_risk_detailed`) wylicza `cps_val` z `cps` lub `len(vis_cps)/dur_s` i nadaje priorytet `cps_extreme:+60` przy `not is_sign and cps_val > 25.0` (omijając karę `trivial_short`). Suplement `12.2.3a` (`0f2c60b`) chroni złożone wielowyrazowe plansze ekranowe (`is_sign and word_cnt >= 10 and len(en) >= 75`) wagą `long_sign_banner:+60`, dzięki czemu nie są wypierane przez szybkie dialogi `> 25 CPS` przy zachowaniu `score == 0` dla krótkich napisów ekranowych.
  3. **`Q4` (`translator.py`):** `_is_speaker_change_lowercase` rozpoznaje zbiór pustych/nieznanych mówców (`{"", "unknown", "/", "postać"}`) i w przypadku braku pary znanych mówców aktywuje strażnika wielkiej litery po pauzie scenicznej `gap_ms >= 3500` (z zachowaniem odporności na brak cięcia `< 3500 ms`, tagi ASS i wielokropek).
  4. **`Q2` Faza 1 (`model_resolver.py`, `translator.py`, `profiler.py`, `sign_detector.py`):** opt-in `AVT_SERVICE_TIER` (`resolve_service_tier` domyślnie `"standard"`; `"flex"` nakładane przez `apply_service_tier_to_config` z ustawieniem `service_tier="flex"` oraz nagłówka `X-Gemini-Service-Tier: flex` w SDK `GenerateContentConfig`, plus telemetryczny parser `extract_response_service_tier_header`). Przy `2` kolejnych błędach przejściowych `503/timeout` w trybie `flex` wszystkie `3` moduły F1 (`_call_gemini_with_retry`, `EpisodeProfiler.profile_episode`, `VisualSignDetector.detect_signs_in_gaps`) przechodzą deterministycznie na `"standard"` **na tym samym modelu Hydrogen** przed jakimkolwiek fallbackiem do Flash; `log_cli_init` oraz `last_batch_token_usage` rejestrują `service_tier` i opcjonalny `response_service_tier_header`.
- **Testy, replay offline i bramki CI/CD (`12.2.3 + 12.2.3a`):** [test_standard_12_2_3.py](tests/test_standard_12_2_3.py) (**6 / 6 PASSED**), regresja `12.x + translator + profiler` (**165 passed in 73.92s**), pełny `tests/` (**544 passed in 246.25s**), `test_system.py` (**70 passed, 154 deselected in 22.49s**), offline replay `Q1/Q3/Q4` na logach w `logs/` (`489` linii -> `adaptive_cap=156`, `3` linie `cps>25`, `1` linia `Q4`; `386` linii -> `adaptive_cap=123`; `326–361` linii -> `115`), `4/4` bramki (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`), `check_z16_lock.ps1 -BaseRef "21d64c3..HEAD"` (`PASS`), `audit_diff.ps1 -BaseRef "21d64c3"` (`VICTORY CONFIRMED`) oraz raport [Raport_wdrozenia_12.2.3.md](Artefakty/Raport_wdrozenia_12.2.3.md).

---

### 🔹 ARB-087 / INC-AVT-085 — Standard 12.2.4 (`S2` Flex dla F2 + `PricingGuard` Flex `0.5x` + autoryzowany `Z16-amendment #17` — `0.00 PLN`)
- **Data wdrożenia:** `2026-11-28` (baza startowa: `de8efcd` / `12.2.3 + 12.2.3a`; commity: `c30f5d0` `[1/4]`, `a8cbb3c` `[2/4]`, `67e50f9` `[3/4]`, `84a431b` `[4/4]`; status **`CLOSED — PASS`** — Spend Google Cloud potwierdzony `2,55 PLN` netto w szczycie `-32,5%` oraz `2,69 PLN` poza szczytem `-48,0%`, `9/9` Flex F2 w *Chii Fuyo - 08*)
- **Zakres, autoryzacja `Z16-amendment #17` i izolacja (`de8efcd..HEAD`):**
  - Wyłącznie `6` dozwolonych plików: [verifier.py](verifier.py) (`Z16-amendment #17`, ściśle wewnątrz `verify_batch` `L1053–1340`), [pricing_guard.py](pricing_guard.py) (`Z16-amendment #17`, ściśle wewnątrz `calculate_actual_cost_breakdown` `L317–413`), [translator.py](translator.py) (`flex_*` w `_call_gemini_with_retry`, `_compute_session_net_pln` i odtwarzaniu checkpointu), [test_standard_12_2_4.py](tests/test_standard_12_2_4.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.2.4.md](Artefakty/Raport_wdrozenia_12.2.4.md).
  - Bezwzględne `0 B` diffu na pozostałych `28` plikach Z16 (w tym `avt_linter.py`, `client_factory.py`, `rules.py`, `test_system.py`, `verify_purity.py`, `main.py`, `context_cache.py`, `.onomastic_lexicon.json`, `20` plików `*_bible.json`), `scene_discourse.py`, `model_resolver.py`, `pipeline_logger.py`, `profiler.py`, `sign_detector.py`, `series_memory.py`, `tools/verify_f2_consolidation_ab.py` oraz `translator.py:_resolve_line_addressee`.
- **Rozstrzygnięcia i zamknięcia prac (`12.2.3` → `12.2.4`):**
  - **`Q2` Faza 1 (`CLOSED — PASS`):** opt-in Flex w F1 potwierdzony rachunkiem Google Cloud (`3,17 PLN` netto wobec `4,21 PLN` w trybie standardowym, `-45,7%` F1).
  - **`R1` (`CLOSED — REJECT`):** eksperyment odrzucony na twardych danych (`Recall 20%` przy `FPR 9,99%`, silny bias anty-AVT).
- **Wdrożone mechanizmy (`S2`):**
  1. **`verifier.py` (`Z16-amendment #17`, `L1053–1340`):** `verify_batch` odczytuje `resolve_service_tier()`, aplikuje `apply_service_tier_to_config`, odczytuje opcjonalny nagłówek `extract_response_service_tier_header`, ustawia `last_batch_token_usage["service_tier"]` (także przy braku `usage_metadata`) i akumuluje `flex_prompt`/`flex_cached`/`flex_output` w `current_episode_tokens` (przez `.get(..., 0)`) dla paczek wykonanych na `flex`. W razie `2` kolejnych `503` lub `TimeoutError`/`_cf.TimeoutError` w trybie `flex` bezpiecznik przechodzi deterministycznie na `"standard"` na tym samym Hydrogen przed jakimkolwiek fallbackiem do `gemini-3.8-flash` (z guardem `active_service_tier != "flex"`).
  2. **`pricing_guard.py` (`Z16-amendment #17`, `L317–413`):** wewnątrz `calculate_actual_cost_breakdown` lokalne `_resolve_model_rate` + `_calc_phase_cost_usd` rozdzielają tokeny na część `flex` (mnożnik `0.5`) i `standard` (`1.0`) dla pod-liczników `flex_*` oraz flagi `service_tier="flex"`, zachowując 100% zgodności wstecznej bez utraty rozbicia oszczędności w trybie mieszanym (`standard_net_pln` vs `net_pln`).
  3. **`translator.py` (poza Z16):** F1 akumuluje `flex_prompt`/`flex_cached`/`flex_output` przy `effective_tier == "flex"`; `_compute_session_net_pln` przekazuje delty `flex_*` do `PricingGuard`; odtwarzanie checkpointu odczytuje i ustawia w `_checkpoint_baseline_f1/f2` wszystkie `6` liczników (z zachowaniem zgodności ze starymi checkpointami).
- **Rejestr obserwacji produkcyjnych z `12.2.4` (`0` otwartych — wszystkie domknięte w `12.2.6`):**
  * **`OBS-25` (`CLOSED — ACCEPTED RISK` w `12.2.6`):** licznik `attempt` po fallbacku `flex → standard` przy `1` kluczu API (`2` klucze na produkcji → pełne `2` próby `standard`; naprawa wymagałaby `Z16-amendment #18` na `verifier.py`; reopen wyłącznie przy zejściu do `1` klucza API).
  * **`OBS-26` (`FIXED IN 12.2.6 / AWAITING AUDIT`):** mieszane linie dwugłosowe `♪` + dialog mówiony pomijane wcześniej w całości przez `is_song_line`.
  * **`OBS-27` (`FIXED IN 12.2.6 / AWAITING AUDIT`):** historyczne wpisy `MALE` (`quality_gate` / `EpisodeQualityGate`) w pamięci `SeriesBible` nadpisywane w RAM zweryfikowanymi metadanymi `AniList` (`0 B` diffu w `*_bible.json`).
- **Testy, audyt 5 warstw i bramki CI/CD (`12.2.4`):** [test_standard_12_2_4.py](tests/test_standard_12_2_4.py) (**5 / 5 PASSED**), pakiet kontrolny `12.2.4 + 12.2.3 + verifier + context_cache + translator` (**126 passed in 66.45s**), pełny `tests/` (**549 passed, 1 pre-existing warning in 260.46s**), `test_system.py` fast (**70 passed, 154 deselected in 22.12s**), `5/5` pułapek `Z16-P1..P5` PASS offline, `4/4` bramki (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`), `check_z16_lock.ps1 -BaseRef "de8efcd..HEAD" -AllowZ16Amendment "verifier.py:1053-1340","pricing_guard.py:317-413"` (`PASS`), `audit_diff.ps1 -BaseRef "de8efcd"` (`VICTORY CONFIRMED`) oraz [Raport_wdrozenia_12.2.4.md](Artefakty/Raport_wdrozenia_12.2.4.md).

---

### 🔹 ARB-088 / INC-AVT-086 — Standard 12.2.5 (`OBS-28` + `OBS-07` + `librosa.pyin` + E4-bis + E3 — `0.00 PLN`, `0 B` diff Z16)
- **Data wdrożenia:** `2026-11-28` (baza startowa: `8be87d6` / `12.2.4 + README`; łańcuch `5` atomowych commitów: `69a2a5a` `[1/5]`, `e3a4e16` `[2/5]`, `5866f77` `[3/5]`, `68924d9` `[4/5]`, `d7ea310` `[5/5]`; status **`CLOSED — ACCEPT`** — *Chii Fuyo - 08* `FULL PRODUCTION PASS`: `448/448` linii, `0` błędów płci, `0` CPL/CPS, `1` czysty niski ton F0 z `librosa.pyin`)
- **Zakres i bezwzględna izolacja Z16 (`8be87d6..d7ea310`):**
  - Wyłącznie `7` dozwolonych plików: [speaker_diarizer.py](speaker_diarizer.py), [profiler.py](profiler.py), [translator.py](translator.py), [pipeline_logger.py](pipeline_logger.py), [test_standard_12_2_5.py](tests/test_standard_12_2_5.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.2.5.md](Artefakty/Raport_wdrozenia_12.2.5.md).
  - Bezwzględne `0 B` diffu na **wszystkich `30` plikach chronionych Z16** (bez jakiegokolwiek `-AllowZ16Amendment`!), `scene_discourse.py` (`DEF-02`), `translator.py:_resolve_line_addressee`, `model_resolver.py`, `series_memory.py`, `sign_detector.py`, `metadata.py` oraz `README.md`.
- **Wdrożone mechanizmy (`E4-bis.1..4`, `OBS-28`, `OBS-07`, `E3`, `E1`, `E2 REJECT`):**
  1. **`E4-bis.3` ([speaker_diarizer.py](speaker_diarizer.py)):** `SpeakerVoiceClassifier.estimate_pitch_f0` zastępuje surową autokorelację (łapiącą bas BGM jako fałszywe `~80 Hz` na głosach kobiecych) delegacją do certyfikowanego `EpistemicAudioTriangulator.estimate_f0_pyin` (`librosa.pyin`, `voiced_flag == True`, `voiced_prob >= 0.60`, `min_voiced_frames=25`, dyspersja `IQR/median > 0.35 and std > 50 Hz`, cięcie klipu `<= 4.0 s`); brak powrotu do starej autokorelacji przy `None`.
  2. **`E4-bis.2` ([profiler.py](profiler.py)):** `EpisodeProfiler.reconcile_prepass_with_p0` zlicza `unverified_count` dla uczestników bez zweryfikowanego `MALE`/`FEMALE` w `SeriesBible` (zeruje `female_only_scene=False` / `male_only_scene=False` przy `unverified_count > 0`, zachowując kompatybilność dla `characters_present=[]`); prompt `profile_episode` (Sekcja `8` i `20`) wyklucza `female_only_scene: true` przy udziale nieznanych głosów zza kadru lub mówiących bytów nieludzkich.
  3. **`E4-bis.1 / OBS-28` ([translator.py](translator.py)):** dla anonimowych linii (`raw_actor=""` lub kategoria generyczna) w `_prepare_batch_prompt` i `_process_phase1_only` nie przekazuje `scene_female_only=True` ani `episode_profiler` z wymuszeniem P0 do `arbitrate_event_telemetry`; w `_arbitrate_speaker_gender` usunięto ślepą promocję `episode_scene_genders` do `canonical_gender` przy aktywnym pipeline audio/Whisper (`UNKNOWN` + `"[TELEMETRIA: anonimowy_mówca=decyzja_llm_audio_wizja]"` przy zachowaniu wstecznej zgodności dla legacy wywołań z `speaker_tags is None` w `test_system.py:7729/7898` oraz `Grupa_1os_lm: NON_VIRILE` dla scen kobiecych).
  4. **`OBS-07` ([translator.py](translator.py)):** dodano `Z1`-pure `_is_nonhuman_speaker_label` z rozbijaniem CamelCase i normalizacją NFKD (zbiór `38+` generycznych tokenów bytów nieludzkich); niezweryfikowane byty nieludzkie pomijają słowniki `INHERENT_MALE_NOUNS` / `allow_generic_nouns`, blokują feminizację z wysokiego `F0` oraz weto Filar CLXXIV (zachowując twarde `F0 <= 135 Hz` i Whisper `ore/boku/atashi`), przy braku P0 i wysokiego `F0` zwracają `"UNKNOWN"` (`"nonhuman_deferred"`, `"[TELEMETRIA: byt_nieludzki=decyzja_llm_głos_kontekst]"`). Kanoniczne rekordy P0 w `SeriesBible` zachowują pełną ochronę.
  5. **`E3` ([translator.py](translator.py)):** `_append_phase1_nonhuman_and_unknown_voice_rule` dopisuje regułę `[BYTY NIELUDZKIE I NIEZNANE GŁOSY]` do `focused_rules_str` wyłącznie wtedy, gdy paczka F1 zawiera linię anonimową lub byt nieludzki spoza napisów.
  6. **`E4-bis.4` ([pipeline_logger.py](pipeline_logger.py), [translator.py](translator.py)):** `log_line_evolution` zapisuje opcjonalne `raw_actor` (etykieta z kolumny `Name` źródłowego `.ass` sprzed F1) i deterministyczne `speaker_gender_source` (`p0_bible`, `scene_female_only`, `f0_audio`, `whisper_marker`, `f1_draft`, `collective_shield`, `nonhuman_deferred`, `anonymous_deferred`, `sign`, `none`); `log_scene_discourse` zapisuje `episode_scene_genders_summary` (`total_events`, `female`, `male`, `unknown`, `anonymous_lines`, `anonymous_ratio`).
- **Status rejestru i decyzje operacyjne `12.2.5`:**
  - **`OBS-28`:** `FIXED IN 12.2.5 / CLOSED` (zamknięcie wymuszania `FEMININE` na anonimowych liniach `raw_actor=""` z flagi `female_only_scene`, potwierdzone produkcyjnie w *Chii Fuyo - 08*).
  - **`OBS-07`:** `FIXED IN 12.2.5 / CLOSED` (zamknięcie wymuszania `FEMININE` na niezweryfikowanych bytach nieludzkich z wysokim `F0`).
  - **`E1` (`ACTIVATE — Protokół Audytowy`):** aktywacja monitorowania `anonymous_ratio` w `episode_scene_genders_summary` oraz `raw_actor` / `speaker_gender_source` w `events.jsonl` jako deterministycznego sygnału ostrzegawczego dla odcinków z nieopisanym skryptem `.ass`.
  - **`E2` (`REJECT na teraz`):** deterministyczny gate `F0 < 135 Hz` w `avt_linter.py` (wymagałby `Z16-amendment #18`).
- **Testy, offline replay (`0.00 PLN`) i bramki CI/CD (`12.2.5`):**
  - [test_standard_12_2_5.py](tests/test_standard_12_2_5.py): **`6 / 6 PASSED`** (`8.42s`); pakiet kontrolny (`12.2.5 + profiler + discourse + translator + flight_recorder + 12.2.0 + 12.2.2`): **`188 / 188 PASSED`** (`61.43s`); pełny `tests/`: **`555 / 555 PASSED`** (`265.95s`); `test_system.py` fast: **`70 passed, 154 deselected`** (`23.25s`); testy slow `test_system.py` sekcji `6.2`: **`3 passed, 2 pre-existing slow failures`** (sekcja `L7865–7905`, `test_prosody_and_diarizer`, `test_holistic_scene_diarization...`, `test_global_default_parameter...` `PASS`); `4/4` bramki CI/CD (`12/12`, `8/8`, `12/12`, `15/15`); replay offline `4` serii (`MGRP S01E08`, `Chii Fuyo-06`, `Sasaki S2-08`, `Hyouken S2-08`) oraz raport [Raport_wdrozenia_12.2.5.md](Artefakty/Raport_wdrozenia_12.2.5.md).

---

### 🔹 ARB-089 / INC-AVT-087 — Standard 12.2.6 (Domknięcie Rejestru Otwartego: `OBS-26`, `OBS-27`, `OBS-29`, `OBS-30`, `OBS-31`, `OBS-33` + zamknięcie `OBS-25` / `OBS-32` oraz mapy `12.x` — `0.00 PLN`, `0 B` diff Z16)
- **Data wdrożenia:** `2026-11-28` (baza startowa: `d7ea310` / `12.2.5`; łańcuch `4` atomowych commitów: `60590e9` `[1/4]`, `68a0c5c` `[2/4]`, `0e3ccd6` `[3/4]`, `HEAD` `[4/4]`; status **`CERTIFIED IN TESTS / AWAITING AUDIT`**; mapa `12.x` **`CLOSED — ACCEPT`**, `0` otwartych obserwacji w rejestrze `OBS-25..33`).
- **Zakres i bezwzględna izolacja Z16 (`d7ea310..HEAD`):**
  - Wyłącznie `7` dozwolonych plików: [series_memory.py](series_memory.py), [whisper_disambiguator.py](whisper_disambiguator.py), [translator.py](translator.py), [test_standard_12_2_6.py](tests/test_standard_12_2_6.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md), [Raport_wdrozenia_12.2.5.md](Artefakty/Raport_wdrozenia_12.2.5.md) oraz [Raport_wdrozenia_12.2.6.md](Artefakty/Raport_wdrozenia_12.2.6.md).
  - Bezwzględne `0 B` diffu na **wszystkich `30` plikach chronionych Z16** (bez jakiegokolwiek `-AllowZ16Amendment`!), `scene_discourse.py` (`DEF-02` — bez `-AllowSceneDiscourse`), `translator.py:_resolve_line_addressee`, `speaker_diarizer.py`, `profiler.py`, `pipeline_logger.py`, `model_resolver.py`, `sign_detector.py`, `metadata.py`, `README.md` oraz wszystkich `20` plikach `series_memory/*_bible.json` na dysku.
- **Wdrożone mechanizmy (`OBS-26`, `OBS-27`, `OBS-29`, `OBS-30`, `OBS-31`, `OBS-33`):**
  1. **`OBS-27` ([series_memory.py](series_memory.py)):** W `synchronize_from_metadata_and_profile` rozpoznanie zarówno `"source": "quality_gate"`, jak i rekordów bez `"source"` z opisem `EpisodeQualityGate` (jak w bazie *MGRP*), wraz z normalizacją `gender_raw` / `gender` (`Female`/`Male`/`kobieta`/`mężczyzna`) z `metadata.py`, dzięki czemu zweryfikowana płeć `AniList` nadpisuje błędne wpisy `quality_gate` w pamięci RAM (`source="anilist"`, `confidence=0.95`, `priority="P0"`), nie dotykając rekordów kanonicznych `source == "anilist"` ani plików na dysku (`0 B` Z16). Ponadto `_reconcile_registry_gender_in_memory` chroni zweryfikowane rekordy `source == "anilist"` przed nadpisaniem przestarzałym tagiem relacji (`Nokkochan -> Magical Daisy`) i w zamian wyrównuje tag relacji w RAM do płci z `AniList`.
  2. **`OBS-26` ([translator.py](translator.py)):** W `is_song_line` wykrywanie mieszanego dwugłosu z myślnikami dialogowymi (`len(rows) >= 2`, każdy wiersz po tagach `{...}` zaczyna się od `-`/`–`/`—`, co najmniej jeden wiersz nie zawiera symbolu muzycznego `♪`/`♫`/`🎶`/`♬`) → zwraca `False`, odblokowując F1/F2, eksport i pomijając automatyczne owijanie `♪ ... ♪` (`ASS#138–139`), przy zachowaniu `True` dla czystych OP/ED (1-wierszowych, wielowierszowych bez myślników, duetów `♪`+`♪` oraz stylów `OP/ED/Song/Karaoke`).
  3. **`OBS-29` ([translator.py](translator.py)):** Dodano czystą funkcję `_capitalize_leading_dialogue_char(text)` oraz stan `dropped_prev_clutter` w pętli eksportu `final_subs.events` po `is_isolated_paralinguistic_clutter` — kapitalizacja pierwszej małej litery następnej zachowanej linii dialogowej po opcjonalnych tagach ASS `{...}`, białych znakach i myślniku `- `, z ochroną wielokropków (`...` i `…`).
  4. **`OBS-31` ([translator.py](translator.py)):** W `_is_speaker_change_lowercase` helper `_resolve_spk` uwzględnia kolejno `speaker_name`, `speaker`, `actor`, `raw_actor` (z pominięciem `_UNKNOWN_SPK`), a przy nieznanym mówcy obliczana jest **znakowa** różnica `signed_gap_ms` (wyzwalanie przy `signed_gap_ms >= 3500` lub nakładce `signed_gap_ms <= -300`).
  5. **`OBS-33` ([whisper_disambiguator.py](whisper_disambiguator.py), [translator.py](translator.py)):**
     - W `WhisperDisambiguator` zastąpiono podciągowe `m in jp_lower` dla `FEMALE_SENTENCE_PARTICLES` / `MALE_SENTENCE_PARTICLES` metodą `_match_sentence_final_particle` kotwiczoną wyłącznie na końcu frazy/zdania/klauzuli (`のように`, `のことを`, `わかる`, `watashi`, `sekai` nigdy nie dają fałszywego trafienia; końcowozdaniowe `わよ！`, `かしら。`, `のよ`, `だぞ！`, `ぜ` zachowują `100%` czułości).
     - W `translator.py`: `_actor_has_verified_gender` wymaga jawnego `MALE`/`FEMALE` (nie ustawia `has_named_rec=True` dla wpisów `UNKNOWN` typu `ELDER A` / `OLD PERSON`); w `_prepare_batch_prompt` (`L5702+`) i `_process_phase1_only` (`L7083+`) dla aktora bez płci `MALE`/`FEMALE` w aktywnej sekwencji `dramatic_sequences` z `female_only_scene=False` nie przekazuje `scene_female_only=True`; w `_record_batch_results` blokuje nadpisanie `episode_scene_genders` przez `infer_scene_cast_from_text` wewnątrz sekwencji mieszanych; w `_arbitrate_speaker_gender` + `_process_phase1_only` alert `prymat_akustyczny` mapuje wyłącznie na `whisper_marker` lub `f0_audio` zamiast fałszywego `p0_bible`.
  6. **`OBS-30` ([PROJECT_MEMORY.md](PROJECT_MEMORY.md), [Raport_wdrozenia_12.2.5.md](Artefakty/Raport_wdrozenia_12.2.5.md)):** Pełna synchronizacja metryk `12.2.4`/`12.2.5`/`12.2.6`, zamknięcia mapy `12.x` (`CLOSED — ACCEPT`) oraz korekta opisu odrzuconego `E2` (deterministyczny gate `F0 < 135 Hz` w `avt_linter.py` wymagający `Z16-amendment #18`).
- **Domknięty rejestr obserwacji `OBS-25..33` (`0` otwartych obserwacji):**
  - **`OBS-25`:** `CLOSED — ACCEPTED RISK` (`2` klucze na produkcji → pełne `2` próby `standard`; naprawa wymagałaby `Z16-amendment #18` na `verifier.py`; reopen wyłącznie przy zejściu do `1` klucza API).
  - **`OBS-26`:** `FIXED IN 12.2.6 / AWAITING AUDIT`
  - **`OBS-27`:** `FIXED IN 12.2.6 / AWAITING AUDIT`
  - **`OBS-29`:** `FIXED IN 12.2.6 / AWAITING AUDIT`
  - **`OBS-30`:** `FIXED IN 12.2.6 / AWAITING AUDIT`
  - **`OBS-31`:** `FIXED IN 12.2.6 / AWAITING AUDIT`
  - **`OBS-32`:** `CLOSED — WONTFIX` (jednorazowy wybór leksykalny LLM na linii obejrzanej przez `F2 score=210`; deterministyczne łatanie złamałoby `Z1`/`Z3`).
  - **`OBS-33`:** `FIXED IN 12.2.6 / AWAITING AUDIT`
- **Testy, offline replay (`0.00 PLN`) i bramki CI/CD (`12.2.6`):**
  - [test_standard_12_2_6.py](tests/test_standard_12_2_6.py): **`5 / 5 PASSED`** (`5.50s`); pełny katalog `tests/`: **`560 passed in 279.72s`** (`0 failed`); `test_system.py -m "not slow"`: **`70 passed, 153 deselected`** (+ `1` pre-existing `FAIL` `TEST 81` `test_batch_coalescence_ssot_prompt_and_cot_streamlining_guard @ L6394` wobec Z16-zamrożonego `verifier.py`); `4/4` bramki CI/CD PASS (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`); offline replay `4` serii (`MGRP S01E08`, `Chitose-kun - 07`, `Chii Fuyo - 08`, `Sasaki S2-08` & `Hyouken S2-08`) oraz raport [Raport_wdrozenia_12.2.6.md](Artefakty/Raport_wdrozenia_12.2.6.md).

---

### 🔹 ARB-090 / INC-AVT-088 — Standard 12.2.7 (Naprawa źródłowa `OBS-34..37` + `Z16-amendment #18` + `tools/audit_e1_gate.py` — `0.00 PLN`)
- **Data wdrożenia:** `2026-11-29` (baza startowa: `d9c18a1` / `12.2.6`; łańcuch `5` atomowych commitów: `0353b99` `[1/5]`, `8e5976e` `[2/5]`, `0562018` `[3/5]`, `9d2767d` `[4/5]`, `HEAD` `[5/5]`; status **`FIXED IN 12.2.7 / AWAITING AUDIT`**; wszystkie `4` obserwacje z audytu 5-warstwowego *Kusuriya no Hitorigoto - 56* usunięte u źródła → **`0`** otwartych obserwacji po audycie).
- **Zakres, autoryzacja `Z16-amendment #18` i izolacja (`d9c18a1..HEAD` — dokładnie `9` plików):**
  - Zmodyfikowane/utworzone pliki: [series_memory.py](series_memory.py), [glossary_manager.py](glossary_manager.py), [kusuriya_no_hitorigoto.json](manga_canon/kusuriya_no_hitorigoto.json), [translator.py](translator.py), [avt_linter.py](avt_linter.py) (**autoryzowany `Z16-amendment #18` — ściśle `L6701–6712`** wewnątrz `EpisodeQualityGate.normalize_ass_tags_and_sign_layout`; adnotacja: metoda `normalize_ass_tags_and_sign_layout` w `avt_linter.py` zdefiniowana jest w klasie `EpisodeQualityGate`), [audit_e1_gate.py](tools/audit_e1_gate.py) *(nowy)*, [test_standard_12_2_7.py](tests/test_standard_12_2_7.py) *(nowy)*, [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.2.7.md](Artefakty/Raport_wdrozenia_12.2.7.md) *(nowy)*.
  - Bezwzględne `0 B` diffu na pozostałych `29/30` plikach chronionych Z16 (w tym wszystkie `20/20` plików `series_memory/*_bible.json` na dysku), `scene_discourse.py` (`DEF-02`), `translator.py:_resolve_line_addressee`, oraz poza `L6701–6712` w `avt_linter.py`.
- **Wdrożone mechanizmy źródłowe (`OBS-34..37`, `Z16-amendment #18`, Faza 1 „Audyt Opcjonalny”):**
  1. **`OBS-35` ([series_memory.py](series_memory.py)):** Usunięto gender-biased `|^young\s+` z detekcji `is_confirmed_male`; w dziedziczeniu wariantów wiekowych `_AGE_STATE_PREFIXES` (`young, old, child, little, kid, teen, adult, elder, baby, past, młody, młoda, stary, stara`) zablokowano nadpisywanie płci bazowej postaci P0 przez prefiksowany wariant (`Young X -> X`) oraz dodano jednokierunkowe dziedziczenie `X (P0) -> <AgePrefix> X`; dopisano `"nałożnica"`, `"powiernica"`, `"małżonka"` do `FEMALE_TITLES`, logiki ról relacyjnych i `FEMALE_ROLE_NOUNS` z synchronizacją `grammatical_gender`.
  2. **`OBS-37` ([series_memory.py](series_memory.py)):** W operacji H2 (`0d` propagacja z `terminology`/`glossary`) zdefiniowano `_INSTITUTIONAL_TITLE_NOUNS`, zbudowano `locational_glossary_tokens`, zablokowano rejestrację fraz opisowych typu *„Pani `<Instytucji>`”* oraz odfiltrowano tokeny instytucjonalne/lokacyjne i byty spełniające `is_non_character_entity`, zachowując obsługę prawdziwych imion po tytule.
  3. **`OBS-34` ([glossary_manager.py](glossary_manager.py), [kusuriya_no_hitorigoto.json](manga_canon/kusuriya_no_hitorigoto.json)):** W `GlossaryManager.apply_deterministic_overrides` dodano systemowy `Honorific/Title Pleonasm & Case Guard` (`HONORIFIC_TITLE_PREFIX_STEMS`, `_NON_ADJECTIVAL_WORDS`, `_OBLIQUE_RELATIONAL_BEFORE`, `_OBLIQUE_PREPOSITIONS`) analizujący kontekst bezpośrednio przed dopasowaniem (także przez `\N` i `{...}`), co blokuje podwojenie tytułów i korupcję przypadków zależnych bez naruszania zwykłych zamian słownikowych. W kanonie *Kusuriya* przywrócono mapowanie tożsamościowe gołych imion oraz jawne klucze tytularne (`Consort/Empress/Lady/Concubine ...`).
  4. **`OBS-36B` ([translator.py](translator.py)):** Wydzielono czystą funkcję `_apply_sign_region_prefix` chroniącą oryginalne `\pos(...)`, `\move(...)`, `\org(...)` oraz jawne `\an[1-9]` przed nadpisaniem przez `{\an8}` przy eksporcie napisów ekranowych (`0 B` diffu w `_resolve_line_addressee`).
  5. **`OBS-36A` ([avt_linter.py](avt_linter.py), `Z16-amendment #18`, `L6701–6712`):** W `EpisodeQualityGate.normalize_ass_tags_and_sign_layout` płaski regex zastąpiono deterministycznym skanerem znakowym zliczającym głębokość nawiasów (`paren_depth == 0`) i zachowującym unikalne klucze `\t#idx` dla wielu animacji `\t(...)`, eliminując ucinanie zagnieżdżonego `\clip(...)` wewnątrz `\t(...)`.
  6. **Faza 1 planu „Audyt Opcjonalny” ([audit_e1_gate.py](tools/audit_e1_gate.py)):** Uruchomiono lokalną bramkę offline `evaluate_episode_e1(events_path, pl_path, en_path)` (`0.00 PLN`, `Z1`-pure, CLI `--events/--pl/--en/--json`, kody wyjścia `0=GREEN`, `2=AMBER-SPOT`, `1=RED`) obejmującą 9 reguł `RED` (w tym `DOUBLE_OR_BROKEN_TITLE`, `UNBALANCED_ASS_PARENS`, `PROFILER_BIBLE_GENDER_CONTRADICTION`, `GENDER_1P_MISMATCH`, `F0_FEMININE_CONFLICT`, `FLASH_FALLBACK`, `HIGH_ANONYMOUS_RATIO`, `HTML_TAG_LEAK`, `LINE_COUNT_MISMATCH`) oraz `AMBER-SPOT` (`CPL_OVER_42`, `CPS_OVER_22`, `ORPHAN_LINE_BREAK`, `BAD_ELLIPSIS`, `DOUBLE_NEWLINE`, `NONHUMAN_PERSONAL_FORM`, `MODERATE_ANONYMOUS_RATIO`).
- **Status rejestru obserwacji `OBS-34..37` (`0` otwartych po audycie):**
  - **`OBS-34`:** `FIXED IN 12.2.7 / AWAITING AUDIT`
  - **`OBS-35`:** `FIXED IN 12.2.7 / AWAITING AUDIT`
  - **`OBS-36A`:** `FIXED IN 12.2.7 / AWAITING AUDIT` (`Z16-amendment #18`)
  - **`OBS-36B`:** `FIXED IN 12.2.7 / AWAITING AUDIT`
  - **`OBS-37`:** `FIXED IN 12.2.7 / AWAITING AUDIT`
- **Aktualizacja `watch items` (`12.x-1..4`):**
  - **`12.x-1` (powiązany z `OBS-34` — pleonazmy i przypadki zależne w `glossary`):** `MITIGATED IN 12.2.7 / MONITOR` (systemowy guard w `GlossaryManager` + monitoring przez `DOUBLE_OR_BROKEN_TITLE` w `tools/audit_e1_gate.py`).
  - **`12.x-2`:** `CLOSED` (nie powtórzył się w audycie produkcyjnym).
  - **`12.x-3`:** `CLOSED` (nie powtórzył się w audycie produkcyjnym).
  - **`12.x-4` (`character_catchphrases` / `danger_lines_prescan` w F2):** `ACTIVE WATCH` (nadal monitorowany w kolejnych odcinkach).
- **Testy, offline replay (`0.00 PLN`) i bramki CI/CD (`12.2.7`):**
  - [test_standard_12_2_7.py](tests/test_standard_12_2_7.py): **`6 / 6 PASSED`** (`3.21s`); pełny katalog `tests/`: **`562 passed, 4 failed`** (wszystkie `562/562` testy kodu i nowych standardów PASS; `4 failed` w `tests/test_hygiene.py::test_t10_6_2_prompt_files_present` wynikają wyłącznie z pre-existing usunięcia plików `Artefakty/Prompt_10.2..10.5` w roboczym working tree); `test_system.py -m "not slow"`: **`70 passed, 153 deselected`** (+ `1` pre-existing `FAIL` `TEST 81` `test_batch_coalescence_ssot_prompt_and_cot_streamlining_guard @ L6394`); `4/4` bramki CI/CD PASS (`verify_purity.py` `12/12`, `verify_8_fixes.py` `8/8`, `verify_12_fixes.py` `12/12`, `verify_ultimate_pipeline.py` `15/15`); offline replay na *Kusuriya-56* (`OBS-34` `0/17` uszkodzeń / `0` CPL>42 / `0` CPS>22, `OBS-35/37` `Ah-Duo == FEMALE` / `Young Ah-Duo == FEMALE` / `0` fantomów `Domu`/`Werigrysu`, `OBS-36A/B` `ASS#1–2` zbalansowane & `ASS#54` zachowane `\an2\move(...)`, `audit_e1_gate.py`: stare artefakty *Kusuriya-56* → `RED` `exit=1` [`23 RED`, `2 AMBER-SPOT`], naprawiona replika *Kusuriya-56* w tmp → `GREEN` `exit=0` [`0 RED`, `0 AMBER-SPOT`], *Tensei Kizoku S3-10* → `AMBER-SPOT` `exit=2` [`1` flaga `ASS#364: 23.9 CPS`]) oraz [Raport_wdrozenia_12.2.7.md](Artefakty/Raport_wdrozenia_12.2.7.md).
- **Mikro-Hotfix `12.2.7a` (`8f545d8..HEAD` — zamknięcie `DEF-12.2.7-1` i `DEF-12.2.7-2`, `0.00 PLN`, `0 B` Z16):**
  * **Commity:** `a2bd8c8` `[1/2]` (`glossary_manager.py`, `tools/audit_e1_gate.py`, `tests/test_standard_12_2_7.py`) + `HEAD` `[2/2]` (`PROJECT_MEMORY.md`, `Artefakty/Raport_wdrozenia_12.2.7.md`) — `0 B` diffu na `30/30` plikach Z16, `scene_discourse.py`, `translator.py`, `series_memory.py` i `manga_canon/*.json`.
  * **`DEF-12.2.7-1` ([glossary_manager.py](glossary_manager.py)):** W `_sub_target(m)` pełna normalizacja `clean_before = re.sub(r"(?:\\[Nn]|\{[^}]*\})", " ", raw_before).rstrip()` zamiast odcinania wyłącznie końcowych znaczników, co eliminuje sklejanie `N` ze słowem tytułu po `\N` (np. `\NMałżonki`, `\NGenerała`, `{\i1}Małżonki`).
  * **`DEF-12.2.7-2` ([tools/audit_e1_gate.py](tools/audit_e1_gate.py)):** Sprawdzenie `F0_FEMININE_CONFLICT` zawężone ściśle do pierwszego segmentu mówcy (`first_seg = tel_upper.split("|", 1)[0]`, wymagane `"MÓWCA"/"MOWCA"` wraz z `"KOBIETA"/"FEMININE"/"FEMALE"`).
  * **Weryfikacja `12.2.7a`:** [test_standard_12_2_7.py](tests/test_standard_12_2_7.py) **`7/7 PASSED`** (`3.97s`); pełny `tests/` po przywróceniu historycznych plików `Artefakty/Prompt_10.2..10.5`: **`567 passed in 283.58s`** (**`0 failed`**); `4/4` bramki CI/CD PASS; `check_z16_lock.ps1 -BaseRef "8f545d8..HEAD"` (`PASS`) oraz `-BaseRef "d9c18a1..HEAD" -AllowZ16Amendment "avt_linter.py:6701-6712"` (`PASS`); `audit_diff.ps1 -BaseRef "8f545d8"` (`VICTORY CONFIRMED`); replay `OBS-34` z bare-name glosariuszem na `17` liniach *Kusuriya-56* (w tym `ID 28` `\NMałżonki Ah-Duo.`): **`0/17` uszkodzeń**; replay `audit_e1_gate.py`: *Kusuriya-56* → `RED`, *Tensei S3-10* → `AMBER-SPOT` (`1` flaga `ASS#364`), *Chitose-kun P2-07* (archiwalny log sprzed `12.2.5`) → **`0`** fałszywych `F0_FEMININE_CONFLICT` na liniach `Mówca: SAKU (MASCULINE) | Adresat: HARU (FEMININE)`.

### 🔹 ARB-091 / INC-AVT-089 — Standard 12.2.8 (Domknięcie całodomenowe `GAP-1..5` + `OBS-40` + `P1..P3` na bazie `910d736`, `0.00 PLN`, `0 B` Z16/DEF-02)
- **Data i baza:** `2026-11-30` | baza `910d736` (`Standard 12.2.7 + 12.2.7a`) | koszt API **`0.00 PLN`** | zamknięcie w `4` sekwencyjnych commitach (`0008cf0` `[1/4]`, `8866607` `[2/4]`, `bde67cb` `[3/4]`, `HEAD` `[4/4]`) na dokładnie `7` dozwolonych plikach.
- **Granice nienaruszalne (T1–T4):** bezwzględne **`0 B` diffu** względem `910d736` na wszystkich **`30/30` plikach Z16**, `scene_discourse.py`, metodzie `translator.py:_resolve_line_addressee`, wszystkich `20/20` plikach `series_memory/*_bible.json` oraz `manga_canon/*.json`.
- **Usunięcie luk źródłowych całodomenowo (`GAP-1..5` + `OBS-40` + `P1..P3`):**
  1. **`GAP-1 / OBS-34` ([glossary_manager.py](glossary_manager.py)):** Rozszerzono `Honorific/Title Pleonasm & Case Guard` o męski wołacz `panie|` oraz obsługę twardej spacji ASS `\h` obok `\N`/`\n` przy czyszczeniu tekstu przed nazwą własną.
  2. **`GAP-2 / OBS-35 + P1` ([series_memory.py](series_memory.py)):** Dodano `"future"`, `"przyszły"`, `"przyszła"` do `age_prefixes` oraz `_AGE_STATE_PREFIXES` (korekta zatrutych wariantów w przyszłym czasie wobec bazowego `P0`), a goły token `kid` został usunięty z wolnostojącego wzorca wieku i odizolowany wyłącznie jako konstrukcja posesywna (`'s kid`).
  3. **`GAP-3 / OBS-37` ([series_memory.py](series_memory.py)):** Zastąpiono statyczną listę rzeczowników instytucjonalnych skompilowanym `7`-przypadkowym matcherem rdzeni (`_INSTITUTIONAL_TITLE_RE`) w `H2`, blokującym fantomy w `CharacterRegistry` (fantasy, historyczne, szkolne, sci-fi/mecha, formy narzędnikowe/miejscownikowe) przy pełnej ochronie prawdziwych imion osobowych.
  4. **`GAP-4 / OBS-39 + P2` ([tools/audit_e1_gate.py](tools/audit_e1_gate.py)):** Przebudowano detekcję `F0_FEMININE_CONFLICT` na skanowanie segmentów `MÓWCA` niezależnie od kolejności w `[...]` z zachowaniem bezpiecznego fallbacku `P2` do aliasów `P0` z `series_bible` wyłącznie przy starych logach bez `speaker_gender_source`.
  5. **`GAP-5 / OBS-38` ([tools/audit_e1_gate.py](tools/audit_e1_gate.py)):** Bramka `LINE_COUNT_MISMATCH` uwzględnia teraz zamierzone redukcje odosobnionego szumu paralingwistycznego (`_CLUTTER_WORDS`, metryka `dropped_clutter_count`), nadal wykrywając rzeczywiste braki dialogów jako `RED`.
  6. **`OBS-40 + P3` ([translator.py](translator.py)):** W `_process_phase1_only` dodano wyliczanie `"pl_cps"`; w `_compute_item_pl_cps` oraz `_compute_obs40_cps_bonus` zapewniono priorytet dla linii dialogowych przekraczających `22.0 PL CPS` bez podwójnego sumowania z `cps_extreme`, z kontrolowanym nadmiarem `obs40_max_cap = min(hard_half_cap, episode_line_cap, batch_cap + 4)` (ochrona znaków ekranowych `is_sign`, par `A-1`, mówców `spk_ch` i budżetu) oraz adnotacją `[Kondensacja AVT: przekroczono 22 CPS]` wymuszającą skrót w F2.
- **Status rejestru obserwacji `OBS-34..40` (`0` otwartych):**
  - **`OBS-34` (`GAP-1`):** `CLOSED IN 12.2.8`
  - **`OBS-35` (`GAP-2`):** `CLOSED IN 12.2.8`
  - **`OBS-36A/B`:** `CLOSED` (`12.2.7`)
  - **`OBS-37` (`GAP-3`):** `CLOSED IN 12.2.8`
  - **`OBS-38` (`GAP-5`):** `CLOSED IN 12.2.8`
  - **`OBS-39` (`GAP-4`):** `CLOSED IN 12.2.8`
  - **`OBS-40`:** `CLOSED IN 12.2.8`
- **Weryfikacja i dowód całodomenowy (`0.00 PLN`):**
  - [test_standard_12_2_8.py](tests/test_standard_12_2_8.py): **`6/6 PASSED`**; pełny katalog `tests/`: **`573 passed in 259.27s`** (**`0 failed`**).
  - Dowód całodomenowy `503/503 PASS` (`100.0%`: `GAP-1` `370/370` na wszystkich `108` plikach `manga_canon` / `91` wpisach `bare->prefix` + wołacze `Panie`; `GAP-2` `67/67`; `GAP-3` `34/34`; `GAP-4` `9/9`; `GAP-5` `19/19`; `OBS-40` `4/4`).
  - Replay rzeczywistych artefaktów w `tools/audit_e1_gate.py`: *Hyouken S2-06* (`GREEN`, `0 RED`, `0 AMBER`, `519/519`), *Tensei S3-08* (`GREEN`, `0 RED`, `0 AMBER`, `265/265`), *Chitose-kun P2-07* (`AMBER-SPOT`, `0 RED`, `2 AMBER`, `PL=313/EN=314`, `dropped_clutter_count=1`), *Sasaki S2-08* (`AMBER-SPOT`, `0 RED`, `1 AMBER`, `327/327`), *Tensei Kizoku S3-10* (`AMBER-SPOT`, `0 RED`, `1 AMBER` `ASS#364: 23.9 CPS`, `387/387`; symulacja `OBS-40` na `batch=7` `n=43` → `ID 363 selected=True` z `[Kondensacja AVT: przekroczono 22 CPS]`), *Chii Fuyo-08* (replay pre-EQG `linter_pl` z JSONL przy braku zewnętrznych `.ass` na dysku → `0 RED`), oraz legacy *Kusuriya-56* z `d9c18a1` (`RED`: `23 RED`, `2 AMBER`). Szczegóły i finałowa weryfikacja na finalnym `HEAD`: [Raport_wdrozenia_12.2.8.md](Artefakty/Raport_wdrozenia_12.2.8.md).

### 🔹 ARB-092 / INC-AVT-090 — Standard 12.2.9 (`OBS-41..44`, przywrócenie Primary LLM Authority `Z3` na bazie `4335e23`, `0.00 PLN`, `0 B` Z16/DEF-02/`*_bible.json`)
- **Data i baza:** `2026-11-30` | baza `4335e23` (`Standard 12.2.8`) | koszt API **`0.00 PLN`** | wdrożenie w `4` sekwencyjnych commitach (`add434c` `[1/4]`, `39de674` `[2/4]`, `68dc9de` `[3/4]`, `HEAD` `[4/4]`) na dokładnie `7` dozwolonych plikach.
- **Granice nienaruszalne (T1–T4, P0):** bezwzględne **`0 B` diffu** względem `4335e23` na wszystkich **`30/30` plikach chronionych Z16** (BEZ `-AllowZ16Amendment`), `scene_discourse.py`, metodzie `translator.py:_resolve_line_addressee`, wszystkich `20/20` plikach `series_memory/*_bible.json` na dysku, `glossary_manager.py` oraz `manga_canon/*.json`.
- **Adnotacja doktrynalna (`Z3 Primary LLM Authority`):** Audyt bojowy *Kusuriya-56* @ `4335e23` wykazał, że **`OBS-41` odwrócił Primary LLM Authority (`Z3`) przez wtórny mechanizm deterministyczny** — strażnik `post_f2:locked_glossary_enforce` (`enforce_locked_glossary_terms`) cofnął poprawną poprawkę F2 modelu *gemini-4-hydrogen* do podwojonego tytułu z F1 z powodu odwróconej hierarchii `episode_profile.glossary > combined_glossary` oraz ślepego rollbacku do F1. Standard `12.2.9` **przywraca `Z3` u źródła**, zachowując ochronę przed dryfem (`P2`: `11.2.23`, `12.1.0`).
- **Rozwiązania źródłowe (`OBS-41..44` + `P1`, `P2`, `T4`, `T13`):**
  1. **`OBS-41` (`Z3`, `P2`, `T13` — [translator.py](translator.py)):** Wydzielono `_build_authoritative_glossary_entries` egzekwującą kolejność `combined_glossary -> existing_entries / series_bible -> episode_profile.glossary` (z filtrem `_is_profiler_bare_title_conflict` odrzucającym kolizyjne jednowyrazowe wpisy profilera) oraz podpięto ją w Fazie 1 (`batch_glossary_items`) i Fazie 2 (`active_gloss_entries`). W `enforce_locked_glossary_terms` wprowadzono sortowanie malejące po długości `term_en`, śledzenie nadrzędnych spełnionych fraz `satisfied_en_terms` (blokada cofania F2 przez krótszy pod-termin — `T13`) oraz twardy strażnik `_has_broken_or_doubled_title` zabraniający rollbacku do uszkodzonego/podwojonego tytułu F1, przy pełnym zachowaniu testów pozytywnych/negatywnych `P2` (`11.2.23`, `12.1.0`).
  2. **`OBS-42` (`P1` — [translator.py](translator.py), [audit_e1_gate.py](tools/audit_e1_gate.py)):** Dodano `_is_full_sentence_end` (wykluczające `,`, `...`/`…` i polskie skróty typu `np.`), `_classify_dialogue_track` (ścisła izolacja pasm `bottom`/`main` vs `top`) oraz `_should_capitalize_after_sentence_end` (izolacja pasm + ciągłość per mówca `last_ended_by_speaker`). W eksporcie `translator.py` (z zachowaniem `0 B` diffu w `_resolve_line_addressee`) kapitalizowany jest początek nowego zdania po `.`/`!`/`?`, a w [audit_e1_gate.py](tools/audit_e1_gate.py) uruchomiono analogiczny detektor `AMBER-SPOT: LOWERCASE_AFTER_SENTENCE_END` (`0` fałszywych flag na `ASS#72`/`ASS#115` w *Chii Fuyo-08*).
  3. **`OBS-43` (`T4` — [series_memory.py](series_memory.py)):** W `_sanitize_loaded_bible_in_ram()` rozszerzono `locational_glossary_tokens` o resztę fraz tytułowo-instytucjonalnych i dodano trwały **purge w RAM** pre-existing fantomów instytucjonalnych/lokacyjnych w `characters`, `declensions` i `entity_categories` (chroniąc `source="anilist"`, byty z relacji `"->"` i tożsamościowe wpisy osobowe; `0 B` zapisu na dysk w trakcie purge).
  4. **`OBS-44` (`12.x-5` — [typesetting_matcher.py](typesetting_matcher.py)):** Dodano `_normalize_region_key` normalizujący polskie diakrytyki, separatory i słowa pomocnicze (`róg`, `część`, `ekranu`) dla wszystkich `9` kwadrantów `{\an1}..{\an9}` w `calculate_optimal_sign_position`.
- **Status rejestru obserwacji `OBS-41..44` (oczekuje decyzji Operatora po audycie konfrontacyjnym):**
  - **`OBS-41` (`Z3`):** `FIXED IN 12.2.9 / AWAITING AUDIT`
  - **`OBS-42` (`P1`):** `FIXED IN 12.2.9 / AWAITING AUDIT`
  - **`OBS-43` (`T4`):** `FIXED IN 12.2.9 / AWAITING AUDIT`
  - **`OBS-44` (`12.x-5`):** `FIXED IN 12.2.9 / AWAITING AUDIT`
- **Weryfikacja przed commitem `[4/4]` (`0.00 PLN`; finałowy przebieg `T12` powtarzany na `HEAD` po `[4/4]`):**
  - [test_standard_12_2_9.py](tests/test_standard_12_2_9.py): **`6/6 PASSED`**; pełny katalog `tests/`: **`579 passed in 256.06s`** (**`0 failed`**); `verify_purity.py` **`12/12 PASS`**.
  - Dowód całodomenowy (`262/262 PASS`, `100.0%`: `OBS-41` `82/82`, `OBS-42` `65/65`, `OBS-43` `70/70`, `OBS-44` `45/45`) oraz replaye `T10` i bezpośrednie replaye *Kusuriya-56*: szczegóły w [Raport_wdrozenia_12.2.9.md](Artefakty/Raport_wdrozenia_12.2.9.md).

---

### 🔹 ARB-094 / INC-AVT-091 — Standard 12.3.0 (Domknięcie `10/10` elementów Fazy 1, `OBS-45 [1 → 0]`, `Z16-amendment #19`, korpus `W1–W3` i nakładka `G4` na bazie `766bc6b` — `0.00 PLN`)
- **Kontekst i zamknięcie Fazy 1 (`2026-12-02`):** Domknięcie wszystkich `10` deterministycznych elementów wynikających z zamkniętej Fazy 1 (`5/5` odcinków + test ślepy `2.5`: `0` fałszywych `GREEN`, `0` luk audytu, `OBS-40` `5/5` na `1693` liniach) oraz redukcja otwartego rejestru **`OBS-45` (`1 → 0`)** bez wywołań LLM (`0.00 PLN`) w dokładnie `5` atomowych commitach na `13` plikach `T8`:
  1. **`OBS-45` (`OBS-41` bis — zamknięte `1 → 0`, [glossary_manager.py](glossary_manager.py)):** Dodano opcjonalny `en_text`, priorytet dopasowania dłuższego klucza (`longer-key containment/stem guard`) blokujący częściowe zjadanie złożonych nazwisk/tytułów w `apply_deterministic_overrides`, oraz strażnika fraz tytularnych w przypadkach zależnych / wołaczu (`_TITULAR_VOC_OBLIQUE_WORDS`, `_ROYAL_STYLE_NOUNS`), chroniąc wybory LLM (`Z3`) bez naruszania podstawień samodzielnych nazw.
  2. **`Z16-amendment #19` ([translator.py](translator.py):`_resolve_line_addressee`, ściśle 2 autoryzowane zmiany):** Zmiana (a) `D2`: prymat zweryfikowanego adresata z dyskursu sceny (`scene_discourse.turns.target` przy `conf >= 0.95`) z ochroną przed przenikaniem z równoległego toru napisów; Zmiana (b) `D1`: izolacja torów `"top"` vs `"bottom"` (`_ev_track`) w pętlach wstecznych i progresywnych.
  3. **`G1` ([translator.py](translator.py):`_arbitrate_speaker_gender`):** Bramka `whisper_marker` wymagająca `2` niezależnych dowodów przy wysokim udziale anonimowych mówców (`_anon_ratio_val >= 0.5`) lub pustej etykiecie mówcy (`_clean_jp_re` granice partykuł/końców + potwierdzające F0 `<= 165 Hz` / powtórne trafienie / męski mówca F1 bez sprzeczności `> 240 Hz` ani zaimków żeńskich).
  4. **`K9` podwójny strażnik `CPL <= 42` ([translator.py](translator.py) + [avt_formatter.py](avt_formatter.py)):** Dodano `_compute_k9_cpl_bonus` i 3-liniowe podpięcie w `_select_hydrogen_phase2_candidates` (`high_cpl_positions` + limit przepełnienia `obs40_max_cap` z priorytetem dla `OBS-40` `high_cps_positions`) oraz zachowanie czystego podziału `<= 42` bez sierot w `avt_formatter.py`.
  5. **`OBS-42` rozszerzone `B2`/`K10` + `P1` ([translator.py](translator.py):`_is_speaker_change_lowercase`, [audit_e1_gate.py](tools/audit_e1_gate.py)):** Detekcja `B2` (wielokropek `...`/`…` przy `gap > 1000 ms` i wielkiej literze EN) oraz `K10` (`Italics -> Default` tego samego mówcy z wielką literą EN) przy zachowaniu izolacji torów `top`/`bottom` (`P1`).
  6. **`OBS-43` RAM Purge ([series_memory.py](series_memory.py)):** Rozszerzono wyłącznie w pamięci RAM (`_OBS43_ASCII_TRANS`, `_OBS43_LOC_GENERIC_RE`, `0 B` zapisu na dysk) czyszczenie wielowyrazowych i jednowyrazowych fantomów lokacyjnych/generycznych (`zamek`, `pałac`/`palac`, `sala`, `obszar`, `kraina`, `wieża`/`wieza`, `czarodziejka`/`czarodziejki`).
  7. **`12.x-6` regiony ekranowe ([typesetting_matcher.py](typesetting_matcher.py)):** Dodano ogólne szumy opisu planszy (`"ekran"`, `"plansza"`, `"planszy"`, `"kadr"`, `"kadru"`, `"napis"`, `"napisu"`) do `_REGION_NOISE_WORDS` oraz `"okladka"` / `"cover"` w mapowaniu `{\an5}`.
  8. **`K3` telemetria heurystyczna ([translator.py](translator.py)):** Gałąź `"mówca_sceny="`/`"baza_wiedzy_scena="` raportuje źródło `"heuristic"` przy braku zweryfikowanego mówcy P0, utrzymując `"scene_female_only"` wyłącznie dla `baza_wiedzy_scena=żeńska`.
  9. **`G2` sanitacja `.srt` i naprawy bramki ([extract.py](extract.py), [translator.py](translator.py), [audit_e1_gate.py](tools/audit_e1_gate.py)):** Deduplikacja przyległych powtórzeń `.srt` (`merge_adjacent_duplicate_srt_dialogues`, `max_gap_ms=150`) oraz `scan_en_quality_warnings` (`double_comma`, `unpaired_quote`, `ocr_artifact`, `stray_catchphrase_marker`) podpięte w `translator.py` dla `not is_ass`; poprawki w `tools/audit_e1_gate.py` dla fałszywych `.srt` `LINE_COUNT_MISMATCH` (`srt_split_extra` + `srt_dedup_extra`) oraz nieliniowych napisów `{\an[135789]}` z `le_entry is None`.
  10. **Korpus historyczny `W1–W3` i nakładka `G4` ([import_to_corpus.py](tools/import_to_corpus.py), [verify_historical_corpus.py](tools/verify_historical_corpus.py), [series_memory.py](series_memory.py), [audit_e1_gate.py](tools/audit_e1_gate.py), [.gitignore](.gitignore)):** Wdrożono narzędzia importu i weryfikacji korpusu `Artefakty/Tłumaczenia/` (wykluczonego z Gitu) oraz wyłącznie pamięciową nakładkę `series_memory_overrides/` z obsługą BOM (`utf-8-sig`) przy `0 B` zmian w `series_memory/*_bible.json`.
- **Weryfikacja przed commitem `[5/5]` oraz aktualizacja Commitu naprawczego `[6/6]` (`F1 + F2 + F3`, `0.00 PLN`):**
  - Na `cd9cc63` (`[5/5]`): `.\.venv\Scripts\python.exe -m pytest tests/ -q` = **`591 passed in 303.12s (0 failed)`**, `pytest -q` = **`661 passed, 1 failed (pre-existing TEST 81)`**, `check_z16_lock.ps1 -BaseRef "766bc6b..HEAD"` `exit 0`, `audit_diff.ps1 -BaseRef "766bc6b..HEAD"` `exit 0`, `verify_purity.py` `12/12 CZYSTY`.
  - **Commit naprawczy `[6/6]` (`F1 + F2 + F3`, `HEAD`):**
    1. **`F1` ([translator.py](translator.py):`_is_speaker_change_lowercase`, [audit_e1_gate.py](tools/audit_e1_gate.py)):** Zawężono regułę `B2` wyłącznie do `not has_known_pair or spk_prev != spk_curr` (ten sam znany mówca po `...` z przerwą `> 1000 ms` nie jest flagowany -> znikają fałszywe flagi na `Chitose-kun P2-08 ASS#67`, `Kusuriya-56 ASS#226`, `Boukyaku-02 ASS#123/#204` i `Sasaki-09 ASS#161`, przy zachowaniu `MGRP-09 ASS#265`); zawężono `K10` do pełnych zdań EN (`>= 2` wyrazów alfanumerycznych, bez końcowego `...`/`…`, nie będące samym spójnikiem `And`/`But`/`Or`/`So` -> znika `Kusuriya-56 ASS#13`, pozostaje `Sasaki-09 ASS#254`).
    2. **`F2` ([translator.py](translator.py):`_resolve_line_addressee`, Z16-#19 zmiana (a)):** Skorygowano próg nadrzędności `scene_discourse.turns.target` z `>= 0.95` na **`>= 0.90`**, zgodnie z wartością nadawaną przez zamrożony [scene_discourse.py](scene_discourse.py#L2690) (`L2690`/`L2724`) — naprawia `Sasaki S2-09 ASS#83 -> ('mężczyzna', 'Sasaki (Mężczyzna)')` z realną bazą `SeriesBible`.
    3. **`F3` ([verify_historical_corpus.py](tools/verify_historical_corpus.py), lokalny `manifest.json`, [test_standard_12_3_0.py](tests/test_standard_12_3_0.py)):** Dopięto jawne raportowanie `CERTIFIED (GREEN vs regressions)` + znaczniki `CERTIFIED_REGRESSION` i flagi + `exit_code != 0` dla dowolnej flagi `AMBER-SPOT`/`RED` na kohorcie `CERTIFIED`; oznaczono `Chitose_kun_P2/ep08_766bc6b` jako `CERTIFIED` (`GREEN`, `RED=0, AMBER=0`); odnotowano brak lokalnych `.ass`/`.en.ass` dla `Kusuriya-56` (zweryfikowano na `logs\*_events.jsonl`: `0` flag `LOWERCASE` na `#13` i `#226`); dodano `4` testy Z1-pure (`16/16 test_standard_12_3_0.py` + `12/12 test_hygiene.py` = `28 passed in 7.72s`, `verify_purity.py` `12/12 CZYSTY` przed commitem `[6/6]`). Szczegóły w [Raport_wdrozenia_12.3.0.md](Artefakty/Raport_wdrozenia_12.3.0.md).

---

### 🔹 ARB-096 / INC-AVT-092 — Standard 12.3.1 (Wydanie naprawcze po Fazie 2: `K15 [D6/D8/D9]`, `OBS-46`, `OBS-47`, `K12..K17` + `Z16-amendment #20` na bazie `103c6ca` — `0.00 PLN`)
- **Kontekst i cele (`2026-12-09`):** Chirurgiczne wydanie naprawcze po zamknięciu Fazy 2 (`5/5` na `103c6ca`), zamykające otwarty rejestr **`OBS-46` i `OBS-47` (`2 → 0`)** oraz wdrażające `6` deterministycznych kalibracji (`K15`, `K14`, `K16`, `K17`, `K12`, `K13`) w `5` sekwencyjnych commitach na zamkniętej liście **`8` plików `T8`** (bez nieistniejącego `episode_quality_gate.py`, gdyż `EpisodeQualityGate` jest częścią `avt_linter.py`) przy **`0.00 PLN`** kosztu API:
  - **Autoryzowany `Z16-amendment #20` (Wariant 1, `-AllowZ16Amendment @('avt_linter.py','verifier.py')`):**
    1. [avt_linter.py](avt_linter.py): wyłącznie wewnątrz `EpisodeQualityGate._run_phase_7_hygiene` (`OBS-46`: phonotaktyczna ochrona wiodącego `\Nie`/`\Nikt`/`\Na`/`\No` przed strippingiem `^\\N+` i usunięcie wiszących ukośników `\` poza `{...}` i `\N`/`\n`/`\h`; `K17`: wycofanie `\N` przed jednoliterowy/krótki przyimek i spójnik z polskimi wielkimi literami `ĄĆĘŁŃÓŚŹŻ` po przesunięciu wielowyrazowego terminu glosariusza do `\Np1 p2`).
    2. [verifier.py](verifier.py): wyłącznie wewnątrz `DialogueVerifier.verify_batch` (`L1177`: naprawa escapowanych sekwencji `\\N\t`/`\\N\r`/`\\N\b`/`\\N\f` w surowym `response.text` przed `json.loads` + post-parse strażnik znaków kontrolnych przed normalizacją końców linii i zachowanie wpisu diagnostycznego `[OBS-47: przywrócono znak kontrolny po \N]` także po `normalize_phase2_line_and_reason`).
    - Bramka `tools/check_z16_lock.ps1 -BaseRef '103c6ca..HEAD' -AllowZ16Amendment @('avt_linter.py','verifier.py')` → **`PASS`**.
    - **`0 B` diffu względem `103c6ca`:** `scene_discourse.py` (`DEF-02`), `translator.py:_resolve_line_addressee` (`Z16-amendment #19`), pozostałe `28/30` pliki chronione Z16 oraz wszystkie `20/20` baz `series_memory/*_bible.json` w historii commitów.
- **Rozwiązania źródłowe (`8/8` pozycji):**
  1. **`K15` — Priorytet #1 ([translator.py](translator.py)):** Warstwa telemetrii `_apply_k15_dramatic_sequence_telemetry_guard` dopasowuje linię do aktywnej sekwencji z `dramatic_sequences` po `start_ms`/`end_ms` (zarówno w F1 `_prepare_batch_prompt`, jak i F2 `pass1_items` + `telemetry_tag`) dla wszystkich `3` przypadków przy pełnej ochronie `female_only_scene == True`:
     - **`D6` (mixed `POLYLOGUE`, 2. os. lm.):** przy `female_only_scene == False` i obecności zweryfikowanej postaci `MALE` w `characters_present` (`SeriesBible`) usuwa sztuczne `Adresat: Grupa Kobiet` i wymusza `Grupa_2os_lm: VIRILE` (replay *Kusuriya ep10 #308*).
     - **`D8` (`DYAD`, 2. os.):** przy `topology_type == "DYAD"` (2 uczestników) blokuje eskalację sceny do `Scena: POLYLOGUE` i `Grupa_2os_lm: VIRILE` z halucynacji ASR, wymusza `Scena: DYAD` oraz odzyskuje drugiego uczestnika dyady z `SeriesBible`, gdy `target_name` był pusty lub generycznym fallbackiem kategorii (replay *Chitose-kun P2-09 #49*).
     - **`D9` (mixed `POLYLOGUE`, 1. os. lm.):** przy `female_only_scene == False` i `MALE` w scenie wymusza `Grupa_1os_lm: VIRILE`, gdy tekst EN wskazuje na zbiorowość (`\b(we|we'd|we'll|we're|we've|our|us)\b`), chroniąc indywidualnego adresata kobiety (replay *Sasaki S2-10 #21*).
  2. **`K13` — dwukierunkowe `OBS-42` ([translator.py](translator.py):`_is_speaker_change_lowercase`):** Rozszerzono detekcję niepoprawnej małej litery na przejście dwukierunkowe `Default/Main ↔ Italics/Flashback_Italics` tego samego mówcy, gdy zdanie EN zaczyna się wielką literą, a poprzednia kwestia kończy się `.`/`!` / `?` lub następuje przejście warstwy `Flashback` (zachowując `0` flag na kontynuacjach po przecinku/wielokropku w tym samym stylu i izolację pasm `top`/`bottom`).
  3. **`OBS-46` (`L1`, ZAMKNIĘTE `1 → 0` — [translator.py](translator.py), [avt_linter.py](avt_linter.py), [audit_e1_gate.py](tools/audit_e1_gate.py)):** Zdejmowanie `\{\i1}`/`\{\i0}` w komplecie z poprzedzającymi ukośnikami w `post_f2:italic_style_strip` i `sanitize_sub_text`, fonotaktyczna ochrona polskich wyrazów zaczynających się od `N` + samogłoska (`\Nie`, `\Nikt`, `\Nigdy`, `\Nawet`, `\Na`, `\No`) przed strippingiem `^\\N+` w `sanitize_sub_text` i `EpisodeQualityGate._run_phase_7_hygiene` (bez kolizji z przyimkowym `\Nw`), czyszczenie wiszących `\` poza `{...}` oraz nowa reguła **`[RED] STRAY_BACKSLASH`** w [audit_e1_gate.py](tools/audit_e1_gate.py) (wykryła wszystkie `4/4` zdefektowane linie w *Hyouken S2-09*).
  4. **`OBS-47` (`L1`, ZAMKNIĘTE `1 → 0` — [verifier.py](verifier.py), [translator.py](translator.py)):** Naprawa `\\N\t`/`\\N\r`/`\\N\b`/`\\N\f` przed `json.loads` w F2 (`verify_batch`) i F1 (`_call_gemini_with_retry`) oraz post-parse przywracanie znaków kontrolnych po `\N` (zanim `sanitize_sub_text` zamieni `\t` na spację) wraz z trwałym wpisem diagnostycznym w `changes_made`.
  5. **`K14` ([audit_e1_gate.py](tools/audit_e1_gate.py)):** Rozszerzono `_MASC_NOUN_LEM_EXCEPTIONS` o rzeczowniki narzędnikowe `-ałem` i `-łem` (`nabiałem`, `udziałem`, `oddziałem`, `materiałem`, `stołem`, `tytułem` itd. z wykluczeniem czasowników) oraz dodano strażnik przyimków narzędnikowych (`z/ze/za/nad/pod/przed/między/pomiędzy/poza`) eliminujący *Kusuriya S3-10 #203 (`nabiałem`)* przy pełnym utrzymaniu `[RED] GENDER_1P_MISMATCH` dla *#243 (`Zastanawiałem`)*.
  6. **`K16` ([translator.py](translator.py)):** Zastąpiono podłańcuchowe sprawdzenia `in` granicami słów Unicode `(?<!\w)...(?!\w)` w `_term_preserved_in_candidate`, `enforce_locked_glossary_terms` (z bezpieczną fleksją krótkich słów PL, blokującą fałszywe dopasowanie `"aut"` w `"autobus"`), przypinaniu glosariusza F1 (dialog i plansze) oraz selektorze F2 `canonical_glossary_term` (`Ball` nie łapie już `"fastball"`).
  7. **`K12` ([avt_formatter.py](avt_formatter.py)):** W `snap_subtitles_to_shot_cuts` dodano domyślny sufit `max_cps: float = 22.0` blokujący przycinanie startu lub końca kwestii pogarszające czytelność powyżej `22.0 CPS`, przy pełnej kompatybilności wydłużeń i mocków bez pola `text`.
  8. **`K17` ([avt_linter.py](avt_linter.py):`_run_phase_7_hygiene`):** Po przesunięciu dwuwyrazowego terminu glosariusza na `\Np1 p2` i dla przyimków przed wielką literą (z polskimi znakami `ĄĆĘŁŃÓŚŹŻ`) skorygowano cofanie `\N` przed osierocony spójnik/przyimek bez wtrącania spacji (replay *Sasaki S2-10 #6*: `'wejdzie\Nw Prąd Kuroshio tuż przy wybrzeżu.'`).
- **Status przed finalnym pakietem 9 kroków weryfikacji (`Commit [5/5]`):**
  - `tests/test_standard_12_3_1.py`: **`19 / 19 PASSED`** (`8.13s`); `verify_purity.py`: **`12/12 CZYSTY`**; korpus historyczny (`Artefakty/Tłumaczenia`): **`CORPUS VERDICT: PASS`** (`CERTIFIED 1/1 GREEN`, `drifts=0`). Szczegóły i pełny wynik 9 kroków końcowych w [Raport_wdrozenia_12.3.1.md](Artefakty/Raport_wdrozenia_12.3.1.md).

---

### 🔹 ARB-097 — Standard 12.3.1a (Mikro-hotfix toolingowy bramki offline `tools/audit_e1_gate.py` — `0.00 PLN`, `0 B` diffu w silniku i Z16)
- **Charakter i granice wydania (`2026-12-09`, baza: `56de791` / `2c2816c`, `0.00 PLN`):**
  - Wyłącznie mikro-hotfix toolingowy na zamkniętej liście **`4` plików `T1`**: [audit_e1_gate.py](tools/audit_e1_gate.py), [test_standard_12_3_1a.py](tests/test_standard_12_3_1a.py), [PROJECT_MEMORY.md](PROJECT_MEMORY.md) oraz [Raport_wdrozenia_12.3.1a.md](Artefakty/Raport_wdrozenia_12.3.1a.md).
  - **Bezwzględne `0 B` diffu w silniku tłumacza:** `translator.py`, `verifier.py`, `avt_linter.py`, `avt_formatter.py`, `series_memory.py`, `glossary_manager.py`, `profiler.py`.
  - **Bezwzględne `0 B` diffu w `Z16 (30/30)`, `DEF-02` (`scene_discourse.py`) oraz `series_memory/*_bible.json (20/20)`** — brak jakiegokolwiek nowego `Z16-amendment` (poprzednie `#18`, `#19`, `#20` pozostają nietknięte; bramka `check_z16_lock.ps1 -BaseRef "56de791..HEAD"` przechodzi bez `-AllowZ16Amendment`).
- **`5` nowych reguł deterministycznych w [audit_e1_gate.py](tools/audit_e1_gate.py):**
  1. **`GENDER_2P_MISMATCH` (`AMBER-SPOT`):** Weryfikuje wyłącznie segment `Adresat:` (bez `Mówca:`), z pominięciem adresatów zbiorowych (`Grupa/Dwie/Dwaj/Para/Wszyscy`), monologów wewnętrznych / stylu `Italics`, cytatów w cudzysłowie oraz dwuznacznych aliasów przebierańców współdzielonych między rekordami `MALE` i `FEMALE` w `series_bible` (np. *Kief* w *Tensei Kizoku-35*). Dodatkowo wyłapuje konflikt `DYAD vs 2. os. lm.` (`jesteście`, `-liście`, `-łyście`, `-libyście`, `-łybyście`) w aktywnej sekwencji `topology_type == "DYAD"` (np. *Chitose-kun P2-09 ASS#49*).
  2. **`PLURAL_VIRILITY_CONFLICT` (`AMBER-SPOT`):** Wykrywa niezgodność rodzaju w 1. i 2. os. lm. względem aktywnej sekwencji `profile_prepass.dramatic_sequences` (`female_only_scene == False` z potwierdzonym `MALE` i nazwanym mówcą vs `-łyśmy`/`-łyście` — łapie m.in. *Kusuriya S3 ep10 ASS#308* `D6` i *Sasaki S2-10 ASS#21* `D9`, chroniąc anonimowe podgrupy bez `Mówca:` jak *Kusuriya ASS#113*; oraz `female_only_scene == True` + mówczyni `FEMALE` vs `-liśmy`/`-liście`). Uzupełniono wyrównaniem `_align_line_evolutions` odpornym na przesunięcia po usunięciu pojedynczych linii paralingwistycznych.
  3. **`HONORIFIC_LEAK` (`AMBER-SPOT`):** Aktywna wyłącznie przy `cli_init.payload.cli_args.keep_honorifics is False`; zgłasza wycieki przyrostków `-kun`/`-chan`/`-san`/`-sama` poza znakami, piosenkami i `Credits`/`STAFF_METADATA`.
  4. **`CONTROL_CHAR_LEAK` / `EMPTY_DIALOGUE_LINE` / `EN_LEAK` (`RED`):** Trzy precyzyjne pod-reguły w linii dialogowej — literalne znaki sterujące `[\x00-\x09\x0b-\x1f\x7f]` (`OBS-47`), pusta linia PL przy niepustym EN (`len >= 2`), oraz nieprzetłumaczone zdania EN (`len >= 15`, `pl_clean == en_clean`, brak polskich znaków diakrytycznych, `>= 3` wyrazy alfabetyczne z wykluczeniem samych nazw własnych w Title Case).
  5. **`HEALTH_SUMMARY` (`INFO` — `T10`, bez wpływu na `red_flags` / `amber_flags` / `status` / `exit_code`):** Raportuje koszt netto z `quality_gate_pricing.pricing_summary`, udział `% Flex F1/F2` z `phase1_batch`/`phase2_verifier`, liczbę `retry` oraz pasywną metrykę `K15_guarded=<N>`, zwracaną w `metrics["health_summary"]` / `result["health_summary"]` i wypisywaną w CLI bezpośrednio pod niezmienionym nagłówkiem `E1 GATE: ...`.
- **Standard operacyjny startu Fazy 3 (`Poziom A`):**
  - Bezpośrednio po certyfikacji `12.3.1a` obowiązuje **`Poziom A`**: Mini-Audyt Celowany dla linii w seriach `1/5–5/5`, twarda reguła **„nowa seria / `Ep01` / `.srt` = pełny audyt AI”** oraz obowiązkowy kontekst **`±3` linie** przy każdym zbadaniu flagi `AMBER-SPOT`.
- **Weryfikacja (`0.00 PLN`):**
  - [test_standard_12_3_1a.py](tests/test_standard_12_3_1a.py): **`5 / 5 PASSED`** (`0.28s`), `100% Z1-pure`; pełny katalog `tests/`: **`619 passed in 268.98s (0 failed)`**; `verify_purity.py`: **`12/12 CZYSTY`**; `tools/check_z16_lock.ps1 -BaseRef "56de791..HEAD"`: **`PASS`** (bez `-AllowZ16Amendment`).
  - Replay offline na `Artefakty/Tłumaczenia` (`10` odc.) i logach archiwalnych (`0.00 PLN`): `CERTIFIED Chitose-kun P2-08` (`GREEN`), `Tensei Kizoku-35` (`GREEN`, `0` FP), `Kusuriya S3 ep10` (`RED`, łapie `ASS#308 D6`, `0` FP na `ASS#113`), `Sasaki S2-10` (`AMBER-SPOT`, łapie `ASS#21 D9`, `0` FP na pozostałych), `Chitose-kun P2-09` (`AMBER-SPOT`, łapie `ASS#49 D8 DYAD vs 2. os. lm.`, `0` FP na pozostałych), `Hyouken S2-09` (`RED 4/4 STRAY_BACKSLASH` + symulacja `ASS#64` `\t` → `CONTROL_CHAR_LEAK` i `-kun` → `HONORIFIC_LEAK`), `Chii Fuyo-08` log replay (`0` flag z nowych reguł), `tools/verify_historical_corpus.py`: **`CORPUS VERDICT: PASS`**. Szczegóły: [Raport_wdrozenia_12.3.1a.md](Artefakty/Raport_wdrozenia_12.3.1a.md).


---

### 🔹 ARB-098 — Standard 12.3.2 (Domknięcie `9/9` pozycji z Fazy 3, `OBS-48 CLOSED`, aktywacja operacyjna tarczy `1/10` na bazie `675c9ac` → `670cd4d` — `0,00 PLN`)
- **Kontekst i metryka (`2026-12-11`):** Deterministyczne wydanie zbiorcze po zamknięciu Fazy 3 (`5/5 LEGACY`, `2 120` linii, `14,87 PLN` netto = `0,70 gr/l`, `-37,3%` vs Standard, `0` błędów płci `1P/2P/lm.`, `0/80` zejść na Flash, `0` krytycznych fałszywych `GREEN`). Zrealizowane w **`9` atomowych commitach** (`675c9ac..670cd4d`, `17` plików: `8` modułów + `9` pakietów testowych, `+6 331 / -255`), w koszcie **`0,00 PLN`**, przy **`0 B diff`** w **`Z16 (30/30)`**, **`DEF-02` (`scene_discourse.py`)** oraz **`series_memory/*_bible.json` (`Zero-Cosmetic`)**:
  1. **`#7` (`4a4daa6`, `OBS-48: OPEN → CLOSED`, rejestr `OBS: 1 → 0`):** Pass-through `0-touch` wektorów ASS `\p[1-9]` w `5` punktach potoku ([avt_formatter.py](avt_formatter.py), [scene_snapper.py](scene_snapper.py), [translator.py](translator.py) z tarczą restytucji po `EpisodeQualityGate` przy `0 B diff` w `avt_linter.py`) oraz reguła **`[RED] VECTOR_DRAWING_CORRUPTED`** w [audit_e1_gate.py](tools/audit_e1_gate.py). Zweryfikowane `19/19` linii `\p1` (`ep03` `7` + `ep05` `12`) `1:1` z `.en.ass` (`tests/test_standard_12_3_2_obs48.py` `5/5`).
  2. **`#9` (`9365214` — `EN Ambiguous Pronoun & Number Disambiguator`, `#9a–#9e`):** Wydzielenie `aitsura`/`koitsura`/`soitsura`/`karera`/`kanojora` do `THIRD_PERSON_PLURAL_MARKERS` i usunięcie gołego `tachi`/`domo` z `PLURAL_MARKERS`; 5-stopniowa kaskada EN `you`/`your`/imperatyw/`we`/`they` z propagacją w turze (`<= 4500 ms`), `is_generic_impersonal_you`, dyadą głosową (bez `*/I`) i `Liczba_2os: AMBIGUOUS`; reguła **`[AMBER-SPOT] NUMBER_2P_MISMATCH`** z białą listą `-cie`; pauza `> 8000 ms` po wielokropku i wiodący `...` przy zmianie mówcy; blokada nadmiarowych nawiasów `(...)` na `\pos`/`\move` (`tests/test_standard_12_3_2_disambig.py` `5/5`).
  3. **`#2` (`16fd62f` — `ExternalGenderResolver`):** Przejście na `Page.characters` (z kompatybilnością legacy `Character`), `HTTP 404` poza Circuit Breakerem, pre-filtr `is_unresolvable_role` i pierwszeństwo lokalnej obsady `anilist_meta` w RAM ([metadata.py](metadata.py), [series_memory.py](series_memory.py), [translator.py](translator.py); `tests/test_standard_12_3_2_ext_gender.py` `5/5`).
  4. **`#5` (`95c4036` — Sanityzacja aliasów `SeriesBible` w RAM, `Zero-Cosmetic`):** Czarna lista `POISONED_SINGLE_WORD_ALIASES`, `_is_possessive_kinship_label`, izolacja i dziedziczenie płci wariantów wieku `LITTLE`/`YOUNG <NAME>`, usunięcie auto-`self.save()` z `_sanitize_loaded_bible_in_ram()` (`0 B diff` na dysku; `tests/test_standard_12_3_2_aliases.py` `5/5`).
  5. **`#1` (`b958749` — `B5` guard):** Post-topologiczna naprawa `_repair_false_plural_you_all_right_topology` w [translator.py](translator.py) (`0 B diff` w `scene_discourse.py`; `tests/test_standard_12_3_2_b5.py` `5/5`).
  6. **`#8` (`c82dd14` — Pakiet `#8a–#8d`):** `Overlap` jako `DIALOGUE_TOP`, strażnik `CPS > 22.0` dla `locked_glossary_enforce`, fallback sluga `G4` `<Slug>_TV.json ↔ <Slug>.json` + warianty wieku w bramce (`ep05 ASS#467` i `ep03 ASS#60` → `0` FP), usuwanie odmienionych honoryfikatorów `-chana`/`-chanie` (`tests/test_standard_12_3_2_pack8.py` `4/4`).
  7. **`#3` (`58a9720` — Kalibracja `PLURAL_VIRILITY_CONFLICT` 2P):** Wykluczenie mówcy `MALE` ze zliczania mężczyzn w 2. os. lm. `-łyście` (`Chii_Fuyo/ep10` `2 → 0` FP przy zachowaniu `D6` i `D9`; `tests/test_standard_12_3_2_gate_virility.py` `5/5`).
  8. **`#4` (`67d4fc2` — Post-EQG `ALL CAPS` + `italics {\an8}`):** `_restore_all_caps_signs_after_eqg` (`0 B diff` w `avt_linter.py`) + `italics`/`flashback`/`thoughts`/`internal`/`monologue` z `{\an8}` jako `DIALOGUE_TOP` + `_SONG_STYLE_RE` (`tests/test_standard_12_3_2_pack4.py` `3/3`).
  9. **`#6` (`670cd4d` — Kalibracja `K15` / `D9`):** Detektor wykluczającego żeńskiego `"we"` (Sygnały A1/A2/A3) i neutralizacja wymuszania `VIRILE` w podgrupach `>= 3` kobiet (Sygnał B) przy zachowaniu `D9` dla `2K + 1M` (`tests/test_standard_12_3_2_k15_subgroup.py` `5/5`).
- **Walidacja końcowa (`670cd4d`):** `pytest tests/ -q`: **`662 passed, 0 failed`** (`+42` nowe testy `Z1-pure`); `tools/check_z16_lock.ps1 -BaseRef "675c9ac..HEAD"`: **`PASS`** (`0 B diff` w `Z16` i `DEF-02`, bez flag); `verify_purity.py`: **`12/12 CZYSTY`**; `tools/verify_historical_corpus.py`: **`CORPUS VERDICT: PASS`** (`1/1 CERTIFIED GREEN`, `drifts=0`).
- **Stan operacyjny:** Rejestr `OBS = 0`, **tarcza anty-dryfowa `1/10` aktywna operacyjnie (`0/10`)**, powrót do trybu **`Poziom A + B`**. Kolejka `13.x` (`B6`/`G3`) zaplanowana addytywnie po pierwszym odcinku produkcyjnym. Pełny raport: [Raport_wdrozenia_12.3.2.md](Artefakty/Raport_wdrozenia_12.3.2.md).


---

### 🔹 ARB-099 — Standard 13.0 (Faza `13.x`, Wariant `B+C+`: `pricing` `2027-01-12` [`Z16 #21`] + Warstwa Niepewności/Pokrycia/Sticky `T-V` + `ALL CAPS I—` + Agresywne `B6`/`G3` `2×2` na bazie `8eab182` → `35318c3`)
- **Kontekst i priorytet (`2026-12-12`):** Po analizie systemowej 5 wymiarów (`1 851` zdarzeń, `355` linii EN `2P` → `47,6%` ślepych linii `2P`, `42,9%` niepokrytych czasowników `2P` lp., `91,5%` brakujących `a3_tv_hint`) zatwierdzono nadrzędny priorytet **eliminacja błędów > koszt odcinka** oraz wdrożono pełną mapę drogową **`13.x`** w **`5` atomowych commitach** (`8eab182..35318c3`, `12` plików, `+19` nowych testów `Z1-pure` → **`685/685 PASS`**):
  1. **`13.x-1` (`558c454`, autoryzowany `Z16-amendment #21` — Opcja 1: [pricing_guard.py](pricing_guard.py), [verifier.py](verifier.py)):** `date-gated` stawka `1.25x` dla płatnych zapisów cache Gemini 4 od `2027-01-12` (`GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE`, `is_gemini4_paid_cache_writes_active`, obsługa `cache_write_tokens` + `flex_cache_write` + fallback `1.25x` + wyłączenie dla `cache_control_mode="OFF"` i modeli Gemini 3) oraz symetryczny 2-liniowy przełącznik `.env` `GEMINI_CACHE_CONTROL_F2` (domyślnie `auto`) w `verifier.py` (`tests/test_standard_13_x_1_pricing.py` `5/5`).
  2. **`13.x-4a` (`3a2d12e`, [audit_e1_gate.py](tools/audit_e1_gate.py)):** `[INFO] COVERAGE_SUMMARY` (`1P_gender_cov`, `2P_gender_cov`, `2P_blind`, `TV_hint_cov`) + reguły `[AMBER-SPOT] UNVERIFIED_2P_GENDER` (czas przeszły i tryb przypuszczający w mieszanych scenach nie-DYAD) oraz `[AMBER-SPOT] TV_REGISTER_DRIFT` (`a3_formal`, `formal_pair`, `sole_formal_speaker`). Na historycznym *Kusuriya - 59* bramka wykryła dokładnie `PL#172/#175` oraz `PL#80/#83/#88/#89` przy `0` FP (`tests/test_standard_13_x_4a_coverage_gate.py` `3/3`).
  3. **`13.x-4b` (`f930367`, [profiler.py](profiler.py), [translator.py](translator.py)):** `EpisodeProfiler.enrich_sequences_with_entity_mentions` (RAM-only, z ochroną `female_only_scene`), `_collect_local_addressee_candidates` (z zachowaniem `hipoteza_niska` `OBS-13c`), jawne `🧭 Adresat_2os: UNCERTAIN` w F1 i `[CHECK_2P_GENDER]` w F2 (bez naruszania `format_dry_telemetry_tag`), automatyczna eskalacja `L1` (`unverified_2p_gender`, `tv_register_drift`, `is_crit=True`) do F2 oraz `Cross-Batch Sticky T-V Memory` (`_resolve_sticky_tv_directive`) utrzymująca `pan/pani` ponad granicą paczek (`tests/test_standard_13_x_4b_uncertainty.py` `4/4`).
  4. **`13.x-4c` (`ffd18cb`, wchłonięte `13.x-3`, [style_matrix.py](style_matrix.py), [translator.py](translator.py)):** Kanoniczny detektor `is_structural_all_caps_sign` wykluczający jednoliterowy zaimek angielski `"I—"` oraz 1-literowe dialogi nazwanego aktora bez tagów znaku (`tests/test_standard_13_x_4c_allcaps_guard.py` `3/3`).
  5. **`13.x-2` (`35318c3`, [contact_sheet_builder.py](contact_sheet_builder.py), [translator.py](translator.py)):** Agresywne `B6`/`G3` (`C+`) — arkusze kontaktowe `2×2` (`960×540` JPEG) z wysokokontrastową etykietą `L#<id>` dla wszystkich nie-monologowych, nie-generycznych linii `2P` w scenach mieszanych (priorytet `0` dla `uncertain_2p_mixed`, `ENABLE_CONTACT_SHEET_2P=true`, `CONTACT_SHEET_2P_MAX_SHEETS=4`), z indeksem wizyjnym dopisywanym wyłącznie na końcu `prompt_text` (pełna ochrona *Stable Prefix Contract*; `tests/test_standard_13_x_2_contact_sheets.py` `4/4`).
- **Walidacja końcowa (`35318c3`):** `pytest tests/ -q`: **`685 passed, 0 failed`**; `check_z16_lock.ps1 -BaseRef "8eab182..HEAD" -AllowZ16Amendment @('pricing_guard.py','verifier.py')` oraz `-BaseRef "558c454..HEAD"` (bez flag): **`PASS`** (`0 B diff` w pozostałych `28/30` Z16 i w `DEF-02`); `verify_purity.py`: **`12/12 CZYSTY`**; `verify_historical_corpus.py`: **`CORPUS VERDICT: PASS`** (`1/1 CERTIFIED GREEN`, `total=16`, `drifts=0`).
- **Stan operacyjny:** Tarcza anty-dryfowa zaostrzona do **`1/5` (`0/5`)** + `4` automatyczne triggery pełnego audytu 5-warstwowego; cel produkcyjny: **`< 1%`** defektów ogółem, **`< 0,1%`** `L1`/`L2`, **`0` `L1`** (mierzalne przez `COVERAGE_SUMMARY`). Pełny raport: [Raport_wdrozenia_13.0.md](Artefakty/Raport_wdrozenia_13.0.md).
