"""Tests for repository-local environment loading."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.env import load_local_env


class EnvLoaderTests(unittest.TestCase):
    """Validate local ``.env`` loading for harness scripts."""

    def test_env_files_are_loaded_with_expected_precedence(self) -> None:
        """Ensure ``.env.local`` overrides ``.env`` while shell env wins overall."""

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        repo_root = Path(temp_dir.name)
        (repo_root / ".env").write_text(
            "FOO=from-env\nBAR=\"quoted value\"\nBAZ=from-env\n",
            encoding="utf-8",
        )
        (repo_root / ".env.local").write_text(
            "FOO=from-local\nQUX=from-local\n",
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"BAZ": "from-shell"}, clear=True):
            applied = load_local_env(repo_root)
            self.assertEqual(os.environ["FOO"], "from-local")
            self.assertEqual(os.environ["BAR"], "quoted value")
            self.assertEqual(os.environ["BAZ"], "from-shell")
            self.assertEqual(os.environ["QUX"], "from-local")
            self.assertEqual(applied["FOO"], "from-local")
            self.assertNotIn("BAZ", applied)


if __name__ == "__main__":
    unittest.main()
