# Context Flow

How information moves from raw state into the agent's context window.

```mermaid
flowchart LR
    subgraph Sources["Raw Sources"]
        FS["File State<br/>(~/.agent/)"]
        GM["Long-Term Memory<br/>(searched store)"]
        CLI["CLI Tools<br/>(reminders, calendar)"]
        TL["task.lock<br/>(resume state)"]
        GD["Registered Guards"]
    end

    subgraph Scripts["Processing Scripts"]
        TI["task-index.py<br/>reads tasks + reminders<br/>outputs slim index"]
        MR["memory recall<br/>cold start only<br/>outputs a few entries"]
        BP["brief-prefetch.py<br/>reads calendar + email<br/>outputs brief cache"]
        GC["guard-canary.py<br/>known-bad and known-good calls<br/>outputs one line"]
    end

    subgraph Start["Session-Start Script, registered three times"]
        S1["core block<br/>(resume, health, guards)"]
        S2["handoff block"]
        S3["context block<br/>(pulse, tasks)"]
    end

    subgraph Output["Agent Context"]
        AC["Three blocks,<br/>each under the size limit"]
    end

    FR["Full report on disk"]
    BC["brief cache<br/>(read when the brief is delivered)"]

    TL --> S1
    GD --> GC --> S1
    GM --> MR --> S1
    CLI --> TI & BP
    FS --> TI & S2 & S3
    TI --> S3
    BP --> BC
    S1 & S2 & S3 --> AC
    S1 --> FR
    AC -.->|"path to what was withheld"| FR

    style AC fill:#2d5016,stroke:#4a8c2a,color:#fff
```

In Claude Code the start script is a `SessionStart` hook, and each block is the `additionalContext` string of one registration. What any harness needs to offer here is this: a script runs at session start, and its output reaches the model whole, within a limit you know.

## Context Health Pipeline

A second flow runs on every turn, not just at session start:

```mermaid
flowchart LR
    CC["Engine<br/>(context usage)"]
    SB["statusline-bridge.sh"]
    CF["context.json<br/>(bridge file)"]
    CT["context-threshold.sh<br/>(before each prompt)"]
    AP["Agent Prompt<br/>(warning added)"]
    EX["External Consumers<br/>(health checks, alerts)"]

    CC --> SB --> CF
    CF --> CT --> AP
    CF --> EX

    style AP fill:#2d5016,stroke:#4a8c2a,color:#fff
    style CF fill:#3a3a00,stroke:#8a8a00,color:#fff
```

The requirement underneath: current context depth is written to a file that other programs can read. In Claude Code the status line script receives the figure and writes the bridge file, and a `UserPromptSubmit` hook reads it. Health checks, dashboards and alert scripts read the same file, so nothing has to ask the agent. The threshold hook prints nothing when the file is missing or more than five minutes old, so its silence does not mean the context is short.

## Design Principles

**Scripts do the heavy lifting, not the agent.** Each processing script reads raw data, filters, compresses, and outputs a text summary. Raw JSON, database dumps and unfiltered files stay out of the startup report.

**One script, several blocks.** Earlier versions of this page had the start script build one long string. On Claude Code that failed without an error: a string over 10,000 characters was replaced by a 2 KB preview (measured October 2026), and for months the model saw only the preview unless it opened the saved file. If you copied that version, change it. The same script is now registered three times (core, handoff, context), and each block is held under 9,500 characters. The blocks can arrive in any order, so each stands alone.

**Decide in advance what gets dropped.** Sections carry a rank. When the core block is too long, news goes first and the resume directive stays. The block names what was withheld, and the complete report is on disk.

**A failed reader says so.** Have each section whose source could not be read print a warning line. The template in this guide does; the source system does it only for some sections. An empty section looks the same as "nothing to report". See [Monitoring You Can Believe](../docs/18-monitoring.md).

**Outside text is marked.** Text written by someone other than the operator or the agent is wrapped as data before it is added to a turn. See [Provenance](../docs/19-provenance.md).

**task.lock is resume state, not background.** If a session starts and finds a fresh lock, the start script presents it as a directive, and the agent picks up from the next step it names. The lock is written when a substantive task *starts* and updated as the work goes, so it also covers a crash. An earlier version of this page had it updated at wrap-up, which leaves nothing to resume from when a session dies in the middle.

**Prove it arrived.** End each block with a marker line and ask a fresh session to quote it. No quote, not loaded.

**Parallel where possible, sequential where necessary.** Scripts that don't depend on each other can run concurrently. Background tasks (backfills, prefetches) are started as separate processes and don't block startup.

**Thresholds are absolute token counts, not percentages.** The context health pipeline compares `used_tokens` from the bridge file with fixed marks, because context rot tracks absolute depth, not fraction of window -- 30% of a 1M window is deep in the degradation zone while 30% of a 200K window is nowhere near it. The marks depend on the model:

| | Aware | Wrap up | Critical |
|---|---|---|---|
| Default | 250K | 350K | 450K |
| One model family whose vendor reports better recall at depth | 300K | 450K | 600K |

Compare these marks with the point where your harness compacts. Claude Code's documentation, read on 2026-12-24, puts that near 400K tokens on current 1M models. With that default, the marks at 450K and above are not reached, and neither is the floor below. Move the compaction point later, or the marks earlier.

Two checks sit beside the marks:

- **A safety floor at 450K, for every model.** Past it, the agent takes no irreversible or authority-gated action on in-context judgment alone. It does not move with the quality marks, because a model that retrieves well at depth has not been shown to follow its rules well at depth.
- **A ceiling at 80% of the window.** It is a percentage because the window size is what matters there, and it covers small-window models whose whole window sits below the first mark.

See the [Context Management chapter](../docs/03-context-management.md) for the research basis and calibration discipline.
