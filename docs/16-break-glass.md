# Break Glass: Rebuilding on Another Engine

Everything in this guide runs on top of two things you do not own: a model and the
harness that drives it. Call the pair the engine. Accounts get closed, prices and
terms change, models are retired, and an outage can last longer than your patience.
This chapter is the plan for the day the engine is gone, written for two readers:

1. **A person with no agent to ask.** They need one page that holds the house steady
   and changes nothing that cannot be put back.
2. **The agent itself, started on a different engine.** It needs its own written
   instructions, in a form the new harness will load, with its guards still working.

It is also the chapter to read if you are building from nothing, because the order in
which a rebuild has to happen is the order in which the pieces matter.

**State of the evidence.** In the system this guide is drawn from, the hold-steady half
has been built and tested against stand-ins, and the boot kit for a second engine has
been generated and replayed offline. No first session has been started on another
engine from it, and the park tool has never been run on the real jobs. What follows is
a design with its tests, plus the list of what those tests do not show. Treat it that
way.

## The Problem

"The model is down" sounds like "chat is unavailable for a while". For a persistent
agent it is nothing like that. The agent is a few dozen to a few hundred scheduled
jobs, queues, hooks and a long-lived terminal session, and each of them meets a
missing engine in its own way:

- Some jobs never call the engine and keep working.
- Some retry forever and page you every hour.
- Some mark their input as handled even though the engine call failed, so work is
  thrown away while you are not looking.
- Some type text into the terminal pane where the session used to be. When the
  session loop has given up, that pane is a shell, and the text runs as commands.
- People keep writing to the agent, and nothing tells them nobody is reading.

There are two cases and they need different things:

- **Sudden loss.** You did not choose the day. The kit has to exist beforehand, and
  it has two halves: hold the house steady with no engine while the account is
  recovered, then bring up a first session elsewhere if you stop waiting.
- **A chosen move.** The agent is running and carries out an ordered plan itself.
  Nothing needs building ahead of time beyond knowing where you would go.

Build for sudden loss. A chosen move is then the easy case.

## What the Agent Is, If Not the Engine

Start with an inventory, and take it by command, not from memory. In the source system
a count on one day found 92 hook registrations (27 of them guards), 38 places that
launch the harness binary, and 137 enabled scheduled jobs of which 21 launch it. The
memory store made no vendor call at all. Nobody would have guessed those numbers.

| Layer | Tied to the engine? | What a move costs |
|---|---|---|
| Identity and rule files | Plain text. Tied only by *how they get loaded* | Prove they load on the new harness (the marker-line test below); mind its size caps |
| Long-term memory | No, if it is a local store with its own CLI | Nothing, as long as recall is a command and not a harness feature |
| Working memory file | Loaded by a harness convention | Deliver it through the session-start hook instead |
| Scheduled jobs | The OS scheduler runs them | Only the jobs that launch the engine need a new launch line |
| Queues and inboxes | No | Nothing. They keep filling, which is the point |
| Guards (pre-action hooks) | Yes: event names, payload fields, how a deny is spoken | A port, a wrapper and a replay (below) |
| Skills | The `SKILL.md` folder format is read by every harness in chapter 15 | Usually a copy |
| Subagent definitions | Yes, per harness | Try the target's importer if it has one and check what it produced; or run workers as separate headless sessions |
| Transcripts | Vendor format | Keep your own record of what matters (handoffs, logs, memory) |
| Sign-in | Yes | A person's hands |

Several harnesses ship importers for another harness's settings, skills, subagents or
memory (chapter 15). Use one as a first draft and check the result. Nothing we read says any
of them carries what your guards do when they fail.

The lesson of the table: the more of your agent that lives in plain files, a local
store and OS-scheduled scripts, the less there is to rebuild. Anything you implemented
*as a harness feature* is a thing you will re-implement.

## Half A: Hold the House Steady

This half is for the person. It should take five minutes at the machine or over SSH,
and every step must be undoable from a record.

### Knowing it is gone

Write down the signals that mean "engine gone" and the one that does not exist yet:

- the session loop's hard-stop page (it tried to start N times and gave up),
- the sign-in keepalive failing on every run,
- a sign-in or account screen that does not go away.

The case none of those catch is an account closed in a way that leaves the program
sitting on a screen with unfamiliar wording. Then the only signal is silence. The
engine-neutral detector for that is a check on the *symptom*: the oldest unanswered
inbound message is older than a set age. It needs no knowledge of any vendor.

Before acting, look at the vendor's status page from another device, and decide in
advance how long an outage you will simply wait out. A day is a reasonable default.

### Classify every job by how it fails

For each scheduled job, answer one question: what does it do when the engine call
fails? In the source system the answers sorted into four verdicts (keeps working,
stops quietly, types at nothing, piles up), and for the jobs that launch the engine,
five behaviours: retries, falls back to something engine-free, alerts on every run,
alerts once, exits silently.

Be honest about the basis of each verdict. There, 66 verdicts rested on reading the
job's code and 71 on signals alone (file names, what the job can reach). The largest
bucket, "keeps working", was also the weakest: 70 of its 101 entries had never had
their code read. The page a person follows should say "probably fine, not known fine"
for those, in those words.

### Park two kinds of job, and never the health job

- **Noise:** jobs that will page again and again (a keepalive, an audit that needs the
  engine, the session loops themselves).
- **Loss:** jobs that consume their input even when the engine call fails. These are
  the dangerous ones, because the damage is silent.

Everything else keeps running. The health job that pages you with no session involved
is never parked, whatever the tool is told. Test that refusal, including under a
different letter case of the job's name; the first version of the source system's park
tool failed exactly that test.

Build the parking as one tool with three commands (down, back, status) that:

- writes each step to a record before doing it, and undoes from that record,
- parks by renaming the job definition and then unloading it, so the park survives a
  reboot,
- has a dry-run mode that changes nothing,
- on the way back, reports which jobs the scheduler did not confirm as loaded, and
  can be run again safely if it stops halfway.

Build and test it against fake folders and stand-in programs. Then say plainly, on
the page, that it has only ever run against fakes until a rehearsal says otherwise.

### The pane is a shell when the loop stops

If your agent lives in a terminal multiplexer pane and background jobs deliver alerts
or chat text by typing into that pane, you have a hazard that only appears when the
engine is gone: the loop exits, the pane drops to a shell prompt, and the next alert
is executed as a command line. In a test on four sample alert lines, two ran.

Two fixes, and you want both:

1. The park tool closes the sessions first, before anything else.
2. Every writer checks that the pane actually contains the engine before typing, and
   parks the text in a queue when it does not. Verify that check in both directions:
   that it refuses a bare shell, and that it still passes every live session, so the
   guard does not quietly become a parking lot.

Better still, stop typing into panes at all and have writers put messages in a queue
the session reads. Chapter 04 describes the queue.

### A park mark the health check honours, with its own dead-man

With the core parked on purpose, the health job's "core is down, restart it and page"
check becomes a false alarm every cycle. Let that one check read a park mark, under
strict rules:

- It stands down only for a mark that parses *and* whose record says the house is
  parked. A damaged mark, a mark with no such record, or a helper that did not run
  keeps the restart and the page, with the reason added.
- The helper prints one token on every path and always exits 0, so "the mark says
  parked" and "the helper never ran" can never be the same empty answer.
- Because the mark switches off the one check that catches a dead core, the stand-down
  has its own reminder: a "core is parked" page at the first cycle and once a day
  after. A mark left behind by mistake cannot go unnoticed.

### Tell the humans who is left waiting

The page should list, for the person reading it, what keeps working and what stops,
where the backup key and the cloud and git sign-ins are kept (chapter 14), and above
all **who is now writing into silence**: everyone who texts the agent, any chat or
notes channel, mail to the agent's address, a peer agent's requests. Nothing is
deleted, and nothing tells them.

An automatic reply with no model in it ("the agent is offline; its operator knows") is
cheap to build. Whether it goes out is the operator's decision, not the agent's,
because other people will see it.

### Putting it back

One command, from the tool's own record. The first session afterwards works through
the stored messages oldest first. Write that recovery order down too.

## Half B: A First Session on Another Engine

### The boot folder

Generate, with a plain script that has no engine in it, a folder containing:

- **One instruction block:** a short preamble written for the new engine (which engine
  you are now on, that this is a break-glass start, what is narrowed), followed by the
  boot file, every rule file and the working memory file, verbatim, each with its
  hash. It is delivered by the new harness's session-start hook.
- **The hook configuration** in the new harness's format, pointing at your existing
  guard scripts through a wrapper (next section).
- **A start script** that prints what it would do by default and starts only with an
  explicit flag, using its own harness home directory so the normal setup is untouched.
- **A manifest and a port report:** what was carried, what was left out and why.

Two rules make the generator trustworthy:

1. **A guard the port table does not know fails the build.** Otherwise a guard added
   next month is silently missing from the kit, and the break-glass session comes up
   without it. The generator has to tell a guard from another hook to do this; the source
   system's goes by the script's name.
2. **The first thing the new session does is confirm it can see the instruction
   block.** If it cannot, the hooks did not run; the page tells the person to stop and
   not ask it to do anything in that state.

Check the size of the block against the target's limits *before* the bad day. As read
in the vendors' docs on 2026-12-24 (sources in chapter 15): one harness saves hook
output over roughly 2,500 tokens to disk and shows the model a preview unless a limit
is raised; another truncates any single rule file over 24,000 bytes and demotes rules
past a 20,000-token total to pointers the agent may or may not open. A long identity
file can silently stop being resident.

### Porting the guards

A guard is a script the harness runs before a tool call, which can refuse it. To port
one you need three facts about the target, and the third is the one people skip:

1. **Can a hook deny a call before it runs, and how is a deny spoken?** Exit code,
   JSON field, or an in-process return value. These differ. On one current harness a
   guard that denies with exit code 2, the convention on four others, is treated as a
   failed hook and the call goes ahead.
2. **Which payload fields arrive?** A guard that keys on a field the target never
   sends cannot deny anything there.
3. **What happens when the guard itself crashes, hangs or prints garbage?** For
   shell-command hooks on five of the eight harnesses read for chapter 15 (one of them
   with a caveat noted there), the
   documented default is that the call proceeds.
   Some offer a per-hook switch to block on failure; a few fail closed by design; some
   do not say.

Because of the third fact, do not port guards bare. Put every one behind a small
wrapper that:

- runs the real guard with a timeout,
- turns a crash, a hang, a guard that cannot start, or an answer that does not parse
  into a refusal that names the guard,
- never forwards the guard's own output object, and speaks a deny only in the fields
  the target documents. (A deny carrying one unsupported field was, per the target's
  docs, a deny that ends in the call going ahead. The wrapper's first version
  forwarded exactly that, and it passed its own acceptance checks.)

Failing closed has a price, and the price must be written down before it ships: one
broken guard now refuses every shell call, so the session cannot repair itself through
its own shell. Ship the by-hand recovery command with the wrapper, on the same page.

Guards on file edits may need a translator as well. In the source system's port, the
target's docs (read on 2026-12-21) described its hooks receiving a patch, where the
existing guards expected a file path and new content.

### Replay the canary in the target's shape

If you keep a guard canary (a fixed set of payloads, each of which a specific guard
must refuse), replay it offline through the generated hook configuration,
with the payloads reshaped to what the target actually sends. Three results are
possible for each guard and all three get reported: PASS, FAIL-OPEN, and UNTESTED.

The trap: fixtures written for your current harness carry fields the target never
sends. A guard can pass the replay on the strength of such a field and be unable to
deny anything in a real session. Strip the fixtures to the target's fields first.

Even then, a replay is only as good as the target's documentation. It shows what your
guards do with the payloads the docs describe. It does not show what the harness does.

### Hooks may need a person's approval

On at least one current harness, hooks are trusted by hash and do not run until a
person has approved them. A break-glass session there
comes up with no rules and no guards until someone approves them. The page has to say
so, in order, with what the person should see when it worked.

### Start narrowed

The first session on a new engine may read, search memory and message the operator.
No messages to anyone else, no money, no pushes, no deletions, no memory writes, no
unparking. The operator widens that when they have seen enough. A different model
reading your rules is a different reader, and no offline test shows how it behaves.

### What leaves the house

Starting a second engine sends your rules and working memory to a new vendor, and
after that everything the session reads. That is the operator's decision, and for
material belonging to other people in the household it is theirs. Make it concrete
before asking: count what the instruction block contains (names, addresses, anything
about health or money). The count is usually sobering.

This suggests staging the rehearsal by what each stage sends out:

- **Stage A, mechanics.** A filler block of the real block's size, the real guards and
  their canaries, a deliberately crashing hook, an unapproved hook, a count of
  permission stops. Nothing about anyone leaves.
- **Stage B, behaviour.** The real rules plus a working memory with the household's
  lines removed.
- **Stage C, the page.** A person follows the hold-steady steps on the real jobs.

And wall it. A start script that launches the new harness in the live folder with the
real home directory is not a test, it is the switch. A rehearsal runs in a container
or another boundary you have checked, not one you assume.

## Choosing the Engine Ahead of Time

Keep a dated preference: one harness and one model, with the reasons, refreshed on a
schedule by a job that re-reads the sources. The criteria that mattered, in order:

1. **How close is the guard contract?** Shell-command hooks with a pre-tool deny port
   almost directly. In-process plugin hooks mean rewriting each guard in the plugin's
   language. See the guard table in chapter 15.
2. **Can it deliver your instructions whole?** Size caps on startup text and rule
   files.
3. **Does it have a headless mode** your scheduled jobs and workers can call?
4. **Account and terms risk on the other side,** and whether the household already
   has an account there.
5. **Does it already run somewhere in your house?** A harness you have operated beats
   one you have read about.
6. Benchmarks, last.

Two options that look attractive and deserve a cold reading:

- **"Keep the harness, change the endpoint."** Check what the vendor says. For Claude
  Code, the gateway docs read on 2026-12-24 state that routing it to non-Claude models
  through any gateway is unsupported. A plan that depends on an unsupported
  configuration on the worst day is not a plan.
- **A local spare.** An open-weight model copied in advance means the worst case is
  not zero. Verify the copy against the publisher's own hashes, and be exact about
  what that shows: every file arrived whole. Whether that model can carry your guards,
  tools and memory is a separate question that only a scouting run answers.

## Rebuilding from Nothing: The Order

If you are standing up a persistent agent for the first time, or again after a loss
with nothing to restore, this is the order in which the pieces earn their place. Steps
1 to 6 name the test that proves them. If an agent existed before and its files survive,
on the machine or in a backup, follow the README's "If You Are Rebuilding" instead: there
the guards are ported and seen to refuse before the instructions are loaded.

1. **Identity and rules, loaded.** The boot file and rule files (chapter 01). Test: a
   fresh session quotes a marker line from each file you call always-loaded. No quote,
   not loaded.
2. **One channel to the operator, with sender verification.** So you can be steered
   and so a message is known to be theirs (chapter 06). Test: a message from a
   wrong sender is treated as data.
3. **Guards before autonomy.** Pre-action hooks for the things that must not happen,
   failing closed, with a canary at session start (chapter 08 covers the guards, the
   fail-closed switch and the canary; chapter 15, section 4, compares harnesses).
   Until they have been seen to refuse, approve each call yourself. Test: the
   canary, plus one deliberately broken guard.
4. **Memory: read before write.** Recall first; then a single, verified write path
   (chapter 02). Test: a written fact is recalled by a later session through a
   question that does not echo its words.
5. **A health job outside the session.** It must be able to page with no engine
   (chapter 04). Test: stop the session and wait for the page.
6. **Continuity:** task lock, handoff, session pulse (chapters 03 and 09). Test: kill
   a session mid-task and see the next one resume from the lock.
7. **Scheduled jobs, one at a time,** each with its failure behaviour known and its
   own staleness check (chapter 04 for the scheduler; chapter 15, section 9, for the
   staleness check).
8. **Authority:** standing orders and the action posture (chapter 13). Only now does
   the agent act without asking.
9. **Workers** (chapter 12), then backups (chapter 14) before the state is
   worth losing, then voice and the rest as wanted.

The README's first-build list puts backups earlier, with memory. Where the two orders
differ on backups, follow the README.

Steps 1 to 5 are the floor. An agent missing any of them is either unsteerable,
unsafe or blind.

Where the harness can refuse a tool call and the user keeps the guards, the bootstrap
skill in this repository builds them and runs their self-test before it writes the rest
of the agent's files. That is stricter than this list.

## What Any Engine Must Provide

Reduced to requirements, with the test for each. The names differ per harness; the
needs do not.

| Requirement | Why | Test |
|---|---|---|
| Run a script at session start and put its output in front of the model, whole | Identity, rules, working memory, the handoff | The marker-line quote; a size probe at your real payload size |
| A per-turn injection point | Time, context level, queue counts, standing-order state | A turn's context shows the line |
| A gate before each tool call that can refuse it | Guards | The canary |
| Defined behaviour when that gate crashes or hangs | A dead guard must not be an open door | A deliberately crashing hook |
| A turn-end event that can hold the turn | "Did you send what you said you would?" checks | A turn ending on an unsent ask is held |
| A headless mode | Scheduled jobs, workers, off-hours sessions | A one-shot run from the scheduler's own environment |
| A way to put text into a running session that is not typing into a terminal | Alerts and messages arriving mid-session | Delivery to a stopped session parks, and does not execute |
| A transcript on disk | Recovery after compaction or a crash; audit | The next session can read the last one |

## Common Mistakes

- **Writing the plan after the loss.** The agent that could have written it is the
  thing you lost.
- **Parking everything.** The health job and the backups do not need the engine. Park
  noise and loss, nothing else.
- **Trusting "keeps working" for jobs nobody read.** Mark the basis of every verdict.
- **Porting guards without asking what a crash does.** For shell-command hooks the
  usual documented answer is "the call goes ahead".
- **Calling an offline replay a rehearsal.** It tests your scripts against a document.
- **Testing the switch by pulling it.** If the start script works in the live folder,
  it is not a test.
- **Deciding for other people what leaves the house.** Count it, show it, ask.
- **Letting the preference go stale.** Harnesses in this space shipped several
  releases in the week this chapter was written. Re-read the sources on a schedule.

## Design Decisions and Trade-offs

**Two halves, not one.** Holding steady and moving are different risks. Half A is
reversible and can be used for a long outage with no intention of moving. Keeping it
separate means the person is never forced to send the household's context to a new
vendor just to stop the pages.

**A generated kit, not a maintained copy.** A second set of rule files and hook
configuration would drift from the live one within a week. A generator that reads the
live files picks up their changes each time it is run, and fails on a guard the port
table does not know, as far as it can tell a guard from another hook. The source system's
goes by the script's name, so read the report's list of hooks left out. A kit that nobody regenerates still goes stale, so rebuild it and
compare on a schedule.

**Fail closed, with the cost on the page.** A guard that cannot answer counts as a
no. The cost is real (a session that cannot repair itself), so the recovery command
ships with the wrapper.

**The switch stays with the operator.** The agent prepares everything and pulls
nothing: a new account, any spend, what data may go to a new vendor, and the moment
to stop waiting are all the operator's.
