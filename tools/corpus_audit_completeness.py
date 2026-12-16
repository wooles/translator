# -*- coding: utf-8 -*-
"""
Offline Code & Corpus Completeness Auditor (Phase A1: A1-1 -> A1-5, 0.00 PLN, Z1-pure).

Read-only static AST inventory + single-pass corpus coverage verification tool:
- A1-1: AST inventory of all static string collections (frozenset/set/list/tuple, >= 4 str literals)
        across production Python modules + tools/audit_e1_gate.py, tagged with scope and lock status.
- A1-2: Deterministic domain classifier (CLASS_A_OPEN_LINGUISTIC, CLASS_B_CLOSED_TECHNICAL,
        CLASS_C_SEMI_OPEN_PRAGMATIC) and cross-module divergence detector (Jaccard >= 0.15 or
        >= 5 shared tokens of len >= 3).
- A1-3 & A1-4: Single-pass syntactic/distributional probes over Polish dialogue lines from
        corpus_index.jsonl (+ extracted/extract_state.jsonl):
        1. after_inst_prep_lem (instrumental prepositions + *-łem)
        2. after_loc_acc_prep_cie (locative/accusative prepositions + *-cie)
        3. after_prep_ala_al (prepositions + *-ała / *-ał)
        4. after_na_word (dual metrics: inside TOPONYMIC_INSTITUTION_HEAD_NOUNS & corpus masc inanimate)
        5. sentence_start_cap (Title-Case sentence starts with >= 20x mid-sentence lowercase freq)
        6. isolated_1word_utterances (single-word dialogue lines vs _CLUTTER_WORDS)
        7. actor_tags_slash_and_paren (Name column '/' and '(...)' qualifiers vs _ACTOR_MODE_TOKENS)
- A1-5: Writes completeness_findings.json and raport_kompletnosci_lat.md with Phase B1
        recommendations (REPLACE_WITH_RULE, UNIFY_SSOT, EXPAND_FROM_CORPUS).
"""

from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
import warnings

try:
    from pysubs2.exceptions import SubtitleAttributeWarning  # type: ignore
except Exception:  # pragma: no cover
    SubtitleAttributeWarning = Warning

_THIS_DIR = Path(__file__).resolve().parent
_DEFAULT_REPO_ROOT = _THIS_DIR.parent
for _p in (str(_DEFAULT_REPO_ROOT), str(_THIS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from avt_formatter import is_ass_vector_drawing
from corpus_index import load_subtitles_with_fallback
from style_matrix import StyleMatrixReport

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


CLASS_A_OPEN_LINGUISTIC = "CLASS_A_OPEN_LINGUISTIC"
CLASS_B_CLOSED_TECHNICAL = "CLASS_B_CLOSED_TECHNICAL"
CLASS_C_SEMI_OPEN_PRAGMATIC = "CLASS_C_SEMI_OPEN_PRAGMATIC"

LOCK_Z16 = "Z16_LOCKED"
LOCK_DEF02 = "DEF02_LOCKED"
LOCK_EDITABLE = "EDITABLE"

# Exact mirror of $Z16CoreFiles and $Def02File in tools/check_z16_lock.ps1
Z16_CORE_FILES: frozenset[str] = frozenset({
    "avt_linter.py",
    "verifier.py",
    "client_factory.py",
    "rules.py",
    "test_system.py",
    "verify_purity.py",
    "pricing_guard.py",
    "main.py",
    "context_cache.py",
    "series_memory/.onomastic_lexicon.json",
})
DEF02_LOCKED_FILES: frozenset[str] = frozenset({"scene_discourse.py"})

_SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "tests",
    "Artefakty",
    "artefakty",
    "temp",
    "tmp",
    "backups",
    "backup",
    "archives",
    "audits_archive",
    "node_modules",
    "build",
    "dist",
    "cache",
    ".pytest_cache",
    ".mypy_cache",
})

# Preposition & grammatical sets for syntactic corpus probes (pure Polish grammar, Z1-pure)
_INST_PREPS: frozenset[str] = frozenset({
    "z", "ze", "przed", "przede", "pod", "pode", "nad", "nade",
    "za", "między", "pomiędzy", "poza",
})
_LOC_ACC_PREPS: frozenset[str] = frozenset({
    "w", "we", "na", "o", "po", "przy", "bez", "beze",
    "do", "od", "ode", "za", "przez",
})
_ALA_AL_PREPS: frozenset[str] = frozenset({
    "do", "od", "ode", "z", "ze", "bez", "beze", "dla",
    "na", "w", "we", "po", "przy", "za", "pod", "pode",
    "nad", "nade", "przed", "przede", "przez",
})
# Consonant-final closed non-noun words (pronouns, adverbs, particles, numerals) after 'na'
_NA_CLOSED_NON_NOUN_WORDS: frozenset[str] = frozenset({
    "nim", "tym", "kim", "czym", "nich", "nas", "was", "jej", "sam", "ten",
    "tam", "tak", "nie", "też", "już", "jak", "gdy", "czy", "bądź", "raz",
    "dwa", "pięć", "sześć", "siedem", "osiem", "dziewięć", "dziesięć", "tysiąc",
    "dość", "wprost", "znów", "wciąż", "natychmiast", "wcześniej", "później",
    "najpierw", "odtąd", "dotąd", "stąd", "dokąd", "skąd", "dzisiaj", "wczoraj",
    "zbyt", "nic", "nikt", "ktoś", "coś", "gdzieś", "kiedyś", "nawet", "jednak",
    "przecież", "własny", "własnym", "jednym", "tymczasem", "pewien", "każdy",
    "obok", "wobec", "podczas", "zamiast", "prócz", "oprócz", "ponad", "wśród",
    "razem", "często", "rzadko", "szybko", "mocno", "coraz", "trochę", "bardzo",
})
_MASC_INANIMATE_CONSONANT_RE = re.compile(r"[bcćdfghjklłmnńprsśtwzźż]$")

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_WORD_RE = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+(?:[-’'][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+)?")
_SENT_END_RE = re.compile(r"[.!?…]")
_DIALOGUE_DASH_LINE_RE = re.compile(r"\n\s*[-–—]")
_ACTOR_PAREN_RE = re.compile(r"\(([^)]+)\)")

# Domain classification tokens (Class B, Class A, Class C)
_CLASS_B_NAME_MARKERS: Tuple[str, ...] = (
    "VALID_CMDS",
    "_BRIEF_DECL_CASE_ORDER",
    "TIER_",
    "ENCODING",
    "EXTENSION",
    "VIDEO_EXT",
    "SUB_EXT",
    "NO_BREAK_AFTER",
    "CLITIC",
    "PREPS",
    "PREPOSITION",
    "ACTOR_MODE",
    "NON_SPEAKER_TOP_ACTORS",
    "TECHNICAL_",
    "_TECH_",
    "NON_DIALOGUE_ACTORS",
    "GENERIC_TV",
    "GENERIC_CONTINUITY",
    "GENERIC_TELEMETRY",
    "UNKNOWN_SPK",
    "DIAG_FIELDS",
    "SKIP_STYLES",
    "SIGN_STYLES",
    "SONG_SYMS",
    "VOWELS",
    "CONSONANTS",
    "CONSONANT_CLUSTERS",
    "OPEN_E_MORAS",
    "FLEX_ENDINGS",
    "OBLIQUE_SUFFIXES",
    "CONSONANT_SUFFIXES",
    "NUMERAL_PREFIXES",
    "3RD_PERSON_PRONS",
    "BRIDGE_WORDS",
    "PROPER_CONNECTORS",
    "PRONOUN",
    "ASS_TAG",
    "FALLBACK_CMD",
    "FILE_EXT",
    "SKIP_DIR",
)
_CLASS_A_BOUNDED_MORPH_RE = re.compile(
    r"(?:^|_)(?:LEM|CIE|LAM|ALA|AL)(?:$|_)"
)
_CLASS_A_NAME_MARKERS: Tuple[str, ...] = (
    "NON_VERBS_ON_",
    "NON_VERB_",
    "PL_NON_VERB_",
    "EXCLUDED_NOUNS_CIE",
    "FEMININE_ON_LAM",
    "_NA_ACCUSATIVE",
    "TOPONYM",
    "INSTITUTION",
    "REALM_",
    "CHREMATONYM",
    "POLISH_COMMON_NOUN",
    "NON_PERSONAL_PLURAL",
    "SENTENCE_START",
    "HOMOGRAPH",
    "HOMONYM",
    "NON_ADJECTIVAL",
    "INHERENT_",
    "ROLE_KEYWORD",
    "ROLE_TOKEN",
    "ROLE_NOUN",
    "MATRON_ROLE",
    "MARTIAL_ROLE",
    "POISONED_",
    "ETHNONYM",
    "COLLECTIVE",
    "LEXICAL_",
    "HEAD_NOUN",
    "HEAD_STEM",
    "GROUP_PHRASES",
    "NON_NAME_WORDS",
    "NON_NAME_ACTORS",
    "NON_CHAR_LABELS",
    "ADVERB",
    "ADJECTIVE",
    "ADJ_ROOTS",
    "ADJ_ENDINGS",
    "OBLIQUE_OR_ADJ",
    "INSTRUMENTAL",
    "LOCATIVE",
    "PHONOTACTIC",
    "CORRUPT_INDICATORS",
    "FEMALE_KEYWORDS",
    "MALE_KEYWORDS",
    "DESCRIPTOR_STEM_GROUPS",
    "CATEGORY_STEM_GROUPS",
    "GENERIC_CATEGORY_TAGS",
)
_CLASS_C_NAME_MARKERS: Tuple[str, ...] = (
    "VOCATIVE",
    "TITLE",
    "HONORIFIC",
    "ROYAL_STYLE",
    "HIGH_STATUS",
    "KINSHIP",
    "KIN_HEADS",
    "RELATIONS",
    "_RELS",
    "PARENT_KEYWORDS",
    "CHILD_KEYWORDS",
    "FATHER_MARKERS",
    "MOTHER_MARKERS",
    "BROTHER_MARKERS",
    "SISTER_MARKERS",
    "GRANDFATHER",
    "GRANDMOTHER",
    "UNCLE_MARKERS",
    "AUNT_MARKERS",
    "CLUTTER",
    "INTERJECTION",
    "AIZUCHI",
    "KAKEGOE",
    "SENTENCE_PARTICLES",
    "1ST_PERSON",
    "2ND_PERSON",
    "IMPERATIVES",
    "KEIGO",
    "KUDAKETA",
    "DEICTIC",
    "STOPWORD",
    "STOP_TOKENS",
    "STOP_TOKS",
    "EN_STOP",
    "FUNCTION_WORDS",
    "AGE_VARIANT",
    "AGE_STATE",
    "AGE_PREFIXES",
    "AGE_PFX",
    "CONVERSATIONAL_TOKENS",
    "HISTORICAL_KEYWORDS",
    "LOANWORDS",
    "DESIDERATIVE",
    "POLITE_",
    "DIALECT",
    "ARCHAIC",
    "CULTURE",
    "SEIYU",
    "TOPONYM_BLOCKLIST",
    "BENEFACTIVE",
    "AFFIRMATIVE",
    "HOSTILE_",
    "JUNIOR_",
    "YOUNG_BOY",
    "YOUNG_GIRL",
    "AGE_GENDER",
)

_COMMON_PREPS_AND_CLOSED: frozenset[str] = frozenset({
    "w", "we", "z", "ze", "do", "od", "ode", "na", "o", "po", "przy",
    "za", "pod", "pode", "nad", "nade", "przed", "przede", "bez", "dla",
    "ku", "przeciw", "przeciwko", "wobec", "między", "pomiędzy", "poza",
    "u", "koło", "obok", "wśród", "pośród", "mimo", "według", "i", "a",
    "lub", "albo", "czy", "że", "bo", "by", "gdy", "jak", "lecz", "ale",
})
_ASS_CODE_TOKENS: frozenset[str] = frozenset({
    "an", "pos", "move", "fad", "fade", "clip", "iclip", "org", "frz",
    "frx", "fry", "fax", "fay", "fscx", "fscy", "fs", "fn", "fe", "bord",
    "shad", "blur", "be", "alpha", "1a", "2a", "3a", "4a", "c", "1c", "2c",
    "3c", "4c", "i", "b", "u", "s", "r", "t", "k", "kf", "ko", "kt", "q",
    "p", "p0", "p1", "pbo", "m", "d", "w", "n", "ms", "v", "c_pl",
})
_POLISH_MORPH_SUFFIX_RE = re.compile(r"(?:łem|łam|cie|ała|ał|ego|emu|ych|ich|ość|ami|ach)$")


def _normalize_rel_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def get_lock_status(rel_posix_path: str) -> str:
    """Returns Z16_LOCKED, DEF02_LOCKED, or EDITABLE for a repository-relative path."""
    norm = rel_posix_path.replace("\\", "/").lstrip("./")
    if norm in Z16_CORE_FILES:
        return LOCK_Z16
    if norm in DEF02_LOCKED_FILES:
        return LOCK_DEF02
    return LOCK_EDITABLE


def iter_production_python_files(repo_root: Path) -> List[Path]:
    """
    Collects all production Python files under repo_root + tools/audit_e1_gate.py,
    excluding tests/, Artefakty/, verify_*.py, test_system.py, test_*.py, and tools/corpus_*.py.
    """
    root = repo_root.resolve()
    out: List[Path] = []
    if not root.exists():
        return out
    for path in sorted(root.rglob("*.py")):
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        parts = rel.parts
        if any(part.startswith(".") or part in _SKIP_DIRS for part in parts[:-1]):
            continue
        rel_posix = rel.as_posix()
        fname = path.name
        if parts[0] == "tools":
            if rel_posix != "tools/audit_e1_gate.py":
                continue
        if fname == "test_system.py" or fname.startswith("verify_") or fname.startswith("test_"):
            continue
        out.append(path)
    return out


def _extract_preceding_comment(source_lines: List[str], lineno: int) -> str:
    """Extracts 1-2 comment lines immediately preceding `lineno`, or inline trailing comment."""
    comments: List[str] = []
    idx = lineno - 2  # 0-based line right before lineno
    while idx >= 0 and len(comments) < 2:
        stripped = source_lines[idx].strip()
        if not stripped.startswith("#"):
            break
        text = stripped.lstrip("#").strip()
        # Skip pure separator bars like "# ---"
        if text and not set(text) <= set("-=_*~#"):
            comments.insert(0, text)
        idx -= 1
    if not comments and 1 <= lineno <= len(source_lines):
        line_str = source_lines[lineno - 1]
        if "#" in line_str:
            pos = line_str.rfind("#")
            # Ensure '#' is outside obvious string quotes on same line (simple check)
            after = line_str[pos + 1 :].strip()
            before = line_str[:pos]
            if after and (before.count('"') % 2 == 0) and (before.count("'") % 2 == 0):
                comments.append(after)
    joined = " | ".join(comments).strip()
    if len(joined) > 220:
        return joined[:217] + "..."
    return joined


def _container_kind(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.List):
        return "list"
    if isinstance(node, ast.Tuple):
        return "tuple"
    if isinstance(node, ast.Set):
        return "set"
    return None


def _extract_expr_string_collection(
    node: Optional[ast.AST],
) -> Optional[Tuple[str, List[str], Set[int]]]:
    """
    Extracts `(kind, raw_strings, consumed_node_ids)` if `node` represents a static
    frozenset / set / list / tuple (including `|` / `+` compositions) containing
    at least 4 `str` constant literals.
    """
    if node is None:
        return None
    consumed: Set[int] = set()

    def _walk_expr(expr: ast.AST) -> Tuple[Optional[str], List[str]]:
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
            fn_name = expr.func.id
            if fn_name in ("frozenset", "set", "list", "tuple") and len(expr.args) == 1 and not expr.keywords:
                consumed.add(id(expr))
                inner_kind, inner_strs = _walk_expr(expr.args[0])
                if inner_strs:
                    return fn_name, inner_strs
                return None, []
        ck = _container_kind(expr)
        if ck is not None:
            strs = [
                elt.value
                for elt in expr.elts  # type: ignore[attr-defined]
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
            if strs:
                consumed.add(id(expr))
            return ck, strs
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.BitOr, ast.Add)):
            lk, l_strs = _walk_expr(expr.left)
            rk, r_strs = _walk_expr(expr.right)
            combined = l_strs + r_strs
            if combined:
                consumed.add(id(expr))
                chosen_kind = lk or rk or ("set" if isinstance(expr.op, ast.BitOr) else "list")
                return chosen_kind, combined
            return None, []
        return None, []

    kind, raw_strs = _walk_expr(node)
    if kind and len(raw_strs) >= 4:
        return kind, raw_strs, consumed
    return None


def _assignment_target_name(stmt: ast.AST) -> str:
    target = None
    if isinstance(stmt, ast.Assign) and stmt.targets:
        target = stmt.targets[0]
    elif isinstance(stmt, ast.AnnAssign):
        target = stmt.target
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        base = getattr(target.value, "id", "obj")
        return f"{base}.{target.attr}"
    if isinstance(target, (ast.Tuple, ast.List)) and target.elts:
        return getattr(target.elts[0], "id", f"unpack_L{stmt.lineno}")
    return f"assign_L{stmt.lineno}"


def _collect_ast_from_file(path: Path, rel_posix: str) -> List[Dict[str, Any]]:
    """Parses a single Python file and extracts all static >=4-str collections across scopes."""
    source = path.read_text(encoding="utf-8", errors="replace")
    source_lines = source.splitlines()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source, filename=rel_posix)
    except SyntaxError:
        return []

    lock_status = get_lock_status(rel_posix)
    records: List[Dict[str, Any]] = []
    consumed_ids: Set[int] = set()

    def _record_entry(lineno: int, scope: str, name: str, kind: str, raw_strs: List[str]) -> None:
        items_lower = sorted({s.lower() for s in raw_strs})
        coll: Dict[str, Any] = {
            "file": rel_posix,
            "lineno": lineno,
            "scope": scope,
            "name": name,
            "kind": kind,
            "size": len(items_lower),
            "raw_literal_count": len(raw_strs),
            "items_lower": items_lower,
            "lock_status": lock_status,
            "comment": _extract_preceding_comment(source_lines, lineno),
        }
        domain_class, reason = classify_collection_domain(coll)
        coll["domain_class"] = domain_class
        coll["domain_reason"] = reason
        records.append(coll)

    def _scan_inline_expr(node: ast.AST, scope: str) -> None:
        """Walks expressions inside current scope without descending into nested defs."""
        if id(node) in consumed_ids:
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        extracted = _extract_expr_string_collection(node)
        if extracted is not None:
            kind, raw_strs, new_ids = extracted
            consumed_ids.update(new_ids)
            _record_entry(
                lineno=getattr(node, "lineno", 1),
                scope=scope,
                name=f"<inline:{kind}@L{getattr(node, 'lineno', 1)}>",
                kind=kind,
                raw_strs=raw_strs,
            )
            return
        for child in ast.iter_child_nodes(node):
            _scan_inline_expr(child, scope)

    def _visit_block(stmts: Sequence[ast.AST], scope_parts: List[str]) -> None:
        scope_label = ".".join(scope_parts) if scope_parts else "module"
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                _visit_block(stmt.body, scope_parts + [stmt.name])
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _visit_block(stmt.body, scope_parts + [stmt.name])
                continue
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and stmt.value is not None:
                extracted = _extract_expr_string_collection(stmt.value)
                if extracted is not None:
                    kind, raw_strs, new_ids = extracted
                    consumed_ids.update(new_ids)
                    _record_entry(
                        lineno=stmt.lineno,
                        scope=scope_label,
                        name=_assignment_target_name(stmt),
                        kind=kind,
                        raw_strs=raw_strs,
                    )
                    continue
                # If Assign is e.g. a Dict containing nested static lists, visit them
                _scan_inline_expr(stmt.value, scope_label)
                continue
            # Handle compound control flow statements inside current scope without crossing defs
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    _visit_block([child], scope_parts)
                elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                    _visit_block([child], scope_parts)
                elif isinstance(child, ast.stmt):
                    _visit_block([child], scope_parts)
                else:
                    _scan_inline_expr(child, scope_label)

    _visit_block(tree.body, [])
    records.sort(key=lambda r: (r["file"], r["lineno"], r["name"]))
    return records


def build_ast_inventory(repo_root: Path) -> Dict[str, Any]:
    """
    A1-1: Scans production .py files + tools/audit_e1_gate.py under `repo_root`
    and builds the full static string collection inventory.
    """
    root = repo_root.resolve()
    files = iter_production_python_files(root)
    collections: List[Dict[str, Any]] = []
    for fpath in files:
        rel = _normalize_rel_path(fpath, root)
        collections.extend(_collect_ast_from_file(fpath, rel))

    by_class = Counter(c["domain_class"] for c in collections)
    by_lock = Counter(c["lock_status"] for c in collections)
    by_kind = Counter(c["kind"] for c in collections)
    return {
        "files_scanned": len(files),
        "scanned_files_list": [_normalize_rel_path(f, root) for f in files],
        "total_collections": len(collections),
        "by_class": {
            CLASS_A_OPEN_LINGUISTIC: by_class.get(CLASS_A_OPEN_LINGUISTIC, 0),
            CLASS_B_CLOSED_TECHNICAL: by_class.get(CLASS_B_CLOSED_TECHNICAL, 0),
            CLASS_C_SEMI_OPEN_PRAGMATIC: by_class.get(CLASS_C_SEMI_OPEN_PRAGMATIC, 0),
        },
        "by_lock_status": {
            LOCK_EDITABLE: by_lock.get(LOCK_EDITABLE, 0),
            LOCK_Z16: by_lock.get(LOCK_Z16, 0),
            LOCK_DEF02: by_lock.get(LOCK_DEF02, 0),
        },
        "by_kind": dict(sorted(by_kind.items())),
        "collections": collections,
    }


def classify_collection_domain(coll: Dict[str, Any]) -> Tuple[str, str]:
    """
    A1-2: Deterministically classifies a collection into:
    - CLASS_A_OPEN_LINGUISTIC
    - CLASS_B_CLOSED_TECHNICAL
    - CLASS_C_SEMI_OPEN_PRAGMATIC
    based on variable name, comment/scope context, and literal content.
    """
    name_up = str(coll.get("name", "")).upper()
    items: Sequence[str] = coll.get("items_lower", ()) or ()
    n_items = max(1, len(items))

    # 1. Explicit Class B closed technical/structural variable patterns
    if any(marker in name_up for marker in _CLASS_B_NAME_MARKERS) or name_up == "CMD":
        return CLASS_B_CLOSED_TECHNICAL, "name_matches_closed_technical_domain"

    # 2. Content-level unmistakable technical structures (extensions, CLI flags, ASS cmds, encodings)
    ext_hits = sum(1 for s in items if s.startswith(".") and len(s) <= 8 and " " not in s)
    flag_hits = sum(1 for s in items if s.startswith(("-", "--", "\\")) or s in ("ffmpeg", "ffprobe", "mkvextract", "mkvmerge"))
    ass_hits = sum(1 for s in items if s in _ASS_CODE_TOKENS)
    prep_hits = sum(1 for s in items if s in _COMMON_PREPS_AND_CLOSED)
    enc_hits = sum(1 for s in items if s in ("utf-8", "utf-8-sig", "cp1250", "latin-1", "latin1", "iso-8859-2", "utf-16"))

    if ext_hits / n_items >= 0.50:
        return CLASS_B_CLOSED_TECHNICAL, "content_file_extensions"
    if flag_hits / n_items >= 0.40:
        return CLASS_B_CLOSED_TECHNICAL, "content_cli_or_ass_flags"
    if enc_hits >= 3 and enc_hits / n_items >= 0.50:
        return CLASS_B_CLOSED_TECHNICAL, "content_text_encodings"
    if ass_hits / n_items >= 0.60:
        return CLASS_B_CLOSED_TECHNICAL, "content_ass_tag_or_case_codes"
    if prep_hits / n_items >= 0.65:
        return CLASS_B_CLOSED_TECHNICAL, "content_closed_prepositions_or_conjunctions"

    # 3. Explicit Class A open linguistic / morphological / ontological domains
    #    Checked BEFORE generic STOP/TITLE/KEYWORDS checks so ROLE_KEYWORDS & TOPONYM_KEYWORDS stay Class A.
    if any(marker in name_up for marker in _CLASS_A_NAME_MARKERS) or _CLASS_A_BOUNDED_MORPH_RE.search(name_up):
        return CLASS_A_OPEN_LINGUISTIC, "name_matches_open_linguistic_domain"

    # 4. Explicit Class C semi-open pragmatic domains (vocatives, titles, kinship, clutter, stopwords, JP markers)
    if any(marker in name_up for marker in _CLASS_C_NAME_MARKERS) or name_up.endswith("_KEYS"):
        return CLASS_C_SEMI_OPEN_PRAGMATIC, "name_matches_semi_open_pragmatic_domain"

    # 5. Fallback content heuristics for inline or generically named collections
    morph_hits = sum(1 for s in items if _POLISH_MORPH_SUFFIX_RE.search(s))
    if morph_hits / n_items >= 0.50:
        return CLASS_A_OPEN_LINGUISTIC, "content_polish_morphological_inflections"

    has_cjk = sum(1 for s in items if any(ord(ch) > 0x2E00 for ch in s))
    if has_cjk >= 2:
        return CLASS_C_SEMI_OPEN_PRAGMATIC, "content_cjk_or_jp_pragmatic_markers"

    short_ascii = sum(1 for s in items if len(s) <= 3 and s.isascii() and s.isalpha())
    if short_ascii / n_items >= 0.75:
        return CLASS_B_CLOSED_TECHNICAL, "content_short_ascii_tokens"

    long_words = sum(1 for s in items if len(s) >= 4 and s.replace(" ", "").isalpha())
    if long_words / n_items >= 0.65 and len(items) >= 8:
        return CLASS_A_OPEN_LINGUISTIC, "content_open_lexical_items"

    return CLASS_C_SEMI_OPEN_PRAGMATIC, "fallback_semi_open_pragmatic"


def detect_cross_module_divergence(
    collections: List[Dict[str, Any]],
    min_jaccard: float = 0.15,
    min_shared_len3: int = 5,
    cohesion_ratio: float = 0.60,
) -> List[Dict[str, Any]]:
    """
    A1-2: Detects duplicate / diverged collections across modules (or within the same module)
    where Jaccard >= 0.15 or >= 5 shared tokens of len >= 3. Uses cohesion-constrained
    agglomerative clustering (merging strongest pairs first) to prevent unrelated
    transitive mega-chaining across broad lexical bags.
    """
    n = len(collections)
    item_sets: List[Set[str]] = [set(c.get("items_lower", ())) for c in collections]
    edges: Dict[Tuple[int, int], Tuple[float, int, int]] = {}

    for i in range(n):
        ai = item_sets[i]
        if not ai:
            continue
        cls_i = collections[i].get("domain_class")
        for j in range(i + 1, n):
            aj = item_sets[j]
            if not aj:
                continue
            inter = ai & aj
            if len(inter) < 2:
                continue
            union_len = len(ai | aj)
            jaccard = len(inter) / union_len if union_len else 0.0
            shared_len3 = sum(1 for tok in inter if len(tok) >= 3)
            if jaccard < min_jaccard and shared_len3 < min_shared_len3:
                continue
            # Prevent weak 5-token chaining across completely different domain classes
            cls_j = collections[j].get("domain_class")
            if cls_i != cls_j and jaccard < 0.25:
                continue
            edges[(i, j)] = (jaccard, shared_len3, len(inter))

    clusters: List[List[int]] = [[i] for i in range(n)]
    node_to_cid: Dict[int, int] = {i: i for i in range(n)}
    sorted_pairs = sorted(edges.items(), key=lambda kv: kv[1], reverse=True)

    for (u, v), _metrics in sorted_pairs:
        cu, cv = node_to_cid[u], node_to_cid[v]
        if cu == cv:
            continue
        mu, mv = clusters[cu], clusters[cv]
        edge_hits = sum(1 for a in mu for b in mv if (min(a, b), max(a, b)) in edges)
        if edge_hits >= cohesion_ratio * (len(mu) * len(mv)):
            if len(mu) < len(mv):
                cu, cv = cv, cu
                mu, mv = mv, mu
            mu.extend(mv)
            for node_idx in mv:
                node_to_cid[node_idx] = cu
            clusters[cv] = []

    raw_groups = [c for c in clusters if len(c) >= 2]
    groups_out: List[Dict[str, Any]] = []

    for group_indices in raw_groups:
        members_raw = [collections[idx] for idx in group_indices]
        union_tokens: Set[str] = set()
        for idx in group_indices:
            union_tokens.update(item_sets[idx])
        min_copy = min(members_raw, key=lambda m: m["size"])
        max_copy = max(members_raw, key=lambda m: m["size"])
        min_tokens = set(min_copy["items_lower"])
        missing_from_smallest = sorted(union_tokens - min_tokens)
        cross_file = len({m["file"] for m in members_raw}) > 1

        class_counts = Counter(m["domain_class"] for m in members_raw)
        majority_class = class_counts.most_common(1)[0][0]

        member_summaries = []
        for m in sorted(members_raw, key=lambda x: (-x["size"], x["file"], x["lineno"])):
            m_tokens = set(m["items_lower"])
            member_summaries.append({
                "file": m["file"],
                "lineno": m["lineno"],
                "scope": m["scope"],
                "name": m["name"],
                "size": m["size"],
                "domain_class": m["domain_class"],
                "lock_status": m["lock_status"],
                "missing_vs_union": len(union_tokens - m_tokens),
            })

        groups_out.append({
            "representative_name": max_copy["name"],
            "domain_class": majority_class,
            "cross_file": cross_file,
            "copy_count": len(members_raw),
            "copy_sizes": [m["size"] for m in member_summaries],
            "union_size": len(union_tokens),
            "min_copy_size": min_copy["size"],
            "max_copy_size": max_copy["size"],
            "missing_in_smallest": len(missing_from_smallest),
            "missing_examples": missing_from_smallest[:20],
            "members": member_summaries,
        })

    groups_out.sort(
        key=lambda g: (
            -int(g["cross_file"]),
            -g["missing_in_smallest"],
            -g["copy_count"],
            -g["union_size"],
            g["representative_name"],
        )
    )
    for idx, grp in enumerate(groups_out, 1):
        grp["group_id"] = f"DIV-{idx:03d}"
    return groups_out


def _load_extracted_map(extracted_dir: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    if extracted_dir is None:
        return {}
    state_path = extracted_dir / "extract_state.jsonl"
    out: Dict[str, Dict[str, Any]] = {}
    if not state_path.exists():
        return out
    with state_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            if rec.get("status") in ("ok", "skipped") and rec.get("record_key"):
                out[str(rec["record_key"])] = rec
    return out


def _resolve_pl_subtitle_path(rec: Dict[str, Any], extracted_map: Dict[str, Dict[str, Any]]) -> Optional[Path]:
    rk = str(rec.get("record_key", ""))
    cand_paths: List[str] = []
    if rec.get("ext_pl_path"):
        cand_paths.append(str(rec["ext_pl_path"]))
    if rk and rk in extracted_map:
        ex_pl = extracted_map[rk].get("pl_path")
        if ex_pl:
            cand_paths.append(str(ex_pl))
    if rec.get("pl_path"):
        cand_paths.append(str(rec["pl_path"]))
    for raw in cand_paths:
        p = Path(raw)
        if p.exists() and p.is_file():
            return p
    return None


def _extract_actor_qualifiers(raw_actor: str, known_tech_tokens: Optional[Set[str]] = None) -> List[str]:
    """
    Extracts qualifier segments from `(...)` and `/` delimiters in ASS Name column.
    Avoids false-flagging the primary character name on slot 0 before `/`, unless slot 0 is
    itself a recognized non-speaker/mode token (e.g., `Sign/Top` or `FB/Speaker`).
    """
    text = (raw_actor or "").strip()
    if not text:
        return []
    out: List[str] = []
    for grp in _ACTOR_PAREN_RE.findall(text):
        for part in re.split(r"[,/;|]+", grp):
            tok = part.strip().lower()
            if tok:
                out.append(tok)

    no_paren = _ACTOR_PAREN_RE.sub("", text).strip()
    if "/" in no_paren:
        segs = [s.strip().lower() for s in no_paren.split("/") if s.strip()]
        if len(segs) >= 2:
            if known_tech_tokens and segs[0] in known_tech_tokens:
                out.append(segs[0])
            out.extend(segs[1:])
    return out


def scan_corpus_for_probes(
    index_path: Path,
    extracted_dir: Optional[Path] = None,
    limit_episodes: int = 0,
    known_actor_tokens: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    A1-3: Single-pass scanner over PL dialogue subtitles referenced by `corpus_index.jsonl`
    (+ `extracted/extract_state.jsonl`) collecting exact syntactic & distributional counters
    for all 7 empirical probes at 0.00 PLN.
    """
    if extracted_dir is None:
        cand_ex = index_path.parent / "extracted"
        extracted_dir = cand_ex if cand_ex.exists() else None
    extracted_map = _load_extracted_map(extracted_dir)

    word_freq: Counter[str] = Counter()
    after_inst_prep_lem: Counter[str] = Counter()
    after_loc_acc_prep_cie: Counter[str] = Counter()
    after_prep_ala_al: Counter[str] = Counter()
    after_na_all: Counter[str] = Counter()
    after_na_masc_inanimate: Counter[str] = Counter()
    sent_cap_freq: Counter[str] = Counter()
    mid_lower_freq: Counter[str] = Counter()
    mid_cap_freq: Counter[str] = Counter()
    isolated_1word_utterances: Counter[str] = Counter()
    actor_tags_slash_and_paren: Counter[str] = Counter()

    episodes_indexed = 0
    episodes_scanned = 0
    episodes_missing_or_failed = 0
    total_events = 0
    dialogue_events = 0
    skipped_events = 0
    seen_paths: Set[str] = set()

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SubtitleAttributeWarning)
        with index_path.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                s = raw_line.strip()
                if not s:
                    continue
                episodes_indexed += 1
                try:
                    rec = json.loads(s)
                except json.JSONDecodeError:
                    episodes_missing_or_failed += 1
                    continue

                pl_path = _resolve_pl_subtitle_path(rec, extracted_map)
                if pl_path is None:
                    episodes_missing_or_failed += 1
                    continue

                norm_key = os.path.normcase(os.path.normpath(str(pl_path)))
                if norm_key in seen_paths:
                    continue
                seen_paths.add(norm_key)

                subs, _enc, _err = load_subtitles_with_fallback(pl_path)
                if subs is None:
                    episodes_missing_or_failed += 1
                    continue

                episodes_scanned += 1
                style_report = StyleMatrixReport(subs)

                for idx, ev in enumerate(subs.events):
                    if ev.is_comment:
                        continue
                    total_events += 1

                    # Collect actor Name '/' and '(...)' qualifiers across all non-comment events
                    if ev.name:
                        for qtok in _extract_actor_qualifiers(ev.name, known_actor_tokens):
                            actor_tags_slash_and_paren[qtok] += 1

                    raw_text = ev.text or ""
                    if is_ass_vector_drawing(raw_text) or not style_report.is_dialogue(idx):
                        skipped_events += 1
                        continue

                    dialogue_events += 1
                    clean = _ASS_TAG_RE.sub("", raw_text)
                    clean = clean.replace(r"\h", " ").replace(r"\N", "\n").replace(r"\n", "\n")

                    tokens = list(_WORD_RE.finditer(clean))
                    if not tokens:
                        continue

                    if len(tokens) == 1:
                        isolated_1word_utterances[tokens[0].group(0).lower()] += 1

                    prev_end = 0
                    prev_word_low: Optional[str] = None
                    prev_token_end: int = -1

                    for t_idx, match in enumerate(tokens):
                        word = match.group(0)
                        word_low = word.lower()
                        word_freq[word_low] += 1

                        gap_from_prev = clean[prev_end:match.start()]
                        is_sent_start = (
                            t_idx == 0
                            or bool(_SENT_END_RE.search(gap_from_prev))
                            or bool(_DIALOGUE_DASH_LINE_RE.search(gap_from_prev))
                        )
                        prev_end = match.end()

                        # Sentence-start Title-Case vs mid-sentence lowercase tracking
                        if len(word) >= 2:
                            if is_sent_start:
                                if word[0].isupper() and any(ch.islower() for ch in word[1:]):
                                    sent_cap_freq[word_low] += 1
                            else:
                                if word.islower():
                                    mid_lower_freq[word_low] += 1
                                elif word[0].isupper() and any(ch.islower() for ch in word[1:]):
                                    mid_cap_freq[word_low] += 1

                        # Direct preposition adjacency probes (pure whitespace gap without punctuation/dash)
                        if prev_word_low is not None:
                            adj_gap = clean[prev_token_end:match.start()]
                            if adj_gap and adj_gap.isspace():
                                if (
                                    prev_word_low in _INST_PREPS
                                    and word_low.endswith("łem")
                                    and len(word_low) >= 4
                                ):
                                    after_inst_prep_lem[word_low] += 1

                                if (
                                    prev_word_low in _LOC_ACC_PREPS
                                    and word_low.endswith("cie")
                                    and len(word_low) >= 4
                                ):
                                    after_loc_acc_prep_cie[word_low] += 1

                                if (
                                    prev_word_low in _ALA_AL_PREPS
                                    and word_low.endswith(("ała", "ał"))
                                    and len(word_low) >= 3
                                ):
                                    after_prep_ala_al[word_low] += 1

                                if prev_word_low == "na" and len(word_low) >= 3:
                                    after_na_all[word_low] += 1
                                    if (
                                        word_low not in _NA_CLOSED_NON_NOUN_WORDS
                                        and _MASC_INANIMATE_CONSONANT_RE.search(word_low)
                                    ):
                                        after_na_masc_inanimate[word_low] += 1

                        prev_word_low = word_low
                        prev_token_end = match.end()

                if limit_episodes > 0 and episodes_scanned >= limit_episodes:
                    break

    return {
        "corpus_stats": {
            "episodes_indexed": episodes_indexed,
            "episodes_scanned": episodes_scanned,
            "episodes_missing_or_failed": episodes_missing_or_failed,
            "total_events": total_events,
            "dialogue_events": dialogue_events,
            "skipped_events": skipped_events,
            "unique_words": len(word_freq),
            "total_words": sum(word_freq.values()),
        },
        "counters": {
            "word_freq": word_freq,
            "after_inst_prep_lem": after_inst_prep_lem,
            "after_loc_acc_prep_cie": after_loc_acc_prep_cie,
            "after_prep_ala_al": after_prep_ala_al,
            "after_na_all": after_na_all,
            "after_na_masc_inanimate": after_na_masc_inanimate,
            "sent_cap_freq": sent_cap_freq,
            "mid_lower_freq": mid_lower_freq,
            "mid_cap_freq": mid_cap_freq,
            "isolated_1word_utterances": isolated_1word_utterances,
            "actor_tags_slash_and_paren": actor_tags_slash_and_paren,
        },
    }


def _score_probe(
    observed: Dict[str, int],
    target_set: Set[str],
    min_freq: int,
    top_n: int = 30,
) -> Dict[str, Any]:
    qualifying = {w: int(cnt) for w, cnt in observed.items() if cnt >= min_freq}
    covered = {w: cnt for w, cnt in qualifying.items() if w in target_set}
    uncovered = {w: cnt for w, cnt in qualifying.items() if w not in target_set}

    total_types = len(qualifying)
    covered_types = len(covered)
    uncovered_types = len(uncovered)
    type_cov = round(100.0 * covered_types / total_types, 2) if total_types > 0 else 100.0

    total_tokens = sum(qualifying.values())
    covered_tokens = sum(covered.values())
    uncovered_tokens = sum(uncovered.values())
    token_cov = round(100.0 * covered_tokens / total_tokens, 2) if total_tokens > 0 else 100.0

    top_missing = [
        {"word": w, "freq": cnt}
        for w, cnt in sorted(uncovered.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]
    ]
    top_covered = [
        {"word": w, "freq": cnt}
        for w, cnt in sorted(covered.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    ]
    return {
        "min_freq": min_freq,
        "target_size": len(target_set),
        "total_types": total_types,
        "covered_types": covered_types,
        "uncovered_types": uncovered_types,
        "type_coverage_pct": type_cov,
        "total_tokens": total_tokens,
        "covered_tokens": covered_tokens,
        "uncovered_tokens": uncovered_tokens,
        "token_coverage_pct": token_cov,
        "top_missing": top_missing,
        "top_covered": top_covered,
    }


def _build_collection_lookup(
    primary_inventory: Optional[Dict[str, Any]],
    fallback_repo_root: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Builds lookup maps by `(file, name)` and `name` from `primary_inventory`, filling any missing
    reference target lists from `fallback_repo_root` (e.g., when unit-testing probes on an empty tmp_path).
    """
    by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
    by_name: Dict[str, Dict[str, Any]] = {}

    if primary_inventory and primary_inventory.get("collections"):
        for coll in primary_inventory["collections"]:
            by_key[(coll["file"], coll["name"])] = coll
            by_name.setdefault(coll["name"], coll)

    if fallback_repo_root and fallback_repo_root.exists():
        needed_files = (
            "avt_linter.py",
            "avt_formatter.py",
            "series_memory.py",
            "scene_discourse.py",
            "profiler.py",
            "style_matrix.py",
            "tools/audit_e1_gate.py",
        )
        for rel in needed_files:
            fpath = fallback_repo_root / rel
            if not fpath.exists():
                continue
            if any(k[0] == rel for k in by_key):
                continue
            for coll in _collect_ast_from_file(fpath, rel):
                by_key.setdefault((coll["file"], coll["name"]), coll)
                by_name.setdefault(coll["name"], coll)

    return {"by_key": by_key, "by_name": by_name}


def _lookup_set(lookup: Dict[str, Any], file_rel: str, var_name: str) -> Tuple[Set[str], str, str]:
    rec = lookup["by_key"].get((file_rel, var_name)) or lookup["by_name"].get(var_name)
    if rec:
        return set(rec["items_lower"]), rec["domain_class"], rec["lock_status"]
    return set(), CLASS_A_OPEN_LINGUISTIC, get_lock_status(file_rel)


def evaluate_probes(
    scan_data: Dict[str, Any],
    repo_inventory: Optional[Dict[str, Any]] = None,
    fallback_repo_root: Optional[Path] = None,
    min_freq: int = 5,
) -> Dict[str, Any]:
    """
    A1-4: Evaluates all 7 empirical corpus probes against extracted static lists (and unions),
    computing type/token coverage percentages and Top-30 missing words.
    """
    fb_root = fallback_repo_root if fallback_repo_root is not None else _DEFAULT_REPO_ROOT
    lookup = _build_collection_lookup(repo_inventory, fb_root)
    counters = scan_data["counters"]

    # Resolve target collections cleanly via AST inventory (B2-10: include series_memory.py SSOTs)
    lem_ssot, lem_ssot_cls, _ = _lookup_set(lookup, "series_memory.py", "POLISH_NON_VERB_LEM_SSOT")
    lem_linter, lem_cls, _ = _lookup_set(lookup, "avt_linter.py", "NON_VERBS_ON_LEM")
    lem_gate, _, _ = _lookup_set(lookup, "tools/audit_e1_gate.py", "_MASC_NOUN_LEM_EXCEPTIONS")
    lem_sd, _, _ = _lookup_set(lookup, "scene_discourse.py", "PL_NON_VERB_LEM_WORDS")
    lem_prof, _, _ = _lookup_set(lookup, "profiler.py", "NON_VERB_INSTRUMENTALS")
    lem_union = lem_ssot | lem_linter | lem_gate | lem_sd | lem_prof

    cie_ssot, cie_ssot_cls, _ = _lookup_set(lookup, "series_memory.py", "POLISH_NON_VERB_CIE_SSOT")
    cie_linter, cie_cls, _ = _lookup_set(lookup, "avt_linter.py", "EXCLUDED_NOUNS_CIE")
    cie_gate, _, _ = _lookup_set(lookup, "tools/audit_e1_gate.py", "_PL_2P_CIE_WHITELIST")
    cie_sd1, _, _ = _lookup_set(lookup, "scene_discourse.py", "PL_NON_VERB_CIE_WORDS")
    cie_sd2, _, _ = _lookup_set(lookup, "scene_discourse.py", "POLISH_COMMON_NOUN_LOCATIVE_HOMONYMS")
    cie_union = cie_ssot | cie_linter | cie_gate | cie_sd1 | cie_sd2

    ala_set, ala_cls, _ = _lookup_set(lookup, "avt_linter.py", "NON_VERBS_ON_ALA")
    al_set, _, _ = _lookup_set(lookup, "avt_linter.py", "NON_VERBS_ON_AL")
    ala_al_union = ala_set | al_set

    na_ambig, na_cls, _ = _lookup_set(lookup, "series_memory.py", "_NA_ACCUSATIVE_AMBIGUOUS_HEADS")
    topo_heads, _, _ = _lookup_set(lookup, "series_memory.py", "TOPONYMIC_INSTITUTION_HEAD_NOUNS")

    sent_non_names, sent_cls, _ = _lookup_set(lookup, "avt_formatter.py", "_SENTENCE_START_NON_NAME_WORDS")
    clutter_set, clutter_cls, _ = _lookup_set(lookup, "tools/audit_e1_gate.py", "_CLUTTER_WORDS")

    actor_modes, actor_cls, _ = _lookup_set(lookup, "series_memory.py", "_ACTOR_MODE_TOKENS")
    non_spk_top, _, _ = _lookup_set(lookup, "style_matrix.py", "_NON_SPEAKER_TOP_ACTORS")
    actor_union = actor_modes | non_spk_top

    # Compute Probe 1: after_inst_prep_lem
    p1 = _score_probe(counters["after_inst_prep_lem"], lem_union, min_freq)
    p1.update({
        "probe_id": "after_inst_prep_lem",
        "list_name": "UNION(-łem: POLISH_NON_VERB_LEM_SSOT | NON_VERBS_ON_LEM | _MASC_NOUN_LEM_EXCEPTIONS | PL_NON_VERB_LEM_WORDS | NON_VERB_INSTRUMENTALS)",
        "domain_class": lem_ssot_cls if lem_ssot else lem_cls,
        "variants": {
            "series_memory.py:POLISH_NON_VERB_LEM_SSOT": _score_probe(counters["after_inst_prep_lem"], lem_ssot, min_freq),
            "avt_linter.py:NON_VERBS_ON_LEM": _score_probe(counters["after_inst_prep_lem"], lem_linter, min_freq),
            "tools/audit_e1_gate.py:_MASC_NOUN_LEM_EXCEPTIONS": _score_probe(counters["after_inst_prep_lem"], lem_gate, min_freq),
            "scene_discourse.py:PL_NON_VERB_LEM_WORDS": _score_probe(counters["after_inst_prep_lem"], lem_sd, min_freq),
            "profiler.py:NON_VERB_INSTRUMENTALS": _score_probe(counters["after_inst_prep_lem"], lem_prof, min_freq),
        },
    })

    # Compute Probe 2: after_loc_acc_prep_cie
    p2 = _score_probe(counters["after_loc_acc_prep_cie"], cie_union, min_freq)
    p2.update({
        "probe_id": "after_loc_acc_prep_cie",
        "list_name": "UNION(-cie: POLISH_NON_VERB_CIE_SSOT | EXCLUDED_NOUNS_CIE | _PL_2P_CIE_WHITELIST | PL_NON_VERB_CIE_WORDS | POLISH_COMMON_NOUN_LOCATIVE_HOMONYMS)",
        "domain_class": cie_ssot_cls if cie_ssot else cie_cls,
        "variants": {
            "series_memory.py:POLISH_NON_VERB_CIE_SSOT": _score_probe(counters["after_loc_acc_prep_cie"], cie_ssot, min_freq),
            "avt_linter.py:EXCLUDED_NOUNS_CIE": _score_probe(counters["after_loc_acc_prep_cie"], cie_linter, min_freq),
            "tools/audit_e1_gate.py:_PL_2P_CIE_WHITELIST": _score_probe(counters["after_loc_acc_prep_cie"], cie_gate, min_freq),
            "scene_discourse.py:PL_NON_VERB_CIE_WORDS": _score_probe(counters["after_loc_acc_prep_cie"], cie_sd1, min_freq),
            "scene_discourse.py:POLISH_COMMON_NOUN_LOCATIVE_HOMONYMS": _score_probe(counters["after_loc_acc_prep_cie"], cie_sd2, min_freq),
        },
    })

    # Compute Probe 3: after_prep_ala_al
    p3 = _score_probe(counters["after_prep_ala_al"], ala_al_union, min_freq)
    p3.update({
        "probe_id": "after_prep_ala_al",
        "list_name": "avt_linter.py:NON_VERBS_ON_ALA | NON_VERBS_ON_AL",
        "domain_class": ala_cls,
        "variants": {
            "avt_linter.py:NON_VERBS_ON_ALA": _score_probe(counters["after_prep_ala_al"], ala_set, min_freq),
            "avt_linter.py:NON_VERBS_ON_AL": _score_probe(counters["after_prep_ala_al"], al_set, min_freq),
        },
    })

    # Compute Probe 4 (Dual metrics): after_na_word vs _NA_ACCUSATIVE_AMBIGUOUS_HEADS (B2-10: RULE_REPLACED when list removed)
    after_na_all = counters["after_na_all"]
    na_topo_obs = {w: cnt for w, cnt in after_na_all.items() if w in topo_heads}
    if not na_ambig:
        p4a = _score_probe(na_topo_obs, set(na_topo_obs.keys()), min_freq)
        p4a.update({
            "probe_id": "after_na_toponymic",
            "status": "RULE_REPLACED",
            "list_name": "RULE_REPLACED (series_memory.py: dual-case preposition rule)",
            "domain_class": na_cls,
            "toponymic_head_nouns_size": len(topo_heads),
            "target_size": 0,
        })
    else:
        p4a = _score_probe(na_topo_obs, na_ambig, min_freq)
        p4a.update({
            "probe_id": "after_na_toponymic",
            "status": "ACTIVE_LIST",
            "list_name": "series_memory.py:_NA_ACCUSATIVE_AMBIGUOUS_HEADS (wewnątrz TOPONYMIC_INSTITUTION_HEAD_NOUNS)",
            "domain_class": na_cls,
            "toponymic_head_nouns_size": len(topo_heads),
        })

    p4b = _score_probe(counters["after_na_masc_inanimate"], na_ambig, min_freq)
    p4b.update({
        "probe_id": "after_na_corpus_masc_inanimate",
        "list_name": "series_memory.py:_NA_ACCUSATIVE_AMBIGUOUS_HEADS (cały korpus: rzecz. męskie nieżywotne po 'na')",
        "domain_class": na_cls,
    })

    # Compute Probe 5: sentence_start_cap vs _SENTENCE_START_NON_NAME_WORDS
    sent_cap = counters["sent_cap_freq"]
    mid_low = counters["mid_lower_freq"]
    mid_cap = counters["mid_cap_freq"]
    qualifying_sent_caps = {
        w: sc for w, sc in sent_cap.items()
        if sc >= min_freq and mid_low.get(w, 0) >= 20 * sc
    }
    p5 = _score_probe(qualifying_sent_caps, sent_non_names, min_freq)
    for entry in p5["top_missing"]:
        w = entry["word"]
        entry["mid_lower_freq"] = int(mid_low.get(w, 0))
        entry["mid_cap_freq"] = int(mid_cap.get(w, 0))
        entry["ratio_mid_low_to_sent_cap"] = round(entry["mid_lower_freq"] / max(1, entry["freq"]), 1)
    p5.update({
        "probe_id": "sentence_start_cap",
        "list_name": "avt_formatter.py:_SENTENCE_START_NON_NAME_WORDS",
        "domain_class": sent_cls,
    })

    # Compute Probe 6: isolated_1word_utterances vs _CLUTTER_WORDS
    p6 = _score_probe(counters["isolated_1word_utterances"], clutter_set, min_freq)
    p6.update({
        "probe_id": "isolated_1word_utterances",
        "list_name": "tools/audit_e1_gate.py:_CLUTTER_WORDS",
        "domain_class": clutter_cls,
    })

    # Compute Probe 7: actor_tags_slash_and_paren vs _ACTOR_MODE_TOKENS | _NON_SPEAKER_TOP_ACTORS
    p7 = _score_probe(counters["actor_tags_slash_and_paren"], actor_union, min_freq)
    p7.update({
        "probe_id": "actor_tags_slash_and_paren",
        "list_name": "series_memory.py:_ACTOR_MODE_TOKENS | style_matrix.py:_NON_SPEAKER_TOP_ACTORS",
        "domain_class": actor_cls,
        "variants": {
            "series_memory.py:_ACTOR_MODE_TOKENS": _score_probe(counters["actor_tags_slash_and_paren"], actor_modes, min_freq),
            "style_matrix.py:_NON_SPEAKER_TOP_ACTORS": _score_probe(counters["actor_tags_slash_and_paren"], non_spk_top, min_freq),
        },
    })

    return {
        "after_inst_prep_lem": p1,
        "after_loc_acc_prep_cie": p2,
        "after_prep_ala_al": p3,
        "after_na_toponymic": p4a,
        "after_na_corpus_masc_inanimate": p4b,
        "sentence_start_cap": p5,
        "isolated_1word_utterances": p6,
        "actor_tags_slash_and_paren": p7,
    }


def _recommend_phase_b1(
    coll: Dict[str, Any],
    div_group: Optional[Dict[str, Any]],
) -> Tuple[str, str]:
    """Determines deterministic Phase B1 action for a CLASS_A_OPEN_LINGUISTIC collection."""
    name_up = coll["name"].upper()
    rule_replaceable_markers = (
        "_NA_ACCUSATIVE",
        "_SENTENCE_START_NON_NAME_WORDS",
        "NON_VERBS_ON_",
        "NON_VERB_",
        "PL_NON_VERB_",
        "EXCLUDED_NOUNS_CIE",
        "FEMININE_ON_LAM",
        "INSTRUMENTAL",
        "LOCATIVE",
    )
    is_rule_replaceable = (
        any(tok in name_up for tok in rule_replaceable_markers)
        or bool(_CLASS_A_BOUNDED_MORPH_RE.search(name_up))
    )
    if is_rule_replaceable:
        extra = ""
        if div_group and div_group["cross_file"]:
            extra = f" + konsolidacja z {div_group['group_id']} ({div_group['copy_count']} kopie)"
        return (
            "REPLACE_WITH_RULE",
            f"Otwarta klasa fleksyjna/składniowa — zastąpić regułą przyimkową/kontekstową{extra}.",
        )
    if div_group and (div_group["cross_file"] or div_group["missing_in_smallest"] > 0):
        return (
            "UNIFY_SSOT",
            f"Rozjechane kopie ({div_group['group_id']}, brakuje {div_group['missing_in_smallest']} w najmniejszej) — zunifikować w jednym SSOT.",
        )
    return (
        "EXPAND_FROM_CORPUS",
        "Pojedyncza otwarta lista leksykalna — uzupełnić brakującymi formami z sond korpusowych.",
    )


def build_class_a_catalog(
    collections: List[Dict[str, Any]],
    divergence_groups: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """A1-5: Builds sorted catalog of CLASS_A_OPEN_LINGUISTIC collections with Phase B1 actions."""
    member_to_group: Dict[Tuple[str, int, str], Dict[str, Any]] = {}
    for grp in divergence_groups:
        for m in grp["members"]:
            member_to_group[(m["file"], m["lineno"], m["name"])] = grp

    catalog: List[Dict[str, Any]] = []
    for coll in collections:
        if coll["domain_class"] != CLASS_A_OPEN_LINGUISTIC:
            continue
        grp = member_to_group.get((coll["file"], coll["lineno"], coll["name"]))
        rec_action, rationale = _recommend_phase_b1(coll, grp)
        div_bonus = grp["missing_in_smallest"] if grp else 0
        risk_score = coll["size"] + div_bonus + (25 if coll["lock_status"] == LOCK_EDITABLE else 0)
        catalog.append({
            "file": coll["file"],
            "lineno": coll["lineno"],
            "scope": coll["scope"],
            "name": coll["name"],
            "size": coll["size"],
            "lock_status": coll["lock_status"],
            "recommendation": rec_action,
            "rationale": rationale,
            "divergence_group_id": grp["group_id"] if grp else None,
            "risk_score": risk_score,
            "comment": coll.get("comment", ""),
        })

    catalog.sort(key=lambda item: (-item["risk_score"], -item["size"], item["file"], item["lineno"]))
    return catalog


def _md_escape(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown_report(findings: Dict[str, Any]) -> str:
    """A1-5: Renders human-readable Polish Markdown completeness audit report."""
    ast_sum = findings["ast_summary"]
    corpus = findings["corpus_stats"]
    divs = findings["divergence_groups"]
    probes = findings["probes"]
    class_a = findings["class_a_catalog"]

    lines: List[str] = [
        "# Raport Kompletności Łat i Statycznych List (Faza A1)",
        "",
        f"- **Data generacji (UTC):** `{findings['generated_at_utc']}`",
        f"- **Korpus (`corpus_index.jsonl`):** `{findings['config']['index_path']}`",
        f"- **Próg częstości (`--min-freq`):** `{findings['config']['min_freq']}`",
        f"- **Przeskanowane odcinki PL:** `{corpus['episodes_scanned']}` / `{corpus['episodes_indexed']}` "
        f"(linie dialogowe: `{corpus['dialogue_events']}`, pominięte znaki/piosenki/wektory: `{corpus['skipped_events']}`, "
        f"słowa łącznie: `{corpus['total_words']}`)",
        "",
        "## 1. Podsumowanie skanu AST (`A1-1` / `A1-2`)",
        "",
        "| Metryka | Wartość |",
        "|---|---:|",
        f"| Przeskanowane pliki `.py` | {ast_sum['files_scanned']} |",
        f"| Wykryte statyczne kolekcje (`>= 4` napisów) | {ast_sum['total_collections']} |",
        f"| Klasa A (`{CLASS_A_OPEN_LINGUISTIC}`) | {ast_sum['by_class'].get(CLASS_A_OPEN_LINGUISTIC, 0)} |",
        f"| Klasa B (`{CLASS_B_CLOSED_TECHNICAL}`) | {ast_sum['by_class'].get(CLASS_B_CLOSED_TECHNICAL, 0)} |",
        f"| Klasa C (`{CLASS_C_SEMI_OPEN_PRAGMATIC}`) | {ast_sum['by_class'].get(CLASS_C_SEMI_OPEN_PRAGMATIC, 0)} |",
        f"| Status blokady: `{LOCK_EDITABLE}` | {ast_sum['by_lock_status'].get(LOCK_EDITABLE, 0)} |",
        f"| Status blokady: `{LOCK_Z16}` | {ast_sum['by_lock_status'].get(LOCK_Z16, 0)} |",
        f"| Status blokady: `{LOCK_DEF02}` | {ast_sum['by_lock_status'].get(LOCK_DEF02, 0)} |",
        "",
        "## 2. Cross-Module Divergence — Rozjechane i zduplikowane listy (`A1-2`)",
        "",
        "| ID | Klasa | Kopie | Różne pliki | Rozmiary kopii | Union | Brakujące w najmniejszej | Członkowie (`plik:nazwa`) | Przykłady brakujących tokenów |",
        "|---|---|---:|:---:|---|---:|---:|---|---|",
    ]

    if not divs:
        lines.append("| — | — | 0 | — | — | 0 | 0 | Brak grup rozjazdów | — |")
    else:
        for grp in divs:
            members_str = ", ".join(
                f"`{_md_escape(m['file'])}:{_md_escape(m['name'])}` ({m['size']}, {m['lock_status']})"
                for m in grp["members"]
            )
            missing_str = ", ".join(f"`{_md_escape(tok)}`" for tok in grp["missing_examples"][:10]) or "—"
            sizes_str = ", ".join(str(sz) for sz in grp["copy_sizes"])
            cross_str = "TAK" if grp["cross_file"] else "NIE"
            lines.append(
                f"| `{grp['group_id']}` | `{grp['domain_class']}` | {grp['copy_count']} | {cross_str} | "
                f"[{sizes_str}] | {grp['union_size']} | **{grp['missing_in_smallest']}** | "
                f"{members_str} | {missing_str} |"
            )

    lines.extend([
        "",
        "## 3. Empiryczne Sondy Korpusowe (`A1-3` / `A1-4`)",
        "",
        "| Sonda | Nazwa badanej listy | Rozmiar listy | Klasa | Pokrycie typów % | Pokrycie wystąpień % | Brakujące typy (`freq >= min_freq`) | Top-15 brakujących wyrazów |",
        "|---|---|---:|---|---:|---:|---:|---|",
    ])

    probe_order = (
        "after_inst_prep_lem",
        "after_loc_acc_prep_cie",
        "after_prep_ala_al",
        "after_na_toponymic",
        "after_na_corpus_masc_inanimate",
        "sentence_start_cap",
        "isolated_1word_utterances",
        "actor_tags_slash_and_paren",
    )
    for pid in probe_order:
        p = probes.get(pid)
        if not p:
            continue
        top15 = ", ".join(f"`{_md_escape(x['word'])}` ({x['freq']})" for x in p["top_missing"][:15]) or "—"
        lines.append(
            f"| `{pid}` | {_md_escape(p['list_name'])} | {p['target_size']} | `{p['domain_class']}` | "
            f"{p['type_coverage_pct']:.2f}% ({p['covered_types']}/{p['total_types']}) | "
            f"{p['token_coverage_pct']:.2f}% ({p['covered_tokens']}/{p['total_tokens']}) | "
            f"{p['uncovered_types']} | {top15} |"
        )

    lines.extend([
        "",
        "## 4. Katalog Kolekcji Klasy A (`CLASS_A_OPEN_LINGUISTIC`) z Rekomendacjami na Fazę B1 (`A1-5`)",
        "",
        "| Plik:Linia | Nazwa | Scope | Rozmiar | Blokada | Rekomendacja B1 | Uzasadnienie |",
        "|---|---|---|---:|---|---|---|",
    ])
    if not class_a:
        lines.append("| — | — | — | 0 | — | — | Brak kolekcji Klasy A |")
    else:
        for item in class_a:
            lines.append(
                f"| `{_md_escape(item['file'])}:{item['lineno']}` | `{_md_escape(item['name'])}` | "
                f"`{_md_escape(item['scope'])}` | {item['size']} | `{item['lock_status']}` | "
                f"**`{item['recommendation']}`** | {_md_escape(item['rationale'])} |"
            )

    lines.append("")
    return "\n".join(lines)


def _json_safe_findings(findings: Dict[str, Any]) -> Dict[str, Any]:
    """Removes internal raw Counter objects if present before JSON serialization."""
    return findings


def run_completeness_audit(
    repo_root: Path,
    index_path: Path,
    out_dir: Path,
    extracted_dir: Optional[Path] = None,
    limit_episodes: int = 0,
    min_freq: int = 5,
) -> Dict[str, Any]:
    """Executes full A1-1 -> A1-5 pipeline and writes JSON + Markdown reports to `out_dir`."""
    repo_root = Path(repo_root).resolve()
    index_path = Path(index_path).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    ast_inv = build_ast_inventory(repo_root)
    divergence_groups = detect_cross_module_divergence(ast_inv["collections"])

    # Gather known actor technical/non-speaker tokens for accurate Name '/' slot-0 classification
    lookup = _build_collection_lookup(ast_inv, _DEFAULT_REPO_ROOT)
    actor_modes, _, _ = _lookup_set(lookup, "series_memory.py", "_ACTOR_MODE_TOKENS")
    non_spk_top, _, _ = _lookup_set(lookup, "style_matrix.py", "_NON_SPEAKER_TOP_ACTORS")
    known_actor_tokens = actor_modes | non_spk_top

    scan_data = scan_corpus_for_probes(
        index_path=index_path,
        extracted_dir=extracted_dir,
        limit_episodes=limit_episodes,
        known_actor_tokens=known_actor_tokens,
    )
    probes = evaluate_probes(
        scan_data=scan_data,
        repo_inventory=ast_inv,
        fallback_repo_root=_DEFAULT_REPO_ROOT,
        min_freq=min_freq,
    )
    class_a_catalog = build_class_a_catalog(ast_inv["collections"], divergence_groups)

    findings: Dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "config": {
            "repo_root": str(repo_root),
            "index_path": str(index_path),
            "extracted_dir": str(extracted_dir) if extracted_dir else str(index_path.parent / "extracted"),
            "out_dir": str(out_dir),
            "limit_episodes": int(limit_episodes),
            "min_freq": int(min_freq),
        },
        "ast_summary": {
            "files_scanned": ast_inv["files_scanned"],
            "scanned_files_list": ast_inv["scanned_files_list"],
            "total_collections": ast_inv["total_collections"],
            "by_class": ast_inv["by_class"],
            "by_lock_status": ast_inv["by_lock_status"],
            "by_kind": ast_inv["by_kind"],
        },
        "ast_inventory": ast_inv["collections"],
        "divergence_groups": divergence_groups,
        "corpus_stats": scan_data["corpus_stats"],
        "probes": probes,
        "class_a_catalog": class_a_catalog,
    }

    json_path = out_dir / "completeness_findings.json"
    md_path = out_dir / "raport_kompletnosci_lat.md"

    json_path.write_text(json.dumps(_json_safe_findings(findings), ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_report(findings), encoding="utf-8")
    return findings


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline AST & 2.22M-line subtitle corpus completeness auditor (Phase A1, 0.00 PLN)."
    )
    parser.add_argument("--repo-root", default=".", help="Path to repository root to scan via AST.")
    parser.add_argument(
        "--index",
        default=r"E:\corpus_analysis\corpus_index.jsonl",
        help="Path to corpus_index.jsonl.",
    )
    parser.add_argument(
        "--extracted-dir",
        default=None,
        help="Optional path to extracted/ directory containing extract_state.jsonl.",
    )
    parser.add_argument(
        "--out-dir",
        default=r"E:\corpus_analysis",
        help="Output directory for completeness_findings.json and raport_kompletnosci_lat.md.",
    )
    parser.add_argument(
        "--limit-episodes",
        type=int,
        default=0,
        help="Maximum PL episodes to scan (0 = all).",
    )
    parser.add_argument(
        "--min-freq",
        type=int,
        default=5,
        help="Minimum corpus frequency threshold for uncovered items (default: 5).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root)
    index_path = Path(args.index)
    out_dir = Path(args.out_dir)
    extracted_dir = Path(args.extracted_dir) if args.extracted_dir else None

    findings = run_completeness_audit(
        repo_root=repo_root,
        index_path=index_path,
        out_dir=out_dir,
        extracted_dir=extracted_dir,
        limit_episodes=args.limit_episodes,
        min_freq=args.min_freq,
    )
    print(
        f"[A1 COMPLETE] files={findings['ast_summary']['files_scanned']} "
        f"collections={findings['ast_summary']['total_collections']} "
        f"divergences={len(findings['divergence_groups'])} "
        f"episodes={findings['corpus_stats']['episodes_scanned']} "
        f"out={out_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
