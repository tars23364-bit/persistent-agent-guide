# Persistent Local Agent Framework Guide

Architecture patterns and templates for building a persistent personal AI agent. The examples use [Claude Code](https://docs.anthropic.com/en/docs/claude-code); the patterns are written so that they can be rebuilt on another harness.

## What This Is

A reference guide documenting patterns that emerge when you run an AI agent as a persistent local system — not a one-off chat, but an always-available assistant with memory, scheduled tasks, voice, messaging, and OS integration.

It serves three purposes, in this order:

1. **Break glass.** If the agent has to be rebuilt on a different model or harness, this is what the rebuild follows. See [If You Are Rebuilding](#if-you-are-rebuilding).
2. **A map** of what such an agent consists of.
3. **Sharing what was learned**, including what went wrong.

The patterns come from one private system in daily use on Claude Code. Its main model has changed family along the way, and a second agent beside it runs on another vendor's harness. Not everything here has the same mileage: much of it runs every day, and some of it has only been built and tested offline. Where a chapter describes something that has not been used for real, it should say so. If you find a place that doesn't, please open an issue.

If you copied an earlier version of this guide, re-read the chapters you used. Some of the old advice was wrong in ways that raised no error, such as a file guard that let everything through and a memory-writing method that lost entries. The chapters say what to change.

## What This Isn't

- **Not a library or framework.** There's no `npm install` or `pip install`. This is documentation and templates.
- **Not a tutorial.** It assumes you're comfortable with CLI tools, Python, and shell scripting.
- **Not official Anthropic documentation.** These are community-developed patterns.

## Who This Is For

Developers who already use a coding harness such as Claude Code and want to push it beyond single-session conversations. You want your agent to:

- Remember context across sessions
- Run on a dedicated machine (a small desktop, a Linux server, etc.)
- Integrate with your OS (notifications, calendar, reminders)
- Communicate through messaging platforms
- Manage its own tasks and self-improve over time
- Speak and listen (voice pipeline)

It is also for the person, or the agent, who has to bring such a system back after losing the engine it ran on.

## Docs

| # | Topic | What You'll Learn |
|---|-------|-------------------|
| [01](docs/01-identity.md) | **Identity** | Persona, anchor characters, communication modes, precedence, resident and on-demand rules |
| [02](docs/02-memory.md) | **Memory** | Two tiers (a small working file and a searched long-term store), one write path, recall tests, startup injection |
| [03](docs/03-context-management.md) | **Context Management** | Window strategy, compaction, delegation bias |
| [04](docs/04-os-integration.md) | **OS Integration** | launchd, hooks, startup sequence, tmux patterns |
| [05](docs/05-voice-pipeline.md) | **Voice Pipeline** | TTS, STT, wake word, push-to-talk |
| [06](docs/06-async-relay.md) | **Async Relay** | Messaging bridges, queues, staged sends, handoff pipeline |
| [07](docs/07-skills.md) | **Skills** | Skill architecture, slash commands, domain knowledge |
| [08](docs/08-safety.md) | **Safety** | Guards that refuse and fail closed, access levels, secrets, outside text as data |
| [09](docs/09-task-management.md) | **Task Management** | File-based tasks, reconciliation, lifecycle, the task lock, scheduled work |
| [10](docs/10-self-improvement.md) | **Self-Improvement** | Learnings, reflections, pattern promotion, rule ownership, the weekly drift audit |
| [11](docs/11-lessons-learned.md) | **Lessons Learned** | What worked, what didn't, pitfalls |
| [12](docs/12-multi-agent.md) | **Multi-Agent Patterns** | Peer agents, a message broker, workers with a narrow grant, hand-off cards, a trust ledger |
| [13](docs/13-autonomy.md) | **Autonomy & Authority** | Standing orders, authority tiers, async-commitment, the board |
| [14](docs/14-backups.md) | **Backups & Durability** | A nightly mirror, dated encrypted offsite copies, where the key must live, the wiring people forget, and a written restore |
| [15](docs/15-harness-map.md) | **The Harness Map** | What eight current harnesses offer for each capability, what they call it, and what is still yours to build (read from their docs on 2026-12-24) |
| [16](docs/16-break-glass.md) | **Break Glass** | Losing the engine: holding the house steady, porting the guards, a first session on another harness, and the rebuild order |
| [17](docs/17-verification.md) | **Verification and Honest Reporting** | What "verified" means, and claims no wider than the evidence |
| [18](docs/18-monitoring.md) | **Monitoring You Can Believe** | Checks that say "cannot read", watchers outside the thing watched, guard engineering, tamper evidence |
| [19](docs/19-provenance.md) | **Provenance: Who Said It, and Where It Counts** | Outside text wrapped as data, speaker labels as claims, the one channel where a question counts as asked |

## Diagrams

- [Architecture Overview](diagrams/architecture-overview.md) — the whole system, and which parts survive a change of engine
- [Memory Layers](diagrams/memory-layers.md) — two memory tiers, the files around them, and how they are written and delivered
- [Session Lifecycle](diagrams/session-lifecycle.md) — startup to shutdown flow
- [Context Flow](diagrams/context-flow.md) — how information reaches the agent

## Templates

Starter files to bootstrap your own agent. They were rewritten for this guide from the files of a running system, so test each one on your machine before you rely on it. The guards in particular: see one refuse something.

**Boot file**

- [`templates/CLAUDE.md.template`](templates/CLAUDE.md.template) — boot loader: identity, precedence, what is resident and what loads on a trigger

**Rules** ([`templates/rules/`](templates/rules/)). Copy these to `.claude/rules/`, where Claude Code loads them at session start:

- [`persona.md`](templates/rules/persona.md), [`operator.md`](templates/rules/operator.md), [`protocols.md`](templates/rules/protocols.md), [`safety.md`](templates/rules/safety.md)
- [`authority.md`](templates/rules/authority.md) — act, act and notify, or state and wait
- [`verification.md`](templates/rules/verification.md) — what may be called verified
- [`memory-writing.md`](templates/rules/memory-writing.md) — rules for each writer to long-term memory

One more file is for workers, not for the main session: [`worker-brief.md`](templates/agents/worker-brief.md) goes in a worker role or at the top of a headless prompt. Do not put it in `.claude/rules/`, where it would load into the main session.

**Hooks and scripts** ([`templates/hooks/`](templates/hooks/))

- [`file-guard.py`](templates/hooks/file-guard.py) — refuses edits to credential files and key material
- [`guard-canary.py`](templates/hooks/guard-canary.py) — checks at session start that each guard still refuses what it must
- [`session-startup.py`](templates/hooks/session-startup.py) — startup report in size-limited blocks
- [`agent-loop.sh`](templates/hooks/agent-loop.sh) — restart loop with backoff and a hard stop
- [`sched_flags.py`](templates/hooks/sched_flags.py) — scheduler outside the session, delivering through a queue
- [`relay.py`](templates/hooks/relay.py) — envelope for text that someone else wrote

**Skills** ([`templates/skills/`](templates/skills/))

- [`example-skill.md`](templates/skills/example-skill.md) — skill file template
- [`anti-sycophancy.md`](templates/skills/anti-sycophancy.md) — enforced-directness mode
- [`devils-advocate.md`](templates/skills/devils-advocate.md) — adversarial pre-commit debate
- [`quarantine-scout.md`](templates/skills/quarantine-scout.md) — sandboxed analysis of untrusted content
- [`session-continuity.md`](templates/skills/session-continuity.md) — task lock + handoff + pulse for surviving restarts

There is also an installer skill, [`harness-bootstrap`](.claude/skills/harness-bootstrap/SKILL.md), that builds a starting agent from this guide by interview. Whatever it builds, have guards in place and see them refuse before the agent acts unattended. On a harness that does not load skills, tell a capable agent to read that file and follow it.

## Where to Start

This is the path for a first build. If an agent existed before and you are bringing it back, go to [If You Are Rebuilding](#if-you-are-rebuilding).

1. **Identity** (01) — define who your agent is, then prove the files load: a fresh session quotes a marker line from each one
2. **One channel to you** (06) — with the sender checked in code
3. **Safety** (08) — guards that refuse, before the agent acts on anything while you are not watching. Rules in a text file are requests; a guard is what makes one hard
4. **Memory** (02) and **backups** (14) — start with files. Make the first backup the day the memory holds something you would miss
5. **OS Integration** (04) — the restart loop, the startup hook, and a health check that can reach you when the session is dead
6. **Context Management** (03) — know when your harness discards context, and warn well before that
7. **Autonomy & Authority** (13), with **Verification** (17), **Monitoring** (18) and **Provenance** (19) — before you let it work unattended, because from then on its reports are what you have
8. Everything else as needed

An earlier version of this list put safety fifth and called backups an advanced topic. Both were too late. Guards added after the agent already acts leave a gap in which rules are only prose, and the memory store is the part you have no other way to get back.

Multi-agent (12) is for the rare case where a second agent earns its place. Workers, in the same chapter, are useful much sooner.

See [Lessons Learned](docs/11-lessons-learned.md) for the reasoning behind building in layers. Where the order in [Break Glass](docs/16-break-glass.md) differs on backups, follow this one.

## If You Are Rebuilding

You had an agent, and the model or harness under it is gone, or you have decided to move. Assume the old agent is not there to ask. **How far this has been tested:** in the system this guide was written from, this is a written plan. The parking tool, the instruction block and the guard port have been built and tested offline. The restore and the first session have not been rehearsed as a whole, and none of it has run on another engine.

### What comes with you

| | Parts |
|---|---|
| **Does not carry over** | The old model's judgment. A different model will read the same rules, and no offline test shows how it behaves with them. Plan a period of narrowed authority |
| **Learned again** | Lessons about how one model behaves: effort settings, context marks, what it refuses |
| **Rebuilt per harness** | Hook registrations, the session loop, slash commands, helper roles, each line that launches the engine |
| **Moves as it is** | The memory store, if it is yours and has its own command line; rule files; authority files; tasks; learnings; logs; jobs the operating system runs without the engine |

Take this inventory by command, not from memory, and before you need it.

### The order

[Break Glass](docs/16-break-glass.md) has the detail for most of these steps.

1. **Follow the page written for a person.** One page, for someone with no agent to ask: how to tell that the engine is gone and not the machine or the network, how long to wait, the one command that steadies things, what keeps working, who is left waiting without knowing it, and how to undo it. It says for each step whether anyone has rehearsed it. Keep copies that need neither the machine nor the agent: on paper, in your own notes, on a second host.
2. **Hold steady before you build.** The background jobs keep running without the engine. Some page you over and over, and some mark their input as done although the engine call failed, which loses work. Close the agent's terminal sessions first, park those two kinds of job with a tool that records what it did, and leave the job that pages you running.
3. **Decide what the new vendor may see.** Starting the agent on another company's engine sends that company the rules, the working memory and whatever the session goes on to read. Decide before the start command. For material that belongs to other people, the decision is theirs. A rehearsal with filler text of the same size tests the mechanics and sends nothing about anyone.
4. **Restore, then build.** Start from the [backups](docs/14-backups.md), or from the files themselves if they survived, not from the identity chapter: the decryption key, the memory snapshot, the state archive, the source, the *names* of the secrets, the scheduler definitions. The persona, the rules and the authority files are already written. Leave the restored jobs unloaded for now.
5. **Check the new harness against the requirements.** Break Glass lists what any engine must provide, with a test for each. Also check for: helpers with their own context, a readable context-depth figure, a permission list per headless run, and a version you can pin. [The Harness Map](docs/15-harness-map.md) says which of your pieces have a counterpart, as read from documentation. Read its guard table first: what a harness does when a guard crashes is the fact that most changes the port.
6. **Port the guards and watch them refuse.** Find out by test whether a script can refuse a tool call, what it receives, what happens when it crashes, hangs or is missing, and whether a person must approve hooks before they run. Put a thin adapter around each guard that turns those failures into refusals. Replay the known-bad and known-good calls in the new format. List by name each rule that now has no guard, because it is prose again. Write the by-hand recovery command on the same page: one broken guard that fails closed can block every shell call, and the session cannot repair itself.
7. **Generate the instructions, don't retype them.** A script builds one block from the live files: a short preamble (which engine this is, where memory is, how to recall, what is not allowed yet), then the rules and working memory word for word, each with a hash. The build stops if a guard has no decision in the port table; it tells a guard from another hook by the script's name, so read its list of hooks left out. The first session confirms that it can see the block's opening line, and if it can't, it does nothing else. Rebuild and compare on a schedule, so that the kit does not go stale unnoticed.
8. **Work through the first session in order.**
   - Work out the length of the gap from records, not from memory.
   - Guards pass. Recall answers a fixed set of questions about as well as it did before.
   - One message to the operator: which engine this is, how long the gap was, how many messages are waiting.
   - Then people, oldest message first, saying plainly that the agent was away. An approval that sat through the gap is stale. Ask again.
   - Then queues. Decide once for each due job; don't run them all.
   - Unpark the background jobs last.
   - Authority starts narrowed, and the operator widens it.

Then use the chapter for each remaining piece, in the first-build order above.

The tables behind chapter 15, with source links for every row and a verbatim quote for
all but three, are in [`research/harness-tables-2026-12-24/`](research/harness-tables-2026-12-24/). They
are a dated reading of documentation, not test results.

## Contributing

Issues and PRs welcome. If you've built a persistent agent and discovered patterns not covered here, contributions are appreciated.

## License

[MIT](LICENSE)
