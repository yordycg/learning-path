#!/usr/bin/env bash
# Backup privado de evidencia y sesiones.
# En nodo1 copia local; en otros nodos usa rsync por SSH a nodo1.
set -euo pipefail

SPOKE="${SPOKE:-$(basename "$PWD")}"
DEST_DIR="$HOME/backups/learning/$SPOKE"

mkdir -p evidence sessions "$DEST_DIR"

if [[ "$(hostname)" == "nodo1" ]]; then
    rsync -a --delete evidence sessions "$DEST_DIR/"
    echo "✓ backup local: $DEST_DIR"
    exit 0
fi

if ! ssh -o BatchMode=yes -o ConnectTimeout=5 nodo1 true 2>/dev/null; then
    echo "✗ no puedo reach nodo1 por SSH; evidencia sin backup remoto" >&2
    exit 1
fi

rsync -a --delete evidence sessions "nodo1:~/backups/learning/$SPOKE/"
echo "✓ backup remoto: nodo1:~/backups/learning/$SPOKE/"
