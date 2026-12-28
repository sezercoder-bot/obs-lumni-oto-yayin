#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
sunucu=''
katman=''
temizle() {
  trap - EXIT TERM INT
  for pid in "$katman" "$sunucu"; do
    if [[ -n "$pid" ]]; then
      pkill -TERM -P "$pid" 2>/dev/null || true
      kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  for pid in "$katman" "$sunucu"; do
    if [[ -n "$pid" ]]; then wait "$pid" 2>/dev/null || true; fi
  done
}
trap temizle EXIT
trap 'exit 0' TERM INT
python3 sunucu.py &
sunucu=$!
GDK_BACKEND=x11 python3 sohbet_katmani.py &
katman=$!
wait -n "$sunucu" "$katman"
