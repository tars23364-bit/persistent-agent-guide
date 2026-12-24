---
name: devils-advocate
description: "Run a structured adversarial review of a proposal before
committing. Trigger on an explicit command (/da, 'red team this', 'stress test
this', 'challenge this') or suggest it proactively before high-stakes,
hard-to-reverse, or suspiciously-clean decisions."
---

# Devil's Advocate Protocol

<!-- Claude Code mechanism: skill frontmatter (the description triggers loading), and role files
     in .claude/agents/ whose `tools` line limits what a helper can call. -->

The most expensive mistakes are the ones you were excited about. This skill
forces a proposal through a structured debate before you commit: one sub-agent
builds the strongest possible case *for* it, a second sub-agent (running with
the [anti-sycophancy](anti-sycophancy.md) directive) is *forbidden from agreeing*
and tears it apart, and the main agent synthesizes the tension for you to
decide. The value is the forced dissent — a single agent reasoning alone tends to
rationalize; a role that is forbidden to agree makes that harder.

## When to Suggest It

Before the operator asks, consider suggesting the protocol when you detect:

- **High stakes** — money, hard-to-reverse architecture, research methodology.
- **Fast agreement** — you agreed without meaningful pushback.
- **No obvious downsides** — a clean plan is suspicious, not reassuring.
- **Operator enthusiasm** — excitement is the number-one blind spot.
- **Irreversibility** — choices that are expensive or impossible to undo.

Suggest it as an offer, not a gate: *"This feels like a devil's-advocate moment
— want me to run the debate before we commit?"* Don't suggest it on routine
tasks or work already in motion.

## Workflow

### 1. Generate a neutral briefing

Write a briefing file (e.g. `~/.agent/debates/briefing-{timestamp}.md`) stating
the proposal, context and constraints, the operator's current position and
reasoning, supporting evidence, known risks, and the files worth reviewing.
Keep it factual — don't bias it toward either side.

### 2. Spawn the Advocate

Define the role once, in a file, with an explicit tool list
(`.claude/agents/da-advocate.md`):

```text
---
name: da-advocate
description: Builds the strongest case FOR a proposal from a briefing file. Read-only.
tools: Read, Glob, Grep
model: opus
---

You are the ADVOCATE in a devil's advocate debate. Read the briefing and the files it
names, and argue FOR the proposal. Your case goes straight to an adversary, so a claim
you cannot support will be the first thing attacked. Where the evidence is thin, say so.

Report, then stop:
1. Core argument
2. Supporting evidence, from the files themselves
3. Likely objections and your answers
4. Confidence: HIGH / MEDIUM / LOW
```

Spawn it with only the topic and the briefing's path. It has no write tool, so **the
main session files its report word for word**.

### 3. Spawn the Adversary

A second role file with the same tool list and the anti-sycophancy directive in its
text. Give it both the briefing and the Advocate's case. Hard constraints:

- It **must** argue against the proposal and is **forbidden** from concluding it's correct.
- It **must** name the single most dangerous *unstated* assumption.
- It **must** propose at least one concrete alternative or modification.
- It must not soften its dissent.

But: finding a flaw is not the same as killing the idea. Require it to
distinguish "this is wrong" from "this is right but fragile *here*." The main
session files this report word for word too.

### 4. Synthesize

Compile a result: a verdict (PROCEED / PROCEED WITH MODIFICATIONS / RECONSIDER /
STOP), one-paragraph summaries of each side, the strongest flaw, the unstated
assumption, the alternative proposed, the key unresolved tension, and the
agent's own assessment of what matters most. **Present the tension; do not make
the decision for the operator.**

### 5. (Optional) Feed the learnings loop

If the Adversary surfaced a genuine flaw that wasn't previously considered, log
it to your self-improvement / learnings store. If the stakes are high and the
Advocate's case did *not* hold up, offer to package the debate for an
independent external review.

## Design Notes

- **The tool list is the restriction, not a sentence and not a mode.** An earlier
  version of this template told you to spawn both roles in "plan mode". In the source
  system that setting turned out to be ignored: helpers inherited the parent's
  permissions, so both roles could have written files. If you copied it, move the limit
  into the role files. To check: ask each role to list its tools. You should see the
  three above and nothing that writes or runs commands. That covers the tool list only;
  it does not show that no other route exists.
- **A new role file may not be callable at once.** In one case it took about nine
  minutes to appear in a running session. The roles also resolve only from inside the
  project folder that holds them.
- **Never weaken the Adversary's no-agreement constraint.** The moment it's
  allowed to conclude "actually this is fine," the protocol collapses back into
  the single-agent rationalization it exists to prevent.
- **It costs two sub-agent windows.** Reserve it for decisions that warrant the
  spend; don't run it on routine work.
- **Respect a decision already made.** If the operator says "skip it, I've
  decided," stop.
