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

    def test_eval_and_flag_tables_capture_story_s008_fields(self) -> None:
        """Ensure eval runs and feature flags store the fields required by S008."""

        schema_sql = (REPO_ROOT / "infra" / "sql" / "001_core_schema.sql").read_text(
            encoding="utf-8"
        )
        self.assertIn("scenario_outcomes JSONB", schema_sql)
        self.assertIn("trace_context JSONB", schema_sql)
        self.assertIn("current_enabled BOOLEAN", schema_sql)
        self.assertIn("owner TEXT NOT NULL", schema_sql)
        self.assertIn("description TEXT NOT NULL", schema_sql)

    def test_chunk_embeddings_capture_story_s010_vector_contract(self) -> None:
        """Ensure chunk embeddings store the 1024-dimension pgvector contract."""

        schema_sql = (REPO_ROOT / "infra" / "sql" / "001_core_schema.sql").read_text(
            encoding="utf-8"
        )
        self.assertIn("embedding vector(1024)", schema_sql)
        self.assertIn("embedding_dimension INTEGER", schema_sql)
        self.assertIn("runtime_backend TEXT", schema_sql)


if __name__ == "__main__":
    unittest.main()
