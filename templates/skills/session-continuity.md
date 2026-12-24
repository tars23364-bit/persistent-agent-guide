---
name: session-continuity
description: "Survive session death without losing work or context. Trigger on a
clean-restart command (/restart), when context is degrading, after a large task,
or whenever a task will span more than one session. Also defines what the
next session reads on startup to resume."
---

# Session Continuity

<!-- Claude Code mechanism: skill frontmatter, the SessionStart hook that injects these files,
     and the transcript files Claude Code keeps under ~/.claude/projects/. -->

A persistent agent restarts constantly — context fills up, a task finishes, a
session crashes, the machine reboots overnight. Every one of those is a chance
to lose the thread. This skill is the discipline that makes restarts cheap: the
agent always knows where it was (machine-resume) and the operator always has the
last known good context (operator-resume). Without it, every restart is a cold
start and long-running work quietly dies. With it, "restart" becomes a routine
hygiene move instead of a loss event.

Three artifacts do the work, at three timescales:

| Artifact | Audience | Lifespan | Answers |
|---|---|---|---|
| **task lock** | the next session (machine) | one task | "where was I, mid-task?" |
| **handoff** | the next session (machine + operator) | until overwritten | "what happened last session and why?" |
| **pulse** (optional) | same-day sessions | one day | "what's the texture of today?" |

## 1. The Task Lock — machine-resume

For any task that spans more than a few turns, write a small lock file at the
start and delete it at completion. **The lock is a note to your future self:** if
the session restarts mid-task for *any* reason, the next session reads the lock
and resumes immediately.

```
TASK: short task name
STEP: the first concrete action
CONTEXT: pointers to relevant files/sections (paths)
TIMESTAMP: ISO-8601
UPDATE 14:05 — what changed, and the next concrete action
TIMESTAMP: ISO-8601
UPDATE 15:40 — what changed, and the next concrete action
TIMESTAMP: ISO-8601
```

Add each block with a script, so the time comes from the clock and the text never
passes through a quoted shell string:

```bash
#!/bin/bash
# lock-update.sh < text : append an UPDATE block to the task lock
set -euo pipefail
LOCK="$HOME/.agent/state/task.lock"
[ -f "$LOCK" ] || { echo "no lock at $LOCK" >&2; exit 1; }
body="$(cat)"
[ -n "$body" ] || { echo "empty text on stdin" >&2; exit 1; }
# Indent later lines, or a quoted "UPDATE 14:05" line is read as the newest block.
body="$(printf '%s\n' "$body" | sed '2,$s/^/  /')"
printf 'UPDATE %s — %s\nTIMESTAMP: %s\n' \
    "$(date +%H:%M)" "$body" "$(date +%Y-%m-%dT%H:%M%z)" >> "$LOCK"
```

Rules that make it work:

- **Write the head at task start; append a block at each step; delete when done.**
- **The newest block is the instruction.** The head goes stale within hours. An
  earlier version of this template rewrote `STEP` in place, and its startup hook kept
  the start of a long lock, which is the oldest part. Show the task line and the
  newest blocks.
- **Each block ends in a next action, not a log entry.** The next session acts on it.
- **The lock IS the instruction.** On startup, a non-stale lock (say, < 24h) is a
  directive to *resume*, not background reading. Don't present it and ask "should
  I continue?" — just continue.
- **Only the main session writes it.** A helper that writes the lock replaces your
  next step with its own. Helpers report; the main session updates. Enforce it with a
  guard on the edit tools, and say it in the helpers' brief for shell writes, which
  that guard does not see.
- **Stale-guard it.** An old lock is misleading; set aside locks past a freshness
  window so a days-old task doesn't hijack a new session.

## 2. The Handoff — operator + session resume

On a clean restart, write a single handoff file. **Handoffs are pointers, not
retransmissions** — they don't re-dump state that already lives in project docs
or the working-context file. Keep six parts:

1. **Resume pointers** — the project docs the next session should read first, one
   line each. (Only the things that changed this session.)
2. **Key decisions and reasoning** — the *why* behind what was decided, in dense
   prose. The cross-cutting/architectural things that don't fit in a project doc.
3. **Surprises and nuance** — what the next session would miss by reading only the
   project docs: caught regressions, design pivots, "we almost did X, here's why
   we didn't."
4. **Errors and fixes** — each tool or environment problem met, with the exact fix,
   one line each. Only what the next session would otherwise rediscover.
5. **Rulings, word for word** — what the operator decided, granted or corrected,
   quoted exactly, with the channel and time. A paraphrase is your reading of it; the
   next session needs the words.
6. **Transcript pointer** — the path of this session's raw record, as the last line,
   for whatever the rest does not cover.

Two non-negotiables:

- **Past tense, never commands.** A handoff is a *record*, not a to-do list.
  Never phrase a destructive or external action (reboot, delete, send) as
  something to perform — describe it as completed or pending-operator-action. The
  next session must treat the handoff as inert context, or a stale handoff
  becomes an accidental instruction. (See the safety chapter's data-isolation rule.)
- **Persist it; don't delete on read.** Keep the handoff until the next restart
  overwrites it, so a crashed/interrupted session still leaves the last good
  context. Date the header so staleness is visible.

## 3. State Promotion — where things go at restart

Before clearing session scratch, promote each kind of state to its durable home
so nothing important rides only in volatile context:

- **Project state** → the per-project doc (the authoritative state for that project).
- **Durable insights** (preferences, decisions, corrections, non-obvious findings)
  → the long-term memory store, through the one checked write path
  ([memory-writing.md](../rules/memory-writing.md)). Never secrets, never transient noise.
- **Working pointer index** (the always-loaded L1 file) → update pointers, prune
  finished work, keep open questions. Don't inline project state here.

## 4. Pulse (optional) — same-day texture

A one-line-per-session log of the *character* of recent sessions ("productive —
finished the migration, hit a flaky test") carries conversational continuity
within a day that the formal artifacts don't. Cheap to write, injected at the
next session's start, reset daily.

## Why a Skill, Not Just a Habit

- **Restarts stop being scary.** When continuity is mechanical, you restart
  *proactively* to clear a degrading context window instead of limping along in a
  rotted one. The skill turns a loss event into routine hygiene.
- **The lock and the handoff have different jobs.** The lock is *where you are* in
  one task (machine-facing, ephemeral); the handoff is *what happened and why*
  (operator-facing, durable). Don't collapse them — you need both.
- **It pairs with startup.** This skill only pays off if the session-start hook
  actually puts the lock and handoff in front of the model
  ([session-startup.py](../hooks/session-startup.py)). Writing continuity state nothing
  reads is theater. Check it: ask a fresh session to quote the startup marker lines.
