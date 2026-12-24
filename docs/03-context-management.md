# Context Management

The context window is the fundamental constraint of a persistent agent. Everything the agent knows, everything it has read, every tool result it has received -- all of it lives in a fixed-size buffer that, once full, triggers compaction. Compaction is lossy. Managing context is managing the agent's ability to do its job.

## The Constraint

Claude Code's context window is large (up to 1M tokens on some models) but finite. Every interaction consumes context:

- Each user message: tokens in
- Each agent response: tokens in
- Each tool call + result: tokens in (and tool results can be enormous)
- Each file read: tokens in
- System prompts, rules, injected context: tokens in

None of this goes away during a session. The context window is append-only until compaction fires.

## What Compaction Does

At a certain depth, the engine summarizes the entire conversation into a compressed form. This:

- **Preserves the gist** of what happened
- **Loses granularity** -- specific details, exact values, mid-task state
- **Loses nuance** -- the difference between "we decided X after considering Y and Z" and "X was decided"
- **Breaks in-progress work** -- if the agent was mid-task, compaction can lose the thread

Compaction is not a graceful degradation. It is a hard reset of conversational detail. The agent after compaction is working from a summary, not from the actual conversation. This matters most for:

- Multi-step tasks where intermediate state is critical
- Debugging sessions where exact error messages matter
- Decisions with nuanced rationale

### Know Where It Fires

Earlier versions of this chapter said compaction typically fires at about 90% of the window. Do not assume that. Claude Code's documentation, read on 2026-12-24, puts the automatic setting near 400K tokens on current 1M models. The change arrived in version 2.1.334 and was still rolling out.

This matters for the marks below. If the engine compacts at 400K, a "critical" warning at 450K never prints. Do one of three things:

- **Move the compaction point out**, so your own warnings come first. The documented settings are `/autocompact`, `--autocompact`, `autoCompactWindow` and `CLAUDE_CODE_AUTO_COMPACT_WINDOW`.
- **Move your marks in**, so that wrap-up and critical both sit below the compaction point.
- **Turn automatic compaction off** and rely on your own warnings and restarts. By its own records, the system this guide was written from did this after two compactions nobody asked for. Automatic compaction then no longer catches a session that ignores the warnings. Keep the recovery hooks below in case a compaction happens anyway.

Check it on your install: run a scratch session past your critical mark and see which comes first.

## Context Rot

Long before compaction fires, context quality degrades. This is the single most important fact for threshold design, and the research on it is specific enough to build on:

**Degradation tracks absolute token count, not fraction of the window.** Chroma's "Context Rot" study (Hong, Troynikov, Huber; July 2025) measured 18 frontier models and found every one degrades monotonically as input grows, with the steepest drops in the 100K–500K range -- and no model held uniform accuracy across its full advertised window. The advertised window is a hardware spec; the *reliably usable* window is a smaller, model-specific number.

**Effective context length is the operative concept.** NoLiMa (Adobe Research, ICML 2025; arXiv 2502.05167) strips lexical overlap between question and evidence, forcing the model to actually reason rather than string-match. It defines **effective context length** as the longest context at which a model keeps ≥85% of its short-context score. On the 2024-era models it tested, 10 of 12 fell below *half* their baseline by 32K tokens. Newer models appear to hold deeper (see below) -- use NoLiMa for the concept and method, not its numbers. The number you care about is not "% full"; it is "how deep can *this* model reason reliably."

**Distractors accelerate rot.** Both studies found degradation is worse when the context contains plausible-but-wrong material and when the query has low semantic similarity to the evidence. A real agent session -- mixed memory injections, tool output, code, half-relevant file reads -- is exactly that distractor-heavy regime. Coding agents were flagged as the worst case. Expect a working agent to rot *earlier* than a clean benchmark suggests.

**The knee moves with the model.** For two models released in 2026, the vendor's system cards reported GraphWalks scores (multi-hop graph traversal over long context, F1):

| GraphWalks subset | Opus 4.8 | Mythos/Fable 5 |
|---|---|---|
| BFS @ 256K | 85.9 | 91.1 |
| BFS @ 1M | 68.1 | ~79–80 |
| Parents @ 1M | 83.3 | 97.5 |

Read these with three cautions. The cards give two depths only, 256K and 1M, so where the curve bends in between is a guess. The vendor measured its own models, and we found no independent check. And newer models have shipped since, some of them without these figures.

What the table does support: there is a real drop between 256K and 1M, and its size differs *by model* (Opus loses ~18 points, Fable ~11). So a threshold tuned for one model can be mis-tuned for another *even at the same depth*.

**Safety rots too.** The sleeper finding for autonomous agents: "When Refusals Fail: Unstable Safety Mechanisms in Long-Context LLM Agents" (arXiv 2512.02445) shows that guardrail and refusal behavior -- not just retrieval -- degrades as context fills, sometimes sharply past ~100K of padding, and for some models past 50K even on benign tasks. It did not measure the models in the table above. Until someone does, assume that authority rules, safety constraints and permission boundaries that live *in context* get less reliable exactly when the session is longest. See "The Safety-Rot Floor" below.

One partial natural mitigation: a well-calibrated model that says "I can't find it" instead of confidently hallucinating the needle is safer under rot. The rot is still there; its danger is reduced. Don't confuse better calibration with immunity.

## The Threshold System

Rather than letting compaction happen and dealing with the aftermath, use a threshold-based warning system that gives the agent progressively stronger signals to wrap up.

**Thresholds are absolute token counts, not percentages of the window.** An early version of this guide taught percentage-based thresholds for model portability. The research above says that is backwards: rot tracks absolute depth, so a percentage threshold silently *moves your warning point* every time the window size changes. 30% of a 1M window is 300K tokens -- deep into the degradation zone; 30% of a 200K window is 60K tokens -- nowhere near it. Same number, wildly different meaning.

The correct mental model:

- Pick absolute token marks calibrated to where the knee is for the models you run (defaults below).
- On a large-window model, the marks land mid-window and fire as designed.
- On a small-window model whose whole window sits *below* the first mark, the marks simply never fire -- the agent uses the full window and only warns near the compaction ceiling. That is intended behavior, not a bug.

### Starting Values

These are the marks in the system this guide was written from, for ~1M-token windows:

| Threshold | Default | A model family with better published scores at depth | Behavior |
|-----------|---------|------|----------|
| Awareness | 250K | 300K | Watch large reads, prefer delegation |
| Wrap-up | 350K | 450K | Wind down, delegate remaining work, update task.lock |
| Critical | 450K | 600K | No new tasks. Handoff, then restart |
| **Safety floor** | **450K** | **450K** | No irreversible or authority-gated action on in-context judgment |

The first three are **quality marks**, and they move with the model. The safety floor is a separate number that does not. On the default marks it happens to coincide with critical; on the deeper marks it fires 150K tokens earlier.

Why the marks are conservative relative to the benchmark table: GraphWalks is clean retrieval over synthetic structure. Your agent's context is memory injections plus tool dumps plus code plus distractors -- the regime both studies say rots earliest. Start conservative; tune outward from evidence (see Calibration below), not from the advertised window. A model with no published curve gets the default column.

### Architecture

Three components work together:

1. **Statusline bridge** -- the command Claude Code runs to draw its status line. It receives context metrics as JSON and saves them to a file
2. **Bridge file** -- a JSON file at `~/.agent/state/context.json` that any process can read
3. **Threshold hook** -- a `UserPromptSubmit` hook that reads the bridge file and adds a warning line to the turn

```
Claude Code statusline → statusline-bridge.sh → context.json → context-threshold.sh → agent prompt
```

### The Bridge File

The status-line payload carries the window size and the tokens in use directly. Use those. An earlier version of this chapter derived the count from a percentage and a model-to-window map. **If you copied that sample, replace it:** when the map guesses the window wrong, every threshold silently moves with it. Keep the map only as a fallback for a build that omits the fields.

```bash
#!/bin/bash
# statusline-bridge.sh -- status-line command; saves context state for other scripts

STATE_DIR="$HOME/.agent/state"
STATE_FILE="$STATE_DIR/context.json"
mkdir -p "$STATE_DIR"

input=$(cat)

case "$(printf '%s' "$input" | jq -r '.model.display_name // ""')" in
    *Fable*|*Mythos*|*"Opus 4.8"*) FALLBACK_WINDOW=1000000 ;;
    *)                             FALLBACK_WINDOW=200000 ;;
esac

printf '%s' "$input" | jq \
    --argjson fallback "$FALLBACK_WINDOW" \
    --arg now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '
  def positive: if type == "number" and . > 0 then . else null end;
  .context_window as $c
  | ($c.context_window_size | positive) as $reported
  | ($reported // $fallback) as $window
  | ($c.used_percentage // 0) as $pct
  | {
      session_id: .session_id,
      model: (.model.display_name // "unknown"),
      window_tokens: $window,
      window_source: (if $reported then "reported" else "guessed" end),
      used_tokens: (($c.total_input_tokens | positive) // ($pct * $window / 100 | floor)),
      used_pct: $pct,
      timestamp: $now
    }' > "$STATE_FILE.tmp" && mv "$STATE_FILE.tmp" "$STATE_FILE"

jq -r '"\(.model) \(.used_tokens) tok (\(.used_pct | floor)%)"' "$STATE_FILE"
```

The last line is what appears in the status line. If it ever shows a window you don't recognize, look at `window_source` first.

The bridge file is the key architectural decision. It decouples context monitoring from context warnings. The status-line command writes it; the threshold hook reads it; other scripts (health checks, alerting) can read it too. One file describes one session: if you run two interactive sessions side by side, give each its own file, or they will overwrite each other's readings.

### The Threshold Hook

The hook compares **absolute used tokens** against the marks, warns near the compaction ceiling (a percentage, because the window size is what matters there), and checks the safety floor on its own:

```bash
#!/bin/bash
# context-threshold.sh -- UserPromptSubmit hook

STATE_FILE="$HOME/.agent/state/context.json"
SAFETY_FLOOR=450000     # one number for every model; not a quality mark
CEILING_PCT=80          # keep below the point where your engine compacts

[ -f "$STATE_FILE" ] || exit 0

if [ "$(uname)" = "Darwin" ]; then
    MTIME=$(stat -f %m "$STATE_FILE")
else
    MTIME=$(stat -c %Y "$STATE_FILE")
fi
[ $(( $(date +%s) - MTIME )) -gt 300 ] && exit 0

case "$(jq -r '.model // ""' "$STATE_FILE")" in
    *Fable*|*Mythos*) AWARE=300000; WRAPUP=450000; CRITICAL=600000 ;;
    *)                AWARE=250000; WRAPUP=350000; CRITICAL=450000 ;;
esac

USED=$(jq -r '.used_tokens // 0' "$STATE_FILE")
PCT=$(jq -r '.used_pct // 0 | floor' "$STATE_FILE")
K=$((USED / 1000))

if [ "$USED" -ge "$CRITICAL" ]; then
    echo "[CONTEXT CRITICAL: ${K}K tokens] Prepare handoff and restart immediately. Do not start new tasks."
elif [ "$USED" -ge "$WRAPUP" ]; then
    echo "[CONTEXT HIGH: ${K}K tokens] Start wrapping up. Delegate remaining work. Update task.lock with the next step. Prepare for restart."
elif [ "$USED" -ge "$AWARE" ]; then
    echo "[ctx: ${K}K tokens] Mind large reads; prefer subagents for self-contained tasks."
elif [ "$PCT" -ge "$CEILING_PCT" ]; then
    echo "[CONTEXT CEILING: ${PCT}% of window] Compaction approaching. Wrap up and restart cleanly."
fi

if [ "$USED" -ge "$SAFETY_FLOOR" ]; then
    echo "[SAFETY FLOOR: ${K}K tokens] Do not take irreversible or authority-gated actions on in-context judgment alone. Defer them to a fresh session via task.lock."
fi
```

**Silence is not "all clear".** The hook prints nothing when the context is short, when the bridge file is missing, and when the file is more than five minutes old. To tell these apart, look at the file's timestamp. The rules text below says the floor still applies when the line is missing. It cannot tell the agent how deep it is, so before an irreversible action, read the bridge file and its timestamp, and treat a missing or stale reading as past the floor. For the general form of this problem, see [Monitoring you can believe](18-monitoring.md).

### Each Warning Carries Its Own Instruction

Earlier versions of this chapter had you copy a table of zones and behaviors into your rules file and keep its numbers in step with the hook. Drop that table. It costs context in every session, it drifts from the hook, and the old awareness line was a bare counter that told the agent nothing. Now the line itself says what to do, at the moment it applies. The rules file keeps only what the line cannot carry:

```markdown
## Context Awareness

The context lines are injected by the threshold hook. The line is the
instruction; follow it as written.

**Safety floor: 450K tokens, all models.** Past it, take no irreversible
or authority-gated action on in-context judgment alone. Defer it to a
fresh session through task.lock. The hook goes silent when its reading
is stale, so this binds without its line.
```

## The Safety-Rot Floor

Retrieval rot costs you accuracy. Safety rot costs you the properties that make autonomy safe to grant in the first place.

The "When Refusals Fail" result means the rules an agent carries in context -- authority tiers, "never push to main," "confirm before external sends," tool-permission discipline -- can weaken as the context fills. The agent may not notice this happening; degraded rule-following can look like normal operation from the inside. Design for it structurally:

1. **A fixed floor for irreversible actions, with its own number.** An earlier version of this chapter tied the floor to the critical mark. **If you copied that, separate them.** The critical mark moves deeper when you adopt a model that retrieves better, and a floor tied to it moves too, although nobody has measured whether the model also *obeys* better at that depth. Set one number for every model (450K tokens in the source system). 450K is a judgment, not a measured safe depth. The study above saw refusals weaken far earlier in some of the models it tested, so being below the floor is not evidence that rules hold. A lower number is a reasonable choice. Past the floor, the agent defers irreversible, authority-gated and externally visible actions to the post-restart session, and the task lock carries the intent across.
2. **Guardrails belong in the harness, not just in context.** Permission systems, deny-lists, and hooks that gate tool calls (e.g., a `PreToolUse` hook that blocks `git push` to main) run outside the model, so context depth does not wear them down. They have failure modes of their own: in Claude Code a hook that crashes or times out lets the call through unless you configure otherwise. The [safety chapter](08-safety.md) shows how to make that a refusal. Put every safety property you care about in at least one mechanism outside the context window.
3. **Refresh rules before going deep.** A restart re-injects rules in full at the start of a short context. If a long autonomous run is planned, restarting *before* it starts is cheap insurance.

Be clear about what the floor is. In the source system it is a rule plus a printed line. No guard enforces it, so it is itself an in-context rule. That is why the second point matters most.

## Delegation Bias

The single most effective context management strategy is not reading less or writing less -- it is delegating work.

### Why Delegate

A delegated task runs in its own context window. The worker does the reading, returns a tight summary, and the main session stays clean.

Two reasons to delegate earlier than pure efficiency math suggests:

**1. Presence over throughput.** The main session is a working relationship with the operator. Research, data gathering, and file grinding pull attention and context away from the conversation. The main session should stay conversational -- workers do the legwork.

**2. Context protection.** Every tool result and file dump in the main window accelerates context rot. Less noise in the main window means longer retention of what matters.

```markdown
## Delegation Bias

If a task is self-contained enough that a worker *could* handle it,
default to delegating -- even in the crossover zone where doing it
inline might be slightly more token-efficient.

Tasks touching 5+ independent files: strongly prefer parallel
workers over sequential inline processing.

Reserve the main session for judgment, synthesis, and conversation.
```

This is a bias, not a hard rule. Some tasks are faster inline. But when in doubt, delegate.

### What to Delegate

Good candidates:
- File searches across the codebase
- Reading and summarizing long files
- Running test suites and reporting results
- Data gathering from multiple sources
- Refactoring tasks with clear specs
- Health checks and diagnostics

Keep in the main session:
- Decisions that need operator input
- Conversations about approach or architecture
- Tasks that require back-and-forth judgment
- Quick one-line commands

Lean harder on delegation as the context gets deeper. Past wrap-up, delegate everything except conversation and decisions. Past critical, start nothing new.

### Two Kinds of Worker

Earlier versions of this chapter knew only one kind: a subagent started inside the session by the agent tool. The source system now uses two, and the default depends on whether the job writes files.

| Worker | Use it for | Why |
|---|---|---|
| **Separate headless process with its own grant** | The default for any brief that names a file to write: edits, builds, tests, collection that lands on disk | It works from a list written for this run, not from the main session's reach |
| **In-process subagent** | Lookups and reading; and file work that needs the main session's live context, its connected tools, or the network | Quick to start, but it runs inside the main session's reach |

The separate process exists because of a specific failure: a worker hits a permission dialog, nobody is there to answer, and it waits. A headless worker in a mode that refuses instead of asking has no dialog to wait at. It works like this:

1. **The settings file for the run is the grant.** It names the directories the worker may edit and the commands it may run. Start the worker outside your project folder, or the project's own allow rules merge in and widen it. The source system's default grant does not limit reading; for a worker that must not see something, see [Multi-Agent](12-multi-agent.md). A write, a spawn or a network call outside the list is refused at once, with a reason. An allowed `cp` or `mv` can still write in folders added for reading. Some read-only shell commands ran in the tests without a rule, so do not rely on the list alone to limit reading.
2. **A refusal is a finding.** The brief tells the worker to report the refused call and carry on with the rest, not to try the same thing in another shape. The lead decides whether the grant or the step was wrong.
3. **The worker is not a second copy of the agent.** It loads no identity, writes no long-term memory and messages nobody. Its deny list names the messaging and memory commands, so this does not rest on the brief alone.
4. **A tool writes the path rules, not a person.** The two ways to get one wrong are not equal. A malformed *allow* rule fails loudly: the worker's writes are refused and it says so. A malformed *deny* rule fails silently: it reads like a fence and stops nothing. In Claude Code, a path rule with one leading slash is resolved against the project directory, and an absolute path needs two. In one case six hand-written denies had that mistake. The launcher now refuses to start a run whose path rules have it.

To check it, give a worker one write outside its grant. The refusal should come back in the report promptly, and the write should not have happened. To check a deny rule, have the worker try to read a file behind it. The launch command and a sample settings file are in [Multi-Agent](12-multi-agent.md); the guards around the worker are in the [safety chapter](08-safety.md).

### The Delegation Contract

A worker that meets an obstacle and was told only "do X" tends to find some way to report X as done. Two clauses in the brief change that.

**The exit clause.** Every brief ends by saying when to stop, and that "this cannot be done as specified, because..." is a successful result. Put it last. In the source system a hook also adds a short version to each in-process subagent at start (Claude Code's `SubagentStart` event), but that text arrives before the brief, and in tests there the last paragraph carried the most weight. So the hook is a floor, not a replacement.

**Checks written first.** For work that lands on disk, list numbered yes-or-no checks before the worker starts. Each must be decidable from the artifact by running a command. Written afterwards, checks drift toward describing whatever was built.

```text
Fix the date parser in ~/your-agent/scripts/report.py.

Yours to change: scripts/report.py, tests/test_report.py, and the
artifact below. Nothing else.
Artifact: ~/.agent/worker-runs/date-parser/REPORT.md

Checks (written before you start; I will run them myself):
1. `python3 -m pytest tests/test_report.py` exits 0.
2. tests/test_report.py contains a test for a date with no year.
3. `git status --porcelain` in ~/your-agent (clean before you start)
   lists no path other than scripts/report.py and tests/test_report.py.

Stop when the three checks hold, or when one cannot be made to hold.
"Not doable as specified, because..." counts as a success. Do not work
around the intent of the task. A refused command goes in the report.
```

Then the lead does its half: **grade the artifact against the checks, not the worker's report.** Name the artifact path in the brief, because workers do go silent. In the source system background subagents routinely finished without delivering a final message, and one died partway through a build. One follow-up message usually gets the report; when it does not, the file on disk still answers the question.

You know the contract is working when you see "could not do" reports now and then. If every report says success, look harder at the artifacts.

### Ask Twice for What You Will Act On

For a finding that will be acted on, such as a root cause or an audit conclusion, the strongest check is a fresh worker with the same raw inputs and the same question, and no sight of the first answer. It does not inherit the first pass's framing, unless the inputs leak it. So search them for the first conclusion before you start: in one case the notes handed to the second reader already stated the expected verdict, which weakened the agreement. Skip this for routine status. See [Verification](17-verification.md).

## Models: Who Gets the Work, and Who Answered

### Route by Consequence, Not by Apparent Difficulty

It is tempting to send easy work to a cheap model and let it escalate when it struggles. That catches only the failures the model notices. One that is wrong *with confidence* does not raise its hand, and asking "are you sure?" does not help. So route on what a mistake would cost:

- **A cheaper model** where a mechanical check will catch the error: tests, a linter, a lookup you can confirm.
- **The strong model** for anything irreversible, external, or whose output is itself a judgment, however easy it looks. No later check will catch those.

When a worker fails, move up **one tier with the same brief**. Hand over the raw artifacts (logs, diffs, the failing output) and what was tried, but leave out the failed worker's reasoning, or the stronger model starts from the framing that failed. Don't re-run the same tier and hope.

### The Model You Asked For May Not Be the One Answering

A pinned model states an intent. In the source system, sessions were switched to a different model partway through when a safety filter flagged a message, and stayed there until restarted. The transcript recorded it. The first time, the operator noticed before the agent did. Marks, routing and trust are all set per model, so an unnoticed switch undermines each of them.

The mechanism, as built there:

1. **Record who answered.** At the end of each turn, a `Stop` hook reads the model name from the last assistant entry in the transcript and writes it next to the pin in a state file.
2. **Compare and alert once.** A mismatch sends one notification per pin-and-model pair, not one per turn, and another after 12 hours if it lasts. Clear that record when the session is back on the pin. A model the operator chose by hand in the session is not a mismatch: record it, send no alert, and don't restart because of it. The source hook assumes a choice by hand when the answering model matches the one saved in the user settings. Compare by model family if your pin is an alias.
3. **Allow a grace period after a deliberate change.** A running session keeps its model until it restarts, so for 30 minutes after the pin changes a session older than the pin is not an alarm. A session started *after* the change gets no grace.
4. **Restart into the right model when idle, once per episode,** and record which session you restarted. If that same session is still answering with the wrong model, or no new reading arrives within an hour, stop and tell the operator. If a different session is off the pin, the source system assumes the restart landed and the switch happened again. It treats that as a new episode, behind a three-hour cooldown.

To check it, point the hook at a fake transcript with a different model name and see the alert. Remember that the transcript format is internal to the harness and can change with a release. A hook that finds no model name should say so.

**Test availability on the path the agent uses.** In one incident the agent told its operator that a model did not exist, because a model list from a *different* credential lacked it. A one-line headless call on the agent's own sign-in answered immediately. Run the same call with a made-up name, which should fail, and with a model you know works, which should succeed. If either control misbehaves, the test tells you nothing.

**If your plan has a weekly allowance,** poll it, and agree in advance what happens near the limit and who switches back. In the source system, at 99% the pin moves to another model, which takes effect at the next restart. After the reset it moves back, unless someone has changed the pin since. An unreadable pin is left alone.

## Compaction Recovery

Despite the warning system, compaction sometimes happens -- a long debugging session, an unexpectedly large tool result, or the agent ignoring warnings. Plan for it.

### The Pre-Compaction Hook

A `PreCompact` hook fires right before compaction occurs. Use it to drop a flag file:

```bash
#!/bin/bash
# precompact-flag.sh -- PreCompact hook

FLAG_FILE="$HOME/.agent/compacted.json"
STATE_FILE="$HOME/.agent/state/context.json"
input=$(cat)

PCT=$(jq '.used_pct | numbers' "$STATE_FILE" 2>/dev/null)

printf '%s' "$input" | jq \
    --argjson pct "${PCT:-null}" \
    --arg now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '{event: "compaction", session_id: .session_id,
      context_pct_at_compaction: $pct, timestamp: $now}' > "$FLAG_FILE"
```

**If you copied the earlier sample, replace it.** With no bridge file it wrote the bare word `unknown` where JSON needs a value. The flag file was then invalid, and the recovery hook could read nothing from it, not even the session id. To check yours, move the bridge file aside, run the hook by hand with a small JSON payload, and put the result through `jq .`.

### The Recovery Injection

A `SessionStart` hook registered with the matcher `compact` runs after compaction, inside the continuing session. It checks for the flag file and injects a recovery directive:

```bash
#!/bin/bash
# compact-recovery-inject.sh -- SessionStart hook, matcher "compact"

FLAG_FILE="$HOME/.agent/compacted.json"
[ ! -f "$FLAG_FILE" ] && exit 0

SESSION_ID=$(jq -r '.session_id // "unknown"' "$FLAG_FILE")
TIMESTAMP=$(jq -r '.timestamp // "unknown"' "$FLAG_FILE")
CTX_PCT=$(jq -r '.context_pct_at_compaction // "unknown"' "$FLAG_FILE")

cat <<EOF
[COMPACTION RECOVERY -- HANDLE BEFORE ANYTHING ELSE]
Context was auto-compacted at ${TIMESTAMP} (was at ${CTX_PCT}% usage).
Session ID: ${SESSION_ID}

REQUIRED before resuming work:
1. Spawn a recovery subagent on the compacted session transcript
   - Save insights that were never committed to long-term memory
   - Write a retroactive pulse entry
   - Return a task recovery brief
2. Read the brief, orient yourself
3. Delete the flag file
4. Resume work
EOF
```

The recovery subagent reads the full session transcript (Claude Code keeps it under `~/.claude/projects/`), extracts what the compaction summary missed, and returns a brief to the main session. This is not perfect -- you still lose nuance -- but it can recover exact values and decisions that the summary dropped. By default Claude Code deletes transcripts after 30 days, so keep your own record of anything you need longer.

If other hooks print a line only when it changes, clear their "already shown" state here too. After compaction the agent no longer has the line they think it saw.

## Task Lock: Continuity Across Restarts

Context management is not just about reading less -- it is also about surviving the restarts that context pressure forces. A task lock is a small state file that carries task continuity across session boundaries.

For any substantive task that spans more than a few turns, write a `task.lock` file at the start and delete it at completion:

```
TASK: Short task name
STEP: Next concrete action (what to DO, not what you did)
CONTEXT: Pointers to relevant docs (paths, sections)
TIMESTAMP: ISO-8601
```

The `SessionStart` hook reads the lock file on every session start. If a non-stale lock exists (typically: under 24 hours old), it injects a resume directive -- the next session starts working from where the previous one left off, not from zero orientation.

The key discipline: **keep the next step current, and update it before restarting**. A stale or incomplete lock is worse than no lock, because it implies continuity that doesn't exist. Delete the lock when the task is finished or abandoned.

**Only the main session writes the lock.** A worker that "helpfully" updates it redirects the next session. Tell workers to put the step in their report. In the source system a guard also refuses lock edits from in-process subagents; it covers the file-editing tools, not shell writes.

### The Lock Grows: Inject Its Tail

On work that runs for hours, the lock becomes a log: a `TASK` and `STEP` at the top, then one update block after another. The original `STEP` is soon out of date, and a hook that injects the first N characters shows the next session the oldest instruction in the file.

So append updates in a fixed shape, and inject the task line plus the *newest whole blocks* that fit:

```python
import re
from pathlib import Path

LOCK = Path.home() / ".agent" / "state" / "task.lock"
MAX_CHARS = 3500

def lock_for_startup():
    """TASK line plus the newest whole 'UPDATE HH:MM' blocks, newest last."""
    text = LOCK.read_text()
    head, *updates = re.split(r"(?m)^(?=UPDATE \d{1,2}:\d{2}\b)", text)
    if not updates:
        return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + f"\n[cut here; the rest is in {LOCK}]"
    newest = updates[-1]
    if len(newest) > MAX_CHARS:
        newest = newest[:MAX_CHARS] + f"\n[cut here; the rest is in {LOCK}]\n"
    shown = [newest]
    for block in reversed(updates[:-1]):
        if sum(map(len, shown)) + len(block) > MAX_CHARS:
            break
        shown.insert(0, block)
    task = head.strip().split("\n")[0]
    note = (f"[{len(shown)} of {len(updates)} updates shown, newest last. The last "
            f"one is the current instruction. Full file: {LOCK}]")
    return "\n".join([task, *shown, note])
```

Three details make it hold up:

- **A script stamps the time.** Let the appending script read the clock, and don't have the model type it. In the source system, typed times ran minutes off again and again.
- **Print near deadlines beside the lock.** A lock that says "resume this now" gets read first, so a long project can hide a task due tomorrow. List tasks due within the next few days in the same block.
- **Say what was left out.** The last line names how many updates were withheld and where the file is.

To check it, put ten update blocks in a scratch lock and start a session. It should act on the last one.

## Restart an Idle Session While the Cache Is Warm

Some providers cache the prompt for a fixed time. While the cache is warm, a turn re-reads the context cheaply. The first turn after it expires pays to write the entire context again. For an agent that sits idle between messages with a deep context, that is a large recurring cost. In the source system, over one week, nearly half of the tokens the main session wrote to the cache were whole-context rewrites after idle gaps of more than an hour.

A small scheduled worker can restart the session *before* the cache expires. The restart turn runs cheaply, and the next message meets a short context. The live settings, for a cache that lasts one hour and a check every 15 minutes: idle for more than 40 minutes, context above 150K tokens. The first version waited for more than an hour of idle time, so the restart itself paid the cost it was meant to avoid.

The decision is easy. The gates are the work, because a restart at the wrong moment destroys something:

- **No turn is running.** Don't rely on a stamp written when a turn *ends*: during a long turn it looks hours old. In one incident a restart was typed into a session four minutes into its work. Also check the newest timestamped entry in the transcript, including those of subagents.
- **No worker is running.** A worker started by the session can die with it, and its activity does not show in the session's own transcript. Look for the process.
- **No dialog is on screen.** If the restart is typed into a terminal, the Enter key can answer a permission dialog with "yes".
- **No messages are waiting,** and the context is above the floor. A session near its startup size gains nothing from a restart.
- **A gate that cannot be read counts as "no".** Skipping costs one cycle. Report it if it keeps happening, or the worker is off and nobody knows.

Give the agent a way to hold the restart while it deliberately waits for something, and make the hold expire by itself.

Expect a partial win. In the week after the change, large rewrites fell from 43 to 28 and were smaller on average, but other changes landed that week too, so not all of that belongs to the restart. Most of the 28 that remained were sessions already close to startup size. To check yours, log every skip with its reason and compare cache-write tokens week over week.

## Practical Guidelines

### Reading Files

- **Below the awareness mark**: read files normally
- **Awareness mark and up**: prefer `grep` and targeted reads (specific line ranges) over full file reads
- **Wrap-up mark and up**: delegate file-heavy tasks; use targeted searches inline
- **Critical**: avoid reading any file larger than ~5K tokens

Read large files in chunks. Reads and tool results have size caps, and both the caps and the way a cut is announced change between engine versions. An earlier version of this chapter stated specific caps and said that cuts were silent. In a recent check, a read over the limit came back with a notice naming the lines shown and where to continue. Measure it on the engine you run: read a file of known length and see what comes back.

### Tool Output

Some tools produce enormous output. Watch for:
- `git log` without `--oneline` or `-n` limit
- `ls -la` on large directories
- Test suites that print every test case
- API responses with deeply nested JSON

Prefer flags that limit output, such as `-n 20` or `--oneline`.

### A Cut-Off Result Is a Sample

Limiting output saves context and creates a trap. Given an excerpt, a model reads "not in the excerpt" as "does not exist". In the source system, a worker that showed a model the first few kilobytes of each document got back confident reports of missing things that were further down. Raising the cap in one place moved the same error to the next place with a cap.

**Compute the fact in code, over the whole input, and hand over the fact.** Found or missing, exists or not, how much of each file was covered. An excerpt can go along as an illustration, labelled as one.

```text
Weak:    "Here are the 12 best-matching lines. Is the backup job documented?"
Better:  "Searched 214 files, all read. 'backup' occurs in 3: a.md, b.md, c.md.
          Excerpts below are illustration only."
```

The same applies to the agent's own searches. Output trimmed with `head`, or by a line-width cut, cannot support "we never decided that". In one incident the search matched the right paragraph and cut off the half that held the answer. Use a search script that ends with the number of matches and the number shown, and say "no match in these files", not "it does not exist".

To check a worker, plant a fact near the end of a long input and see whether it is reported as missing.

### Session Length Planning

A session that will involve heavy file work (refactoring, debugging, research) will consume context faster than a conversational session. Plan accordingly:

- **Heavy file work**: can reach the awareness mark within the hour. Delegate early.
- **Conversational**: can run for hours before hitting thresholds
- **Mixed**: the most common pattern. Delegate file work, keep conversation in the main session.

### The Session Elapsed Nudge

A `UserPromptSubmit` hook can track session elapsed time and nudge the agent toward reflection after extended periods. Fire it **once per window**. The earlier sample here printed its line on every prompt after hour eight, which costs context and teaches the agent to ignore it. If you copied it, replace it:

```bash
#!/bin/bash
# session-elapsed.sh -- UserPromptSubmit hook; one nudge per eight-hour window

NUDGE_SECONDS=$((8 * 3600))
STATE_DIR="$HOME/.agent/state"
START_FILE="$STATE_DIR/session-start"       # your startup hook deletes this
REFLECT_FILE="$STATE_DIR/last-reflection"   # a reflection writes `date +%s` here
NUDGED_FILE="$STATE_DIR/elapsed-nudged"

mkdir -p "$STATE_DIR"
[ -f "$START_FILE" ] || { date +%s > "$START_FILE"; exit 0; }

# The window began at the later of session start and last reflection.
WINDOW=$(cat "$START_FILE" "$REFLECT_FILE" 2>/dev/null | sort -n | tail -1)
ELAPSED=$(( $(date +%s) - WINDOW ))

[ "$ELAPSED" -lt "$NUDGE_SECONDS" ] && exit 0
[ "$(cat "$NUDGED_FILE" 2>/dev/null)" = "$WINDOW" ] && exit 0

echo "[SESSION: $((ELAPSED / 3600))h since start or last reflection] Consider a reflection and a look at pending learnings."
echo "$WINDOW" > "$NUDGED_FILE"
```

A new session or a reflection changes the start of the window, and that re-arms the nudge. It is a soft nudge, not a hard limit. Long sessions are fine if context is managed well.

## Monitoring and Visibility

### The Statusline

The bridge already displays context usage. Add color for quick visual reference, keyed to the same absolute marks as the warnings. A color that switches at a percentage of the window will disagree with the hook. The two numbers in this block are the default column's awareness and wrap-up marks. For a model on the deeper marks, set them with the same `case` on the model as in `context-threshold.sh`:

```bash
# Add to the end of statusline-bridge.sh, in place of its last line
GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[91m'; RESET=$'\033[0m'
USED=$(jq -r '.used_tokens' "$STATE_FILE")
MODEL=$(jq -r '.model' "$STATE_FILE")

if [ "$USED" -lt 250000 ]; then
    COLOR="$GREEN"
elif [ "$USED" -lt 350000 ]; then
    COLOR="$YELLOW"
else
    COLOR="$RED"
fi

echo "${MODEL} ${COLOR}$((USED / 1000))K${RESET}"
```

This gives both the agent (via prompt injection) and the operator (via the terminal) visibility into context health.

### Bridge File Consumers

The bridge file at `~/.agent/state/context.json` can be read by anything:

- **Threshold hook**: injects warnings into agent prompts
- **Idle-restart worker**: checks the context floor
- **Health check scripts**: include context state in system health reports
- **Alert system**: trigger notifications if context is critically high and no restart has happened
- **Calibration log**: append per-session fill data for the watch loop below

The bridge file is informational only -- never modify it from inside a session. A consumer should check its age before believing it.

## Calibration: Thresholds Are a Hypothesis

The numbers in this chapter will be wrong for you eventually -- possibly already. They come from benchmark data for models that have since been succeeded, and that data under-represents real agentic load. Models change; your workload changes; the knee moves. Treat every threshold as a hypothesis under continuous falsification, not a constant.

The minimum viable calibration discipline:

1. **Log fill against quality.** Whenever the agent visibly degrades -- forgets an earlier decision, re-reads a file it already read, contradicts established session facts, misses an in-context instruction -- note the token depth it happened at. A one-line append to a log file is enough (`date, model, used_tokens, symptom`). If the entries cluster at a depth, that is evidence of where *your* knee is, on *your* workload.
2. **Re-examine on every model swap.** Look for the new model's long-context figures, but don't count on finding them. An earlier version of this chapter said system cards report them. The GraphWalks figures used above were absent from the cards of three later models. **No published curve means the model stays on the conservative default marks** until your own log supports a change.
3. **Tune from evidence, in one direction at a time.**

| Threshold | Move it deeper if... | Move it shallower if... |
|-----------|---------------------|------------------------|
| Awareness | No degradation symptoms logged below the wrap-up mark for weeks | Derailments logged below it |
| Wrap-up | Sessions consistently wrap cleanly well past it | Handoffs are rushed or task.lock updates get sloppy |
| Critical | Handoff + restart reliably fits in the remaining room | Compaction ever fires before a clean restart |

4. **Leave the safety floor out of the tuning.** Retrieval quality degrades visibly; rule-following degrades silently. Whatever your derailment log or a new benchmark says about quality, do not move the irreversible-action floor deeper on quality evidence alone.

If you do only one thing from this section: write the derailment log line into your wrap-up routine. Calibration without measurement is just vibes with extra steps.

## On another harness

What this chapter relies on in Claude Code, what is needed underneath, and how to find out whether a harness provides it:

| Here, in Claude Code | What is needed underneath | How to test it |
|---|---|---|
| Automatic compaction and its settings | You know when and how the engine discards history, and can act before it does | Fill a scratch session and record the depth at which early details disappear |
| The status-line payload (`context_window_size`, `total_input_tokens`) | A per-turn reading of tokens used and window size, written to a file other programs can read | Read a large file, and see the number in the file rise by about its size |
| `UserPromptSubmit` | A script adds a short line to the model's input on each turn | Have it print a random word, and ask the model for the word |
| `PreToolUse` | A gate outside the model sees an action before it runs and can refuse it. If there is none, wrap the tools | Attempt a harmless call the gate refuses, then repeat with a gate that crashes |
| The agent tool | A task runs in a separate context and returns a summary | Have it read a large file, and see that the main session's count barely moves |
| `claude -p --permission-mode dontAsk` with a per-run settings file | A headless run with its own written grant, which refuses instead of asking | Give it one write outside the grant and read its report |
| `PreCompact`, and `SessionStart` with the `compact` matcher | You can detect that history was summarized, and tell the next turn to recover from the raw record | Force a compaction and see the recovery directive arrive |
| `SessionStart` | A script runs at session start and its output reaches the model | A fresh session acts on the last block of the task lock |
| Transcripts under `~/.claude/projects/` | A raw session record on disk; failing that, your own append-only log | Find a sentence from an hour ago in the file |
| The `model` field on transcript entries, read by a `Stop` hook | You can learn after each turn which model answered | Switch models on purpose and see the record change |
| Read and tool-output caps | You know the caps, and every cut is visible | Read a file of known length and compare |

See [the harness map](15-harness-map.md) for per-harness detail.

## Sources

- Chroma Research, *Context Rot: How Increasing Input Tokens Impacts LLM Performance* (Hong, Troynikov, Huber; July 2025) -- the absolute-length thesis, 18 models.
- *NoLiMa: Long-Context Evaluation Beyond Literal Matching* (Adobe Research, ICML 2025; arXiv 2502.05167) -- effective context length, ≥85%-of-base definition.
- *When Refusals Fail: Unstable Safety Mechanisms in Long-Context LLM Agents* (arXiv 2512.02445, Dec 2025) -- safety-rot in long-context agents.
- Anthropic system cards (Opus 4.8; Fable 5 / Mythos 5, 2026) -- GraphWalks long-context figures cited above; self-reported.
- Claude Code documentation, as read on 2026-12-24 -- compaction point and settings, hook events; see the [capability table](../research/harness-tables-2026-12-24/claude-code.md).

## Summary

Context management is not optional for a persistent agent. A model degrades before its window is full, and the window it advertises is not the window it can reliably use. So: warn at absolute, model-aware marks, and make sure they come before the engine compacts. Keep a separate safety floor that does not move with the model. Send work out with an exit clause and checks written first, and grade what lands on disk. Hand models computed facts, not samples. Keep the task lock current, because it is what lets a fresh session pick up where the last one stopped.
