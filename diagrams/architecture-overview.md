# Architecture Overview

High-level view of a persistent local agent system. The boxes use neutral names. In Claude Code, the event scripts are hooks: `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse` and `Stop`.

```mermaid
graph TB
    subgraph Terminal["Terminal (tmux)"]
        Agent["Engine<br/>(harness + model)"]
        Loop["Restart Loop"]
    end

    subgraph Events["Event Scripts"]
        SessionStart["Session start"]
        UserPrompt["Before each prompt"]
        Guards["Guards<br/>before each tool call<br/>(can refuse)"]
        PostTool["After each tool call"]
        TurnEnd["Turn end"]
    end

    subgraph Memory["Memory and State"]
        Files["File State<br/>(~/.agent/)"]
        Working["Working Memory<br/>(small, loaded at start)"]
        Graph["Long-Term Memory<br/>(searched store)"]
        WriteQueue["Memory Write Queue"]
    end

    subgraph Tools["Tools"]
        Shell["Shell and files"]
        Messaging["Messaging"]
        External["Tool servers (MCP)"]
    end

    subgraph OS["Operating System"]
        Scheduler["Scheduler<br/>(launchd, systemd)"]
        Secrets["Secret Store"]
    end

    subgraph Workers["Background Workers (no engine needed)"]
        HealthCheck["Health Check"]
        SchedFlags["Job Scheduler"]
        MemWorker["Memory Writer"]
    end

    FlagQueue["Flag Queue<br/>(files)"]
    Push["Push Service<br/>(operator's phone)"]
    Voice["Voice / TTS"]

    Loop -->|restarts on exit| Agent
    SessionStart -->|"startup report, in blocks"| Agent
    Files --> SessionStart
    Working -->|loaded at start| Agent
    Graph -->|cold-start recall| SessionStart
    Agent -->|each tool call| Guards
    Guards -->|allowed calls| Tools
    Guards -->|"refusal, with a reason"| Agent
    Tools --> PostTool
    Agent --> TurnEnd --> Voice
    Agent -->|payload files| WriteQueue --> MemWorker --> Graph
    Scheduler -->|runs| Workers
    SchedFlags -->|due jobs| FlagQueue
    FlagQueue --> UserPrompt -->|next prompt| Agent
    HealthCheck -->|"critical: direct page"| Push
    HealthCheck -->|"core dead: restart"| Loop
    HealthCheck -.->|"alerts"| Agent
```

## How It Fits Together

**The loop.** The engine runs inside a tmux session under a restart loop. When it exits or crashes, the loop waits three seconds and starts a fresh session. If sessions die within 30 seconds repeatedly, it backs off exponentially, and after 10 in a row it stops and pages the operator. Keep slow work out of that gap. An earlier version of this guide ran a session summarizer there. In the source system it held up each relaunch for one to five minutes, and a restart looked like a hang. If you copied it, take it out; durable knowledge goes through the memory write queue before the session ends.

**Startup.** A script gathers the saved state and puts it in front of the model. Know your harness's size limit. When measured on Claude Code in October 2026, a hook string over 10,000 characters was saved to a file and the model was shown a 2 KB preview. The startup report was larger than that, so for months the model saw only the preview unless it opened the saved file, with no error. It is now split into several blocks under the limit, and the full report is written to disk with its path in the block. See [Context Flow](context-flow.md).

**Guards.** Before a tool call runs, scripts look at it and can refuse it with a reason the model reads. This is the part of the picture that matters most for safety, and earlier versions of this diagram left it out. A rule without a guard is a request. In Claude Code a guard that crashes, times out or is missing lets the call through by default, so guards need to be made to fail closed and need a self-test at session start. The [safety chapter](../docs/08-safety.md) builds both, and [Monitoring You Can Believe](../docs/18-monitoring.md) covers guard engineering.

**Getting a message to the session.** Workers that fire on a clock or an event write a file to a queue, and a script empties the queue into the next prompt. Make typing into the terminal pane the exception, for two reasons. A typed Enter can answer a permission dialog that happens to be open. And if the engine has exited, the pane may be a shell, where the text runs as commands. The source system has the rule but has not finished the move: by a keyword count, about 20 jobs could still type into the pane. Its health check still types its alerts, critical ones included. When it sees a permission dialog it queues them; with a sign-in prompt or a forwarded question on screen it only logs them, so a warning can be lost. Critical alerts also go out by the direct page.

**When the session may be what died.** The health check runs every 30 minutes outside the agent and restarts a dead core. Its critical alerts go from the worker straight to a push service. In one incident the only alert path ran through the terminal session, and the session was the thing that was down.

## What Survives a Change of Engine

```mermaid
graph LR
    subgraph Keep["Moves as it is"]
        K1["Long-term memory<br/>(own store, own CLI)"]
        K2["Rules, persona,<br/>authority, tasks, logs"]
        K3["Queues and inboxes"]
        K4["Jobs that do not<br/>launch the engine"]
        K5["Guard logic<br/>and its test calls"]
    end

    subgraph Adapt["Rebuilt per harness"]
        A1["Event registrations"]
        A2["Guard adapter<br/>(input fields, how to refuse,<br/>what a crash means)"]
        A3["How the rules get loaded"]
        A4["Restart loop's launch line"]
        A5["Commands, helper roles"]
        A6["Engine wrapper"]
    end

    subgraph Gone["Does not carry over"]
        G1["The model's judgment"]
        G2["Lessons about one<br/>model's behavior"]
        G3["Transcripts in the<br/>old vendor's format"]
    end

    K5 --> A2
    K2 --> A3
    K4 -.->|jobs that need the engine| A6

    style Keep fill:#2d5016,stroke:#4a8c2a,color:#fff
    style Adapt fill:#3a3a00,stroke:#8a8a00,color:#fff
    style Gone fill:#5a1a1a,stroke:#a03a3a,color:#fff
```

The more of the agent that sits in the left-hand box, the less there is to rebuild. The inventory with its costs is in [Break Glass](../docs/16-break-glass.md).

**One wrapper launches the engine.** Put a single script between your workers and the engine. It takes a role and a brief, and returns text and a status. Of your background scripts, only that one knows the command, its flags and the model names. Without it, a change of engine is dozens of edits under pressure: in the system this guide was written from, about 40 places launch the engine and more than 50 lines carry a fixed model name. The wrapper is still a proposal there, not built. It is much cheaper to start with. To check that you have it, search your scripts for the engine's command name and expect two places: the wrapper and the restart loop.

The key insight: the agent is not just a chat interface. It is a system with persistent state, scheduled behaviors, and external integrations, coordinated through event scripts, plain files, and the operating system's own scheduler.
