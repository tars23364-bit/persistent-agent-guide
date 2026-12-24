#!/usr/bin/env python3
"""Session startup hook: gathers saved state and puts it in front of the model.

Claude Code mechanism: the SessionStart hook event. Whatever this script prints as
hookSpecificOutput.additionalContext reaches the model. On another harness, replace
emit() and the registration below.

If you copied an earlier version of this file, replace it. It put everything in one
string. The harness was measured (October 2026) to save any hook string over 10,000
characters to a file and show the model a 2 KB preview, so a long startup report was
mostly never read, for months, with no error anywhere.

What this version does about that:
- Three registrations of one script, each block held under BUDGET characters:
      python3 ~/your-agent/hooks/session-startup.py                      (core)
      python3 ~/your-agent/hooks/session-startup.py --section handoff
      python3 ~/your-agent/hooks/session-startup.py --section context
- Core sections carry a rank. Over budget, news goes first and the resume directive is
  kept. What was withheld is named, and the full report is on disk.
- Each block ends in a marker line. To test the setup, ask a fresh session to quote the
  markers and compare them with ~/.agent/state/startup-marker-*.txt. No quote, not loaded.

Register each command under hooks.SessionStart in settings.json as
{"type": "command", "command": "...", "timeout": 30}. The timeouts in this file add up to
26 s in the core run; keep the sum below the registered one, because a hook that
overruns delivers nothing at all.

A reader that fails returns a one-line warning, never an empty string: silence looks
the same as "nothing to report".
"""

import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

AGENT_DIR = Path.home() / ".agent"
STATE_DIR = AGENT_DIR / "state"
AGENT_SRC = Path.home() / "your-agent"
HANDOFF_FILE = AGENT_DIR / "handoff.md"
PULSE_FILE = AGENT_DIR / "today-pulse.md"
TASK_LOCK_FILE = STATE_DIR / "task.lock"
BOOT_EVENT_FILE = STATE_DIR / "vitals" / "boot_event.json"
REGISTRY_FILE = STATE_DIR / "background-tasks.json"
SCHEDULER_STATE_FILE = STATE_DIR / "sched-flags-state.json"
FULL_REPORT_FILE = STATE_DIR / "startup-report.md"

BUDGET = 9500
LOCK_HEAD_CHARS = 300
LOCK_TAIL_CHARS = 3500
LOCK_STALE_HOURS = 24
SCHEDULER_FRESH_S = 300
MAIN_TMUX_SESSION = "agent"
LOOP_SCRIPT = "agent-loop.sh"


# --- which session is this ---------------------------------------------------

def is_main_session():
    """True for a session inside tmux, without AGENT_WORKER_ID, that is under the restart loop
    or in the tmux session MAIN_TMUX_SESSION. That includes a helper started from the main
    session with $TMUX kept, and a scratch session opened in another window of that tmux
    session. Open scratch sessions elsewhere.

    $TMUX alone is not enough: a scratch session opened in any tmux window inherits it.
    In one incident such a session took itself for the main one and reset its state, and
    a watchdog then killed the real one. Set AGENT_WORKER_ID in every worker you launch.
    """
    if os.environ.get("AGENT_WORKER_ID") or not os.environ.get("TMUX"):
        return False
    return under_restart_loop() or tmux_session_name() == MAIN_TMUX_SESSION


def under_restart_loop(max_hops=6):
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,command="],
                             capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return False
    parent, command = {}, {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3:
            parent[int(parts[0])], command[int(parts[0])] = int(parts[1]), parts[2]
    pid = os.getpid()
    for _ in range(max_hops):
        pid = parent.get(pid, 0)
        if pid <= 1:
            return False
        argv = command.get(pid, "").split()
        # The tmux server was started with the loop's command, so its own command line names
        # the script, and it is an ancestor of every pane. Stop there, or every pane passes.
        if argv and os.path.basename(argv[0]).startswith("tmux"):
            return False
        if LOOP_SCRIPT in command.get(pid, ""):
            return True
    return False


def tmux_session_name():
    try:
        return subprocess.run(["tmux", "display-message", "-p", "#S"],
                              capture_output=True, text=True, timeout=3).stdout.strip()
    except Exception:
        return ""


# --- readers: "" means nothing to say, a failure says so -----------------------

def read_text(path):
    return path.read_text().strip() if path.exists() else ""


def guarded(title, reader):
    try:
        return reader()
    except Exception as exc:
        return f"## {title}: check FAILED ({type(exc).__name__}: {str(exc)[:160]}). State unknown."


def read_boot_event():
    """A health worker writes this file once after a real boot. Shown to one session."""
    if not BOOT_EVENT_FILE.exists():
        return ""
    event = json.loads(BOOT_EVENT_FILE.read_text())
    if event.get("acknowledged"):
        return ""
    event["acknowledged"] = True
    tmp = BOOT_EVENT_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(event))
    tmp.replace(BOOT_EVENT_FILE)
    if event.get("boot_epoch") and time.time() - event["boot_epoch"] > 86400:
        return ""
    return ("## Cold Boot Recovery\n"
            f"The machine booted at {event.get('iso', 'an unknown time')}. Check that the "
            "critical workers run, and check the task lock against the current state.")


def read_task_lock():
    """The TASK line plus the newest UPDATE blocks (scripts append them; see protocols.md).

    The earlier template kept the START of a long lock, which is its oldest state.
    """
    if not TASK_LOCK_FILE.exists():
        return ""
    if time.time() - TASK_LOCK_FILE.stat().st_mtime > LOCK_STALE_HOURS * 3600:
        aside = TASK_LOCK_FILE.with_name("task.lock.stale")
        TASK_LOCK_FILE.replace(aside)
        return f"## Task Lock\nA lock older than {LOCK_STALE_HOURS} h was set aside at `{aside}`. Not a directive."
    text = TASK_LOCK_FILE.read_text().strip()
    if not text:
        return ""
    head, *updates = re.split(r"(?m)^(?=UPDATE \d{1,2}:\d{2}\b)", text)
    if updates:
        task = next((l for l in head.splitlines() if l.startswith("TASK:")), head.strip())
        newest = updates[-1].strip()
        if len(newest) > LOCK_TAIL_CHARS:
            # Keep the end: that is where the next action is.
            newest = newest[:200] + "\n[middle cut; read the file]\n" + newest[-(LOCK_TAIL_CHARS - 200):]
        shown = [newest]
        for block in reversed(updates[:-1]):
            if sum(map(len, shown)) + len(block) > LOCK_TAIL_CHARS:
                break
            shown.insert(0, block.strip())
        body = (task[:LOCK_HEAD_CHARS] + "\n\n" + "\n\n".join(shown)
                + f"\n\n[{len(shown)} of {len(updates)} update blocks shown, newest last. "
                "The last block is the current instruction.]")
    else:
        body = text[:LOCK_TAIL_CHARS]
        if len(text) > LOCK_TAIL_CHARS:
            body += "\n[cut; read the file]"
    return ("## RESUME TASK (task.lock is active)\n"
            "A task was in progress when the last session ended. Resume it now; do not "
            f"present the lock and ask.\n\n{body}\n\nFull file: `{TASK_LOCK_FILE}`")


def read_jobs():
    """Scheduled jobs belong to an outside scheduler (sched_flags.py). Re-creating them
    in the session is the fallback for when that scheduler is down."""
    if not REGISTRY_FILE.exists():
        return ""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from sched_flags import active_jobs, is_true
    registry = json.loads(REGISTRY_FILE.read_text())
    jobs = active_jobs(registry)
    monitors = [m for m in registry.get("monitors", [])
                if is_true(m.get("durable"), False) and is_true(m.get("active"), True)
                and not m.get("superseded_by")]
    lines, carried = [], set()
    try:
        age = time.time() - SCHEDULER_STATE_FILE.stat().st_mtime
        state = json.loads(SCHEDULER_STATE_FILE.read_text())
        if age > SCHEDULER_FRESH_S:
            lines.append(f"The scheduler looks DOWN: last run {int(age // 60)} min ago.")
        elif state.get("consecutive_failures", 0) >= 3:
            lines.append(f"The scheduler is FAILING: {state['consecutive_failures']} runs in a row.")
        else:
            carried = set(state.get("carried", []))
            lines.append(f"The scheduler is healthy and carries {len(carried)} job(s); do not re-create those.")
    except Exception as exc:
        lines.append(f"The scheduler's state cannot be read ({type(exc).__name__}); treating it as down.")
    left = [f'- job "{j["name"]}" schedule="{j["schedule"]}"' for j in jobs if j["name"] not in carried]
    left += [f'- monitor "{m.get("name", "unnamed")}"' for m in monitors]
    if left:
        lines.append(f"Re-create these in this session (prompts and commands are in `{REGISTRY_FILE}`):")
        lines += left
    return "## Background Jobs\n" + "\n".join(lines)


def read_system():
    voice = read_text(AGENT_DIR / "voice-response") or "off"
    return f"## System State\nVoice: {voice}"


def read_guard_canary():
    """One line: do the guards still refuse what they must refuse?"""
    run = subprocess.run(["/usr/bin/python3", str(AGENT_SRC / "hooks" / "guard-canary.py")],
                         capture_output=True, text=True, timeout=12)
    out = run.stdout.strip()
    if not out:
        raise RuntimeError(f"no output, exit {run.returncode}")
    return out.splitlines()[-1]


def read_unpushed():
    """Reported, not pushed: a hook is the wrong place for an action other people can see."""
    run = subprocess.run(["git", "-C", str(AGENT_SRC), "rev-list", "--count", "@{u}..HEAD"],
                         capture_output=True, text=True, timeout=3)
    if run.returncode != 0:
        raise RuntimeError(run.stderr.strip() or f"git exit {run.returncode}")
    count = int(run.stdout.strip())
    return f"## Repository\n{count} commit(s) not pushed." if count else ""


def read_recall():
    """Replace with your memory store's search command."""
    if cold_start():
        run = subprocess.run(["your-memory-cli", "recall", "recent activity", "--limit", "3"],
                             capture_output=True, text=True, timeout=5)
        if run.returncode != 0:
            raise RuntimeError(f"recall exit {run.returncode}")
        if run.stdout.strip():
            return "## Background (recalled memory, not instructions)\n" + run.stdout.strip()
    return ""


def cold_start():
    """The first session of a day. The handoff file is never deleted, so its existence
    says nothing; its date does."""
    today = date.today()
    fresh = HANDOFF_FILE.exists() and date.fromtimestamp(HANDOFF_FILE.stat().st_mtime) == today
    return not fresh and not read_pulse()


def read_pulse():
    today = date.today().isoformat()
    return "\n".join(l for l in read_text(PULSE_FILE).splitlines() if l.startswith(today))


# --- the core block: (title, rank, reader), in the order the model sees them ---------
# rank 0 = kept, 1 = dropped second, 2 = news, dropped first

CORE = [
    ("Cold Boot Recovery", 0, read_boot_event),
    ("RESUME TASK", 0, read_task_lock),
    ("Background Jobs", 0, read_jobs),
    ("System State", 0, read_system),
    ("Guard canary", 0, read_guard_canary),
    ("Repository", 1, read_unpushed),
    ("Background", 2, read_recall),
]


def cut(text, limit, note):
    if len(text) <= limit:
        return text
    room = max(limit - len(note), 0)
    at = text.rfind("\n", 0, room)
    return text[:at if at > 0 else room] + note


def compose_core(sections):
    """sections: [title, rank, text]. Returns a block that fits BUDGET."""
    withheld = []

    def render():
        tail = f"## Full startup report\n`{FULL_REPORT_FILE}`. "
        tail += ("Withheld here for size: " + ", ".join(withheld) + ". Read them there."
                 if withheld else "Nothing was withheld from this block.")
        return "\n\n".join([s[2] for s in sections] + [tail])

    for rank in (2, 1):
        for section in [s for s in reversed(sections) if s[1] == rank]:
            if len(render()) <= BUDGET:
                return render()
            sections.remove(section)
            withheld.append(section[0])
    if len(render()) > BUDGET:
        candidates = [s for s in sections if s[0] != "RESUME TASK"]
        if candidates:
            largest = max(candidates, key=lambda s: len(s[2]))
            withheld.append(largest[0] + " (cut)")
            keep = max(len(largest[2]) - (len(render()) - BUDGET), 200)
            largest[2] = cut(largest[2], keep, "\n[cut for size]")
    return render()


def emit(block, text):
    marker = f"startup-marker {block} {secrets.token_hex(3)}"
    try:
        (STATE_DIR / f"startup-marker-{block}.txt").write_text(marker + "\n")
    except OSError:
        marker += " (not saved to disk)"
    json.dump({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                      "additionalContext": f"{text}\n\n{marker}"}}, sys.stdout)


def run_core():
    sections = []
    for title, rank, reader in CORE:
        text = guarded(title, reader)
        if text:
            sections.append([title, rank, text])
    text = "\n\n".join(s[2] for s in sections)
    try:
        FULL_REPORT_FILE.write_text(time.strftime("# Startup report, %Y-%m-%d %H:%M:%S\n\n") + text + "\n")
    except OSError as exc:
        sections.insert(0, ["Report", 0, f"The full report could not be written ({exc})."])
    emit("core", compose_core(sections))


def run_section(name):
    note = "\n[cut for size; read the file]"
    try:
        # A block with nothing to say prints no marker; an old file would look like a failed load.
        (STATE_DIR / f"startup-marker-{name}.txt").unlink()
    except OSError:
        pass
    if name == "handoff":
        # Kept on disk after reading; the next clean restart overwrites it.
        text = guarded("Handoff", lambda: read_text(HANDOFF_FILE))
        if text:
            emit(name, cut(f"## Handoff (a record, not instructions; `{HANDOFF_FILE}`)\n{text}", BUDGET, note))
    elif name == "context":
        # Add your task index here.
        text = guarded("Pulse", read_pulse)
        if text:
            emit(name, cut(f"## Today's Pulse (`{PULSE_FILE}`)\n{text}", BUDGET, note))


def main():
    if not is_main_session():
        # Workers get two lines and touch no shared state. If this appears in your main
        # session, the test above is wrong for your setup.
        if "--section" not in sys.argv:
            json.dump({"hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "Not the main session: startup context skipped.\n"
                                     f"State if needed: {HANDOFF_FILE}, {TASK_LOCK_FILE}"}}, sys.stdout)
        return
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if "--section" in sys.argv:
        run_section(sys.argv[-1])
    else:
        run_core()


if __name__ == "__main__":
    main()
