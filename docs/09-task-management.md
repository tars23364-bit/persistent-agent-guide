# Task Management

A persistent agent that runs across sessions needs to track commitments. Not
everything belongs in memory or git issues — some things are promises the agent
made to the operator, with due dates, priorities, and external visibility. This
chapter covers three things that have to survive the end of a session: what was
promised (task files), where the agent was in the current job (the task lock), and
what must happen at a given time (the scheduler).

## Why File-Based Tasks

You might wonder why not just use GitHub Issues, Jira, or Apple Reminders
directly as the task store. Three reasons:

1. **Context richness.** A task file can hold arbitrary markdown — commands to
   run, partial outputs, links to relevant files, decision history. External
   systems have structured fields that don't accommodate this.
2. **Offline availability.** Files on disk need no API calls, no auth tokens and
   no rate limits. The agent can read its task list during startup in
   milliseconds.
3. **Source of truth clarity.** When two systems both claim to be authoritative,
   you get drift. Pick one source of truth (files) and treat everything else as
   a display layer.

The trade-off is that you need reconciliation with external systems — but that
turns out to be simpler than bidirectional sync.

## Architecture

```text
~/.agent/tasks/                         # Source of truth, one file per task
    fix-serial-timeout.md
    upgrade-dependencies.md
~/.agent/state/task.lock                # Where the main session is, mid-task
~/.agent/state/background-tasks.json    # Registry of scheduled jobs

~/your-agent/scripts/task-index.py      # Builds the startup index, reconciles
~/your-agent/scripts/lock-update.sh     # Appends to the task lock
~/your-agent/hooks/sched_flags.py       # Run every minute by the operating system

External list (Apple Reminders, Todoist, ...)   # Display layer for the operator
```

The data flow is:

1. The agent creates a task file and, if the operator has to act on it, mirrors it
   to the external list.
2. On each session startup, `task-index.py` reads the task files, builds a slim
   index, and checks the external list for discrepancies.
3. The index and any active task lock are put in front of the model.
4. The agent works from the index during the session, updating files as needed.
5. Outside any session, the scheduler reads the registry and queues what is due.

## Task File Format

Each task is a markdown file with YAML frontmatter followed by freeform
markdown body -- context, steps, commands, notes:

```markdown
---
title: Fix serial port timeout on reconnect
status: active
priority: high
due: 2026-04-15
reminder_id: ABC123-DEF456
created: 2026-04-10
---

## Context

The USB-serial adapter drops connection after ~4 hours. Current workaround
is manual `screen` reconnect. Need to add auto-retry logic to the monitor
daemon.

## Steps

1. Add exponential backoff to serial_monitor.py
2. Test with forced disconnect (unplug/replug)
3. Verify log output captures reconnection events

## Notes

- 2026-04-10: Initial investigation. Timeout is in the pyserial layer.
- 2026-04-12: Backoff logic drafted, needs testing on hardware.
```

### Field Reference

| Field | Values | Notes |
|-------|--------|-------|
| `title` | Free text | Short, descriptive — this shows in the startup index |
| `status` | `backlog`, `pending`, `active`, `blocked`, `completed`, `cancelled` | See lifecycle below |
| `priority` | `high`, `medium`, `low`, `none` | Affects sort order, and whether an undated task is listed |
| `due` | `YYYY-MM-DD` or `none` | Optional — only set when there's a real deadline |
| `reminder_id` | One or more IDs from the external list, comma-separated, or `none`, `internal`, `calendar` | See below |
| `created` | `YYYY-MM-DD` | When the task was created |

Three words in `reminder_id` mean "no entry on the operator's list", for different
reasons:

- **`none`**: nobody has filled it in. On a dated task this gets flagged.
- **`internal`**: the date is the agent's own deadline. Nothing to show the operator.
- **`calendar`**: a dated calendar event already carries it. Put the event ID in the
  body.

An earlier version of this chapter had only `none`, so a forgotten reminder and a
deliberate decision looked the same.

Put notes in the body, not after a value. In the source system,
`status: completed  # closed on Monday` did not equal `completed`, and the closed task
kept showing as overdue. The parser below strips such comments.

### Filenames

Use slugs: lowercase, hyphenated, descriptive.

```text
fix-serial-timeout.md       # Good
upgrade-dependencies.md     # Good
task-47.md                  # Bad — meaningless
Misc Stuff.md               # Bad — not a slug
```

The filename is the stable identifier. Don't rename task files after creation —
other systems may reference the slug.

## Status Lifecycle

```text
backlog ──→ pending ──→ active ──→ completed
                │          │
                │          └──→ blocked ──→ active
                │
                └──→ cancelled
```

- **backlog** -- No timeline. "Build this someday." Left out of the startup index,
  even if it has a date. Promote it to `pending` when the date becomes real.
- **pending** -- Planned. Has a date or a trigger condition.
- **active** -- Currently being worked on. Only a few tasks should be active at
  once.
- **blocked** -- Waiting on something external (hardware delivery, API access,
  another person). Include what it's blocked on in the file body.
- **completed** -- Done. Keep the file for a while, then archive it.
- **cancelled** -- Dropped. Same retention as completed.

### When to Create Tasks

Not everything is a task. Use this heuristic:

- **Create a task** for commitments that span multiple sessions, have due dates,
  or the operator would want to see on their phone or watch.
- **Don't create tasks** for single-session work, trivial fixes, or things
  tracked elsewhere (like git issues for code work).

The goal is a task list that's useful, not comprehensive. If it'll be done
this session and doesn't need external visibility, it's not a task. It's
just work. Use the task lock (below) for mid-session state instead.

## The Startup Index

Loading every task file into context at startup would be wasteful, and so is one line
for each open task. The index lists only what a session might act on: tasks with a
date, and undated ones marked high priority. The rest become a single count with the
folder path. Backlog items are left out.

If you copied the earlier script, change two things. It listed backlog and undated
tasks, which buried the deadlines. And it skipped any file it could not parse without a
word, so a short list read as a complete one. A dropped file has to be named.

### Index Script

```python
#!/usr/bin/env python3
"""task-index.py: print the startup task index."""
import re
from datetime import date
from pathlib import Path

TASKS_DIR = Path.home() / ".agent" / "tasks"
CLOSED = ("completed", "cancelled")
ALIASES = {"done": "completed", "closed": "completed", "in-progress": "active"}
RANK = {"high": 0, "medium": 1, "low": 2}


def parse(path):
    front = re.match(r"---\n(.+?)\n---", path.read_text(), re.DOTALL).group(1)
    pairs = (line.split(":", 1) for line in front.splitlines() if ":" in line)
    task = {key.strip(): value.strip() for key, value in pairs}
    for key in ("status", "priority", "due", "reminder_id"):
        task[key] = re.sub(r"(^|\s+)#.*$", "", task.get(key, "")) or "none"
    status = task["status"].lower()
    task["status"] = ALIASES.get(status, status)
    task["date"] = None if task["due"] == "none" else date.fromisoformat(task["due"][:10])
    if not task.get("title"):
        raise ValueError("no title")
    return task


def load_tasks():
    tasks, unreadable = [], []
    for path in sorted(TASKS_DIR.glob("*.md")):
        try:
            tasks.append(parse(path))
        except Exception:
            unreadable.append(path.name)
    return tasks, unreadable


def when(due):
    days = (due - date.today()).days
    if days < 0:
        return f"(overdue: {due})"
    if days == 0:
        return "(due today)"
    return f"(due in {days}d)" if days <= 7 else f"(due {due})"


def format_index(tasks):
    active = [t for t in tasks if t["status"] not in CLOSED + ("backlog",)]
    active.sort(key=lambda t: (t["date"] is None, RANK.get(t["priority"], 3),
                               t["date"] or date.max))
    listed = [t for t in active if t["date"] or t["priority"] == "high"]
    lines = []
    for t in listed:
        tag = f"[{t['priority']}] " if t["priority"] in ("high", "medium") else ""
        lines.append(f"- {tag}{t['title']} {when(t['date']) if t['date'] else ''}".rstrip())
    if len(active) > len(listed):
        lines.append(f"- (+{len(active) - len(listed)} undated tasks not listed: ~/.agent/tasks)")
    return lines or ["No active tasks."]


if __name__ == "__main__":
    if not TASKS_DIR.is_dir():
        raise SystemExit(f"no task folder at {TASKS_DIR}")
    tasks, unreadable = load_tasks()
    print("\n".join(format_index(tasks)))
    if unreadable:
        print(f"[reconcile] {len(unreadable)} task file(s) could not be read and are "
              f"missing from this index: {', '.join(unreadable)}")
```

Dated tasks come first, ordered by priority and then by date. A low-priority task due
tomorrow can therefore sit below a high-priority one due next month.

### What the Agent Sees

```text
## Tasks
- [high] Fix serial port timeout on reconnect (due in 3d)
- [medium] Upgrade monitoring dependencies (due 2026-04-20)
- (+6 undated tasks not listed: ~/.agent/tasks)
[reconcile] 1 task file(s) could not be read and are missing from this index: deploy-staging.md
```

This is enough for the agent to know what's on the plate. When it needs detail on a
specific task, it reads the individual file.

### Calling from the Startup Hook

Add a reader like this to your startup hook
([`session-startup.py`](../templates/hooks/session-startup.py) has a marked place for
it). When the index cannot be built, it says so. An empty section would look like an
empty task list:

```python
import subprocess
import sys
from pathlib import Path

INDEX = Path.home() / "your-agent" / "scripts" / "task-index.py"


def read_tasks():
    try:
        run = subprocess.run([sys.executable, str(INDEX)],
                             capture_output=True, text=True, timeout=15)
        if run.returncode == 0 and run.stdout.strip():
            return "## Tasks\n" + run.stdout.strip()
        problem = f"exit {run.returncode}"
    except Exception as exc:
        problem = type(exc).__name__
    return f"## Tasks\nThe task index could not be built ({problem}). Deadlines are unknown."
```

To check the whole path, create a task due tomorrow and a file with broken
frontmatter. Then ask a fresh session what is due, and which file could not be read.

## Reconciliation with External Systems

The most useful pattern is **file-authoritative, one-way sync with
reconciliation**. The agent's task files are the source of truth. The external
system (Apple Reminders, Todoist, a shared calendar) is a display layer for
the operator -- they see tasks on their phone or watch, and can mark them done
or delete them there.

### Why Not Bidirectional Sync

Bidirectional sync between an AI agent's files and an external task manager
sounds elegant but creates nightmares:

- Conflict resolution requires heuristics that break in edge cases.
- The external system has its own data model (subtasks, tags, recurrence) that
  doesn't map cleanly to your file format.
- Debugging sync issues burns more time than the sync saves.

Instead: the agent writes to files and pushes to the external system. The
operator can *read* tasks in the external system and *complete* or *delete* them
there. The reconciliation step catches these actions and asks the agent what to
do.

### Reconciliation Logic

**The query must include completed items.** The list command in the source system returns
only open ones by default. Check yours. Without the completed ones, a reminder the
operator ticked off looks deleted, and the "marked done" branch below can never run. The
earlier version of this chapter did not say so.

**A failed query is not an empty list.** If the call fails and you pass on an empty
list, every tracked task looks as if its reminder was deleted. Pass `None` and say
nothing was compared. If your query has a maximum count, items beyond it look deleted
too.

**An unreadable task file is not a missing one.** While the index reports one, the code
below offers no untracked items, because that file may already track one of them.

Add these functions to `task-index.py`. Call `reconcile(tasks, load_reminders())`, and print
each line it returns after the index, with `[reconcile]` in front. `LIST_CMD` is a
placeholder: use your own tool's command, and convert its output to a list of items with
`id`, `title` and `completed`:

```python
import json
import subprocess
from datetime import date, timedelta

LIST_CMD = ["your-list-tool", "list", "--json", "--include-completed"]
NO_ENTRY = {"", "none", "internal", "calendar"}
HORIZON = timedelta(days=183)


def load_reminders():
    try:
        run = subprocess.run(LIST_CMD, capture_output=True, text=True, timeout=10)
        items = json.loads(run.stdout) if run.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return items if isinstance(items, list) else None


def reconcile(tasks, reminders):
    """tasks: from task-index.py. reminders: open AND completed, or None if unreadable."""
    if reminders is None:
        return ["The external list could not be read. Nothing was compared."]
    by_id = {r["id"]: r for r in reminders}
    issues, tracked = [], set()
    for task in tasks:
        ids = {part.strip() for part in task["reminder_id"].split(",")} - NO_ENTRY
        tracked |= ids
        if task["status"] in ("completed", "cancelled"):
            continue
        for rid in sorted(ids):
            if rid not in by_id:
                issues.append(f'"{task["title"]}": reminder deleted. Still active?')
            elif by_id[rid].get("completed"):
                issues.append(f'"{task["title"]}": marked done externally. Close the task?')
        dated = task["date"] and task["date"] <= date.today() + HORIZON
        if dated and task["status"] != "backlog" and task["reminder_id"] == "none":
            issues.append(f'"{task["title"]}": dated, but the operator cannot see it.')
    if load_tasks()[1]:  # an unreadable file may track one of the items below
        return issues
    for r in reminders:
        if r["id"] not in tracked and not r.get("completed"):
            issues.append(f'"{r["title"]}": exists externally, no task file. Track it?')
    return issues
```

### Key Principle: Never Auto-Resolve

Reconciliation surfaces discrepancies as questions, not as actions. The agent
should present them to the operator:

```text
[reconcile] "Fix serial timeout": marked done externally. Close the task?
[reconcile] "Buy new calipers": exists externally, no task file. Track it?
```

Why? Because the operator might have completed the reminder for a reason the
agent doesn't know about, or they might have created a reminder that doesn't
need agent tracking. Auto-resolving would either lose tasks or create noise.

- Reminder deleted but task file still active → ask, don't auto-cancel
- Reminder marked complete but task file active → ask, don't auto-complete
- Reminder exists with no task file → offer to track, don't assume

Ask where the operator reads. A question left in the session window may never reach
them; see [Provenance](19-provenance.md).

## Creating Tasks

When the agent creates a new task:

1. Write the task file to `~/.agent/tasks/<slug>.md`.
2. Decide whose date it is, and where it should show:

| The date is... | Where it shows | `reminder_id` |
|---|---|---|
| Something the operator will act on, within about six months | Their reminders list | The returned ID |
| Something the operator will act on, further out | A dated event on their calendar | `calendar` |
| Already on their calendar, such as an appointment | Nothing to add | `calendar` |
| The agent's own: a build, a check, a message it will send | The startup index only | `internal` |

3. Create the entry in the same turn as the file. In one incident this step was skipped
   late in a long session, so the deadline was not on the operator's phone.

**Why far dates go on the calendar.** The operator looks at the reminders list daily and
clears it. A reminder for next year looks like an open to-do, and gets ticked off. That
happened in the source system. A calendar event stays out of the way until its date.

**Why the agent's dates stay off the list.** When the source system sorted its flagged
tasks, most turned out to be the agent's own deadlines. On the operator's phone they
are noise, and noise gets ticked off along with the real items.

To check the split, read the external list. Each item should be something the operator
would do themselves.

## Completing Tasks

When completing a task, update both sides:

1. Set `status: completed` in the task file's frontmatter.
2. Mark the external entry as done (via CLI/API).
3. Leave the file where it is. Your archive job moves it later, **if you have built
   one** (see [Archive Closed Tasks](#archive-closed-tasks)).

### Close the Books Before the Next Thing

The step most often lost is the last one. The real work succeeds, something follows from
it, attention moves there, and the message is never archived or the flag never cleared.
The next session then finds an item that looks unhandled and may do it again.

- Finish the current item's bookkeeping before starting what it led to.
- Better, join the action and its cleanup in one command, so nothing can be interleaved:
  `handle-item item.json && mv item.json processed/`. The move runs only if the action
  reported success. Put nothing between them, such as a pipe, that hides the action's
  exit status.

A crash between the two halves is still possible, so make a repeat harmless where you
can. To check, look for items in your queues that are older than the work they asked for.

## The Task Lock: Crash Recovery for In-Flight Work

Task files track *commitments* — multi-session work with due dates and external
visibility. They are not the right tool for "I am three steps into a refactor right now
and the session might restart." That state is too granular and too short-lived for a
task file, but losing it makes a fresh session work out again where it was.

The **task lock** (`~/.agent/state/task.lock`) fills that gap. Write it when you start a
substantive task, add to it as you progress, and delete it when you finish. If a session
restarts for any reason — context hygiene, a crash, a compaction event — the next one
reads the lock and resumes instead of asking "what were we doing?"

### Format: A Head, Then Dated Blocks

```text
TASK: Refactor the startup hook to consolidate context gathering
STEP: Move the usage check into the main hook; test a cold start
CONTEXT: hooks/session-startup.py; the old script is scripts/usage-check.py
TIMESTAMP: 2026-03-15T14:30-0700
UPDATE 15:10 — Usage check moved, cold start passes. Next: delete the old script
  and remove its entry from settings.json.
TIMESTAMP: 2026-03-15T15:10-0700
UPDATE 16:25 — Old script gone. Next: run the hook with no network and confirm
  it reports the failed check instead of printing nothing.
TIMESTAMP: 2026-03-15T16:25-0700
```

- **TASK** — the task name, one line.
- **STEP** — the first concrete action.
- **CONTEXT** — pointers (file paths, doc sections, job IDs) the resuming session
  needs. Pointers, not prose.
- **UPDATE** — what changed, and the next action. "Worked on the hook" is no use to a
  cold session. "Next: run the hook with no network" is.

**The newest block is the instruction. It overrides `STEP`**, which goes stale within
hours. An earlier version of this chapter had four fixed fields and said to rewrite
`STEP` in place. If you copied it, change both the writer and the reader: on a lock that
has grown, "start on STEP" sends the next session to the oldest instruction in the file.

### Append with a Script

```bash
#!/bin/bash
# lock-update.sh: append one UPDATE block to the task lock; the text comes in on stdin.
set -euo pipefail
LOCK="$HOME/.agent/state/task.lock"
[ -f "$LOCK" ] || { echo "no lock at $LOCK" >&2; exit 1; }
body="$(cat)"
[ -n "$body" ] || { echo "empty text on stdin" >&2; exit 1; }
{
    printf 'UPDATE %s — ' "$(date +%H:%M)"
    printf '%s\n' "$body" | sed '2,$s/^/  /'
    printf 'TIMESTAMP: %s\n' "$(date +%Y-%m-%dT%H:%M%z)"
} >> "$LOCK"
```

Call it with a quoted heredoc (`<<'EOF'`), so that backticks and `$` in the text are not
run by the shell. Two details matter:

- **The script reads the clock.** Times typed by the model were wrong often enough in the
  source system to become a rule.
- **Continuation lines are indented.** A line in the text that happens to start with
  `UPDATE 12:00` is then not taken for a new block.

### How the Resume Works

The startup hook puts the lock in front of the model as a **directive to resume**, not as
background. It shows the task line and the newest whole blocks that fit a size limit
(about 3,500 characters in the source system), newest last, with a pointer to the full
file. Cutting a long lock from the top would show the oldest state and hide the live
instruction. The reader is in [Context Management](03-context-management.md), and in
[`session-startup.py`](../templates/hooks/session-startup.py).

**A stale lock is set aside, not obeyed.** The template treats a lock file untouched for
24 hours as abandoned. It renames the file to `task.lock.stale` and says so. Age comes
from the file's modification time, not from the stamps inside. The source system instead
deletes such a lock without a word, which is worse: after two days away, unfinished work
is gone and nobody is told.

**The lock is the instruction.** With a fresh lock, the agent starts on the newest block.
It does not present the lock and ask what to do. The operator already authorized this
work, and asking again at every restart defeats the point. The lock carries the work
forward, not new permission: a step that needed the operator's yes still needs it.

To check it, put ten blocks in a scratch lock and start a session. It should act on the
last one.

### Keep Deadlines Visible

A resume directive makes the agent dive straight in, and a multi-day lock does so at
every start. In one incident a dated reply slipped a day that way, with the deadline
sitting in the index further down. So end the resume block with one line:

```text
Dated tasks the lock must not hide (due within 3d): Send the test report (due 2026-03-17)
— plus 1 overdue in the Tasks index below. The lock still wins; this line is visibility.
```

Give the index script a second mode that prints this line and nothing else: open tasks
due within three days, and a count of overdue ones. To check it, set a lock on one
project, make a task in another due tomorrow, and see whether a fresh session mentions it.

### One Lock per Long-Lived Session

The lock belongs to the main session. A helper that "helpfully" writes it sends the next
session after the helper's step. If you run a second long-lived session, give it its own
lock, handoff and inboxes in its own folder, and have it read none of the main one's.

Two layers keep helpers out in the source system:

1. **The brief.** Helpers are told not to write the lock, and to put next steps in their
   report.
2. **A guard before file edits.** It refuses the call when the payload carries an
   `agent_id`, which marks a subagent there, and the path resolves to the lock. It
   compares resolved paths, so a relative path or a link does not get around it.

Know what the guard misses. It covers the editing tools, not shell writes. And a worker
running as its own headless process carries no such mark, so that worker's own permission
file has to exclude the path.

Decide what a broken guard does. The source system's guard refuses the call if it crashes
or hangs while the input names the lock, and lets other edits through. A guard that
cannot start at all needs a setting in the harness as well; the
[safety chapter](08-safety.md) covers both. In the source system a self-test at session
start reports that case; it does not refuse the call. Test with a stand-in file that the guard
treats the same way, not with the real lock.

### Lock vs. Task File

They answer different questions and coexist:

| | Task file | Task lock |
|---|-----------|-----------|
| Question answered | *What are my commitments?* | *Where am I in the current task?* |
| Lifespan | Days to weeks | Minutes to days |
| Count | Many, one for each commitment | One for each long-lived session |
| Granularity | Whole task + history | The next step, and how it got there |
| On restart | Loaded as the task index | Loaded as a resume directive |

A task lock points *at* a task file when the in-flight work belongs to a tracked
commitment (`CONTEXT: ~/.agent/tasks/startup-refactor.md`), but plenty of
substantive work — a focused refactor, a one-session investigation — gets a lock
without ever warranting a task file.

### When to Use It

- **Write a lock** for any task that spans more than a few turns -- anything
  you'd mention in a handoff note.
- **Don't bother** for single-shot work: a quick question, a one-line fix, a
  message reply.
- **Append at each step.** A lock whose last block is an hour behind resumes you in
  the wrong place -- worse than no lock, because it reads as current.
- **Delete it on completion.** A leftover lock tries to resume work that's already
  done. The staleness check is a backstop, not a substitute for cleaning up.

## Scheduled Work Outlives the Session

"Check the certificate on the third" is neither a task the agent is working on nor a
step in a lock. Something has to wake the agent at that time. This is the part a rebuilt
agent loses first, because a harness's own timers look like enough until a session ends.

A timer held inside a session dies with it. Having each new session re-create the timers
is slow and drops some: in the source system, five live one-time jobs were once missing
from the list offered for re-creation, because the restore code did not read that part of
the file. So keep the schedule outside the session:

1. **One registry file** lists each job: a name, a schedule, whether it is active, and
   the prompt to follow.
2. **A small worker**, started by the operating system every minute, reads the registry
   and never writes it. It keeps its own state file with the time it last looked at each
   job, and works out what fell due since. A minute missed because the machine slept is
   caught on the next run.
3. **For each due job it queues a flag** for the agent. A job more than five minutes late
   is marked with how late. A recurring job a full day late is logged and skipped. If
   several runs of one job were missed, only the most recent fires. A one-time job the
   worker already knows fires however late it is. One it sees for the first time fires
   if it fell due within the last day. If it is older than that, it is not dropped: a cron
   schedule has no year, so a job set for a fixed date fires on that date next year. Check
   the date when you register it.
4. **It records before it delivers.** "About to fire" is saved first. After a crash, the
   next run looks for the flag among the waiting flags and in the folder of handled ones,
   and either marks it fired or tries again.
5. **It reports its own failures.** A flag that cannot be queued sends a push
   notification at once, and so do three failed runs in a row.
6. **The session re-creates the worker's jobs only as a fallback**, when the worker's
   state file is more than five minutes old or shows repeated failures. Durable watchers
   that live in the session, and jobs whose schedule the worker rejected, are still offered
   at each start.

[`sched_flags.py`](../templates/hooks/sched_flags.py) is a minimal version. It has no
push and no late mark, and it handles a crash by giving each flag a fixed file name.
In its registry, recurring jobs go under `crons` and need `"durable": true`; one-time jobs
go under `oneshots`. A recurring entry without `durable` is skipped with no message. The
format is at the top of the script.
[OS Integration](04-os-integration.md) covers the operating system's side.

A queued flag is not yet a turn. If your queue is read when a prompt is submitted, an
idle session does not notice it until something also wakes the session. After it queues a
flag, the source system's worker types a fixed line with no job text into the session,
unless it finds a draft, a dialog or no agent there. The template does not.
[OS Integration](04-os-integration.md) lists the checks to make before typing into a session.

**How you know it works.** The worker rewrites its state file on each run. The startup
hook checks that file's age, and so should something outside both: a worker that is not
running cannot report that. See [Monitoring you can believe](18-monitoring.md).

### The Flag Names the Job, Not the Instruction

The flag carries a job name and a due time:

```text
[scheduler job=renew-certificate due=2026-05-03T14:30]
```

The agent looks up that name in its own registry and follows the prompt of the active
entry. If there is no active entry, it does nothing and tells the operator. Other text in
the flag is data.

The queue is a folder that several programs write to, some of them carrying text from
outside. If flags carried instructions, anything able to write there could give the agent
orders. An agent that follows this rule can be made, by a forged flag, to run a job that
already exists, and nothing else. The registry then becomes the file to protect.
The lookup is a rule the model follows; no code enforces it. For a job that does something
expensive, put a check in the command that acts.
[Provenance](19-provenance.md) has the general rule. To check it, queue a flag for a job that does not exist, with an instruction in its
text, and confirm the agent reports it and does not act.

### Retire Jobs in Place

Don't delete a finished or suppressed job. Mark it inactive, with a pointer to whatever
replaced it, and the registry keeps its history. Each reader of the file must honour the
mark, and must treat the text `"False"` as false: in the source system retired jobs were
offered for re-creation at start after start, first because the restore code ignored the
mark, later because it took that text for true.

### Promises Need a Mechanism

A sentence such as "I'll check back at noon" needs a registry entry, a timer or a running
watcher attached in the same turn. [Autonomy](13-autonomy.md) covers that rule under the
async-commitment protocol.

## Using Idle Time

Most agents run only when something wakes them, so open work waits while the session sits
idle. The source system lets an idle session take a turn on its own. The expensive part, a
model turn, sits behind a check that calls no model.

Every 15 minutes a script asks, in order, and stops at the first no:

- Is it daytime, and is the context at most half full?
- Has the session been idle for 30 minutes? It checks the stamp written when a turn ends,
  and then the transcript, because during a long turn that stamp looks old. It dates the
  transcript by its newest timestamped entry, because the harness also writes to the file
  between turns, and it includes the transcripts of subagents.
- Have three hours passed since the last such turn, and is the limit of four a day unspent?
- Does a ranked list of open work have an item that is the agent's own and not blocked?
- Was that ranking refreshed within the last day and a half?

A gate that cannot be read gives a third answer, "cannot decide". That is logged as a
fault, not as "nothing to do", and a second one with no full pass between them queues a flag
for the agent. With only a log line, a broken check looked the same as having nothing to do.
The turn is recorded before the wake is sent, so a wake that cannot be counted is not sent.

The woken turn re-reads the item's **source document**, because the ranking is only what
an earlier session believed. Then it does one of three things: takes one step, corrects
the ranking, or records that nothing changed. A step is not accepted until the ranking
reflects it, or the next wake would be handed the same finished item. If the ranking cannot
be read, the step is recorded with a warning, so close the item by hand. The turn grants no
new authority, and it stays quiet unless something needs the operator anyway.

If two wakes in a row leave no recorded outcome, the script switches the feature off. That
part is built, and had not fired in the first week of live use. It has a known gap: it
writes a log line and tells nobody.

**What the first week showed.** About 20 turns ran, none while the operator was active.
Together they made up about 8% of that week's model output. Most went to a single item
that had been added to give the feature something to do. After that the list held nothing the
agent could take, and the checks cost no model calls. So the mechanism selects work and
does not create it. Show the operator the cost before you feed it more, and don't let such
a turn work on its own gates or ranking. The outcomes are the agent's own reports, so
check some against the files.

## Current State First in Every Project Document

A task file or a lock points at a project document, and the reader often sees only its
top: a capped read, a small model, a helper in a hurry. If the current state is the last
entry of a long log, that reader acts on history.

So give each project one entry document, and open it with a short block:

```markdown
## Situation
**What:** One to three lines: what this is and who it is for.
**Latest (2026-03-15):** The current state. Rewritten at each change, not appended to.
**Next:** The next step, and who or what it waits on.
```

The log and the history go below. Adding a dated entry there means rewriting **Latest** in
the same edit.

A small script checks the shape when you run it. It fails a document when the block is not the
first section, runs over 30 lines or lacks one of the three lines, when **Latest** has no
date or a time ahead of the clock, or when a dated heading further down is newer than
**Latest**. Run it on each project document you touch. When the source system adopted the
rule, more than half of its project documents had no state heading near the top.

## Practical Tips

### Don't Over-Track

The biggest risk with a task system is creating tasks for everything. This
leads to a cluttered index that the agent (and operator) learns to ignore.

### Keep Task Files Self-Contained

A task file should have enough context that the agent can pick it up cold — no
dependency on conversation history or session state. Include relevant commands,
file paths, and decision rationale in the body.

### Archive Closed Tasks

Closed files pile up unless something moves them. An earlier version of this chapter said
the reflection cycle does it. In the source system nothing did: the rule existed, but the
reflection script had no such step, and the reflection agent is not allowed to touch task
files. If you want archiving, schedule it:

```bash
#!/bin/bash
# archive-tasks.sh: move closed task files that have not changed for a week.
TASKS="$HOME/.agent/tasks"
[ -d "$TASKS" ] || { echo "no task folder at $TASKS" >&2; exit 1; }
mkdir -p "$TASKS/archive"
find "$TASKS" -maxdepth 1 -name '*.md' -mtime +7 | while IFS= read -r f; do
    status=$(awk '/^status:/ {print tolower($2); exit}' "$f")
    case "$status" in
        completed|cancelled|done|closed) mv -n "$f" "$TASKS/archive/" ;;
    esac
done
```

The index does not read the subfolder. Close the external entry first, or reconciliation
will offer the leftover reminder as something new.

### External System Choice

Any system with a CLI or API works, if it can report completed items:

- **Apple Reminders** — Good if the operator is in the Apple ecosystem. Native
  CLI tools or AppleScript bridges work.
- **Todoist** — Good REST API, cross-platform.
- **Linear / GitHub Issues** — Good if tasks are code-related.
- **Google Tasks** — Accessible via Google API but less featured.

The key is that the external system is a *display layer*, not the source of
truth. Don't try to use its data model as your own.

### Handling Overdue Tasks

The index script marks overdue tasks explicitly. But the agent should also have
a rule about what to do with them:

```markdown
# In your rules file:
When a task is overdue:
- Mention it early in the session, not buried in context.
- Ask the operator: still relevant? New deadline? Drop it?
- Don't silently carry overdue tasks session after session.
```

## On another harness

Task files, the registry and the scheduler belong to the operating system and move with
you. These parts lean on Claude Code:

| Here, in Claude Code | What is needed underneath | How to test it |
|---|---|---|
| `SessionStart` hook output | A script runs at session start and its output reaches the model, with the newest lock block uncut | Put ten blocks in a scratch lock and a task due tomorrow; a fresh session acts on the last block and names the task |
| `PreCompact`, and `SessionStart` with the `compact` matcher | Whatever shrinks or resets the context is followed by the lock being delivered again | Force it in a scratch session and ask for the current step |
| `PreToolUse`, with `agent_id` in the payload | A gate outside the model sees the target path and whether a helper is calling, and can refuse | Have a helper write to a stand-in for the lock |
| `UserPromptSubmit` hook that reads the queue | Queued flags reach the model, and something can wake an idle session | Queue a flag while the session is idle, and time how long it waits |
| `CronCreate` timers, which are session-scoped | A timer that runs whether or not a session is alive | Schedule a job, end the session, and look for the flag after the due time |
| The session transcript on disk | A way to tell a quiet session from a long turn in progress | Read the signal in the middle of a long turn; it must say busy |

The operator's list is a separate choice. It needs to reach their phone and to report
completed items.

See [the harness map](15-harness-map.md) for per-harness detail.
