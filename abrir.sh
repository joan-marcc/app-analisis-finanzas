#!/bin/sh
# Para Mac y Linux: ./abrir.sh
cd "$(dirname "$0")" && exec python3 -m yosa "$@"
