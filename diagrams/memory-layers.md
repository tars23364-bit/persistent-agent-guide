# Memory Layers

How persistent memory is structured: two tiers, the plain files around them, one path in, and the delivery that puts the right parts in front of the model.

```mermaid
graph TB
    subgraph L1["Tier 1: Working Context (small, loaded at every start)"]
        MemMD["MEMORY.md<br/>(work in flight, open questions,<br/>pointers)"]
    end

    subgraph L2["Tier 2: Long-Term Store (large, searched on demand)"]
        direction LR
        Insights["Insights<br/>(facts, decisions,<br/>preferences)"]
        Edges["Links<br/>(including 'supersedes')"]
        Decay["Importance<br/>& Pruning"]
    end

    subgraph FileState["Files around the tiers"]
        direction LR
        Handoff["handoff.md"]
        Pulse["today-pulse.md"]
        Tasks["tasks/*.md"]
        ProjREADMEs["Project READMEs<br/>(state of each project)"]
    end

    subgraph WritePath["The one write path"]
        direction LR
        Queue["Queue folder<br/>(one JSON file per fact)"]
        Worker["Worker + checking wrapper<br/>(no model involved)"]
        Failed["failed/ + alert"]
    end

    Guard["Guard: refuses the store's<br/>raw write command"]
    Inject["Startup Report<br/>(delivery, not a layer)"]
    Agent["Agent Context Window"]

    MemMD -->|"loaded at every start"| Agent
    Handoff & Pulse & Tasks --> Inject
    L2 -->|"cold-start recall"| Inject
    Inject --> Agent
    L2 -->|"search, during the session"| Agent
    ProjREADMEs -->|"read when work on it starts"| Agent

    Agent -->|"writes a payload file"| Queue
    Queue --> Worker
    Worker -->|"written and verified"| L2
    Worker -->|"refused or failed"| Failed
    Agent -.->|"direct write"| Guard
    Agent -->|"updates pointers"| MemMD
    Agent -->|"rewrites current state"| ProjREADMEs
```

## The Tiers

**Tier 1 -- Working Context (`MEMORY.md`)** is the whiteboard: one line per active project, open questions, session notes. It points at documents and does not duplicate them. It is loaded at every session start. Claude Code does that itself from its auto-memory folder, up to 200 lines or 25 KB. On a harness without such a file, the start script prints it. Either way, put a marker line at the end and ask a fresh session to quote it: a working file that nothing loads looks fine on disk, and the agent simply forgets.

**Tier 2 -- Long-Term Store** is the searched layer: a database of insights with importance, links between entries, and pruning. The agent queries it when a message depends on the past. In a store that prunes, importance decides whether an entry survives, not just how it ranks.

## The Files Around Them

**Project READMEs** are the source of truth for each project's state. They are read on demand, when work on that project starts. Reading all of them at startup would fill the context with projects nobody is working on.

**State files** (handoff, pulse, tasks, toggle flags) are plain text that hooks and workers read directly, with no query.

## The Write Path

The agent decides what to remember and writes one JSON file per fact into a queue folder. A worker that uses no model picks the files up one at a time and passes each to a wrapper. The wrapper turns off automatic replacement, refuses importance that the store would prune, and then checks the store: the new entry is live, and nothing else was deleted. Refused and failed payloads go to a folder of their own and raise an alert. A guard on the shell refuses the store's raw write command, so habit does not lead around the path.

**If you copied an earlier version of this page, change this part.** It had a sub-agent batch the writes at the end of each turn. Sub-agents composed their own commands and left out the safety option, and the store silently deleted neighboring entries. The reasons and the wrapper are in the [memory chapter](../docs/02-memory.md).

## Delivery

At startup, scripts read the files and the store, compress the results, and hand the model a report of limited size. Earlier versions of this page called this a third layer. It stores nothing. It is how the two tiers and the files reach the model. See [Context Flow](context-flow.md).

The flow is: **store broadly, inject narrowly**. Memory accumulates across sessions, and what enters the context window is filtered and compressed.

## Recall Routing

For in-conversation recall (recall-before-responding), route through your primary recall path rather than calling the store's CLI directly, so ranking and the filter for superseded entries live in one place. If your store supports PPR (Personalized PageRank) augmentation, that path can improve multi-hop recall for free-form conversational queries. For short structured queries (category-filtered lookups), use the direct CLI -- PPR tuning optimized for free-form conversation can hurt precision on targeted lookups. Keep the paths separate.
