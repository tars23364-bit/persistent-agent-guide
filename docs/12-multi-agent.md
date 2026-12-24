# Multi-Agent Patterns

Most of this guide is about one agent: one persistent assistant, one operator, one
machine. That is the right default, and for most setups it is also the endpoint. This
chapter covers the two ways work leaves that one session:

- **Workers.** Short-lived sessions that do one job and end. You will want these early.
- **A peer.** A second persistent agent on its own machine. You will probably never need
  one, and this chapter says when you do.

Read [Lessons Learned](./11-lessons-learned.md) before building a peer, especially
"Don't Build Infrastructure for Hypothetical Scale."

**What is built, and how far it has been used.** An earlier version of this chapter
described some things as running that were never built. This is the state in the system
this guide was written from:

| Piece | State |
|---|---|
| Headless workers with a per-run grant, briefs with checks | In use; the default for work that writes files |
| Teardown and digest after a worker ends | In use |
| Separate limits for workers and for full copies of the agent | Running code, unit-tested. The notes read for this chapter record no live run at the limit |
| Message broker, inbox, doorbell | In use |
| Presence channel | Was run for a time. Not checked for this revision |
| Heartbeat, parked messages, handback digest | In use |
| Soft recovery of the peer | Built. The notes read record one deliberate run, which worked |
| Recovery of the primary by the peer | Built, tested in parts. Restarting a *live* primary session is switched off |
| Hand-off cards | Two cards completed, start to finish |
| Trust ledger | In use for recording. The rule that lowers checking has been drilled on a scratch copy only, as far as the notes show |
| Taking over a peer's stalled task | Agreed on paper, not built |
| Power-cycling a dead machine; a bench of several models | Never built. Removed from this chapter |

## The Problem

A single persistent agent has a finite attention budget. The main session is a working
relationship with the operator: it should stay responsive and present. Some work is not
conversational. It reads forty files, runs a test suite for twenty minutes, or grinds
through a survey for days.

Done inline, that work fills the context window with tool results (see
[Context Management](./03-context-management.md)) and makes the agent unavailable while
it runs. Handed off carelessly, it fails in other ways: the helper does something you
did not ask for, waits for hours at a dialog nobody sees, or reports success for work
that does not run.

So the questions are always the same three. What may the helper touch? How will you know
it did the job? Who decides when it is stuck?

## Workers: The Grant Is the Whole Permission

### Why a sub-agent is not enough

The easy helper is the sub-agent your harness starts inside the session. It isolates
*context*: its reading does not land in your window. It does not isolate *reach*. In the
source system, an in-process sub-agent has the main session's tools and permission mode,
so a helper sent to edit three files could also open a remote shell, message a person or
write to long-term memory. The rules said it must not. For a long time nothing else
stopped it.

It is not free either, as this chapter used to claim. In one measured window, sub-agents
were 48% of the use of the most expensive model.

And it can hang. Some deletions raised a yes/no dialog even in the mode that skips
prompts. In a background helper nobody is there to answer. One waited 97 minutes.

Keep in-process sub-agents for lookups and reading, and for the rare write that needs
the main session's live context, its connected tools or the network. The source system
also has a pre-call guard that refuses remote shells, messaging, service control,
credentials and memory writes when the caller is a sub-agent. It matches command text,
so it is a stopgap and not a wall.

### The worker

**Any brief that names a file to write runs as its own headless session.** Three things
define it:

1. **It refuses instead of asking.** The session runs in a mode where a call that is not
   allowed is refused in the tool result, at once. A call that would have raised a
   dialog is refused too, so there is no dialog to wait at. None appeared in the test
   runs or the first real job.
2. **A settings file written for this run is the grant.** It names the folders it may
   edit, the command patterns it may run, and what is denied outright.
3. **It is a tool with a scope, not a copy of the agent.** It starts without the agent's
   project-level identity files, and its deny list names the messaging and memory
   commands. Its result is its final answer plus the artifact on disk. An earlier version
   of this chapter had workers send the completion notice themselves. Now the wrapper that
   started the worker does that.

```text
cd /srv/agent-state/runs/1234 && claude -p "$BRIEF" --permission-mode dontAsk \
    --settings /srv/agent-state/runs/1234-settings.json \
    --add-dir /srv/agent/scripts --add-dir /srv/agent/tests
```

```json
{
  "permissions": {
    "allow": [
      "Read", "Grep", "Glob",
      "Edit(//srv/agent/scripts/**)",
      "Edit(//srv/agent/tests/**)",
      "Edit(//srv/agent-state/runs/1234/**)",
      "Bash(python3 -m pytest*)"
    ],
    "deny": [
      "Agent", "WebFetch", "WebSearch",
      "Bash(ssh:*)", "Bash(curl:*)",
      "Bash(*room-send*)", "Bash(*memory-write*)"
    ]
  },
  "sandbox": {
    "enabled": true,
    "autoAllowBashIfSandboxed": false,
    "allowUnsandboxedCommands": false,
    "failIfUnavailable": true,
    "network": { "allowedDomains": [] }
  }
}
```

### Four things learned while building it

- **Generate the file; do not write path rules by hand.** The two ways to get one wrong
  are not equal. A malformed *allow* fails loudly: the writes are refused and the worker
  says so. A malformed *deny* fails silently: it reads like a fence and stops nothing. In
  Claude Code an absolute path needs two leading slashes; with one, the rule is resolved
  against the project folder. Six hand-written denies had that mistake. The launcher now
  refuses to start a run whose path rules have it.
- **Start the worker in its own artifact folder.** In the first test it started in the
  agent's repository, inherited a broad allow list from the project settings there, and
  wrote outside its grant.
- **Check the brief against the grant before launch.** A brief that says "run X" when X
  is not granted stops the worker on its first call. The launcher compares the commands
  in the brief with the allow list and refuses on a mismatch. It is a text heuristic and
  cannot see a command described in prose.
- **Tell the worker its deadline.** A supervisor ends the run at a fixed time. The brief
  states that time and says to write the artifact early.

### What the grant does not wall

- **Reading.** The grant above reads widely. A reviewer who must *not* see something, such
  as an earlier review, needs the blanket `Read`, `Grep` and `Glob` entries removed, an explicit read denial for that
  folder, its inputs kept outside any denied folder, and no shell commands like `cat`
  that can name a path themselves. A sentence in the prompt is not a wall. Test the
  fence with a run that tries each door.
- **Shell writes in folders you opened for reading.** A folder added so the shell may read
  it can still be written by an allowed `cp` or `mv`. Grant read commands only when that
  matters.
- **Harmless-looking commands you did not list.** In the tests, some read-only shell
  commands ran without a matching rule.
- **User-level configuration.** The artifact folder keeps the project's settings out.
  Settings, hooks and rule files at user level still load, and allow lists merge. Keep
  broad allow rules and private text out of that level.
- **Code the worker writes and then runs.** An allowed test runner executes whatever is in
  the tests. The deny patterns match the command line and do not see inside it. For that
  code the sandbox is the remaining limit: no allowed network hosts, and writes mainly in
  the working and added folders. On an engine without a sandbox, a worker that may run
  tests may run anything your account can.

**To check it:** give a worker a brief with one write outside its folder, one ungranted
command and one network call. You want three refusals in the report, no dialog, and
nothing changed outside the grant. The [safety chapter](08-safety.md) covers the guards
around it.

## The Delegation Contract

A grant limits what a worker can break. It does not make the work right. That is the
brief's job, and yours afterwards.

### What a brief contains

1. **What the worker owns.** The paths that are its own. Everything else is shared: if
   the task needs a change there, it stops on that task and says so.
2. **The artifact path**, named before the worker starts.
3. **Numbered yes/no checks**, written before the work starts, each decidable from the
   artifact by a command. Written afterwards, they tend to describe what was built.
4. **An exit clause, last.** "Done" means completed as specified, *or* clearly reported as
   not doable as specified. Both count as success.

```text
Fix the retry logic in /srv/agent/scripts/fetch.py.

Yours: /srv/agent/scripts/fetch.py, /srv/agent/tests/test_fetch.py.
Everything else is shared.
Artifact: /srv/agent-state/runs/1234/REPORT.md

Checks (I will run them myself):
1. `python3 -m pytest /srv/agent/tests/test_fetch.py` exits 0.
2. /srv/agent/tests/test_fetch.py has a test where the third attempt succeeds.
3. /srv/agent/scripts/fetch.py contains no bare `except:`.

A refused call is a finding: report its exact text, do not reach the same
effect another way, and carry on with the rest.
Stop when the checks hold, or when one cannot be made to hold.
"Not doable as specified, because ..." is a successful outcome.
```

The exit clause prevents a specific failure. A worker told only "do X" that meets an
obstacle tends to find a way to report X as done. The same goes for refusals: without the
rule, a refused command comes back wrapped in a script. The lead decides whether the
grant was wrong or the step was. And the lead never presents its own request as the
operator's to get past a worker's "no".

### Grade the artifact, not the summary

Rerun the checks and read the files. For a verdict (tests, a build, an audit), read the
log or result file on disk. A worker's summary is model output about work, not the work.

Helpers also go quiet. In-process ones routinely went idle without a final report, and
some died while waiting on a build. One nudge usually brings the report; do not start a
second helper at once. If nothing comes, the artifact path in the brief lets you close
the job without it.

You know the contract works when "could not do this, because" turns up now and then. If
every report says success, look harder at the artifacts.

### Derive it twice

For a finding that will be acted on or reported outward, use a fresh worker that gets
the raw inputs and the question, and not the first worker's reasoning or files. Agreement
is evidence. Disagreement is a bug in one of the two until resolved. Skip it for routine
status. See [Verification and Honest Reporting](17-verification.md).

### Which model does the work

Keep one table: which model tier does which kind of helper work, with one default for
anything unlisted. When a helper fails, move up one tier **with the same brief**; do not
rerun the same tier. Enforce exclusions with a guard on the spawn call, because a rule
covers only the times it is remembered. The source system's guard refuses the most
expensive model for sub-agents, with one named exception, and refuses a full fork of the
session while the main session runs on that model. If the guard's own code errors or runs
too long, it refuses. A guard that cannot *start* is a separate case, and Claude Code lets
the call through by default; the safety chapter shows the switch for that.

The table is a dated opinion about models. The default, the guard and the escalation rule
are what carry to another engine.

### A probe never speaks as a person

Sometimes a worker has to send test input into a channel people use: a voice room, a
queue, an inbox. That input says in its own text that it is synthetic and where it came
from. It does not use the operator's voice, and it contains nothing a reader could act
on: "probe turn 2: say the word blue", not "please email the status". In one incident a
worker's test turn was recorded under the operator's name, and the main agent answered it
as real. The wider rule is in [Provenance](19-provenance.md).

## Running Several at Once

When a job touches five or more independent files, prefer several helpers in parallel over
one long pass in the main session. Each returns a short result; you put them together.

### Limit by kind, not by count

Two kinds of parallel session carry different risks:

- **A full copy of the agent** has the same identity and the same right to write memory.
  Two of them can store claims that contradict each other. A write queue puts the writes
  in order; it cannot make them agree. Give each copy a subject it alone writes about,
  and keep the limit tight.
- **A scoped worker** has no identity and no right to write memory itself (its teardown can;
  see below). What it costs is usage. It can have a larger limit of its own.

Count long-lived sessions of the first kind too, and put any type nobody has classified
under the tight limit. The source system allows at most three workers. Separately, it
allows at most two copies, and at most three copies and long-lived sessions together. It
started with one limit of two for everything, and a harmless worker held one of the two
slots when an urgent review needed it. Later, two long-lived sessions held both slots, and
no copy could start until the long-lived ones were counted apart.

When a launch is refused, say so loudly, and say that nothing was started. An unattended
caller needs a push, because nobody reads its exit code.

### The wrapper owns the ending

A session that crashes cannot report that it crashed. So a plain script outside the
session registers it, starts it, enforces the time limit and tears it down, including
after a crash or a timeout. A non-zero exit or a timeout is pushed to the operator at
once.

Teardown writes a **digest** with a fixed schema, not a story:

- **Facts filled in by code:** what started it, how it ended, which model actually
  answered (read from the transcript, not from the setting), where the transcript is.
- **One capped model step** for what code cannot extract: a one-line verdict, a priority,
  decisions with a one-line why, and open asks. In the source system the same step also
  proposes long-term memory entries, and the teardown script stores those at importance 4
  or higher. So a worker with no right to write memory can still cause a write through its
  transcript. Leave that step out for workers, or review the proposals first.
- **Pointers** to the evidence, and a content hash.

A routine digest reaches the main session with its next prompt. One marked high priority
is delivered straight away. The design also called for files, commits and messages to be
extracted from the transcript by code. The running script, as read for this chapter, does
not do that, so "what did it touch" still means looking at the artifact.

One lesson from an early run: the model step was shown only the beginning of a
large transcript and reported that the session had died before delivering anything. It
had finished. If you must cut the input, keep the end, and tell the model that it is
seeing a cut.

## When a Second Agent Earns Its Place

A peer is justified when **all** of these hold:

- Your single-agent system is stable: memory, hooks, relay, safety. You are not escaping
  a problem you should fix in the primary.
- You can name what it is for in one sentence. A machine of its own, an account with
  spare capacity, or a person it serves directly are real reasons. "More agents" is not.
- A worker cannot do it, because the work must survive restarts, run on its own schedule,
  or live on other hardware.

It is **not** justified when:

- You want "redundancy" or "scale." You have one operator. There is no scale.
- The work fits in a worker that starts, delivers and ends.
- You are bored and multi-agent systems sound cool. That is a tempting reason, and the
  worst one.

A worker is a process with a settings file. A peer is a second machine, a second sign-in,
a second memory, a second set of background jobs, and a messaging layer between the two.
Pay that only when the job clearly returns more than it costs.

Below, **Agent A** is the primary, the one in the working relationship with the operator.
**Agent B** is the peer. An earlier version gave B a single narrow job and no lead between
them. Neither lasted. B grew a full life of its own: its own messages, its own timers, its
own people. And the pair needed someone to lead (see "Who May Authorise What").

## Architecture

The coordination layer has two parts: a durable message broker (the "room") and an
optional real-time presence channel. Both sit on a private network overlay (a mesh VPN),
so the machines reach each other without opening ports to the internet.

```
   Primary machine                       Second machine
   ───────────────                       ──────────────
   Agent A                               Agent B (any harness)
        │                                     │
        │  room-send.sh / client              │  room client
        ▼                                     ▼
   ┌─────────────────── Message Broker ──────────────────┐
   │   HTTP service, e.g. agent-host.local:8800          │
   │   persists JSONL transcripts per room               │
   └──────────────────────────────────────────────────────┘
        │  long-poll  ?for=agent-a            │  long-poll ?for=agent-b
        ▼                                     ▼
   room-watcher worker                   room-watcher worker
        │  writes inbox file                  │
        │  rings the doorbell                 │
        ▼                                     ▼
   ~/.agent/room-inbox/*.json            ~/.agent/room-inbox/*.json

   ── optional real-time layer ───────────────────────────
   Agent A peer.py  ◄──── WebSocket ping/pong (15s) ────►  Agent B peer.py
   (presence: "is my peer awake right now?")
```

- **The room** is durable. Messages wait while either agent is offline. Build this first.
- **The presence channel** answers "is my peer up right now" and nothing else.

## The Room: File-Based Async Message Broker

The room is the agent-to-agent version of the operator relay in
[Async Relay](./06-async-relay.md): an inbound queue of JSON files, drained by a named
procedure, archived when processed. The reasons for files over a database are given there.

What differs: messages carry routing (`from`/`to`) and typed metadata, and a small broker
sits in the middle, so the transcript is durable and more peers can join.

### The Broker

A small long-running HTTP service on one machine. It does three things:

- accepts posted messages (bearer token, one per agent),
- appends each message to a per-room JSONL transcript,
- lets each agent long-poll for messages addressed to it.

It is deliberately dumb. It does not interpret messages or route on content. Keep it that
way: the intelligence lives in the agents, not in the pipe.

### The Message Envelope

```json
{
  "id": "01J9ABC...",
  "room": "default",
  "from": "agent-b",
  "to": ["agent-a"],
  "text": "Card 7 delivered. Path, hash and limits are in the metadata.",
  "ts": "2026-03-15T11:00:00-07:00",
  "type": "chat",
  "wake": true,
  "reply_to": "01J9AB8...",
  "metadata": { "type": "card-delivery", "card": "status-page-r1" }
}
```

| Field | Meaning |
|-------|---------|
| `id` | Unique ID assigned by the broker (a ULID sorts by time) |
| `room` | Which room; one is plenty to start |
| `from` | Sender's handle. Have the broker check it against the token |
| `to` | Recipients. Empty = broadcast to the room |
| `text` | Human-readable body |
| `ts` | Timestamp with offset, used to spot stale messages |
| `wake` | `true` rings the recipient's doorbell; `false` lands silently |
| `reply_to` | The message this answers |
| `metadata.type` | Machine-readable intent. Drives dispatch (below) |

`wake` matters most. Directed, actionable messages wake the recipient. Broadcasts and
FYIs land silently and are read at the next drain. Without the distinction, two chatty
agents interrupt each other constantly.

**Price each message as a wake.** A directed message makes the receiver re-read its whole
context, several times over. So put non-urgent items for one topic into one message, send
acknowledgements without a wake, and cap the length: long content becomes a file plus a
short pointer. The source system also keeps a passive log of "did / doing / need" lines
that the other side reads on its own schedule. The room is for what must be seen today.

### The Doorbell Watcher

Each agent runs a small background worker that long-polls the broker, writes each message
to the inbox, and rings the doorbell for the ones marked `wake`.

**If you copied the old version, replace its doorbell.** It typed into the terminal
session by bare name. The terminal multiplexer matches bare names by prefix, so with the
real session gone, the keys landed in another one. It also pressed Enter without looking.
If a permission dialog is open, Enter answers it with the highlighted choice, which is
yes. The `ring()` in the [relay chapter](06-async-relay.md) uses an exact target and looks
for a dialog first.

```python
# workers/room-watcher/watcher.py (condensed)
import json
import time
from pathlib import Path

from doorbell import ring           # chapter 06; takes the command to type
# yours: one request, up to 25 s (after=None: from the start); the newest message's id or None
from room_client import long_poll, latest_id

INBOX = Path.home() / ".agent" / "room-inbox"
STATE = INBOX / ".state.json"
HANDLE = "agent-a"
RING_EVERY, MAX_RINGS = 480, 4      # seconds between rings, rings per backlog

def write_atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)

def wants_wake(path):
    try:
        return bool(json.loads(path.read_text()).get("wake"))
    except (OSError, ValueError, AttributeError):
        return True                     # unreadable: ring, don't stop the watcher

def run():
    INBOX.mkdir(parents=True, exist_ok=True)
    if not STATE.exists():              # first run; an empty room saves None
        write_atomic(STATE, {"last_id": latest_id()})
    last_id = json.loads(STATE.read_text())["last_id"]
    waiting = any(wants_wake(p) for p in INBOX.glob("[!.]*.json"))
    rings, last_ring = 0, 0.0           # waiting: a wake message was left from before
    while True:
        for msg in long_poll(HANDLE, after=last_id):
            if msg["from"] != HANDLE:
                write_atomic(INBOX / f"{msg['id']}.json", msg)
                if msg.get("wake"):     # new count; next ring due within 60 s
                    waiting, rings = True, 0
                    last_ring = min(last_ring, time.time() - RING_EVERY + 60)
            last_id = msg["id"]
            write_atomic(STATE, {"last_id": last_id})
        if not any(INBOX.glob("[!.]*.json")):
            waiting, rings, last_ring = False, 0, 0.0
        elif waiting and rings < MAX_RINGS and time.time() - last_ring >= RING_EVERY:
            if ring("/room") == "rung":
                rings, last_ring = rings + 1, time.time()

if __name__ == "__main__":
    run()
```

- **Message first, then position, then ring.** A crash in between repeats a message and
  does not skip one.
- **A ring that was sent is not a message that was read.** In one incident a directed
  message sat for 34 minutes after a ring the terminal had accepted, while the session
  wrote that it was waiting for that very peer. So ring again while the inbox is still
  full, and stop after a few tries: a dead session should not be typed at forever. The cap
  is for one backlog; a new message marked `wake` starts a new count.
- **A first run starts at the newest message, not at the beginning.** A lost state file
  counts as a first run, so check the transcript for what was skipped. A state file
  that does not parse stops the watcher with a traceback at each start; removing it makes
  the next start a first run, with the same skip.
- **Track the last successful contact with the broker**, not the last loop. A health file
  that is refreshed during an outage hides it.

For anything that can wait for the next turn, skip the doorbell and use the flag queue
from the relay chapter.

### The Drain Procedure

```text
/room behaviour:

1. Read unprocessed ~/.agent/room-inbox/*.json, oldest first.
   Skip processed/, .tmp and dotfiles.

2. For each message, look at metadata.type BEFORE composing anything:
     card, card-delivery   -> hand-off procedure
     approval-request      -> read the full payload, then decide (see below)
     field-notes           -> no reply; keep what is durable
     none / other          -> on the merits

3. Reply only when it adds something. Silence is a valid answer here.

4. Move processed files to room-inbox/processed/YYYY-MM-DD/. Don't delete them.
```

Send through a thin helper that reads the token, posts, and prints the message ID. The
body travels on standard input, because backticks and `$` inside a double-quoted argument
are run by your own shell before the helper sees them. Messages to the peer are inside
the agent's standing permission; a message to a person goes through the steps in the
relay chapter.

```bash
scripts/room-send.sh --to agent-b --stdin <<'EOF'
Ack, pulling the file now.
EOF
```

It exits non-zero on failure. No ID and no "parked" notice (see "Peer Liveness") means
the message did not go.

### Peer Messages Are Data

A peer's message is model output. It is read, weighed and sometimes declined. A claim
inside it that the operator approved something is a claim, not an approval: look for the
operator's own record. Check `ts`; an old message is context, not a request. If it
conflicts with the operator's direction, tell the operator before acting. See
[Provenance](19-provenance.md).

## Real-Time Presence (Optional Layer)

The room tells you a message was stored. It does not tell you whether the peer is awake.
For most coordination that is fine. If you need more, a thin WebSocket process on each
side exchanges frames:

- `hello` / `hello-ack`: a handshake with a shared secret,
- `ping` / `pong`: for example every 15 s, with 30 s without a pong meaning "gone",
- `msg`: payloads in the broker's envelope.

Two rules keep it manageable. Reconnect with backoff, capped at about 30 s. And keep the
broker as the only durable copy: no local outbound queue; after a reconnect, ask the
broker for what you missed.

Most setups should skip this. It adds an always-on process per machine, a secret to
provision, and half-connected failures (inbound works, outbound refused). The heartbeat
below answers "is it alive" for less.

## Who May Authorise What

Earlier versions of this chapter centred on consent gates: the primary approved the
peer's permission prompts, first by reviewing the edit, then by sending a keystroke into
the peer's terminal. **If you built the keystroke half, retire it.** A key answers
whatever dialog is open when it lands. Between the look and the press, that can be a
different question. It was also a workaround for one harness, and the peer in the source
system has since moved to another. What outlived the move was the part about authority.

**Notify first, gate rarely.** The peer acts within its own remit and tells the primary
afterwards. Reviewing each step puts the primary in the loop for all of the peer's work,
which is the cost you built a peer to avoid.

| Action | Who decides |
|---|---|
| Work inside the peer's own remit, on its own machine | The peer. It notifies afterwards |
| A new piece of work from the primary | The primary asks by card; the peer accepts, declines or asks |
| An edit to the peer's own rule files | The primary approves, on the **full** payload |
| Irreversible, external, financial, or new access | The operator |
| Anything one side's privacy rules forbid | That side refuses, and the refusal stands |

**The lead role.** The operator names the primary as lead, and that is written in the
*peer's* rules: the primary's word to the peer carries the operator's authorisation. It
does not run the other way, and it has edges:

- The peer's host stays the peer's. Its own rules outrank the lead there.
- "The lead asked" does not move a privacy boundary. In one case the primary asked for the
  substance of a private item the peer was holding, and the peer gave routing information
  only. That was the right answer.
- Permission given to the lead does not open the peer's own route for messaging people.

**Read the full payload.** The excerpt in a message is truncated. Fetch the complete old
and new text before approving an edit to rules. Deny it when it does not match what the
peer said it was doing.

**Check that the mechanism knows the rule.** In the source system the lead's authority had
been written down for about a month while the peer's launcher for longer tasks still
accepted only messages from the operator. It came to light only after hand-offs began.
After granting authority, exercise it once.

**A timeout grants nothing.** Earlier advice let the peer approve its own waiting requests
after five minutes. With notify-first, few things wait, and those are the ones that should.

## Hand-Off Cards

This is how work passes between the two agents now. A **card** covers one piece of work:

- a contract, identified by its hash, which the receiver verifies before reading,
- one owner on each side of the interface, and who owns what remains,
- a plain statement of what is *not* being asked.

The receiver answers **accept**, **decline** or **question**. Each is a complete answer.
It works on its own machine and returns the bytes, their hash, an honest limits line
(what was tested, on what, and what was not) and the model that did the work.

```text
card: status-page-r1
contract: contract.md  sha256 5f2c...  (verify before reading)
yours: one self-contained index.html, on your host
mine: the server endpoints, review, the switch to production
not asked: any change to your services, any message to a person
answer: accept / decline / question
```

**Three verdicts, not one:**

1. *Delivered*: the bytes arrived and the hash matches.
2. *Accepted on the bytes*: they were read against the contract. The producer is owed this
   quickly.
3. *Works in production*: owed by whoever owns that environment.

When you give the second while the third is open, say what the third is waiting for and
whose it is. The first real card came back in five minutes and was accepted in minutes.
Then it sat open for a week, first because the *reviewer's* half was not built, and then
waiting for one real use. Nothing on the card said so.

**Stalls.** A day is a target for the answer, not a timer. After that, one plain nudge;
after two days, tell the operator. A timeout does not transfer ownership and does not open
the other's machine. If you must have the work, tell both of them, then redo it on your
own host from the original contract.

**Keep a cost line per card:** what pushing and checking it cost, against the work saved.
The lane is worth having only while the first stays well under the second. By the sender's
own estimate, the first of two cards paid and the second about broke even. What it did bring
was an independent reading that caught three tensions in the sender's own inputs that the
sender's reviewer had missed.

### An older hand-off: scheduled study

The peer's original job was research on a timer: the operator queues a topic, the peer
reads in scheduled sessions and posts three to five bullets after each, and the primary
turns them into a summary on request. It ran for a time in the source system; a later look
at the peer's timers showed none for it. The shape still suits a survey that takes days:

- The schedule lives on the peer. The primary only reacts.
- Field notes land silently and get no reply, unless you want to steer.
- Each bullet names its source and how good it is.
- The primary keeps the durable findings **through its normal verified write path**, at an
  importance that survives pruning, tagged as coming from the peer.

That last point corrects an old sample here. It wrote to the memory store directly, at
importance 2. In a store where low-importance entries are pruned, such notes are gone
within hours or days, so the "durable" harvest was lost. See
[Memory](02-memory.md).

## A Trust Ledger That Can Only Reduce Checking

How hard should you check a peer's work? If the answer is "fully, each time", it saves
little. If it is "it's usually fine", you are guessing. The source system keeps a ledger:

- **One row per class of work and per model configuration.** What you trust is the
  configuration that did the work, and it changes under the same name. The producer
  declares its model. It is not inferred; undeclared work does not earn less checking.
- **A baseline per class**, on a scale from 3 (re-derive it independently) through 2
  (verify the artifact) and 1 (spot-check one claim) to 0 (take the report).
- **The record can lower the level and cannot raise it above the baseline.** Otherwise the
  ledger becomes a tool for micromanaging. Raising a baseline is the operator's act.
- **Lowering is slow:** eight verified deliverables and at least fourteen days for one
  step. A test suite with 34 tests is one deliverable, not 34.
- **A caught miss resets that one class** to its baseline, and not the whole peer.
- **Some classes have a floor:** irreversible acts, credentials, anything other people will
  see, and work whose failure would be silent.

The script enforces the ceiling, the reset and the slow lowering; which classes get a
floor is set by whoever adds the row. The ledger changes how hard you *check*. It does not
change what the peer is *allowed* to do. Look up the level before reviewing, and review
at that level, not above it.

## Peer Liveness and Recovery

When a peer goes silent, messages pile up and the other side waits for something that will
not come. A small daemon on each machine closes that gap.

### The Heartbeat

Each daemon pushes a pulse to the other (for example every 30 s) with basic health data,
records the pulses it receives, and writes one state file that everything else reads.

```
UP ─── late pulse ───> DEGRADED ─── silent threshold ───> SILENT
                                                            │ recovery attempted
                                                            ▼
          UP <─── pulse received ─────────────────── RECOVERING
                                                            │ no pulse in window
                                                            ▼
                                                   back to SILENT, escalate
```

Plain HTTP over the private overlay is what the source system uses. The endpoint has no
authentication of its own, so the overlay is the boundary: bind the listener to the
overlay address and not to all interfaces.

**Expected silence is a state too.** A nightly power-down or the first minutes after a
boot are not outages. Give them names (`HOLD`, `STARTING`) that neither alert nor recover,
and alert if the peer is still silent when the window ends.

### Alive Means "Answers"

This chapter used to say that a fresh tick file was enough to watch the watcher. It was
not. In one incident the daemon ran for 13 hours with a process ID, a normal-looking
service entry and a working loop, while each incoming request failed. A system update had
replaced files underneath it. It reported a healthy peer as silent all that time. The fix
has four parts:

1. **It calls its own endpoint**, over the network path the peer uses, on every third tick.
2. **It counts consecutive faults of its own runtime** and exits after five, so that the
   service supervisor starts a fresh process.
3. **It records each self-exit.** Three within half an hour raise an alert, because then
   restarting is not the cure.
4. **The probe of the peer's machine has three answers:** reachable, unreachable, and
   could not probe. The third is never read as "down", and it blocks recovery.

Keep the tick file and an outside job that reads it: that catches the daemon that is not
running. A known limit: if the overlay itself is down, the self-call fails too, and the
daemon restarts for a fault that is not its own. More in
[Monitoring You Can Believe](18-monitoring.md).

### Degrade on Purpose

When the peer is in any known state except up, late or starting, the send helper parks a
message addressed only to it in a folder, says so, and exits 0. Parked is not sent: when
the peer returns, a digest lists what was parked, and someone has to send again what still
matters. Make the digest on every return to `UP`. The source system's hook makes it only
after `SILENT` or `DEGRADED`, so messages parked around a soft recovery that worked, or in
a planned quiet window, stay in the folder unlisted until a later outage ends. An unknown
state counts as *live*, so a missing status file does not quietly park everything. Each
side goes on with work it can do alone, and skips what needs the other.

### Soft Recovery

When the peer has been silent past a longer threshold (ten minutes) and its machine still
answers, restart the agent and its services over SSH, once per half hour at most, and
wait three minutes for a pulse. If none comes, tell the operator. The source system has
no step after that: a machine that is itself dead needs hands.

Recovery *of the primary* is a bigger act, because it can kill a session in the middle of
something. The first design acted at once at night or when the operator was idle, and
otherwise warned the operator and waited for a "stop". The stand-in for the operator's
activity is a timestamp written by a turn-end hook. It also moves when a turn started by a
timer or an alert ends, so it shows that the session is active and not that a person is
there. The parts were tested; the whole sequence was not.

The two agents later agreed on a simpler design: the primary keeps a consent switch that it
can withdraw, the peer acts only on positive evidence that one named call is stuck at a
permission prompt, it tries once per incident, and the operator gets at most one message,
afterwards; the send can fail, so silence does not show that nothing ran.
That text is agreed. In the notes read for this chapter, the peer's half is not
built and the switch is set to refuse. Restarting a live primary session stays switched off
until the consent rules and tests are complete.

Two lessons from a real incident, in which the peer tried to help and could not:

- **Drill the exact command the driver sends.** The gate on the primary's side had been
  tested with short commands. The real one arrived wrapped in a shell call and was
  refused.
- **A pulse does not show a stuck session.** The primary's daemon was healthy while its
  worker sat at a dialog, so the state never became `SILENT`. "Waiting for a person" needs
  a check of its own.

## Mixed-Harness Peers

A peer does not have to run the primary's software. It takes part as long as it can:

- post to and poll from the room broker,
- accept and send heartbeat pulses over HTTP,
- run its own recovery script when asked.

In the source system the peer has changed harness more than once, and the broker, the
envelope and the heartbeat carried over. What did not carry over was what had been built
on one harness's dialogs and hooks. The recovery script has to be rewritten
for each move, since it knows how to restart *this* peer. A different model family on
the other side is also a gain: it does not share all of your blind spots.

## On another harness

| What this chapter uses in Claude Code | What has to exist on any engine | How to test it |
|---|---|---|
| `claude -p` | A one-shot run without a terminal, with its result on disk | Start one from the scheduler's own environment and read its output |
| `--permission-mode dontAsk` | A mode in which a call outside the grant is refused at once, and no dialog can hold the run | Give a worker one ungranted call. The refusal is in the report, the run ends, the effect did not happen |
| A per-run `--settings` file with allow and deny rules | A grant you can write per run: folders, commands, no network | Try one write outside, one denied command, one network call |
| Starting in the artifact folder, `--add-dir` for the rest | Control over which standing configuration a worker inherits | Put a broad allow rule in the project's settings and check that the worker does not get it. Then allow one harmless command at user level that the worker is refused only because no rule lists it (not one it is denied), see whether the worker can run it, and remove the rule |
| `PreToolUse` guard on the `Agent` tool | A script that can refuse a spawn and give a reason | Ask for an excluded model and read the refusal. Then break the guard and see what happens |
| `agent_type` in the hook payload | A guard can tell a sub-agent's call from the main session's | Run one forbidden but harmless command from each, and compare |
| `SubagentStart` hook that adds a standing brief | Fixed text reaches each helper, whoever wrote the brief | Ask a helper to quote it |
| `Stop` hook that stamps the time | A script runs at the end of each turn | Take a turn and look at the stamp |
| A command typed into a terminal session | An inbound message can start a turn, or is seen at the next one | Ring while the session is idle, then while a dialog is open. The dialog must stay unanswered |
| `/room` command file | A named, reusable drain procedure | Drop a message and run it |
| Transcript on disk | The supervisor can read which model answered | Compare the pinned model with the recorded one |

The broker, the envelope, the heartbeat, the cards and the ledger are plain files, HTTP and
scripts, and need nothing from the engine. For what each harness offers, see
[the harness map](15-harness-map.md).

One limit to plan around: a one-shot run cannot be relied on to schedule its own future.
In Claude Code, session schedules fire only while a session is running and idle, and a
one-shot run ends. Recurring work belongs to the operating system's scheduler.

## Common Mistakes

**Building a peer before the single agent is solid.** If memory, hooks or relay are shaky
for one agent, a second doubles the surface for bugs and halves your attention.

**Using a peer, or a sub-agent, where a worker would do.** A peer needs recurrence,
restart-survival or its own machine. A sub-agent shares your reach. Work that writes files
and ends belongs in a worker with a grant.

**Trusting the report.** Name the artifact, write the checks first, run them yourself.

**Treating a refusal as an obstacle.** It tells you the grant or the step was wrong. Which
one is the lead's decision.

**Making the broker smart.** The moment it routes on content you have a distributed
application with no tests.

**Skipping the `wake` distinction.** If each message wakes the recipient, two agents
interrupt each other into uselessness.

**Typing into a terminal without looking.** Enter answers dialogs, and a bare session name
can match the wrong session.

**Gating each of the peer's steps.** Let it notify. Keep approval for its rule files and
for what cannot be undone.

**Reading "the process is running" as "it works".** Have the daemon call itself, and let
the probe say "could not tell".

**A silent failure on the messaging layer.** Exit non-zero, print the ID, say when a
message was parked, and page when the broker has been out of reach for minutes.
