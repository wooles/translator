"""
Translation Memory (TM) & Subtitle Corpus Analysis Module.
Automatically pairs English and Polish episode files, indexes authentic
human-translated dialogue pairs, and provides real-time few-shot translation hints.
"""

import os
import re
import json
import sqlite3
import contextlib
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import pysubs2

MEMORY_DB_PATH = Path(__file__).parent / "translation_memory.db"
MEMORY_JSON_PATH = Path(__file__).parent / "translation_memory.json"

def clean_text_for_memory(text: str) -> str:
    """
    Cleans text from ASS tags, vector drawings, and normalizes whitespace.
    """
    if not text or text.startswith("m ") or "{\\p1}" in text:
        return ""
    # Remove {...} tags
    cleaned = re.sub(r"\{[^}]*\}?", "", text)
    cleaned = re.sub(r"\\(?:[a-zA-Z0-9&]+|\([^)]*\)?)?", "", cleaned)
    cleaned = cleaned.replace("\\N", " ").replace("\\n", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned.startswith("m ") or len(cleaned) < 2:
        return ""
    return cleaned

def tokenize(text: str) -> List[str]:
    """
    Splits text into normalized word tokens for fast index lookups.
    """
    return [w.lower() for w in re.findall(r"\b\w{3,}\b", text.lower())]

class TranslationMemory:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = str(db_path or MEMORY_DB_PATH)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        """Opens SQLite connection with busy timeout and WAL journal mode for safe concurrent access."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        return conn

    def _init_db(self):
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute("""
                CREATE TABLE IF NOT EXISTS translation_pairs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    en_text TEXT NOT NULL,
                    pl_text TEXT NOT NULL,
                    en_clean TEXT NOT NULL,
                    anime_title TEXT,
                    word_count INTEGER,
                    quality_tier INTEGER NOT NULL DEFAULT 2
                )
            """)
            with conn:
                cols = {row[1] for row in conn.execute("PRAGMA table_info(translation_pairs)").fetchall()}
                if "quality_tier" not in cols:
                    conn.execute("ALTER TABLE translation_pairs ADD COLUMN quality_tier INTEGER NOT NULL DEFAULT 2")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_en_clean ON translation_pairs(en_clean)")
                try:
                    conn.execute("""
                        CREATE VIRTUAL TABLE IF NOT EXISTS translation_pairs_fts USING fts5(
                            en_clean, pl_text, anime_title, en_text, tokenize='unicode61'
                        )
                    """)
                    cur = conn.cursor()
                    cur.execute("SELECT count(*) FROM translation_pairs_fts")
                    cnt_fts = cur.fetchone()[0]
                    cur.execute("SELECT count(*) FROM translation_pairs")
                    cnt_main = cur.fetchone()[0]
                    if cnt_fts < cnt_main:
                        cur.execute("DELETE FROM translation_pairs_fts")
                        cur.execute("INSERT INTO translation_pairs_fts(en_clean, pl_text, anime_title, en_text) SELECT en_clean, pl_text, anime_title, en_text FROM translation_pairs")
                        conn.commit()
                except Exception:
                    pass

    def index_database_directory(self, base_dir: Path) -> int:
        """
        Scans given directory, pairs .en.ass/.en.srt with .ass/.srt files
        using fast binary search (O(N log M)) and stores dialogue pairs in SQLite.
        """
        import bisect
        from tqdm import tqdm

        if not base_dir.exists():
            return 0

        # Scan for English subtitle files
        en_files = sorted(
            list(base_dir.glob("*.en.ass")) +
            list(base_dir.glob("*.en.srt")) +
            list(base_dir.glob("*.ang.ass")) +
            list(base_dir.glob("*.ang.srt")) +
            list(base_dir.glob("*.ang"))
        )

        pairs_to_insert = []
        seen_pairs = set()

        print(f"[Translation Memory] Indexing database: {len(en_files)} files...")

        for en_path in tqdm(en_files, desc="Indexing dialogue pairs", unit="file"):
            # Determine matching Polish subtitle filename
            pl_name = en_path.name
            for suffix in [".en.ass", ".ang.ass", ".en.srt", ".ang.srt", ".ang"]:
                if pl_name.endswith(suffix):
                    pl_name = pl_name[:-len(suffix)] + (".ass" if "ass" in suffix or suffix == ".ang" else ".srt")
                    break

            pl_path = en_path.parent / pl_name
            if not pl_path.exists():
                # Fallback to plain .ass / .srt
                base_stem = en_path.stem.split(".")[0]
                pl_path_ass = en_path.parent / f"{base_stem}.ass"
                pl_path_srt = en_path.parent / f"{base_stem}.srt"
                pl_path = pl_path_ass if pl_path_ass.exists() else pl_path_srt

            if not pl_path.exists():
                continue

            try:
                subs_en = pysubs2.load(str(en_path), encoding="utf-8")
            except Exception:
                try:
                    subs_en = pysubs2.load(str(en_path), encoding="latin2")
                except Exception:
                    continue

            try:
                subs_pl = pysubs2.load(str(pl_path), encoding="utf-8")
            except Exception:
                try:
                    subs_pl = pysubs2.load(str(pl_path), encoding="latin2")
                except Exception:
                    continue

            # Prepare sorted Polish events list for fast binary search
            pl_events = []
            for ev in subs_pl.events:
                if ev.is_comment:
                    continue
                c_pl = clean_text_for_memory(ev.text)
                if c_pl:
                    pl_events.append((ev.start, c_pl))
            pl_events.sort(key=lambda x: x[0])
            pl_starts = [x[0] for x in pl_events]

            if not pl_events:
                continue

            from metadata import clean_anime_filename
            anime_name = clean_anime_filename(en_path)

            for ev_en in subs_en.events:
                if ev_en.is_comment:
                    continue
                clean_en = clean_text_for_memory(ev_en.text)
                if not clean_en or len(clean_en) < 3 or len(clean_en) > 250:
                    continue

                # Binary search in [-300ms, +300ms] time window
                left = bisect.bisect_left(pl_starts, ev_en.start - 300)
                right = bisect.bisect_right(pl_starts, ev_en.start + 300)

                for k in range(left, right):
                    clean_pl = pl_events[k][1]
                    if len(clean_pl) > 2 and clean_pl.lower() != clean_en.lower():
                        pair_key = (clean_en.lower(), clean_pl.lower())
                        if pair_key not in seen_pairs:
                            seen_pairs.add(pair_key)
                            pairs_to_insert.append((
                                clean_en,
                                clean_pl,
                                clean_en.lower(),
                                anime_name,
                                len(clean_en.split())
                            ))
                        break

        # Save to SQLite database
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute("DELETE FROM translation_pairs")
                conn.executemany(
                    "INSERT INTO translation_pairs (en_text, pl_text, en_clean, anime_title, word_count) VALUES (?, ?, ?, ?, ?)",
                    pairs_to_insert
                )
                try:
                    conn.execute("DELETE FROM translation_pairs_fts")
                    conn.executemany(
                        "INSERT INTO translation_pairs_fts (en_clean, pl_text, anime_title, en_text) VALUES (?, ?, ?, ?)",
                        [(p[2], p[1], p[3], p[0]) for p in pairs_to_insert]
                    )
                except Exception:
                    pass

        print(f"[Translation Memory] Successfully indexed {len(pairs_to_insert)} authentic dialogue pairs!")
        return len(pairs_to_insert)

    @staticmethod
    def _has_uncleaned_markup(text: str) -> bool:
        """Reject raw ASS override blocks ({...}) or uncleaned HTML markup (<i>, <b>)."""
        if not text:
            return False
        return bool(re.search(r"\{[^\}]*\}|</?[ib](?:\s+[^>]*)?>", text, re.IGNORECASE))

    @staticmethod
    def _tier_boost(quality_tier: int) -> int:
        if quality_tier == 1:
            return 30
        if quality_tier == 2:
            return 15
        return 0

    def ingest_episode_pairs(
        self,
        pairs: List[Dict[str, Any]],
        series_title: str,
        quality_tier: int = 3
    ) -> int:
        """
        Standard 12.0.0 (G-1): Idempotent ingestion of verified dialogue pairs with quality_tier precedence.
        Tier hierarchy: 1 = human manual correction, 2 = curated/legacy fansub, 3 = AI episode output.
        Higher-authority tiers (lower number) are never overwritten by lower-authority tiers.
        """
        if not pairs:
            return 0

        default_tier = max(1, min(3, int(quality_tier)))
        anime_name = (series_title or "").strip()
        anime_key = anime_name.lower()

        filtered: Dict[str, tuple] = {}
        for item in pairs:
            if not isinstance(item, dict):
                continue
            if (
                item.get("is_sign")
                or item.get("is_song")
                or item.get("is_staff")
                or item.get("has_critical_qg_error")
            ):
                continue

            en_raw = str(item.get("en") or item.get("en_text") or "").strip()
            pl_raw = str(item.get("pl") or item.get("pl_text") or "").strip()
            if not en_raw or not pl_raw:
                continue
            if self._has_uncleaned_markup(en_raw) or self._has_uncleaned_markup(pl_raw):
                continue

            clean_en = clean_text_for_memory(en_raw)
            clean_pl = clean_text_for_memory(pl_raw)
            if not clean_en or not clean_pl:
                continue
            if len(clean_en) < 3 or len(clean_en) > 250 or len(clean_pl) < 3 or len(clean_pl) > 300:
                continue
            if clean_en.lower() == clean_pl.lower():
                continue
            if len(clean_en.split()) < 3 or len(clean_pl.split()) < 3:
                continue

            item_tier = max(1, min(3, int(item.get("quality_tier", item.get("tier", default_tier)))))
            en_clean = clean_en.lower()
            prev = filtered.get(en_clean)
            if prev is None or item_tier <= prev[3]:
                filtered[en_clean] = (clean_en, clean_pl, len(clean_en.split()), item_tier)

        if not filtered:
            return 0

        self._init_db()
        applied = 0
        with contextlib.closing(self._connect()) as conn:
            with conn:
                cur = conn.cursor()
                for en_clean, (clean_en, clean_pl, word_cnt, item_tier) in filtered.items():
                    cur.execute(
                        "SELECT id, pl_text, coalesce(quality_tier, 2) FROM translation_pairs "
                        "WHERE en_clean = ? AND lower(coalesce(anime_title, '')) = ? "
                        "ORDER BY coalesce(quality_tier, 2) ASC LIMIT 1",
                        (en_clean, anime_key),
                    )
                    existing = cur.fetchone()
                    if existing is None:
                        cur.execute(
                            "INSERT INTO translation_pairs (en_text, pl_text, en_clean, anime_title, word_count, quality_tier) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (clean_en, clean_pl, en_clean, anime_name, word_cnt, item_tier),
                        )
                        try:
                            cur.execute(
                                "INSERT INTO translation_pairs_fts (en_clean, pl_text, anime_title, en_text) VALUES (?, ?, ?, ?)",
                                (en_clean, clean_pl, anime_name, clean_en),
                            )
                        except Exception:
                            pass
                        applied += 1
                        continue

                    ex_id, ex_pl, ex_tier = existing[0], existing[1] or "", int(existing[2] if existing[2] is not None else 2)
                    if item_tier > ex_tier:
                        # Never overwrite higher-authority entry (e.g., tier=3 cannot replace tier=1 or tier=2)
                        continue
                    if item_tier == ex_tier and (item_tier != 1 or ex_pl.strip() == clean_pl.strip()):
                        continue

                    cur.execute(
                        "UPDATE translation_pairs SET en_text = ?, pl_text = ?, anime_title = ?, word_count = ?, quality_tier = ? WHERE id = ?",
                        (clean_en, clean_pl, anime_name, word_cnt, item_tier, ex_id),
                    )
                    try:
                        cur.execute(
                            "DELETE FROM translation_pairs_fts WHERE en_clean = ? AND lower(coalesce(anime_title, '')) = ?",
                            (en_clean, anime_key),
                        )
                        cur.execute(
                            "INSERT INTO translation_pairs_fts (en_clean, pl_text, anime_title, en_text) VALUES (?, ?, ?, ?)",
                            (en_clean, clean_pl, anime_name, clean_en),
                        )
                    except Exception:
                        pass
                    applied += 1
                conn.commit()
        return applied

    def find_relevant_examples(
        self,
        query_texts: List[str],
        max_examples: int = 5,
        series_title: Optional[str] = None,
        require_same_series: bool = False
    ) -> List[Dict[str, str]]:
        """
        Searches database for the most relevant authentic translation examples
        using SQLite FTS5 (BM25 ranking), exact phrase matching, and quality_tier weighting.
        Optionally restricts or boosts examples from the same series (Domain-Locked TM).
        """
        if not os.path.exists(self.db_path):
            return []

        candidates: Dict[str, Dict[str, Any]] = {}
        target_series_norm = series_title.strip().lower() if series_title else ""

        def _lookup_tier(cursor, en_val: str, pl_val: str, anime_val: str) -> int:
            cursor.execute(
                "SELECT coalesce(quality_tier, 2) FROM translation_pairs "
                "WHERE en_text = ? AND pl_text = ? AND lower(coalesce(anime_title, '')) = ? "
                "ORDER BY coalesce(quality_tier, 2) ASC LIMIT 1",
                (en_val, pl_val, anime_val.lower()),
            )
            r = cursor.fetchone()
            return int(r[0]) if r and r[0] is not None else 2

        with contextlib.closing(self._connect()) as conn:
            cursor = conn.cursor()

            for q in query_texts:
                clean_q = clean_text_for_memory(q).lower()
                if len(clean_q) < 3:
                    continue

                # 1. Exact phrase match (Priority 100 + tier boost)
                cursor.execute(
                    "SELECT en_text, pl_text, anime_title, coalesce(quality_tier, 2) "
                    "FROM translation_pairs WHERE en_clean = ? "
                    "ORDER BY coalesce(quality_tier, 2) ASC LIMIT 8",
                    (clean_q,)
                )
                for row in cursor.fetchall():
                    anime_name = (row[2] or "").strip()
                    anime_lower = anime_name.lower()
                    is_same_series = bool(target_series_norm and (target_series_norm in anime_lower or anime_lower in target_series_norm))
                    if require_same_series and target_series_norm and not is_same_series:
                        continue
                    tier = int(row[3] if row[3] is not None else 2)
                    score = 100 + (50 if is_same_series else 0) + self._tier_boost(tier)
                    key = f"{row[0]}||{anime_lower}"
                    if key not in candidates or candidates[key]["score"] < score:
                        candidates[key] = {"en": row[0], "pl": row[1], "anime": anime_name, "quality_tier": tier, "score": score}

                # 2. SQLite FTS5 BM25 Match (High-Speed Full-Text Search)
                try:
                    sanitized_tokens = re.findall(r"\w+", clean_q)
                    if sanitized_tokens:
                        # 2a. Phrase match via FTS5
                        phrase_q = '"' + " ".join(sanitized_tokens[:8]) + '"'
                        cursor.execute(
                            "SELECT coalesce(en_text, en_clean), pl_text, anime_title, bm25(translation_pairs_fts) FROM translation_pairs_fts WHERE translation_pairs_fts MATCH ? ORDER BY bm25(translation_pairs_fts) LIMIT 8",
                            (phrase_q,)
                        )
                        for row in cursor.fetchall():
                            anime_name = (row[2] or "").strip()
                            anime_lower = anime_name.lower()
                            is_same_series = bool(target_series_norm and (target_series_norm in anime_lower or anime_lower in target_series_norm))
                            if require_same_series and target_series_norm and not is_same_series:
                                continue
                            tier = _lookup_tier(cursor, row[0], row[1], anime_name)
                            score = 85 + (50 if is_same_series else 0) + self._tier_boost(tier)
                            key = f"{row[0]}||{anime_lower}"
                            if key not in candidates or candidates[key]["score"] < score:
                                candidates[key] = {"en": row[0], "pl": row[1], "anime": anime_name, "quality_tier": tier, "score": score}

                        # 2b. Multi-term AND match on key words (len >= 4)
                        key_tokens = [t for t in sanitized_tokens if len(t) >= 4]
                        if len(key_tokens) >= 2:
                            and_q = " AND ".join(key_tokens[:4])
                            cursor.execute(
                                "SELECT coalesce(en_text, en_clean), pl_text, anime_title, bm25(translation_pairs_fts) FROM translation_pairs_fts WHERE translation_pairs_fts MATCH ? ORDER BY bm25(translation_pairs_fts) LIMIT 8",
                                (and_q,)
                            )
                            for row in cursor.fetchall():
                                anime_name = (row[2] or "").strip()
                                anime_lower = anime_name.lower()
                                is_same_series = bool(target_series_norm and (target_series_norm in anime_lower or anime_lower in target_series_norm))
                                if require_same_series and target_series_norm and not is_same_series:
                                    continue
                                tier = _lookup_tier(cursor, row[0], row[1], anime_name)
                                score = 70 + (50 if is_same_series else 0) + self._tier_boost(tier)
                                key = f"{row[0]}||{anime_lower}"
                                if key not in candidates or candidates[key]["score"] < score:
                                    candidates[key] = {"en": row[0], "pl": row[1], "anime": anime_name, "quality_tier": tier, "score": score}
                except Exception:
                    # Fallback to sub-phrase LIKE matching if FTS fails
                    words = tokenize(clean_q)
                    if len(words) >= 2:
                        bigram_query = f"%{words[0]} {words[1]}%"
                        cursor.execute(
                            "SELECT en_text, pl_text, anime_title, coalesce(quality_tier, 2) "
                            "FROM translation_pairs WHERE en_clean LIKE ? AND word_count <= 14 "
                            "ORDER BY coalesce(quality_tier, 2) ASC LIMIT 8",
                            (bigram_query,)
                        )
                        for row in cursor.fetchall():
                            anime_name = (row[2] or "").strip()
                            anime_lower = anime_name.lower()
                            is_same_series = bool(target_series_norm and (target_series_norm in anime_lower or anime_lower in target_series_norm))
                            if require_same_series and target_series_norm and not is_same_series:
                                continue
                            tier = int(row[3] if row[3] is not None else 2)
                            score = 60 + (50 if is_same_series else 0) + self._tier_boost(tier)
                            key = f"{row[0]}||{anime_lower}"
                            if key not in candidates or candidates[key]["score"] < score:
                                candidates[key] = {"en": row[0], "pl": row[1], "anime": anime_name, "quality_tier": tier, "score": score}

        # Sort by relevance score
        sorted_results = sorted(candidates.values(), key=lambda x: x["score"], reverse=True)
        return sorted_results[:max_examples]

def format_translation_memory_for_prompt(examples: List[Dict[str, Any]]) -> str:
    """
    Formats extracted examples into a clean section for LLM prompt injection.
    Highlights 1:1 quotes (Flashback Alignment) to maintain series consistency.
    """
    if not examples:
        return ""

    lines = []
    lines.append("--- SPRAWDZONE PRZYKŁADY Z BAZY ANIME (PAMIĘĆ TŁUMACZENIOWA) ---")
    lines.append("Wzoruj się na poniższych autentycznych, naturalnych tłumaczeniach ludzkich:")
    for ex in examples:
        anime_tag = f"[{ex['anime']}] " if ex.get("anime") else ""
        if ex.get("score", 0) >= 100:
            lines.append(f" • {anime_tag}[DOKŁADNY CYTAT 1:1] EN: \"{ex['en']}\" -> PL: \"{ex['pl']}\" (Zachowaj to tłumaczenie dla spójności serii!)")
        else:
            lines.append(f" • {anime_tag}EN: \"{ex['en']}\" -> PL: \"{ex['pl']}\"")
    lines.append("-----------------------------------------------------------------\n")
    return "\n".join(lines)
