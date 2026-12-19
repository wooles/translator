# -*- coding: utf-8 -*-
"""
AVT Line Formatting & Segmentation Module (Netflix Timed Text & Szarkowska Style Guide).
Contains:
1. Syntactic line-breaking (Syntactic Cohesion & Pyramiding) with safe character limits per line.
2. Strict prohibition of three-line subtitles (maximum 2 lines per subtitle event).
3. Preservation of grammatical phrases and elimination of orphan words.
4. Reading speed monitoring (CPS - Characters Per Second).
"""

import re
from typing import List, Tuple, Optional

ASS_VECTOR_DRAWING_RE = re.compile(r"\{[^}]*\\\s*p[1-9]\d*(?=[\\\s}])")
_RAW_ASS_VECTOR_BODY_RE = re.compile(
    r"^\s*m\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?"
    r"(?:\s+(?:[mnlbsp](?:\s+-?\d+(?:\.\d+)?)+|c))+\s*$",
    re.IGNORECASE,
)


def is_ass_vector_drawing(text: Optional[str]) -> bool:
    """
    Zwraca True wyłącznie dla zdarzeń ASS uruchamiających tryb rysowania wektorowego
    (\\p1, \\p2, \\p4 itd. wewnątrz bloku {...}, także ze spacją po '\\')
    albo surowych ciał ścieżek wektorowych ASS (m x y l/b/s/n/p/c ...).
    NIE dopasowuje \\pos(...), \\p0 bez \\p[1-9] ani zwykłego tekstu/szyldów.
    """
    if not text:
        return False
    if ASS_VECTOR_DRAWING_RE.search(text):
        return True
    body = re.sub(r"\{[^}]*\}", "", text).strip()
    if len(body) >= 7 and body[0] in ("m", "M") and body[1].isspace():
        if _RAW_ASS_VECTOR_BODY_RE.match(body):
            return True
    return False

# Safe maximum number of characters per line in subtitle formatting
MAX_LINE_LENGTH = 38

# Safe reading speed ceiling (Netflix standard: 17 CPS for adult content)
SAFE_CPS_LIMIT = 17.0

# Prepositions and conjunctions after which a line break is strictly prohibited
NO_BREAK_AFTER = {
    "w", "z", "do", "na", "o", "od", "po", "ze", "za", "we", "ku", "bez", "dla",
    "i", "a", "że", "bo", "czy", "by", "jak", "gdy", "co", "nie", "lecz", "ale"
}

# Standard 14.x-0d / B1-4 (Z1-pure): Closed Polish function words & auxiliaries + inflectional verb guard at index 0
_SENTENCE_START_NON_NAME_WORDS = frozenset({
    # Spójniki i partykuły
    "i", "a", "ale", "lecz", "lub", "albo", "czy", "że", "żeby", "aby", "by", "iż",
    "bo", "ponieważ", "gdyż", "skoro", "jeśli", "jeżeli", "gdy", "gdyby", "choć",
    "chociaż", "zanim", "dopóki", "więc", "zatem", "toteż", "dlatego", "ani", "niż",
    "jak", "jakby", "niby", "oby", "niech", "oto", "no", "nie", "tak", "nad", "pod",
    "przed", "za", "po", "przy", "bez", "dla", "od", "do", "we", "ze", "na", "w", "z", "o", "u",
    "ku", "przez", "wśród", "pośród", "obok", "koło", "mimo", "wobec", "wbrew", "dzięki",
    "przeciw", "przeciwko", "między", "pomiędzy", "poza", "podczas", "według", "wskutek",
    # Zaimki osobowe, zwrotne, wskazujące, dzierżawcze, względne i pytajne (pełne paradygmaty)
    "ja", "mnie", "mi", "mną", "mię",
    "ty", "cię", "ciebie", "ci", "tobie", "tobą",
    "on", "jego", "go", "mu", "jemu", "nim", "niego", "niemu",
    "ona", "jej", "ją", "niej", "nią",
    "ono", "my", "nas", "nam", "nami", "wy", "was", "wam", "wami",
    "oni", "one", "ich", "im", "nich", "nimi",
    "się", "siebie", "sobie", "sobą",
    "ten", "ta", "to", "tego", "temu", "tym", "tą", "tę", "tej", "ci", "te", "tych", "tymi",
    "tamten", "tamta", "tamto", "tamtego", "tamtej", "tamtym", "tamtą", "tamtych",
    "taki", "taka", "takie", "takiego", "takiej", "takim", "taką", "tacy", "takich", "takimi",
    "mój", "moja", "moje", "mojego", "mojej", "moją", "moim", "moi", "moich", "moimi",
    "twój", "twoja", "twoje", "twojego", "twojej", "twoją", "twoim", "twoi", "twoich", "twoimi",
    "swój", "swoja", "swoje", "swojego", "swojej", "swoją", "swoim", "swoi", "swoich", "swoimi",
    "nasz", "nasza", "nasze", "naszego", "naszej", "naszą", "naszym", "nasi", "naszych", "naszymi",
    "wasz", "wasza", "wasze", "waszego", "waszej", "waszą", "waszym", "wasi", "waszych", "waszymi",
    "kto", "kogo", "komu", "kim", "co", "czego", "czemu", "czym",
    "ktoś", "kogoś", "komuś", "kimś", "coś", "czegoś", "czemuś", "czymś",
    "nikt", "nikogo", "nikomu", "nikim", "nic", "niczego", "niczemu", "niczym",
    "każdy", "każda", "każde", "każdego", "każdej", "każdym", "każdą", "każdyż",
    "wszyscy", "wszystkie", "wszystkich", "wszystkim", "wszystko", "wszystkiego", "wszystkiemu", "wszystkimi",
    "sam", "sama", "samo", "samego", "samej", "samym", "samą", "sami", "samych", "samymi",
    "który", "która", "które", "którego", "której", "którym", "którą", "którzy", "których", "którymi",
    "jaki", "jaka", "jakie", "jakiego", "jakiej", "jakim", "jaką", "jacy", "jakich", "jakimi",
    "czyj", "czyja", "czyje", "czyjego", "czyjej", "czyim", "czyją", "czyich",
    "inny", "inna", "inne", "innego", "innej", "innym", "inną", "inni", "innych", "innymi",
    "jeden", "jedna", "jedno", "jednego", "jednej", "jednym", "jedną",
    "dwa", "dwie", "dwóch", "dwaj", "trzy", "trzech", "cztery", "czterech", "pięć", "sześć",
    "kilka", "kilku", "wiele", "wielu", "parę", "paru", "oba", "obie", "obaj", "obu", "obydwa", "obydwie",
    # Przysłówki, partykuły dyskursu i czasowniki posiłkowe
    "gdzie", "kiedy", "dlaczego", "czemu", "dokąd", "skąd", "którędy", "chyba", "może", "jednak",
    "przecież", "wtedy", "potem", "teraz", "zawsze", "nigdy", "właśnie", "dzisiaj", "dziś",
    "wczoraj", "jutro", "tutaj", "tu", "tam", "stąd", "zaraz", "nadal", "wciąż", "już", "jeszcze",
    "tylko", "nawet", "również", "też", "także", "bardzo", "zbyt", "naprawdę", "dokładnie",
    "oczywiście", "pewnie", "zresztą", "prawie", "niemal", "całkiem", "zupełnie", "trochę", "nieco",
    "więcej", "mniej", "dużo", "mało", "często", "rzadko", "czasem", "czasami", "wcześniej",
    "później", "wkrótce", "natychmiast", "razem", "osobno", "lepiej", "gorzej", "dobrze", "źle",
    "świetnie", "prawda", "serio", "jasne", "dobra", "spoko", "nareszcie", "wreszcie", "niestety",
    "hej", "och", "uch", "ech", "aha",
    "jestem", "jesteś", "jest", "jesteśmy", "jesteście", "są",
    "był", "była", "było", "byli", "były", "będzie", "będę", "będziesz", "będziemy", "będziecie", "będą", "być",
    "mam", "masz", "ma", "mamy", "macie", "mają", "miał", "miała", "miało", "mieli", "miałem", "miałam",
    "chcę", "chcesz", "chce", "chcemy", "chcecie", "chcą", "chciał", "chciała", "muszę", "musisz", "musi",
    "musimy", "muszą", "mogę", "możesz", "możemy", "możecie", "mogą", "mógł", "mogła", "mogłem", "mogłam",
    "wiem", "wiesz", "wie", "wiemy", "wiecie", "wiedzą", "widzę", "widzisz", "widzi", "widzimy",
    "słyszę", "słyszysz", "słuchaj", "spójrz", "zobacz", "patrz", "czekaj", "chodź", "proszę", "wybacz",
    "przepraszam", "dziękuję", "pamiętaj", "stało", "dzieje", "chodzi", "zależy", "brakuje", "wystarczy",
})
_SENTENCE_START_VERB_SUFFIX_RE = re.compile(
    r"(?:łem|łam|łeś|łaś|liśmy|łyśmy|liście|łyście|łbym|łabym|łbyś|łabyś|bym|byś)$"
)
_SENTENCE_START_PL_VERB_END_RE = re.compile(
    r"(?:emy|imy|acie|ecie|ąć|eć|ić|yć)$"
)


def _is_sentence_start_non_name(word: str) -> bool:
    """
    Standard B1-4 (Z1-pure): Returns True when a capitalized sentence-initial word
    belongs to closed Polish function/auxiliary classes or carries unambiguous
    verbal morphology (-łem/-łam/-łeś/-łaś/-liśmy/-łyśmy/-liście/-łyście/-bym/-byś/
    -emy/-imy/-acie/-ecie or infinitive -ąć/-eć/-ić/-yć), so it is never glued
    to an adjacent Title-Case proper name as a single first+last name pair.
    """
    w = (word or "").strip().lower()
    if not w:
        return False
    if w in _SENTENCE_START_NON_NAME_WORDS:
        return True
    if len(w) >= 4 and _SENTENCE_START_VERB_SUFFIX_RE.search(w):
        return True
    if len(w) >= 4 and _SENTENCE_START_PL_VERB_END_RE.search(w):
        # Require >= 5 chars for ASCII vowel endings (-emy/-imy/-acie/-ecie) to spare short foreign names
        if w.endswith(("ć",)):
            return True
        if len(w) >= 5:
            return True
    return False


_TITLE_CASE_PROPER_TOKEN_RE = re.compile(r"^[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż'’-]+$")
_PROPER_SPLIT_PUNCT_END = frozenset(".!?,;:…—–-)]”»")


def _is_proper_name_pair_split(left_words: List[str], right_words: List[str]) -> bool:
    """
    Returns True when a candidate line break falls directly between two adjacent
    Title-Case tokens forming a likely multi-word proper name (first + last name).
    """
    if not left_words or not right_words:
        return False
    l_raw = re.sub(r"\{[^}]*\}", "", left_words[-1]).strip()
    r_raw = re.sub(r"\{[^}]*\}", "", right_words[0]).strip()
    if not l_raw or not r_raw:
        return False
    if l_raw[-1] in _PROPER_SPLIT_PUNCT_END:
        return False
    l_tok = l_raw.strip("\"'„”«»()[]")
    r_tok = r_raw.strip("\"'„”«»()[]").rstrip(".!?,;:…—–-\"'„”«»()[]")
    if not (_TITLE_CASE_PROPER_TOKEN_RE.match(l_tok) and _TITLE_CASE_PROPER_TOKEN_RE.match(r_tok)):
        return False
    if len(left_words) == 1 and _is_sentence_start_non_name(l_tok):
        return False
    return True

def clean_text_for_len(text: str) -> str:
    """Strips ASS/HTML formatting tags for accurate length and CPS measurement."""
    if not text:
        return ""
    if is_ass_vector_drawing(text):
        return text
    # Strip ASS tags {...}
    cleaned = re.sub(r"\{[^}]*\}", "", text)
    # Strip HTML tags
    cleaned = re.sub(r"</?[^>]+>", "", cleaned)
    # Normalize line breaks and ASS hard-space (\h) runs so padding never inflates word/line length (B2-8)
    cleaned = cleaned.replace("\\N", " ").replace("\\n", " ").replace("\n", " ")
    cleaned = re.sub(r"(?:\\h)+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()

def calculate_cps(text: str, start_ms: int, end_ms: int) -> Tuple[float, bool]:
    """
    Calculates reading speed in Characters Per Second (CPS).
    Returns: (cps_value, exceeds_limit_flag)
    """
    duration_s = max(0.3, (end_ms - start_ms) / 1000.0)
    clean = clean_text_for_len(text)
    cps = len(clean) / duration_s
    is_fast = cps > SAFE_CPS_LIMIT
    return round(cps, 1), is_fast

def _strip_orphan_pipes_around_breaks(text: str, is_ass: bool = True) -> str:
    """Standard 15.1 (DOM-6b): Removes orphan '|' separators adjacent to line breaks, even across ASS override tags."""
    if not text or "|" not in text:
        return text
    if is_ass:
        out = re.sub(r"(\\N)((?:\s*\{[^}]*\})*)\s*(?:\|\s*)+", r"\1\2", text)
        out = re.sub(r"(?:\s*\|)+((?:\s*\{[^}]*\})*)\s*(\\N)", r"\1\2", out)
        return out
    out = re.sub(r"(\n)\s*(?:\|\s*)+", r"\1", text)
    out = re.sub(r"(?:\s*\|)+\s*(\n)", r"\1", out)
    return out


def split_subtitle_syntactically(text: str, max_line_len: int = MAX_LINE_LENGTH, is_ass: bool = True, is_sign: bool = False) -> str:
    """
    Splits subtitle into MAXIMUM 2 lines preserving syntactic cohesion (AVT)
    and pyramiding structure (bottom line longer than or equal to top line).
    For on-screen signs and title cards (is_sign=True) applies narrower limit (max 24 chars/line).
    Eliminates 3-line stairs and hanging single words.
    """
    if not text:
        return ""
    if is_ass_vector_drawing(text):
        return text
    # Standard 15.2 (DOM-B): Skip re-wrapping when ASS brace tags are unbalanced (prevents tag corruption)
    if is_ass and text.count("{") != text.count("}"):
        return text
    if is_ass and text.startswith("{"):
        text = re.sub(r"^(?:\{\s*\})+", "", text)
        if not text:
            return ""

    sep = "\\N" if is_ass else "\n"

    # Extract ASS tag prefix (e.g. {\pos(..)})
    prefix_match = re.match(r"^((?:\{[^}]+\})+)", text)
    ts_prefix = prefix_match.group(1) if prefix_match else ""
    raw_content = text[len(ts_prefix):].strip()
    orig_break_count = len(re.findall(r"\\N|\\n|\n", raw_content))
    raw_no_tags = re.sub(r"\{[^}]*\}", "", raw_content)
    had_double_n_in_input = r"\NN" in raw_no_tags
    input_cap_n_words = frozenset(re.findall(r"\bN[a-ząćęłńóśźż]+\b", raw_no_tags))

    def _finalize_split(out_str: str) -> str:
        if not out_str:
            return out_str
        if is_ass:
            segs = re.split(r"(\{[^}]*\})", out_str)
            for idx_s, seg in enumerate(segs):
                if not seg or (seg.startswith("{") and seg.endswith("}")):
                    continue
                seg = re.sub(r"(?:\s*\\N\s*){2,}", r"\\N", seg)
                seg = re.sub(r"[ \t]+\\N", r"\\N", seg)
                seg = re.sub(r"\\N(?:\s*\|\s*)+", r"\\N", seg)
                seg = re.sub(r"(?:\s*\|\s*)+\\N", r"\\N", seg)
                if not had_double_n_in_input and r"\NN" in seg:
                    def _repair_spurious_double_n(match: re.Match) -> str:
                        cand_word = match.group(1)
                        if cand_word in input_cap_n_words:
                            return match.group(0)
                        return r"\N" + cand_word[1:]

                    seg = re.sub(
                        r"(?<=[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż,])\\N(N[a-ząćęłńóśźż]+)",
                        _repair_spurious_double_n,
                        seg,
                    )
                segs[idx_s] = seg
            joined = "".join(segs)
            joined = re.sub(r"[ \t]+((?:\{[^}]*\})+\\N)", r"\1", joined)
            return _strip_orphan_pipes_around_breaks(joined, is_ass=True)
        out_n = _strip_orphan_pipes_around_breaks(out_str, is_ass=False)
        return re.sub(r"\n{2,}", "\n", out_n)

    # Standard P19 0l-1 / 14.x-0j-3:
    # Enforce narrow 18 CPL wrapping ONLY when explicit \pos/\move coordinates exist AND clean text length <= 120.
    # Pure alignment tags without \pos/\move (e.g. {\an7}, {\an1}, {\an3}, {\an9}) use 34 CPL,
    # and long multi-sentence blocks (> 120 clean chars, e.g. chats or phone/book descriptions) wrap at <= 38 CPL.
    raw_clean_str = clean_text_for_len(raw_content)
    raw_clean_len = len(raw_clean_str)
    raw_word_count = len(raw_clean_str.split())
    has_explicit_pos_or_move = (r"\pos" in ts_prefix) or (r"\move" in ts_prefix)
    has_side_an = (
        r"\an" in ts_prefix
        and "an8" not in ts_prefix
        and "an2" not in ts_prefix
        and "an5" not in ts_prefix
    )
    is_long_sign_block = raw_clean_len > 120
    is_tight_pos = has_explicit_pos_or_move and (not is_long_sign_block)
    is_centered_sign = (r"\an5" in ts_prefix) and not has_explicit_pos_or_move
    is_positioned_sign = is_tight_pos or is_sign or is_centered_sign or has_side_an

    # B2-8 (SIGN_TAG_CORRUPTION): Preserve intentional multi-line sign structure containing inline ASS override tags
    if is_positioned_sign and orig_break_count >= 1 and re.search(r"\{[^}]*\\[^}]*\}", raw_content):
        return _finalize_split(f"{ts_prefix}{raw_content}")

    if is_tight_pos:
        # B2-8 / Standard 15.2 (DOM-B): Consistent CPL thresholds for all multi-word \pos/\move blocks
        # (prevents 7-line narrow vertical columns regardless of is_sign flag).
        if raw_clean_len > 65 and raw_word_count >= 6:
            max_line_len = max(min(max_line_len, 36), 34)
        elif raw_clean_len > 45 and raw_word_count >= 3:
            max_line_len = max(min(max_line_len, 26), 24)
        else:
            max_line_len = min(max_line_len, 18)
    elif is_long_sign_block and is_positioned_sign:
        max_line_len = min(max_line_len, 38)
    elif is_sign or is_centered_sign or has_side_an:
        max_line_len = min(max_line_len, 34)

    orig_2line_candidate: Optional[str] = None
    orig_2line_max_part: int = 999999

    # 1. PRESERVE EXPLICIT 2-LINE DIVISION & DUAL-SPEAKER DIALOGUES (Filar LVII / Netflix AVT / B2-8)
    if ("\\N" in raw_content or "\\n" in raw_content or "\n" in raw_content):
        existing_parts = [p.strip() for p in re.split(r"\\N|\\n|\n", raw_content) if p.strip()]
        if len(existing_parts) == 2:
            tags0_m = re.match(r"^((?:\{[^}]*\})*)\s*[-–—]?\s*(.+)$", existing_parts[0], re.DOTALL)
            tags1_m = re.match(r"^((?:\{[^}]*\})*)\s*[-–—]?\s*(.+)$", existing_parts[1], re.DOTALL)
            tags0 = (tags0_m.group(1) if tags0_m else "")
            clean_p0 = (tags0_m.group(2) if tags0_m else existing_parts[0]).strip()
            tags1 = (tags1_m.group(1) if tags1_m else "")
            clean_p1 = (tags1_m.group(2) if tags1_m else existing_parts[1]).strip()

            # B2-8 (SIGN_IDEMPOTENCE_FAILURE): Never coerce decorative or single-dash signs into dual-speaker blocks
            is_dual_speaker = (not is_sign) and (
                existing_parts[0].startswith(("-", "–", "—")) or
                existing_parts[1].startswith(("-", "–", "—")) or
                bool(re.search(r"^[-–—]", clean_p0)) or
                bool(re.search(r"^[-–—]", clean_p1))
            )
            if is_dual_speaker:
                clean_p0 = re.sub(r"^[-–—]\s*", "", clean_p0).strip()
                clean_p1 = re.sub(r"^[-–—]\s*", "", clean_p1).strip()
                eff_p0_tag = tags0 if tags0 else ts_prefix
                return _finalize_split(f"{eff_p0_tag}- {clean_p0}{sep}{tags1}- {clean_p1}")

            clean_e0 = clean_text_for_len(existing_parts[0])
            clean_e1 = clean_text_for_len(existing_parts[1])
            len_p0 = len(clean_e0)
            len_p1 = len(clean_e1)
            orig_2line_candidate = _finalize_split(f"{ts_prefix}{existing_parts[0]}{sep}{existing_parts[1]}")
            orig_2line_max_part = max(len_p0, len_p1)
            target_limit = max(24, max_line_len) if is_tight_pos else (36 if is_sign else 38)
            e0_words = clean_e0.split()
            e1_words = clean_e1.split()
            last_w0 = re.sub(r"[^\w]", "", e0_words[-1].lower()) if e0_words else ""
            has_existing_orphan = (
                len(e0_words) <= 1
                or len(e1_words) <= 1
                or (last_w0 in NO_BREAK_AFTER)
            )
            eff_keep_limit = 42 if (not is_positioned_sign and max_line_len >= 38) else target_limit
            if (len_p0 <= target_limit and len_p1 <= target_limit) or (
                not is_positioned_sign
                and max_line_len >= 38
                and not has_existing_orphan
                and len_p0 <= eff_keep_limit
                and len_p1 <= eff_keep_limit
            ):
                return orig_2line_candidate
        elif is_positioned_sign and (len(existing_parts) >= 4 or (len(existing_parts) == 3 and raw_clean_len > 48)) and " | " not in re.sub(r"\{[^}]*\}", "", raw_content):
            # Standard 15.1 (DOM-6b idempotence): Preserve already-wrapped multi-line positioned signs
            # (> 48 chars or 4+ lines) when every line fits within max_line_len (or is a single unsplittable word).
            # Short 3-line signs (<= 48 chars) continue to 2-line folding per B2-8 / normalize_ass_tags_and_sign_layout.
            if all(
                (len(clean_text_for_len(ep)) <= max_line_len or len(clean_text_for_len(ep).split()) <= 1)
                for ep in existing_parts
            ):
                return _finalize_split(f"{ts_prefix}{sep.join(existing_parts)}")

    # 1b. DETECT IN-LINE DUAL-SPEAKER DIALOGUE TURNS (Filar LVII)
    # E.g. "Gratulacje... - Rozpacz po przegranej..." -> "- Gratulacje...\N- Rozpacz po przegranej..."
    # E.g. "...i utracie wszystkiego... - Dziękuję..." -> "- ...i utracie wszystkiego...\N- Dziękuję..."
    dual_turn_match = re.match(r"^[-–—]?\s*(.+?(?:[.!?…]+|\]|\))\s*)[-–—]\s*((?:\{[^}]*\})*\s*[-–—]?\s*[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż…\[].+)$", raw_content)
    if dual_turn_match and not is_positioned_sign:
        p1 = re.sub(r"^[-–—]\s*", "", dual_turn_match.group(1)).strip()
        p2_raw = dual_turn_match.group(2).strip()
        tags_p2_m = re.match(r"^((?:\{[^}]*\})*)\s*[-–—]?\s*(.+)$", p2_raw, re.DOTALL)
        tags_p2 = tags_p2_m.group(1) if tags_p2_m else ""
        clean_p2 = (tags_p2_m.group(2) if tags_p2_m else p2_raw).strip()
        clean_p2 = re.sub(r"^[-–—]\s*", "", clean_p2).strip()
        return _finalize_split(f"{ts_prefix}- {p1}{sep}{tags_p2}- {clean_p2}")

    # Normalize existing line breaks into single space to reconstruct clean 2-line break
    normalized_content = re.sub(r"\\N|\\n|\n", " ", raw_content)
    normalized_content = re.sub(r"\s+", " ", normalized_content).strip()

    # Standard 15.1 (DOM-6b): When splitting a sign/caption containing ' | ', convert ' | ' directly to line break sep
    # (for short <= 48 char signs, replace ' | ' with space so B2-8 2-line folding remains 100% idempotent;
    # for longer signs, keep pipe-chunk splits only when every resulting line fits <= max_line_len).
    if is_positioned_sign and " | " in re.sub(r"\{[^}]*\}", "", normalized_content) and len(clean_text_for_len(normalized_content)) > max_line_len:
        pipe_segs = re.split(r"(\{[^}]*\})", normalized_content)
        rebuilt_segs = [
            ps if ps.startswith("{") else re.sub(r"\s*\|\s*", lambda _m: sep, ps)
            for ps in pipe_segs
        ]
        pipe_split = "".join(rebuilt_segs)
        pipe_chunks = [c.strip() for c in pipe_split.split(sep) if c.strip()]
        pipe_clean_len = len(clean_text_for_len(" ".join(pipe_chunks)))
        if len(pipe_chunks) >= 2 and pipe_clean_len <= 48:
            normalized_content = " ".join(pipe_chunks)
        elif len(pipe_chunks) >= 2:
            out_chunks = []
            for pc in pipe_chunks:
                if len(clean_text_for_len(pc)) > max_line_len:
                    out_chunks.append(split_subtitle_syntactically(pc, max_line_len=max_line_len, is_ass=is_ass, is_sign=is_sign))
                else:
                    out_chunks.append(pc)
            cand_pipe = _finalize_split(f"{ts_prefix}{sep.join(out_chunks)}")
            cand_body = cand_pipe[len(ts_prefix):] if ts_prefix and cand_pipe.startswith(ts_prefix) else cand_pipe
            cand_lines = [cl.strip() for cl in cand_body.split(sep) if cl.strip()]
            if all((len(clean_text_for_len(cl)) <= max_line_len or len(clean_text_for_len(cl).split()) <= 1) for cl in cand_lines):
                return cand_pipe
            normalized_content = " ".join(pipe_chunks)

    # 1c. Sanitize chained bracket groups for signs (e.g. "[ A ] [ B ]" -> "A\NB" or "ODCINEK 10\NTYTUŁ 1\NTYTUŁ 2")
    if is_positioned_sign and re.search(r"\]\s*\[", raw_content):
        bracket_chunks = [re.sub(r"[\[\]]", "", c).strip() for c in re.split(r"\s*\]\s*\[\s*", raw_content) if c.strip()]
        if len(bracket_chunks) > 1:
            first_ep = re.match(r"^(ODCINEK|Odcinek|ROZDZIAŁ|Rozdział|AKT|Akt|CZĘŚĆ|Część|EPIZOD|Epizod)\s+(\d+|[IVXLCDM]+)$", bracket_chunks[0])
            if first_ep:
                ep_prefix = f"{first_ep.group(1)} {first_ep.group(2)}"
                formatted_sub_chunks = []
                for bc in bracket_chunks[1:]:
                    bc_clean = re.sub(r"^[\s:–—\-]+", "", bc).strip()
                    if len(clean_text_for_len(bc_clean)) > 45:
                        formatted_sub_chunks.append(split_subtitle_syntactically(bc_clean, max_line_len=38, is_ass=is_ass, is_sign=True))
                    elif bc_clean:
                        formatted_sub_chunks.append(bc_clean)
                return f"{ts_prefix}{ep_prefix}{sep}{sep.join(formatted_sub_chunks)}"
            else:
                formatted_sub_chunks = []
                for bc in bracket_chunks:
                    if len(clean_text_for_len(bc)) > max_line_len:
                        formatted_sub_chunks.append(split_subtitle_syntactically(bc, max_line_len=max_line_len, is_ass=is_ass, is_sign=True))
                    elif bc:
                        formatted_sub_chunks.append(bc)
                return f"{ts_prefix}{sep.join(formatted_sub_chunks)}"

    # 2. AUTOMATIC FORMATTING FOR EPISODE/CHAPTER TITLE CARDS (Filar XCVIII)
    # E.g. "ODCINEK 53 STWORZYĆ OJCZYZNĘ" -> "ODCINEK 53\NSTWORZYĆ OJCZYZNĘ"
    # E.g. "ODCINEK 53: STWORZYĆ OJCZYZNĘ" -> "ODCINEK 53\NSTWORZYĆ OJCZYZNĘ"
    # E.g. "ROZDZIAŁ 12 NOWY POCZĄTEK" -> "ROZDZIAŁ 12\NNOWY POCZĄTEK"
    # E.g. "[ ODCINEK 10 ] [ DZIEWIĘĆDZIESIĄT PROCENT WSZYSTKIEGO TO CHŁAM ] [ BY POKONAĆ MAMĘ, POTRZEBUJĘ „PRZYJACIÓŁ” ]"
    ep_match = re.match(r"^\[?\s*(ODCINEK|Odcinek|ROZDZIAŁ|Rozdział|AKT|Akt|CZĘŚĆ|Część|EPIZOD|Epizod)\s+(\d+|[IVXLCDM]+)\s*\]?(?:\s*[:–-]\s*|\s*\]\s*\[\s*|\s+)(.+)$", normalized_content)
    if ep_match:
        ep_prefix = f"{ep_match.group(1)} {ep_match.group(2)}"
        ep_title = ep_match.group(3).strip()
        ep_title = re.sub(r"^[\s\]\[:–—\-]+", "", ep_title).strip()
        ep_title = re.sub(r"[\s\]\[]+$", "", ep_title).strip()
        if ep_title:
            if re.search(r"\]\s*\[", ep_title):
                raw_chunks = re.split(r"\s*\]\s*\[\s*", ep_title)
            elif "\\N" in ep_title or "\n" in ep_title:
                raw_chunks = re.split(r"\\N|\\n|\n", ep_title)
            else:
                raw_chunks = [ep_title]

            clean_chunks = [re.sub(r"[\[\]]", "", c).strip() for c in raw_chunks if c.strip()]
            formatted_chunks = []
            target_limit = 45
            for ch in clean_chunks:
                ch_clean = re.sub(r"^[\s:–—\-]+", "", ch).strip()
                if not ch_clean:
                    continue
                if len(clean_text_for_len(ch_clean)) > target_limit:
                    sub_split = split_subtitle_syntactically(ch_clean, max_line_len=38, is_ass=is_ass, is_sign=True)
                    formatted_chunks.append(sub_split)
                else:
                    formatted_chunks.append(ch_clean)

            if formatted_chunks:
                return f"{ts_prefix}{ep_prefix}{sep}{sep.join(formatted_chunks)}"

    clean_full = clean_text_for_len(normalized_content)
    if len(clean_full) <= max_line_len:
        return f"{ts_prefix}{normalized_content}"

    words = normalized_content.split()
    if len(words) <= 1:
        return f"{ts_prefix}{normalized_content}"

    # For long texts (written letters, notes, manifestos, documents > 120 chars, or long signs > 68 chars)
    # wrap into balanced lines of max_line_len to prevent horizontal screen overflow.
    # B2-8: Remove orig_break_count dependence from is_short_positioned_sign so 2-line vs multi-line
    # selection is a pure function of clean text length (100% idempotent across sign chain passes).
    is_short_positioned_sign = is_positioned_sign and (len(clean_full) <= 48)
    should_wrap_multi = (
        (is_positioned_sign and not is_short_positioned_sign and len(clean_full) > max_line_len * 2)
        or (len(clean_full) > 120)
    )
    if should_wrap_multi:
        wrapped_lines = []
        current_words = []
        current_len = 0
        for w in words:
            w_len = len(clean_text_for_len(w))
            # Split if line exceeds max_line_len or at clause punctuation with sufficient length
            should_break = False
            if current_words:
                if current_len + 1 + w_len > max_line_len:
                    should_break = True
                elif is_positioned_sign and current_words[-1] in ["–", "-", "—", ":"]:
                    should_break = True
                elif current_words[-1].endswith(("!", "?", ".")) and current_len >= 28:
                    should_break = True

            if should_break:
                last_w = re.sub(r"[^\w]", "", clean_text_for_len(current_words[-1]).lower())
                # Avoid breaking right after prepositions/conjunctions (Standard 15.2 DOM-B & 15.3 DOM-4 orphan pull CPL guard)
                if last_w in NO_BREAK_AFTER and len(current_words) > 1:
                    orphan_len = len(clean_text_for_len(current_words[-1]))
                    if orphan_len + 1 + w_len <= max_line_len:
                        orphan = current_words.pop()
                        wrapped_lines.append(" ".join(current_words))
                        current_words = [orphan, w]
                        current_len = orphan_len + 1 + w_len
                        continue
                wrapped_lines.append(" ".join(current_words))
                current_words = [w]
                current_len = w_len
                continue

            current_words.append(w)
            current_len += (1 + w_len) if current_len > 0 else w_len

        if current_words:
            wrapped_lines.append(" ".join(current_words))
        if is_sign and orig_2line_candidate is not None and len(wrapped_lines) <= 2:
            cand_max = max((len(clean_text_for_len(wl)) for wl in wrapped_lines), default=0)
            if cand_max >= orig_2line_max_part:
                return orig_2line_candidate
        return _finalize_split(f"{ts_prefix}{sep.join(wrapped_lines)}")

    if is_short_positioned_sign and len(clean_full) > max_line_len * 2:
        max_line_len = max(max_line_len, 24)

    best_split_idx = -1
    best_score = -999999.0
    best_le42_idx = -1
    best_le42_score = -999999.0
    best_min_max_idx = -1
    best_min_max_len = 999999
    best_min_max_score = -999999.0
    cpl_hard_ceiling = max(42, max_line_len) if (not is_positioned_sign and max_line_len >= 38) else max_line_len

    total_clean_len = len(clean_full)
    target_midpoint = total_clean_len / 2.0

    for i in range(1, len(words)):
        left_words = words[:i]
        right_words = words[i:]

        left_str = " ".join(left_words)
        right_str = " ".join(right_words)

        len_left = len(clean_text_for_len(left_str))
        len_right = len(clean_text_for_len(right_str))

        score = 0.0

        # Penalties for exceeding max line length (Standard 14.x-0i B3: 150.0/char for dialogue)
        if len_left > max_line_len:
            score -= (len_left - max_line_len) * (200.0 if is_positioned_sign else 150.0)
        if len_right > max_line_len:
            score -= (len_right - max_line_len) * (200.0 if is_positioned_sign else 150.0)

        last_word_left = re.sub(r"[^\w]", "", left_words[-1].lower())
        first_word_right = re.sub(r"[^\w]", "", right_words[0].lower())

        # 1. Strict penalty for breaking after prepositions/conjunctions
        if last_word_left in NO_BREAK_AFTER:
            score -= 1000.0

        # 2. Penalty for single hanging word at start or end (disabled for signs where single name at end is normal)
        if not is_positioned_sign:
            if len(left_words) == 1:
                score -= 300.0
            if len(right_words) == 1:
                score -= 300.0
            # 2b. Standard 14.x-0d: Penalize splitting two-word Title-Case proper name pairs across \N
            if _is_proper_name_pair_split(left_words, right_words):
                score -= 600.0

        # 3. Bonus for punctuation breaks at clause boundary & title separators
        if left_words[-1] in ["–", "-", "—", ":"] or left_words[-1].endswith(("–", "-", "—", ":")):
            score += 400.0
        elif left_words[-1].endswith((".", "!", "?", "...", ";")):
            score += 250.0
        elif left_words[-1].endswith(","):
            score += 180.0

        # 4. Bonus for breaking before subordinate conjunctions
        if first_word_right in {"że", "bo", "ponieważ", "więc", "jeśli", "gdy", "kiedy", "chociaż", "dlatego", "który", "która", "które", "by", "aby", "żeby", "jak"}:
            score += 160.0

        # 5. Pyramiding rule (Netflix AVT): bottom line should be longer than or equal to top line (dialogue only)
        if not is_positioned_sign:
            diff = len_right - len_left
            if 0 <= diff <= 16:
                score += 200.0  # High bonus for proper pyramiding
            elif diff < 0:
                score -= abs(diff) * 15.0  # Penalty for inverted pyramid

        # 6. Center balance penalty
        balance_penalty = abs(len_left - target_midpoint) * 2.0
        score -= balance_penalty

        if score > best_score:
            best_score = score
            best_split_idx = i

        has_no_orphan_break = (last_word_left not in NO_BREAK_AFTER) and (
            is_positioned_sign or (len(left_words) > 1 and len(right_words) > 1)
        )
        if len_left <= cpl_hard_ceiling and len_right <= cpl_hard_ceiling and has_no_orphan_break:
            if score > best_le42_score:
                best_le42_score = score
                best_le42_idx = i
        if has_no_orphan_break and (is_positioned_sign or not _is_proper_name_pair_split(left_words, right_words)):
            cand_max_len = max(len_left, len_right)
            if cand_max_len < best_min_max_len or (cand_max_len == best_min_max_len and score > best_min_max_score):
                best_min_max_len = cand_max_len
                best_min_max_score = score
                best_min_max_idx = i

    if best_split_idx != -1:
        win_left_len = len(clean_text_for_len(" ".join(words[:best_split_idx])))
        win_right_len = len(clean_text_for_len(" ".join(words[best_split_idx:])))
        win_max_len = max(win_left_len, win_right_len)
        if win_max_len > cpl_hard_ceiling:
            if best_le42_idx != -1:
                best_split_idx = best_le42_idx
            elif best_min_max_idx != -1 and best_min_max_len <= win_max_len - 2:
                best_split_idx = best_min_max_idx
        line1 = " ".join(words[:best_split_idx]).strip()
        line2 = " ".join(words[best_split_idx:]).strip()
        if is_sign and orig_2line_candidate is not None:
            cand_max = max(len(clean_text_for_len(line1)), len(clean_text_for_len(line2)))
            if cand_max >= orig_2line_max_part:
                return orig_2line_candidate
        return _finalize_split(f"{ts_prefix}{line1}{sep}{line2}")

    # Safe midpoint fallback
    mid = len(words) // 2
    fb_l1 = " ".join(words[:mid])
    fb_l2 = " ".join(words[mid:])
    if is_sign and orig_2line_candidate is not None:
        if max(len(clean_text_for_len(fb_l1)), len(clean_text_for_len(fb_l2))) >= orig_2line_max_part:
            return orig_2line_candidate
    return _finalize_split(f"{ts_prefix}{fb_l1}{sep}{fb_l2}")


def calculate_condensation_directive(text: str, start_ms: int, end_ms: int) -> Optional[str]:
    """
    Computes reading speed and exposure duration, generating an AVT condensation directive
    for rapid dialogue, panic scenes, and sub-second micro-hesitations.
    """
    duration_s = max(0.2, (end_ms - start_ms) / 1000.0)
    clean = clean_text_for_len(text)
    cps = len(clean) / duration_s
    word_count = len(clean.split())

    if duration_s <= 0.6:
        return f"[⏱️ RYGOR CZASOWY: MIKRO-KWESTIA (<0.6s, czas {duration_s:.1f}s, tempo {cps:.1f} CPS)] -> Kwestia trwa ułamek sekundy! Zredukuj do MAX 1-2 słów (max 6-8 znaków, np. 'Znaczy...', 'Ech...', 'Cóż...'). KATEGORYCZNY ZAKAZ wielowyrazowych zdań!"
    elif duration_s < 1.4 and (cps > 18.0 or word_count > 6):
        return f"[⏱️ RYGOR CZASOWY: EKSTREMALNY (czas {duration_s:.1f}s, tempo {cps:.1f} CPS)] -> Wymóg maksymalnej kondensacji: zredukuj wypowiedź do max 2-3 zwięzłych słów (zetnij zaimki i łączniki, bezwzględnie zachowaj emocję i podtekst)!"
    elif duration_s < 2.5 and cps > 16.0:
        return f"[⏱️ RYGOR CZASOWY: WYSOKI (czas {duration_s:.1f}s, tempo {cps:.1f} CPS)] -> Skondensuj frazę: zetnij zaimki (ja/ty) i watę słowną; bezwzględnie zachowaj emocję i podtekst!"
    elif cps > 20.0:
        return f"[⏱️ RYGOR CZASOWY: WYSOKIE TEMPO ({cps:.1f} CPS)] -> Skróć kwestię: usuń zaimki i łączniki; zachowaj emocję, aby widz zdążył przeczytać bez pauzowania!"

    return None


def clamp_sub_second_cps(text: str, start_ms: int, end_ms: int) -> str:
    """
    Safely clamps sub-second dialogue lines (duration <= 0.6s) to prevent unreadable text walls (Filar CXXXIV).
    If a 0.4s line contains a multi-phrase split with ellipsis (e.g. 'Znaczy... musimy powoli...'),
    retains only the initial hesitation fragment ('Znaczy...').
    """
    if not text or not text.strip():
        return text
    duration_s = (end_ms - start_ms) / 1000.0
    if duration_s > 0.6:
        return text

    clean = clean_text_for_len(text)
    if len(clean) <= 10:
        return text

    # If text contains ellipsis separating thoughts (e.g. 'Znaczy... musimy powoli...')
    if "..." in text:
        parts = text.split("...")
        first_part = parts[0].strip()
        if first_part:
            return f"{first_part}..."
    elif "…" in text:
        parts = text.split("…")
        first_part = parts[0].strip()
        if first_part:
            return f"{first_part}…"

    # If no ellipsis, but length > 10 chars in <= 0.6s, keep max 1-2 words with ellipsis
    words = text.strip().split()
    if len(words) > 1:
        return f"{words[0]}..."

    return text


def snap_subtitles_to_shot_cuts(events: list, shot_cuts_ms: list, max_snap_gap_ms: int = 350, max_cps: float = 22.0) -> list:
    """
    Snaps subtitle event boundaries (start_ms, end_ms) to video shot cuts (Netflix & Belczyk AVT standard).
    Eliminates subtitle flashes when dialogue finishes slightly before or right after a camera cut,
    while enforcing a hard max_cps ceiling (K12: never shorten duration if CPS > 22.0).
    """
    if not shot_cuts_ms or not events:
        return events

    # Ensure sorted cuts
    sorted_cuts = sorted(shot_cuts_ms)

    for ev in events:
        start = getattr(ev, 'start', 0)
        end = getattr(ev, 'end', 0)
        raw_txt = str(getattr(ev, 'text', None) or getattr(ev, 'plaintext', None) or '')
        pure_txt = re.sub(r"\{[^}]*\}", "", raw_txt).replace(r"\N", " ").replace("\n", " ").replace(r"\h", " ").strip()
        text_len = len(pure_txt)

        def _violates_cps(cand_s: int, cand_e: int, ref_s: int, ref_e: int) -> bool:
            if not text_len:
                return False
            new_dur = cand_e - cand_s
            old_dur = ref_e - ref_s
            if new_dur >= old_dur:
                return False
            if new_dur <= 0:
                return True
            return (text_len / max(0.05, new_dur / 1000.0)) > max_cps

        # Snap start to cut if cut is within [start - max_snap_gap_ms, start]
        for cut in sorted_cuts:
            if 0 <= start - cut <= max_snap_gap_ms:
                ev.start = cut
                break
            elif 0 < cut - start <= 150:
                if not _violates_cps(cut, ev.end, start, end):
                    ev.start = cut
                break

        # Snap end to cut if cut is right after dialogue end within [end, end + max_snap_gap_ms]
        for cut in sorted_cuts:
            if 0 <= cut - end <= max_snap_gap_ms:
                # Snap 40ms before the cut so subtitle clears before camera switches
                cand_end = max(ev.start + 300, cut - 40)
                if not _violates_cps(ev.start, cand_end, ev.start, end):
                    ev.end = cand_end
                break
            elif 0 < end - cut <= 150:
                cand_end = max(ev.start + 300, cut - 40)
                if not _violates_cps(ev.start, cand_end, ev.start, end):
                    ev.end = cand_end
                break

    return events


def format_diegetic_sound_wall(text: str, is_announcement: bool = False, is_radio_tv: bool = False) -> str:
    """
    Formats secondary background diegetic audio (PA announcements, loudspeakers, TV/radio news)
    to the top of the screen {\\an8}[ KOMUNIKAT: ... ] preventing collision with foreground dialogue.
    """
    if not text:
        return ""
    if is_ass_vector_drawing(text):
        return text

    clean = clean_text_for_len(text)
    if is_announcement:
        return f"{{\\an8}}[ KOMUNIKAT: {clean} ]"
    elif is_radio_tv:
        return f"{{\\an8}}[ WIADOMOŚCI: {clean} ]"

    return text


def split_subtitle_at_acoustic_pause(
    text: str,
    event_start_ms: int,
    event_end_ms: int,
    silence_intervals_ms: Optional[list] = None,
    max_line_len: int = MAX_LINE_LENGTH,
    is_ass: bool = True
) -> str:
    """
    Acoustic Breath Splitter (AVT Standard):
    Splits long subtitle line at the exact time offset of an intra-line silence/breath pause
    detected by FFmpeg/Whisper, or falls back to syntactic line breaking.
    """
    if not text or len(clean_text_for_len(text)) <= max_line_len:
        return text

    if silence_intervals_ms:
        duration = max(1, event_end_ms - event_start_ms)
        for s_start, s_end in silence_intervals_ms:
            # Check if silence interval lies in the interior of the line
            if (event_start_ms + 300 <= s_start) and (s_end <= event_end_ms - 300):
                rel_pos = (s_start - event_start_ms) / duration
                clean = clean_text_for_len(text)
                target_char_idx = int(len(clean) * rel_pos)
                words = text.split()
                cur_len = 0
                best_split = None
                best_dist = 9999
                for i, w in enumerate(words[:-1]):
                    cur_len += len(w) + 1
                    dist = abs(cur_len - target_char_idx)
                    if dist < best_dist:
                        best_dist = dist
                        best_split = i + 1
                if best_split is not None:
                    sep = "\\N" if is_ass else "\n"
                    l1 = " ".join(words[:best_split]).strip()
                    l2 = " ".join(words[best_split:]).strip()
                    if len(clean_text_for_len(l1)) <= max_line_len + 8 and len(clean_text_for_len(l2)) <= max_line_len + 8:
                        return f"{l1}{sep}{l2}"

    return split_subtitle_syntactically(text, max_line_len=max_line_len, is_ass=is_ass)
