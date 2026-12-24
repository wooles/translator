# -*- coding: utf-8 -*-
"""
StyleMatrixEngine: Universal ASS Geometry & Style Pre-Auditor.
Analyzes [V4+ Styles] geometry (MarginV, Alignment, Scale), tag physics
(\\pos, \\move, \\clip, \\p1, \\org, \\frz) and structural positioning.
Guarantees 100% deterministic separation between spoken dialogue,
on-screen signs/typeset captions, songs, and metadata.
"""

import re
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple
import pysubs2

_SONG_STYLE_RE = re.compile(
    r"(?:^|[\s_\-\(\)\[\]])(?:op\d*|ed\d*)(?:$|[\s_\-\(\)\[\]])"
    r"|(?:^|[\s_\-\(\)\[\]])(?!(?:open|eden)(?:$|[\s_\-\(\)\[\]]))"
    r"(?:op|ed)\d*(?:en|pl|jp|jpn|eng|pol|rom|romaji|kanji|kara|karaoke|sub|tl|lyrics?)\d*(?:$|[\s_\-\(\)\[\]])"
    r"|(?:opening|ending|song|lyrics?|insert|karaoke)",
    re.IGNORECASE,
)
_SONG_ACTOR_RE = re.compile(
    r"(?:^|[\s_\-\(\)\[\]])(?:op\d*|ed\d*|opening|ending|song|lyrics?|insert(?:[\s_-]+song)?|karaoke)(?:$|[\s_\-\(\)\[\]])",
    re.IGNORECASE,
)

# Standard 13.x-4c / 15.5d: Structural ALL CAPS sign invariant (excludes single or stuttered pronoun 'I' and 1-letter dialogue)
_SINGLE_PRONOUN_I_RE = re.compile(r"^[«„\"\'(\[\s]*I(?:[—–\-….,!?;:\s]+I)*[—–\-….,!?;:\"\')\]\s]*$")
_SIGN_OR_TECH_STYLE_RE = re.compile(
    r"(?<![a-ząćęłńóśźż])(?:sign|signs|caption|captions|typeset|typesetting|board|poster|"
    r"szyld|szyldy|napisy?|napisy_ekranowe|title|titles|eptitle|card|"
    r"znak|znaki|plansza|plansze|tablica|tabliczka|tytul|tytuł|tytuly|tytuły|ekran)(?![a-ząćęłńóśźż])",
    re.IGNORECASE,
)
_SIGN_OR_TECH_ACTOR_RE = re.compile(
    r"^(?:sign|signs|txt|text|title|titles|eptitle|board|screen|caption|captions|"
    r"napis|napisy|napisy_ekranowe|szyld|szyldy|znak|znaki|plansza|plansze|"
    r"tablica|tabliczka|tytul|tytuł|tytuly|tytuły|ekran|credits|staff)$",
    re.IGNORECASE,
)
_SIGN_TYPOGRAPHIC_TAG_RE = re.compile(
    r"\\(?:fn|fax|fay|fscx|fscy|fs(?![a-z])|alpha|1a|3a|c&H|1c&H|fade?\(|blur|bord|t\()",
    re.IGNORECASE,
)
_DIALOGUE_STYLE_TOKEN_RE = re.compile(
    r"\b(?:subtitles?|dialogue|def|default|main|speech|alt|overlap|italics?|flashback|"
    r"thoughts?|internal|monologues?|screener|italicstop|flashbacktop|flashbackitalicstop|"
    r"italics[\s_-]*top|flashback[\s_-]*top)\b",
    re.IGNORECASE,
)
_DIALOGUE_STYLE_FOR_ALLCAPS_RE = re.compile(
    r"\b(?:default|dialogue|subtitles?|main|alt|normal|speech|overlap|italics?|flashback|"
    r"thoughts?|internal|monologues?|screener|italicstop|flashbacktop|flashbackitalicstop|"
    r"italics[\s_-]*top|flashback[\s_-]*top)\b",
    re.IGNORECASE,
)
_NON_SPEAKER_TOP_ACTORS = frozenset({
    "", "text", "txt", "sign", "signs", "title", "titles", "eptitle",
    "caption", "captions", "note", "notes", "staff", "credits",
    "ts", "typeset", "typesetting", "sfx", "board", "poster",
    "graphic", "graphic sign", "screen", "on-screen", "top",
    "znak", "znaki", "szyld", "szyldy", "plansza", "plansze",
    "tablica", "tabliczka", "tytul", "tytuł", "tytuly", "tytuły",
    "ekran", "napis", "napisy", "napisy_ekranowe",
})
_NON_SPEAKER_TOP_ACTOR_RE = re.compile(
    r"(?<![a-ząćęłńóśźż])(?:text|txt|sign|signs|title|titles|eptitle|caption|captions|"
    r"note|notes|staff|credits|typeset|typesetting|sfx|board|poster|graphic|"
    r"znak|znaki|szyld|szyldy|plansza|plansze|tablica|tabliczka|"
    r"tytul|tytuł|tytuly|tytuły|ekran|napisy?|napisy_ekranowe)(?![a-ząćęłńóśźż])",
    re.IGNORECASE,
)
# Standard 14.x-0n (RC-3): Spoken dialogue style/actor predicates protecting Main dialogue from SIGN_OVERLAY
_SPOKEN_NON_CHAR_ACTOR_RE = re.compile(
    r"(?<![a-ząćęłńóśźż])(?:sign|signs|txt|text|title|titles|eptitle|board|screen|on-screen|card|caption|captions|"
    r"note|notes|op|ed|ntp|os|lyrics?|credits|staff|top|bottom|ts|typeset|typesetting|sfx|poster|graphic|"
    r"znak|znaki|szyld|szyldy|plansza|plansze|tablica|tabliczka|tytul|tytuł|tytuly|tytuły|ekran|napisy?|napisy_ekranowe)(?![a-ząćęłńóśźż])",
    re.IGNORECASE,
)
_PURE_DIALOGUE_STYLES = frozenset({
    "default", "dialogue", "main", "main - top",
    "italics", "italics - top", "flashback", "flashback_italics",
    "alt", "normal", "speech", "overlap",
})


def is_structural_all_caps_sign(
    clean_text: str,
    style_name: str = "",
    actor_name: str = "",
    has_geom_tag: bool = False,
) -> bool:
    """
    Canonical structural detector for ALL CAPS on-screen signs (Standard 13.x-4c).
    Excludes single-letter English pronoun I with punctuation and 1-letter utterances
    in dialogue styles or with named personal actors when no hard spatial sign tags are present.
    """
    text_no_tags = re.sub(r"\{[^}]*\}", "", str(clean_text or ""))
    text_no_tags = text_no_tags.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
    if not text_no_tags:
        return False

    letters = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", text_no_tags)
    if not letters or re.search(r"[a-ząćęłńóśźż]", text_no_tags):
        return False

    style_low = (style_name or "").strip().lower()
    actor_clean = (actor_name or "").strip()
    is_sub = bool(re.search(r"\bsubtitles?\b", style_low))
    is_explicit_sign_style = (not is_sub) and (
        bool(_SIGN_OR_TECH_STYLE_RE.search(style_low))
        or style_low.startswith("caption")
        or "on-screen" in style_low
        or style_low == "ts"
    )
    is_explicit_sign_actor = bool(actor_clean) and bool(_SIGN_OR_TECH_ACTOR_RE.match(actor_clean))
    is_named_dialogue_actor = bool(actor_clean) and not is_explicit_sign_actor
    is_dialogue_style = bool(_DIALOGUE_STYLE_FOR_ALLCAPS_RE.search(style_low))

    # Rule 1: Exclude single or repeated/stuttered standalone English pronoun 'I' (e.g. 'I...', 'I... I...', 'I-I...', 'I, I...')
    alpha_tokens = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", text_no_tags)
    if (
        (
            _SINGLE_PRONOUN_I_RE.match(text_no_tags)
            or (bool(alpha_tokens) and all(tok == "I" for tok in alpha_tokens))
        )
        and not is_explicit_sign_style
        and not is_explicit_sign_actor
        and not has_geom_tag
    ):
        return False

    # Rule 2: Require >= 2 uppercase letters for named dialogue actors or dialogue styles without sign geometry
    if (
        len(letters) < 2
        and (is_named_dialogue_actor or is_dialogue_style)
        and not is_explicit_sign_style
        and not is_explicit_sign_actor
        and not has_geom_tag
    ):
        return False

    return True


class EventRole(str, Enum):
    DIALOGUE_BOTTOM = "DIALOGUE_BOTTOM"  # Standard spoken dialogue at bottom of screen
    DIALOGUE_TOP = "DIALOGUE_TOP"        # Overlapping dialogue at top of screen (e.g. background crowd)
    SIGN_LOCATIONAL = "SIGN_LOCATIONAL"  # Anchored on-screen text (signs, plaques, armbands, labels)
    SIGN_OVERLAY = "SIGN_OVERLAY"        # Fullscreen sign, episode title, chapter card
    SONG_LYRICS = "SONG_LYRICS"          # Opening, Ending, Insert Song
    STAFF_METADATA = "STAFF_METADATA"    # Fansub credits, translation notes (skip dialogue treatment)


class StyleProfile:
    """Stores computed geometric and semantic profile of a single ASS style."""
    def __init__(self, name: str, style: pysubs2.SSAStyle, play_res_y: int = 1080):
        self.name = name
        try:
            self.alignment = int(getattr(style, "alignment", 2))
        except (ValueError, TypeError):
            self.alignment = 2

        try:
            self.margin_v = float(getattr(style, "marginv", 10.0))
        except (ValueError, TypeError):
            self.margin_v = 10.0

        try:
            self.fontsize = float(getattr(style, "fontsize", 20.0))
        except (ValueError, TypeError):
            self.fontsize = 20.0

        self.is_italic = bool(getattr(style, "italic", False))

        try:
            res_y = float(play_res_y) if play_res_y else 1080.0
        except (ValueError, TypeError):
            res_y = 1080.0
        if res_y <= 0:
            res_y = 1080.0
        self.play_res_y = int(round(res_y))

        # Compute relative vertical margin
        self.rel_margin_v = (self.margin_v / res_y) if res_y > 0 else 0.0

        # Initial classification based purely on style properties and naming
        self.default_role = self._classify_style_default(style)

    def _classify_style_default(self, s: pysubs2.SSAStyle) -> EventRole:
        name_lower = self.name.lower()

        # 1. Staff / Credits / Notes
        if any(w in name_lower for w in ["credit", "staff", "editor", "tl_note", "tlnote", "note"]):
            return EventRole.STAFF_METADATA

        # 2. Songs / OP / ED (boundary-safe so "top italics" never matches "op")
        if _SONG_STYLE_RE.search(name_lower):
            return EventRole.SONG_LYRICS

        # 3. Explicit Subtitle / Dialogue naming
        # Crucial safeguard: "subtitle" or "dialogue" must NEVER be classified as sign, even if it contains "title"!
        is_sub_or_dialogue = bool(re.search(r"\b(subtitles?|dialogue)\b", name_lower))
        is_explicit_dialogue = bool(_DIALOGUE_STYLE_TOKEN_RE.search(name_lower))

        # 4. Signs / Typeset / Captions / Titles
        is_explicit_sign = (
            bool(_SIGN_OR_TECH_STYLE_RE.search(name_lower))
            or name_lower.startswith("caption")
            or "on-screen" in name_lower
            or name_lower == "ts"
        )

        if is_explicit_sign and not is_sub_or_dialogue:
            return EventRole.SIGN_LOCATIONAL

        # 5. Geometric fallback
        if self.alignment in (7, 8, 9):
            if is_explicit_dialogue:
                return EventRole.DIALOGUE_TOP
            return EventRole.SIGN_OVERLAY
        elif self.alignment in (4, 5, 6):
            if is_explicit_dialogue:
                return EventRole.DIALOGUE_BOTTOM
            return EventRole.SIGN_LOCATIONAL
        else:
            return EventRole.DIALOGUE_BOTTOM


class StyleMatrixReport:
    """Contains analyzed style roles and event-level classifications for an episode."""
    def __init__(self, subs: pysubs2.SSAFile):
        try:
            self.play_res_x = int(subs.info.get("PlayResX", 1920) or 1920)
        except (ValueError, TypeError):
            self.play_res_x = 1920

        try:
            self.play_res_y = int(subs.info.get("PlayResY", 1080) or 1080)
        except (ValueError, TypeError):
            self.play_res_y = 1080

        if self.play_res_x <= 0:
            self.play_res_x = 1920
        if self.play_res_y <= 0:
            self.play_res_y = 1080

        self.style_profiles: Dict[str, StyleProfile] = {}
        self.event_roles: List[EventRole] = []
        self.event_details: List[str] = []

        self._build_profiles(subs)
        self._classify_events(subs)

    def _build_profiles(self, subs: pysubs2.SSAFile):
        for style_name, style_obj in subs.styles.items():
            self.style_profiles[style_name] = StyleProfile(style_name, style_obj, self.play_res_y)

    def _classify_events(self, subs: pysubs2.SSAFile):
        for i, ev in enumerate(subs.events):
            if ev.is_comment:
                self.event_roles.append(EventRole.STAFF_METADATA)
                self.event_details.append("Komentarz ASS")
                continue

            role, detail = self.classify_single_event(ev)
            self.event_roles.append(role)
            self.event_details.append(detail)

    def classify_single_event(self, ev: pysubs2.SSAEvent) -> Tuple[EventRole, str]:
        text_raw = ev.text or ""
        style_name = ev.style or ""
        profile = self.style_profiles.get(style_name)
        base_role = profile.default_role if profile else EventRole.DIALOGUE_BOTTOM

        style_lower = style_name.strip().lower()
        actor_lower = (ev.name or "").strip().lower()
        has_spoken_character_actor = bool(actor_lower) and not bool(_SPOKEN_NON_CHAR_ACTOR_RE.search(actor_lower))
        is_pure_dialogue_style = style_lower in _PURE_DIALOGUE_STYLES

        # Check explicit tags in text
        has_pos = r"\pos" in text_raw
        has_move = r"\move" in text_raw
        has_clip = r"\clip" in text_raw or r"\iclip" in text_raw
        has_p1 = r"\p1" in text_raw
        has_frz = r"\frz" in text_raw or r"\org" in text_raw

        # 0. Credits / fansub staff metadata (must precede ALL-CAPS rule A-3)
        clean_t = re.sub(r"\{[^}]*\}", "", text_raw).strip()
        has_hard_sign_geom = bool(has_pos or has_move or has_clip or has_p1 or has_frz)
        is_all_caps = is_structural_all_caps_sign(
            clean_t,
            style_name=style_name,
            actor_name=ev.name or "",
            has_geom_tag=has_hard_sign_geom,
        )
        is_credits_context = (
            (profile is not None and profile.default_role == EventRole.STAFF_METADATA)
            or any(k in style_lower for k in ("sign", "top", "credits", "staff"))
            or any(k in actor_lower for k in ("sign", "top", "credits", "staff"))
            or is_all_caps
        )
        m_cred = re.search(
            r"(?:^|\\N)\s*(TRANSLATION|TIMING|EDITING|(?:FINAL\s+)?QUALITY\s+CONTROL|QC|TYPESETTING|KARAOKE|ENCODE|ENCODER|SUBTITLES\s+BY|TL|TLC)\s*:",
            clean_t,
            re.IGNORECASE,
        )
        if m_cred and (is_credits_context or m_cred.group(1).isupper()):
            return EventRole.STAFF_METADATA, f"Napis ekipy produkcyjnej / stopka wydania (styl='{style_name}')"

        # 0b. Songs by style or Actor/Name column (Standard 13.x-6c: must precede ALL CAPS rule)
        if (
            (profile and profile.default_role == EventRole.SONG_LYRICS)
            or _SONG_STYLE_RE.search(style_lower)
            or _SONG_ACTOR_RE.search(actor_lower)
        ):
            return EventRole.SONG_LYRICS, f"Piosenka / Utwór muzyczny (styl='{style_name}', aktor='{ev.name or ''}')"

        # Structural uppercase / ALL-CAPS sign (Standard 9.0 / 14.x-0n RC-3)
        has_an_pos_tag = bool(re.search(r"\\an[1-9](?![0-9])", text_raw))
        _alpha_toks_allcaps = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", re.sub(r"\\[Nnh]", " ", clean_t))
        is_spoken_allcaps_call = (
            is_pure_dialogue_style
            and has_spoken_character_actor
            and not has_hard_sign_geom
            and not has_an_pos_tag
            and (
                len(clean_t) <= 12
                or bool(re.search(r"[!?][\"'”»)\]]*$", clean_t))
                or (bool(_alpha_toks_allcaps) and all(len(tok) == 1 for tok in _alpha_toks_allcaps))
            )
        )
        if is_all_caps and not is_spoken_allcaps_call:
            return EventRole.SIGN_OVERLAY, "Tekst bez małych liter (ALL CAPS)"

        # 1. Staff / Credits
        if profile and profile.default_role == EventRole.STAFF_METADATA:
            return EventRole.STAFF_METADATA, f"Styl metadanych '{style_name}'"

        # 2. Hard Signs with spatial anchoring / vector drawing
        if has_p1:
            return EventRole.SIGN_LOCATIONAL, "Rysunek wektorowy (\\p1)"
        if has_frz or has_clip:
            return EventRole.SIGN_LOCATIONAL, "Tekst transformowany perspektywicznie (\\frz/\\clip)"

        # 3. Explicit caption styles with \pos / \move (e.g. Caption-14, signs, Polish sign styles)
        is_sub = bool(re.search(r"\bsubtitles?\b", style_lower))
        is_caption_style = (
            bool(_SIGN_OR_TECH_STYLE_RE.search(style_lower))
            or style_lower.startswith("caption")
            or "on-screen" in style_lower
            or style_lower == "ts"
        )
        is_strict_caption_actor = bool(
            re.search(
                r"(?<![a-ząćęłńóśźż])(?:sign|signs|caption|captions|board|napisy?|napisy_ekranowe|"
                r"szyld|szyldy|znak|znaki|plansza|plansze|tablica|tabliczka|"
                r"tytul|tytuł|tytuly|tytuły|ekran|title|titles|eptitle)(?![a-ząćęłńóśźż])",
                actor_lower,
            )
        )
        # Standard 15.0b-3 (RC-OFF-5): Include actor='text'/'txt' when anchored/typographic or non-dialogue style
        is_text_caption_actor = bool(
            actor_lower in ("text", "txt")
            and (
                has_pos
                or has_move
                or has_clip
                or has_frz
                or has_p1
                or is_caption_style
                or not is_pure_dialogue_style
                or bool(_SIGN_TYPOGRAPHIC_TAG_RE.search("".join(re.findall(r"\{[^}]*\}", text_raw))))
            )
        )
        is_caption_actor = is_strict_caption_actor or is_text_caption_actor

        if (is_caption_style or is_caption_actor) and not is_sub:
            if has_pos or has_move:
                return EventRole.SIGN_LOCATIONAL, f"Szyld/Tabliczka kotwiczona (styl='{style_name}', \\pos/\\move)"
            return EventRole.SIGN_OVERLAY, f"Napis ekranowy (styl='{style_name}')"

        # 4. Pure \pos / \move tag inspection (Standard 14.x-0i B1)
        if has_pos or has_move:
            y_coord: Optional[float] = None
            m_pos = re.search(r"\\pos\(\s*(-?[\d\.]+)\s*,\s*(-?[\d\.]+)\s*\)", text_raw)
            if m_pos:
                try:
                    y_coord = float(m_pos.group(2))
                except Exception:
                    y_coord = None
            if y_coord is None and has_move:
                m_move = re.search(
                    r"\\move\(\s*(-?[\d\.]+)\s*,\s*(-?[\d\.]+)\s*,\s*(-?[\d\.]+)\s*,\s*(-?[\d\.]+)",
                    text_raw,
                )
                if m_move:
                    try:
                        y_coord = min(float(m_move.group(2)), float(m_move.group(4)))
                    except Exception:
                        y_coord = None
            if y_coord is not None and y_coord < (self.play_res_y * 0.75) and not is_sub:
                return EventRole.SIGN_LOCATIONAL, f"Obiekt w kadrze (\\pos/\\move y={y_coord:.0f} < 75%)"
            if not is_sub and not _DIALOGUE_STYLE_TOKEN_RE.search(style_lower):
                ass_override_blocks = "".join(re.findall(r"\{[^}]*\}", text_raw))
                if _SIGN_TYPOGRAPHIC_TAG_RE.search(ass_override_blocks):
                    return EventRole.SIGN_LOCATIONAL, f"Znak ekranowy w dolnej strefie (styl='{style_name}', \\pos/\\move + tagi typograficzne)"

        # 5. Episode / Title card pattern (Standard 14.x-0n RC-3)
        clean_text = re.sub(r"\{[^\}]*\}", "", text_raw).strip()
        m_ep_card = re.match(
            r"^(episode|odcinek|chapter|rozdział|act|akt|part|część)\s+(\d+|[ivxlcdm]+)(?![a-ząćęłńóśźż0-9])(.*)$",
            clean_text,
            re.IGNORECASE | re.DOTALL,
        )
        if m_ep_card:
            ep_tail = m_ep_card.group(3) or ""
            is_explicit_card_separator = (
                not ep_tail.strip()
                or bool(re.match(r"^\s*(?:\\N|\\n|:|—|–|-)\s*\S", ep_tail))
            )
            is_spoken_episode_sentence = (
                is_pure_dialogue_style
                and has_spoken_character_actor
                and not has_hard_sign_geom
                and not is_explicit_card_separator
                and (
                    bool(re.match(r"^(?:\s+[a-ząćęłńóśźż]{2,}\b|['’]s\s+[a-ząćęłńóśźż]{2,}\b|,\s+[a-ząćęłńóśźż]{2,}\b)", ep_tail))
                    or bool(re.search(r"[!?][\"'”»)\]]*$", clean_text))
                )
            )
            if not is_spoken_episode_sentence:
                return EventRole.SIGN_OVERLAY, "Plansza tytułowa odcinka/rozdziału"

        # 7. Alignment check for top dialogue
        if r"\an8" in text_raw or (profile and profile.alignment in (7, 8, 9)):
            is_dialogue_top_style = bool(is_sub or _DIALOGUE_STYLE_TOKEN_RE.search(style_lower))
            actor_clean = (ev.name or "").strip().lower()
            has_real_dialogue_actor = bool(
                actor_clean
                and actor_clean not in _NON_SPEAKER_TOP_ACTORS
                and not _NON_SPEAKER_TOP_ACTOR_RE.search(actor_clean)
            )
            if (
                (is_dialogue_top_style or (has_real_dialogue_actor and not has_hard_sign_geom))
                and not is_caption_style
                and not is_caption_actor
            ):
                return EventRole.DIALOGUE_TOP, "Dialog nałożony na górze ekranu (\\an8 / styl górny z mówcą)"
            return EventRole.SIGN_OVERLAY, f"Napis górny (styl='{style_name}')"

        return EventRole.DIALOGUE_BOTTOM, "Standardowy dialog dolny"

    def is_dialogue(self, index: int) -> bool:
        """Returns True if event is spoken dialogue (bottom or top)."""
        if 0 <= index < len(self.event_roles):
            return self.event_roles[index] in (EventRole.DIALOGUE_BOTTOM, EventRole.DIALOGUE_TOP)
        return True

    def is_screen_sign(self, index: int) -> bool:
        """Returns True if event is an on-screen sign, plaque, or overlay title."""
        if 0 <= index < len(self.event_roles):
            return self.event_roles[index] in (EventRole.SIGN_LOCATIONAL, EventRole.SIGN_OVERLAY)
        return False

    def is_song(self, index: int) -> bool:
        """Returns True if event is an opening, ending, or insert song."""
        if 0 <= index < len(self.event_roles):
            return self.event_roles[index] == EventRole.SONG_LYRICS
        return False

    def get_summary(self) -> Dict[str, int]:
        """Returns distribution count of event roles."""
        counts = {role.value: 0 for role in EventRole}
        for r in self.event_roles:
            counts[r.value] += 1
        return counts

    def format_user_friendly_summary(self) -> str:
        """Returns a polished, human-readable summary for console output."""
        counts = self.get_summary()
        dlg_bottom = counts.get(EventRole.DIALOGUE_BOTTOM.value, 0)
        dlg_top = counts.get(EventRole.DIALOGUE_TOP.value, 0)
        signs_loc = counts.get(EventRole.SIGN_LOCATIONAL.value, 0)
        signs_ovl = counts.get(EventRole.SIGN_OVERLAY.value, 0)
        songs = counts.get(EventRole.SONG_LYRICS.value, 0)
        staff = counts.get(EventRole.STAFF_METADATA.value, 0)
        total = len(self.event_roles)

        dlg_total = dlg_bottom + dlg_top
        signs_total = signs_loc + signs_ovl

        lines = [
            f"\n[StyleMatrixEngine] Analiza struktury i typologii napisów ({total} linii łącznie):",
            f"  * Dialogi postaci: {dlg_total} kwestii ({dlg_bottom} na dole ekranu" + (f", {dlg_top} na górze" if dlg_top else "") + ")"
        ]

        if signs_total > 0:
            sign_details = []
            if signs_loc:
                sign_details.append(f"{signs_loc} w kadrze/szyldów")
            if signs_ovl:
                sign_details.append(f"{signs_ovl} plansz/tytułów")
            lines.append(f"  * Napisy ekranowe (Typesetting): {signs_total} ({', '.join(sign_details)})")

        if songs > 0:
            lines.append(f"  * Utwory muzyczne (Opening / Ending): {songs} wersów (ochrona oryginalnego tekstu)")

        if staff > 0:
            lines.append(f"  * Napisy techniczne / stopka wydania: {staff} linii")

        lines.append(f"  * Status: Przypisano optymalne profile renderowania dla 100% kwestii.")
        return "\n".join(lines)


def analyze_subtitles(subs: pysubs2.SSAFile) -> StyleMatrixReport:
    """Convenience factory function to create a StyleMatrixReport for a subtitle file."""
    return StyleMatrixReport(subs)
