# -*- coding: utf-8 -*-
"""
Deterministic Glossary Manager & Terminology Override Module.
Allows defining rigid translations for concepts, character names, attacks, and titles,
which are injected into prompts and strictly enforced in post-processing (100% determinism).
"""

import os
import re
import json
import threading
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional


def _write_json_atomic(target_path: Path, payload: Any) -> None:
    """Atomically writes JSON via a same-directory temp file and os.replace."""
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, target)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise

from series_memory import DESCRIPTOR_STEM_GROUPS

GLOBAL_GLOSSARY_PATH = Path(__file__).parent / "global_glossary.json"

DANGEROUS_POLISH_HOMOGRAPHS = {
    "to", "no", "do", "on", "i", "a", "ja", "ze", "ma", "te", "ta", "co",
    "ten", "pan", "tam", "dla", "bez", "jak", "sie", "się", "ale", "lub", "czy"
}

class GlossaryManager:
    """
    Manages global and per-series term glossaries with deterministic overrides
    and strict 4-tier authority hierarchy (Manga Canon > Series Bible > Profiler > User Glossary).
    """
    def __init__(self, global_path: Optional[Path] = None):
        self.global_path = global_path or GLOBAL_GLOSSARY_PATH
        self.global_terms: Dict[str, Dict[str, str]] = {}
        self.load()

    def load(self):
        """Loads global glossary from JSON file."""
        if self.global_path.exists():
            try:
                with open(self.global_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self.global_terms = data
            except Exception:
                self.global_terms = {}
        else:
            # Default verified global terms
            self.global_terms = {
                "Your Honor": {"pl": "Wysoki Sądzie", "desc": "Courtroom judicial address"},
                "Four Emperors": {"pl": "Czterej Cesarze", "desc": "Virile numeral (not: Czworo)"},
                "Three Musketeers": {"pl": "Trzej Muszkieterowie", "desc": "Virile numeral"}
            }
            self.save()

    def save(self):
        """Saves global glossary atomically to disk."""
        try:
            _write_json_atomic(self.global_path, self.global_terms)
        except Exception:
            pass

    def add_term(self, src: str, pl: str, desc: str = "") -> None:
        """Adds or updates a term in the global glossary."""
        if src.strip() and pl.strip():
            self.global_terms[src.strip()] = {
                "pl": pl.strip(),
                "desc": desc.strip()
            }
            self.save()

    def remove_term(self, src: str) -> bool:
        """Removes a term from the global glossary."""
        if src.strip() in self.global_terms:
            del self.global_terms[src.strip()]
            self.save()
            return True
        return False

    def get_combined_glossary(
        self,
        series_glossary: Optional[Dict[str, str]] = None,
        keep_honorifics: bool = True,
        manga_canon_glossary: Optional[Dict[str, str]] = None,
        profiler_glossary: Optional[Dict[str, str]] = None,
        user_glossary: Optional[Dict[str, str]] = None
    ) -> Dict[str, str]:
        """
        Combines glossaries strictly according to the 4-tier authority hierarchy:
        Tier 1 (Highest): Manga Canon (100% official Polish licensed publications)
        Tier 2 (Very High): Series Bible (cross-episode continuity of the season)
        Tier 3 (High): Episode Profile (pre-pass context from current episode & AniList)
        Tier 4 (Lowest - Fallback only): User / Global Glossary (user_glossary or self.global_terms)

        Any collision is resolved in favor of higher tiers, completely preventing
        unintended or low-quality user entries from overriding canon, series continuity, or episode context.
        """
        combined: Dict[str, str] = {}

        def _normalize_key(k: str) -> str:
            return k.strip().lower()

        # Helper to safely put entries into combined dictionary with case-insensitive collision purge
        def _merge_layer(source_dict: Optional[Dict[str, str]], is_user_fallback: bool = False):
            if not source_dict:
                return
            for k, raw_v in source_dict.items():
                if not k or not raw_v:
                    continue
                k_clean = k.strip()
                v_clean = raw_v.get("pl", "") if isinstance(raw_v, dict) else str(raw_v).strip()
                if not k_clean or not v_clean:
                    continue

                if not keep_honorifics and k_clean.lower() in ("senpai", "sensei", "kun", "chan", "san", "sama"):
                    continue

                # Layer 4 (User Glossary) Safety Gates:
                if is_user_fallback:
                    # Guard 1: Filter out dangerous short words / Polish homographs (e.g. 'to', 'no', 'do', 'on')
                    if " " not in k_clean and (len(k_clean) < 3 or k_clean.lower() in DANGEROUS_POLISH_HOMOGRAPHS):
                        continue
                    # Guard 2: Reject identical src == trg
                    if k_clean.lower() == v_clean.lower():
                        continue

                # Remove any existing collision (case-insensitive)
                norm_k = _normalize_key(k_clean)
                keys_to_remove = [existing_k for existing_k in combined.keys() if _normalize_key(existing_k) == norm_k]
                for old_k in keys_to_remove:
                    del combined[old_k]

                combined[k_clean] = v_clean

        # 1. Tier 4 (Lowest): User / Global Glossary
        user_terms = user_glossary if user_glossary is not None else self.global_terms
        _merge_layer(user_terms, is_user_fallback=True)

        # 2. Tier 3 (High): Episode Profile
        _merge_layer(profiler_glossary, is_user_fallback=False)

        # 3. Tier 2 (Very High): Series Bible
        _merge_layer(series_glossary, is_user_fallback=False)

        # 4. Tier 1 (Highest - Absolute): Manga Canon
        _merge_layer(manga_canon_glossary, is_user_fallback=False)

        return combined

    def format_for_prompt(
        self,
        glossary_dict: Dict[str, str],
        user_fallback_dict: Optional[Dict[str, str]] = None
    ) -> str:
        """
        Formats glossary for high-priority LLM prompt injection with strict hierarchy transparency.
        """
        if not glossary_dict and not user_fallback_dict:
            return ""

        lines = [
            "--- BEZWZGLĘDNY SŁOWNICZEK POJĘĆ I TERMINOLOGII (BAZA KANONICZNA W MIANOWNIKU) ---",
            "Poniższe pojęcia to kanoniczne polskie odpowiedniki (podane w mianowniku jako forma bazowa).",
            "W zdaniach odmieniaj je przez przypadki zgodnie z polską gramatyką i rekcją przyimkową (np. '<Deskryptor> <Nazwa>' przyjmuje właściwe formy fleksyjne w kontekście).",
            "Harmonizacja deskryptorów: jeśli w zdaniu występuje już deskryptor, zachowaj pojedynczy deskryptor wraz z nazwą własną w odpowiednim przypadku bez powielania określenia kategorialnego."
        ]
        for src, raw_trg in (glossary_dict or {}).items():
            trg = self.clean_target_term(raw_trg)
            lines.append(f" • '{src}' => '{trg}'")

        if user_fallback_dict:
            lines.append("\n--- POMOCNICZE SUGESTIE SŁOWNIKOWE (NISKI PRIORYTET) ---")
            lines.append("Poniższe propozycje użytkownika stosuj WYŁĄCZNIE wtedy, gdy nie naruszają powyższego kanonu, kontekstu sceny ani naturalnej polszczyzny:")
            for src, raw_trg in user_fallback_dict.items():
                trg = self.clean_target_term(raw_trg)
                lines.append(f" • [Sugestia pomocnicza] '{src}' => '{trg}'")

        lines.append("----------------------------------------------------------------------------\n")
        return "\n".join(lines)

    @classmethod
    def clean_target_term(cls, trg: str) -> str:
        """Removes parenthetical clarifications and technical tags from target term."""
        if not trg:
            return ""
        cleaned = re.sub(r"\s*[\(\[].*?[\)\]]", "", trg).strip()
        return cleaned if cleaned else trg.strip()

    @classmethod
    def apply_deterministic_overrides(
        cls,
        text: str,
        glossary_dict: Dict[str, str],
        en_text: Optional[str] = None,
    ) -> Tuple[str, List[str]]:
        """
        Post-processing deterministic filter.
        Substitutes untranslated or erroneous terms with the enforced Polish form
        without duplicates or brackets.
        """
        if not text or not glossary_dict:
            return text, []

        modified = text
        applied_fixes = []

        HONORIFIC_TITLE_PREFIX_STEMS = (
            r"małżon[kc]",
            r"(?:panie|panią|pani|pań|panem|pan[aiueo]?)$",
            r"lady$",
            r"lord(?:a|owi|em|zie|ów|om)?$",
            r"nałożnic",
            r"powiernic",
            r"cesarz",
            r"król",
            r"księż|książ",
            r"mistrz",
            r"generał|general",
            r"kapitan",
            r"sierżan[tc]",
            r"profesor",
            r"doktor",
            r"siostr|sióstr",
            r"mnich|mnis",
            r"kapłan",
            r"(?:bogin|bóg$|bog[au]$|bogiem$)",
            r"naczelnik",
            r"szef",
            r"dowódc",
            r"namiestnik",
            r"hrabi|hrabin",
            r"baron",
            r"markiz",
            r"wicehrab",
            r"dyrektor",
            r"komendant",
            r"admirał",
            r"marszałk",
            r"wojewod",
            r"hetman",
            r"kanclerz",
            r"senator",
            r"minist(?:er|r)",
            r"szambelan",
            r"ekscelencj",
            r"wasz[aąe]",
        )
        _NON_ADJECTIVAL_WORDS = frozenset({
            "dzisiaj", "wczoraj", "tutaj", "później", "wcześniej", "raczej", "bardziej",
            "mniej", "więcej", "lepiej", "gorzej", "dalej", "bliżej", "wyżej", "niżej",
            "dawniej", "krócej", "dłużej", "szybciej", "chętniej", "najlepiej", "hej", "jej",
            "są", "mają", "będą", "mogą", "muszą", "chcą", "wiedzą", "lubią", "widzą",
            "słyszą", "czekają", "pytają", "idą", "stoją", "siedzą", "leżą", "żyją",
        })
        _OBLIQUE_RELATIONAL_BEFORE = frozenset({
            "ojciec", "ojca", "matka", "matki", "córka", "córki", "syn", "syna",
            "brat", "brata", "siostra", "siostry", "mąż", "męża", "żona", "żony",
            "przyjaciel", "przyjaciela", "przyjaciółka", "przyjaciółki",
            "kolega", "kolegi", "koleżanka", "koleżanki", "znajoma", "znajomej",
        })
        _OBLIQUE_PREPOSITIONS = frozenset({
            "z", "ze", "od", "do", "dla", "u", "bez", "przy", "przed", "nad", "pod", "po", "za", "o"
        })
        _TITULAR_VOC_OBLIQUE_WORDS = frozenset({
            "lordzie", "lorda", "lordowi", "lordem", "lord",
            "panie", "pana", "panu", "panem", "pani",
            "księciu", "księcia", "księciem", "księżniczko", "księżno",
            "hrabio", "hrabiego", "hrabiemu", "hrabią", "hrabino",
            "mistrzu", "mistrza", "mistrzowi", "mistrzem", "mistrzyni",
            "królu", "króla", "królowi", "królem", "królowo",
            "cesarzu", "cesarza", "cesarzowi", "cesarzem", "cesarzowo",
            "baronie", "barona", "baronowi", "baronem", "baronowo",
            "wicehrabio", "wicehrabiego", "wicehrabiemu",
            "ekscelencjo", "ekscelencję", "ekscelencji",
            "generale", "generała", "kapitanie", "kapitana",
            "wasza", "waszą", "waszej", "waszego", "waszemu",
            "sir", "lady",
        })
        _ROYAL_STYLE_NOUNS = frozenset({
            "mość", "mości", "wysokość", "wysokości", "miłość", "miłości", "cesarska", "królewska",
        })

        # Sort glossary by length descending so longer phrases match first
        sorted_glossary = sorted(glossary_dict.items(), key=lambda kv: len(kv[0]), reverse=True)

        for src, raw_trg in sorted_glossary:
            if not src or not raw_trg:
                continue

            # Stopword & safety protection: do not substitute single short words that collide with Polish
            if " " not in src and (len(src) < 3 or src.lower() in DANGEROUS_POLISH_HOMOGRAPHS):
                continue

            trg = cls.clean_target_term(raw_trg)
            if not trg or src.lower() == trg.lower():
                continue

            # Prevent duplication if target already exists
            if trg.lower() in modified.lower() and src.lower() in trg.lower():
                continue

            src_word_re = re.compile(rf"\b{re.escape(src)}\b", re.IGNORECASE)
            longer_conflicts: List[Tuple[str, str]] = []
            for k_other, v_other in sorted_glossary:
                if not k_other or not v_other or len(k_other) <= len(src):
                    continue
                if src.lower() in k_other.lower() and src_word_re.search(k_other):
                    longer_conflicts.append((k_other, cls.clean_target_term(v_other)))

            if en_text and longer_conflicts:
                src_en_total = len(src_word_re.findall(en_text))
                covered_by_longer = 0
                for k_other, _ in longer_conflicts:
                    covered_by_longer += len(re.findall(rf"\b{re.escape(k_other)}\b", en_text, re.IGNORECASE))
                if src_en_total > 0 and covered_by_longer >= src_en_total:
                    continue

            # Check if source term remains untranslated
            pattern_src = re.compile(rf"\b{re.escape(src)}\b", re.IGNORECASE)
            if pattern_src.search(modified):
                # Anti-Pleonasm & Honorific/Title Case Guard (OBS-34):
                # 1. Geographic/institutional descriptors ('<Deskryptor> <Nazwa>')
                # 2. Pure title/honorific prefix entries ('<Prefiks> <Core>' where src.lower() == core.lower())
                trg_parts = trg.split(" ", 1)
                has_desc = False
                desc_word = ""
                core_name = trg
                matched_grp = None
                if len(trg_parts) == 2:
                    desc_word = trg_parts[0]
                    core_name = trg_parts[1]
                    for grp in DESCRIPTOR_STEM_GROUPS:
                        if re.match(rf"^(?:{grp})", desc_word, re.IGNORECASE):
                            has_desc = True
                            matched_grp = grp
                            break

                is_honorific_prefixed = False
                honorific_prefix_words: List[str] = []
                if len(trg) > len(src) + 1 and trg.lower().endswith(" " + src.lower()):
                    prefix_phrase = trg[:-len(src)].strip()
                    honorific_prefix_words = [w for w in prefix_phrase.split() if w]
                    is_honorific_prefixed = bool(honorific_prefix_words)
                is_multiword_nominative_trg = len(trg.split()) >= 2

                def _sub_target(m):
                    m_s, m_e = m.start(), m.end()
                    raw_before = modified[:m_s]
                    clean_before = re.sub(r"(?:\\[Nnh]|\{[^}]*\})", " ", raw_before).rstrip()

                    # OBS-45 (i): Longer-key containment guard around matched span
                    for k_other, v_other in longer_conflicts:
                        for lm in re.finditer(rf"\b{re.escape(k_other)}\b", modified, re.IGNORECASE):
                            if lm.start() <= m_s and lm.end() >= m_e:
                                return m.group(0)
                        if v_other and len(v_other) > len(src):
                            for vm in re.finditer(rf"\b{re.escape(v_other)}\b", modified, re.IGNORECASE):
                                if vm.start() <= m_s and vm.end() >= m_e:
                                    return m.group(0)

                    if has_desc and matched_grp:
                        prev_word_match = re.search(r"\b([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]+)$", clean_before)
                        if prev_word_match:
                            prev_w = prev_word_match.group(1).lower()
                            if re.match(rf"^(?:{matched_grp})", prev_w, re.IGNORECASE):
                                return core_name

                    prev_word_match = re.search(r"\b([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+)$", clean_before)
                    if longer_conflicts and prev_word_match:
                        prev_w_lc = prev_word_match.group(1).lower()
                        for k_other, v_other in longer_conflicts:
                            if not v_other:
                                continue
                            k_toks = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", k_other)]
                            v_toks = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", v_other)]
                            pref_cand = k_toks[:-1] + (v_toks[:-1] if len(v_toks) >= 2 and src.lower() == v_toks[-1] else [])
                            if any(
                                len(pt) >= 4 and prev_w_lc.startswith(pt[:min(4, len(pt))])
                                for pt in pref_cand
                            ):
                                return m.group(0)

                    # OBS-45 (ii): Vocative / oblique titular precedence guard for multi-word nominative targets
                    if is_multiword_nominative_trg:
                        tail_chunk = re.split(r"[.!?;:\n]", clean_before)[-1].strip()
                        phrase_tail = tail_chunk.split(",")[-1].strip()
                        phrase_words = [
                            w.lower()
                            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", phrase_tail)
                        ]
                        if phrase_words:
                            last_w = phrase_words[-1]
                            if last_w in _TITULAR_VOC_OBLIQUE_WORDS or any(
                                re.match(rf"^(?:{stem})", last_w, re.IGNORECASE)
                                for stem in HONORIFIC_TITLE_PREFIX_STEMS
                            ):
                                return m.group(0)
                            if (
                                len(phrase_words) >= 2
                                and last_w in _ROYAL_STYLE_NOUNS
                                and phrase_words[-2] in _TITULAR_VOC_OBLIQUE_WORDS
                            ):
                                return m.group(0)

                    if is_honorific_prefixed:
                        if prev_word_match:
                            prev_w = prev_word_match.group(1).lower()
                            if any(re.match(rf"^(?:{stem})", prev_w, re.IGNORECASE) for stem in HONORIFIC_TITLE_PREFIX_STEMS):
                                return m.group(0)
                            for pw_ref in honorific_prefix_words:
                                pw_low = pw_ref.lower()
                                if len(pw_low) >= 4:
                                    stem_pref = pw_low[:max(4, len(pw_low) - 2)]
                                    if prev_w.startswith(stem_pref):
                                        return m.group(0)
                            if prev_w in _OBLIQUE_RELATIONAL_BEFORE:
                                return m.group(0)
                            if prev_w not in _NON_ADJECTIVAL_WORDS and re.search(
                                r"(?:[bcdfghjklmnpqrstvwxzłńśźż]ą|ej|ego|emu|ym|im|ych|ich)$",
                                prev_w,
                            ):
                                return m.group(0)
                        elif clean_before.endswith((",", "—", "–", "-")):
                            clause_body = re.split(r"[.!?;:\n]", clean_before[:-1])[-1]
                            clause_body = re.sub(r"(?:\\[Nn]|\{[^}]*\})", " ", clause_body)
                            clause_sub = clause_body.split(",")[-1].strip()
                            clause_words = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", clause_sub)]
                            has_rel_or_prep = any(
                                w in _OBLIQUE_RELATIONAL_BEFORE or w in _OBLIQUE_PREPOSITIONS
                                or any(re.match(rf"^(?:{stem})", w, re.IGNORECASE) for stem in HONORIFIC_TITLE_PREFIX_STEMS)
                                for w in clause_words
                            )
                            has_oblique_adj = any(
                                w not in _NON_ADJECTIVAL_WORDS
                                and re.search(r"(?:ej|ego|emu|ym|im|ych|ich|[bcdfghjklmnpqrstvwxzłńśźż]ą)$", w)
                                for w in clause_words
                            )
                            if clause_words and (has_rel_or_prep or has_oblique_adj):
                                return m.group(0)
                    # Standard 13.x-10a: Protect single-word proper surnames preceded by a middle initial
                    if (
                        src
                        and " " not in src
                        and src[0].isupper()
                        and re.search(r"(?:^|\s)[A-ZĄĆĘŁŃÓŚŹŻ]\.$", clean_before)
                    ):
                        return m.group(0)
                    return trg

                new_mod = pattern_src.sub(_sub_target, modified)
                if new_mod != modified:
                    modified = new_mod
                    applied_fixes.append(f"Wymuszenie słownika: '{src}' -> '{trg}'")

        # Sanitize toponymic and descriptor pleonasms & stuttering (Filar CLXXXIV - 0.00 PLN)
        from series_memory import sanitize_toponymic_pleonasms_and_stuttering
        modified = sanitize_toponymic_pleonasms_and_stuttering(modified)

        # Clean duplicate parentheses
        modified = re.sub(r"\(([^)]+)\)\s*\(\1\)", r"(\1)", modified)
        modified = re.sub(r"\s+", " ", modified).strip()

        return modified, applied_fixes
