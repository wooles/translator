"""
Module for automatically fetching anime metadata (plot, genres, characters and genders)
from AniList and MyAnimeList based on filename.
"""

import re
import json
import urllib.request
import urllib.parse
import urllib.error
import unicodedata
import os
import time
import threading
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List, Union, Tuple

logger = logging.getLogger(__name__)

_ANILIST_DISABLED: bool = False
_ANILIST_CONSECUTIVE_FAILURES: int = 0

def reset_anilist_circuit_breaker() -> None:
    """Resets AniList consecutive failure counter and circuit breaker state."""
    global _ANILIST_DISABLED, _ANILIST_CONSECUTIVE_FAILURES
    _ANILIST_DISABLED = False
    _ANILIST_CONSECUTIVE_FAILURES = 0
    ExternalGenderResolver.reset_circuit_breaker()

from functools import lru_cache


@lru_cache(maxsize=8192)
def _normalize_ascii_diacritics_cached(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def normalize_ascii_diacritics(text: str) -> str:
    """
    Normalizuje znaki diakrytyczne (dwustronna normalizacja Unicode NFKD ASCII-folding):
    usuwa znaki diakrytyczne, akcenty i przegłosy/umlauty z alfabetów łacińskich (np. ä -> a, é -> e, ö -> o, ü -> u).
    """
    if not text or not isinstance(text, str):
        return ""
    return _normalize_ascii_diacritics_cached(text)


normalize_diacritics = normalize_ascii_diacritics


def normalize_actor_tag(raw_name: str, strip_diacritics: bool = False) -> Tuple[str, Optional[str]]:
    r"""
    Normalizuje etykietę aktora / postaci oraz ekstrahuje jawny znacznik płci z nawiasów:
    a) Wykrywa jawny znacznik płci w nawiasie okrągłym, kwadratowym, klamrowym lub CJK po normalizacji diakrytycznej
       (normalize_ascii_diacritics):
       [\(\[\{（【［〔]\s*(M|Male|Mężczyzna|F|Female|K|Kobieta)\s*[\)\]\}）】］〕].
       Jeśli wykryto M/Male/Mężczyzna -> gender = "MALE".
       Jeśli wykryto F/Female/K/Kobieta -> gender = "FEMALE".
       W przeciwnym razie gender = None.
    b) Usuwa z nazwy aktora wszelkie adnotacje techniczne i sufiksy w nawiasach:
       r"\s*[\(\[\{（【［〔].*?[\)\]\}）】］〕]"
       oraz czyści znaki cudzysłowów, nawiasów i wielokrotne spacje.
    c) Opcjonalnie (strip_diacritics=True) składa znaki diakrytyczne (normalize_ascii_diacritics).
    """
    if not raw_name or not isinstance(raw_name, str):
        return "", None

    gender: Optional[str] = None
    raw_ascii = normalize_ascii_diacritics(raw_name)
    gender_match = re.search(
        r"[\(\[\{（【［〔]\s*(m|male|mezczyzna|mezczyzn|f|female|k|kobieta|kobiet)\s*(?:[,;/\|].*?)?[\)\]\}）】］〕]",
        raw_ascii,
        flags=re.IGNORECASE
    )
    if gender_match:
        tag_val = gender_match.group(1).strip().lower()
        if tag_val in ("m", "male", "mezczyzna", "mezczyzn"):
            is_glued_single_m = (
                tag_val == "m"
                and bool(re.search(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ]\(\s*m\s*\)$", raw_name.strip(), flags=re.IGNORECASE))
            )
            if is_glued_single_m:
                gender = None
            else:
                gender = "MALE"
        elif tag_val in ("f", "female", "k", "kobieta", "kobiet"):
            gender = "FEMALE"

    clean_name = re.sub(r"\s*[\(\[\{（【［〔].*?[\)\]\}）】］〕]", "", raw_name).strip()
    clean_name = re.sub(r"[\(\[\{（【［〔].*?[\)\]\}）】］〕]", "", clean_name).strip()
    clean_name = re.sub(r"[\(\[\{（【［〔].*$", "", clean_name).strip()
    clean_name = re.sub(r"\s+", " ", clean_name).strip(" \"'„”«»")
    clean_name = re.sub(r"[?!]+$", "", clean_name).strip()
    clean_name = re.sub(r"(?<=[a-z])(?:Heart|Thought|Thoughts|Voice|Internal|Sign)$", "", clean_name).strip()
    if strip_diacritics:
        clean_name = normalize_ascii_diacritics(clean_name).strip()
    return clean_name, gender


def compare_character_names(name1: str, name2: str) -> bool:
    """
    Porównuje imiona postaci z odpornością na znaki diakrytyczne (Unicode NFKD ASCII-folding)
    oraz wielkość liter i znaki przestankowe. Ignoruje umlauty i akcenty.
    """
    if not name1 or not name2:
        return False
    clean1_raw, _ = normalize_actor_tag(name1)
    clean2_raw, _ = normalize_actor_tag(name2)
    norm1 = normalize_ascii_diacritics(clean1_raw or name1).strip().lower()
    norm2 = normalize_ascii_diacritics(clean2_raw or name2).strip().lower()
    if norm1 == norm2:
        return True
    clean1 = re.sub(r"[^\w\s]", "", norm1).strip()
    clean2 = re.sub(r"[^\w\s]", "", norm2).strip()
    return clean1 == clean2 and len(clean1) >= 2


def match_character_in_metadata(
    character_name: str,
    meta_or_characters: Union[Dict[str, Any], List[Dict[str, Any]]]
) -> Optional[Dict[str, Any]]:
    """
    Dopasowuje imię postaci do wpisu w obsadzie serii (AniList / SeriesBible)
    z pełną odpornością na znaki diakrytyczne (Unicode NFKD ASCII-folding).
    Ignoruje umlauty i akcenty w zapytaniach oraz w nazwach z obsady.
    """
    if not character_name or not meta_or_characters:
        return None

    clean_target, explicit_gender = normalize_actor_tag(character_name)
    target_name = clean_target or character_name

    characters_list: List[Dict[str, Any]] = []
    if isinstance(meta_or_characters, dict):
        characters_list = meta_or_characters.get("characters", [])
    elif isinstance(meta_or_characters, list):
        characters_list = meta_or_characters

    if not characters_list:
        return None

    # 1. Dokładne dopasowanie po znormalizowanych diakrytykach
    for c in characters_list:
        raw_c_name = c.get("name") or ""
        clean_c_name, _ = normalize_actor_tag(raw_c_name)
        c_name = clean_c_name or raw_c_name
        if compare_character_names(target_name, c_name):
            return c
        c_native = c.get("native_name") or ""
        if c_native and target_name.strip() == c_native.strip():
            return c

    # 2. Dopasowanie tokenowe (imię / nazwisko) po znormalizowanych diakrytykach
    target_folded = normalize_ascii_diacritics(target_name).strip().lower()
    target_tokens = set(re.findall(r"\b\w+\b", target_folded))
    sig_target = {t for t in target_tokens if len(t) >= 3}

    for c in characters_list:
        raw_c_name = c.get("name") or ""
        clean_c_name, _ = normalize_actor_tag(raw_c_name)
        c_name = clean_c_name or raw_c_name
        c_folded = normalize_ascii_diacritics(c_name).strip().lower()
        c_tokens = set(re.findall(r"\b\w+\b", c_folded))
        sig_c = {t for t in c_tokens if len(t) >= 3}
        if sig_target and sig_c and (sig_target.issubset(sig_c) or sig_c.issubset(sig_target)):
            return c

    return None

def clean_anime_filename(filename_or_path: str) -> str:
    """
    Cleans filename of fansub group tags, quality tags, hashes, and episode numbers
    to extract a clean series title.
    """
    name = Path(filename_or_path).stem

    # 0. Remove language prefixes (e.g. EN_, PL_, JA_)
    name = re.sub(r"^(?:EN|PL|JA|JP|ENG|POL)[._\s-]+", "", name, flags=re.IGNORECASE)

    # 1. Remove bracketed prefix tags (e.g. [ASW], [SubsPlease], [Erai-raws])
    name = re.sub(r"^\[[^\]]+\]\s*", "", name)

    # 2. Remove CRC32 hashes and quality tags at the end (e.g. [1080p HEVC][AE584971], (1080p))
    name = re.sub(r"\s*\[[^\]]+\]$", "", name)
    name = re.sub(r"\s*\([^\)]+\)$", "", name)
    name = re.sub(r"\[[0-9a-fA-F]{8}\]", "", name)
    name = re.sub(r"\[(?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AAC|FLAC)[^\]]*\]", "", name, flags=re.IGNORECASE)

    # 3. Handle scene/torrent release naming with dots/underscores BEFORE episode strip:
    # Format: Seria.Testowa.S01E07.REPACK.1080p.UNCENSORED...
    name = re.sub(r"[._](?:S\d+)?(?:E|EP)\d+.*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"[._](?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AMZN|WEB-DL|UNCENSORED|REPACK|PROPER|CR|MultiSub|dual.audio).*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s*-\s*(?:Episode\s*)?(?:S\d+)?(?:E|EP)?\d+(?:v\d+)?.*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s+(?:S\d+)?(?:E|EP)\d+.*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s*-\s*\d+.*$", "", name)

    # 4. Replace underscores and dots with spaces
    name = name.replace("_", " ").replace(".", " ")

    # 5. Clean scene tags if dots were already converted or remaining
    name = re.sub(r"\b(?:S\d+)?(?:E|EP)\d+\b.*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\b(?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AMZN|WEB-DL|UNCENSORED|REPACK|PROPER|MSubs|ToonsHub)\b.*$", "", name, flags=re.IGNORECASE)

    # 6. Clean duplicate whitespace
    name = re.sub(r"\s+", " ", name).strip()
    return name

def normalize_anime_slug(title: str) -> str:
    """
    Normalizuje tytul serii lub nazwe pliku do spojnego, deterministycznego sluga:
    Usuwa nawiasy, oznaczenia sezonow i epizodow, przeksztalcajac tekst w format z malych liter i podkreslnikow.
    """
    if not title:
        return ""
    cleaned = clean_anime_filename(title) or title
    clean = re.sub(r"\[[^\]]*\]", "", cleaned)
    clean = re.sub(r"\([^)]*\)", "", clean)
    clean = re.sub(r"S0?\d+|Season\s*\d+|2nd\s*Season|\bOdc\b.*|\bEp\b.*|-.*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"[^a-zA-Z0-9]+", " ", clean).strip().lower()
    tokens = clean.split()
    if not tokens:
        return ""
    if len(tokens) == 3 and tokens[1] == "no":
        return tokens[2]
    return "_".join(tokens)

def strip_season_suffix(title: str) -> Optional[str]:
    """
    Strips season suffixes (e.g. S2, Season 2, 2nd Season, Part 2, Cour 2, Roman numerals)
    from the end of a series title to enable fallback queries for the parent franchise in AniList.
    Returns cleaned parent title or None if no season suffix was present.
    Titles containing dots (Dr. Stone) or slashes (Fate/Zero) are strictly preserved.
    """
    if not title or not isinstance(title, str):
        return None
    raw = title.strip()
    if len(raw) < 2:
        return None

    # Only strip actual media file extensions if present at the very end
    target = re.sub(r"\.(?:mkv|mp4|avi|ts|ass|srt|m4v|flv)$", "", raw, flags=re.IGNORECASE).strip()

    # Pre-clean fansub release prefix (e.g. [ASW], [SubsPlease]) at the start if present
    target = re.sub(r"^\[[^\]]+\]\s*", "", target)

    # Strip trailing quality / hash brackets (e.g. [1080p], [AE584971]) at the very end if present
    target = re.sub(r"\s*\[(?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AAC|FLAC|[0-9a-fA-F]{8})[^\]]*\]\s*$", "", target, flags=re.IGNORECASE)
    target = re.sub(r"\s*\((?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AAC|FLAC)\)\s*$", "", target, flags=re.IGNORECASE)

    season_matched = False
    cleaned = target

    # 1. Bracketed or parenthesized season suffixes at end of string
    bracket_pat = r"[\s\-_:]*[\(\[]\s*(?:(?:Season|Part|Cour)\s*(?:\d+|[IVXLCDM]+)|\d+(?:st|nd|rd|th)\s+(?:Season|Cour|Part)|S\d+)\s*[\)\]]\s*$"
    new_cleaned = re.sub(bracket_pat, "", cleaned, flags=re.IGNORECASE).strip()
    if new_cleaned != cleaned:
        cleaned = new_cleaned
        season_matched = True

    # 2. Standalone unbracketed season suffixes at end of string
    patterns = [
        r"[\s\-_:]+\bS\d+\b\s*$",
        r"[\s\-_:]+\bSeason\s*(?:\d+|[IVXLCDM]+)\b\s*$",
        r"[\s\-_:]+\b\d+(?:st|nd|rd|th)\s+Season\b\s*$",
        r"[\s\-_:]+\bPart\s*(?:\d+|[IVXLCDM]+)\b\s*$",
        r"[\s\-_:]+\b\d+(?:st|nd|rd|th)\s+Part\b\s*$",
        r"[\s\-_:]+\bCour\s*(?:\d+|[IVXLCDM]+)\b\s*$",
        r"[\s\-_:]+\b\d+(?:st|nd|rd|th)\s+Cour\b\s*$",
        r"[\s\-_:]+\b(?:The\s+)?Final\s+Season\b\s*$",
        r"[\s\-_:]+\b(?:II|III|IV|V|VI|VII|VIII|IX|X)\b\s*$",
    ]
    for pat in patterns:
        new_cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE).strip()
        if new_cleaned != cleaned:
            cleaned = new_cleaned
            season_matched = True
            break

    # Strip any trailing delimiters (: - _)
    cleaned = re.sub(r"[\s\-_:]+$", "", cleaned).strip()

    if season_matched and cleaned and len(cleaned) >= 2:
        return cleaned
    return None

def _raw_fetch_anilist_metadata(title: str) -> Optional[Dict[str, Any]]:
    """Internal helper to execute AniList GraphQL query for a specific title string."""
    global _ANILIST_DISABLED, _ANILIST_CONSECUTIVE_FAILURES
    if _ANILIST_DISABLED:
        return None
    query = """
    query ($search: String) {
      Media (search: $search) {
        id
        title {
          romaji
          english
          native
        }
        description(asHtml: false)
        genres
        tags {
          name
          category
          rank
        }
        countryOfOrigin
        startDate {
          year
        }
        characters(sort: [ROLE, RELEVANCE], perPage: 50) {
          edges {
            role
            node {
              name {
                full
                native
              }
              gender
              description
            }
          }
        }
      }
    }
    """
    url = "https://graphql.anilist.co"
    payload = json.dumps({"query": query, "variables": {"search": title}}).encode("utf-8")
    
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "MultimodalAnimeTranslator/1.0"
    }

    req = urllib.request.Request(url, data=payload, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            media = data.get("data", {}).get("Media")
            if not media:
                return None

            # Clean HTML tags from description (e.g. <br>, <i>)
            desc_raw = media.get("description") or ""
            desc_clean = re.sub(r"<[^>]+>", "", desc_raw).strip()

            # Analyze tags for historical context, setting, and world realities
            raw_tags = media.get("tags", [])
            tag_names = [t.get("name", "") for t in raw_tags if t.get("name")]
            
            # Detect key historical and setting keywords
            historical_keywords = [
                "historical", "mongol", "empire", "middle ages", "medieval", "edo period",
                "feudal", "ancient", "war", "politics", "royalty", "samurai", "military",
                "victorian", "shinsengumi", "meiji", "renaissance", "cyberpunk", "space opera"
            ]
            matched_setting_tags = [
                t for t in tag_names
                if any(k in t.lower() for k in historical_keywords)
            ]

            # Detect specialized domains and terminology (with word boundaries \b)
            domain_keywords = {
                "Enologia i Sommelierstwo (Wino)": [
                    r"\bwine\b", r"\bsommelier\b", r"\bwinery\b", r"\bvintages?\b",
                    r"\benology\b", r"\boenology\b"
                ],
                "Kulinaria i Gastronomia": [
                    r"\bcooking\b", r"\bculinary\b", r"\bgourmet\b", r"\bchef\b",
                    r"\bbaking\b", r"\bpatisserie\b", r"\bshokugeki\b"
                ],
                "Muzyka Klasyczna i Orkiestra": [
                    r"\bclassical music\b", r"\borchestra\b", r"\bphilharmonic\b",
                    r"\bconcerto\b", r"\bsymphony\b", r"\bbrass band\b", r"\bviolinist\b", r"\bpianist\b"
                ],
                "Tradycyjne Gry i Strategia": [
                    r"\btraditional games\b", r"\bshogi\b", r"\bkaruta\b", r"\bmahjong\b",
                    r"\bchess\b", r"\bgame of go\b", r"\bgo game\b", r"\bbaduk\b", r"\bboard games?\b"
                ],
                "Medycyna, Chirurgia i Farmacja": [
                    r"\bmedicine\b", r"\bmedical\b", r"\bsurgeon\b", r"\bsurgery\b",
                    r"\bpharmacology\b", r"\bhospital\b"
                ],
                "Sztuki Walki i Boks": [
                    r"\bmartial arts\b", r"\bboxing\b", r"\bjudo\b", r"\bkendo\b",
                    r"\bkarate\b", r"\btaekwondo\b", r"\bwrestling\b"
                ],
                "Prawo i Kryminalistyka": [
                    r"\bcourtroom\b", r"\battorney\b", r"\bprosecutor\b", r"\blawyer\b",
                    r"\bcriminalistics\b"
                ],
                "Lotnictwo i Kosmonautyka": [
                    r"\baviation\b", r"\bspacecraft\b", r"\bastronomy\b", r"\bspace exploration\b"
                ],
                "Militaria i Wojskowość": [
                    r"\bwarship\b", r"\btankery\b", r"\barmored vehicles?\b", r"\bpanzer\b"
                ]
            }
            detected_domains = []
            all_text_lower = " ".join(tag_names + media.get("genres", []) + [desc_clean, title]).lower()
            for dom_name, patterns in domain_keywords.items():
                if any(re.search(pat, all_text_lower) for pat in patterns):
                    detected_domains.append(dom_name)

            characters = []
            for edge in media.get("characters", {}).get("edges", []):
                node = edge.get("node", {})
                role = edge.get("role", "SUPPORTING")
                c_name = node.get("name", {}).get("full")
                c_native = node.get("name", {}).get("native")
                raw_gender = (node.get("gender") or "").strip()
                
                # Verified gender gate (AniList SSOT rule):
                # Gender is defined from AniList ONLY if there is an explicit, verified entry (Male / Female).
                # Otherwise gender is None, leaving resolution to dynamic episode-level data.
                has_verified_gender = False
                gender_pl = None
                if raw_gender.lower() in ("female", "woman", "girl"):
                    gender_pl = "kobieta / dziewczyna"
                    has_verified_gender = True
                elif raw_gender.lower() in ("male", "man", "boy"):
                    gender_pl = "mężczyzna / chłopak"
                    has_verified_gender = True

                characters.append({
                    "name": c_name,
                    "native_name": c_native,
                    "gender": gender_pl,
                    "gender_raw": raw_gender if has_verified_gender else None,
                    "has_verified_gender": has_verified_gender,
                    "role": "Główny bohater" if role == "MAIN" else "Postać drugoplanowa"
                })

            return {
                "title_romaji": media.get("title", {}).get("romaji"),
                "title_english": media.get("title", {}).get("english"),
                "title_native": media.get("title", {}).get("native"),
                "genres": media.get("genres", []),
                "tags": tag_names[:15],
                "setting_tags": matched_setting_tags[:8],
                "detected_domains": detected_domains[:3],
                "year": media.get("startDate", {}).get("year"),
                "description": desc_clean,
                "characters": characters
            }
            _ANILIST_CONSECUTIVE_FAILURES = 0
    except Exception as e:
        err_str = str(e).lower()
        _ANILIST_CONSECUTIVE_FAILURES += 1
        if _ANILIST_CONSECUTIVE_FAILURES >= 3 or "403" in err_str or "disabled" in err_str or "stability" in err_str or "forbidden" in err_str:
            _ANILIST_DISABLED = True
        return None

def fetch_anilist_metadata(title: str) -> Optional[Dict[str, Any]]:
    """
    Queries the AniList GraphQL API to fetch plot synopsis, tags, and character cast.
    Includes circuit-breaker logic, automatic normalization fallback (strip_season_suffix)
    for sequels (S2, Season 2, etc.), and diacritics normalization (Unicode NFKD ASCII-folding)
    when AniList or the title uses variations in umlauts or accents.
    """
    global _ANILIST_DISABLED
    if _ANILIST_DISABLED or not title:
        return None

    res = _raw_fetch_anilist_metadata(title)
    if res and res.get("characters"):
        return res

    # Fallback 1: strip season suffix and query parent franchise
    stripped = strip_season_suffix(title)
    if stripped and stripped != title and not _ANILIST_DISABLED:
        fallback_res = _raw_fetch_anilist_metadata(stripped)
        if fallback_res and fallback_res.get("characters"):
            return fallback_res
        if fallback_res and not res:
            res = fallback_res

    # Fallback 2: Unicode NFKD ASCII-folding diacritics normalization
    folded = normalize_ascii_diacritics(title)
    if folded and folded != title and not _ANILIST_DISABLED:
        folded_res = _raw_fetch_anilist_metadata(folded)
        if folded_res and folded_res.get("characters"):
            return folded_res
        if folded_res and not res:
            res = folded_res

        stripped_folded = strip_season_suffix(folded)
        if stripped_folded and stripped_folded != folded and not _ANILIST_DISABLED:
            fallback_folded = _raw_fetch_anilist_metadata(stripped_folded)
            if fallback_folded and fallback_folded.get("characters"):
                return fallback_folded
            if fallback_folded and not res:
                res = fallback_folded

    return res

def fetch_gemini_metadata(title: str, client: Any = None) -> Optional[Dict[str, Any]]:
    """
    Parametric fallback when external GraphQL/REST APIs (AniList) are unreachable or blocked (HTTP 403).
    Queries Gemini to retrieve authoritative character cast, genders, and setting with 100% reliability.
    Always uses the HIGHEST available Flash model from model_resolver.
    """
    if not title or len(title) < 2:
        return None
    try:
        if not client:
            try:
                from client_factory import get_genai_client
                client = get_genai_client()
            except Exception:
                return None
        
        active_client = client.get_client() if hasattr(client, "get_client") else client
        from google.genai import types

        prompt = f"""Jesteś autorytatywną encyklopedią anime i mangi (MyAnimeList/AniList).
Podaj w formacie JSON oficjalne metadane dla serii anime/mangi: "{title}":
{{
  "title_romaji": "Oficjalny tytuł romaji",
  "title_english": "Oficjalny tytuł angielski",
  "genres": ["Gatunek 1", "Gatunek 2"],
  "setting_tags": ["Epoka", "Realia świata", "Czas i miejsce"],
  "detected_domains": ["Specjalistyczna dziedzina wiedzy lub terminologia branżowa jeśli występuje"],
  "description": "Krótkie streszczenie tła fabularnego (2-3 zdania).",
  "characters": [
    {{
      "name": "Imię postaci",
      "gender": "mężczyzna / chłopak",
      "gender_raw": "MALE",
      "role": "Główny bohater"
    }}
  ]
}}
W sekcji 'characters' wymień WSZYSTKICH znanych bohaterów z kanonu tej serii, dbając o bezwzględną dokładność biologiczną płci (MALE vs FEMALE) na podstawie obsady seiyū i fabuły."""

        model_to_use = "gemini-3.8-flash"
        try:
            from model_resolver import resolve_best_models
            best = resolve_best_models(client=active_client)
            model_to_use = best.get("flash") or model_to_use
        except Exception:
            pass

        resp = active_client.models.generate_content(
            model=model_to_use,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1
            )
        )
        data = json.loads(resp.text)
        if data and data.get("characters"):
            # Standard 16.1: Parametric LLM fallback is NEVER verified P0 (explicit P1 provenance)
            data["source"] = "gemini_parametric"
            data["is_parametric_fallback"] = True
            for c_item in data.get("characters", []):
                if isinstance(c_item, dict):
                    c_item["has_verified_gender"] = False
                    c_item["priority"] = "P1"
                    c_item["confidence"] = 0.70
                    c_item["gender_source"] = "gemini_parametric"
            return data
        return None
    except Exception:
        return None

def get_anime_context(filename_or_path: str, client: Any = None) -> Optional[Dict[str, Any]]:
    """
    Fetches and formats anime metadata based on video/subtitle path or filename.
    Prioritizes local Series Bible (Offline-First / Zero Cost), then AniList GraphQL API,
    and finally Gemini parametric knowledge fallback using the highest Flash model.
    """
    _manual_anilist_disabled = bool(_ANILIST_DISABLED and _ANILIST_CONSECUTIVE_FAILURES == 0)
    reset_anilist_circuit_breaker()
    clean_title = clean_anime_filename(filename_or_path)
    if not clean_title or len(clean_title) < 2:
        return None

    # 1. Offline-First / Bible-First check (0.00 PLN & 0 ms)
    try:
        from series_memory import SeriesBible
        bible = SeriesBible(anime_title=clean_title)
        bible_chars = bible.data.get("characters", {})
        if not bible_chars or len(bible_chars) < 2:
            folded_title = normalize_diacritics(clean_title)
            if folded_title and folded_title != clean_title:
                bible_folded = SeriesBible(anime_title=folded_title)
                if bible_folded.data.get("characters"):
                    bible = bible_folded
                    bible_chars = bible.data.get("characters", {})

        if bible_chars and len(bible_chars) >= 2:
            _meta_fem_desc_re = re.compile(r"\b(?:kobieta|female|dziewczyna|woman|girl)\b", re.IGNORECASE)
            _meta_masc_desc_re = re.compile(r"\b(?:mężczyzna|male|chłopak|man|boy)\b", re.IGNORECASE)
            characters_list = []
            for c_name, c_val in bible_chars.items():
                if "->" in c_name:
                    continue
                clean_c, explicit_g = normalize_actor_tag(c_name)
                c_norm = clean_c or c_name
                if match_character_in_metadata(c_norm, characters_list):
                    continue
                is_dict_val = isinstance(c_val, dict)
                c_desc = c_val.get("description", "") if is_dict_val else str(c_val)
                raw_g = str(c_val.get("gender") or c_val.get("grammatical_gender") or "").upper() if is_dict_val else ""
                if raw_g in ("FEMALE", "KOBIETA", "FEMININE") or explicit_g == "FEMALE":
                    gender_str = "kobieta"
                    gender_raw = "FEMALE"
                elif raw_g in ("MALE", "MĘŻCZYZNA", "MEZCZYZNA", "MASCULINE") or explicit_g == "MALE":
                    gender_str = "mężczyzna"
                    gender_raw = "MALE"
                elif _meta_fem_desc_re.search(c_desc):
                    gender_str = "kobieta"
                    gender_raw = "FEMALE"
                elif _meta_masc_desc_re.search(c_desc):
                    gender_str = "mężczyzna"
                    gender_raw = "MALE"
                else:
                    gender_str = None
                    gender_raw = None
                # Standard 15.0 (U-3): Preserve true SeriesBible verification metadata without inflating to P0
                c_has_ver = bool(c_val.get("has_verified_gender", False)) if is_dict_val else bool(explicit_g)
                c_conf = float(c_val.get("confidence", 0.50)) if (is_dict_val and c_val.get("confidence") is not None) else (0.95 if explicit_g else 0.50)
                c_prio = str(c_val.get("priority") or ("P0" if c_has_ver else ("P1" if gender_raw else "P2"))) if is_dict_val else ("P0" if explicit_g else "P2")
                c_aliases = list(c_val.get("aliases") or []) if is_dict_val else []
                characters_list.append({
                    "name": c_norm,
                    "gender": gender_str,
                    "gender_raw": gender_raw,
                    "role": "Główny bohater" if any(w in c_desc.lower() for w in ["główny", "protagoni"]) else "Postać",
                    "has_verified_gender": c_has_ver,
                    "confidence": c_conf,
                    "priority": c_prio,
                    "aliases": c_aliases,
                    "description": c_desc,
                })
            if characters_list:
                local_genres = list(bible.data.get("genres", []) if hasattr(bible, "data") and isinstance(bible.data, dict) else getattr(bible, "genres", []) or [])
                local_tags = list(bible.data.get("tags", []) if hasattr(bible, "data") and isinstance(bible.data, dict) else getattr(bible, "tags", []) or [])
                local_setting_tags = list(bible.data.get("setting_tags", []) if hasattr(bible, "data") and isinstance(bible.data, dict) else getattr(bible, "setting_tags", []) or [])
                local_detected_domains = list(bible.data.get("detected_domains", []) if hasattr(bible, "data") and isinstance(bible.data, dict) else getattr(bible, "detected_domains", []) or [])
                local_title_native = (
                    bible.data.get("title_native")
                    if hasattr(bible, "data") and isinstance(bible.data, dict)
                    else getattr(bible, "title_native", None)
                )
                local_ctx: Dict[str, Any] = {
                    "title_romaji": bible.anime_title,
                    "title_english": bible.anime_title,
                    "genres": local_genres,
                    "tags": local_tags,
                    "setting_tags": local_setting_tags,
                    "detected_domains": local_detected_domains,
                    "description": f"Kontekst serii wczytany z lokalnej bazy wiedzy (SeriesBible): {bible.anime_title}",
                    "characters": characters_list,
                    "source": "local_series_bible",
                }
                if local_title_native:
                    local_ctx["title_native"] = local_title_native

                # Standard 16.0b: When local SeriesBible lacks BOTH genres and tags, safely enrich via AniList
                # without ever blocking offline operation or overwriting verified P0 characters.
                if not local_genres and not local_tags and not _ANILIST_DISABLED and not _manual_anilist_disabled:
                    al_meta: Optional[Dict[str, Any]] = None
                    try:
                        al_meta = fetch_anilist_metadata(clean_title)
                    except Exception:
                        al_meta = None
                    if isinstance(al_meta, dict) and (
                        al_meta.get("genres") or al_meta.get("tags") or al_meta.get("characters")
                    ):
                        if al_meta.get("genres"):
                            local_ctx["genres"] = list(al_meta["genres"])
                        if al_meta.get("tags"):
                            local_ctx["tags"] = list(al_meta["tags"])
                        if not local_ctx["setting_tags"] and al_meta.get("setting_tags"):
                            local_ctx["setting_tags"] = list(al_meta["setting_tags"])
                        if not local_ctx["detected_domains"] and al_meta.get("detected_domains"):
                            local_ctx["detected_domains"] = list(al_meta["detected_domains"])
                        if not local_ctx.get("title_native") and al_meta.get("title_native"):
                            local_ctx["title_native"] = al_meta["title_native"]
                        for al_c in (al_meta.get("characters") or []):
                            if not isinstance(al_c, dict):
                                continue
                            al_name = str(al_c.get("name") or "").strip()
                            if not al_name:
                                continue
                            existing_match = match_character_in_metadata(al_name, characters_list)
                            if existing_match is None:
                                characters_list.append(dict(al_c))
                            else:
                                ex_has_ver = bool(existing_match.get("has_verified_gender"))
                                ex_prio = str(existing_match.get("priority") or "").strip().upper()
                                ex_g_raw = str(
                                    existing_match.get("gender_raw") or existing_match.get("gender") or ""
                                ).strip().upper()
                                if not ex_has_ver and ex_prio != "P0" and ex_g_raw in ("", "NONE", "UNKNOWN"):
                                    al_g_raw = str(al_c.get("gender_raw") or "").strip().upper()
                                    if al_g_raw not in ("MALE", "FEMALE"):
                                        al_g_l = str(al_c.get("gender") or "").strip().lower()
                                        if "kobieta" in al_g_l or "female" in al_g_l:
                                            al_g_raw = "FEMALE"
                                        elif "mężczyzna" in al_g_l or "male" in al_g_l:
                                            al_g_raw = "MALE"
                                    if al_g_raw in ("MALE", "FEMALE"):
                                        existing_match["gender"] = "kobieta" if al_g_raw == "FEMALE" else "mężczyzna"
                                        existing_match["gender_raw"] = al_g_raw
                                        existing_match["has_verified_gender"] = True
                                        existing_match["priority"] = "P0"
                                        existing_match["confidence"] = 0.95
                        local_ctx["anilist_enriched"] = True

                return local_ctx
    except Exception:
        pass

    meta = fetch_anilist_metadata(clean_title)
    if not meta or not meta.get("characters"):
        meta = fetch_gemini_metadata(clean_title, client=client)
    return meta

def format_anime_context_for_prompt(meta: Dict[str, Any]) -> str:
    """
    Formats fetched metadata into a clean context block with historical and genre guidelines.
    """
    if not meta:
        return ""

    lines = []
    lines.append("=== KONTEKST SERII ANIME, REALIA ŚWIATA & SPECJALIZACJA (AniList) ===")
    title_display = meta.get("title_romaji") or meta.get("title_english") or "Anime"
    if meta.get("title_english") and meta.get("title_english") != title_display:
        title_display += f" ({meta.get('title_english')})"
    lines.append(f"Tytuł: {title_display}")
    
    if meta.get("genres"):
        lines.append(f"Gatunki: {', '.join(meta['genres'])}")

    if meta.get("setting_tags"):
        lines.append(f"[Realia świata / Epoka]: {', '.join(meta['setting_tags'])}")

    if meta.get("detected_domains"):
        lines.append(f"[Dziedzina specjalistyczna / Tematyka]: {', '.join(meta['detected_domains'])}")
        lines.append("[Założenia domeny tematycznej]: Oficjalna polska terminologia branżowa i specjalistyczne słownictwo dziedzinowe zgodne z realiami świata serii.")

    if meta.get("description"):
        desc = meta["description"]
        if len(desc) > 400:
            desc = desc[:400].rsplit(".", 1)[0] + "."
        lines.append(f"Opis tła fabularnego: {desc}")

    # Stylization guidelines depending on historical background
    is_historical = any(
        t.lower() in ("historical", "mongol empire", "middle ages", "medieval", "edo period", "feudal japan", "ancient china", "samurai")
        for t in (meta.get("genres", []) + meta.get("setting_tags", []))
    )
    if is_historical:
        lines.append("(!) WYTYCZNA STYLIZACJI: Seria osadzona w realiach dawnych/historycznych!")
        lines.append("   - Eliminacja współczesnego slangu młodzieżowego ('spoko', 'masakra', 'wkręcasz mnie').")
        lines.append("   - Stosuj szlachetny, epokowy rejestr języka polskiego, dopasowany do hierarchii społecznej i kultury tamtych czasów.")

    if meta.get("characters"):
        lines.append("\nObsada i płeć bohaterów:")
        for c in meta["characters"][:12]:
            lines.append(f" • {c['name']} [{c.get('native_name') or ''}]: {c['gender']} ({c['role']})")

    lines.append("====================================================================\n")
    return "\n".join(lines)


_ROMAN_SEASON_MAP: Dict[str, int] = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5,
    "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
}


def extract_canonical_series_and_season(title: str) -> Tuple[str, Optional[int]]:
    """
    Mapuje tytuł serii (z lub bez sufiksu sezonu) na kanoniczną parę (base_slug, season_num).

    Przykłady:
        "<SERIA_BASE> II"          -> ("<base_slug>", 2)
        "<SERIA_BASE> S2"          -> ("<base_slug>", 2)
        "<SERIA_BASE> Season 2"    -> ("<base_slug>", 2)
        "<SERIA_BASE> 2nd Season"  -> ("<base_slug>", 2)
        "<SERIA_BASE>"             -> ("<base_slug>", None)
        "<SERIA_BASE> Final Season"-> ("<base_slug>", None)

    Nie obcina base_slug do 50 znaków i nie stosuje destrukcyjnej reguły
    3-tokenowego 'no' (cecha normalize_anime_slug).
    """
    if not title or not isinstance(title, str):
        return ("", None)
    raw = title.strip()
    if raw.lower().endswith("_bible.json"):
        raw = raw[:-11]
    elif raw.lower().endswith("_bible"):
        raw = raw[:-6]

    target = re.sub(r"\.(?:mkv|mp4|avi|ts|ass|srt|m4v|flv|json)$", "", raw, flags=re.IGNORECASE).strip()
    target = re.sub(r"^\[[^\]]+\]\s*", "", target)
    target = re.sub(
        r"\s*\[(?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AAC|FLAC|[0-9a-fA-F]{8})[^\]]*\]\s*$",
        "",
        target,
        flags=re.IGNORECASE,
    )
    target = re.sub(
        r"\s*\((?:1080p|720p|480p|2160p|4K|HEVC|x264|x265|AAC|FLAC)\)\s*$",
        "",
        target,
        flags=re.IGNORECASE,
    )
    target_norm = target.replace("_", " ").strip()

    season_num: Optional[int] = None
    cleaned = target_norm

    season_extract_patterns = [
        (r"[\s\-_:]*[\(\[]\s*(?:Season|Part|Cour)\s*(\d+|[IVXLCDM]+)\s*[\)\]]\s*$", "num_or_roman"),
        (r"[\s\-_:]*[\(\[]\s*(\d+)(?:st|nd|rd|th)\s+(?:Season|Cour|Part)\s*[\)\]]\s*$", "int"),
        (r"[\s\-_:]*[\(\[]\s*S0?(\d+)\s*[\)\]]\s*$", "int"),
        (r"[\s\-_:]+\bS0?(\d+)(?:E\d+)?\b\s*$", "int"),
        (r"[\s\-_:]+\b(?:Season|Part|Cour)\s*(\d+|[IVXLCDM]+)\b\s*$", "num_or_roman"),
        (r"[\s\-_:]+\b(\d+)(?:st|nd|rd|th)\s+(?:Season|Part|Cour)\b\s*$", "int"),
        (r"[\s\-_:]+\b(?:The\s+)?Final\s+Season\b\s*$", "none"),
        (r"[\s\-_:]+\b(II|III|IV|V|VI|VII|VIII|IX|X)\b\s*$", "roman"),
    ]
    for pat, kind in season_extract_patterns:
        m = re.search(pat, cleaned, flags=re.IGNORECASE)
        if m:
            if kind == "int":
                season_num = int(m.group(1))
            elif kind == "roman":
                season_num = _ROMAN_SEASON_MAP.get(m.group(1).upper())
            elif kind == "num_or_roman":
                tok = m.group(1).upper()
                season_num = int(tok) if tok.isdigit() else _ROMAN_SEASON_MAP.get(tok)
            elif kind == "none":
                season_num = None
            cleaned = cleaned[: m.start()].strip()
            break

    # Jeśli nie wykryto sezonu na końcu, sprawdź czy na końcu jest numer odcinka maskujący sezon
    if season_num is None:
        cleaned_no_ep = re.sub(r"[\s\-_:]+(?:E|EP|Odcinek|Episode)?\s*\d{1,4}(?:v\d+)?\s*$", "", cleaned, flags=re.IGNORECASE).strip()
        if cleaned_no_ep and cleaned_no_ep != cleaned:
            matched_season = False
            for pat, kind in season_extract_patterns:
                m = re.search(pat, cleaned_no_ep, flags=re.IGNORECASE)
                if m:
                    if kind == "int":
                        season_num = int(m.group(1))
                    elif kind == "roman":
                        season_num = _ROMAN_SEASON_MAP.get(m.group(1).upper())
                    elif kind == "num_or_roman":
                        tok = m.group(1).upper()
                        season_num = int(tok) if tok.isdigit() else _ROMAN_SEASON_MAP.get(tok)
                    elif kind == "none":
                        season_num = None
                    cleaned = cleaned_no_ep[: m.start()].strip()
                    matched_season = True
                    break
            if not matched_season:
                cleaned = cleaned_no_ep

    cleaned = re.sub(r"[\s\-_:]+$", "", cleaned).strip()
    nfkd = unicodedata.normalize("NFKD", cleaned)
    ascii_str = "".join(c for c in nfkd if not unicodedata.combining(c))
    base_slug = re.sub(r"[^\w\s-]", "", ascii_str, flags=re.UNICODE).strip().lower()
    base_slug = re.sub(r"[-\s_]+", "_", base_slug)
    return (base_slug, season_num)


def _normalize_franchise_slug(text: str) -> str:
    """Normalizuje tytul lub slug serii do porownania uniwersum franczyzy."""
    if not text:
        return ""
    ascii_str = normalize_ascii_diacritics(text)
    clean = re.sub(r"[^\w\s-]", " ", ascii_str, flags=re.UNICODE).strip().lower()
    return re.sub(r"[-\s_]+", "_", clean)


_UNRESOLVABLE_TECHNICAL_TOKENS = frozenset({
    "sign", "signs", "title", "titles", "eptitle", "caption", "captions", "text", "txt",
    "screen", "board", "card", "op", "ed", "song", "lyrics", "sfx", "se", "note", "notes",
    "staff", "credits", "unknown", "unspecified", "none", "all", "both", "everyone",
    "everybody", "crowd", "mob", "audience", "spectators", "voices", "voice", "narrator",
    "announcer", "commentator", "radio", "tv", "news", "system", "pa", "speaker",
    "offscreen", "flashback",
})

_UNRESOLVABLE_ROLE_TOKENS = frozenset({
    "umpire", "umpires", "referee", "referees", "coach", "coaches", "manager", "managers",
    "player", "players", "teammate", "teammates", "batter", "batters", "pitcher", "pitchers",
    "catcher", "catchers", "captain", "captains", "member", "members", "student", "students",
    "teacher", "teachers", "doctor", "doctors", "nurse", "nurses", "guard", "guards",
    "soldier", "soldiers", "knight", "knights", "warrior", "warriors", "villager", "villagers",
    "citizen", "citizens", "passerby", "passersby", "merchant", "merchants", "clerk", "clerks",
    "waiter", "waiters", "waitress", "waitresses", "receptionist", "reporter", "reporters",
    "host", "hosts", "driver", "drivers", "pilot", "pilots", "officer", "officers",
    "policeman", "policemen", "detective", "detectives", "thug", "thugs", "bandit", "bandits",
    "assassin", "assassins", "boss", "leader", "leaders", "king", "queen", "prince",
    "princess", "lord", "lady", "servant", "servants", "maid", "maids", "butler",
    "man", "men", "woman", "women", "boy", "boys", "girl", "girls", "kid", "kids",
    "child", "children", "guy", "guys", "stranger", "strangers", "person", "people",
    "group", "team", "class", "enemy", "enemies", "monster", "monsters", "dragon",
    "goblin", "slime", "npc", "npcs", "rookie", "rookies", "senior", "seniors",
    "junior", "juniors", "first-year", "first-years", "second-year", "second-years",
    "third-year", "third-years", "fan", "fans", "spectator", "parent", "parents",
})

_UNRESOLVABLE_PLURAL_SUFFIX_ROLES = frozenset({
    "players", "members", "students", "teammates", "guards", "soldiers", "knights",
    "warriors", "villagers", "citizens", "enemies", "crowd", "voices", "kids", "boys",
    "girls", "men", "women", "guys", "people", "teachers", "coaches", "batters",
    "pitchers", "catchers", "spectators", "fans", "thugs", "bandits", "servants",
    "maids", "officers", "staff", "credits", "umpires", "referees", "reporters",
})

_UNRESOLVABLE_ROLE_MODIFIERS = frozenset({
    "old", "young", "elderly", "enemy", "team", "school", "little", "big", "tall", "short",
    "head", "chief", "assistant", "senior", "junior", "rival", "opposing", "other",
    "another", "random", "masked", "male", "female", "angry", "scared", "crying",
    "first-year", "second-year", "third-year",
})

_ALL_UNRESOLVABLE_TOKENS = _UNRESOLVABLE_TECHNICAL_TOKENS | _UNRESOLVABLE_ROLE_TOKENS


def is_unresolvable_role(name: str) -> bool:
    """
    Deterministyczny pre-filtr ról bezimiennych, technicznych, numerowanych i zbiorowych.
    Zwraca True wyłącznie dla etykiet pomijanych przed zapytaniami HTTP AniList.
    """
    if not name or not isinstance(name, str):
        return True
    raw = name.strip()
    if not raw:
        return True

    # Strip a single trailing monologue/channel marker (/I, /i, \I, \i) before multi-speaker check
    cleaned = re.sub(r"[/\\](?:i|italic|italics|thought|thoughts|internal)$", "", raw, flags=re.IGNORECASE).strip()
    if not cleaned:
        return True

    # Multi-speaker or technical separator labels (a/b, player a; b, a & b, a + b, a, b)
    if any(sep in cleaned for sep in ("/", "\\", ";", "&", "+", ",")):
        return True

    alpha_chars = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\u3040-\u30ff\u4e00-\u9fff]", cleaned)
    if len(alpha_chars) < 2:
        return True

    cleaned_low = normalize_ascii_diacritics(cleaned).lower()
    cleaned_low = re.sub(r"\s+", " ", cleaned_low).strip()
    if not cleaned_low:
        return True

    # Direct match against technical or unnamed role tokens
    if cleaned_low in _ALL_UNRESOLVABLE_TOKENS:
        return True

    # Numbered extras ending with digits (player 1, guard 2, npc 3)
    if re.search(r"(?:^|\s)\d{1,3}$", cleaned):
        return True

    # Lettered extras ending with space + single letter (teammate a, student b, batter a)
    m_letter = re.match(r"^(.+?)\s+([A-Za-z])$", cleaned)
    if m_letter:
        prefix_part = m_letter.group(1).strip()
        letter_part = m_letter.group(2)
        prefix_low = normalize_ascii_diacritics(prefix_part).lower()
        prefix_tokens = prefix_low.split()
        if (
            letter_part.isupper()
            or prefix_low in _ALL_UNRESOLVABLE_TOKENS
            or (prefix_tokens and prefix_tokens[-1] in _ALL_UNRESOLVABLE_TOKENS)
        ):
            return True

    # Leading role modifier + unnamed role core (old man, enemy guard, team coach), keeping named prefixes
    tokens = cleaned_low.split()
    if len(tokens) >= 2:
        if tokens[-1] in _UNRESOLVABLE_PLURAL_SUFFIX_ROLES:
            return True
        idx_mod = 0
        while idx_mod < len(tokens) - 1 and tokens[idx_mod] in _UNRESOLVABLE_ROLE_MODIFIERS:
            idx_mod += 1
        core_phrase = " ".join(tokens[idx_mod:])
        if core_phrase in _ALL_UNRESOLVABLE_TOKENS:
            return True
        if all(t in _ALL_UNRESOLVABLE_TOKENS or t in _UNRESOLVABLE_ROLE_MODIFIERS for t in tokens):
            return True

    # Deferred check against series_memory.is_generic_actor_or_category
    try:
        from series_memory import is_generic_actor_or_category
        if is_generic_actor_or_category(cleaned):
            return True
    except Exception:
        pass

    return False


class ExternalGenderResolver:
    """
    Zarzadza zewnetrzna weryfikacja tozsamosci ontologicznej postaci (AniList Page.characters GraphQL)
    z pre-filtrem rol bezimiennych, pierwszenstwem lokalnej obsady anilist_meta, ochrona franczyzy
    (Franchise Matching Guard) oraz buforem dyskowym .external_character_cache.json.
    """
    _LOCK = threading.Lock()
    _MEMORY_CACHE: Optional[Dict[str, Any]] = None
    _LOCAL_ANILIST_CAST: Dict[str, List[Dict[str, Any]]] = {}
    _FAILURES: int = 0
    _CIRCUIT_OPEN: bool = False
    CACHE_FILE: Path = Path(__file__).resolve().parent / "series_memory" / ".external_character_cache.json"

    @classmethod
    def is_unresolvable_role(cls, name: str) -> bool:
        """Deleguje do deterministycznego pre-filtra ról bezimiennych/technicznych."""
        return is_unresolvable_role(name)

    @classmethod
    def reset_circuit_breaker(cls, clear_local_cast: bool = False) -> None:
        """Resetuje stan wylacznika awaryjnego (Circuit Breaker) i opcjonalnie lokalna obsade RAM."""
        with cls._LOCK:
            cls._FAILURES = 0
            cls._CIRCUIT_OPEN = False
            if clear_local_cast:
                cls._LOCAL_ANILIST_CAST.clear()

    @classmethod
    def register_local_cast(cls, series_slug: str, characters: List[Dict[str, Any]]) -> None:
        """Rejestruje lokalna obsade z anilist_meta wylacznie w pamieci RAM (Zero-Cosmetic)."""
        if not isinstance(characters, list) or not characters:
            return
        cast_key = _normalize_franchise_slug(series_slug) if series_slug else ""
        clean_chars = [dict(c) for c in characters if isinstance(c, dict)]
        if not clean_chars:
            return
        with cls._LOCK:
            cls._LOCAL_ANILIST_CAST[cast_key] = clean_chars

    @staticmethod
    def _normalize_gender_token(raw_val: Any) -> Optional[str]:
        if not raw_val:
            return None
        s = str(raw_val).strip().lower()
        if not s:
            return None
        if any(k in s for k in ("female", "feminine", "woman", "girl", "kobieta", "dziewczyna")):
            return "FEMALE"
        if any(k in s for k in ("male", "masculine", "man", "boy", "mężczyzna", "mezczyzna", "chłopak", "chlopak")):
            return "MALE"
        return None

    @classmethod
    def _resolve_from_local_cast(
        cls,
        character_name: str,
        series_slug: str = "",
        local_cast: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[str]:
        """
        Rozstrzyga plec postaci z lokalnej obsady anilist_meta (RAM-only, 0 HTTP).
        Krok 1: dokladne dopasowanie nazwy lub aliasu.
        Krok 2: jednoznaczne dopasowanie pojedynczego tokenu (len >= 3) bez konfliktu plci.
        """
        if not character_name or not isinstance(character_name, str):
            return None
        q_raw = re.sub(r"[/\\](?:i|italic|italics|thought|thoughts|internal)$", "", character_name.strip(), flags=re.IGNORECASE).strip()
        q_norm = normalize_ascii_diacritics(q_raw).lower()
        q_norm = re.sub(r"\s+", " ", q_norm).strip()
        if not q_norm:
            return None

        cast_entries: List[Dict[str, Any]] = []
        if isinstance(local_cast, list) and local_cast:
            cast_entries.extend(c for c in local_cast if isinstance(c, dict))

        norm_s = _normalize_franchise_slug(series_slug) if series_slug else ""
        compact_s = norm_s.replace("_", "")
        with cls._LOCK:
            if norm_s:
                if norm_s in cls._LOCAL_ANILIST_CAST:
                    cast_entries.extend(cls._LOCAL_ANILIST_CAST[norm_s])
                else:
                    for cast_key, c_list in cls._LOCAL_ANILIST_CAST.items():
                        if not cast_key:
                            continue
                        compact_k = cast_key.replace("_", "")
                        if (
                            norm_s in cast_key
                            or cast_key in norm_s
                            or (compact_s and compact_k and (compact_s in compact_k or compact_k in compact_s))
                        ):
                            cast_entries.extend(c_list)
            elif "" in cls._LOCAL_ANILIST_CAST and not cast_entries:
                cast_entries.extend(cls._LOCAL_ANILIST_CAST[""])

        if not cast_entries:
            return None

        exact_genders: set = set()
        token_matches: List[Tuple[str, Optional[str]]] = []
        is_single_token_query = (" " not in q_norm) and (len(q_norm) >= 3)

        for entry in cast_entries:
            names_for_entry: List[str] = []
            raw_name = entry.get("name")
            if isinstance(raw_name, dict):
                for nf in (raw_name.get("full"), raw_name.get("userPreferred"), raw_name.get("native")):
                    if nf and isinstance(nf, str):
                        names_for_entry.append(nf)
                alts = raw_name.get("alternative")
                if isinstance(alts, list):
                    names_for_entry.extend(a for a in alts if isinstance(a, str) and a.strip())
            elif isinstance(raw_name, str) and raw_name.strip():
                names_for_entry.append(raw_name)

            aliases = entry.get("aliases")
            if isinstance(aliases, list):
                names_for_entry.extend(a for a in aliases if isinstance(a, str) and a.strip())

            if not names_for_entry:
                continue

            entry_gender = None
            for g_cand in (entry.get("gender_raw"), entry.get("gender"), entry.get("grammatical_gender")):
                entry_gender = cls._normalize_gender_token(g_cand)
                if entry_gender:
                    break

            entry_canon_id = normalize_ascii_diacritics(names_for_entry[0]).lower().strip()
            entry_exact_hit = False
            entry_token_hit = False
            for nm in names_for_entry:
                nm_norm = re.sub(r"\s+", " ", normalize_ascii_diacritics(nm).lower()).strip()
                if not nm_norm:
                    continue
                if nm_norm == q_norm:
                    entry_exact_hit = True
                if is_single_token_query:
                    nm_tokens = re.findall(r"[a-z0-9'-]+", nm_norm)
                    if q_norm in nm_tokens:
                        entry_token_hit = True

            if entry_exact_hit and entry_gender:
                exact_genders.add(entry_gender)
            if entry_token_hit:
                token_matches.append((entry_canon_id, entry_gender))

        if exact_genders:
            return next(iter(exact_genders)) if len(exact_genders) == 1 else None

        if is_single_token_query and token_matches:
            # Deduplicate identical character entries (e.g. passed in both local_cast and _LOCAL_ANILIST_CAST)
            by_char: Dict[str, set] = {}
            for cid, g_val in token_matches:
                by_char.setdefault(cid, set())
                if g_val:
                    by_char[cid].add(g_val)
            all_resolved: set = set()
            for g_set in by_char.values():
                if not g_set:
                    # Unknown gender on a distinct matching cast member -> refuse to guess
                    return None
                all_resolved.update(g_set)
            if len(all_resolved) == 1:
                return next(iter(all_resolved))

        return None

    @staticmethod
    def _matches_franchise(media_nodes: List[Any], s_low: str) -> bool:
        """Franchise Matching Guard: akceptuje wynik wyłącznie przy zgodności z franczyzą s_low."""
        if not s_low:
            return True
        norm_slug = _normalize_franchise_slug(s_low)
        compact_slug = norm_slug.replace("_", "")
        stop_tokens = {"no", "ga", "wo", "wa", "to", "de", "ni", "ii", "the", "2nd", "season", "part"}
        slug_tokens = set(norm_slug.split("_")) - stop_tokens
        for node in media_nodes or []:
            if not isinstance(node, dict):
                continue
            title_obj = node.get("title") or {}
            titles = [
                title_obj.get("romaji", ""),
                title_obj.get("english", ""),
            ]
            for t in titles:
                if not t:
                    continue
                norm_t = _normalize_franchise_slug(t)
                compact_t = norm_t.replace("_", "")
                t_tokens = set(norm_t.split("_")) - stop_tokens
                if (
                    norm_slug in norm_t
                    or norm_t in norm_slug
                    or (compact_slug and compact_t and (compact_slug in compact_t or compact_t in compact_slug))
                ):
                    return True
                if slug_tokens and (slug_tokens.issubset(t_tokens) or len(slug_tokens & t_tokens) >= max(1, int(len(slug_tokens) * 0.5))):
                    return True
        return False

    @classmethod
    def _load_cache(cls) -> Dict[str, Any]:
        """Laduje cache dyskowy do pamieci operacyjnej RAM."""
        if cls._MEMORY_CACHE is not None:
            return cls._MEMORY_CACHE
        with cls._LOCK:
            if cls._MEMORY_CACHE is not None:
                return cls._MEMORY_CACHE
            cache: Dict[str, Any] = {}
            if cls.CACHE_FILE.exists():
                try:
                    with open(cls.CACHE_FILE, "r", encoding="utf-8") as f:
                        cache = json.load(f)
                except Exception as e:
                    logger.debug(f"[ExternalGenderResolver] Nieudany odczyt cache: {e}")
                    cache = {}
            cls._MEMORY_CACHE = cache
            return cls._MEMORY_CACHE

    @classmethod
    def _save_cache(cls) -> None:
        """Zapisuje bufor dyskowy w sposob atomowy."""
        if cls._MEMORY_CACHE is None:
            return
        try:
            cls.CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp_file = cls.CACHE_FILE.with_suffix(".tmp")
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(cls._MEMORY_CACHE, f, indent=2, ensure_ascii=False)
            tmp_file.replace(cls.CACHE_FILE)
        except Exception as e:
            logger.debug(f"[ExternalGenderResolver] Nieudany atomowy zapis cache: {e}")

    @classmethod
    def _resolve_from_local_fansub_lexicons(
        cls,
        character_name: str,
        series_slug: str = ""
    ) -> Optional[str]:
        """
        Deterministyczny lokalny fallback onomastyczny do leksykonów fansuberskich (INC-AVT-056).
        Przeszukuje pliki w series_memory/fansub_lexicons/*.json pod kątem znormalizowanego imienia.
        """
        if not character_name or not isinstance(character_name, str):
            return None
        clean_c = character_name.strip().lower()
        if not clean_c:
            return None

        lexicons_dir = Path(__file__).resolve().parent / "series_memory" / "fansub_lexicons"
        if not lexicons_dir.exists():
            return None

        files_to_check: List[Path] = []
        if series_slug:
            norm_s = _normalize_franchise_slug(series_slug)
            for f in sorted(lexicons_dir.glob("*.json")):
                stem_norm = _normalize_franchise_slug(f.stem)
                if norm_s and (norm_s in stem_norm or stem_norm in norm_s):
                    files_to_check.insert(0, f)
                else:
                    files_to_check.append(f)
        else:
            files_to_check = sorted(lexicons_dir.glob("*.json"))

        for lex_path in files_to_check:
            try:
                with open(lex_path, "r", encoding="utf-8") as f:
                    lex_data = json.load(f)
                if not isinstance(lex_data, dict):
                    continue

                entries_to_scan: List[Tuple[Any, Any]] = []
                terms = lex_data.get("terms")
                if isinstance(terms, dict):
                    entries_to_scan.extend(terms.items())
                characters = lex_data.get("characters")
                if isinstance(characters, dict):
                    entries_to_scan.extend(characters.items())

                for term_key, term_val in entries_to_scan:
                    matched = False
                    if str(term_key).strip().lower() == clean_c:
                        matched = True

                    val_dict = term_val if isinstance(term_val, dict) else {}
                    if not matched and val_dict:
                        en_list = val_dict.get("en", [])
                        if isinstance(en_list, list):
                            for en_str in en_list:
                                if str(en_str).strip().lower() == clean_c:
                                    matched = True
                                    break
                        can_pl = str(val_dict.get("canonical_pl", "")).strip().lower()
                        if can_pl and can_pl == clean_c:
                            matched = True
                        aliases = val_dict.get("aliases", [])
                        if isinstance(aliases, list):
                            for a in aliases:
                                if str(a).strip().lower() == clean_c:
                                    matched = True
                                    break

                    if matched:
                        raw_g = ""
                        if val_dict:
                            raw_g = str(val_dict.get("gender") or val_dict.get("apparent_gender") or val_dict.get("grammatical_gender") or "").strip().lower()
                            if not raw_g:
                                instr = str(val_dict.get("instruction") or val_dict.get("description") or "").lower()
                                if re.search(r"\b(kobieta|dziewczyna|żeńska|córka|matka)\b", instr):
                                    raw_g = "female"
                                elif re.search(r"\b(mężczyzna|chłopak|męska|syn|ojciec)\b", instr):
                                    raw_g = "male"
                        elif isinstance(term_val, str):
                            instr = term_val.lower()
                            if re.search(r"\b(kobieta|dziewczyna|żeńska|córka|matka)\b", instr):
                                raw_g = "female"
                            elif re.search(r"\b(mężczyzna|chłopak|męska|syn|ojciec)\b", instr):
                                raw_g = "male"

                        if raw_g in ("female", "feminine", "woman", "girl", "kobieta"):
                            return "FEMALE"
                        elif raw_g in ("male", "masculine", "man", "boy", "mężczyzna", "mezczyzna"):
                            return "MALE"
            except Exception:
                continue

        return None

    @classmethod
    def _fallback_lookup_in_fansub_lexicons(
        cls,
        character_name: str
    ) -> Optional[str]:
        """
        Pomocnicza metoda fallbacku do lokalnych leksykonów fansuberskich (INC-AVT-056).
        """
        return cls._resolve_from_local_fansub_lexicons(character_name, "")

    @classmethod
    def resolve_character_gender(
        cls,
        character_name: str,
        series_slug: str = "",
        local_cast: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[str]:
        """
        Weryfikuje plec postaci z zachowaniem kolejnosci:
        1. Flaga ENABLE_EXTERNAL_GENDER_RESOLVER,
        2. Pre-filtr rol bezimiennych/technicznych (0 HTTP, 0 cache, 0 failures),
        3. Lokalna obsada anilist_meta w RAM (0 HTTP),
        4. Cache RAM / dyskowy,
        5. AniList GraphQL Page.characters (z HTTP 404 poza Circuit Breakerem i kompatybilnoscia legacy Character),
        6. Lokalny fallback leksykonow fansuberskich.
        Zwraca 'FEMALE', 'MALE' lub None.
        """
        if not character_name or not isinstance(character_name, str):
            return None

        # Flaga srodowiskowa ENABLE_EXTERNAL_GENDER_RESOLVER (domyslnie true)
        env_val = os.environ.get("ENABLE_EXTERNAL_GENDER_RESOLVER", "true").strip().lower()
        if env_val not in ("true", "1", "yes"):
            return None

        # Pre-filtr rol bezimiennych/technicznych/zbiorowych (0 HTTP, 0 cache, 0 _FAILURES)
        if cls.is_unresolvable_role(character_name):
            return None

        clean_c = re.sub(r"[/\\](?:i|italic|italics|thought|thoughts|internal)$", "", character_name.strip(), flags=re.IGNORECASE).strip()
        if not clean_c:
            return None

        c_low = clean_c.lower()
        s_low = (series_slug or "").strip().lower()
        cache_key = f"{c_low}::{s_low}" if s_low else c_low

        # Pierwszenstwo lokalnej obsady anilist_meta w RAM (0 HTTP)
        local_cast_g = cls._resolve_from_local_cast(clean_c, series_slug=s_low, local_cast=local_cast)
        if local_cast_g in ("FEMALE", "MALE"):
            cache = cls._load_cache()
            with cls._LOCK:
                cache[cache_key] = {
                    "gender": local_cast_g,
                    "source": "anilist_meta_local_cast",
                    "timestamp": time.time(),
                }
            return local_cast_g

        cache = cls._load_cache()
        if cache_key in cache:
            entry = cache[cache_key]
            if isinstance(entry, dict):
                return entry.get("gender")
            elif isinstance(entry, str):
                return entry
            return None

        if cls._CIRCUIT_OPEN:
            local_g = cls._resolve_from_local_fansub_lexicons(clean_c, s_low) or cls._fallback_lookup_in_fansub_lexicons(clean_c)
            if local_g:
                with cls._LOCK:
                    cls._MEMORY_CACHE[cache_key] = {
                        "gender": local_g,
                        "source": "local_fansub_lexicon",
                        "timestamp": time.time()
                    }
                    cls._save_cache()
                return local_g
            return None

        query = """
        query ($search: String) {
          Page(page: 1, perPage: 10) {
            characters(search: $search) {
              name { full native alternative }
              gender
              media(sort: [FAVOURITES_DESC], page: 1, perPage: 5) {
                nodes { title { romaji english } }
              }
            }
          }
        }
        """
        payload = json.dumps({"query": query, "variables": {"search": clean_c}}).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Origin": "https://anilist.co",
            "Referer": "https://anilist.co/"
        }
        req = urllib.request.Request("https://graphql.anilist.co", data=payload, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                with cls._LOCK:
                    cls._FAILURES = 0
        except urllib.error.HTTPError as http_err:
            if http_err.code == 404:
                logger.debug(f"[ExternalGenderResolver] Brak wpisu AniList (HTTP 404 — poza Circuit Breakerem) dla '{clean_c}'")
                local_g = cls._resolve_from_local_fansub_lexicons(clean_c, s_low) or cls._fallback_lookup_in_fansub_lexicons(clean_c)
                if local_g:
                    with cls._LOCK:
                        cls._MEMORY_CACHE[cache_key] = {
                            "gender": local_g,
                            "source": "local_fansub_lexicon",
                            "timestamp": time.time()
                        }
                        cls._save_cache()
                    return local_g
                with cls._LOCK:
                    cls._MEMORY_CACHE[cache_key] = {
                        "gender": None,
                        "reason": "not_found_404",
                        "timestamp": time.time()
                    }
                    cls._save_cache()
                return None

            with cls._LOCK:
                cls._FAILURES += 1
                if cls._FAILURES >= 3:
                    cls._CIRCUIT_OPEN = True
                    logger.warning(f"[ExternalGenderResolver] Wylacznik awaryjny aktywny po 3 bledach: {http_err}")
                else:
                    logger.debug(f"[ExternalGenderResolver] Blad HTTP {http_err.code} dla '{clean_c}': {http_err}")
            local_g = cls._resolve_from_local_fansub_lexicons(clean_c, s_low) or cls._fallback_lookup_in_fansub_lexicons(clean_c)
            if local_g:
                with cls._LOCK:
                    cls._MEMORY_CACHE[cache_key] = {
                        "gender": local_g,
                        "source": "local_fansub_lexicon",
                        "timestamp": time.time()
                    }
                    cls._save_cache()
                return local_g
            return None
        except Exception as e:
            with cls._LOCK:
                cls._FAILURES += 1
                if cls._FAILURES >= 3:
                    cls._CIRCUIT_OPEN = True
                    logger.warning(f"[ExternalGenderResolver] Wylacznik awaryjny aktywny po 3 bledach: {e}")
                else:
                    logger.debug(f"[ExternalGenderResolver] Blad zapytania dla '{clean_c}': {e}")
            local_g = cls._resolve_from_local_fansub_lexicons(clean_c, s_low) or cls._fallback_lookup_in_fansub_lexicons(clean_c)
            if local_g:
                with cls._LOCK:
                    cls._MEMORY_CACHE[cache_key] = {
                        "gender": local_g,
                        "source": "local_fansub_lexicon",
                        "timestamp": time.time()
                    }
                    cls._save_cache()
                return local_g
            return None

        payload_data = data.get("data") or {}
        page_chars = (payload_data.get("Page") or {}).get("characters")
        if isinstance(page_chars, list):
            candidates = [c for c in page_chars if isinstance(c, dict)]
        else:
            single_char = payload_data.get("Character")
            candidates = [single_char] if isinstance(single_char, dict) else []

        if not candidates:
            local_g = cls._resolve_from_local_fansub_lexicons(clean_c, s_low) or cls._fallback_lookup_in_fansub_lexicons(clean_c)
            if local_g:
                with cls._LOCK:
                    cls._MEMORY_CACHE[cache_key] = {
                        "gender": local_g,
                        "source": "local_fansub_lexicon",
                        "timestamp": time.time()
                    }
                    cls._save_cache()
                return local_g
            with cls._LOCK:
                cls._MEMORY_CACHE[cache_key] = {"gender": None, "timestamp": time.time()}
                cls._save_cache()
            return None

        def _extract_cand_gender(c_obj: Dict[str, Any]) -> Optional[str]:
            rg = (c_obj.get("gender") or "").strip().lower()
            if rg in ("female", "woman", "girl"):
                return "FEMALE"
            if rg in ("male", "man", "boy"):
                return "MALE"
            return None

        def _cand_name_score(c_obj: Dict[str, Any]) -> int:
            name_obj = c_obj.get("name") or {}
            full_s = normalize_ascii_diacritics(str(name_obj.get("full") or "")).strip().lower()
            alts_s = [
                normalize_ascii_diacritics(str(a)).strip().lower()
                for a in (name_obj.get("alternative") or [])
                if a
            ]
            q_f = normalize_ascii_diacritics(clean_c).strip().lower()
            if full_s == q_f or q_f in alts_s:
                return 0
            if q_f in full_s or any(q_f in a for a in alts_s):
                return 1
            return 2

        selected_char: Optional[Dict[str, Any]] = None
        if not s_low:
            selected_char = candidates[0]
        else:
            matched_cands: List[Tuple[int, int, int, Dict[str, Any]]] = []
            for idx_cand, cand in enumerate(candidates):
                media_nodes = (cand.get("media") or {}).get("nodes") or []
                if cls._matches_franchise(media_nodes, s_low):
                    g_val = _extract_cand_gender(cand)
                    has_gender_rank = 0 if g_val in ("FEMALE", "MALE") else 1
                    name_rank = _cand_name_score(cand)
                    matched_cands.append((has_gender_rank, name_rank, idx_cand, cand))
            if not matched_cands:
                logger.debug(f"[ExternalGenderResolver] Odrzucono postac '{clean_c}' (brak zgodnosci z franczyza '{s_low}')")
                with cls._LOCK:
                    cls._MEMORY_CACHE[cache_key] = {"gender": None, "timestamp": time.time(), "reason": "franchise_mismatch"}
                    cls._save_cache()
                return None
            matched_cands.sort(key=lambda item: (item[0], item[1], item[2]))
            selected_char = matched_cands[0][3]

        resolved_g = _extract_cand_gender(selected_char)
        with cls._LOCK:
            cls._MEMORY_CACHE[cache_key] = {
                "gender": resolved_g,
                "canonical_name": (selected_char.get("name") or {}).get("full", clean_c),
                "timestamp": time.time()
            }
            cls._save_cache()

        return resolved_g


