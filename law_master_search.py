#!/usr/bin/env python3
"""
Rajasthan Law Master Search CLI

Usage:
  python law_master_search.py "who can approve building permission" --top 8
  python law_master_search.py "Section 337 Rajasthan Municipalities Act" --top 10
  python law_master_search.py "occupancy certificate" --classification procedure/process --answer
"""
import argparse
import re
import sys
import textwrap

import legal_search_core as core
import openai_answer


def positive_int_arg(value):
    try:
        return core.positive_int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def print_rows(rows):
    if not rows:
        print("No matches found.")
        return

    for i, row in enumerate(rows, 1):
        print(f"\n[{i}] {row['act_name']} | {row['source_file']}")
        loc = " > ".join(
            [
                x
                for x in [
                    row["chapter"],
                    ("Section " + row["section"] if row["section"] else ""),
                    row["heading"],
                ]
                if x
            ]
        )
        print(loc)
        print("Type:", row["classification"])
        excerpt = re.sub(r"\s+", " ", row["text"]).strip()
        print(textwrap.fill(excerpt[:900] + ("..." if len(excerpt) > 900 else ""), width=110))


def print_answer(query, rows):
    answer = core.build_reference_answer(query, rows)
    print("\nDirect answer")
    print(textwrap.fill(answer["direct_answer"], width=110))

    sections = [
        ("Legal basis", "legal_basis", "quote"),
        ("Who has power / who must act", "who_has_power", "text"),
        ("Procedure", "procedure", "text"),
        ("Documents", "documents", "text"),
        ("Appeal / forum", "appeal_forum", "text"),
        ("Penalty / risk", "penalty_risk", "text"),
    ]
    for title, key, text_key in sections:
        print(f"\n{title}")
        items = answer[key]
        if not items:
            print("Not found in retrieved chunks.")
            continue
        for item in items:
            print(f"- {item['citation']}")
            print(textwrap.fill(item[text_key], width=106, initial_indent="  ", subsequent_indent="  "))

    print("\nConfidence")
    print(f"{answer['confidence']}: {answer['confidence_reason']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("query", nargs="+", help="search query; quotes are optional")
    parser.add_argument("--db", default=str(core.DEFAULT_DB))
    parser.add_argument("--top", type=positive_int_arg, default=8)
    parser.add_argument("--act", help="exact act-name filter")
    parser.add_argument("--classification", help="filter such as power/authority, procedure/process, appeal/forum")
    parser.add_argument("--section", help="exact section/rule/article number filter")
    parser.add_argument("--answer", action="store_true", help="print structured cited answer after results")
    parser.add_argument("--ai-answer", action="store_true", help="print a friendlier OpenAI answer from retrieved chunks")
    parser.add_argument("--model", default=openai_answer.model_name(), help="OpenAI model for --ai-answer")
    args = parser.parse_args()

    query = " ".join(args.query)
    try:
        rows = core.search(
            args.db,
            query,
            args.top,
            act=args.act,
            classification=args.classification,
            section=args.section,
        )
    except core.SearchError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print_rows(rows)
    if args.answer:
        print_answer(query, rows)
    if args.ai_answer:
        try:
            friendly_answer = openai_answer.generate_digestible_answer(query, rows, model=args.model)
        except openai_answer.OpenAIAnswerError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print("\nFriendly AI answer")
        print(friendly_answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
