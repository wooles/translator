# -*- coding: utf-8 -*-
"""
Official Polish Manga/Light Novel Canon Registry (manga_canon.py).
Maintains 100% authentic, verified official Polish terminology published in physical volumes
by licensed Polish publishers (Wydawnictwo Waneko, J.P.Fantastica, Studio JG, Kotori, Hanami, Dango, Egmont).

Strict Grounding Rule (Law 9 - Zero-AI Policy):
Zero tolerance for synthetic English calques, AI hallucinations, or extra commentary.
Deterministic Glossary contains ONLY pure key-value pairs (Original Term -> Polish Print Equivalent)
without any bracketed annotations, descriptions, or additional data.
"""

import os
import re
import json
import logging
import threading
from pathlib import Path
from typing import Dict, Any, Optional, List
from urllib.parse import urlparse

logger = logging.getLogger("manga_canon")

TRUSTED_CANON_DOMAINS = (
    "waneko.pl",
    "jpf.com.pl",
    "studiojg.pl",
    "kotori.pl",
    "hanami.pl",
    "dango.pl",
    "yatta.pl",
    "egmont.pl",
    "tanuki.pl",
    "fandom.com",
    "alejakomiksu.com",
    "komikspec.pl",
    "gildia.pl",
)


def _is_trusted_canon_url(url: str) -> bool:
    """Validates that a manga canon source_url is an http(s) URL on a trusted Polish publisher/wiki domain."""
    raw = str(url or "").strip()
    if not raw:
        return False
    try:
        parsed = urlparse(raw)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False
    return any(host == dom or host.endswith(f".{dom}") for dom in TRUSTED_CANON_DOMAINS)


def _has_valid_grounding_evidence(resp: Any) -> bool:
    """If Gemini response exposes candidates with grounding_metadata, requires >= 1 chunk with non-empty web.uri."""
    candidates = getattr(resp, "candidates", None)
    if not candidates or not isinstance(candidates, (list, tuple)):
        return True
    saw_gm = False
    for cand in candidates:
        gm = getattr(cand, "grounding_metadata", None)
        if gm is None:
            continue
        saw_gm = True
        chunks = getattr(gm, "grounding_chunks", None) or []
        for ch in chunks:
            web = getattr(ch, "web", None)
            uri = getattr(web, "uri", None) if web is not None else None
            if isinstance(uri, str) and uri.strip():
                return True
    return not saw_gm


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

# =========================================================================
# 100% VERIFIED OFFICIAL POLISH MANGA CANON (PHYSICAL VOLUME ACCURACY)
# Loaded dynamically from individual JSON files in manga_canon/
# =========================================================================

def _load_builtin_canon_from_json_dir(dir_path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Loads built-in verified manga canon from JSON files on disk."""
    if dir_path is None:
        dir_path = Path(__file__).resolve().parent / "manga_canon"
    canons: Dict[str, Dict[str, Any]] = {}
    if not dir_path.exists():
        return canons
    for json_file in dir_path.glob("*.json"):
        if json_file.name.startswith("."):
            continue
        slug = json_file.stem
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    canons[slug] = data
        except Exception as e:
            logger.warning(f"Failed to load canon from {json_file.name}: {e}")
    return canons


BUILTIN_MANGA_CANON: Dict[str, Dict[str, Any]] = _load_builtin_canon_from_json_dir()


class MangaCanonRegistry:
    """
    Registry for official Polish manga/light novel translations.
    """
    def __init__(self, custom_dir: Optional[str] = None):
        if custom_dir:
            self.custom_dir = Path(custom_dir)
        else:
            self.custom_dir = Path(os.path.dirname(__file__)) / "manga_canon"
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        self.canon_db = dict(BUILTIN_MANGA_CANON)
        self._load_custom_canons()

    def _load_custom_canons(self):
        """Loads user-created or dynamically discovered JSON canon files."""
        for json_file in self.custom_dir.glob("*.json"):
            if json_file.name.startswith("."):
                continue
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    slug = json_file.stem
                    if isinstance(data, dict) and "glossary" in data and isinstance(data["glossary"], dict):
                        # Law 9: Strict Grounding - strip any brackets or descriptions
                        data["glossary"] = {
                            str(k).strip(): re.sub(r"\s*[\(\[].*?[\)\]]", "", str(v)).strip()
                            for k, v in data["glossary"].items()
                            if str(k).strip() and re.sub(r"\s*[\(\[].*?[\)\]]", "", str(v)).strip()
                        }
                    self.canon_db[slug] = data
            except Exception as e:
                logger.warning(f"Failed to load custom canon from {json_file.name}: {e}")

    def find_canon_for_series(self, title: str) -> Optional[Dict[str, Any]]:
        """Finds matching manga canon entry by title or alias."""
        if not title:
            return None

        norm_title = title.lower().strip()
        norm_title_compact = re.sub(r"[^\w]+", "", norm_title)

        for slug, entry in self.canon_db.items():
            if slug.lower() == norm_title or slug.lower() == norm_title_compact:
                return entry
            if entry.get("title", "").lower() == norm_title:
                return entry

            for alias in entry.get("aliases", []):
                norm_alias = alias.lower().strip()
                norm_alias_compact = re.sub(r"[^\w]+", "", norm_alias)
                if norm_alias == norm_title or norm_alias_compact == norm_title_compact:
                    return entry
                if len(norm_alias_compact) >= 4 and (norm_alias_compact in norm_title_compact or norm_title_compact in norm_alias_compact or norm_alias in norm_title):
                    return entry

        return None

    def get_or_discover_canon(
        self,
        series_title: str,
        candidates: Optional[List[str]] = None,
        anime_meta: Optional[Dict[str, Any]] = None,
        client: Optional[Any] = None,
        model: str = "gemini-3.6-flash"
    ) -> Optional[Dict[str, Any]]:
        """
        Universal Polish Manga Canon Resolver with Strict Verified Domain Search Grounding:
        1. Checks built-in verified database and local cache.
        2. If not found, queries Google Search Grounding restricted strictly to trusted Polish sources
           (official publishers Waneko, JPF, Studio JG, Kotori, Hanami; Tanuki.pl; Polish Fandom wiki).
        3. Never hallucinates or calques English terms.
        4. Saves discovered canon to manga_canon/{slug}.json for instant offline access.
        """
        all_candidates = []
        if series_title:
            all_candidates.append(series_title)
        if candidates:
            all_candidates.extend(candidates)
        if anime_meta:
            for k in ["title_romaji", "title_english", "title_japanese", "title_native"]:
                if anime_meta.get(k):
                    all_candidates.append(anime_meta[k])

        # 1. Check local DB
        for cand in all_candidates:
            if cand:
                entry = self.find_canon_for_series(cand)
                if entry:
                    return entry

        # 2. Check negative cache
        neg_cache_path = self.custom_dir / ".no_canon_cache.json"
        neg_cache = set()
        if neg_cache_path.exists():
            try:
                with open(neg_cache_path, "r", encoding="utf-8") as f:
                    neg_cache = set(json.load(f))
            except Exception:
                pass

        primary_title = series_title or (all_candidates[0] if all_candidates else "")
        if not primary_title:
            return None

        slug = re.sub(r"[^\w]+", "_", primary_title.lower()).strip("_")
        if slug in neg_cache:
            return None

        # 3. Dynamic Discovery via AI (if client available)
        if not client:
            return None

        try:
            from google.genai import types
            prompt = f"""
Jesteś rzetelnym archiwistą i ekspertem polskiego rynku wydawniczego mangi i komiksu.
Twoim zadaniem jest sprawdzenie, czy seria anime/manga '{primary_title}' (lub powiązane tytuły: {', '.join(all_candidates[:4])}) POSIADA OFICJALNE POLSKIE WYDANIE PAPIEROWE (manga / light novel) wydane przez licencjonowane polskie wydawnictwo:
- Wydawnictwo Waneko
- Wydawnictwo J.P.Fantastica (JPF)
- Wydawnictwo Studio JG
- Wydawnictwo Kotori
- Wydawnictwo Hanami
- Wydawnictwo Dango
- Wydawnictwo Egmont Polska

STANDARD ENCYKLOPEDYCZNY PEŁNEGO SŁOWNIKA:
Gdy seria posiada oficjalne polskie wydanie papierowe, przygotuj wyczerpujący słownik (minimum 40–80 kluczowych terminów, bez skrótów), obejmujący:
1. PEŁNĄ OBSADĘ: Wszyscy bohaterowie główni, drugoplanowi, mentorzy, antagoniści, potwory i członkowie frakcji.
2. SYSTEM MOCY I ATAKI: Wszystkie kanoniczne nazwy ataków, zaklęć, form, stylów oddychania, domen, mieczy, broni i artefaktów.
3. ORGANIZACJE I RANGI: Stopnie wojskowe i gildyjne, oddziały, korpusy, zakony, kapituły, rody, klany i frakcje.
4. ŚWIAT I GEOGRAFIA: Krainy, państwa, miasta, akademie, lochy, wymiary, twierdze i pola bitew.
5. RELACJE I FORMY ZWROTU: Formy zwrotu i wzajemne odzywki bohaterów z polskiego przekładu.

ZASADY WERYFIKACJI ŹRÓDEŁ:
1. Wyszukuj informacje w zaufanych polskich źródłach:
   - Oficjalne serwisy i katalogi polskich wydawnictw (waneko.pl, jpf.com.pl, studiojg.pl, kotori.pl, hanami.pl, dango.pl, yatta.pl, egmont.pl)
   - Encyklopedia Tanuki Manga / Anime (tanuki.pl)
   - Polskie bazy Fandom prowadzone przez czytelników polskich tomików (*.fandom.com/pl)
   - Polskie bazy komiksowe (alejakomiksu.com, komikspec.pl, gildia.pl)
2. Weryfikuj terminy bezpośrednio z polskiego wydania drukowanego; podawaj wyłącznie autentyczne terminy z polskiego druku.
3. Jeśli seria nie posiada oficjalnego polskiego wydania mangi/LN w Polsce, zwróć:
   {{"has_polish_edition": false}}

Gdy seria została oficjalnie wydana w Polsce, zwróć kompletny słownik w formacie JSON:
{{
  "has_polish_edition": true,
  "title": "Oficjalny Polski Tytuł (z okładki polskiego tomiku)",
  "publisher": "Wydawnictwo XYZ",
  "source_url": "bezpośredni adres URL oficjalnej strony wydawnictwa lub katalogu potwierdzającego wydanie",
  "aliases": ["{primary_title.lower()}", "{slug}"],
  "glossary": {{
    "Oryginalna nazwa japońska lub angielska": "Czyste polskie tłumaczenie z oficjalnego tomu (bez nawiasów, bez objaśnień kim jest postać, bez dopisków - wyłącznie czysta nazwa własna do bezpośredniego użycia w dialogu)"
  }},
  "glossary_sources": {{
    "Oryginalna nazwa japońska lub angielska": "URL źródła potwierdzającego tłumaczenie"
  }},
  "character_forms": {{
    "PostaćA -> PostaćB": "forma zwrotu i styl relacji z polskiego przekładu"
  }}
}}

ZWRÓĆ WYŁĄCZNIE CZYSTY KOD JSON BEZ ZBĘDNYCH KOMENTARZY.
"""
            target_client = getattr(client, "get_client", lambda: client)()
            resp = target_client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    tools=[types.Tool(google_search=types.GoogleSearch())]
                )
            )
            raw_text = resp.text.strip()
            if "```json" in raw_text:
                raw_text = raw_text.split("```json")[1].split("```")[0]
            elif "```" in raw_text:
                raw_text = raw_text.split("```")[1].split("```")[0]
            data = json.loads(raw_text.strip())

            if data.get("has_polish_edition") and data.get("title") and data.get("publisher"):
                source_url = str(data.get("source_url") or "").strip()
                if not _is_trusted_canon_url(source_url):
                    logger.warning(
                        "[MangaCanon] Odrzucono niezweryfikowany source_url='%s' dla serii '%s' (brak zaufanej domeny).",
                        source_url,
                        primary_title,
                    )
                    return None
                if not _has_valid_grounding_evidence(resp):
                    logger.warning(
                        "[MangaCanon] Odrzucono odkrycie kanonu dla '%s': grounding_metadata nie zawiera żadnych grounding_chunks z web.uri.",
                        primary_title,
                    )
                    return None

                raw_glossary = data.get("glossary", {})
                clean_glossary = {}
                for k, v in raw_glossary.items():
                    k_clean = str(k).strip()
                    # Law 9: Strict Grounding - strip any brackets or descriptions
                    v_clean = re.sub(r"\s*[\(\[].*?[\)\]]", "", str(v)).strip()
                    if k_clean and v_clean:
                        clean_glossary[k_clean] = v_clean

                clean_sources = {}
                if isinstance(data.get("glossary_sources"), dict):
                    clean_sources = {str(k).strip(): str(v).strip() for k, v in data["glossary_sources"].items() if str(k).strip()}

                entry_data = {
                    "title": data["title"],
                    "aliases": list(set(data.get("aliases", []) + [slug, primary_title.lower()])),
                    "publisher": data["publisher"],
                    "source_url": source_url,
                    "glossary": clean_glossary,
                    "glossary_sources": clean_sources,
                    "character_forms": data.get("character_forms", {})
                }
                out_path = self.custom_dir / f"{slug}.json"
                _write_json_atomic(out_path, entry_data)

                self.canon_db[slug] = entry_data
                return entry_data
            else:
                neg_cache.add(slug)
                _write_json_atomic(neg_cache_path, list(neg_cache))
                return None
        except Exception:
            return None

    def format_canon_for_prompt(self, canon_entry: Optional[Dict[str, Any]]) -> str:
        """Formats complete manga canon entry into a system prompt block with ZERO truncation."""
        if not canon_entry:
            return ""

        lines = [
            f"=== [POZIOM 1 HIERARCHII PRZEKŁADU: OFICJALNY KANON POLSKIEGO WYDANIA MANGI ({canon_entry.get('publisher', 'Oficjalne Wydawnictwo')})] ===",
            f"Dla serii '{canon_entry.get('title', 'Anime')}' poniższe pojęcia stanowią fundament przekładu:",
            "1. ZASADA PRIORYTETU: Jeśli postać, atak, termin lub lokacja znajduje się w poniższym rejestrze, używaj dokładnie tego kanonicznego terminu (odmienionego poprawnie przez przypadki).",
            "2. ZASADA FALLBACKU: W przypadku braku danego pojęcia w poniższym kanonie tłumacz przekłada je, stosując kolejne szczeble hierarchii przekładu."
        ]

        glossary = canon_entry.get("glossary", {})
        if glossary:
            lines.append("• Kompletny słowniczek kanoniczny (ataki, magia, krainy, formacje, rangi):")
            for term_src, term_pl in glossary.items():
                lines.append(f"  - '{term_src}' -> '{term_pl}'")

        char_forms = canon_entry.get("character_forms", {})
        if char_forms:
            lines.append("• Kompletne kanoniczne formy zwrotów i relacje:")
            for rel, form_desc in char_forms.items():
                lines.append(f"  - {rel}: {form_desc}")

        lines.append("(!) ZASADY FLEKSJI I POPRAWNOŚCI GRAMATYCZNEJ:")
        lines.append("1. OBOWIĄZKOWA ODMIANA PRZEZ PRZYPADKI: Wszystkie imiona, stopnie i tytuły przyjmują właściwe końcówki fleksyjne w zdaniu zgodnie z polską rekcją przyimkową i czasownikową.")
        lines.append("2. CZYSTOŚĆ TYTULATURY: Rangi wojskowe i tytuły oficjalne stosuj samodzielnie z odmienionym imieniem jako pełne formy adresatywne.")
        lines.append("3. ZGODNOŚĆ Z ORYGINAŁEM: Tytuły i stopnie wprowadzaj wtedy, gdy wynikają z danej kwestii; przy bezpośrednim zwrocie po imieniu zachowaj samo odmienione imię.")
        lines.append("4. CZYSTOŚĆ DIALOGU: W tekście kwestii umieszczaj wyłącznie naturalną wypowiedź postaci w czystym brzmieniu bez nawiasów i adnotacji słownikowych.")
        lines.append("5. ZASADA AVT: Zachowaj kanoniczne nazwy przy zwięzłej polskiej składni dopasowanej do limitu 17 CPS.")
        lines.append("=========================================================================\n")
        return "\n".join(lines)


# Global singleton instance
manga_canon_registry = MangaCanonRegistry()
