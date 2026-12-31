"""Tests del ledger SQLite WAL y migración legacy de scripts/learning.py."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "learning.py"
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")


@contextmanager
def loaded_module(state_dir: Path, legacy_dir: Path) -> Iterator[object]:
    env = {
        "LEARNING_STATE_DIR": str(state_dir),
        "LEARNING_LEGACY_EVIDENCE_DIR": str(legacy_dir),
    }
    old = os.environ.copy()
    try:
        os.environ.update(env)
        spec = importlib.util.spec_from_file_location(
            f"learning_under_test_{uuid.uuid4().hex}", SCRIPT
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        yield module
    finally:
        os.environ.clear()
        os.environ.update(old)


def cli_env(xdg: Path, legacy: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("LEARNING_STATE_DIR", None)
    env["XDG_DATA_HOME"] = str(xdg)
    env["LEARNING_LEGACY_EVIDENCE_DIR"] = str(legacy)
    return env


def run_cli(
    args: list[str], env: dict[str, str], check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


LEGACY_ROW = {
    "ts": "2026-12-03T20:10",
    "concept": "go.hello-world",
    "kind": "retrieval",
    "conf_pre": 4,
    "hints": 0,
    "result": "pass",
    "next_review": "2026-12-10",
    "artifact": "learning-go/01-hello-world/hello.go",
    "transcript": "sessions/2026-12-03.md#t2",
    "note": "confundí ángulo con longitud",
}


class LearningLedgerTests(unittest.TestCase):
    def test_close_uses_sqlite_wal_uuid7_and_full_utc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_home = tmp_path / "xdg"
            empty_legacy = tmp_path / "no-legacy"
            env = cli_env(data_home, empty_legacy)
            cmd = [
                "close",
                "--concept",
                "go.hello-world",
                "--kind",
                "retrieval",
                "--result",
                "pass",
                "--hints",
                "0",
                "--conf-pre",
                "4",
            ]
            rows = [json.loads(run_cli(cmd, env).stdout) for _ in range(2)]
            self.assertEqual(len({row["id"] for row in rows}), 2)
            for row in rows:
                self.assertEqual(uuid.UUID(row["id"]).version, 7)
                self.assertRegex(row["ts"], TS_RE)
                self.assertTrue(row["ts"].endswith("Z"))

            ledger = data_home / "learning-path" / "evidence" / "ledger.db"
            self.assertTrue(ledger.exists())
            self.assertFalse(ledger.resolve().is_relative_to(REPO.resolve()))
            with sqlite3.connect(ledger) as conn:
                mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
                count = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
            self.assertEqual(mode.lower(), "wal")
            self.assertEqual(count, 2)

    def test_migrate_legacy_jsonl_is_idempotent_and_normalizes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "legacy-evidence"
            source.mkdir()
            (source / "2026-12.jsonl").write_text(
                json.dumps(LEGACY_ROW, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            with loaded_module(tmp_path / "state", tmp_path / "no-legacy") as module:
                with module.open_ledger() as conn:
                    first = module.migrate_legacy_evidence(conn, source)
                    second = module.migrate_legacy_evidence(conn, source)
                self.assertEqual(first, 1)
                self.assertEqual(second, 0)
                rows = module.load_evidence()
                self.assertEqual(len(rows), 1)
                row = rows[0]
                self.assertEqual(uuid.UUID(row["id"]).version, 5)
                self.assertRegex(row["ts"], TS_RE)
                self.assertEqual(row["concept"], "go.hello-world")
                self.assertEqual(row["note"], "confundí ángulo con longitud")
                self.assertEqual(row["next_review"], "2026-12-10")

    def test_close_with_legacy_present_migrates_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_home = tmp_path / "xdg"
            legacy = tmp_path / "legacy"
            legacy.mkdir()
            (legacy / "2026-12.jsonl").write_text(
                json.dumps(LEGACY_ROW, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            env = cli_env(data_home, legacy)
            close = [
                "close",
                "--concept",
                "go.hello-world",
                "--kind",
                "explain",
                "--result",
                "pass",
                "--hints",
                "0",
            ]
            run_cli(close, env)
            run_cli(["status"], env)
            run_cli(close, env)
            self.assertIn("✓ curriculum", run_cli(["check"], env).stdout)
            ledger = data_home / "learning-path" / "evidence" / "ledger.db"
            with sqlite3.connect(ledger) as conn:
                rows = conn.execute("SELECT id, ts FROM evidence ORDER BY ts, id").fetchall()
            self.assertEqual(len(rows), 3)
            legacy_rows = [row for row in rows if uuid.UUID(row[0]).version == 5]
            new_rows = [row for row in rows if uuid.UUID(row[0]).version == 7]
            self.assertEqual(len(legacy_rows), 1)
            self.assertEqual(len(new_rows), 2)
            self.assertRegex(legacy_rows[0][1], TS_RE)

    def test_check_readonly_does_not_create_state_and_validates_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_home = tmp_path / "xdg"
            legacy = tmp_path / "legacy"
            legacy.mkdir()
            (legacy / "2026-12.jsonl").write_text(
                json.dumps(LEGACY_ROW, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            env = cli_env(data_home, legacy)
            result = run_cli(["check"], env)
            self.assertIn("✓ curriculum", result.stdout)
            self.assertFalse((data_home / "learning-path").exists())

    def test_invalid_legacy_is_reported_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_home = tmp_path / "xdg"
            legacy = tmp_path / "legacy"
            legacy.mkdir()
            (legacy / "2026-12.jsonl").write_text("{not json\n", encoding="utf-8")
            env = cli_env(data_home, legacy)
            result = run_cli(["close", "--concept", "c", "--kind", "retrieval", "--result", "pass"], env, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertIn("✗", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_state_dir_override_stays_outside_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            with loaded_module(state, Path(tmp) / "no-legacy") as module:
                self.assertEqual(module.STATE_DIR, state)
                self.assertFalse(module.STATE_DIR.resolve().is_relative_to(REPO.resolve()))


if __name__ == "__main__":
    unittest.main()
