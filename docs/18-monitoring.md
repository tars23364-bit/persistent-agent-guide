# Monitoring You Can Believe

The dangerous monitoring failure is not the missing check. It is the check that exists,
runs on schedule, and says something false. A probe that failed to run returns nothing,
and nothing gets read as "fine", or as "down". A filter meant to stop repeat alerts breaks
and swallows a critical one. An alarm lives inside the job it watches, so it cannot report
that the job never started. A guard is registered, crashes on each call, and the harness
lets the call through.

In the system this guide was written from, the first three were found in live monitoring.
The fourth was reproduced on purpose, with a hook whose interpreter was missing. In the
second case the detectors had already been hardened by earlier false alarms. The defect was
one layer further down, where nobody had looked.

This chapter covers checks that run with nobody watching, the guards that refuse tool
calls, and the record that shows when the agent's own files have changed. Two neighbours
matter. [Verification](17-verification.md) is about what the agent may claim. The
[safety chapter](08-safety.md) has the code for a fail-closed wrapper and a guard canary;
this one explains how to engineer guards and what those pieces can and cannot tell you.

## A Check That Cannot Run Is Not a Check That Says No

Two incidents on one day taught this.

First, a network check read its state through a broken interpreter. A system update had left
the machine's stock Python refusing to start until a licence was accepted. The check got a
blank answer, took blank to mean "disconnected", and paged an outage on a healthy network.

The second was worse. A health job existed as the backstop for exactly this kind of
trouble, and it did its first task: it saw that dozens of background jobs had failed. Then
it passed its alerts through a cooldown filter, so as not to repeat itself. The filter ran
on the same broken interpreter. It returned nothing, the job read nothing as "all of these
were sent recently", dropped every alert including the critical ones, and logged that the
cooldown had suppressed them.

In both, a tool failure was dressed as an answer. The rule has two halves:

1. **A detector whose own read failed says "cannot read".** It does not give a verdict.
2. **A gate between a detector and its delivery fails open, and logs that it failed.** A
   cooldown, a duplicate filter or a quiet-hours check is a convenience. A critical alert
   is not.

The second half looks like the opposite of the advice for guards, which should fail closed.
It is the same principle. Each one fails toward the side that somebody will notice: an
extra alert, or a refused call.

**Check it:** point the job at an interpreter that does not exist and give it a critical
alert. The alert should go out, with a log line saying that the filter could not run.

**What it does not cover.** A filter that runs and has a bug exits normally and still drops
the alert. And failing open helps only if the sender works. In the source system the push
script needs an interpreter too. Going by the code, and not by a test, if both of the ones it
tries are dead, the push fails, that failure is logged, and the one route left is a line
typed into the agent's session.

## One Token on Every Path

"Say cannot read" is impossible to follow if the healthy case is silent. One check in the
source system printed a word when something was wrong and nothing when all was well. "Fine"
and "the helper never started" were the same empty string, and no caller could have told
them apart. The contract that fixed it:

- **The probe prints exactly one token on every path,** the healthy one included.
- **It exits 0 on every path.** The exit code answers "did I run?" and the token answers
  "what did I find?". Those are two questions, and they need two channels.
- **The caller lists every token it knows.** Empty output raises an alert that says
  DISARMED. An unknown token raises an alert too, and does not fall through to "fine".

A probe that reads another job's success stamp:

```python
#!/usr/bin/python3
"""backup_age.py: ok | missing | unreadable | ahead | stale:<hours>
No output means this did not run. It does not mean "ok"."""
import json
import time
from pathlib import Path

STAMP = Path.home() / ".agent/state/backup-last-success.json"
MAX_AGE_HOURS = 26      # a daily job, plus two hours


def verdict():
    try:
        last = float(json.loads(STAMP.read_text())["last_success"])
    except FileNotFoundError:
        return "missing"
    except Exception:
        return "unreadable"
    hours = (time.time() - last) / 3600
    if -0.1 <= hours <= MAX_AGE_HOURS:
        return "ok"
    if hours > MAX_AGE_HOURS:
        return f"stale:{int(hours)}"
    return "ahead" if hours < -0.1 else "unreadable"


try:
    print(verdict())
except Exception:
    print("unreadable")
```

Notice that `ok` is a branch the code has to reach, not what is left when nothing else
matched. The caller, with the filter from the previous section failing open:

```bash
#!/bin/bash
# health-check.sh (part): read the probe, then filter repeats
PY=/usr/bin/python3
AGENT="$HOME/your-agent/workers"
LOG="$HOME/.agent/logs/health-check.log"
ALERTS=()
log() { echo "$(/bin/date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

# --- backup check ---
token=$("$PY" "$AGENT/probes/backup_age.py" 2>>"$LOG")
safe=${token:0:40}
safe=${safe//[^A-Za-z0-9:_-]/?}      # alert text may end up in a live terminal
case "$token" in
    ok)         ;;
    "")         ALERTS+=("backup check is DISARMED: the probe printed nothing") ;;
    missing)    ALERTS+=("backup stamp is missing: the job may never have run") ;;
    unreadable) ALERTS+=("backup stamp cannot be read") ;;
    ahead)      ALERTS+=("backup stamp is in the future: check the clock") ;;
    stale:*)    ALERTS+=("last good backup is too old, in hours: ${safe#stale:}") ;;
    *)          ALERTS+=("backup probe gave an unknown answer: $safe") ;;
esac
# --- end backup check ---

if [ "${#ALERTS[@]}" -eq 0 ]; then log "OK"; exit 0; fi
all=$(printf '%s\n' "${ALERTS[@]}")
log "alerts: $all"
due=$(printf '%s\n' "$all" | "$PY" "$AGENT/cooldown.py" 2>>"$LOG")
rc=$?
if [ "$rc" -ne 0 ]; then
    due="$all"
    log "cooldown filter failed (exit $rc): sending everything"
fi
# hand "$due" to your sender here; stamp the cooldown only if it reports success
```

`cooldown.py` is yours to write: read alerts on standard input, print the ones that are
due, exit 0. It must not record an alert as sent. Do that in a second step, after the sender
reports success, or one failed push silences the alert for the whole cooldown. The sender in
[chapter 06](06-async-relay.md) works this way. Key the cooldown on something that does not
change while the fault lasts. The `stale` alert above carries a number of hours, so keyed on
its full text it would count as new each hour.

The job also logs `OK` on a clean pass, for the same reason the probe says it. The samples
in this chapter were written for this guide and run only on scratch folders, with a
stand-in for `cooldown.py` and a file in place of the sender. Try them on a scratch folder
of your own before you rely on them.

**Check it:** replace the probe with a program that prints nothing, then with one that
prints `banana`. You should get two different alerts.

**What it does not cover.** A token is as honest as the probe behind it: a path to a stamp
that some other job keeps fresh still says `ok`. And the contract covers the checks that
were converted. In the source system several older checks in the same health job still print
nothing when all is well, so for those the ambiguity remains.

## Do Not Share a Failure with the Thing You Watch

The backstop in the first section failed because it used the same interpreter as the jobs
it was watching. So:

- **Resolve the interpreter by full path, and test it at the start.** The health job tries
  its preferred one with an empty program, falls back to a second, and if neither runs,
  sets a flag that sends the filters down their fail-open path.
- **Resolve external programs by full path as well.** A scheduler's search path is not your
  shell's.
- **Watch a thing with different tools from the ones it is built on.** One newer reader in
  the source system watches a Python job. It is a plain shell script that uses only programs
  shipped with the operating system.

A breach of the second point went unnoticed for weeks. Two scheduled checks used system
programs whose folder was not on the scheduler's path. Run by hand, both worked. In
production one of them had failed on each scheduled run for about seven weeks, inside an error handler that said
nothing. A second check depended on its answer, so a warning meant for "this job has not run
since the machine started" could not fire in all that time. Hence two more rules:

- **A scheduled probe counts as tested once it has run in its scheduler's environment.**
- **A read whose failure disarms another check says so,** by name, as its own finding.

```bash
# run the check with only what the scheduler gives it (copy PATH from the job file)
/usr/bin/env -i HOME="$HOME" PATH=/usr/bin:/bin \
    /bin/bash "$HOME/your-agent/workers/health-check.sh"
```

**Check it:** run that line for each scheduled check, and read the log for "not found" and
DISARMED.

**What it does not cover.** This imitates the scheduler's variables, not its permissions. On
macOS, access to protected files and devices can depend on which program started the job, so
a test from a terminal can pass on the terminal's own grant. For a check that reads something
protected, trigger a one-off job through the scheduler itself. And some things stay shared
whatever you do: the disk, the clock, the power.

## Put a Dead-Man Outside

An alarm inside a job can report that the job failed. It cannot report that the job never
ran. In the source system a mail job paged when its passes kept failing, and had no way of
saying that the scheduler had stopped starting it.

"Is it loaded?" does not settle the question. In one incident a nightly job was loaded, the
machine was awake, and the scheduler had stopped firing it. In another, a service had a
process id and a clean status for 13 hours while each request to it failed.

So for each job that matters, a **separate reader on a different schedule** looks for the
job's last *success* and complains about its age.

| Decision | What worked |
|---|---|
| What to read | A stamp or log line written on success, not on start |
| How old is too old | One period plus a margin: 26 hours for a daily job, 8 days for a weekly one |
| After a reboot | For a frequent job, measure from the later of the stamp and the boot time, or each morning starts with a false alarm |
| A deliberate skip | The job still writes a line, so "decided not to" differs from "did not run" |
| A deliberate stop | A switch file with its own token, such as `off`. Give it a reminder too: in the source system the parked-session mark has one and the mail switch does not |
| What the reader does | Report. A watchdog that restarts jobs can hide a fault or make it worse. The source system does not hold to this everywhere. Its health job restarts a dead main session, after a second check, and raises a critical alert. At least two other watchers there also restart what they watch, at most once per fault, and send an alert |

That reminder is easy to forget. The source system has a mark that tells the health job "the
session is parked on purpose, do not page about it". Left behind by mistake, it would blind
the one check that notices a dead session. So the stand-down announces itself when it begins
and once a day after that.

**Check it:** stop a harmless job and wait for the complaint. Until it arrives you have a
design and not a dead-man.

**What it does not cover.** Someone has to watch the reader. If the health job itself stops,
its readers go quiet with it, and the source system's notes record that gap for its newest
one. The next step out is a second machine, or an outside service that expects a regular
ping. A success stamp also says only that the job finished. A backup that ran is not yet a
backup you have restored.

## Abstain and Corroborate

Checks that end by waking a person need a third answer besides "up" and "down".

One watcher in the source system checked a second machine over a private network. After a
reboot, the *watcher's* network software had come up stopped. The test for "is my own side
ready?" looked for non-empty output, and the stopped software printed a polite sentence
saying that it was stopped. The watcher announced that the other machine was down. It had
been up for two weeks.

The watcher now asks for its own side's state by name, and it can **abstain**: if its own
side is not running, or the machine has only just booted, it sends no alert and changes no
recorded state. The next pass decides. For network verdicts, add a second vantage point:

- **Look at your own side first.** An internet watchdog sent five pages in one evening while
  the local wireless was dropping. It now notes whether its own router was reachable during
  the outage. If it was not, the fault was local, and that page is not sent.
- **Repeating the same probe is not a second vantage.** It smooths over a blip. A different
  route means a different program, protocol or place.
- **A verdict from one place is worded that way:** "unreachable from here".

**Check it:** switch off the watcher's own network. It should abstain, and not report the
rest of the world as down.

**What it does not cover.** An abstention that lasts is another silence, so count them and
report a long run as DISARMED. Two vantage points behind one internet connection are still
one vantage for anything outside the house.

## Guards Are Software

A guard is a program that sees a tool call before it runs and can refuse it. The safety
chapter shows how to write one. This section treats it like software that other things
depend on.

An audit of the source system found five hooks that had done nothing since the day they were
installed. Nobody had sent an event through them. In Claude Code, a hook reads its event **as
JSON on standard input**. A guard that looks anywhere else finds nothing to object to, exits
normally, and looks exactly like a guard on a quiet day.

### See it fire once

Send a real captured event through the script, not one typed from memory. Look for the
refusal itself, because exit 0 shows nothing. Then, in a scratch session, make a harmless
call that it should refuse and see that the *harness* honoured it.

### Replay it before it ships

One firing shows that a guard can refuse. It does not show what else it refuses. Your past
transcripts hold that answer:

1. Collect the past calls for the tool, and note for each whether it worked at the time.
2. Feed each one to the guard as an event. The guard reads it as text, and nothing is run
   again. Point the guard's own log somewhere else for the run, or the replayed refusals will
   look like real ones.
3. Count four things: calls, refused, **refused although it had worked**, and calls that
   broke the guard.
4. Read each row of the third kind. Class it as wanted or false, and narrow the guard until
   the false ones are gone or are a price you can state.

In one case a guard meant to protect one system folder was replayed over about 117,000 past
calls. Its first version refused 243, and **226 of those had worked**. Nearly all were
documents that merely *mentioned* the folder. After several rounds it refused 177, of which
13 were judged false, and those 13 are written down as its price.

### Attack it as well

A replay contains only what somebody has already typed. A separate reader, told to defeat
that same guard, changed into the folder first and then wrote to a bare file name, which got
past its rules. The replay could not have shown that, and the attack could not have shown
the 226. Do both.

**Edit a copy.** Saving a registered guard's file puts the change into effect at once. Replay
the copy against the original, and look at the calls whose answer changed.

### Decide what a broken guard means

In Claude Code a hook that crashes, times out or cannot start **does not block the call** by
default. The source system tried it on purpose: a hook with a missing interpreter was
registered, and the call went ahead. With `"onFailure": "block"` on the same hook, the call
was refused. That setting exists from version 2.1.295. A guard that must hold needs its own
failure turned into a refusal, by a wrapper, by the setting, or both. The safety chapter has
the code.

That creates a new way to hurt yourself. **A change that makes a check fail closed ships with
two things: a list of the ordinary actions it will now stop, and the way to recover.** With a
broken guard on the shell tool, the agent cannot repair the guard through the shell. The
recovery note has to work for a person with an editor and no agent.

One near miss shows why the list matters. A design said: if the guard breaks, search the raw
event for the word it protects, and refuse on a match. Each event also carries the path of the
transcript, and that path contained the protected word. As written, one bug in that guard
would have refused every shell call. It was caught while building, and the search was narrowed
to the command itself.

### Make each refusal name the fix

The model reads the reason and plans again. "Blocked" invites a guess. "Send the output to a
file, then read the file in a separate call" gets the work done. Where a guard can mistake
text *about* a pattern for the pattern, the reason also says how to write about it.

### Write down what it cannot see

Each guard gets a list of its blind spots, in its file and next to the rule it enforces:

- It matches shapes. A command assembled in a variable, or run by a script, may not match.
- It sees the tools it is registered for. A guard on the shell does not see the file editor.
- It may work from a word list. A check that is not on the list is unguarded.
- It may pass what it cannot parse. At least one live guard refuses on its own internal
  errors and still lets through an event that is not valid JSON.

Without that list, "there is a guard for this" quietly becomes "this cannot happen".

## A Canary at Session Start

A guard that worked last month may be dead today: an interpreter upgrade, a moved file, an
edited settings block. So at session start a self-test runs each registered guard the way the
harness would, from the registered command line, with input whose right answer is known: a
call it must refuse, a call it must allow, and malformed input that must not crash it.

It prints one line, such as `10/10 PASS`, or names the guards that failed. A failure is also
pushed out by a route that needs no session. Two more results belong in it. A guard with no
test input is **UNTESTED**. A test input whose guard is no longer registered is a **failure**,
because that is what an accidental deletion looks like.

The canary does not run on the interpreter that most of the guards use. In a rehearsal with
that interpreter replaced by a missing path, all eight Python guards were reported as letting
calls through, and the two shell guards still passed. It has also caught a real fault in a new
guard: a list where an object was expected crashed it, and its own tests had not covered that.

**Check it:** break a *copy* of a guard, point the canary at a copy of the settings, and see
the line change.

**What a pass does not tell you:**

- That the guard catches variations. It was asked about one call of each kind.
- That the harness will honour the refusal. The canary runs the script and not the harness.
- That the refusal has the right reason. Going by the live canary's code, and not by a test,
  a guard that crashes, and then refuses because the text matched its trigger, would pass the
  "must refuse" test. The sample in the safety chapter reports that case separately.
- Anything about sessions that skip it. The source system runs it for interactive sessions
  only.

A missing line is not a pass either. Whatever prints the startup summary should say so when
the canary gave no answer.

## Keep the Refusals

**Log what the guards refuse:** when, which rule, and enough to recognise the call without
storing secrets. Reading those lines in bulk shows things that no single refusal does. One
guard in the source system had refused the same harmless combination, sending a message and
writing a file in one call, about 200 times in about 170 sessions. Each new session was
learning the rule by hitting it. The rule moved into the text that is loaded at the start. If
one guard refuses many *different* calls, suspect that it is too wide, and replay it.

**Log what was proposed and turned down.** Guards that failed their replay go in a rejection
ledger, so that the next session does not build them again. One entry there is a guard to stop
the agent from ending a turn on a question the operator would not see. The bar was set
beforehand: at most 1 false stop in 10. Replayed over three weeks it would have stopped six
turns, one wrongly and two unclear, and it missed real cases. It was not registered, and the
entry says what a better design would need. [The self-improvement
chapter](10-self-improvement.md) has the format.

**What it does not cover.** A log of refusals knows nothing about calls that got past. The
ledger works if it is searched before proposing, which in the source system is a habit.

## Tamper Evidence for the Files That Define the Agent

The rules, hooks, settings and working memory decide what the agent is, and a silent change
to one of them alters each later session. The likely causes are dull: a helper given the wrong
path, a sync that rolled a file back, an edit somebody forgot. The rarer one is an intruder.

The source system keeps a log of those changes. An entry looks roughly like this:

```json
{
  "seq": 412,
  "path": "~/your-agent/.claude/rules/safety.md",
  "sha256_before": "(hash)",
  "sha256_after": "(hash)",
  "writer": {"kind": "sweep"},
  "prev": "(hash of the entry before this one)",
  "sig": "(signature over this entry)"
}
```

1. **A hook records the writer** when the agent changes a watched file.
2. **A sweep every 15 minutes** compares the files with the log. A change nobody claimed is
   written down with the writer `sweep`. **That unclaimed entry is the signal.**
3. **Each entry carries the hash of the one before it, and a signature,** so an edited or
   missing entry breaks the chain. A signed tip records how long the log should be. Use one
   fixed byte form for hashing and signing: the entry without its `sig` field, as JSON with
   sorted keys and no spaces between tokens, in UTF-8. `prev` is the hash of the previous
   entry in that form. The log opens with a starting entry whose `prev` is empty. The tip
   holds the last entry's `seq` and hash.
4. **The tip is copied off the machine each night.** The job first compares the local log with
   the copies already there, and refuses to add a new one if they disagree. The copy includes
   the public key, so a swapped key shows as a mismatch.
5. **Session start prints one line:** intact, or the list of unclaimed changes.

On top sits a tripwire that reads **six sensors**: the chain, the off-machine
copy, unclaimed changes to core files, the guard canary, startup jobs that no register knows,
and a burst of outgoing messages. **Two or more at once** alert the agent and the operator by
separate routes. One alone is recorded and does not page. They are not fully independent. One
script on one interpreter reads all six, and the first three depend on the same log, so one
log cut short can account for two trips.

A sensor that cannot read its source is **dark**, not clean. For a long time nothing announced
that, which was this chapter's first lesson missed inside its most careful mechanism. Now an
hour of darkness alerts the agent and a day of it texts the operator. That alarm is running
and has not yet met a real dark sensor. The same goes for a separate reader that watches
whether the tripwire still writes its state: its alerts have run against stand-ins only.

**Check it:** change a watched file from an ordinary shell and wait for the unclaimed entry.
On a copy of the log, edit one old entry, then cut the last few, and see both reported.

### What it shows, and what it does not

This is **evidence after the fact**. It blocks nothing.

- **A bad change by the agent itself looks fine.** It is attributed, signed and still bad.
- **The key is not locked to a person.** It cannot be exported from the machine, but
  background jobs must be able to sign with nobody present. So another process running as the
  agent's user can sign too, and could rewrite the log and re-sign it.
- **The off-machine copies make that harder and do not rule it out.** The credential that
  uploads them is on the same machine. Tampering there should leave traces in the other
  service's history, and a person has to go and look.
- **Up to a day is uncovered.** A change made and hidden between two nightly copies has no
  outside witness.

Several weaknesses were on record as open when this was written. Among them are
files the log does not watch, and damage to the log that stops a reader where it should
raise an alert. Keep such a list next to the mechanism, with dates, and do not publish its
details while they are open.

Expect to find such things. Two earlier faults in the same mechanism had the shapes this
chapter describes: a failed upload was read as clean, and a script logged the exit status of
the program its output was piped through, so the tripwire's own result showed as 0 each time.

## Slow Drift and Temporary Things

**A weekly audit catches what trips no alarm.** A plain script gathers facts about what is
installed and running, and compares them with what the documents and registers say. A model
judges the differences, fixes only the unambiguous, such as a flag whose date has passed, and
reports the rest. The first live run in the source system found a cleanup job that had been
dead for about three months. [The self-improvement chapter](10-self-improvement.md) describes
the audit in full. Two points belong here: a probe that could not run is a finding and not a
clean row, and the audit knows only about drift that somebody thought to compare.

**Anything temporary gets a mechanical end.** "Quiet for three days" and "hold this until
Friday" do not undo themselves. In the source system a postponement flag was found days after
it should have gone. Two forms work:

1. **Preferred: the date is in the state, and the consumer enforces it.** One program answers
   "is this in effect?", and each user of the flag asks that program. The first time it is
   asked after the date, it switches the flag off, records that, and says so.
2. **Otherwise: a dated reminder, created in the same step as the flag.**

A flag that nobody asks about still does not expire, and a script that reads the file directly
goes round the rule. The weekly audit looks for leftovers.

## Test the Live Block, Not a Copy of It

To test one check inside a long script, it is tempting to paste the block into the test. From
then on the test covers the paste. The live block changes, and the test stays green.

Best is to move the check into its own file, which both the script and the test load. Where it
has to stay inline, the test extracts it by its markers:

```bash
# print the block that is really in health-check.sh, only if both markers are there
/usr/bin/awk '
    /^# --- backup check ---/     { on = 1 }
    /^# --- end backup check ---/ { if (on) ended = 1; on = 0 }
    on  { text = text $0 "\n" }
    END { if (ended) printf "%s", text }
' "$HOME/your-agent/workers/health-check.sh" > block.sh
[ -s block.sh ] || { echo "FAIL: block or end marker not found"; exit 1; }
```

The test then sets `PY`, `AGENT` and `LOG` to stand-ins, loads `block.sh`, and looks at
`ALERTS`.

**The end marker check matters more than it looks.** In one case a worker noticed that with the
marker missing, the extracted text would run on to the end of the script, into the code that
sends alerts and types into the live session. The test could have paged someone.

**Check it:** break the live check on purpose and run the test. If it still passes, it is
testing something else.

**What it does not cover.** The block runs against stand-ins, in your shell. The scheduler's
environment and the real delivery path need their own tests. And one older test in the source
system still carries a copy.

## Audit the Delivery Too

This is where to look when the detectors already seem solid. After each false alarm the
natural move is to harden the detector, and after a few rounds the weak part is whatever
carries the alert away. Follow one critical alert from the moment it is raised until a person
can see it. At each step, ask what happens if this step fails, hangs, or says nothing.

**The sender:**

- **It has a timeout.** In the source system the push call had none until recently. The
  tripwire runs every 15 minutes, and one hung push would have stopped each later run. Know
  what your timeout limits: many limit each wait on the network, not the total time.
- **It respects the service's size limits.** The push service there documents 250 characters
  for a title and 1,024 for a message, and does not say what happens beyond that. A notice
  naming all six sensors came to more than 1,200. The sender now cuts, and marks the cut.
- **It reports whether it sent, and the caller looks.** The push function did not raise
  errors. It returned "not sent", and one caller had been counting that as delivered.

**The routes:**

- **A critical alert has a route that does not need the agent's session.** In one incident the
  session was what had died, and typing into it was the only way alerts were delivered.
- **Two routes are tracked separately.** Under "sent if either one worked", a failed text
  would have waited six hours for the next try. Retry only the route that failed.
- **The alert is written to a file first.** If both routes fail, the record is still there.
- **"Sent" is not "seen".** Text typed into a busy terminal waits, and can be lost in a
  restart. A send can also succeed and report failure. Then you choose between a possible
  duplicate and a possible silence. For a security alarm, choose the duplicate, and cap it.

**Check it:** send a labelled test alert through the whole path, from the scheduler's own
environment, and see it on the phone. Do it again after changing anything on the way.

**What it does not cover.** If the machine or its internet connection is down, none of these
routes works. The source system reports an internet outage after it ends. And no sender knows
whether a person read the message.

## If You Can Only Build Three Things

1. **One outside reader for your most important job, with the full token contract.** Pick the
   backup. Run the probe and its caller in the scheduler's environment, stop the job once, and
   wait for the complaint. The other readers are copies of it.
2. **A sender tested end to end, with a route that needs no session.** The other mechanisms
   here end in an alert. If that step is broken, more detectors only make the silence more
   convincing.
3. **The guard canary, with guards that fail closed.** A dead guard is invisible, and an agent
   that works unattended leans on its guards.

Tamper evidence comes later. It is the most work, it prevents nothing by itself, and its
warnings need the sender to reach anyone.

## On another harness

Most of this chapter needs an operating system with a scheduler and nothing from the engine.
What the mechanisms do need from it:

| What is needed | Used for | How to test that you have it |
|---|---|---|
| A gate that runs before each tool call, receives the call in full, and can refuse it with a reason the model reads | Guards | Attempt a harmless call that a guard refuses. It must not run, and the model must be able to repeat the reason |
| Known behaviour when that gate crashes, hangs, cannot start or prints nonsense | Deciding what a broken guard means | Register one of each and attempt a call. Do not rely on the documentation alone |
| A list of registered gates that a script can read and run in the same way | The canary | Remove one guard on a copy. The canary must say it is missing |
| A script that runs at session start, whose output reaches the model | The canary and integrity lines | Ask a fresh session to quote both lines |
| A record of past tool calls and their results that a script can read | Replay | Make three known calls, then find them and their results in the record |
| An event after each file change, carrying the path | Claimed entries in the change log | Edit a watched file through the agent, then from a plain shell. One is claimed and one is not |
| Health checks and alerts that run with the engine stopped | Everything else here | Stop the engine, then fake a stale stamp. The alert must still arrive |

If the engine has no event after a change, the sweep still works. You lose the writer's name
and keep the fact of the change.

See [the harness map](15-harness-map.md) for what each harness documents about its hooks.

## Common Mistakes

- **Reading silence as health.** Make the healthy answer a word.
- **Using the exit code for the verdict.** Then "found a problem" and "crashed" look alike.
- **Discarding a probe's error output.** "Command not found" was hidden that way for days.
- **Testing a scheduled check from your own shell** and calling it tested.
- **Trusting a guard because it is installed,** or because it fired once.
- **Failing closed without a recovery note.**
- **Counting an alert as delivered because the send call returned.**
- **Calling a log tamper-proof.** Say what it shows, and who could still rewrite it.
- **Hardening the detector again.** After the second false alarm, look one layer down.
