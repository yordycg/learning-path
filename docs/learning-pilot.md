# Learning pilot — control de `template-learn` v2

> **Qué responde:** cómo participa `learning-path` como control del piloto de
> `template-learn` v2.
> **Qué no cubre:** el contenido del drill de robótica ni la voz (van en
> `learning-robotics`).

## Alcance

El piloto prueba el mecanismo de evidencia en dos packs. `learning-path` es el
control `language`: no se reestructuran módulos ni se añade contenido nuevo.
Solo se migran tres conceptos de Go ya estudiados:

| ID | Concepto | Check |
| :--- | :--- | :--- |
| `go.hello-world` | Hello world con tests | `cd learning-go && go test ./01-hello-world` |
| `go.integers` | Integers, documentación y ejemplos | `cd learning-go && go test ./02-integers` |
| `go.iteration` | Iteration, benchmarks y refactor | `cd learning-go && go test ./03-iteration` |

## Onboarding

Tras clonar o crear un worktree fresco, inicializa el submódulo del template:

```bash
git submodule update --init --recursive
```

El check de policy también lo inicializa automáticamente si falta.

## Evidencia

- Ledger SQLite en modo WAL con IDs UUIDv7 y timestamps UTC completos:
  `${LEARNING_STATE_DIR:-${XDG_DATA_HOME:-~/.local/share}/learning-path}/evidence/ledger.db`.
  Vive fuera del working tree; un `evidence/*.jsonl` legacy se importa de forma
  idempotente al abrirlo.
- `sessions/`: transcripts y resúmenes.
- `context.md`: generado por `just context`.
- `sessions/` y `context.md` están gitignored (`evidence/` también, por restos
  legacy).
- `just backup` sincroniza el ledger (snapshot lógico de SQLite) y `sessions/`
  a `nodo1:~/backups/learning/learning-path/`; el restic de nodo1 respalda
  `$HOME` a B2.
- Las salidas de ejercicios C (`data/output.*`, `foo.txt`) están ignoradas y
  no se versionan.

## Comandos

```bash
just due           # revisiones vencidas
just status        # estado del control
just close ...     # registra evidencia
just ledger-check  # valida curriculum, evidencia y contexto
just ledger-tests  # tests del ledger SQLite WAL y migración legacy
just context       # regenera context.md
just backup        # rsync a nodo1
```

## Autoría

- Los conceptos de `curriculum.yaml` son un mapeo de contenido ya estudiado; el
  alumno los revisa.
- El agente escribe el ledger de evidencia (bajo `$XDG_DATA_HOME`), `sessions/`
  y `context.md`.
- El agente no escribe código ni docs de `projects/` ni de `learning-*`.
- Voz: texto primero; se prueba en `arch-dektop` cuando esté online.

## Referencia

Plan completo: `dotfiles/docs/decisions/plans/2026-12-01-template-learn-v2.md`.
