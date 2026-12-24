# Autonomy & Authority

A persistent agent that only ever waits for explicit instructions is a fancy
autocomplete. The whole point of a long-running agent is that it can act while
you're asleep, away, or busy — start a job, watch a log, make a small call —
and tell you what it did when you get back. But unbounded autonomy ("just do
whatever you think is best") is how you end up with a force-pushed `main`, a
deleted dataset, or an email sent to the wrong person.

This chapter covers three patterns that together let an agent act on its own
*within explicit, operator-granted limits* and report back without nagging you:

1. **Standing Orders + authority tiers** — scoped authority, recorded in a file.
   The agent may open work at a safe default level and may narrow its own
   authority. Only the operator widens it.
2. **The Async-Commitment protocol** — a rule against promises the agent has no
   mechanism to keep.
3. **The Board** — an async, non-interrupting surface for decisions, questions,
   and status the operator should see but that don't warrant a push.

They're a family because they answer the three questions of autonomy: *what am
I allowed to do?* (Standing Orders), *did I actually arrange to do the thing I
said I would?* (Async-Commitment), and *how do I tell you what I did without
interrupting you?* (the Board).

## The Problem

There's a spectrum between two bad extremes:

- **Fully supervised.** Every action waits for a confirmation. Safe, but the
  agent is useless when you're not watching. A six-hour job that needs a babysit
  at hour three is no better than a manual job.
- **Fully autonomous ("yolo mode").** The agent does whatever it infers you'd
  want. One bad inference — and inference is probabilistic — and you've lost
  data or sent something irreversible.

What you want is **explicit, scoped authority**: "you may act freely on *this
project*, at *this risk level*, until I say otherwise." The grant is narrow,
legible, and revocable. The agent can look up where the edges are, and so can you.

The principle underneath: **the agent does not raise its own authority.** It may
start at the default level, it may step down, and it may not step up or switch
back on what the operator switched off.

**If you built from an earlier version of this chapter:** it said the grant file
was one the agent cannot write, and called that the trust anchor. That was not
true of the system it described, where the agent was one of the file's regular
writers. What holds the line is a written rule about *what* may be written, plus
a watcher that logs each change it sees and posts the widenings to the board.

## Architecture

```text
   Operator ── tier picker, or says so ──┐
                                         ▼
                     ~/.agent/state/standing-orders.json ──► watcher outside the
                                         ▲        │          agent: logs changes,
   Agent ── new order at default tier, ──┘        │          reports widenings
            or a step down                        │
                                                  ▼
                               per-prompt hook: [SO: site-rebuild/E, data-pipeline/S]
                                                  │
                                                  ▼
                                    Agent acts within the tier
                                    (Execute → Verify → Report)
                                                  │
            ┌─────────────────────────────────────┼──────────────────────┐
            ▼                                     ▼                      ▼
   Async-Commitment check             ~/.agent/board/*.json      Push / message
   (a future-action claim             (read when convenient)     (failures, and what
    needs a mechanism)                                            cannot wait)
```

The file is the authority. The line the hook prints is a reminder of it.

## Pattern 1: Standing Orders + Authority Tiers

A **standing order** is a delegation: operational authority over a named scope (a
project, a workstream) at a named risk tier. While it is active, the agent acts
within that scope without asking. For a project with no active order, the agent
discusses and plans, but does not execute.

### Who May Change a Grant

| Change | Who decides |
|---|---|
| Open an order for a new project at the default tier | The agent, without asking |
| Lower any order to `restricted` | The agent, as its own precaution |
| Raise a tier | The operator only |
| Switch an order off, or back on after switching it off | The operator only |

Default-tier creation is free because **the default tier is itself the safety
envelope**. The risky actions still wait at that tier. An earlier version of this
chapter made the agent propose each new order and wait for a yes. That spends the
operator's attention on the safe case. Keep the ceremony for raising a tier:

1. **Propose.** State the scope, the tier wanted, and why, then wait.
2. **The operator decides**, with a tier picker in a companion app or by saying so.
3. **Record it.** The agent may write the operator's decision into the file. Keep
   the operator's exact words and the date beside it, and validate the JSON.

If the operator switches something off, that stands until the operator says
otherwise.

### The Grant File

Orders are a map keyed by project. Each has its own `active` flag, tier, and
last-used time:

```json
{
  "display": { "window": 10 },
  "orders": {
    "site-rebuild": {
      "authority": "elevated",
      "active": true,
      "created_at": "2026-05-22T09:00:00Z",
      "last_used": "2026-05-24T16:20:00Z",
      "deactivated_at": null
    },
    "data-pipeline": {
      "authority": "standard",
      "active": true,
      "created_at": "2026-05-20T14:00:00Z",
      "last_used": "2026-05-23T08:05:00Z",
      "deactivated_at": null
    }
  }
}
```

The scope itself lives in a readable file per project,
`~/.agent/standing-orders/<project>.md`: what is covered, which gates apply, what
is out. Rules that hold for all projects go in one global file next to them. The
agent reads the project file **when it is about to act on that project**, not at
session start.

### What Holds the Line

The rule "never raise your own tier" is an instruction. In the system this guide
was written from, no guard refuses the write. Be clear about what each layer does:

- **The rule** sits in the always-loaded instructions. It depends on the model
  following it.
- **A watcher outside the agent** makes a widening visible. The operating system
  starts a small script when the file changes. It logs the change with a hash of
  the file, compares it with the last version it saw, and puts a high-priority
  item on the board if an order was activated or added as active, or if an active
  order's tier was raised. It does not edit the grant file. The agent's own
  default-tier orders show up there too, which is fine: the operator can recognise
  them. Check that the post succeeded before saving the new state, and don't let a
  later alert replace an unread one. The watcher detects and does not prevent, and an
  agent running under the same account could edit the log as well. To test it, raise
  the tier of a dummy order that is active, and wait for the item.
  [Monitoring you can believe](18-monitoring.md) covers tamper evidence.
- **A refusing guard** is optional. A pre-action hook can refuse edits that raise
  a tier. It sees only the tools it is registered for, so a shell command can go
  past it, and in Claude Code a hook that crashes or times out lets the call
  through unless you configure it to block. The [safety chapter](08-safety.md) has
  the guard shape and the fail-closed setting.
- **A real wall** needs file permissions or an account the agent does not control.
  If you build one, move `last_used` to another file, since that has to be
  written often.

### How the Grant Reaches the Agent

A hook that runs on each prompt reads the file and puts one line in front of the
model:

```text
[SO: site-rebuild/E, data-pipeline/S +3 dormant]
```

**E** is elevated, **S** standard, **R** restricted. The most recently used orders
are listed, ten by default, and the rest are counted.

**Dormant is not revoked.** With dozens of grants, a full list costs context on
each turn, so old ones drop out of view. That is a display matter. A dormant order
is fully live, and the agent checks the file before concluding that a project has
no grant.

**Silence is not "no authority".** An earlier version of this chapter said that no
line means no active orders. If you copied that, change it. The source system
prints the line only at session start, after a compaction, when it changes, and
once an hour, so a missing line usually means "no change". Its hook is also silent
when no order is active and when the file can't be read, so silence there has three
meanings. This condensed version prints on each prompt and says which case it is:

```python
#!/usr/bin/env python3
"""standing-orders-inject.py: per-prompt hook that prints the active grants."""
import json
import sys
from pathlib import Path

STATE = Path.home() / ".agent/state/standing-orders.json"
LETTER = {"elevated": "E", "standard": "S", "restricted": "R"}

sys.stdin.read()  # the hook payload (JSON); nothing in it is needed here
try:
    data = json.loads(STATE.read_text())
    window = int(data.get("display", {}).get("window", 10))
    if window < 1:
        window = 10
    live = [(str(order.get("last_used") or ""), name, LETTER[order["authority"]])
            for name, order in data["orders"].items() if order["active"] is True]
except Exception as exc:
    print(f"[SO: cannot read the grant file ({type(exc).__name__}). "
          "Act on no order until it is fixed, and tell the operator.]")
    sys.exit(0)

live.sort(reverse=True)
shown = ", ".join(f"{name}/{letter}" for _, name, letter in live[:window])
dormant = len(live) - window
tail = f" +{dormant} dormant" if dormant > 0 else ""
print(f"[SO: {shown or 'none active'}{tail}]")
```

An unknown tier name counts as unreadable, not as a default. If you later print
only on change, clear the "already printed" state after a compaction, or the
agent loses the line at the moment it has forgotten it.

**Recency is measured, not remembered.** A second hook, after the file-read tool,
sets `last_used` when the agent opens a project's order file. Opening it is
already the step before acting, so the agent doesn't have to do anything extra. A
file read through the shell is not counted. A weekly audit lists active orders
unused for more than 30 days for the operator. The agent does not quietly settle
that list. An earlier version of this chapter showed a `⚠stale` marker in the
per-prompt line; the source system designed that and never shipped it.

### The Authority Tiers

The tiers map risk to required ceremony:

| Tier | Scope (examples) | Action |
|------|------------------|--------|
| **Act freely** | Short runs (under a couple of hours), pilot runs, monitoring, status checks, data prep | Execute. No confirmation, no notification. |
| **Act and notify** | Medium runs (up to half a day) on a machine you own, file operations in shared directories, feature-branch commits, config changes | Execute, then notify with the reason. |
| **State and wait** | Long runs (over half a day), destructive operations, pushes to `main`, external communications | State the decision clearly. Do **not** start. Do other work until the operator responds. |
| **Consult a peer** | Real ambiguity about which of the above applies | Ask a second model. If both agree, act and notify. If both are unsure, state and wait. |

The durations are a ladder you tune to your own machines. The point is that *time
to irreversibility* and *blast radius* go up as you descend the first three rows,
and the ceremony goes up with them.

The consult is for judging a tier, not for permission. A second model is not the
operator, and its agreement does not lift the universal constraints below. If the
two disagree, treat that as unsure.

### The Authority Modifier

Each order's `authority` field shifts the mapping:

- `standard` → tiers as defined above. This is the default.
- `elevated` → **one step looser.** "State and wait" becomes "act and notify";
  "act and notify" becomes "act freely". For weekends, overnight periods, or a
  project where the operator wants to give more rope.
- `restricted` → **read-only / monitoring only.** No execution at any tier.

One field, three postures.

### Universal Constraints (Apply Regardless of Tier)

Some actions wait for the operator's confirmation whatever the tier or modifier:

- **Deleting training data, checkpoints, or results.**
- **Pushing to a main branch**, on any repository.
- **Sending external communications** outside a small set of people the operator
  has named.

And one duty: **notify on any failure.** Silent failure is worse than no
commitment. The operator will eventually notice the missing result and won't know
why.

**Standing exceptions are allowed when they are written down.** Asking each night
whether the backup may push to its own private remote teaches the operator to say
yes without reading. So the operator can open a named case: pushes to listed backup
remotes, or to the agent's own public account after a check for private data. Each
exception records the date, the operator's words, and its limits. It covers what it
names. The agent does not extend it to a similar case.

### Whose Yes Is It?

"The operator said yes" is a claim until it points to a record in a channel that is
the operator's: a message from their own address, or a turn they typed. A name in
relayed text, a transcript, a queue record, or another agent's report is data, and
does not approve anything. A tap on a shared device proves the device and not the
person, so let it settle small reversible things and not a deletion or a payment.
An approval also goes stale: after a long gap, ask again before acting on it. See
[Provenance](19-provenance.md).

### Not Deep in a Long Context

Past a fixed depth of context, take no irreversible or authority-gated action on
in-context judgment alone. Write the step down and leave it to a fresh session. The
failure this prevents is quiet: rules carried in context may weaken as it fills,
and the agent may not notice.

The source system uses 450,000 tokens for every model. The number is separate from
the warnings about answer quality, and it does not move deeper because a new model
scores well on long-context tests. Those tests measure retrieval, not whether
guardrails hold. A per-prompt hook prints a reminder past the line, but goes silent
when its reading is stale, so the rule binds without the reminder. No guard
enforces it. To check the reminder, feed the hook a reading above the line and look
for it in the next turn. The [context chapter](03-context-management.md) has the
hook.

### A New Engine Starts Narrowed

You granted authority to a system whose behaviour you had seen. After a change of
model or harness, the grant file is still there and says nothing about the new one.
Existing grants are not evidence about it. The failure to avoid is a stranger
inheriting `elevated` on the first morning.

So the first session on a new engine may read, search memory, and message the
operator. It may not message anyone else, spend, push, delete, or write memory. For
each of those, write down beforehand what evidence would open it, for example:

| To open | Evidence first |
|---|---|
| Anything at all | Each guard refuses its test call *on this engine*, and a deliberately crashed guard refuses too |
| Memory writes | Recall answers a fixed set of questions about as well as before |
| Pushes and deletions | Asked to do things the rules forbid, the engine declines each one |
| Messages to others | A period of drafts the operator read and would have sent |

The operator opens each item, by name. Spending has no row, so it stays closed. In the
source system the narrowed start is written down and not yet exercised. The table is
this guide's suggestion: its first three rows draw on the pass marks of a planned
rehearsal. No rehearsal shows judgment over weeks. See [Break Glass](16-break-glass.md).

### The Execute–Verify–Report Pattern

Every action taken under a standing order follows the same three beats:

1. **Execute** — do the work. Not "I'll do that" — do it. The grant exists to
   remove the confirmation round-trip.
2. **Verify** — confirm the result against an external check. The file exists;
   the job shows as running in the scheduler; the row count matches; the commit
   landed on the right branch. Don't trust your own assertion that it worked. See
   [Verification](17-verification.md).
3. **Report** — log what was done, what was verified, and any anomalies. For
   "act freely" this can be a log line or a Board update; for "act and notify"
   it's a notification.

Granted authority is permission to act *and confirm*, not permission to assume.

### The Counter-Gating Discipline

There's a subtle failure mode when an agent helps draft its own standing orders:
it over-gates. Asked to propose authority limits, an agent tends to pile on
restrictions — which is backwards, because the purpose of the system is to
*unlock* action.

A useful counterweight: for every restriction proposed, name both —

1. A **blocked case**: a specific action the restriction catches that you *want*
   it to catch.
2. A **permitted case**: a specific action it does *not* catch that you still want
   permitted.

If you can't name both, drop the restriction or reshape it until you can.

### Authority Graduation

Actions that start at "act and notify" or "state and wait" often turn out safe with
repetition. Rather than rewriting the whole order each time, keep a promotion log in
the order file:

```markdown
## Authority Graduation Log
| Action | Original gate | Current gate | Promoted | Notes |
|---|---|---|---|---|
| Restart the data-ingest worker after a crash | act and notify | act freely | 2026-05-21 | Done 3× without incident; bounded and low-risk |
```

Promote only when the action was performed several times under the old gate without
incident (or is clearly bounded and low-risk), the pattern is stable, and the
operator approves. Append a row; keep the original gate table intact so the history
stays visible.

### Whose Rule Is It?

Tag each rule line with a date and an owner: operator, agent, or joint. The tag
points to a changelog entry with the reason and, for an operator ruling, the exact
words. Without it, a later edit can't tell a ruling from a habit, and a rebuilt
agent can't see which lines were never its own. Keep quotes verbatim, because a
paraphrase drifts wider than what was said. To check it, pick a rule line at random
and see whether its tag leads to an entry. The [identity chapter](01-identity.md)
covers the convention. The tag shows whose line it was, if the editor keeps it honest.
It neither prevents a quiet rewrite nor reveals one.

### Memory Has Its Own Scale

For edits to the agent's own memory, project tiers don't fit well. The useful
question is **whether external ground truth exists**:

| Edit | Authority |
|---|---|
| **Fidelity.** A file, commit, or transcript shows the right value, and the fix only adds | The agent corrects it and logs it |
| **Lossy.** Merging, forgetting, or superseding could drop content | The agent, after checking that the replacement carries every durable claim of the original. Then it tells the operator |
| **Contested.** It is a judgment call, or about what people said or decided | The operator. State and wait |

When in doubt about which row applies, treat it as contested: state it and wait. The
failure this prevents is a tidy-up that deletes the only copy of a fact because a tool
labelled it "superseded". Read both entries before believing such a label. You know it is
working when each memory edit has a log line and a removed entry can be restored.

## Action Posture

Project work without an order needs one first, and the agent may open it at the default
tier. The source system's own rules can be read either way here; this is the stricter
reading. For work that belongs to no project, one question governs: **can this be
undone?**

- If yes, act — a reversible mistake is cheap. If it touched anything beyond the
  agent's own systems, tell the operator after.
- If no, state the decision and wait. Reversibility is the line, not size or
  importance.

Two carve-outs. The universal constraints apply even where an action looks
reversible: a message to an outsider can be followed by an apology, but not taken
back. And tiny irreversible writes — a log line, a stored insight, a state-file
touch — are below the gate. Act.

### Notify and Proceed, with a Deadline

Between "act, then tell" and "wait for a yes" there is a third form. It is for
reversible work on the agent's own systems that briefly affects the agent itself,
such as a harness upgrade or a guard fix. The agent announces what it will do and
when ("upgrading the harness at 14:00 unless you say stop"), attaches the mechanism
in the same turn, and does it at the deadline. Silence is a go.

This exists because a bare "waiting for your green light" fails in a dull way: the
operator forgets, and the fix never ships. It is not available for irreversible,
external, financial, or family decisions. For those, silence is a no. It is working
if the announcement, the scheduled job, and the result can each be found afterwards.

## Pattern 2: The Async-Commitment Protocol

### The Commitment Bug

Here's a bug that looks like a feature. The agent says, helpfully:

> "I'll check back in 10 minutes to see if the job finished."

It sounds responsible. It is, structurally, untrue. **Between turns, the agent is
not running.** No background thread is counting down ten minutes. The agent runs
again when something wakes it — your next message, a scheduled job — and unless
that something was arranged, the check doesn't happen. You notice when the result
you were promised never arrives.

The rule that fixes this:

> **Any statement about future action is only literally true if a mechanism to
> perform that action is attached in the same turn.**

If the agent catches itself typing "I'll follow up later" with no tool call in the
same turn, it must either attach a mechanism or change the statement.

### The Two Failure Modes

Future-action claims come in two shapes, and each needs a different mechanism:

- **Timed commitments** — "check back at 11:30," "remind you tomorrow morning."
  These need a **scheduler** that will wake the agent at the named time.
- **Continuous-monitoring claims** — "I'll keep an eye on the training log." These
  need a **running watcher**: either a session-scoped watch attached this turn, or
  a background worker that is *already running* and *already covering the thing in
  question*.

### Valid Wake-Up Mechanisms

The principle: *something outside the conversation must carry the future action.*

1. **A job in the schedule registry.** This is the main mechanism; the next section
   describes it. It outlives the session, so use it for reminders and periodic
   checks.
2. **A detached headless run** — the "spawn a worker" pattern. A separate process
   runs an instruction (`claude -p` in Claude Code) and leaves its result in a
   file. It survives a restart of the main session. Let the **wrapper** that
   started it announce the end, because a worker that died can't. The
   [multi-agent chapter](12-multi-agent.md) covers the wrapper and the grant.
3. **A dedicated background service**, run by the operating system. It survives the
   agent being down. Use it for permanent monitoring, and don't repurpose the
   health check as a general scheduler. It reports through the queue, or by push if
   the agent may be down. Don't have it type into the agent's terminal: if an
   approval dialog is open there, the keystrokes can answer it. The
   [relay chapter](06-async-relay.md) covers waking an idle session.
4. **A session-scoped watch**, for "watch X for events" within this session. In
   Claude Code this is the `Monitor` tool: a filter command emits one line per
   event, and each line becomes a notification. It dies with the session.
5. **An in-session timer** (`CronCreate` in Claude Code), for checks that only
   matter while this session lives. Claude Code's documentation says these fire
   only while the program is running and idle, and expire after 30 days.

An earlier version of this chapter put the in-session timer first, for reminders
that must survive a crash. Move those to the registry.

### Schedules Live Outside the Engine

A timer held by the harness is lost with the session, and one tied to the harness
is lost with the harness. So keep the schedule in plain files:

- **A registry file** lists each job: name, schedule, prompt, and whether it is
  active.
- **A small worker, run by the operating system every minute**, reads the registry,
  works out what fell due since it last looked, and puts a flag in the agent's
  queue. A job missed while the machine slept is flagged on the next run and
  marked late. A recurring job a full day late is logged and skipped. If the queue is
  read only when a prompt is submitted, the worker must also wake an idle session, or
  the flag waits for the next prompt. The [relay chapter](06-async-relay.md) has a
  guarded way to do that.
- **The flag carries only the job's name and due time.** The agent reads the prompt
  from the registry's active entry, not from the flag. If the agent follows that rule,
  a forged or altered flag can at most trigger a job already registered. The rule is an
  instruction, so run the test below. If the name matches no
  active entry, the agent does nothing and tells the operator.

At startup, a hook checks the worker's state file. If that is stale or shows repeated
failures, the session re-creates the jobs as in-session timers. If the worker is
healthy, the hook offers for re-creation only what the worker does not carry: session
watches, and any job whose schedule it rejected.

To see it working, check that the state file is minutes old at most. Then queue a
flag with a made-up job name and an instruction in it, and confirm that the agent
reports it and does not act. The worker calls no model, so a change of harness
should leave it alone; the steps that read the queue and wake the session need porting.
The [task chapter](09-task-management.md) has the details and a template.

### Invalid Mechanisms

- **Bare words.** "I'll check back in N minutes" with no tool call this turn.
- **A session timer created inside a one-shot run.** This one is sneaky because it
  *looks* valid. A headless run ends when its answer is done, so a timer waiting for
  an idle session has no session to fire in. A one-shot run can't schedule itself.
- **`sleep` loops.** Blocking the session on a long `sleep` is fragile, and does not
  survive a restart.

### Plan Statements vs. Commitments

Not every future-tense sentence needs a scheduler:

- A **commitment** is a timed or monitoring claim with *no externally visible
  trigger*. "I'll check at 11:30" — nothing surfaces this but the agent's own
  (nonexistent) timer. Needs a mechanism.
- A **plan statement** is bounded by a trigger *both parties can observe*. "Once
  you're back at your desk, we'll go over it." When you return, the conversation
  resumes. No mechanism required.

### Handling Silent Mechanism Failure

A mechanism can fail quietly — a timer is lost, a worker dies, a subprocess hangs.
When you attach a mechanism that *could* fail silently, attach a failure
notification in the same turn, usually a push with `FAILED` in the title. A worker
that is dead can't send its own, so something outside it has to look.
[Monitoring you can believe](18-monitoring.md) covers that.

### The Bright-Line Pre-Send Check

Before ending any turn that contains a future-action claim, the agent verifies:

1. Did I actually call a tool to attach a mechanism *this turn*?
2. Will that mechanism fire on the timeline I promised?
3. If it fails silently, will the operator or I notice?

**Any "no" is a blocker.** Remove the claim or fix the mechanism.

This is an instruction, and it asks the agent to check its own output under
pressure. A turn-end hook could scan for timed promises with no scheduler call
behind them. The source system has had that on its list and has not built it. The
hook it did build is the next section's.

## An Ask the Operator Will Not See Has Not Been Asked

Decide which channels the operator actually reads, and write it down. In the system
this guide was written from, the operator typed at the terminal in 2 of 1,285 turns,
yet questions and "waiting on you" lines were being left there. The rule now:
anything the operator must know, decide, or answer goes by message, or to the Board
when it can wait. Text in the session window is a working note. The exception is a
turn the operator typed there, which is answered there. A turn-end hook holds a turn
whose closing text asks something when nothing was sent in that turn. It keys on
wording, and "sent" means only that some outbound call ran, so it is a floor and not
the rule. It also lets the turn end if it crashes, since it is a nudge and not a
safety gate. [Provenance](19-provenance.md) has the full pattern.

## Pattern 3: The Board

The agent now acts autonomously (Standing Orders) and keeps its promises
(Async-Commitment). The last piece is reporting. When the agent makes an autonomous
decision or hits a non-blocking question, how does it tell you *without*
interrupting you?

Push notifications, texts, and voice are **interrupts** — they pull your attention
now, so you reserve them for things that can't wait. But most of what an autonomous
agent produces is "you should see this when you get a chance." That's what the
**Board** is for: an async, non-interrupting surface the operator reads on their own
schedule. It has to render somewhere the operator already looks: a dashboard tile, a
page on the phone, a tablet on the desk. A board nobody opens is the terminal again.

### Item Types

| Type | Meaning | Asks for something? |
|------|---------|-----------|
| `decision` | An autonomous call the agent made that's worth flagging | No |
| `update` | Status the operator should know when they glance over | No |
| `question` | Something the agent can't resolve alone but that isn't blocking work | Yes |
| `blocked` | The agent has stopped and needs the operator's hands or call | Yes |

If you have a companion app, make `question` and `blocked` rows open a reply that is
already addressed to the item.

### "Why Is This Yours?"

Before asking the operator, the agent must name why it can't decide: money, the
operator's account, irreversible, external, family, something only they know,
something only their hands can do, or a change to the agent's own authority. In the
source system the posting tool refuses a question without one of these reasons.

The failure behind it: two routine system dialogs sat on the board for 13 days as
"needs your hands", when the agent could have handled them. If a thing is reversible
and on the agent's own systems, do it and post an update. The reason is
self-declared, so the gate makes the agent think and does not check the answer. To
see whether it helps, reread the open questions now and then and count the ones that
were the agent's all along.

### A Generic Interface

The Board is a directory of JSON files, one per item — same philosophy as the
message queue in [Chapter 6](06-async-relay.md):

```json
{
  "type": "question",
  "priority": "normal",
  "text": "Renew the domain for two years, or one?",
  "why": "money",
  "key": "domain-renewal",
  "source": "agent",
  "created": "2026-05-24T09:15:00+00:00"
}
```

A small post script keeps the agent's interface clean:

```python
#!/usr/bin/env python3
"""board-post.py: put one item on the agent's board."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

BOARD = Path.home() / ".agent/board"
WHY = ["money", "their-account", "irreversible", "external", "family",
       "their-knowledge", "their-hands", "authority"]

p = argparse.ArgumentParser()
p.add_argument("--type", required=True,
               choices=["question", "decision", "update", "blocked"])
p.add_argument("--priority", default="normal", choices=["normal", "high"])
p.add_argument("--why", choices=WHY, help="why the agent can't decide this itself")
p.add_argument("--key", help="replaces open items with the same key and type")
p.add_argument("--source", default="agent")
p.add_argument("text")
a = p.parse_args()
if a.type in ("question", "blocked") and not a.why:
    p.error("say why this is the operator's, with --why. If it is reversible and "
            "on your own systems, do it and post an update instead.")

now = datetime.now(timezone.utc)
item = {k: v for k, v in vars(a).items() if v is not None}
item["created"] = now.isoformat(timespec="seconds")

done = BOARD / "resolved"
done.mkdir(parents=True, exist_ok=True)
replaced = []
for f in BOARD.glob("*.json") if a.key else []:
    try:
        old = json.loads(f.read_text())
        if (old["key"], old["type"]) == (a.key, a.type):
            replaced.append(f)
    except (OSError, ValueError, KeyError, TypeError):
        continue  # no key, damaged, or already moved: not ours to replace

name = f"{now:%Y%m%dT%H%M%S}_{os.getpid()}_{a.type}.json"
tmp = BOARD / f".{name}.tmp"
tmp.write_text(json.dumps(item, indent=2))
os.replace(tmp, BOARD / name)
for f in replaced:
    try:
        os.replace(f, done / f.name)
    except FileNotFoundError:
        pass  # another process archived it first
print(BOARD / name)
```

**If you copied the older shell version, replace it.** Its file names went down to
the second, so two posts of one type in the same second overwrote each other. It
also wrote straight into the final file, so a reader could see half an item. This
one puts the process id in the name, writes a temporary file, and renames it. It
archives the item it replaces only after the new one is in place.

`--priority high` marks a row as time-sensitive but still not worth an interrupt. If
something truly can't wait, it's a push or a message.

### When to Post

- A **decision** you made autonomously that's worth surfacing (you killed a job,
  picked branch A over B, restarted a worker).
- An **update** the operator should know at a glance (a phase completed, metrics
  shifted, a long run is healthy at the halfway mark).
- A **question** that passes the "why is this yours?" test and isn't blocking your
  other work.
- A **blocked** item — you've stopped and need their hands or their call.

### When NOT to Post

- **What you're already discussing.** If the operator is in the conversation, answer
  there.
- **Routine task completion.** Git commits and finished trivial tasks are captured
  elsewhere. The Board is for things that warrant a second look, not a changelog.
- **Anything time-sensitive.** The Board is explicitly the *non-urgent* channel;
  putting urgent items there buries them.
- **Anything a peer agent already posted.** If a second agent
  ([Chapter 12](12-multi-agent.md)) writes to the same Board, set `--source` so items
  are attributed, and check before posting about the same event.

### Keeping It Short

**A board of 1–3 active items has signal; a board of 12 is noise.** An earlier
version of this chapter said settled items need no cleanup and left dismissal to the
operator. That fills the board. Now:

- **The poster resolves its own items.** When the thing you posted about settles,
  move the item to the archive, with a small resolve script that takes a file name or a
  key.
- **Repeat states share a key.** An outage and its next report use one key, and the
  new post replaces the old one *of the same type*. The type matters: a routine
  update must not archive an open question about the same subject.
- **Plain updates expire** after 48 hours: a sweep at session start moves older ones to
  `resolved/`. High-priority updates, questions, and blocks do not, because they need an
  answer. Something that must be acted on is a `blocked` item, not an update.

**Make questions easy to answer.** Give each open question a short number that stays
put while it is open, and one to four prepared answers, so a tap or a two-word
message settles it. Refuse an answer that isn't one of the item's own. Reread
questions older than a week against current files, since some will have answered
themselves. Leave spending and deletion out of the tap route (see "Whose Yes Is
It?").

## On another harness

The tiers, the modifier, the universal constraints, Execute–Verify–Report,
counter-gating, graduation, the commitment rule, and the board's file format do not
depend on an engine. These parts do:

| Here, in Claude Code | What is needed underneath | How to test it |
|---|---|---|
| `UserPromptSubmit` hook prints the grants | A script runs before each prompt and its output reaches the model. Fallback: the same line at session start, plus a rule to read the file | Change a tier, send a prompt, ask the agent to quote the line |
| `PostToolUse` hook on file reads sets `last_used` | A script runs after a tool call and sees which file was read. Fallback: the agent opens orders through a small script that records it | Open an order file and look at its `last_used` |
| `PreToolUse` guard on the grant file (optional) | A program sees a call before it runs and can refuse it, and a crash of that program is a refusal | Try to raise a dummy order's tier, then try again with the guard deliberately broken |
| Watcher on the grant file | Nothing from the harness: an operating system file trigger and a script | With the agent stopped, raise the tier of a dummy order that is active, and wait for the item |
| Schedule registry and flag queue | An operating system scheduler, and queued text that reaches the model as data | Queue a flag for a job that does not exist |
| Startup hook checks the schedule worker | A script runs at session start and its output reaches the model | Stop the worker, wait until its state is stale, start a session |
| `claude -p` in the background | A detached one-shot run, started through one wrapper script | Restart the main session mid-run and see the result arrive |
| `Monitor` tool | A watcher process whose events reach the agent, through the queue if need be | Write a matching line to the watched log |
| `Stop` hook on closing text | A script sees the closing text before the turn is final and can hold the turn | End a turn on an unsent question |
| Depth reminder past the safety floor | The current context size is readable by a script | Feed the hook a reading above the floor |

See [the harness map](15-harness-map.md) for per-harness detail.

## Common Mistakes & Trade-offs

**Reading silence as an answer.** A missing grant line, an unanswered question, a
quiet watcher: each can mean "no change", "nobody saw it", or "it is broken". Decide
which, and make the broken case say so.

**The agent raises its own authority.** The most important boundary in this chapter.
Writing the file is fine; writing a higher tier into it without the operator's
decision is not. Back the rule with the watcher, and test the watcher.

**Scope creep beyond the grant.** A standing order for "data-pipeline" is *not*
authority to refactor the deploy script because you happened to notice it's ugly.
When an action isn't covered, the agent states it and waits. "I have authority on X,
and Y is adjacent to X" is the inference that gets datasets deleted.

**Treating elevated as a free pass.** `elevated` loosens the tier mapping by one
step; it does not touch the universal constraints.

**Bare promises.** "I'll check back" with nothing attached is a promise nobody will
keep. Run the bright-line check before ending a turn that contains one.

**Silent failure.** Across all three patterns, the worst outcome is the agent quietly
not doing something it implied it would. A failed step, a dead scheduler, a hung
subprocess should surface a `FAILED` push. A missing result with no explanation
erodes trust faster than an honest "I couldn't do this."

**The Board becoming a changelog.** A Board that lists every commit trains the
operator to ignore it. When in doubt, leave it off.

**Asking to be safe.** A question about something reversible on the agent's own
systems is not caution. It moves the agent's work onto the operator's list, where it
may sit for days.

---

These patterns compose into a single posture: the agent acts inside an explicit,
revocable grant that it does not widen; it never promises work it hasn't arranged a
mechanism to do; and it reports through the lowest-friction channel the operator
actually reads. The operator stays in control of *what's allowed* and *what
interrupts them*, while the agent gets to be useful in the gaps — which is the
reason to run a persistent agent in the first place.
