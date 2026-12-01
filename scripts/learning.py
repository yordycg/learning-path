#!/usr/bin/env python3
"""Ledger mínimo del piloto template-learn v2.

Sin dependencias externas obligatorias: usa PyYAML si está, si no `yq`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CURRICULUM = ROOT / "curriculum.yaml"
EVIDENCE_DIR = ROOT / "evidence"
CONTEXT = ROOT / "context.md"
VALID_KINDS = {"retrieval", "explain", "transfer", "project"}
VALID_RESULTS = {"pass", "partial", "fail"}
VALID_TIERS = {"core", "support", "edge"}
VALID_LANES = {"drill", "track", "capstone", "exam"}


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


def evidence_files() -> list[Path]:
    if not EVIDENCE_DIR.exists():
        return []
    return sorted(EVIDENCE_DIR.glob("*.jsonl"))


def load_evidence() -> list[dict]:
    rows: list[dict] = []
    for path in evidence_files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{lineno}: JSON inválido: {exc}") from exc
            row["_file"] = str(path.relative_to(ROOT))
            rows.append(row)
    return sorted(rows, key=lambda row: row.get("ts", ""))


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
    EVIDENCE_DIR.mkdir(exist_ok=True)
    now = datetime.now().astimezone()
    if args.next_review:
        next_review = args.next_review
    elif args.result == "pass" and args.hints == 0:
        next_review = (now.date() + timedelta(days=7)).isoformat()
    else:
        next_review = (now.date() + timedelta(days=1)).isoformat()
    row = {
        "ts": now.isoformat(timespec="minutes"),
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
    path = EVIDENCE_DIR / f"{now:%Y-%m}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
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
    required = {"ts", "concept", "kind", "result", "hints"}
    for path in evidence_files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"{path.relative_to(ROOT)}:{lineno}: JSON inválido: {exc}")
                continue
            missing = required - set(row)
            if missing:
                errors.append(
                    f"{path.relative_to(ROOT)}:{lineno}: faltan {sorted(missing)}"
                )
            if row.get("kind") not in VALID_KINDS:
                errors.append(f"{path.relative_to(ROOT)}:{lineno}: kind inválido")
            if row.get("result") not in VALID_RESULTS:
                errors.append(f"{path.relative_to(ROOT)}:{lineno}: result inválido")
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
        for required in ("evidence/", "sessions/"):
            if required not in ignored:
                errors.append(f".gitignore no ignora {required}")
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
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
