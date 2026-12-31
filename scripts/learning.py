#!/usr/bin/env python3
"""Ledger mínimo del piloto template-learn v2.

El estado vive fuera del working tree, en
`${LEARNING_STATE_DIR:-${XDG_DATA_HOME:-~/.local/share}/learning-path}`.
El ledger es SQLite en modo WAL con IDs UUIDv7 y timestamps UTC completos.

Sin dependencias externas obligatorias: usa PyYAML si está, si no `yq`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
CURRICULUM = ROOT / "curriculum.yaml"
CONTEXT = ROOT / "context.md"
APP_NAME = "learning-path"
VALID_KINDS = {"retrieval", "explain", "transfer", "project"}
VALID_RESULTS = {"pass", "partial", "fail"}
VALID_TIERS = {"core", "support", "edge"}
VALID_LANES = {"drill", "track", "capstone", "exam"}
FULL_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")

LEGACY_NAMESPACE = uuid.UUID("2a9f5a0e-6d1b-4d4b-9f77-6a6a0f0e2b45")


class LegacyEvidenceError(ValueError):
    """Error legible al leer evidencia legacy `evidence/*.jsonl`."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    concept TEXT NOT NULL,
    kind TEXT NOT NULL,
    conf_pre INTEGER,
    hints INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL,
    next_review TEXT,
    artifact TEXT NOT NULL DEFAULT '',
    transcript TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS evidence_concept_kind_ts
    ON evidence (concept, kind, ts, id);
"""


def state_dir() -> Path:
    override = os.environ.get("LEARNING_STATE_DIR")
    if override:
        return Path(override).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / APP_NAME


STATE_DIR = state_dir()
EVIDENCE_DIR = STATE_DIR / "evidence"
LEDGER = EVIDENCE_DIR / "ledger.db"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z"
    )


def normalize_utc(value: str) -> str:
    """Normaliza un timestamp legacy (posiblemente local y sin segundos) a UTC."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return format_utc(parsed)


def uuid7() -> str:
    """UUIDv7 RFC 9562: 48 bits de milisegundos + 74 bits aleatorios."""
    millis = time.time_ns() // 1_000_000
    rand = secrets.randbits(74)
    value = (millis & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76
    value |= ((rand >> 62) & 0xFFF) << 64
    value |= 0b10 << 62
    value |= rand & ((1 << 62) - 1)
    return str(uuid.UUID(int=value))


def legacy_evidence_dir() -> Path:
    override = os.environ.get("LEARNING_LEGACY_EVIDENCE_DIR")
    if override:
        return Path(override).expanduser()
    return ROOT / "evidence"


@contextmanager
def open_ledger() -> Iterator[sqlite3.Connection]:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(LEDGER, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.executescript(SCHEMA)
        migrate_legacy_evidence(conn)
        with conn:
            yield conn
    finally:
        conn.close()


def read_legacy_evidence(source_dir: Path | None = None) -> list[dict]:
    """Lee `evidence/*.jsonl` legacy y los normaliza sin escribir estado."""
    root = source_dir if source_dir is not None else legacy_evidence_dir()
    rows: list[dict] = []
    if not root.exists():
        return rows
    for path in sorted(root.glob("*.jsonl")):
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise LegacyEvidenceError(f"{path}:{lineno}: JSON inválido: {exc}") from exc
            if not isinstance(row, dict):
                raise LegacyEvidenceError(f"{path}:{lineno}: se esperaba un objeto JSON")
            legacy_id = uuid.uuid5(LEGACY_NAMESPACE, f"{path.name}:{lineno}:{raw}")
            ts = row.get("ts", "")
            if ts:
                try:
                    ts = normalize_utc(ts)
                except ValueError as exc:
                    raise LegacyEvidenceError(
                        f"{path}:{lineno}: timestamp inválido: {exc}"
                    ) from exc
            rows.append(
                {
                    "id": str(legacy_id),
                    "ts": ts,
                    "concept": row.get("concept", ""),
                    "kind": row.get("kind", ""),
                    "conf_pre": row.get("conf_pre"),
                    "hints": row.get("hints", 0),
                    "result": row.get("result", ""),
                    "next_review": row.get("next_review"),
                    "artifact": row.get("artifact", "") or "",
                    "transcript": row.get("transcript", "") or "",
                    "note": row.get("note", "") or "",
                }
            )
    return rows


def migrate_legacy_evidence(
    conn: sqlite3.Connection, source_dir: Path | None = None
) -> int:
    """Importa `evidence/*.jsonl` legacy al ledger SQLite.

    Es idempotente: el ID se deriva de forma determinista (UUIDv5) del archivo,
    línea y contenido, de modo que re-ejecutar no duplica filas.
    """
    inserted = 0
    for row in read_legacy_evidence(source_dir):
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO evidence
                (id, ts, concept, kind, conf_pre, hints, result,
                 next_review, artifact, transcript, note)
            VALUES
                (:id, :ts, :concept, :kind, :conf_pre, :hints, :result,
                 :next_review, :artifact, :transcript, :note)
            """,
            row,
        )
        inserted += cursor.rowcount
    return inserted


def load_curriculum() -> dict:
    if not CURRICULUM.exists():
        return {"goal": "", "concepts": []}
    text = CURRICULUM.read_text(encoding="utf-8")
    try:
        import yaml

        data = yaml.safe_load(text) or {}
    except Exception:
        raw = subprocess.check_output(
            ["yq", "-o=json", ".", str(CURRICULUM)], text=True
        )
        data = json.loads(raw)
    if isinstance(data, list):
        data = {"concepts": data}
    data.setdefault("concepts", [])
    return data


def load_evidence(readonly: bool = False) -> list[dict]:
    if readonly:
        if not LEDGER.exists():
            return sorted(
                read_legacy_evidence(), key=lambda row: (row.get("ts", ""), row.get("id", ""))
            )
        conn = sqlite3.connect(f"{LEDGER.as_uri()}?mode=ro", uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'evidence'"
            ).fetchone()
            if not table:
                return []
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT id, ts, concept, kind, conf_pre, hints, result, "
                    "next_review, artifact, transcript, note "
                    "FROM evidence ORDER BY ts, id"
                )
            ]
        finally:
            conn.close()
    with open_ledger() as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT id, ts, concept, kind, conf_pre, hints, result, "
                "next_review, artifact, transcript, note "
                "FROM evidence ORDER BY ts, id"
            )
        ]
    return rows


def latest(rows: list[dict]) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for row in rows:
        out[(row.get("concept", ""), row.get("kind", ""))] = row
    return out


def parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def is_mastered(rows: dict[tuple[str, str], dict], concept_id: str) -> bool:
    def ok(kind: str) -> bool:
        row = rows.get((concept_id, kind))
        return bool(row and row.get("result") == "pass" and row.get("hints", 0) == 0)

    return ok("retrieval") and ok("explain") and ok("transfer")


def cmd_close(args: argparse.Namespace) -> int:
    now = utc_now()
    if args.next_review:
        next_review = args.next_review
    elif args.result == "pass" and args.hints == 0:
        next_review = (now.date() + timedelta(days=7)).isoformat()
    else:
        next_review = (now.date() + timedelta(days=1)).isoformat()
    row = {
        "id": uuid7(),
        "ts": format_utc(now),
        "concept": args.concept,
        "kind": args.kind,
        "conf_pre": args.conf_pre,
        "hints": args.hints,
        "result": args.result,
        "next_review": next_review,
        "artifact": args.artifact,
        "transcript": args.transcript,
        "note": args.note,
    }
    with open_ledger() as conn:
        conn.execute(
            """
            INSERT INTO evidence
                (id, ts, concept, kind, conf_pre, hints, result,
                 next_review, artifact, transcript, note)
            VALUES
                (:id, :ts, :concept, :kind, :conf_pre, :hints, :result,
                 :next_review, :artifact, :transcript, :note)
            """,
            row,
        )
    print(json.dumps(row, ensure_ascii=False))
    return 0


def cmd_due(_args: argparse.Namespace) -> int:
    rows = latest(load_evidence())
    today = date.today()
    due = []
    for (concept, kind), row in rows.items():
        day = parse_day(row.get("next_review"))
        if day and day <= today:
            due.append((day, concept, kind, row))
    due.sort()
    if not due:
        print("Sin revisiones vencidas.")
        return 0
    print(f"{'fecha':10}  {'concepto':32}  {'tipo':9}  resultado  pistas")
    for day, concept, kind, row in due:
        print(
            f"{day.isoformat():10}  {concept:32}  {kind:9}  "
            f"{row.get('result', ''):9}  {row.get('hints', '')}"
        )
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    data = load_curriculum()
    concepts = data.get("concepts") or []
    rows = load_evidence()
    latest_rows = latest(rows)
    core = [concept for concept in concepts if concept.get("tier") == "core"]
    mastered = [concept for concept in core if is_mastered(latest_rows, concept.get("id"))]
    mastered_ids = {concept.get("id") for concept in mastered}
    with_evidence = {row.get("concept") for row in rows}
    learning = [
        concept
        for concept in core
        if concept.get("id") in with_evidence and concept.get("id") not in mastered_ids
    ]
    today = date.today()
    due_count = sum(
        1
        for row in latest_rows.values()
        if parse_day(row.get("next_review")) and parse_day(row.get("next_review")) <= today
    )
    next_concept = next(
        (concept for concept in core if concept.get("id") not in mastered_ids), None
    )
    print(f"Goal: {data.get('goal', '—')}")
    print(
        f"Conceptos: {len(concepts)} · core: {len(core)} · "
        f"dominados: {len(mastered)} · en curso: {len(learning)}"
    )
    print(f"Revisiones vencidas: {due_count}")
    if next_concept:
        print(f"Siguiente: {next_concept.get('id')} — {next_concept.get('title', '')}")
    else:
        print("Siguiente: —")
    calibrated = [row for row in rows if isinstance(row.get("conf_pre"), int)]
    if calibrated:
        score = {"pass": 3, "partial": 2, "fail": 1}
        gaps = [
            abs(row["conf_pre"] - score.get(row.get("result"), 2)) for row in calibrated
        ]
        print(f"Calibración media: {sum(gaps) / len(gaps):.2f}")
    if CONTEXT.exists():
        print(f"context.md: {len(CONTEXT.read_text(encoding='utf-8').splitlines())} líneas")
    return 0


def cmd_context(_args: argparse.Namespace) -> int:
    data = load_curriculum()
    concepts = data.get("concepts") or []
    latest_rows = latest(load_evidence())
    today = date.today()
    due = []
    for (concept, kind), row in latest_rows.items():
        day = parse_day(row.get("next_review"))
        if day and day <= today:
            due.append((day, concept, kind))
    due.sort()
    core = [concept for concept in concepts if concept.get("tier") == "core"]
    mastered = {concept.get("id") for concept in core if is_mastered(latest_rows, concept.get("id"))}
    next_concept = next(
        (concept for concept in core if concept.get("id") not in mastered), None
    )
    lines = [
        f"# Context — {ROOT.name}",
        f"> Generado por `just context` el {today.isoformat()}. No editar a mano.",
        "",
        "## Goal",
        data.get("goal", "—"),
        "",
        "## Vencidas",
    ]
    if due:
        lines.extend(f"- {day.isoformat()} · {concept} · {kind}" for day, concept, kind in due[:8])
    else:
        lines.append("- Ninguna")
    lines.extend(["", "## Siguiente"])
    if next_concept:
        lines.append(f"- {next_concept.get('id')} — {next_concept.get('title', '')}")
    else:
        lines.append("- —")
    lines.extend(["", "## Regla", "- Si no hay evidencia, no hay avance.", ""])
    CONTEXT.write_text("\n".join(lines), encoding="utf-8")
    print(f"✓ {CONTEXT.relative_to(ROOT)} ({len(lines)} líneas)")
    return 0


def validate_curriculum(data: dict) -> list[str]:
    errors: list[str] = []
    concepts = data.get("concepts") or []
    if not isinstance(concepts, list):
        return ["curriculum.yaml: concepts debe ser una lista"]
    all_ids = {
        concept.get("id")
        for concept in concepts
        if isinstance(concept, dict) and concept.get("id")
    }
    seen_ids: set[str] = set()
    for index, concept in enumerate(concepts):
        prefix = f"concepto #{index + 1}"
        if not isinstance(concept, dict):
            errors.append(f"{prefix}: debe ser un mapa")
            continue
        concept_id = concept.get("id")
        if not concept_id:
            errors.append(f"{prefix}: falta id")
            continue
        if concept_id in seen_ids:
            errors.append(f"{concept_id}: id duplicado")
        seen_ids.add(concept_id)
        for field in ("title", "tier", "lane", "mastery"):
            if not concept.get(field):
                errors.append(f"{concept_id}: falta {field}")
        if concept.get("tier") not in VALID_TIERS:
            errors.append(f"{concept_id}: tier inválido")
        if concept.get("lane") not in VALID_LANES:
            errors.append(f"{concept_id}: lane inválido")
        for requirement in concept.get("requires") or []:
            if requirement not in all_ids:
                errors.append(f"{concept_id}: prerequisito inexistente {requirement}")
    graph = {
        concept.get("id"): list(concept.get("requires") or [])
        for concept in concepts
        if isinstance(concept, dict) and concept.get("id")
    }
    visiting: set[str] = set()
    done: set[str] = set()

    def visit(node: str, path: list[str]) -> None:
        if node in done:
            return
        if node in visiting:
            errors.append(f"ciclo: {' -> '.join(path + [node])}")
            return
        visiting.add(node)
        for requirement in graph.get(node, []):
            if requirement in graph:
                visit(requirement, path + [node])
        visiting.remove(node)
        done.add(node)

    for node in graph:
        visit(node, [])
    return errors


def validate_evidence() -> list[str]:
    errors: list[str] = []
    try:
        rows = load_evidence(readonly=True)
    except LegacyEvidenceError as exc:
        return [str(exc)]
    for index, row in enumerate(rows, 1):
        label = f"evidence#{index} ({row.get('id', '?')})"
        for field in ("id", "ts", "concept", "kind", "result"):
            if not row.get(field):
                errors.append(f"{label}: falta {field}")
        if row.get("hints") is None:
            errors.append(f"{label}: falta hints")
        elif not isinstance(row.get("hints"), int):
            errors.append(f"{label}: hints debe ser entero")
        raw_id = str(row.get("id", ""))
        try:
            parsed_id = uuid.UUID(raw_id)
        except ValueError:
            errors.append(f"{label}: id no es UUID")
        else:
            # UUIDv5 solo se acepta para evidencia legacy migrada (ID determinista).
            if parsed_id.version not in (5, 7):
                errors.append(f"{label}: id debe ser UUIDv7 (o UUIDv5 legacy)")
        ts = str(row.get("ts", ""))
        if not FULL_TS_RE.fullmatch(ts):
            errors.append(f"{label}: ts no es UTC completo")
        else:
            try:
                datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except ValueError:
                errors.append(f"{label}: ts inválido")
        if row.get("kind") not in VALID_KINDS:
            errors.append(f"{label}: kind inválido")
        if row.get("result") not in VALID_RESULTS:
            errors.append(f"{label}: result inválido")
    return errors


def cmd_check(_args: argparse.Namespace) -> int:
    data = load_curriculum()
    errors = validate_curriculum(data)
    errors.extend(validate_evidence())
    if CONTEXT.exists() and len(CONTEXT.read_text(encoding="utf-8").splitlines()) > 40:
        errors.append("context.md supera 40 líneas")
    gitignore = ROOT / ".gitignore"
    if not gitignore.exists():
        errors.append("falta .gitignore")
    else:
        ignored = gitignore.read_text(encoding="utf-8")
        for required in (
            "evidence/",
            "sessions/",
            "**/data/output.*",
            "**/foo.txt",
        ):
            if required not in ignored:
                errors.append(f".gitignore no ignora {required}")
    try:
        STATE_DIR.resolve().relative_to(ROOT.resolve())
    except ValueError:
        pass
    else:
        errors.append("el estado del ledger no puede vivir dentro del working tree")
    if errors:
        for error in errors:
            print(f"✗ {error}")
        return 1
    print(
        f"✓ curriculum ({len(data.get('concepts') or [])} conceptos), "
        "evidencia y contexto"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Learning ledger del piloto")
    sub = parser.add_subparsers(dest="command", required=True)

    close = sub.add_parser("close")
    close.add_argument("--concept", required=True)
    close.add_argument("--kind", required=True, choices=sorted(VALID_KINDS))
    close.add_argument("--result", required=True, choices=sorted(VALID_RESULTS))
    close.add_argument("--hints", type=int, default=0)
    close.add_argument("--conf-pre", type=int)
    close.add_argument("--artifact", default="")
    close.add_argument("--transcript", default="")
    close.add_argument("--note", default="")
    close.add_argument("--next-review")
    close.set_defaults(func=cmd_close)

    sub.add_parser("due").set_defaults(func=cmd_due)
    sub.add_parser("status").set_defaults(func=cmd_status)
    sub.add_parser("context").set_defaults(func=cmd_context)
    sub.add_parser("check").set_defaults(func=cmd_check)

    args = parser.parse_args()
    try:
        return args.func(args)
    except LegacyEvidenceError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
