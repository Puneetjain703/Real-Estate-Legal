#!/usr/bin/env python3
"""Derive starter master legal tables from the chunk index."""
import argparse
import re
import sqlite3
from pathlib import Path

import legal_search_core as core


def slugify(value):
    value = re.sub(r"[^A-Za-z0-9]+", "_", value.lower()).strip("_")
    return value or "unknown"


def connect_writable(db_path):
    path = Path(db_path)
    if not path.exists():
        raise core.SearchError(f"database not found: {path}")
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


def rebuild_master_tables(db_path=core.DEFAULT_DB):
    con = connect_writable(db_path)
    cur = con.cursor()

    cur.executescript(
        """
        DROP TABLE IF EXISTS laws;
        DROP TABLE IF EXISTS sections;
        DROP TABLE IF EXISTS definitions;
        DROP TABLE IF EXISTS authorities;
        DROP TABLE IF EXISTS procedures;
        DROP TABLE IF EXISTS appeals;
        DROP TABLE IF EXISTS penalties;
        DROP TABLE IF EXISTS checklists;
        DROP TABLE IF EXISTS conflicts;

        CREATE TABLE laws (
            law_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            jurisdiction TEXT,
            source_url TEXT,
            official_status TEXT,
            version_date TEXT
        );

        CREATE TABLE sections (
            section_id TEXT PRIMARY KEY,
            law_id TEXT NOT NULL,
            chapter TEXT,
            section_no TEXT,
            heading TEXT,
            full_text TEXT,
            chunk_id TEXT UNIQUE,
            FOREIGN KEY (law_id) REFERENCES laws(law_id)
        );

        CREATE TABLE definitions (
            definition_id INTEGER PRIMARY KEY AUTOINCREMENT,
            term TEXT,
            law_id TEXT,
            section_no TEXT,
            definition_text TEXT,
            chunk_id TEXT,
            FOREIGN KEY (law_id) REFERENCES laws(law_id)
        );

        CREATE TABLE authorities (
            authority_id INTEGER PRIMARY KEY AUTOINCREMENT,
            authority_name TEXT,
            law_id TEXT,
            section_no TEXT,
            power_text TEXT,
            chunk_id TEXT,
            FOREIGN KEY (law_id) REFERENCES laws(law_id)
        );

        CREATE TABLE procedures (
            procedure_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task TEXT,
            applicable_law TEXT,
            steps TEXT,
            documents TEXT,
            authority TEXT,
            timeline TEXT,
            fee TEXT,
            output_certificate TEXT,
            chunk_id TEXT
        );

        CREATE TABLE appeals (
            appeal_id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_type TEXT,
            first_appeal_forum TEXT,
            limitation TEXT,
            next_forum TEXT,
            section_no TEXT,
            chunk_id TEXT
        );

        CREATE TABLE penalties (
            penalty_id INTEGER PRIMARY KEY AUTOINCREMENT,
            violation TEXT,
            penalty TEXT,
            officer_forum TEXT,
            section_no TEXT,
            chunk_id TEXT
        );

        CREATE TABLE checklists (
            checklist_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task TEXT,
            document_name TEXT,
            mandatory_status TEXT,
            source_rule TEXT,
            chunk_id TEXT
        );

        CREATE TABLE conflicts (
            conflict_id INTEGER PRIMARY KEY AUTOINCREMENT,
            law_a TEXT,
            law_b TEXT,
            issue TEXT,
            priority_rule TEXT
        );
        """
    )

    laws = cur.execute(
        "SELECT DISTINCT act_name FROM chunks WHERE act_name IS NOT NULL AND act_name != ''"
    ).fetchall()
    law_ids = {}
    for row in laws:
        law_id = slugify(row["act_name"])
        law_ids[row["act_name"]] = law_id
        cur.execute(
            """
            INSERT INTO laws (law_id, name, jurisdiction, source_url, official_status, version_date)
            VALUES (?, ?, 'Rajasthan / India as applicable', NULL, 'unverified uploaded text', NULL)
            """,
            (law_id, row["act_name"]),
        )

    rows = cur.execute("SELECT * FROM chunks ORDER BY id").fetchall()
    for row in rows:
        law_id = law_ids.get(row["act_name"], "unknown")
        cur.execute(
            """
            INSERT INTO sections (section_id, law_id, chapter, section_no, heading, full_text, chunk_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["chunk_id"],
                law_id,
                row["chapter"],
                row["section"],
                row["heading"],
                row["text"],
                row["chunk_id"],
            ),
        )

        text = row["text"] or ""
        heading = row["heading"] or ""
        classification = row["classification"] or ""

        if "definition" in heading.lower() or "means" in text[:900].lower():
            cur.execute(
                """
                INSERT INTO definitions (term, law_id, section_no, definition_text, chunk_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (heading[:180], law_id, row["section"], text, row["chunk_id"]),
            )
        if "power/authority" in classification:
            authority_name = extract_authority_name(text)
            cur.execute(
                """
                INSERT INTO authorities (authority_name, law_id, section_no, power_text, chunk_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (authority_name, law_id, row["section"], text, row["chunk_id"]),
            )
        if "procedure/process" in classification:
            cur.execute(
                """
                INSERT INTO procedures
                    (task, applicable_law, steps, documents, authority, timeline, fee, output_certificate, chunk_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    heading[:220],
                    row["act_name"],
                    text,
                    extract_terms(text, ("document", "certificate", "map", "plan", "noc", "agreement")),
                    extract_authority_name(text),
                    extract_terms(text, ("day", "month", "year", "within")),
                    extract_terms(text, ("fee", "charge", "tax", "duty", "rupees")),
                    extract_terms(text, ("certificate", "permission", "registration", "approval")),
                    row["chunk_id"],
                ),
            )
        if "appeal/forum" in classification:
            cur.execute(
                """
                INSERT INTO appeals (order_type, first_appeal_forum, limitation, next_forum, section_no, chunk_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    heading[:220],
                    extract_authority_name(text),
                    extract_terms(text, ("day", "month", "year", "within")),
                    extract_terms(text, ("tribunal", "court", "board", "government")),
                    row["section"],
                    row["chunk_id"],
                ),
            )
        if "penalty/enforcement" in classification:
            cur.execute(
                """
                INSERT INTO penalties (violation, penalty, officer_forum, section_no, chunk_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    heading[:220],
                    extract_terms(text, ("penalty", "fine", "punishable", "offence", "recovery")),
                    extract_authority_name(text),
                    row["section"],
                    row["chunk_id"],
                ),
            )
        checklist_terms = extract_terms(text, ("document", "certificate", "map", "plan", "noc", "agreement"))
        if checklist_terms:
            cur.execute(
                """
                INSERT INTO checklists (task, document_name, mandatory_status, source_rule, chunk_id)
                VALUES (?, ?, 'candidate', ?, ?)
                """,
                (heading[:220], checklist_terms, row["section"], row["chunk_id"]),
            )

    con.commit()
    counts = {
        table: cur.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        for table in (
            "laws",
            "sections",
            "definitions",
            "authorities",
            "procedures",
            "appeals",
            "penalties",
            "checklists",
            "conflicts",
        )
    }
    con.close()
    return counts


def extract_authority_name(text):
    match = re.search(
        r"\b(State Government|Collector|Municipality|Chief Municipal Officer|Commissioner|Board of Revenue|Authority|Tribunal|Court|competent authority)\b",
        text or "",
        flags=re.IGNORECASE,
    )
    if not match:
        return "candidate authority"
    return " ".join(part.capitalize() for part in match.group(1).split())


def extract_terms(text, needles):
    text = re.sub(r"\s+", " ", text or "").strip()
    lowered = text.lower()
    if not any(needle in lowered for needle in needles):
        return ""
    sentences = re.split(r"(?<=[.;:])\s+", text)
    matches = [
        sentence
        for sentence in sentences
        if any(needle in sentence.lower() for needle in needles)
    ]
    return " ".join(matches[:2])[:700]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(core.DEFAULT_DB))
    args = parser.parse_args()
    try:
        counts = rebuild_master_tables(args.db)
    except core.SearchError as exc:
        print(f"Error: {exc}")
        return 1
    for table, count in counts.items():
        print(f"{table}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
