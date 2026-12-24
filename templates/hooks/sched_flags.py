#!/usr/bin/env python3
"""Minimal outside scheduler: turns due jobs into files in a queue the session reads.

Why: a job scheduled inside the session dies with the session, and re-creating jobs at
every start loses or doubles them. Here an operating-system timer (launchd, systemd,
cron) runs this script every 60 s, whether or not a session is alive.

Claude Code mechanism: only --drain depends on it. Register
`python3 ~/your-agent/hooks/sched_flags.py --drain` under hooks.UserPromptSubmit; what it
prints is added to the turn. That event fires when a prompt is submitted, so a flag waits
in the queue while the session is idle unless something else wakes the session.
Register one drain, not two: this one or the one in docs/04-os-integration.md. Each takes
every .json file in the queue.

Registry, ~/.agent/state/background-tasks.json (this script reads it and never writes it):
  {"crons":    [{"name": "daily-check", "schedule": "0 9 * * *", "durable": true,
                 "prompt": "Run the daily check."}],
   "oneshots": [{"name": "renew-cert", "schedule": "30 14 3 5 *", "active": true,
                 "prompt": "Renew the certificate."}],
   "monitors": []}

A flag from this script names the job and nothing else. The session looks the name up in
the registry and follows the prompt of the ACTIVE entry there, so the flag's text never
carries an instruction. A note another program put in the queue is shown as its message,
wrapped as data and cut at 300 characters; the whole note stays in processed/.

How you know it works: the state file is rewritten on each run. session-startup.py calls
the scheduler down when that file is over 5 minutes old or shows 3 failed runs in a row.
Have a job outside the session check the same thing; a scheduler cannot report its own
absence.
"""

import importlib
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

STATE_DIR = Path.home() / ".agent" / "state"
REGISTRY = STATE_DIR / "background-tasks.json"
STATE = STATE_DIR / "sched-flags-state.json"
QUEUE = Path.home() / ".agent" / "flag_queue"
MAX_LATE = timedelta(hours=24)


def is_true(value, default):
    """People and scripts both edit the registry, so "false" arrives as text too, and a
    non-empty string is truthy. Retired jobs were revived that way."""
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


def active_jobs(registry):
    """The one rule for which jobs are live. An active one-shot counts as durable even when
    the key is missing; entries marked inactive or superseded stay as history only."""
    jobs = {}
    for kind in ("crons", "oneshots"):
        for entry in registry.get(kind, []):
            one_shot = kind == "oneshots"
            keep = is_true(entry.get("durable"), False) or (one_shot and is_true(entry.get("active"), True))
            if not keep or not is_true(entry.get("active"), True) or entry.get("superseded_by"):
                continue
            name = entry.get("name") or "unnamed"
            jobs[name] = {"name": name, "schedule": str(entry.get("schedule") or ""), "one_shot": one_shot}
    return list(jobs.values())


def field(text, low, high):
    values = set()
    for part in text.split(","):
        base, _, step = part.partition("/")
        if base == "*":
            first, last = low, high
        elif "-" in base:
            first, last = (int(x) for x in base.split("-"))
        else:
            first = int(base)
            last = high if step else first
        if not low <= first <= last <= high:
            raise ValueError(f"{part!r} is outside {low}-{high}")
        values.update(range(first, last + 1, int(step or 1)))
    return values


def cron_matcher(expression):
    """Five numeric fields. If both day fields are restricted, either one may match."""
    parts = expression.split()
    if len(parts) != 5:
        raise ValueError(f"need 5 fields: {expression!r}")
    minutes, hours = field(parts[0], 0, 59), field(parts[1], 0, 23)
    days, months = field(parts[2], 1, 31), field(parts[3], 1, 12)
    weekdays = {d % 7 for d in field(parts[4], 0, 7)}
    either = not parts[2].startswith("*") and not parts[4].startswith("*")

    def matches(t):
        day, weekday = t.day in days, (t.weekday() + 1) % 7 in weekdays
        return (t.minute in minutes and t.hour in hours and t.month in months
                and ((day or weekday) if either else (day and weekday)))
    return matches


def latest_due(matches, since, now):
    t = now.replace(second=0, microsecond=0)
    while t > since:
        if matches(t):
            return t
        t -= timedelta(minutes=1)
    return None


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


def enqueue(name, due):
    """The file name is fixed by job and due time, so a repeat after a crash is harmless."""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    file_name = due.strftime("%Y%m%dT%H%M") + "-" + safe_name + ".json"
    if not (QUEUE / "processed" / file_name).exists():
        flag = {"source": "scheduler", "job": name, "due": due.isoformat(timespec="minutes")}
        write_atomic(QUEUE / file_name, flag)


def run(now):
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    entries, errors = state.setdefault("entries", {}), []
    try:
        jobs = active_jobs(json.loads(REGISTRY.read_text()))
        carried = []
        for job in jobs:
            name = job["name"]
            try:
                matches = cron_matcher(job["schedule"])
            except Exception as exc:
                print(f"bad schedule for {name}: {exc}", file=sys.stderr)
                continue
            carried.append(name)
            seen = entries.get(name)
            if not seen or seen["schedule"] != job["schedule"]:
                # First sight: a one-shot may already be due, a recurring job starts now.
                start = now - MAX_LATE if job["one_shot"] else now
                seen = entries[name] = {"schedule": job["schedule"], "checked": start.isoformat()}
            since = datetime.fromisoformat(seen["checked"])
            if not job["one_shot"]:
                # A recurring job more than a day late is skipped; a one-shot still fires.
                since = max(since, now - MAX_LATE)
            due = None if seen.get("done") else latest_due(matches, since, now)
            if due:
                enqueue(name, due)
                seen["last_fired"] = due.isoformat()
                seen["done"] = job["one_shot"]
            seen["checked"] = now.isoformat()
        state["carried"] = carried
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        print(errors[-1], file=sys.stderr)
    state["last_run"] = now.isoformat()
    state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1 if errors else 0
    write_atomic(STATE, state)
    return 1 if errors else 0


# Keep one drain small. The system this was written from saw hook output cut at about 10,000
# characters, and a flag that was cut off and archived is a job that never ran.
DRAIN_CHARS = 6000
FLAG_CHARS = 300  # a flag names a job and a time, a note carries a message; anything longer is cut, so one line cannot fill the drain


def drain():
    """Main session only: draining archives the flags, so a worker would steal them."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if not importlib.import_module("session-startup").is_main_session():
        return 0
    from relay import wrap
    waiting, shown = sorted(QUEUE.glob("*.json")), 0
    for i, path in enumerate(waiting):
        try:
            flag = json.loads(path.read_text())
            text = str(flag.get("message") or f"job={flag['job']} due={flag['due']}")
            if len(text) > FLAG_CHARS:
                mark = f" [cut; whole note: processed/{path.name}]"
                text = text[:max(FLAG_CHARS - len(mark), 0)] + mark
            line = wrap(f"flag:{flag['source']}", text)
        except Exception as exc:
            # Say so and move on, or one bad file blocks the queue at every turn.
            line = wrap("flag:unreadable", f"{path.name}: {type(exc).__name__}"[:FLAG_CHARS])
        if shown and shown + len(line) > DRAIN_CHARS:
            # A flag is archived only once it has been printed. The rest wait for the next prompt.
            print("[FLAG]", wrap("flag:queue", f"{len(waiting) - i} more waiting"), flush=True)
            break
        print("[FLAG]", line, flush=True)
        shown += len(line)
        (QUEUE / "processed").mkdir(exist_ok=True)
        path.replace(QUEUE / "processed" / path.name)
    return 0


if __name__ == "__main__":
    sys.exit(drain() if "--drain" in sys.argv else run(datetime.now()))
