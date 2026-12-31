# Pautas para Asistentes de IA (AGENTS.md)

Este repositorio es un entorno de **estudio autodidacta** para la transición hacia Systems & Data Engineering.

## Principios Fundamentales

1. **No-Spoonfeeding (Cero código regalado):** El desarrollador escribe el 100% de la lógica, algoritmos y proyectos. La IA nunca debe autocompletar ni escribir las soluciones a los ejercicios o proyectos del usuario.
2. **Rol de Consultoría Técnica:** Si el usuario consulta a la IA ante dudas o bloqueos, la IA debe limitarse a:
   - Explicar conceptos y trade-offs a alto nivel.
   - Guiar el diagnóstico usando herramientas nativas del sistema (`gdb`, AddressSanitizer, `valgrind`, `strace`, `EXPLAIN ANALYZE`).
   - Ilustrar con ejemplos conceptuales paralelos (nunca resolviendo el ejercicio exacto del usuario).
3. **Commits Convencionales y Atómicos:** Mantener el estándar de Conventional Commits (`feat(c):`, `docs(roadmap):`, `fix(dsa):`).

## Estructura del Repositorio

- `docs/roadmap.md`: Hoja de ruta estratégica en Modelo de Dos Etapas: Pre-Graduación (F1–F5 + búsqueda laboral) y Post-Graduación (Especializaciones A Data, B Cloud/K8s; C Mobile KMP opcional).
- `docs/SOURCES.md`: Inventario de fuentes de aprendizaje y recursos técnicos verificados.
- `learning-*/`: Módulos de estudio y ejercicios prácticos (e.g., `learning-c/`, `learning-dsa/`).
- `projects/`: Proyectos de portfolio estructurados como repositorios independientes con su propio build system y documentación.

## Herramientas de Compilación (`Justfile`)

- `just run <archivo.c>`: Compila y ejecuta con ASan + UBSan en C, o `-race` en Go.
- `just test <archivo.c>`: Compila, ejecuta y valida el código de retorno.
- `just check <archivo.c>`: Verificación rápida de sintaxis sin ejecutar.
- `just mysh`: Compila el proyecto `mysh`.
- `just clean`: Limpia binarios generados en `build/`.

## Piloto de aprendizaje (template-learn v2)

`learning-path` participa como control `language` del piloto. La evidencia es
privada y vive fuera del repo público.

- `just due`, `just status`, `just close`, `just ledger-check`, `just
  ledger-tests`, `just context`, `just backup`.
- Onboarding en clon o worktree fresco: `git submodule update --init --recursive`
  (el check de policy lo inicializa si falta).
- `curriculum.yaml` mapea 3 conceptos Go ya estudiados.
- El ledger es SQLite en modo WAL con IDs UUIDv7 y timestamps UTC completos;
  vive fuera del working tree en
  `${LEARNING_STATE_DIR:-${XDG_DATA_HOME:-~/.local/share}/learning-path}/evidence/ledger.db`.
  Un `evidence/*.jsonl` legacy se migra de forma idempotente al abrir el ledger.
- `sessions/` y `context.md` siguen gitignored (`evidence/` también, por restos
  legacy); `just backup` sincroniza el ledger y `sessions/` a
  `nodo1:~/backups/learning/learning-path/`.
- Las salidas de ejercicios C (`data/output.*`, `foo.txt`) no se versionan;
  sus patrones están en `.gitignore`.
- Voz: texto primero; se prueba en `arch-dektop` cuando esté online.
- El agente escribe evidencia; no escribe código ni docs de `projects/` ni de
  `learning-*`.
- Detalle: [`docs/learning-pilot.md`](docs/learning-pilot.md).
