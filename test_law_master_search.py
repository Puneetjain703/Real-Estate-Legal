import tempfile
import unittest
import shutil
from unittest import mock
from pathlib import Path

import build_master_tables
import legal_search_core as core
import openai_answer


class LawMasterSearchTests(unittest.TestCase):
    def test_unquoted_query_terms_are_sanitized_for_fts(self):
        query = core.make_fts_query("who can approve building permission?")

        self.assertEqual(query, '"approve" OR "building" OR "permission"')

    def test_known_query_returns_expected_act(self):
        rows = core.search(
            core.DEFAULT_DB,
            "promoter take advance without agreement for sale",
            top=1,
        )

        self.assertEqual(len(rows), 1)
        self.assertIn("Real Estate", rows[0]["act_name"])
        self.assertEqual(rows[0]["section"], "13")

    def test_empty_query_is_rejected(self):
        with self.assertRaisesRegex(core.SearchError, "query cannot be empty"):
            core.search(core.DEFAULT_DB, "   ")

    def test_missing_database_is_rejected_without_creating_file(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "missing.sqlite"

            with self.assertRaisesRegex(core.SearchError, "database not found"):
                core.search(db_path, "test")

            self.assertFalse(db_path.exists())

    def test_filters_limit_results(self):
        rows = core.search(
            core.DEFAULT_DB,
            "promoter agreement sale",
            top=5,
            classification="procedure/process",
        )

        self.assertGreaterEqual(len(rows), 1)
        self.assertTrue(all("procedure/process" in row["classification"] for row in rows))

    def test_reference_answer_uses_citations_and_confidence(self):
        rows = core.search(core.DEFAULT_DB, "promoter take advance agreement sale", top=3)
        answer = core.build_reference_answer("promoter take advance agreement sale", rows)

        self.assertIn("direct_answer", answer)
        self.assertIn(answer["confidence"], {"High", "Medium", "Low"})
        self.assertGreaterEqual(len(answer["legal_basis"]), 1)
        self.assertIn("chunk", answer["legal_basis"][0]["citation"])

    def test_master_tables_can_be_derived(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_copy = Path(tmp_dir) / "index.sqlite"
            shutil.copy(core.DEFAULT_DB, db_copy)

            counts = build_master_tables.rebuild_master_tables(db_copy)

            self.assertGreaterEqual(counts["laws"], 1)
            self.assertEqual(counts["sections"], 1798)
            self.assertGreaterEqual(counts["authorities"], 1)
            self.assertGreaterEqual(counts["procedures"], 1)

    def test_openai_prompt_contains_retrieved_citations(self):
        rows = core.search(core.DEFAULT_DB, "promoter advance agreement", top=2)
        prompt = openai_answer.build_prompt("promoter advance agreement", rows)

        self.assertIn("Retrieved legal chunks", prompt)
        self.assertIn("[1]", prompt)
        self.assertIn("chunk", prompt)
        self.assertIn("Do not add legal facts", prompt)

    def test_openai_answer_requires_api_key(self):
        rows = core.search(core.DEFAULT_DB, "promoter advance agreement", top=1)

        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(openai_answer.OpenAIAnswerError, "OPENAI_API_KEY"):
                openai_answer.generate_digestible_answer("promoter advance agreement", rows)


if __name__ == "__main__":
    unittest.main()
