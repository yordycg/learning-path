"""Tests herméticos del consumo de template-learn v0.2 en learning-path."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VENDOR = REPO / "vendor" / "template-learn"
LEARNING = VENDOR / "scripts" / "learning.py"
BACKUP = VENDOR / "scripts" / "backup.sh"
REPO_NAME = "01-dev/learning-path"
PINNED_SHA = "c7a3a7a8f6c629242e070f000a018491a1a01f75"
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def clean_env(tmp: Path, root: Path) -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        "LEARNING_ROOT",
        "LEARNING_STATE_DIR",
        "LEARNING_REPO",
        "LEARNING_LEGACY_EVIDENCE_DIR",
        "XDG_DATA_HOME",
        "SPOKE",
        "GIT_DIR",
        "GIT_WORK_TREE",
    ):
        env.pop(key, None)
    home = tmp / "home"
    xdg = tmp / "xdg"
    tmpdir = tmp / "tmp"
    for path in (home, xdg, tmpdir):
        path.mkdir(exist_ok=True)
    env["HOME"] = str(home)
    env["XDG_DATA_HOME"] = str(xdg)
    env["TMPDIR"] = str(tmpdir)
    env["LEARNING_ROOT"] = str(root)
    env["LEARNING_REPO"] = REPO_NAME
    return env


def write_fixture(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO / "curriculum.yaml", root / "curriculum.yaml")
    (root / "docs").mkdir(exist_ok=True)
    shutil.copy2(REPO / "docs" / "tasks.md", root / "docs" / "tasks.md")
    shutil.copy2(REPO / ".gitignore", root / ".gitignore")


def run_cli(
    args: list[str],
    env: dict[str, str],
    cwd: Path,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LEARNING), *args],
        env=env,
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
    )


class TemplateConsumptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="lp-test-")
        self.tmp = Path(self._tmp.name)
        self.cwd = self.tmp / "outside-cwd"
        self.cwd.mkdir()
        self.root = self.tmp / "repo-fixture"
        write_fixture(self.root)
        self.env = clean_env(self.tmp, self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_vendor_submodule_pinned_to_v020_and_local_scripts_removed(self) -> None:
        self.assertTrue(LEARNING.is_file(), LEARNING)
        self.assertTrue(BACKUP.is_file(), BACKUP)
        self.assertEqual((VENDOR / "VERSION").read_text(encoding="utf-8").strip(), "0.2.0")
        gitmodules = (REPO / ".gitmodules").read_text(encoding="utf-8")
        self.assertIn("https://github.com/yordycg/template-learn.git", gitmodules)
        submodule_head = subprocess.check_output(
            ["git", "-C", str(VENDOR), "rev-parse", "HEAD"], text=True
        ).strip()
        self.assertEqual(submodule_head, PINNED_SHA)
        self.assertEqual(
            subprocess.check_output(
                ["git", "-C", str(VENDOR), "describe", "--tags", "--exact-match"],
                text=True,
            ).strip(),
            "v0.2.0",
        )
        self.assertFalse((REPO / "scripts" / "learning.py").exists())
        self.assertFalse((REPO / "scripts" / "backup.sh").exists())
        policy = (REPO / ".agents" / "policy.yml").read_text(encoding="utf-8")
        self.assertIn("vendor/template-learn/scripts/learning.py check", policy)
        self.assertIn("git submodule update --init --recursive --quiet", policy)
        self.assertIn("merge_checks:", policy)
        self.assertNotIn("scripts/learning.py", policy.replace(
            "vendor/template-learn/scripts/learning.py", ""
        ))
        justfile = (REPO / "Justfile").read_text(encoding="utf-8")
        self.assertIn('LEARNING_ROOT="$PWD"', justfile)
        self.assertIn("vendor/template-learn/scripts/learning.py", justfile)
        self.assertIn("vendor/template-learn/scripts/backup.sh", justfile)

    def test_state_dir_and_check_readonly_use_repo_ledger_path(self) -> None:
        state = run_cli(["state-dir"], self.env, self.cwd)
        self.assertEqual(
            Path(state.stdout.strip()),
            self.tmp / "xdg" / "learning" / REPO_NAME,
        )
        result = run_cli(["check"], self.env, self.cwd)
        self.assertIn("✓ curriculum (3 conceptos)", result.stdout)
        self.assertFalse((self.tmp / "xdg" / "learning" / REPO_NAME).exists())

    def test_check_accepts_repo_v02_curriculum(self) -> None:
        env = clean_env(self.tmp, REPO)
        result = run_cli(["check"], env, self.cwd)
        self.assertIn("✓ curriculum (3 conceptos)", result.stdout)

    def test_close_uses_v02_schema_wal_uuid7_and_ms_utc(self) -> None:
        cmd = [
            "close",
            "--concept",
            "go.hello-world",
            "--kind",
            "recall",
            "--result",
            "pass",
            "--hints",
            "0",
            "--conf-pre",
            "4",
        ]
        rows = [json.loads(run_cli(cmd, self.env, self.cwd).stdout) for _ in range(2)]
        self.assertEqual(len({row["id"] for row in rows}), 2)
        for row in rows:
            self.assertEqual(uuid.UUID(row["id"]).version, 7)
            self.assertRegex(row["ts"], TS_RE)
            self.assertTrue(row["ts"].endswith("Z"))

        ledger = self.tmp / "xdg" / "learning" / REPO_NAME / "ledger.db"
        self.assertTrue(ledger.exists())
        self.assertFalse(ledger.resolve().is_relative_to(REPO.resolve()))
        with sqlite3.connect(ledger) as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            count = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")
        self.assertEqual(count, 2)
        for name in ("context.md", "status.md", "session-log.md"):
            text = (self.root / name).read_text(encoding="utf-8")
            self.assertIn("No editar a mano", text)
        self.assertLessEqual(
            len((self.root / "context.md").read_text(encoding="utf-8").splitlines()),
            40,
        )
        self.assertIn("✓ curriculum", run_cli(["check"], self.env, self.cwd).stdout)

    def test_schema_rejects_legacy_kinds_and_v1_curriculum(self) -> None:
        legacy_close = run_cli(
            [
                "close",
                "--concept",
                "go.hello-world",
                "--kind",
                "retrieval",
                "--result",
                "pass",
            ],
            self.env,
            self.cwd,
            check=False,
        )
        self.assertNotEqual(legacy_close.returncode, 0)

        legacy_curriculum = """version: 1
goal: "legacy"
lane: drill
pack: language
concepts:
  - id: go.hello-world
    title: "Hello world con tests"
    tier: core
    requires: []
    sources:
      - ref: SRC-GO-001
        loc: "Learn Go with Tests, cap. 1"
    lane: drill
    check: "true"
    mastery:
      retrieval: true
      explain: true
      transfer: true
"""
        (self.root / "curriculum.yaml").write_text(legacy_curriculum, encoding="utf-8")
        result = run_cli(["check"], self.env, self.cwd, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("falta definition", result.stdout)

    def _stub_bin(self) -> Path:
        stub = self.tmp / "bin"
        stub.mkdir(exist_ok=True)
        hostname = stub / "hostname"
        hostname.write_text("#!/usr/bin/env bash\necho nodo1\n", encoding="utf-8")
        hostname.chmod(0o755)
        rsync = stub / "rsync"
        rsync.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            'src="${@: -2:1}"\n'
            'dst="${@: -1}"\n'
            'mkdir -p "$dst"\n'
            'cp -a "$src"/. "$dst"/\n',
            encoding="utf-8",
        )
        rsync.chmod(0o755)
        return stub

    def test_due_status_context_session_and_backup_flows(self) -> None:
        close = run_cli(
            [
                "close",
                "--concept",
                "go.integers",
                "--kind",
                "apply",
                "--result",
                "pass",
                "--hints",
                "0",
                "--next-review",
                "2000-01-01",
            ],
            self.env,
            self.cwd,
        )
        self.assertEqual(json.loads(close.stdout)["kind"], "apply")
        due = run_cli(["due"], self.env, self.cwd)
        self.assertIn("go.integers", due.stdout)
        status = run_cli(["status"], self.env, self.cwd)
        self.assertIn("Control de adaptación del core", status.stdout)
        session = run_cli(
            ["session", "--note", "cierre de prueba"], self.env, self.cwd
        )
        self.assertIn("cierre de prueba", session.stdout)
        context = run_cli(["context"], self.env, self.cwd)
        self.assertIn("context.md", context.stdout)
        self.assertIn("status.md", context.stdout)
        self.assertIn("session-log.md", context.stdout)

        stub = self._stub_bin()
        backup_env = {
            **self.env,
            "PATH": f"{stub}:{self.env['PATH']}",
            "SPOKE": "learning-path",
        }
        backup = subprocess.run(
            ["bash", str(BACKUP)],
            env=backup_env,
            cwd=self.cwd,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("backup local", backup.stdout)
        backed_up = (
            self.tmp / "home" / "backups" / "learning" / "learning-path" / "ledger.db"
        )
        self.assertTrue(backed_up.exists())
        with sqlite3.connect(backed_up) as conn:
            evidence = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
            sessions = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        self.assertEqual(evidence, 1)
        self.assertEqual(sessions, 1)


if __name__ == "__main__":
    unittest.main()
