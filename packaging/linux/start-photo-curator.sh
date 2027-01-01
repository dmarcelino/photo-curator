#!/bin/bash
# Photo Curator v@VERSION@ — Linux offline launcher (bundled Python, nothing installed).
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PHOTOCURATOR_PORT:-5018}"
URL="http://127.0.0.1:$PORT"
PY="$DIR/python/bin/python3"

if [ ! -x "$PY" ]; then
  echo
  echo "  Bundled Python not found next to this script."
  echo "  Keep the whole PhotoCurator-Linux folder together and try again."
  echo
  read -n 1 -s -r -p "Press any key to close..."; exit 1
fi

export PYTHONPATH="$DIR/libs"
export PYTHONDONTWRITEBYTECODE=1
export PHOTOCURATOR_PORT=$PORT
LOG="$(mktemp -t photocurator-XXXXXX.log)"

clear
echo
echo "  ----------------------------------------------------------"
echo "         P H O T O   C U R A T O R   v@VERSION@"
echo "  ----------------------------------------------------------"
echo
echo "  Starting the engine... this takes a few seconds the first time."
echo

cd "$DIR/app" || exit 1
"$PY" photo_curator.py >"$LOG" 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null' EXIT INT TERM

# ---- wait for the port ----
tries=0
until "$PY" -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(('127.0.0.1',$PORT))==0 else 1)" 2>/dev/null; do
  kill -0 $SERVER_PID 2>/dev/null || { echo "  Photo Curator stopped during start-up:"; echo; cat "$LOG"; echo; read -n 1 -s -r -p "Press any key to close..."; exit 1; }
  tries=$((tries+1))
  [ $tries -ge 90 ] && { echo "  Photo Curator could not start. Details:"; echo; cat "$LOG"; echo; read -n 1 -s -r -p "Press any key to close..."; exit 1; }
  sleep 1
done

clear
echo
echo "  Photo Curator is running at:  $URL"
echo
echo "  Keep this window open while you use it."
echo "  To quit: press Ctrl-C, or close this window."
echo
(xdg-open "$URL" >/dev/null 2>&1 || sensible-browser "$URL" >/dev/null 2>&1 || true) &
echo "  --- log ---"
tail -f "$LOG" &
TAIL_PID=$!
trap 'kill $TAIL_PID 2>/dev/null; kill $SERVER_PID 2>/dev/null' EXIT INT TERM
wait $SERVER_PID
