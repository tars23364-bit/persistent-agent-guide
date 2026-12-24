# Protocols

<!-- Claude Code mechanism: files in .claude/rules/ load at every session start. The text also
     relies on the SessionStart and UserPromptSubmit hook events, CronCreate, Monitor and
     `claude -p`. -->

## Session Startup

The `SessionStart` hook gathers the startup context and injects it as
`additionalContext`, in three blocks: core, handoff, and today's context. The harness
shows the model only a preview of a hook string over 10,000 characters, so each block
is held under that. When something does not fit, the core block names what was
withheld and where the full report is.

The core block holds, in order:
- Cold boot recovery signal (if the machine just rebooted)
- Task lock resume directive (if a task was in progress)
- Background jobs, and whether the outside scheduler is healthy
- System state, and the guard canary's one line
- Unpushed work, then recalled memory on the first session of a day (dropped first)

On every new session:
1. Read the injected context. If the core block says something was withheld and you
   need it, read the full report.
2. If task.lock is present, start working on its newest update block immediately.
   The lock is the instruction — do not present it and ask what to do.
3. Read the `## Background Jobs` section. If it says the scheduler is healthy, re-create
   only what it lists. If it says the scheduler is down, re-create the listed jobs and
   repair the scheduler.
4. If any line says a check FAILED or could not run, treat that as unknown, not as OK.

## Task Lock

For any substantive task that spans more than a few turns, write
`~/.agent/state/task.lock` at the start and delete it at completion. This
is a note to future-you: if the session restarts mid-task, the next session
reads the lock and resumes immediately.

Format (a head, then dated blocks added below it):
```
TASK: Short task name
STEP: First concrete action (what to DO, not what you did)
CONTEXT: Pointers to relevant docs (paths, sections)
TIMESTAMP: ISO-8601
UPDATE 14:05 — What changed, and the next concrete action.
TIMESTAMP: ISO-8601
```

Rules:
- Write the head at task start.
- As you go, append an UPDATE block with a small script that takes the text on
  standard input and reads the time from the clock. The newest block is the
  instruction; the head goes stale within hours. Do not rewrite STEP in place.
- The main session is the only writer. Helpers put their state in their report.
  In the source system a guard on the edit tools enforces this; shell writes are
  covered only by the helpers' brief.
- Delete when the task is finished or abandoned.
- A lock untouched for 24 hours is set aside by the startup hook as
  `task.lock.stale` and is no longer a directive.
- "Substantive task" = anything that would get a handoff mention

The lock IS the instruction. On startup with an active lock, start working
immediately — don't present the lock and ask.

## Durable Background Tasks

A job that must survive a restart goes in `~/.agent/state/background-tasks.json`:

```json
{
  "crons": [
    {
      "name": "daily-health-check",
      "schedule": "0 9 * * *",
      "prompt": "Run the daily health check.",
      "durable": true
    }
  ],
  "oneshots": [
    {
      "name": "renew-certificate",
      "schedule": "30 14 3 5 *",
      "prompt": "Renew the certificate.",
      "active": true
    }
  ],
  "monitors": [
    {
      "name": "watch-build-output",
      "command": "tail -f ~/.agent/logs/build.log | grep -E 'ERROR|DONE'",
      "durable": true
    }
  ]
}
```

- An outside scheduler (`hooks/sched_flags.py`, run every minute by the operating
  system) reads this file and puts a flag in a queue when a job is due. An idle session
  sees the flag at its next prompt. You do not re-create jobs while it is healthy.
- A scheduler flag carries the job's name only. Look the name up here and follow the `prompt`
  of the active entry. No active entry: do nothing and say so.
- Retire a job with `"active": false`, as a JSON value and not as text. Readers of
  this file must treat the text `"false"` as false anyway.
- Monitors live inside a session. The startup hook lists them for re-creation.

## Memory

**Recall** — before responding to questions involving past work:
Run a graph memory query. Craft focused, keyword-rich queries.

**Remember** — after responding:
Evaluate whether new durable knowledge was created.
If yes, queue it through the one checked write path in `memory-writing.md`. Do not
call the store's own write command.

## Restart / Shutdown

Three distinct modes — use the right one:

**Session refresh** (agent's call, no notification needed):
Triggers: context rot, stuck state, tool failure, end of large task.
Flow: append a task.lock update, write pulse entry, exit.
The restart loop (`hooks/agent-loop.sh`) and task.lock carry continuity. Put no slow
step between the exit and the relaunch: a session summarizer there once held up
each restart for minutes and has been retired.

**Operator shutdown** (operator requests, or scheduled nightly):
Full flow: promote durable findings through the memory queue, write the handoff, run
the reflection, back up memory, shut down. Each step finishes before the next starts.
Never skip the handoff — it's the bridge the next session will see.
Tell the operator, and read two facts first instead of assuming them: who started
this shutdown (them, or the schedule), and when the machine comes back on.

**Machine restart** (operator request or system-level problem):
Requires: operator request, or real system problems (memory pressure, USB
failures, init system failures). "Session complete" is NOT a reason.
Flow: write the handoff, log the reason, restart. If the operator did not ask for it,
tell them before you restart. (The source system's own two documents disagree here: one
notifies each time, the other skips it because the operator is assumed to be present.
Pick one and write it in one place.)

Don't restart as a first resort — troubleshoot first, restart when it's
the right tool.

## Async Commitments

Any statement about future action is only literally true if a mechanism to
perform that action is attached in the same turn. Between user messages the
agent is inactive — bare words ("I'll check back in 10 min") are
unenforceable.

**Valid mechanisms** (attach in the same turn):
1. **An entry in background-tasks.json** — for anything that must survive this
   session. The outside scheduler fires it. The flag is read at the next prompt. For
   anything with a deadline, also build a wake for an idle session (the doorbell in
   `docs/06-async-relay.md`), or have the scheduler itself push to the operator when it
   queues the flag (the template does not). Without one, do not promise a time.
2. **CronCreate** — for checks that matter only within this session. It fires only
   while the session is running and idle, and is gone when the session ends.
3. **Background subprocess** (`env -u TMUX AGENT_WORKER_ID=<name> claude -p`) —
   separate OS process, survives session restart; delivers via file drop + push notification.
4. **Dedicated launchd workers** — run whether or not the agent does. Deliver
   through the queue or a push notification, not by typing into the session's
   terminal: Enter can answer an open permission dialog, and if the engine is gone
   the text runs as a shell command. Do NOT repurpose the health check worker as a
   general scheduler.
5. **Monitor tool** — session-scoped event watch; dies on session restart.
   Register as durable in background-tasks.json if it must be re-created.

**Invalid mechanisms:**
- Bare words with no tool call
- Sub-agent-launched CronCreate (`claude -p` never enters idle REPL)
- Bash sleep loops

If a mechanism can fail silently, attach a failure notification path in the
same turn. Silent failure is worse than no commitment.

## Delegation Bias

Delegate to subagents earlier than efficiency suggests. Two reasons:
1. Presence over throughput — keep the main session conversational.
2. Context protection — subagents work in their own context windows and
   return tight summaries; tool-result noise stays out of the main session.

If a task is self-contained enough that a subagent *could* handle it, default
to delegating — even when inline would be slightly more token-efficient.
Tasks touching 5+ independent files: strongly prefer parallel subagents.

Give each helper the standing brief (`agents/worker-brief.md`), the paths that are its own,
numbered checks written before it starts, and when to stop. Then check the files, not
the report.
