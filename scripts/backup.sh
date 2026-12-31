#!/usr/bin/env bash
# Backup privado de evidencia (fuera del repo, bajo XDG_DATA_HOME) y sesiones.
# En nodo1 copia local; en otros nodos usa rsync por SSH a nodo1.
set -euo pipefail

SPOKE="${SPOKE:-$(basename "$PWD")}"
DEST_DIR="$HOME/backups/learning/$SPOKE"
DATA_ROOT="${LEARNING_STATE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/learning-path}"
EVIDENCE_DIR="$DATA_ROOT/evidence"
LEDGER="$EVIDENCE_DIR/ledger.db"

mkdir -p sessions "$DEST_DIR"

# Snapshot lógico de SQLite para no copiar un WAL a medias.
SNAPSHOT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/learning-backup.XXXXXX")"
trap 'rm -rf "$SNAPSHOT_DIR"' EXIT
SNAPSHOT_EVIDENCE="$SNAPSHOT_DIR/evidence"
HAS_LEDGER=0
if [[ -f "$LEDGER" ]]; then
    mkdir -p "$SNAPSHOT_EVIDENCE"
    sqlite3 "$LEDGER" ".backup '$SNAPSHOT_EVIDENCE/ledger.db'"
    HAS_LEDGER=1
fi

if [[ "$(hostname)" == "nodo1" ]]; then
    if [[ "$HAS_LEDGER" -eq 1 ]]; then
        rsync -a --delete "$SNAPSHOT_EVIDENCE/" "$DEST_DIR/evidence/"
    fi
    rsync -a --delete sessions/ "$DEST_DIR/sessions/"
    echo "✓ backup local: $DEST_DIR"
    exit 0
fi

if ! ssh -o BatchMode=yes -o ConnectTimeout=5 nodo1 true 2>/dev/null; then
    echo "✗ no puedo reach nodo1 por SSH; evidencia sin backup remoto" >&2
    exit 1
fi

ssh -o BatchMode=yes -o ConnectTimeout=5 nodo1 "mkdir -p ~/backups/learning/$SPOKE"
if [[ "$HAS_LEDGER" -eq 1 ]]; then
    rsync -a --delete "$SNAPSHOT_EVIDENCE/" "nodo1:~/backups/learning/$SPOKE/evidence/"
fi
rsync -a --delete sessions/ "nodo1:~/backups/learning/$SPOKE/sessions/"
echo "✓ backup remoto: nodo1:~/backups/learning/$SPOKE/"
