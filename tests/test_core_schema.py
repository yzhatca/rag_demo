"""Database schema validation tests."""

from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parent.parent


class CoreSchemaTests(unittest.TestCase):
    """Validate that the starter SQL schema covers the planned core tables."""

    def test_schema_contains_required_tables(self) -> None:
        """Ensure the SQL starter includes every architecture table."""

        schema_sql = (REPO_ROOT / "infra" / "sql" / "001_core_schema.sql").read_text(
            encoding="utf-8"
        )
        expected_tables = [
            "documents",
            "document_versions",
            "chunks",
            "chunk_embeddings",
            "ingestion_jobs",
            "query_logs",
            "query_traces",
            "eval_runs",
            "feature_flags",
        ]
        for table_name in expected_tables:
            self.assertIn(table_name, schema_sql)


if __name__ == "__main__":
    unittest.main()

