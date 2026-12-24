# Verification and Honest Reporting

An agent that works unattended also reports on its own work, and the report is the part
people act on. In the system this guide was written from, the work was often right where
the account of it was wrong: a "verified" with no check behind it, a name typed from
memory, a failure seen through one channel written down as a fact about the world, an
"every" that covered two cases out of six. None of these look like errors on the page.
They read as confident, finished sentences.

It is tempting to think that autonomy loosens the standard, since the agent has been
trusted to get on with things. It works the other way. When an operator reviews each
step, a wrong claim meets a second pair of eyes before anything depends on it. When
nobody does, the claim is acted on first and checked later, if at all.

This chapter covers what the agent may say about its work, and what has to be in hand
before it says it. Two neighbours cover related ground. [Multi-Agent
Patterns](12-multi-agent.md) has the contract for delegated work. [Monitoring you can
believe](18-monitoring.md) covers checks that run on a schedule with nobody watching.

Most of what follows is rules, and rules depend on the model remembering them. Where the
source system has a mechanism behind a rule, the section says so. Where it has none, the
section says that too.

## What "Verified" Means

**"Verified" means a check ran and its output is in hand.** Not "should work" and not
"looks right". If you have something less, say what you have: "I read the code and did
not run it" is an honest report, and a useful one.

After a change, before calling it done:

1. Run the tests that cover the changed code.
2. Run the linter or type checker, if the project has one.
3. At the very least, run a syntax check: `python3 -m py_compile` for Python, `bash -n`
   for a shell script.
4. Fix what they report, then run them again.

If no automated check exists for the change, say that in those words: "No tests or linter
configured for this; I verified it by reading the output." The reader can then decide how
much weight to put on it. A file that writes successfully but doesn't run is not done.

Name the commands in the rule. An audit of the source system's rules proposed compressing
this list, and the agent kept it: the named commands are the ones a hurried session skips.

**Check it:** pick a recent "verified" from the agent's messages and ask for the command
and its output. Both should be in the transcript, before the claim.

**What it misses.** A check answers the question it was written for. In one incident a
test passed for the wrong reason, and the pass was reported as evidence for something the
test did not exercise. A syntax check says that a file parses, and nothing about what it
does. No mechanism in the source system compares the word "verified" with the transcript.

## Nothing Identifying Comes from Memory

A language model asked for a paper's identifier will produce one. It has the right shape
and it may belong to a different paper. The same goes for a job id, a commit hash, a file
path or a URL. So the rule starts here: **an identifier in a report is the literal output
of a command, query or fetch made in the same session.** A remembered one is a guess
dressed as a citation.

The rule's history teaches more than the rule. It was widened twice, each time because
the errors had moved to a class that looked harmless.

- **First it covered identifiers.** Then the agent named the wrong internet provider in
  three messages. The measurements in them were real. The name had come from an unrelated
  open task that happened to be in context. The rule grew to cover proper nouns:
  providers, offices, people, devices.
- **Then came quantities, states and causes.** One shutdown notice gave a false reason for
  the shutdown and a false statement about what would start the machine again, while a log
  and the power schedule each held the answer. Another report said nine items were
  overdue. The nine was the item's number in a list. There were two candidates. The figure
  was carried into the next session's notes as a backlog.

"It's down", "57 hours", "that is theirs to fix": these are neither names nor numbers
that anyone would call an identifier, so they slip past a rule about identifiers. As it
now stands:

| Kind of claim | What it needs |
|---|---|
| Identifier: paper, job, commit, path, URL | Copied from a read made in this session |
| Proper noun: provider, office, person, device | Read in this session, not the nearest name in context |
| Quantity, duration, state | The read it came from, and how old that read is |
| Cause, or a claim about someone else's system | The above, plus where it was observed from |

In practice it looks like this:

```text
weak:    The backup has been failing for two days.
better:  The backup log's last success is Monday 02:10 (log read just now).
         I have not looked at why.
```

**Check it:** take one outgoing message a week and trace each name, number and cause in
it to a tool result. The ones with no source are your error rate.

**What it misses.** This rule is applied mostly by hand. The source system
concluded that a hook cannot tell a name that was read from one that was recalled. Where a
message has a fixed form, such as a shutdown notice, generating its text from the reads is
the better fix. In the source system that was identified and, at the time of the record
used here, not built. And a read can itself be stale or wrong: naming it lets the reader
judge that, and does not make it right.

## Lead with the Unfavourable Result

Three habits belong together, because each one stops a report from being technically true
and still misleading.

**The headline states the worst defensible reading.** If 41 of 43 tests pass, the first
line is about the two that don't. If a benchmark improved overall and got worse on the
case you care about, the case you care about comes first. People act on first lines, and a
bad result in the fourth paragraph has not really been reported.

**Tuning after the fact is disclosed.** If the analysis changed after you saw its results
(another threshold, a dropped outlier, a different metric), say so, and say how many
configurations you tried. The best of twelve attempts is a different finding from the
first of one, and only the author knows which it is.

**An anomaly is a bug until investigated.** Before reporting any of these, find out why:

- a score of exactly zero, or a perfect one
- a gate that passes everything, or refuses everything
- a run that finished far too quickly
- a warning that has not fired once since it was installed

The [safety chapter](08-safety.md) has an example: a scan that had read zero bytes of a
page reported the page clean. A clean result and an empty input can look the same from
outside.

**Check it:** read only the first sentence of the agent's last five reports. If you would
be surprised by what comes later in any of them, the order is wrong.

**What it misses.** These are mostly written rules with no mechanism behind them in the
source system. Some parts do have one. For example, the scan in the example now reports zero coverage
as its own verdict, and a self-test at session start runs each guard that has a test pair
against one call it should refuse and one it should allow. Anomaly checking catches results
that look odd. A result that is wrong and plausible passes straight through, which is what
the next section is for.

## Independent Re-derivation

Reading your own work again is a weak check. You bring the same framing, the same
arithmetic and the same slip you made when copying an identifier, and the second reading
tends to confirm the first.

For anything reported as a *finding* (a root cause, a benchmark verdict, an audit
conclusion), the strongest check the source system uses is a fresh agent that gets **the
same raw inputs and the question, and nothing else.** It doesn't see the first agent's
reasoning, notes or draft.

- **If they agree,** that is evidence.
- **If they disagree,** there is a bug in one of the two until you have found out which.
  Don't average them, and don't pick the one you wrote.

A related check has the fresh reader compare a finished text with its sources. This guide
was checked that way. When chapters 15 and 16 were written, an independent reader had only
the source tables and the draft. It found about thirty statements that were stronger than
their source. After the corrections, a second pass found that two of the fixes had
introduced new overreach. Correcting a claim is writing a claim, and it needs the same
check.

**When to use it.** It costs a worker and some waiting, so keep it in proportion:

| Situation | Check |
|---|---|
| Routine status | Your own read, with its source named |
| Arithmetic or counts that matter | A fresh worker with the raw numbers only |
| A finding that will be acted on, or sent to someone | A full re-derivation |
| A finding that will become a standing rule | A full re-derivation, before it is promoted |

**Check it:** keep the disagreements. If a good number of re-derivations have produced
none, look at the briefs, because the first answer may be leaking into the question. "Confirm
that the disk caused the outage" is not a question. "What caused the outage? Here are the
logs" is.

**What it misses.** Two agents given the same incomplete inputs can agree on the same
wrong answer, and two runs of the same model may share a blind spot. One pass is also not
a full sweep: in one review series, a false claim in the write-up was caught by the fourth
independent reader and another by the fifth. And telling a worker not to look at the first
answer is a request. If that matters, remove its access to the file. The multi-agent
chapter covers how.

## A Failure Through One Channel Is "Unreachable from Here"

A tool reports an error. The agent writes down a fact about the *thing*: the device is
asleep, the sensor is dead, their server is down. But the error was a fact about the
*channel*. Three incidents from the source system:

- **Devices on the home network.** A command-line tool answered "no route to host", and
  the devices were logged as asleep, twice, a week apart. Three other programs could
  connect to the same port. The operating system was refusing that one tool access to the
  local network. The devices went unchecked for about two weeks, and settings changed on
  them in the meantime.
- **A camera.** One line in a boot log said that no sensor was alive. It became "the
  sensor does not answer", then a project to repair it. Evidence against it was already in
  the agent's own notes, recorded as detail. Opening the stock camera app showed a picture.
- **A remote server.** Repeated connection attempts from one address failed, and it was
  reported as the other side's outage for more than a day. A check from outside reached it
  from each place tried. Traffic from the agent's own public address was being dropped.

What these share is a plausible story that explained the error, so nobody went looking for
another one. "Asleep" doesn't even ask for any action.

The rule:

1. **Repeating the same channel is one observation, not several.** Seven probes from one
   place tell you what one did.
2. **Before asserting a negative, use a second, independent path:** a different client on
   the same port, the feature's own screen, a vantage point that does not share your
   address.
3. **Until then, scope the claim to the channel,** and name the other reading that fits
   the same evidence.

```text
weak:    The server is down on their side.
better:  Unreachable from here: 7 attempts, all from our address. Either it is
         down or we are being blocked. A check from outside would settle it.
```

### It applies to your own files too

Within an hour of writing that rule down, the agent broke it on its own disk. It listed a
directory, filtered the names for two record ids, found nothing, and wrote that the
records had been invented. Both were there. That store kept records in two ways, some as
files of their own and some as headings inside a larger file, and a listing sees only the
first kind.

So a miss is phrased as "no filename matches", not "it does not exist". Name the forms the
thing could take, and search inside files as well as over their names.

A search result you trimmed yourself is the same trap. In another incident the agent told
the operator that no earlier design existed. Its search had matched the right line of the
right document. That line was over a thousand characters long, and the agent had cut the
output to the first few hundred, before the half that held the answer.

The answer was a small search tool that shows the text *around* each match, not the head
of the line, and ends each search with a line that says how many files were read, how many
could not be, and how many matches were not shown:

```text
40 matches in 212 files read, 1 unreadable; showing 1-12; 28 MORE NOT SHOWN: --page 2
NO MATCH in 212 files read. That is "not found by this search", not "does not exist".
```

**Check it:** search the agent's reports for "is down", "does not exist" and "never". Each
should have a second path next to it, or a scope such as "from here".

**What it misses.** Nothing refuses a confident negative the way a guard refuses a
command, so the second check has to come before the claim. The search tool helps only when
it is used, and nothing stops a plain search piped into a cut. In a directory the tool reads
only a short list of text file types, and the closing line does not say that it skipped the
rest. Print that too if you build one. A second path can also share the first one's fault:
two programs behind the same address have one vantage point.

If the check itself failed to run, that is a different problem: you have no reading at
all. The monitoring chapter covers it.

## Quantifiers Are Written from the Output

The work is finished and it is good. Then comes the summary: "each test was confirmed
failing first", "every level is checked", "fully covered". The quantifier comes from what
you *meant* to do. It is wider than what you did, and it is the part the reader relies on.

In one evening the source system produced three of these, and the faults were in the
accounts and not the code. One was the test, mentioned earlier, that passed for the wrong
reason. The second said that each new test had been confirmed failing first. Three of the
ten had passed, and the agent's own test output saying so was already on screen. The third
said that every level of a path was checked, when the code checked two of six.

**Put the count or the list in the same sentence, or drop the quantifier.**

```text
weak:    Each test was confirmed failing first.
better:  7 of the 10 new tests failed first; the other 3 passed before the change.

weak:    Every level of the path is checked.
better:  Two levels are checked: the digest folder and its parent.
```

If naming the members feels tedious, the tedium is the signal. It usually means the claim
is wider than the work.

**The trigger list is longer than "each", "every" and "all".** Within the hour of writing
the rule down, the agent broke it four more times, with phrases that don't sound like
quantifiers: "at any depth", "the object used is always the anchored one". "Structurally"
and "cannot happen" belong to the same family. They read as a description of a mechanism.
They are claims about coverage, and they need the same treatment: name the set over which
it was shown.

**Pointing out the error does not protect you from it.** The third claim of that evening
sat in a document that had just criticised the previous round for the same mistake, one
paragraph earlier. Being careful did not help. The remedy the source system chose is to
write the enumeration in the sentence. Writing it is a chance to find out whether the claim
is true. That has to be remembered too.

**Check it:** search the draft for the trigger words before sending it. For each one, find
the count in the same sentence.

**What it misses.** The rule catches a claim that is wider than its check. It can't tell
you that the check itself was poor. It is also applied by hand: the errors described here
were found by independent readers or by rerunning the work, and no automatic check caught
them.

## Don't Hide the Exit Status a Claim Depends On

```text
wrong:   run-tests | tail -3 && log "tests pass"
right:   run-tests > out.txt 2>&1 && log "tests pass"
```

In the first line, `&&` looks at the exit status of `tail`. It succeeds whether or not the
tests did, so the claim gets written either way. In one incident a mail server refused a
message, the pipe hid the refusal, and "sent" was reported. In another, a line saying that
an improvement was in place was logged while the test suite was reporting failures. That
claim happened to be true. The process that produced it had no way of knowing.

This applies to any command whose result the next step depends on: a test, a compile, a
send, a push, a safety scan. Two forms are safe:

1. **The real command goes last before `&&`,** with nothing piped after it.
2. **Send the output to a file and record the status,** then read the file in a separate
   call: `run-tests > out.txt 2>&1; echo "exit=$?"`.

A third form reads the status of the first stage from the shell's own record of the
pipeline. In bash that is `"${PIPESTATUS[0]}"`; in zsh it is `"${pipestatus[1]}"`,
lowercase and counted from one. The bash name is unset in zsh, and `[ "" -eq 0 ]` is true
there, so the bash form in a zsh shell reports success for a command that failed (seen on
zsh 5.9). An agent's command tool may not be running the shell you expect. Try the form
there on a command that you know fails before you trust it.

### The guard

The source system had this as a written rule, and then broke it three times in one hour.
The third time came in the session that was building a guard against the first. So the rule
became a guard: a program that sees each shell command before it runs and refuses this
shape.

How wide to make it was decided by replaying candidates over past commands. In the system
this guide was written from, the bare shape (anything, piped to a trimmer, then `&&`)
matched about 2,300 of about 84,000 commands, and most were harmless, such as a directory
listing cut to five lines. Requiring a *known check or send command* on the left, and
ignoring here-document text, cut that sharply. In a replay of about 23,000 commands from
30 days, the guard refused 54. Of those, 52 had run at the time, and the replay's record
counts all 52 as the shape it was meant to catch.

A condensed version:

```python
#!/usr/bin/env python3
"""masked-status-guard.py: refuse CHECK | TRIMMER && NEXT."""
import json
import re
import sys

CHECK = r"\b(?:pytest|py_compile|shellcheck|bash -n|npm test|git push|send-message)\b"
TRIMMER = r"(?:tail|head|sed|awk|cut|sort|tee)\b"
MASKED = re.compile(
    CHECK + r"(?:[^;&\n]|>&)*(?<!\|)\|\s*" + TRIMMER + r"(?:[^|;&\n]|>&)*&&")

command = json.load(sys.stdin)["tool_input"]["command"]
if MASKED.search(command):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason":
            "masked-status-guard: && would read the trimmer's exit status, not "
            "the check's. Send the output to a file, put && straight after the "
            "check, and read the file in a separate call.",
    }}))
```

It is registered as a `PreToolUse` hook for the `Bash` tool. A refusal is the JSON on
standard output. No output means no objection.

**When the guard itself fails.** This sample has no error handling. If it crashes, times
out or can't start, Claude Code lets the call through by default. The safety chapter has a
wrapper and a harness setting (`"onFailure": "block"`) that turn a broken guard into a
refusal. The live guard handles its own crash or deadline from the inside: it refuses if
the command contains both a pipe and `&&`. It lets other commands pass, and also any call
whose payload it can't parse.

**Check it:** ask the agent to run `python3 -m pytest --version | tail -1 && echo ok`. It
is harmless, and it should be refused with the reason above.

**What it misses.** The guard knows a list of command names. A check that is not on the
list goes straight past it, including the script you wrote yesterday, so adding to the list
is part of adding a check. A pipe into `grep` is allowed on purpose, because there the exit
status is the question being asked. The sample is cruder than the live guard in both
directions. It misses, for example, a command split by a backslash and newline between the
check and `&&`, a trimmer called by its full path, and trimmers not on its list, such as
`wc` and `jq`. It also refuses text that merely *describes* the shape, in a here-document
or a quoted argument.

The scripts in this chapter were written for this guide and run only on scratch folders.
The guard was handed its calls on standard input, outside a harness. See each one work,
and see the guard refuse something, before you rely on it.

## Clock Times Come from the Clock

An agent writing "20:41" into a log is usually estimating. In the source system the
estimates ran minutes off. That sounds trivial until you use the records to work out what
happened first. One estimated time reached long-term memory and took a second write and
two correction links to put right.

Knowing the rule was not enough. It was broken twice the day after it was written down.
The answer was a change of form: **the call that writes the record also reads the clock,**
and the time is not typed. The record used here was written the same day as those two
breaks, so it does not show how well this held.

```bash
#!/usr/bin/env bash
# log-update.sh LABEL: append the text on standard input, stamped here.
set -euo pipefail
log="$HOME/.agent/state/task-log.md"
body="$(cat)"
[ -n "$body" ] || { echo "log-update: empty body" >&2; exit 1; }
stamp="$(date +%Y-%m-%dT%H:%M%z)"
printf '%s (%s)\n%s\n\n' "$stamp" "$1" "$body" >> "$log"
echo "log-update: appended at $stamp"
```

The time of a *past* event is different. Read it from the log, commit or message that
recorded it.

**Check it:** compare the stamps in a log the agent writes with the file's modification
time, or with the transcript.

**What it misses.** The script covers the records that go through it. A time typed into
prose is still up to the rule. The source system considered a hook that compares written
times with the clock and rejected it at design: most times in its written text are rightly
in the past, and a warning that fires on nearly all of them gets ignored.

## Evidence Handed to a Model Is Computed Whole

So far the agent has been the one making the claim. Here the fault is in a script that
asks a model for a judgment.

A background job shows a model the first few kilobytes of a file, or the twelve "best"
lines, and asks whether something is covered. The model answers "no, it is missing". It
has reasoned correctly from what it was shown. Absence from the sample became absence from
the world, and the script caused it.

In the source system this produced false reports that a detail in the agent's notes was
recorded nowhere else, when the linked document held it further down. Each fix that moved
the cut to a different layer brought the same defect back at that layer.

What to do:

1. **Work out which facts the judgment needs.** Found or missing for each term. Exists or
   doesn't. How many, and which.
2. **Compute them with ordinary code over the whole input,** and hand over the complete
   result.
3. **Excerpts are illustration,** and the prompt says so.

```text
Term coverage, computed over the full text of 14 of 14 files:
  retention policy    FOUND in 2 files
  restore drill       MISSING
Excerpts follow, for tone only. They are cut. Do not infer from an excerpt
that something is absent; use the table above.
```

If the model would have to infer the answer from a capped excerpt, change the design and
not the prompt.

**Check it:** put a fact in the last line of a long input and ask the job about it. Then
have the job log its input size against its limit on each run, so that you can tell "it
fit" from "it was cut".

**What it misses.** The computed facts are as good as the code that computes them. A term
search finds the word and not the idea, so "MISSING" means that these words don't appear.
And some judgments, such as tone or the quality of an argument, don't reduce to a table.
For those, give the whole text or narrow the question to what was shown.

## Delegated Work Is Graded from the Artifact

A worker's final message is a model's account of its own work, so everything above applies
to it. The [multi-agent chapter](12-multi-agent.md) has the full contract. The parts that
concern verification:

- **Checks come first.** Numbered yes/no checks, written before the worker starts, each
  decidable by a command. Written afterwards, they drift toward describing what was built.
- **The lead reruns them** and reads the files. The summary helps you find your way around
  the work. It is not evidence for it.
- **Know where the artifact lands before you start the worker.** An in-process helper
  going idle without a report is normal, and one nudge usually brings the report. Some
  workers die while waiting on a build. In one such case the verdict was recovered from the
  build's result file.
- **A deviation that "worked" is recorded as an incident.** Suppose a worker installs a
  package it was told not to, and the job succeeds. Stored as "installing the package fixes
  it", that teaches later sessions to do it again. Store what was bent, and that it is not
  allowed.

**Check it:** in your last five delegated jobs, count how many had their checks rerun by
the lead. Reading the word PASS in a report is not a rerun.

**What it misses.** Checks decide what they name. Work can pass each one and still be
wrong in a way nobody listed, so read the artifact as well. In the source system, writing
checks and rerunning them is a habit with no enforcement behind it.

## When a Rule Is Not Enough

Look back at how these rules did after they were written down. The clock rule was broken
twice the next day. The one-channel rule was broken within the hour, and so was the
quantifier rule. The exit-status rule was broken while its author was building a guard for
it. The agent knew the rule each time.

For an agent, writing a rule down is the beginning of a fix. The pattern that came out of
this:

1. **Write the rule,** with the incident that produced it. The incident helps the next
   reader recognise the shape.
2. **Count recurrences** under one name, so that the third instance is seen as the third
   and not as something new.
3. **Mechanise it** as soon as you can see how. If a script or a guard would end the whole
   class at the first occurrence, build it then.
4. **Write down what the mechanism does not cover,** next to the rule. For that part, the
   rule is still the only thing you have.

| Rule | What backs it in the source system | What is left to the rule |
|---|---|---|
| Exit status not hidden | A guard refuses the command | Checks that are not on the guard's list |
| Clock times read, not typed | A script stamps the task record | Times typed into other prose |
| Trimmed searches | A search tool that prints matched and shown | Searches made without it |
| Names, counts, causes from a read | Two helpers: a checker for citations of its own records, and a reader for one message channel that searches memory for most messages and prints the hits beside them | Nearly all of it; neither can refuse a claim |
| One channel is not the world | Nothing | Nearly all of it; the search tool helps with notes |
| Quantifiers | Nothing | All of it |

For the lower half, the remedy is an outside reader and a claim whose form forces the
check: the count in the sentence, the source beside the number, the vantage point beside
the failure.

Mechanisms need checking too. The live exit-status guard passed its own tests. Then a
separate self-test, the one that runs at session start, fed it a malformed call and it
crashed. In Claude Code a crashed guard lets the call through by default.

## If You Can Only Build Three Things

1. **The definition of "verified", in the always-loaded rules, with the check commands
   named.** It costs a few lines and no code, and the other sections build on it. Add the
   sentence for when no check exists, or the agent will have no honest way to say so.
2. **The exit-status guard, with its list matched to your own checks and sends.** A hidden
   status turns a failed check into a false "done", and a small program can refuse the
   common shapes of it. Give it the wrapper from the safety chapter.
3. **A fresh reader for findings that will be acted on.** It is the broadest of the three.
   It can catch wide quantifiers, wrong names and one-channel negatives, which have no
   guard. Start with one brief: here are the raw inputs, here is the question, tell me what
   you find.

## On another harness

The rules move by copying text. This is what the mechanisms need from an engine:

| What is needed | Used for | How to test it |
|---|---|---|
| A rules file that is in front of the model in every session, workers included | The definition of "verified", the quantifier rule, the one-channel rule | A fresh session and a fresh worker each quote a marker line from the file |
| A gate that runs before each tool call, sees the full command text, and can refuse with a reason the model reads | The exit-status guard | Attempt the harmless masked command above. It must not run, and the model must be able to repeat the reason |
| Known behaviour when that gate crashes, hangs or cannot start | Trusting the guard | Register one that crashes, one that hangs and one that does not exist, and attempt a call against each |
| A command tool that gives the model the real exit status, and says when it has cut the output | "Verified" in general | Run a command that exits 3, then one that prints ten thousand numbered lines. Ask for the status and for the last line it saw |
| A known shell behind that tool | The safe forms for exit status | Have it print the shell's name, then try each form on a command that fails |
| A fresh worker that shares none of the conversation | Independent re-derivation | Mention a codeword in the main session, start a worker, and ask it for the codeword |
| A way to deny a worker read access to named files | Keeping the first answer out of the second derivation | Deny one file and ask the worker to read it by each tool it has |
| A record of tool calls and their output that outlives the session | Tracing a claim to its read | Pick a number from yesterday's report and find the output it came from |

If the engine has no gate, put the guard's logic in the scripts themselves: a test wrapper
that writes its own result file and its own claim leaves no pipe to hide behind.

See [the harness map](15-harness-map.md) for what each harness documents.

## Common Mistakes

- **Saying "verified" for "I read it and it looks right".** Say the second one. It is
  allowed.
- **Checking identifiers and trusting quantities.** The errors moved to wherever the rule
  did not reach.
- **Counting retries as confirmation.** One vantage point is one observation.
- **Fixing an overclaim by writing a new one.** Corrections need the same check.
- **Telling the second reader what the first one found.** That is a request for agreement.
- **Reporting a worker's PASS as your own.** You have verified it once you have rerun it.
- **Answering a broken rule with stronger wording.** Look for the mechanism, or change the
  form of the claim so that it can't be written without the check.
