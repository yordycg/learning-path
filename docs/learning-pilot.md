# Learning pilot — control de `template-learn` v0.2

> **Qué responde:** cómo participa `learning-path` como control del piloto de
> `template-learn` v0.2.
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

## Consumo del template

- `vendor/template-learn` es un submódulo Git fijado a la tag `v0.2.0`
  (`c7a3a7a8f6c629242e070f000a018491a1a01f75`). No sigue `main` y no hay
  copias locales de `scripts/learning.py` ni `scripts/backup.sh`.
- Onboarding tras clonar o crear un worktree fresco:

  ```bash
  git submodule update --init --recursive
  ```

  El check de policy es autosuficiente: si falta el submódulo lo inicializa
  antes de ejecutar `learning.py check`.
- Las recetas de `just` ejecutan los scripts del submódulo con
  `LEARNING_ROOT="$PWD"` y `LEARNING_REPO=01-dev/learning-path` desde la raíz
  del repo.
- `curriculum.yaml` usa el schema v0.2: campos `definition`, `why`, `terms`,
  `requires`, `examples`, `practice`, `evidence`, `sources`, `tier`, `lane`; los
  checks de evidencia son `recall | explain | apply | create` (equivalen a
  `retrieval`, `explain`, `transfer` y `project` del borrador v1).

## Evidencia y estado

- Ledger SQLite en modo WAL con IDs UUIDv7 y timestamps UTC completos:
  `${XDG_DATA_HOME:-~/.local/share}/learning/01-dev/learning-path/ledger.db`
  (sobrescribible con `LEARNING_STATE_DIR`).
- Proyecciones unidireccionales regenerables con `just context`:
  `context.md` (≤40 líneas), `status.md` y `session-log.md`.
- `sessions/`, `context.md`, `status.md`, `session-log.md` y `evidence/` están
  gitignored; `just backup` hace un snapshot consistente de SQLite y lo sincroniza
  a `nodo1:~/backups/learning/learning-path/`; el restic de nodo1 respalda
  `$HOME` a B2.
- Las salidas de ejercicios C (`data/output.*`, `foo.txt`) están ignoradas y
  no se versionan.

### Nota de migración de estado local legacy

El borrador v1 guardaba el ledger en
`${LEARNING_STATE_DIR:-${XDG_DATA_HOME:-~/.local/share}/learning-path}/evidence/ledger.db`
con kinds `retrieval | explain | transfer | project`. El template v0.2 no migra
ese archivo automáticamente y su check SQLite solo admite `recall | explain |
apply | create`. Si existe un ledger legacy local, conviértelo una vez con
`sqlite3 .backup` al nuevo path y remapea los kinds (`retrieval -> recall`,
`explain -> explain`, `transfer -> apply`, `project -> create`) antes de abrirlo
con los scripts del submódulo. Los tests de este repo son herméticos y no leen
ni escriben el estado real del usuario.

## Comandos

```bash
just due           # revisiones vencidas
just status        # estado del control
just close ...     # registra evidencia (recall|explain|apply|create)
just ledger-check  # valida curriculum, ledger, proyecciones y estado fuera de Git
just ledger-tests  # tests herméticos de consumo del template
just context       # regenera context.md, status.md y session-log.md
just backup        # snapshot SQLite + rsync a nodo1
```

## Autoría

- Los conceptos de `curriculum.yaml` son un mapeo de contenido ya estudiado; el
  alumno los revisa.
- El agente escribe el ledger de evidencia (bajo `$XDG_DATA_HOME`), las
  proyecciones (`just context`) y `sessions/`.
- El agente no escribe código ni docs de `projects/` ni de `learning-*`.
- Voz: texto primero; se prueba en `arch-dektop` cuando esté online.

## Referencia

- Contrato de consumo: `vendor/template-learn/README.md` §Consumo desde spokes y
  `vendor/template-learn/AGENTS.md` §10.
- Schema: `vendor/template-learn/docs/curriculum-schema.md`.
- Plan completo: `dotfiles/docs/decisions/plans/2026-12-01-template-learn-v2.md`.
