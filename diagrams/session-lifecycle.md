# Session Lifecycle

The full flow from boot to shutdown.

```mermaid
flowchart TD
    Boot["Machine boots<br/>(scheduled wake)"] --> BootCheck["auto-tmux.sh<br/>boot-resilience check"]
    BootCheck --> TMux["tmux session starts,<br/>with the loop as its command"]
    TMux --> StartSh["Restart loop"]
    StartSh --> Claude["Engine launches"]
    Claude --> Hook["Session-start script runs"]

    Hook --> Gather["Gather Context"]
    Gather --> Canary["Guard canary:<br/>do the guards still refuse?"]
    Gather --> Voice["Read voice/toggle state"]
    Gather --> Handoff["Read handoff (if exists)"]
    Gather --> BootEvt["Boot-recovery signal<br/>(if cold boot)"]
    Gather --> TaskLock["Read task.lock<br/>(resume directive)"]
    Gather --> BGTasks["Check the outside scheduler;<br/>list monitors to restore"]
    Gather --> TaskIdx["Build task index +<br/>reconcile reminders"]
    Gather --> Backfill["Backfill missed jobs<br/>(reflection, backup)"]

    Canary & Voice & Handoff & BootEvt & TaskLock & BGTasks & TaskIdx --> Inject["Startup report, in blocks<br/>under the size limit"]
    Backfill -.->|"separate processes<br/>(do not block startup)"| Session
    Inject --> Session["Active Session"]

    Sched["Job scheduler<br/>(run by the OS every minute)"] -->|"due job"| Flags["Flag queue"]
    Flags -->|"next prompt"| Session

    Session -->|"operator says goodnight,<br/>or the nightly job"| Shutdown

    subgraph Shutdown["Shutdown Sequence"]
        direction TB
        S1["Update project docs;<br/>queue memory writes, confirm they landed"] --> S2["Write handoff"]
        S2 --> S3["Run reflection"]
        S3 --> S4["Back up memory DB +<br/>git push"]
        S4 --> S5["Notify operator,<br/>power off"]
    end

    Session -->|"session restart"| Restart
    subgraph Restart["Session Restart"]
        direction TB
        R1["Update project docs and task.lock;<br/>queue memory writes, confirm they landed"] --> R2["Write handoff"]
        R2 --> R3["Engine exits"]
    end
    R3 -->|"3s delay (healthy)<br/>exponential backoff (rapid exit)"| StartSh

    subgraph HealthLoop["Health Check (every 30 min, outside the session)"]
        direction LR
        HC1["cardiac-cycle.sh"] -->|"all healthy"| HC2["log CARDIAC_OK, exit"]
        HC1 -->|"core dead<br/>(tmux/loop missing)"| HC3["restart the core"]
        HC1 -->|"anything critical"| HC5["page the operator directly"]
        HC1 -->|"any issue"| HC4["alert the session"]
    end
```

## Key Points

**Startup costs the agent no tool calls.** Context gathering happens in the start script before the agent sees its first prompt. What reaches the model is limited by the harness, though, so the report is split into blocks and a marker line proves each one arrived ([Context Flow](context-flow.md)). Headless background workers get a two-line stamp instead of the full report; they don't need orientation, and the resume directive in it is not for them.

**The guards are tested before the work begins.** The start script feeds each guard a call it must refuse and one it must allow, and prints one line. A dead guard otherwise looks the same as one with nothing to refuse.

**Task lock carries thread across restarts.** The lock is written when a substantive task starts and updated as it goes, so it covers a crash as well as a clean restart. The start script presents it as a resume directive, and the agent picks up the work without needing a handoff.

**Scheduled jobs live outside the session.** A small scheduler, run by the operating system every minute, reads the job registry and puts a flag in a queue when a job is due. The session gets it with its next prompt. The start script asks the session to re-create a job only when that scheduler is down or does not carry it. An earlier version of this page had the start script restore scheduled jobs into each new session; jobs that live in a session stop with it. Monitors, which watch something for the current session, are still restored that way.

**Shutdown is sequential and ordered.** Durable knowledge first: project documents are brought up to date, and memory writes are queued and confirmed. Then the handoff, reflection, backups, and power off. Each step finishes before the next begins.

**There is no summarizer in this flow any more.** Earlier versions ran one after the handoff and again in the restart loop. It delayed relaunches by minutes, and its memory writes were part of the pattern that deleted neighboring entries. If you copied it, remove it. What a crashed session did not write down is still in its transcript.

**The restart loop has a circuit breaker.** If sessions die within 30 seconds repeatedly, the loop backs off exponentially (3s, 6s, 12s, ... capped at 5 minutes) and pages the operator after 10 consecutive rapid exits rather than spinning indefinitely.

**The loop is the session's own command.** Do not open a shell in tmux and type the loop into it. When a loop started that way gives up, the pane is a shell prompt again, and alert text typed there by a worker runs as a command.

**Boot-resilience is layered.** `auto-tmux.sh` verifies the tmux session survived the first 5 seconds after creation (it can vanish on flaky boot) and rebuilds once; `cardiac-cycle.sh` runs every 30 minutes as the ongoing backstop, restarting the core if the session has gone dark. Critical alerts go from that worker straight to the operator's phone, because the session may be the thing that died.

**Backfills run beside startup.** If the machine was powered off when a daily job was supposed to run, the start script detects the gap and runs missed jobs as background processes. The agent begins while they complete.

## On another harness

| Claude Code piece | What is needed underneath | Test |
|---|---|---|
| `SessionStart` hook | A script runs at session start and its output reaches the model | A fresh session quotes the marker line of each block |
| `PreToolUse` guards | A script sees each tool call first and can refuse it | The canary, plus one harmless call that must be refused in a real session |
| `UserPromptSubmit` hook draining the queue | Something adds text to a turn without typing into the terminal | Put a test flag in the queue and see it in the next turn |
| The CLI exits, and the loop starts it again | The engine runs as a process that a supervisor can restart | End the session and see a new one come up with the task lock |

[The harness map](../docs/15-harness-map.md) has per-harness detail.
