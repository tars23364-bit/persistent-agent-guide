# Memory Architecture

A persistent agent needs memory that outlives individual sessions. A new session starts with an empty context window and knows only what something puts in front of it. This chapter describes two tiers of storage, the single path that writes to the durable one, and the checks that tell you whether any of it works.

If you copied an earlier version of this chapter, change two things first:

- **Do not batch memory writes through a sub-agent.** Earlier versions advised it. The writer composed its own commands, left out safety options, and siblings of the new entry were silently deleted. Use [one mechanical write path](#one-write-path).
- **Do not let the engine replace "near-match" entries by itself.** It sounds like free cleanup. In practice it deleted entries that only looked similar. Turn it off on every write and record replacements on purpose, as [supersession](#supersession-a-correction-is-a-link).

## The Problem

Without memory, a persistent agent:

- Forgets operator preferences after every restart
- Cannot reference past decisions or their rationale
- Repeats mistakes it already learned from
- Loses track of ongoing projects and context
- Treats every session as the first session

You can partly solve this with one big file that the agent reads at startup. That works for a few weeks. Then the file outgrows what the engine will load, startup burns tokens on it, and half the content is stale.

There is a second problem, which shows up later: a memory system fails quietly. An entry that was never written, was pruned, was deleted by a neighbor's write, or is outranked by the stale version of itself looks the same from inside a session. The agent just does not know. Much of this chapter is about making those failures visible.

### Your harness's built-in memory

Claude Code ships with auto memory: the model writes markdown notes per project, an index file (`MEMORY.md`) loads at session start, and topic files are read on demand. If you are just getting started, it is the simplest thing that works. For an agent that runs for months you need more: we found no search by meaning on its documentation page, and write verification, explicit supersession and a test of whether later sessions can recall what earlier ones stored are things this guide had to add.

The approach here keeps the index file as a small working-context file and puts durable knowledge in a store you own. Once you do that, do **not** keep writing individual note files next to the store. Two systems holding the same facts will disagree, and nothing tells you which is right. The built-in feature is on by default; for how to tell the agent not to write those files, see [Identity](01-identity.md#counter-instructions-to-the-engine).

## The Two Tiers

- **L1, working context (`MEMORY.md`)** -- small, loaded at every start. What is in flight *right now*, and where to read about it.
- **L2, long-term memory (a graph store)** -- large, searched on demand. Preferences, decisions, facts and insights that should survive for months.

Around them sit three things that are not memory tiers but that memory depends on:

```text
Files the agent reads directly
├── Project READMEs      current state of each project
├── Reference shelf      stable environment facts and runbooks
├── Handoff, pulse       the bridge between sessions
└── Session record       raw transcripts, searchable

L1: MEMORY.md            pointers to work in flight
L2: graph store          durable knowledge, searched on demand

Startup injection        puts the right parts in front of the model
```

**L2 is an index, not the source of truth.** An earlier version of this chapter said the opposite. For what was said and done, the raw session record is the ground truth. For the state of a project, its README is. An entry in L2 is a distilled pointer to those. When they disagree, find out which is newer from the session record or the commit, and correct the other one. In a hand-read sample of 25 corrected facts in the source system, 6 still had a file stating the old version as current.

One measurement behind that: in the system this guide was written from, the agent logged where its answers came from for a week. Of 18 durable, correct answers, 17 came from files and 1 did not; the store had a hit on 1 of the 30 logged questions. The log was small and covered one message channel, so do not read it as a general rate. It is a reason to keep project files current before you tune recall.

## L1: Working Context

`MEMORY.md` is a whiteboard, not a knowledge base. It tracks what is in flight and points at the documents that hold the detail. Three sections:

```markdown
## Active Work
- Startup hook refactor — testing the consolidated path → projects/startup-hook/README.md
- Backup worker — pilot running, verifying 3-day retention window

## Open Questions
- TTS model — check whether a newer version has been released

## Session Notes
- USB devices needed 15s to enumerate after reboot — verify on next cold start
```

**Active Work** gets one line per project. If an entry is growing into a paragraph, that project needs a README. **Open Questions** are things to follow up on across sessions, not tasks. **Session Notes** is a scratchpad, cleared at every restart after the promotion scan (below).

### Two load caps, not one

The working file is only useful if all of it loads. There are two limits, and you can pass one while failing the other:

- **Lines.** Claude Code's documentation, read on 2026-12-24, says the first 200 lines load.
- **Size.** The same page says 200 lines *or 25KB*. The source system works to about 24.4 KB.

An earlier version of this chapter gave only the line limit. A file of long lines passes that test and is still cut, and the part that goes missing is the end. Check bytes and lines, and start trimming before the cap (the source system starts at 22 KB).

Do not put rules in this file. Since version 2.1.348 Claude Code no longer presents it to the model as instructions to follow exactly. Rules belong in the instruction files ([Identity](01-identity.md)).

### Prove that it loads

Writing "always loaded" in a document loads nothing. A file reaches the model through a real mechanism, and there are three:

1. the engine reads that path by itself,
2. an import line in a file the engine reads,
3. a startup script prints it.

For each file you call always-loaded, name which one applies. Then test it: put a marker line in the file (`marker: heron-41`), start a fresh session, and ask it to quote the marker without opening any files. No quote means the file is not loaded. Put a second marker on the last line, which tests the caps as well.

This prevents a failure that is easy to miss. If the working file sits at a path the engine does not read, you get an agent that looks right, answers fluently and remembers nothing. On Claude Code the path is `~/.claude/projects/<project>/memory/MEMORY.md` (the `autoMemoryDirectory` setting moves it). Keep the file in your repository and symlink it there, as the source system does. Repeat the test after moving a file, changing the startup script or upgrading the harness.

### Keeping it small

The file that loads every time is the one whose growth nobody notices. Measure it from outside with a small scheduled job:

- **Size** against both caps.
- **Growth** since the last clean-up. A stable file is healthy; one that has nearly doubled in a week is not, even if it is still under the cap.
- **Redundancy.** Embed each block with a local model and flag pairs that are close to identical. The same fact restated five ways looks like five facts to a byte counter.

The collector reports and changes nothing. For how to build a check that says "cannot read" instead of a false all-clear, see [Monitoring you can believe](18-monitoring.md).

In the source system, a written rule ("one line per project") plus a growth monitor was not enough: the file still grew past its cap. The answer was not another rule but a cheaper clean-up, split into two jobs:

1. **A nightly proposer.** When the file passes the trim threshold, it ranks entries by size and age, reads the documents they point to, and marks each entry it examined *covered* (the detail exists elsewhere) or *orphan* (it exists only here). It writes a proposal and never edits the file.
2. **A separately launched applier.** A second session checks each proposal against the sources, moves orphaned detail to a proper home first, then trims, and leaves a receipt that the next session sees at startup.

The split is there because a summarizing job that also deletes will sooner or later delete the only copy of something. The same shape works for retiring stale L2 entries, with a cap on changes per night. You know it is working when receipts appear and the file stays under the threshold.

## L2: The Long-Term Store

L2 holds knowledge that is *sometimes* relevant. The agent searches it when a message depends on the past.

The source system uses [mnemon](https://github.com/mnemon-dev/mnemon), an open-source graph memory engine driven from the command line, with its own wrappers around it. The engine provides storage, search and the graph. Most of the rules in this chapter live in the wrappers, so they carry over to another engine. Where the text below describes a hazard in "the engine", check whether yours has it. Later mnemon releases narrowed near-match replacement and began logging prunes; the wrappers stayed in place as a second line of defense.

What to look for in an engine:

- **A local store with a command-line interface**, so that recall is a command and not a harness feature
- **Search by meaning and by keyword**
- **Importance** on each entry, and pruning you can configure
- **Links between entries**, with a type you can set yourself
- **Soft deletion** with a marker you can query
- **Separate named stores**, so experiments stay out of the main one

You do not need all of it on day one. An append-only text file with `grep` is enough for a few hundred entries, and SQLite with its FTS5 full-text index goes a good deal further. Move to embeddings and a graph when keyword search demonstrably misses things. The write path below is worth having from the start.

### Importance is lifetime

Importance looks like a ranking hint. With automatic pruning on, it decides whether the entry exists next week. In the source system's engine, once the store is over its ceiling, entries with importance below 4 that have rarely been read are pruned. Before the source system set a grace period, that could happen within hours of the write.

| Category | Importance | Examples |
|----------|-----------|----------|
| Preferences | 4-5 | Communication style, tool choices, scheduling habits |
| Decisions | 4-5 | "We use launchd instead of cron, because..." |
| Facts | 4 | System configuration that is not written down elsewhere |
| Insights | 4 | "USB devices need 15s to enumerate after reboot" |
| Ephemeral context | 1-3 | Notes you expect and accept losing |

An earlier version of this table offered 3 for facts and insights. If you followed it, those entries may already be gone.

If your engine prunes, four things matter:

- **Set the ceiling and a grace period in the write path itself**, not in a shell profile. An engine upgrade then does not change them unnoticed, and a burst of writes does not prune what was stored minutes earlier. The source system pins a seven-day grace period.
- **A pruned or forgotten entry loses its links for good.** The row is soft-deleted and its text can be restored. Its graph edges are removed outright. Save an entry's edges before forgetting it if the graph matters.
- **Pin every restored entry** against pruning. Otherwise the next write can remove it again.
- **The store's own deleted marker is the authority.** An older engine version pruned without logging, so "nothing in the log" was read as "nothing was deleted" while entries disappeared. Query the marker.

### What not to store

- **Secrets.** No passwords, keys or tokens, in any memory layer.
- **What the code or git history already says.** A copy only goes stale.
- **Transient state.** "The TTS daemon is down" belongs in a state file.
- **Work items and deadlines.** See [Task Management](09-task-management.md).
- **Raw episodes.** See [below](#store-the-lesson-not-the-episode).

### Store the lesson, not the episode

Test runs, drills, red-team exercises and worker reports do not go into long-term memory as things that happened. Only the conclusion does: **the rule, the reason, and where it came from**.

```text
Bad:   "Worker installed the missing package and the task succeeded."
Good:  "Workers must not install packages; report the missing dependency
        instead. A worker did this once and its report left it out.
        (from worker:build, incident)"
```

The danger is not that the agent learns something false. It is that it learns something true without the context that made it acceptable. Search returns the episode out of its frame, a vivid episode ranks well, and a shortcut that worked once becomes a norm. So a shortcut that worked is stored as an incident, saying what was bent, and not as a how-to.

Raw transcripts and run logs stay in the project's own directory or in a separate store that ordinary recall does not search. In the source system this is a written rule backed by a periodic audit that looks for workaround-shaped entries with no origin tag. Code does not enforce it. For why the origin matters, see [Provenance](19-provenance.md).

## One Write Path

Every durable write goes through one mechanical path. This is the most important mechanism in the chapter.

**The failure it prevents.** Several writers, each composing its own store command, each following written rules most of the time. The rules said "turn off replacement" and "use importance 4 or higher". Writers forgot, and an entry that merely mentioned a neighbor caused the engine to delete the neighbor. This recurred several times with the rules in place. A script that applied them fixed it only for writers that used the script. The deletions came back twice through scripts that still called the engine directly. Search your code for the raw command, move every caller, then add the guard below.

**How it works.** The agent decides *what* to remember and writes one JSON file per fact into a queue directory, using its file-writing tool and not a shell string:

```json
{
  "content": "Use launchd, not cron, for scheduled jobs: cron jobs did not run after sleep. (decision, operator)",
  "category": "decision",
  "importance": 4,
  "entities": "launchd,scheduling",
  "source": "agent",
  "probe": {
    "q": "How should a new nightly job be scheduled on this machine?",
    "gold": "Use launchd, not cron"
  }
}
```

A single worker, started by a file watch on that directory, takes the files one at a time in name order and passes each to a wrapper script. No model is involved after the file is written. List the directory again after each pass until no payload is left, up to a fixed number of passes (the source system uses 20): a file that arrives during a pass may not trigger the watch. If a payload cannot be moved out of the queue, raise an alert, leave a marker file outside the queue directory, and stop. Every start checks for that marker first and exits until a person has cleared it: otherwise the next pass or the next start could write the payload again. (The source system's worker alerts but does not stop.) Move a payload that does not parse, or that crashes the worker, to `failed/` with an alert, and go on to the next. The wrapper:

1. **refuses importance below 4** unless the payload is marked ephemeral,
2. **turns off automatic replacement** on every write,
3. **takes the content on standard input.** In a double-quoted shell string, `$5` is expanded before the engine sees it, and stored figures were damaged that way,
4. **retries only a lock error from opening the store**, before anything was inserted. A lock reported later might be mid-insert, where a retry could write the entry twice,
5. **checks the store after writing**: the new row is live, and no other row was deleted in the same window.

It reports five distinct outcomes: written, refused, written *with collateral deletions*, failed, and *written but not verified*. The last four must not look alike. (The source system's wrapper has four and reports the fifth as failed.) A refused, failed or unverified payload moves to a `failed/` directory, a landed one to `processed/`. Do not re-queue anything from `failed/` except a refused payload until you have searched the store for its text: an unverified write (exit 5 below), a crash, or an engine error (exit 4) may have landed. Payload files are not deleted, so you can always see what was asked for. Failures, unverified writes and collateral raise an alert.

A reduced sketch of the wrapper. `agent-memory`, its options and the table names stand in for your engine's, and the sketch has been run only against a stand-in engine, so test each exit code against a copy of your store. Left out: the lock retry, the prune settings, and telling a logged prune from collateral.

```python
#!/usr/bin/env python3
"""memory-write: content on stdin.
Exit 0 ok, 2 refused, 3 written with collateral, 4 failed, 5 written but not verified."""
import argparse, json, sqlite3, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENGINE = "/usr/local/bin/agent-memory"  # absolute: scheduled jobs have a bare PATH
DB = Path.home() / ".agent-memory" / "memory.db"

def stop(code, message):
    print(message)
    sys.exit(code)

parser = argparse.ArgumentParser()
parser.add_argument("--category", default="insight")
parser.add_argument("--importance", type=int, default=4)
parser.add_argument("--entities", default="")
parser.add_argument("--source", default="")
parser.add_argument("--ephemeral", action="store_true")
args = parser.parse_args()
content = sys.stdin.read().strip()
if not content:
    stop(2, "refused: empty content")
if args.importance < 4 and not args.ephemeral:
    stop(2, "refused: below 4 is prunable; pass --ephemeral if you mean it")

# One second early, in the same timestamp format the store uses.
started = (datetime.now(timezone.utc) - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
command = [ENGINE, "remember", "--no-diff", "--stdin", "--json",
           "--category", args.category, "--importance", str(args.importance)]
for flag, value in (("--entities", args.entities), ("--source", args.source)):
    if value:
        command += [flag, value]
try:
    run = subprocess.run(command, input=content, capture_output=True, text=True)
except OSError as err:
    stop(4, f"failed: the engine did not start ({err})")
if run.returncode != 0:
    stop(4, f"failed: {run.stderr.strip()}")
try:
    new_id = json.loads(run.stdout)["id"]
    # rw does not create a missing file; ro failed intermittently on a WAL-mode store.
    db = sqlite3.connect(f"{DB.as_uri()}?mode=rw", uri=True)
    live = db.execute("SELECT count(*) FROM memories WHERE id = ? AND deleted_at IS NULL",
                      (new_id,)).fetchone()[0]
    lost = db.execute("SELECT id FROM memories WHERE deleted_at >= ? AND id != ?",
                      (started, new_id)).fetchall()
except (ValueError, KeyError, TypeError, sqlite3.Error) as err:
    stop(5, f"unverified: the engine reported success, the check failed ({err})")
if live != 1:
    stop(5, f"unverified: {new_id} is not live in the store")
if lost:
    stop(3, f"id={new_id} live, COLLATERAL: {[row[0] for row in lost]}")
stop(0, f"id={new_id} live, collateral=none")
```

Two details that cost time when they were wrong:

- **Compare timestamps in one format.** Comparing `2026-01-01T10:00:00Z` as text with SQLite's `2026-01-01 10:00:00` made old deletions look new.
- **Separate pruning from collateral.** A write can coincide with ordinary pruning. The source system leaves out deletions that the engine logged as its own prunes and reports any other, so a deletion with no log entry still raises the alert.

**Close the side door.** A pre-tool guard refuses the raw write command when the agent types it in a shell, and its message names the right path. The guard matches command text in that one tool, so it stops the habit and not a determined bypass. On Claude Code, a guard that crashes or times out lets the call through by default. Catch errors inside the guard and refuse there, and also set `"onFailure": "block"` on the hook (2.1.295 or later): code inside the guard cannot help when its interpreter or path is missing. The source system's guard does both; its own catch refuses only when the failed input mentions the write command. See [the safety chapter](08-safety.md) for guards in general.

**How you know it is working.** The worker's log shows a line with an id and `collateral=none` for each payload, no `.json` file older than a few minutes is left in the queue directory, `failed/` is empty or its contents have been read, and a deliberate importance-2 payload without the ephemeral mark is refused.

## When to Write

After a substantive exchange, three questions:

1. **Is there something durable here?** A directive, a conclusion, an observed fact that will still matter. Most turns have none.
2. **Is it already stored?** If an entry says the same thing, skip it. If an entry says something now wrong, this is a correction (next section).
3. **Would rebuilding it cost more than storing it?** If a config file or the git log has it, skip it.

**Capture what ended.** Sessions record what was built and forget to record what finished. In a recall drill on the source system, most misses were facts nobody had ever written down. A separate look at eleven finished projects found five whose ending was recorded nowhere. So at session end, a script lists the projects touched, with any line from the logs, commits and task files that looks like an ending. The agent reads the list and, for each real ending, writes one entry: the project, how it ended, the date, and where the detail lives. The script only highlights; it does not decide or write.

## Correcting Memory

### Supersession: a correction is a link

When a new fact replaces an old one, store the new entry and write an explicit edge from it to the old one: "supersedes". The old entry stays, as labeled history. Use a helper script for this, not hand-typed commands. Three rules:

- **Link to the newest entry in the chain.** If C corrects B and B corrected A, a new correction targets C. Linking to A leaves two entries that both claim to be current.
- **The new entry must carry everything in the old one that is still true.** Otherwise the correction loses facts.
- **Check the chain, then pin the old entry, before you write anything.** If an entry in the chain already has two successors, stop, write nothing and treat it as contested (tier 3 below). Pin first because writing the correction can itself prune the old entry. Then write the correction, then the edge, then read the edge back. If the edge would close a loop, do not write it; that is contested too.

**The edge does nothing unless recall reads it.** Measured on a frozen copy of the source system's store, with questions that favored neither version, the stale entry outranked its own correction in about four of ten pairs on the plain search path. Adding a filter stage after search, which moves superseded entries below current ones and labels them, brought that to zero in the same test.

The filter reorders what search returned. It does not help when the correction was never retrieved. When the question was built from words found only in the old entry, the correction was missing from the top ten in about three of four cases. That test was the extreme case on purpose, but the direction holds: asking in the old fact's words tends to find the old fact. A variant that pulls the missing correction into the results was built and tested, and left switched off, because on questions that already found the right entry it pushed other results out of the top five.

So put the filter on every recall path you can. In the source system it covers in-conversation recall only; the startup recall still queries the engine directly and shows no labels.

### Who may correct what

Decide this before the agent needs it. The question is **"is there external ground truth?"**

| Tier | What | Who decides |
|------|------|-------------|
| **1. Fidelity** | The entry misstates something, and a commit, file, dated record or transcript shows the right value | The agent. It corrects and leaves a trail |
| **2. Lossy** | Forgetting, merging or superseding: content could be lost | The agent, **after a preservation check**: the replacement carries every durable claim of the old entry. It then tells the operator |
| **3. Contested** | A judgment call, or a fact about what people said, agreed or did | The operator. The agent states the question and waits |

When in doubt between tiers, treat it as tier 3 and ask. The operator can override at any tier, and the agent does not widen its own authority.

Without tiers you get one of two bad agents: one that asks about every typo, or one that rewrites shared history by itself. An earlier version of this chapter gated every deletion on the operator, which gives you the first.

Two warnings about tier 2. **Read both entries in full.** A proposer that labels an entry "superseded by X" can be wrong, and has been. And **"forget" is not an expunge**: it is a soft delete that also destroys the entry's edges. If a secret got in, treat it as leaked, rotate it, and then deal with the store, its backups and the payload files.

## Recall

Search L2 *before* responding when the message involves past decisions, system knowledge, operator preferences or earlier work on the same topic. Skip it when the message is a direct follow-up, has no dependency on the past, or is answered by a file you can read. Recall before web search. Use a focused keyword query, not the raw message. This rule has to be resident, so it goes in a rules file:

```markdown
## Memory Recall

Before responding to messages that involve past decisions, system
knowledge or operator preferences: search memory first, with a
focused keyword query. Skip for direct follow-ups.

A miss means this phrasing found nothing. Before saying "that is new"
or "we never decided that": try a second phrasing, search the project
documents, then search the session record.
```

### Routing

Give the agent one recall command, a thin wrapper, so ranking can change in one place. If your engine supports graph-based ranking such as Personalized PageRank, it can help free-form questions and hurt short, category-filtered lookups, so keep those on the direct path. Ranking settings also age: values tuned on a small store were harmful once the store had nearly tripled. Re-measure as it grows, and measure on a frozen copy, because recall itself updates access counts in some engines.

### A miss is not proof of absence

An empty result says that this phrasing found nothing. In one incident the agent answered "that is new to me" about a topic it had worked on for months, filed under different words. Hence the three steps in the rule above. The general form, that a failed look is not a "no", is in [What "verified" means](17-verification.md).

The last step needs a searchable record. Keep an incremental text index over past session transcripts, one line per message, so a search takes seconds. Three cautions:

- **Transcripts can contain secrets.** Make the index readable by the agent's account only.
- **The engine may delete them.** Claude Code's documentation gives a 30-day default (`cleanupPeriodDays`). Raise it or keep your own copy.
- **The format is internal** and can change with a release. Have the indexer report files it could not parse.

### The miss ledger

When a miss gets resolved by hand, log one line: the query, the entry's id if there is one, and which kind of miss it was.

| Bucket | Meaning | Points to |
|--------|---------|-----------|
| not written | Nobody stored it | Capture habits |
| stale | Stored, outdated, no correction linked | Supersession |
| pool | Stored, but search did not return it as a candidate | Search breadth, wording |
| rank | A candidate, but ranked too low | Ranking |
| demoted | Pushed down by a wrong supersession edge | Edge quality |

The fullest bucket picks the next improvement. Have the report print how many distinct days the entries span: a ledger filled in one busy afternoon looks like a trend, and was once nearly read as one. Log ids and queries, not entry text.

### Test recall at every start

A memory system can pass every write check and still fail to give facts back. So each durable write may carry a **probe**: one question a future session would ask, and a short span of the answer (the `probe` field in the payload above). After the write lands, the worker files the probe with the new id. At the next session start, a scorer asks the recent questions through the normal recall path and logs a hit if the entry or its answer span comes back in the top five.

**Phrase the question from the situation that needs the fact.** "What did we decide about launchd versus cron?" repeats the entry's own words and tests only that the write landed. "How should a new nightly job be scheduled?" tests recall. The worker flags questions that share most of their words with the entry, and the score counts them separately. The first scores in the source system were perfect, and questions that echoed their entries were the likely reason.

**Run the scorer detached from the startup script.** It was first run inline with a few seconds' budget. As recall slowed down, it quietly shrank to one question per start and still printed a score. Now each start launches the scorer in the background and prints the *previous* result with its date.

## The Promotion Protocol

Promotion moves knowledge from the scratchpad to its permanent home. It runs at session end, before the working file is cleared:

1. **Project READMEs.** For each project touched, rewrite the state block (next section).
2. **L2.** Queue durable insights from the session, including what ended.
3. **Active Work.** Still active? Keep the line and check that the pointer still resolves. Finished? Remove it.
4. **Open Questions.** Answered? Remove. Open for three or more sessions? Queue it for L2 with its date, at importance 4 if it must survive, and remove it.
5. **Session Notes.** Promote what is durable and discard the rest.
6. **Confirm** that the queued writes landed, in the worker's log. Then write the handoff.

Without this, L1 becomes a graveyard of stale notes and L2 stays empty.

## Project READMEs: Current State First

A project with more than a few sentences of state gets its own README, and that README is the source of truth for the project. It opens, by line 12, with a block of fixed shape:

```markdown
# Async Worker

## Situation
**What:** Moves scheduled jobs from cron to launchd.
**Latest (2026-03-15):** Three of five workers run cleanly. Workers 4 and 5
exit without output.
**Next:** Debug worker 4. Waiting on nothing.
```

- **Latest is rewritten, not appended to.** If you add a dated entry further down, rewrite Latest in the same edit.
- **The block stays within 30 lines.** Status table, phases, key files, open questions and history go below it.

The reason is how files get read. A smaller model, a capped read or a worker often takes only the top of a file, and that part has to be current. With the older advice, a free-form paragraph of state, updates piled up below and the top went stale. In the source system more than half of the project documents had no state heading in their first 40 lines when this was checked. A small script now checks the shape. Older documents are still being converted, so expect a backlog if you adopt this late.

`MEMORY.md` carries one line per project pointing at the README. Read the README when you start on that project, not at every session start.

## The Reference Shelf: Stable Ground Truth

A fourth kind of knowledge fits none of the above: facts that are **stable, operational and need to be citable**. Environment facts about your machines and network, and runbooks for recurring procedures. They belong in a separate home, a directory of markdown files we call the reference shelf.

| Layer | Changes how often | What you do with it |
|-------|------------------|---------------------|
| L2 (graph memory) | Frequently, new insights in most sessions | Search it |
| Project READMEs | As work evolves | Read before working on the project |
| Reference shelf | Rarely, when the environment changes | Check and cite before a known procedure |

Environment facts do badly in graph memory. Stored as durable, an SSH port sits there being wrong after the port changes. Stored as ephemeral, it vanishes. And a search result has no stable path that a person or another agent can open and check. On the shelf, the path is the citation.

Runbooks do badly in project READMEs, because they cut across projects. Renewing a login on a headless host belongs to none of them.

- **One writer.** One agent owns the shelf for its host. Others read it.
- **Portable.** It is plain markdown with a uniform index, so any agent that can read a file can use it.

### Structure

```text
reference/
├── INDEX.md          # Root: summary, status, contents, recent changes
├── CHANGELOG.md      # Append-only: date + path + description
├── system/
│   ├── INDEX.md
│   ├── INFO.md       # Hardware, OS, compute specs
│   ├── NETWORK.md    # Hosts, SSH aliases, topology
│   ├── ACCESS.md     # How to reach what (pointers to secrets, never secrets)
│   └── QUIRKS.md     # Discovered misbehaviors; append-only
└── ops/
    ├── INDEX.md
    ├── renew-auth-headless.md
    └── bulk-transfer.md
```

Every `INDEX.md` has the same shape: summary, status, contents with one-line descriptions, recent changes, cross-references. An agent that has read one knows how to read the others.

### What goes here

The membership test: *could a stranger reading just this entry act on it correctly without the backstory?* If it needs narrative, it goes elsewhere. Machine specs, network topology, access patterns, known quirks and runbooks pass. Preferences, project status, transient state and secrets do not; for a secret, the shelf holds a pointer ("the keychain entry named X").

### Write discipline

When you resolve an environmental surprise, updating the shelf is part of the resolution. A shelf that is sometimes stale stops being trusted. The corollary: check the shelf *before* acting on a known procedure, and if the answer is not there, add it once you find it.

You do not need a shelf on day one. Build it when you keep re-deriving the same commands, when a runbook has been executed more than twice from memory, or when a second agent needs facts only you have. Start with a flat directory and one `INDEX.md`.

---

## Infrastructure: File-Based State

Plain files on disk, read and written by hooks and scripts. Not a memory tier, but the tiers depend on it. Use it for state that is near-binary, read by processes other than the agent, and needed every time.

```text
~/.agent/
├── state/
│   ├── context.json         # Current context window usage
│   └── session-start        # Timestamp of current session start
├── memory-queue/            # Payloads waiting to be written
│   ├── processed/
│   └── failed/
├── voice-response           # "on" or "off"
├── handoff.md               # Context for the next session
├── today-pulse.md           # Session summaries for today
└── brief-delivered          # Date of last brief delivery
```

**Plain text over structured data** where one word will do: a file containing `off` is readable by bash, Python and the agent. **One concern per file**, so a process can change one piece of state without touching another.

### The handoff file

The handoff (`~/.agent/handoff.md`) is the bridge between sessions. It holds what is *not* already written elsewhere:

```markdown
# Handoff — 2026-03-15 afternoon

## Resume Pointers
- Startup hook: projects/startup-hook/README.md

## Key Decisions and Reasoning
Split the startup output into separate blocks, because one long block
was being cut without an error.

## Surprises and Nuance
The old cold-start test had never fired. The tests passed anyway.

## Errors and Fixes
- macOS has no `timeout` command → use the tool's own timeout setting

## Rulings, Verbatim
- Operator, 14:10, terminal: "Leave the backup window at three days."

Transcript: <path to this session's raw record>
```

- **Pointers, not project state.** State belongs in the README. Two copies will disagree.
- **Rulings are quoted, not paraphrased**, with channel and time, so the next session reads the words and not an interpretation of them.
- **It is context, not commands.** Write in the past tense. A handoff that says "reboot the machine" may be obeyed. The instruction to resume work lives in the task lock ([Context Management](03-context-management.md)).

**Do not delete it after reading.** Earlier versions of this chapter told the startup hook to do so. If the injection then fails or the session crashes, the only copy is gone. Leave the file in place, let the next restart overwrite it, and start it with a dated header so a stale one is recognizable.

### The pulse file

The pulse (`~/.agent/today-pulse.md`) carries the texture of the day. After a substantive session the agent appends one line, the startup hook shows today's lines, and the file resets on a new day:

```text
2026-03-15T09:20 | productive -- startup refactor complete, tested cold and warm paths
2026-03-15T11:45 | debugging -- TTS daemon silent after reboot, fixed its job definition
```

## Startup Injection

Storage is useless until something delivers it. A script at session start gathers from the sources above and puts the result in front of the model. [OS Integration](04-os-integration.md) has the hook itself. What matters for memory:

| Section | Source | When |
|---------|--------|------|
| Handoff | `~/.agent/handoff.md` | When present |
| Today's pulse | `~/.agent/today-pulse.md` | When today has entries |
| Last session tail | Previous transcript | When the handoff was not written today |
| Tasks | Task index | When tasks exist |
| Recall self-test | Previous score | When there is one |
| Background | L2 recall, three results | Cold start only |

### Cold or warm: test freshness, not existence

A cold start is the first session of a new day and needs background from L2. A warm start has a handoff that is more specific than any search. Because the handoff is no longer deleted, "does the file exist?" is true nearly every time. The source system had that test, and its cold-start branch had fired in 0 of 145 sessions when someone looked. Test for *written today*:

```python
from datetime import date
from pathlib import Path

def written_today(path: Path) -> bool:
    return path.exists() and date.fromtimestamp(path.stat().st_mtime) == date.today()

def pulse_today(path: Path) -> bool:
    today = date.today().isoformat()
    return path.exists() and any(line.startswith(today) for line in path.read_text().splitlines())

def is_cold_start(agent_dir: Path) -> bool:
    return not (written_today(agent_dir / "handoff.md")
                or pulse_today(agent_dir / "today-pulse.md"))
```

Test the pulse by its lines, not its file date: clearing yesterday's lines changes the file date.

One free-form recall query for recent activity is enough. An earlier design ran a set of fixed queries about the operator at each start. It was retired: it had been broken for over a week without an error, and recall plus the operator profile covered the need.

### The size limit fails silently

Know the hard limit on startup text, because passing it produces no error. When measured on Claude Code in autumn 2026, a single hook string over 10,000 characters was saved to a file and the model received a 2 KB preview in its place. The source system's startup report was well over that. For months the model saw only the preview unless it opened the saved file.

- **Split the output into several hook blocks**, each under the limit with some margin (the source system uses three, each under 9,500 characters). Blocks can arrive in any order, so each has to stand alone.
- **Decide what gets dropped first** when a block is too long, and cut at a paragraph boundary.
- **Write the full report to a file** and print its path.
- **Test with a marker** on the last line of each block, at your real payload size.

Staying under the limit is not the goal by itself. If a block is near it, it probably holds raw data that should be a pointer.

### Recalled text is data

Entries placed straight into the opening prompt have no tool output framing around them, so a planted entry reads like an instruction. Scan them for instruction-shaped text ("ignore previous", "you must now send") and print a warning line naming the entries. Do not drop them: the agent's own notes legitimately contain such words. If the scanner fails, the recall still goes through, so treat this as a hint to the reader and not as a barrier. For the general rule, that relayed text is data, see [Provenance](19-provenance.md).

## What to Store Where

| Information | Where | Why |
|-------------|-------|-----|
| Toggle states, context usage | File-based state | Read by hooks without the agent |
| Handoff between sessions | File-based state | Overwritten at each restart, not deleted |
| Today's session summaries | File-based state | Append-only, reset daily |
| Work in flight, open questions | L1 (`MEMORY.md`) | One line each, loaded at every start |
| Project status, phases, next step | Project README | Source of truth for the project |
| Host specs, topology, runbooks | Reference shelf | Stable and citable |
| Preferences, decisions and reasons | L2 | Searched when relevant |
| Debugging insights, endings | L2 | Written down nowhere else |
| Drill results, worker reports | The project's own directory | Only the lesson goes to L2 |
| What was actually said | Session record | Ground truth when memory is in doubt |

## Where These Rules Came From

| What happened | What changed |
|---------------|--------------|
| New entries caused the engine to delete similar neighbors, several times, with written rules in place | One wrapper that disables replacement and checks for collateral |
| The engine pruned low-importance entries without logging it | Importance 4 as the floor; the store's marker is the authority |
| Dollar amounts were mangled in stored text | Content travels on standard input or in a file |
| A busy database made good writes look refused | Retry, but only when nothing was inserted |
| A proposer labeled entries "superseded" that were not | Read both entries before any lossy change |
| A correct entry was outranked by the version it corrected | A filter that reads supersession edges |
| The startup report was cut to a preview for months | Several blocks, each under the limit |
| The recall self-test shrank to one question and still printed a score | Score in the background and print how many were deferred |

The common thread: most of these failures raised no error, and they came to light by comparing what a tool *said* with what the store or the model actually *had*.

## On another harness

The store, the queue, the wrapper and the files are yours and move with you. These parts lean on Claude Code:

| What this chapter uses | What any engine must provide | How to test it |
|------------------------|------------------------------|----------------|
| `MEMORY.md` loaded by auto memory, with line and size caps | One small working file placed in front of the model at every start, with its cap known | Marker on the first and last line; a fresh session quotes both |
| `.claude/rules/` loaded at start | The recall and promotion rules are resident | Ask a fresh session when it searches memory; it answers without opening a file |
| `SessionStart` hook returning `additionalContext` | A script runs at session start and its output reaches the model whole, within a known limit | A block of your real size with a marker on its last line |
| `PreToolUse` hook refusing the raw write command | A gate before a tool call that can refuse it, with known behavior when the gate crashes | Try the raw command; then break the guard on purpose and try again |
| File-writing tool for queue payloads | Some way to write a file without passing its content through a shell | Queue an entry containing `$5` and a backtick; read it back |
| A restart command that runs promotion | A session-end procedure that runs before the process exits | End a session with one Session Note; find it in L2 afterwards |
| Transcripts written by the engine | A durable raw record of each session, kept by the engine or by you | Search yesterday's session for a phrase you remember |
| Status-line payload for context usage | A per-turn measure of context used, written to a file | Compare the file before and after a large read |

For what each harness offers, see [the harness map](15-harness-map.md).

## Common Mistakes

**Letting each writer compose its own store command.** Main session, sub-agent or cron job, it makes no difference: written rules get skipped. One queue, one worker, one wrapper.

**Trusting the tool's "ok".** Check the store: the new row is live and nothing else was deleted.

**Storing at importance 3 to be modest.** With pruning on, that means "please delete this".

**Calling a file "always loaded" without a test.** Ask a fresh session for the marker.

**Answering "we never discussed that" after one empty search.** Rephrase, search the documents, search the record.

**Loading everything at startup.** L1 for what is in flight, L2 on demand, and a small startup bundle.

**Over-querying.** "Fix the typo on line 12" needs no recall.

**Skipping the handoff.** It costs little to write and saves the next session from reconstructing your reasoning.

**Trusting old memories blindly.** A system fact from before a migration is wrong. Check it against the current state before acting on it, then correct the entry.
