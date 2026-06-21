import re
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).with_name("rajasthan_law_master_index.sqlite")
REQUIRED_TABLES = {"chunks", "chunks_fts"}
STOP = set(
    "the a an and or of to in for with on by from as is are be shall may under this that it its who what how will can do does done particular job".split()
)

AUTHORITY_TERMS = (
    "authority",
    "officer",
    "collector",
    "government",
    "municipality",
    "board",
    "commissioner",
    "chief municipal officer",
    "competent authority",
    "tribunal",
    "court",
)
PROCEDURE_TERMS = (
    "application",
    "permission",
    "notice",
    "approval",
    "certificate",
    "registration",
    "hearing",
    "publish",
    "procedure",
    "within",
)
APPEAL_TERMS = ("appeal", "revision", "review", "reference", "tribunal", "court")
PENALTY_TERMS = ("penalty", "fine", "punishable", "offence", "stop", "revoke", "recovery")


class SearchError(Exception):
    """User-facing error for invalid search setup or input."""


def positive_int(value):
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError("must be an integer") from exc
    if parsed < 1:
        raise ValueError("must be at least 1")
    return parsed


def make_fts_query(q):
    q = q.strip()
    terms = re.findall(r"[A-Za-z][A-Za-z0-9_\-]{2,}|[0-9]{1,3}[A-Za-z\-]*|[\u0900-\u097F]{2,}", q)
    terms = [t for t in terms if t.lower() not in STOP]
    if not terms:
        terms = re.findall(r"\S+", q)
    terms = [re.sub(r"[^\w\u0900-\u097F-]", "", t) for t in terms][:20]
    return " OR ".join([f'"{t}"' for t in terms if t])


def make_like_terms(q):
    terms = re.findall(r"[\w\u0900-\u097F-]+", q)
    return [t for t in terms if t.lower() not in STOP][:8]


def connect_database(db=DEFAULT_DB):
    db_path = Path(db)
    if not db_path.exists():
        raise SearchError(f"database not found: {db_path}")

    try:
        con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise SearchError(f"could not open database: {db_path}") from exc

    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')").fetchall()
    except sqlite3.Error as exc:
        con.close()
        raise SearchError(f"could not inspect database schema: {db_path}") from exc

    tables = {row["name"] for row in rows}
    missing = sorted(REQUIRED_TABLES - tables)
    if missing:
        con.close()
        raise SearchError(f"database is missing required table(s): {', '.join(missing)}")

    return con


def get_filter_options(db=DEFAULT_DB):
    con = connect_database(db)
    try:
        acts = [
            row["act_name"]
            for row in con.execute(
                "SELECT DISTINCT act_name FROM chunks WHERE act_name IS NOT NULL AND act_name != '' ORDER BY act_name"
            )
        ]
        sections = [
            row["section"]
            for row in con.execute(
                "SELECT DISTINCT section FROM chunks WHERE section IS NOT NULL AND section != '' ORDER BY section"
            )
        ]
        classifications = sorted(
            {
                part.strip()
                for row in con.execute(
                    "SELECT DISTINCT classification FROM chunks WHERE classification IS NOT NULL AND classification != ''"
                )
                for part in row["classification"].split(";")
                if part.strip()
            }
        )
    finally:
        con.close()
    return {"acts": acts, "sections": sections, "classifications": classifications}


def _filter_sql(act=None, classification=None, section=None):
    clauses = []
    params = []
    if act:
        clauses.append("c.act_name = ?")
        params.append(act)
    if classification:
        clauses.append("c.classification LIKE ?")
        params.append(f"%{classification}%")
    if section:
        clauses.append("c.section = ?")
        params.append(section)
    return clauses, params


def _fallback_filter_sql(act=None, classification=None, section=None):
    clauses = []
    params = []
    if act:
        clauses.append("act_name = ?")
        params.append(act)
    if classification:
        clauses.append("classification LIKE ?")
        params.append(f"%{classification}%")
    if section:
        clauses.append("section = ?")
        params.append(section)
    return clauses, params


def search(db, query, top=10, act=None, classification=None, section=None):
    query = query.strip()
    if not query:
        raise SearchError("query cannot be empty")
    top = positive_int(top)

    con = connect_database(db)
    cur = con.cursor()
    fts = make_fts_query(query)
    rows = []
    if fts:
        filters, filter_params = _filter_sql(act=act, classification=classification, section=section)
        where = " AND ".join(["chunks_fts MATCH ?"] + filters)
        sql = f"""
        SELECT c.*, bm25(chunks_fts, 5.0, 2.0, 4.0, 4.0, 1.0, 1.5) AS score
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.rowid
        WHERE {where}
        ORDER BY score LIMIT ?
        """
        try:
            rows = cur.execute(sql, [fts] + filter_params + [top]).fetchall()
        except sqlite3.OperationalError:
            rows = []
    if not rows:
        like_terms = make_like_terms(query)
        if like_terms:
            filters, filter_params = _fallback_filter_sql(
                act=act, classification=classification, section=section
            )
            like_clauses = []
            like_params = []
            for term in like_terms:
                like = f"%{term}%"
                like_clauses.append(
                    "(text LIKE ? OR heading LIKE ? OR act_name LIKE ? OR keywords LIKE ?)"
                )
                like_params.extend([like, like, like, like])
            where_parts = [f"({' OR '.join(like_clauses)})"] + filters
            rows = cur.execute(
                f"SELECT *, 0 as score FROM chunks WHERE {' AND '.join(where_parts)} LIMIT ?",
                like_params + filter_params + [top],
            ).fetchall()
    con.close()
    return rows


def row_citation(row):
    parts = [row["act_name"]]
    if row["chapter"]:
        parts.append(row["chapter"])
    if row["section"]:
        parts.append(f"Section {row['section']}")
    if row["heading"]:
        parts.append(row["heading"])
    parts.append(f"chunk {row['chunk_id']}")
    return " | ".join(parts)


def compact_text(text, limit=360):
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _matching_sentences(rows, terms, limit=4):
    matches = []
    for row in rows:
        text = re.sub(r"\s+", " ", row["text"] or "")
        sentences = re.split(r"(?<=[.;:])\s+", text)
        for sentence in sentences:
            lowered = sentence.lower()
            if any(term in lowered for term in terms):
                matches.append(
                    {
                        "citation": row_citation(row),
                        "text": compact_text(sentence, 300),
                    }
                )
                break
        if len(matches) >= limit:
            break
    return matches


def confidence_for(rows):
    if not rows:
        return "Low", "No retrieved section supports an answer."
    direct_hits = sum(
        1
        for row in rows[:5]
        if any(
            label in (row["classification"] or "")
            for label in ("power/authority", "procedure/process", "appeal/forum", "penalty/enforcement")
        )
    )
    if direct_hits >= 3:
        return "High", "Several top retrieved chunks are classified as authority, procedure, appeal, or enforcement material."
    if direct_hits >= 1:
        return "Medium", "At least one top retrieved chunk is classified as directly relevant, but the answer may need more rules or facts."
    return "Low", "The retrieved chunks are mostly general text and should be treated as leads, not a complete answer."


def build_reference_answer(query, rows):
    rows = list(rows)
    confidence, confidence_reason = confidence_for(rows)
    if not rows:
        return {
            "direct_answer": "No cited answer can be given from the current index.",
            "legal_basis": [],
            "who_has_power": [],
            "procedure": [],
            "documents": [],
            "appeal_forum": [],
            "penalty_risk": [],
            "confidence": confidence,
            "confidence_reason": confidence_reason,
        }

    top_basis = [
        {"citation": row_citation(row), "quote": compact_text(row["text"], 420)}
        for row in rows[:5]
    ]
    authority = _matching_sentences(rows, AUTHORITY_TERMS)
    procedure = _matching_sentences(rows, PROCEDURE_TERMS)
    appeal = _matching_sentences(rows, APPEAL_TERMS)
    penalty = _matching_sentences(rows, PENALTY_TERMS)
    documents = _matching_sentences(rows, ("document", "certificate", "map", "plan", "noc", "deed", "agreement"))

    authority_names = []
    for hit in authority:
        for name in re.findall(
            r"\b(?:State Government|Collector|Municipality|Chief Municipal Officer|Commissioner|Board of Revenue|Authority|Tribunal|Court|competent authority)\b",
            hit["text"],
            flags=re.IGNORECASE,
        ):
            normalized = " ".join(part.capitalize() for part in name.split())
            if normalized not in authority_names:
                authority_names.append(normalized)

    top_row = rows[0]
    top_quote = compact_text(top_row["text"], 260)
    if authority_names and "power/authority" in (top_row["classification"] or ""):
        direct = f"Based on the retrieved provisions for '{query}', the relevant authority appears to include: {', '.join(authority_names[:5])}."
    else:
        direct = (
            f"The strongest retrieved provision is {row_citation(top_row)}. It states: {top_quote} "
            "Use the supporting blocks below for authority, procedure, appeal, and risk only where those details are found in retrieved chunks."
        )

    return {
        "direct_answer": direct,
        "legal_basis": top_basis,
        "who_has_power": authority,
        "procedure": procedure,
        "documents": documents,
        "appeal_forum": appeal,
        "penalty_risk": penalty,
        "confidence": confidence,
        "confidence_reason": confidence_reason,
    }
