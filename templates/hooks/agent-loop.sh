#!/bin/bash
# Restart loop: relaunches the agent when it exits, so a restart is just an exit.
#
# Claude Code mechanism: only the `claude` line below. Everything else is harness-neutral.
#
# Start it AS the terminal session's own command, from the job that runs at boot (tmux by
# its absolute path, here Homebrew's: a boot job's PATH is short):
#   /opt/homebrew/bin/tmux new-session -d -s agent -c "$HOME/your-agent" \
#       "/bin/zsh -ilc 'bash $HOME/your-agent/hooks/agent-loop.sh; exit'"
# Do not open a shell in the session and type the loop into it. When a loop started that
# way gives up, the pane is a shell prompt again, and alert text typed there by workers is
# run as commands. In a test with four sample lines, two ran part of their text. Started
# as above, the session ends with the loop. Workers should still check that the engine is
# running before they type, or write to a queue instead.
#
# How you know it works: point CLAUDE at a script that exits at once. The log must
# show growing waits, then "hard stop", and the page must arrive.

STATE="$HOME/.agent/state"
LOG="$HOME/.agent/logs/agent-loop.log"
PAGE="$HOME/your-agent/scripts/page-operator.sh"   # yours: must work with no engine running
CLAUDE="$HOME/.local/bin/claude"  # absolute: a boot job's PATH is short
DEFAULT_MODEL="opus"
PROMPT="Session startup. Read the startup context and continue."

RAPID_SEC=30        # an exit sooner than this counts as rapid
BACKOFF_MAX_SEC=300
HARD_STOP=10        # rapid exits in a row before giving up

mkdir -p "$STATE" "$HOME/.agent/logs"
rapid=0

while true; do
    # Read on every pass, so a new model choice applies at the next restart. A missing or
    # odd value falls back to the default; it never stops the launch.
    model=$(python3 -c '
import json, re, sys
try:
    m = json.load(open(sys.argv[1]))["model"]
    print(m if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.\[\]-]*", m) else "")
except Exception:
    print("")' "$STATE/model-pin.json" 2>/dev/null)
    model="${model:-$DEFAULT_MODEL}"

    started=$(date +%s)
    echo "$(date '+%F %T') start model=$model rapid=$rapid" >> "$LOG"
    "$CLAUDE" --model "$model" "$PROMPT"
    code=$?
    lasted=$(( $(date +%s) - started ))
    echo "$(date '+%F %T') exit code=$code after ${lasted}s" >> "$LOG"

    if [ "$lasted" -ge "$RAPID_SEC" ]; then
        rapid=0
        sleep 3     # keep slow work out of this gap: anything here delays every restart
        continue
    fi

    rapid=$((rapid + 1))
    if [ "$rapid" -ge "$HARD_STOP" ]; then
        echo "$(date '+%F %T') hard stop after $rapid rapid exits" >> "$LOG"
        "$PAGE" "Agent loop stopped: $rapid rapid exits. See $LOG" \
            || echo "$(date '+%F %T') PAGE FAILED" >> "$LOG"
        exit 1
    fi
    wait_sec=$(( 3 * (1 << (rapid - 1)) ))
    [ "$wait_sec" -gt "$BACKOFF_MAX_SEC" ] && wait_sec=$BACKOFF_MAX_SEC
    echo "$(date '+%F %T') rapid exit $rapid, waiting ${wait_sec}s" >> "$LOG"
    sleep "$wait_sec"
done
