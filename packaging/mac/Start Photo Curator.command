#!/bin/bash
# Photo Curator v@VERSION@ — visible launcher with an ASCII photographer boot animation.
clear
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT=5014
URL="http://127.0.0.1:$PORT"
xattr -dr com.apple.quarantine "$DIR" 2>/dev/null

# ---- find Apple's Python 3 ----
PY=""
for c in /usr/bin/python3 python3; do
  command -v "$c" >/dev/null 2>&1 && { PY="$(command -v "$c")"; break; }
done
if [ -z "$PY" ]; then
  echo "Python isn't installed yet. A macOS window will offer to install"
  echo "Apple's Command Line Tools — click Install, wait, then run this again."
  xcode-select --install 2>/dev/null
  read -n 1 -s -r -p "Press any key to close..."; exit 0
fi

export PYTHONPATH="$DIR/libs"
export PYTHONDONTWRITEBYTECODE=1
export PHOTOCURATOR_PORT=$PORT
LOG="$(mktemp -t photocurator).log"
cd "$DIR/app"

# ---- start the engine in the background ----
"$PY" photo_curator.py >"$LOG" 2>&1 &
SERVER_PID=$!
trap 'tput cnorm 2>/dev/null; kill $SERVER_PID 2>/dev/null' EXIT

# ---- ASCII boot animation: a photographer takes the shot ----
# Every frame is pre-drawn in full (no substitutions => nothing shifts),
# and each line is printed with ESC[K so frames of any width stay clean.
art() {
  case $1 in
  0) cat <<'F'

       O                                 .  |  .
      /|\  []                          -  (   )  -
      / \                                '  |  '
                                  /\
      you                        /  \      /\
        _______________________ /    \ ___/  \_________
F
  ;;
  1) cat <<'F'

       O                                 .  |  .
      /|=[]                            -  (   )  -
      / \                                '  |  '
                                  /\
      you                        /  \      /\
        _______________________ /    \ ___/  \_________
F
  ;;
  2) cat <<'F'

      [O]                                .  |  .
      /|\                              -  (   )  -
      / \                                '  |  '
                                  /\
      you                        /  \      /\
        _______________________ /    \ ___/  \_________
F
  ;;
  3) cat <<'F'

      [O]  . . . . . . . .               .  |  .
      /|\                              -  (   )  -
      / \                                '  |  '
                                  /\
      you                        /  \      /\
        _______________________ /    \ ___/  \_________
F
  ;;
  4) cat <<'F'
       \ /
     --[O]--  > > > > > > *              *  \ /  *
      /|\                             --  ( * * )  --
      / \                                *  / \  *
                                  /\
      you                        /  \      /\
        _______________________ /    \ ___/  \_________
F
  ;;
  5) cat <<'F'

      [O]   _____
      /|\  | /\ .|                       .  |  .
      / \  |/__\_|                     -  (   )  -
                                  /\
      you                        /  \      /\
        _______________________ /    \ ___/  \_________
F
  ;;
  esac
}

draw() {  # $1 = frame index, $2 = caption
  printf '\033[H'
  printf '  %s\033[K\n' "  ----------------------------------------------------------"
  art "$1" | while IFS= read -r l; do printf '  %s\033[K\n' "$l"; done
  printf '\033[K\n'
  printf '  %s\033[K\n' "        P H O T O   C U R A T O R   v@VERSION@"
  printf '  %s\033[K\n' "  ----------------------------------------------------------"
  printf '\033[K\n'
  printf '  %s\033[K\n' "    $2"
  printf '\033[K'
}

tput civis 2>/dev/null
frame=0
while ! curl -s -o /dev/null -m 1 "$URL"; do
  case $((frame % 6)) in
    0) draw 0 "Warming up the lens..." ;;
    1) draw 1 "Raising the camera..." ;;
    2) draw 2 "Framing your keepers..." ;;
    3) draw 3 "Focusing . . ." ;;
    4) draw 4 "*CLICK*  + FLASH +" ;;
    5) draw 5 "Got the shot! Developing..." ;;
  esac
  frame=$((frame+1))
  sleep 0.35
  kill -0 $SERVER_PID 2>/dev/null || break   # engine crashed
done
tput cnorm 2>/dev/null

if ! curl -s -o /dev/null -m 2 "$URL"; then
  echo ""; echo "❌ Photo Curator couldn't start. Details below:"; echo ""
  tail -n 20 "$LOG"
  echo ""; read -n 1 -s -r -p "Press any key to close..."; exit 1
fi

clear
draw 5 "📸  Got it! Opening your browser..."
open "$URL"
echo ""
echo "  Photo Curator is running at:  $URL"
echo "  Keep this window open while you use it."
echo "  To quit: close this window, or press Ctrl-C."
echo ""

# keep alive + surface any later errors
tail -f "$LOG" &
TAIL_PID=$!
trap 'tput cnorm 2>/dev/null; kill $SERVER_PID $TAIL_PID 2>/dev/null' EXIT
wait $SERVER_PID
