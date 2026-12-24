# The Harness Map

When this guide was first written, a persistent agent on a coding harness was mostly
something you built yourself: your own memory, your own scheduler, your own messaging
bridge, your own guards. Since then a wave of harnesses has shipped, and many of them
now offer, under their own names, pieces this guide teaches you to build.

This chapter is a map: for each capability, what eight current harnesses offer, what
they call it, and what is still yours to build or to check. It serves two readers. If
you are choosing where to build, it tells you what you get for free. If you are moving
an existing agent (chapter 16), it tells you which of your pieces have a counterpart
and which do not.

## How This Was Read

Every statement about a harness below comes from that project's own documentation or
repository, fetched on **2026-12-24**. Nothing here was tested on a running install.
"Not found" means the pages read do not describe the feature; it is not proof the
feature does not exist. Documentation often runs ahead of, or behind, the release you
have. The tables, with source links for every row and a verbatim quote for all but three,
are in
[`research/harness-tables-2026-12-24/`](../research/harness-tables-2026-12-24/).

| Harness | Version read | Kind |
|---|---|---|
| Claude Code | 2.1.358 (2026-12-24) | Coding harness; this guide's original base |
| OpenAI Codex CLI | 0.180.0 (2026-12-23) | Coding harness |
| Google Antigravity CLI (`agy`) | 1.6.4 on GitHub; the vendor's own feed said 1.5.30 | Coding harness; replaced Gemini CLI for individuals in June 2026 |
| Pi | v1.11.0 (2026-12-21) | Minimal open harness; extensions in TypeScript |
| OpenCode | v2.6.7 (2026-12-22) | Open harness with a server |
| Goose | v1.64.0 (2026-12-17) | Open harness |
| Hermes Agent | v1.1.0 (2026-12-23) | Always-on personal agent with a messaging gateway |
| OpenClaw | v2026.12.20 (2026-12-24) | Always-on personal agent with a gateway and device nodes |

Gemini CLI is still maintained, for enterprise use; its own docs say individual users
were moved to Antigravity CLI. It is not a sensible target for a new personal build.

These projects move fast. Six of the eight show a release dated 2026-12-22 or later. Use this chapter as a list of questions with dated answers, and re-read the
sources before you rely on any single cell.

## The Short Version

1. **Most of the scaffolding is now a product feature somewhere.** Standing
   instruction files, on-demand skills, subagents, headless mode, scheduled jobs,
   remote control from a phone and messaging channels all exist in several harnesses.
2. **The two always-on harnesses cover the most ground.** Hermes Agent and OpenClaw
   ship the gateway, channels with sender pairing, cron, memory files, companion apps
   and a self-improvement loop. If you are starting today and want breadth quickly,
   that is where breadth is.
3. **What a guard does when it breaks is the least uniform thing in the field,** and
   the most important. For shell-command hooks, the kind that is easiest to write and to port, the documented
   default on five of the eight is that a crashed or timed-out hook lets the call
   through (Claude Code, Codex with a caveat, Antigravity, Goose, and Hermes's shell
   hooks).
4. **Built-in memory is thin, deliberately small, or absent.** Where it exists it is
   notes in files, mostly loaded at session start; for three of the eight we found
   none (Antigravity, Pi, OpenCode). In the rows we read, none documents a memory with
   the properties this guide argues for: one verified write path, importance as
   lifetime and supersession (chapter 02), and recall tested by later sessions.
5. **We found no harness that ships the discipline.** In the rows we read, none
   documents a rule that a claim of
   "verified" needs output in hand, that a probe which could not run must say so, or
   that a promise needs a mechanism attached. Those remain yours, and they are most
   of what makes an unattended agent trustworthy.
6. **Self-improvement that writes without asking is now a default in places.** Two
   harnesses run a background review that writes skills or memory on its own. That is
   a capability and an attack surface in one feature.

## Capability by Capability

Each section gives the pattern this guide teaches, then what the harnesses offer.

### 1. Standing instructions (chapter 01)

The always-loaded identity and rules file.

| Harness | Their name | Limits worth knowing |
|---|---|---|
| Claude Code | `CLAUDE.md` at several scopes, `.claude/rules/*.md`, `@path` imports | Docs call it context, "not enforced configuration"; target under 200 lines |
| Codex CLI | `AGENTS.md`, global and per directory | Combined cap 32 KiB by default |
| Antigravity CLI | "Rules": `AGENTS.md` or `GEMINI.md`, `.agents/rules/*.md` with triggers | 24,000 bytes per file; over a 20,000-token total, rules are demoted to pointers |
| Pi | `AGENTS.md` or `CLAUDE.md` context files; `SYSTEM.md` replaces the system prompt | No cap stated; loads even when project trust is declined |
| OpenCode | `AGENTS.md`, `CLAUDE.md` as fallback, an `instructions` array | No cap stated |
| Goose | `AGENTS.md` and `.goosehints`, `@file` imports; a per-turn injected message file | Per-turn file capped at 64 KB |
| Hermes Agent | `SOUL.md` (identity) plus one project file such as `AGENTS.md` | Cap scales with the context window; files are scanned for injection |
| OpenClaw | Workspace files: `AGENTS.md`, `SOUL.md`, `IDENTITY.md`, `USER.md`, `MEMORY.md` | 20,000 characters per file, 60,000 total |

**Still yours:** proving the file loads (a fresh session quotes a marker line), and
knowing the cap. On at least one harness a long identity file silently stops being resident. `AGENTS.md` is the name most of the field reads.

### 2. Long-term memory (chapter 02)

| Harness | Their name | What it is |
|---|---|---|
| Claude Code | Auto memory | The model writes markdown notes per project; an index file loads at start, topic files are read on demand. Since 2.1.348 the index is no longer presented as instructions to follow exactly |
| Codex CLI | Memories (off by default) | Background extraction from idle chats into local files, injected later; "a helpful recall layer, not as the only source for rules that must always apply" |
| Antigravity CLI | Not found | Docs: "Agents don't remember conversations." Durable knowledge goes into rules or skills, by hand or `/learn` |
| Pi | Not found as a built-in | Extensions can persist their own data |
| OpenCode | Not found | One undocumented experimental flag |
| Goose | Memory extension | The model writes tagged files; all are loaded into every prompt. Keyword recall over past chats is separate and off by default |
| Hermes Agent | `MEMORY.md` and `USER.md` | Small on purpose (2,200 and 1,375 characters); a full store errors and the agent trims; full-text search over past sessions; optional external providers |
| OpenClaw | `MEMORY.md`, `USER.md`, daily files | Written by the agent and a pre-compaction flush; keyword-plus-vector search; entries carry provenance, and writes made after reading the network are marked untrusted |

**Still yours:** everything that makes memory safe to depend on. A single write path
that verifies what it wrote, a rule for what survives pruning, supersession instead
of overwrite, a self-test that checks later sessions can actually recall what earlier
ones stored, and an authority rule for who may correct what. OpenClaw's provenance
marking is the one built-in idea here that this guide had to learn the hard way: who
wrote a memory, and under what influence, is part of the memory.

### 3. Session continuity (chapters 03 and 09)

All eight resume and compact. The differences are in what survives.

| Harness | Compaction trigger as documented | Rewind |
|---|---|---|
| Claude Code | Near 400K tokens on current 1M models, configurable | Checkpoints per prompt; `/rewind` restores code, conversation or both |
| Codex CLI | Token-limit and percent knobs | Not found; the docs advise Git checkpoints |
| Antigravity CLI | Automatic near the limit, with an override | `/rewind` reverts files and conversation |
| Pi | Window minus a reserve (16,384 tokens by default) | Not found as a built-in; an example extension |
| OpenCode | Background summarising with a buffer | Snapshots with `/undo`, in Git repositories only |
| Goose | 80% of the limit or 225,000 tokens, whichever is first | Not found |
| Hermes Agent | 50% of context, with a gateway safety net at 85% | Opt-in filesystem checkpoints |
| OpenClaw | Near 85% of the window, on size limits, or idle | Chat only, not files |

**Still yours:** continuity that does not depend on the transcript. The task lock,
the handoff written before a restart and the session pulse (chapters 03 and 09) are
what let a fresh session continue work, on any harness, including one that has never
seen the old transcript format. At least one harness re-runs session-start hooks
after compaction; if yours does, that is where identity gets re-injected.

### 4. Hooks, and what a guard can do (chapter 08)

This is the row that decides whether your safety rules are mechanisms or sentences.

| Harness | Hook style | Can a pre-tool hook deny? | If the hook crashes or times out |
|---|---|---|---|
| Claude Code | Shell command, HTTP, MCP tool, and more; 35 events | Yes: exit 2 or JSON | **Fails open by default.** `"onFailure": "block"` makes it fail closed (2.1.295+ for command and HTTP hooks, 2.1.328+ for MCP-tool hooks) |
| Codex CLI | Shell command or MCP tool; 14 events | Yes: exit 2 or JSON; can rewrite input | The security cookbook says errors, timeouts or malformed output "can allow a tool call to proceed" (stated for a managed-hook recipe; no page read states crash behaviour for a plain user hook). Hooks must be trusted by hash first |
| Antigravity CLI | Shell command; 6 events | Yes, but **only by exiting 0 with JSON**. Exit 2 does not deny | Fails open for user and workspace hooks; organization-required hooks fail closed |
| Pi | In-process TypeScript; about 40 events | Yes: handler returns `block: true` | A handler error blocks the tool. Hang: not stated |
| OpenCode | In-process TypeScript plugin hooks | Yes: a permission hook can set `deny` | Not stated |
| Goose | Shell command; 12 events | Yes: exit 2 or JSON, `PreToolUse` only | Fails open unless that hook sets `on_failure: block`. A bad matcher is skipped with a warning |
| Hermes Agent | Shell hooks (compatible with the Claude Code block format), in-process Python plugins, gateway hooks | Yes, from shell hooks and Python plugins; gateway hooks cannot block tools | Shell hooks fail open unless `fail_closed: true`; Python plugin callbacks fail closed on exception or timeout. Shell hooks need first-use approval |
| OpenClaw | In-process JavaScript or TypeScript plugins. Shell-command hooks: not found | Yes: `before_tool_call` can block or require approval | Fails closed: an error or a 15-second timeout blocks the call |

**What this means in practice:**

- Read your own harness's row before trusting a single guard. If the default is
  fail-open, a guard with a wrong path or a crashing interpreter lets everything
  through, and looks exactly like a guard that found nothing to object to.
- Set the fail-closed switch where one exists, on every guard, and keep the recovery
  command next to it: a broken fail-closed guard can lock the session out of its own
  shell.
- Run a guard canary at session start: fixed payloads that each guard must refuse.
  It tells you a guard is alive on any harness. (One harness also reports the outcome
  of every guard chain, including a guard that failed, so a second hook can watch.)
- Shell-command guards port between the harnesses that use shell hooks, with the
  deny convention adjusted. Moving to an in-process hook system means rewriting each
  guard as plugin code. Chapter 16 covers the port.

### 5. Permissions and sandboxing (chapter 08)

| Harness | Default posture, as documented |
|---|---|
| Claude Code | Permission modes from manual to bypass; a classifier-based auto mode is the interactive default; deny rules hold in every mode. The Bash sandbox is off by default and the docs say it "isn't a security boundary" |
| Codex CLI | OS sandbox on, workspace-write, no network by default; approval policies |
| Antigravity CLI | Modes plus allow/ask/deny rules; OS sandbox; sandboxed commands have no network until domains are allowed |
| Pi | No approval prompts and no built-in sandbox; isolation comes from a container you supply |
| OpenCode | Ordered allow/ask/deny rules; the base policy allows nearly everything; no OS sandbox for the shell |
| Goose | Autonomous by default; manual and smart approval modes; no OS sandbox found |
| Hermes Agent | Approval modes with a hardline blocklist beneath them; scheduled jobs deny flagged commands by default; container and remote backends |
| OpenClaw | Host commands run without approval by default; sandbox off by default; several container backends |

**Still yours:** a statement of what must never happen, expressed as deny rules and
guards that hold in the most permissive mode you ever run. Headless and scheduled
runs are where a permissive default bites, because nobody is watching. The answer
the source system has moved to (the write-up arrives with the next revision of chapter
12) is a worker whose per-run grant is its whole permission:
anything outside is refused on the spot and reported, and no approval dialog can
exist.

### 6. Skills, commands and plugins (chapter 07)

The `SKILL.md` folder (instructions whose body is loaded only when the task calls for
it) is now common ground: all eight read it, several from shared `.agents/skills`
or `.claude/skills` locations. Plugin systems exist on Claude Code, Codex,
Antigravity, Goose, Hermes and OpenClaw, several with a marketplace or hub; Pi has
packages; OpenCode has plugins.

**Still yours:** deciding what is resident and what is loaded just in time (the rule
files that must bind every turn against the knowledge that can wait for its trigger),
and treating third-party skills as untrusted code. One always-on project's docs use
those words; the other's tell you to treat the computer as compromised if a revoked
skill ever ran. Scan before you install (the quarantine-scout template is one way).

### 7. Subagents and workers (chapter 12)

| Harness | What it offers |
|---|---|
| Claude Code | Agent files with per-agent model, tools, permission mode and worktree isolation; background by default; nesting to three layers; experimental agent teams |
| Codex CLI | On by default, parallel; agent files set a per-agent model and reasoning effort but cannot change sandbox, approvals or provider |
| Antigravity CLI | Agent files with tools, model tier, skills and hooks; background and parallel; orchestration commands |
| Pi | Not built in, by design; an example extension runs separate processes |
| OpenCode | Agent files with model and permissions; children always run in the background |
| Goose | A `delegate` tool, five at once; subagents cannot spawn subagents; disabled in the approval modes |
| Hermes Agent | `delegate_task`, background, ten at once; children cannot write memory or send messages; results carry a `checks` record built from tool results |
| OpenClaw | Background sub-agents with their own session, model, tools and sandbox; scripted fan-out |

**Still yours:** the contract (also arriving in chapter 12's next revision). A brief
that names what the worker owns, the artifact
path, numbered yes/no checks written before the work starts, and an exit clause; and
the habit of grading the artifact, not the worker's summary. Hermes's `checks` record
is the same instinct shipped as a feature. Where a harness lets a subagent inherit
everything from its parent, a separate headless session with its own narrow grant is
the stronger worker.

### 8. Headless use (chapters 04 and 12)

All eight have a one-shot, non-interactive mode with machine-readable output; several
add an SDK, an HTTP API or a long-lived RPC mode. Two details from the docs are worth
carrying into any design: on one harness the headless mode skips the folder-trust
check, so a repository's own hooks run in a folder you never trusted; on another, a
headless run whose actions were blocked can still exit 0. An exit code is not a
verdict.

### 9. Scheduling and always-on (chapters 04 and 09)

| Harness | What it offers |
|---|---|
| Claude Code | Cloud scheduled tasks (one-hour minimum), desktop scheduled tasks, and in-session loops that fire only while a session is running and idle and expire after 30 days. After a machine restart, background sessions need a person to restart them |
| Codex CLI | No scheduler in the CLI; scheduled tasks live in the desktop app and on the web. An external scheduler calls the headless mode |
| Antigravity CLI | In-conversation `/schedule`; a remote-control daemon installed as an OS service |
| Pi | Not found; an extension can wake an idle session |
| OpenCode | Automations (once, interval, cron, on an event), documented in changelogs and the config schema; a background service |
| Goose | Cron-scheduled recipes; a server with a scheduler and a documented login service |
| Hermes Agent | Cron with a pre-check gate that decides whether to wake the agent, catch-up, a ledger that separates "ran" from "delivered", and a global pause; the gateway installs as an OS service |
| OpenClaw | Automations with agent, command and script payloads and condition triggers; the gateway installs as an OS service. The heartbeat is now an ordinary job, off on new installs |

**Still yours on most coding harnesses:** most of it. The built-in schedulers there
are tied to a running session, a desktop app, a cloud service or the harness's own
server. The OS scheduler plus
scripts (chapter 04) remains the dependable base, and it has a property worth keeping:
it does not need the harness at all, so it keeps running when the harness is gone.
(Some built-in schedulers can run a plain script or command with no model turn; they
still need their own gateway or server to be up.) **Still yours everywhere:**
a staleness check on every job from outside that job, an alert path that does not
share the job's interpreter, and the rule that a statement about future action is only
true if a mechanism was attached in the same turn (chapter 13). Hermes's split between
"ran" and "delivered" is worth copying whatever you run.

### 10. Messaging channels and who is speaking (chapters 06 and 08)

| Harness | Channels | How the sender is checked |
|---|---|---|
| Claude Code | Channels (research preview): Telegram, Discord, iMessage, into an open session | Allowlist by pairing code or handle |
| Codex CLI | Not found for the CLI; a sibling cloud product has texting, email and Slack | Not applicable to the CLI |
| Antigravity CLI | Not found | Not applicable |
| Pi | Not found | Not applicable |
| OpenCode | Not found for the local app; the vendor's hosted Console agents take Slack, Discord and email | Not stated |
| Goose | Telegram gateway (experimental) | Six-character pairing code, valid five minutes |
| Hermes Agent | A long list including SMS, email and iMessage | Default deny: user-ID allowlists or pairing codes; email needs an authenticated sender and a pinned authentication-results host |
| OpenClaw | A long list including SMS and iMessage | Pairing by default; an unknown sender's message is not processed until approved |

**Still yours:** the second half of the problem. Pairing proves which account a
message came from. It does not tell the agent how far to trust what the message
says, and it says nothing about text that arrives *inside* a trusted turn: a quoted
email, a web page, a peer agent's report, a transcript line with a name on it. The
pattern this guide is moving to is mechanical (chapters 06 and 08 still describe it as
a habit; treat this paragraph as the newer advice): outside text is wrapped as data by the code
that injects it, a speaker label is itself data, and anything acted on as the
operator's word resolves to a record in a channel that is theirs. One harness's docs
note that anyone on a channel's allowlist can approve tool use if the channel relays
permissions. Decide deliberately what an inbound message is allowed to authorize.

### 11. Voice (chapter 05)

Speech input is widespread (dictation or live voice on seven of the eight; Pi's docs
describe none). Spoken replies exist in several. Wake words and phone calls are documented only for
the two always-on harnesses, one of them for outbound calls only, through an optional
skill. **Still yours:** the gates around the microphone: input that fails
closed, a rule that voice text is not proof of who spoke, quiet hours, and not
talking over yourself.

### 12. Remote and mobile control

Claude Code, Codex, Antigravity, OpenCode, Hermes and OpenClaw all let you drive or
approve a session from a phone, each with its own way of tying the phone to the
session (a pairing code, or the same vendor account). Check what an approval
tapped on a phone can authorize, and whether the phone side is locked by biometrics
by default or by a setting that can be switched off. If a tap can approve spending or
sending, verify the tap on the agent's side too.

### 13. Self-improvement (chapter 10)

| Harness | What writes what |
|---|---|
| Claude Code | Auto memory saves corrections unprompted; instruction and skill audits are user-started |
| Codex CLI | Memories written from past chats (off by default); skill drafting is user-started |
| Antigravity CLI | `/learn` proposes a rule or skill and applies it only after approval |
| Pi, OpenCode | Not found |
| Goose | May offer to save a pattern to memory |
| Hermes Agent | A background review after turns writes memory and creates or patches skills, on by default; a curator archives unused agent-made skills, with a ledger and rollback |
| OpenClaw | Self-learning on by default: a background review may write one learned skill; undo, drafts and archiving |

**Still yours:** provenance and promotion. This guide's loop (chapter 10) logs a
correction and promotes a pattern only after it recurs. The source system adds two
rules: every rule line records who owns it, and text the agent wrote for itself never
outranks the operator's rulings. If
you turn on a harness's automatic loop, give it the approval step, and make sure a
skill written after reading untrusted content cannot quietly become standing
behaviour.

### 14. Audit and observability

Transcripts on disk and OpenTelemetry export are common. Two cautions from the docs:
one vendor warns that its transcript format is internal and scripts that parse it can
break on any release; several projects delete logs or transcripts on a default
schedule, from 24 hours to 30 days. **Still yours:** your own record of what matters, in your own format, and
tamper evidence for the files that define the agent (rules, hooks, settings): a
signed change log with its tip stored off the machine, so that "nothing changed" is a
checkable claim.

### 15. Agent-to-agent messaging (chapter 12)

Cross-session messaging now exists on Claude Code, Codex (a queue command),
Antigravity, OpenCode, Hermes and OpenClaw; the two always-on harnesses add an A2A
plugin with per-peer tokens. One vendor's docs state the rule this guide arrived at
independently: a message from another session never counts as the user's consent.
One always-on project notes that agents on a shared gateway can read each other's
sessions by default. **Still yours:** consent gates between agents, a trust ledger
that sets how hard you check a peer's work, and the principle that a peer's output is
data.

### 16. Model and provider portability (chapter 16)

| Harness | Models it will drive |
|---|---|
| Claude Code | Claude models only, through several clouds; the docs say routing to non-Claude models through a gateway is unsupported |
| Codex CLI | Any endpoint that speaks the OpenAI Responses API; local model runners |
| Antigravity CLI | Gemini models plus listed Claude models; a Gemini-compatible endpoint only |
| Pi, OpenCode, Goose, Hermes Agent, OpenClaw | Many providers, compatible endpoints and local models; several accept a subscription sign-in in place of an API key |

If engine independence matters to you, this row matters more than any benchmark.

## What No Harness Gives You

Collected from the sections above: the disciplines we did not find in the rows we
read. That is a statement about what we read, not proof of absence, and there are
near-counterparts worth knowing: one project's standing-orders page teaches execute,
verify, report; one harness reports the outcome of every guard chain; one returns a
checks record with a subagent's result and separates "ran" from "delivered" for
scheduled jobs. Not all of the items below are written up in chapters 01 to 14 yet:
the verification and monitoring rules are practices of the source system that the
next revision of this guide adds.

- **Verification as a rule.** "Verified" means a check ran and its output is in
  hand; identifiers, quantities and names are never written from memory; a negative
  read through one channel is "unreachable from here", not "it is down".
- **Monitoring that cannot lie.** A probe prints one token on every path and its exit
  code answers only "did I run"; a check that could not run says so; every in-process
  alarm has a reader outside the process.
- **Authority that flows one way.** Standing orders the agent can read and not grant
  itself, tiers by reversibility, and a board for what can wait. (One always-on
  project's docs do teach a standing-orders pattern in its instruction file; the
  mechanism that keeps the agent from writing its own authority is still yours.)
- **Promises with mechanisms.** No statement about future action without a scheduler
  or watcher attached in the same turn.
- **Memory you can audit.** Write discipline, supersession, correction tiers, recall
  self-tests.
- **Continuity across engines.** Several harnesses ship importers that pull another
  harness's settings, skills, subagents or memory in. They are worth trying first.
  None documents holding a household of scheduled jobs steady while the engine is
  gone, or carrying guards across with their failure behaviour known. Chapter 16.

That list is, roughly, the difference between an agent that can act and an agent you
can leave alone.

## If You Are Starting Today

- **Want a personal agent quickly, on a harness that already has the gateway,
  channels and scheduler?** Look at the two always-on projects first, and read their
  own security pages before anything else. One says separate
  agents are not sandboxes. The other says it does not isolate hostile users who
  share a gateway and that agents can read each other's sessions by default, and it
  runs host commands without approval, with its sandbox off, unless configured.
- **Want the smallest thing you fully understand?** A minimal harness plus the
  patterns in this guide. You will build more and own all of it.
- **Already on a coding harness?** Keep building on the OS: scheduler, queues, plain
  files, shell-command guards. That is the layer that ports (chapter 16).

Whichever you choose, the first week's work is the same: prove the rules load, wire
one verified channel to yourself, put the guards in and break one on purpose.

## Common Mistakes

- **Reading "has hooks" as "has guards".** Ask what happens when the hook fails.
- **Treating built-in memory as the memory system.** It is a notes file.
- **Assuming a feature in the docs is in your build.** Several are staged, plan-gated
  or behind flags.
- **Letting a default-on learning loop write standing behaviour** from sessions that
  read untrusted content.
- **Choosing by benchmark.** The guard contract, the instruction caps and the
  provider row will shape your agent far more.
- **Trusting this chapter past its date.** Re-read the sources.
