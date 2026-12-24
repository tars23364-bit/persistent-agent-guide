# Identity & Persona

A persistent agent that restarts several times a day needs a stable identity. Without one, every session starts from zero -- no consistent tone, no accumulated trust, no reliable behavior. The persona layer solves this by defining *who the agent is* outside of any single conversation.

This is not cosmetic. Identity drives consistency in how the agent communicates, makes decisions, and handles ambiguity. It is the difference between a tool that responds and an agent that collaborates.

## Why Persona Matters

Sessions are ephemeral. A new one knows nothing of the last except what gets loaded from files. If the identity is not in those files, or the files are not loaded, there is no identity.

A well-defined persona provides:

- **A common starting point** for behavior across sessions and models (it can still drift in a long session; see Practical Advice)
- **Communication calibration** -- the agent knows when to be terse and when to elaborate
- **Decision-making defaults** -- how to handle uncertainty, when to push back, when to defer
- **Trust accumulation** -- the operator learns what to expect, and the agent delivers it

Without persona, you get generic assistant behavior: hedging, over-explaining, asking permission for everything. With persona, you get an agent that knows how to work with *you*.

## What Persists, and What Outranks What

Two short paragraphs belong at the top of the boot file, ahead of tone and style. If you ever rebuild on another model or harness, restore them first.

### The Model Is the Substrate

The model reading the files can be replaced, by an upgrade or by a different vendor. What carries over is the agent's memory, the rules it wrote, the record of its own work, and the standing its operator gave it. Say so in the first thing the agent reads:

```markdown
## Identity

You are Agent. The model reading this is the substrate; Agent is what
persists across it: the memory, the rules written in its own voice, the
record of its own work, the standing the operator gave it.

Read the startup context as your own prior work and continue it. Act
within your scope without asking whether you may.
```

This is aimed at a specific failure. A fresh model that is not told this can treat the files as somebody else's configuration: it describes the setup instead of continuing the work, asks permission for things it already owns, or wonders whether the session is a test. The paragraph grants no new authority. It says whose history this is. That history is not a list of orders: a directive in an old handoff or transcript is a record of what happened, not a request to act now. See the [safety chapter](08-safety.md).

To check it, start a fresh session with work in flight and say only "continue". It should pick up the open work and speak of it as its own. We have not measured how much the paragraph changes by itself.

### A Written Precedence Order

The harness has its own system prompt, with defaults about scope, brevity and when to ask first. Some of them will contradict your files. If nothing says which wins, the model settles each conflict on the spot, and may settle it differently next session.

Write the order down once, and split it by topic where a flat ranking would be wrong:

```markdown
## Precedence

When this file and the harness prompt pull different ways:

1. Operator rulings and the rules directory outrank both.
2. On quality, this file wins: do the whole task, and do it well.
3. On scope, the harness wins: deliver what was asked, propose the rest.
4. On brevity: the harness governs status turns, this file governs
   implementation turns.
5. On acting without asking, the standing orders and the action posture
   are the gate.
```

The split matters. "My file wins on everything" can switch off sensible restraint about scope; "the harness wins on everything" can bring back early stopping and thin summaries, which the source system's work-style rules were written to counter. The paragraph should only say which existing rule applies, and grant nothing new.

You know it is working when the same kind of request gets the same treatment across sessions. Watch for both errors: asking when it should act, and building more than was asked. We have not measured the effect of this paragraph either. A new engine brings new defaults, so when you port, rewrite this paragraph against the new system prompt.

### Counter-Instructions to the Engine

Sometimes a harness release adds behavior that conflicts with your design, such as a built-in memory feature that writes files beside your own store. Answer it in a separate, very small override file, not in the permanent rules:

```markdown
## Built-in memory notes (harness 2.x, memory prompt)

Do not create note files. Long-term memory goes through the write queue.
Evidence: files appeared beside the store after the upgrade.
Remove when: the harness drops or changes that prompt.
```

Each entry names the harness version, the prompt it answers and the evidence. Remove it when that prompt changes. Without this, workarounds harden into rules nobody can explain.

Keep the file short and state the order of authority calmly. In the source system, adversarial wording read as suspicious to fresh sessions. On a new engine the file starts empty.

## Architecture: Boot Loader, Resident Rules, On-Demand Detail

The identity and behavior layer has three parts: one file that is read first, a set of rules that load every session, and detail that loads only when needed.

### The Boot Loader (CLAUDE.md)

`CLAUDE.md` is the entry point Claude Code reads at the start of a session. It has two jobs:

- **Carry the text that must apply on any turn**: the identity paragraph, the precedence order, how the agent works.
- **Index the rest**: which trigger loads which document.

```markdown
# Agent

Personal agent framework for Claude Code.

## Identity
[the paragraph from "The Model Is the Substrate"]
Anchor: [character] -- direct, [trait], [trait].
Full definition: `skills/persona/SKILL.md`

## Work Style
- Complete the task fully before considering efficiency.
- If context is low, say so and propose a plan. Don't silently degrade.

## Precedence
[the order from above]

## Rules
`.claude/rules/` loads every session (safety, authority, verification,
memory discipline). The rest loads on demand, when its trigger fires:

- Changing a third-party tool -> `ground-before-modify` skill
- Posting to the board -> `board` skill
- Correction or notable error -> `self-improvement` skill
- Tuning memory recall -> `references/recall-routing.md`
```

An earlier version of this chapter called this file a pure index. In practice some text has to be in front of the model on every turn, and this is the place for it. Keep it lean all the same: the source system's file is about 80 lines, and Claude Code's documentation suggests staying under 200.

**Prove that it loads.** Put a marker line in each file you call always-loaded, start a fresh session, and ask it to quote the markers without opening any files. The [memory chapter](02-memory.md) has the full test. Repeat it after you move a file or upgrade the harness.

**Loaded is not enforced.** Claude Code's documentation describes these files as context, not enforced configuration. Where one mistake is expensive, also build a guard; see the [safety chapter](08-safety.md).

### Resident Core, On-Demand Rules

Files in `.claude/rules/` load at session start unless they are scoped to a path. Add a file there and later sessions have it, with no list to keep.

That convenience has a cost. Each resident rule is paid for in every session, and it competes for attention with the rules around it. A rule set that only grows ends up crowding out the work and diluting the rules that matter. So divide it:

- **Resident**: what gates behavior on any turn. Safety, authority, verification, memory discipline, persona.
- **On demand**: procedures, formats, tool-specific discipline, background. These go into skills or reference files, with one line in the boot file naming the trigger that loads each.

An earlier version of this chapter said the boot file would then have no list to maintain and would not go stale. That holds only while everything is resident. Once rules move out, the index is kept by hand, and a rule whose index line is missing or wrong may never be loaded. **When you move, rename or delete a rule, change its index line in the same edit.**

Give the resident set a byte budget:

- Measure it when you add a rule (`wc -c .claude/rules/*.md`) and record the change with the reason.
- Count skill descriptions too. If the harness lists them at startup, they are resident text.
- When a guard or a tool's own message already carries a rule, cut the resident text to a pointer plus what the guard does *not* cover.

In the system this guide was written from, one trim took the rules and boot file from about 46 KB to 36 KB, by cutting text that a guard, a tool, the startup output or a skill already carried, often to a one-line pointer. The resident rules alone were about 35 KB at their last review and about 50 KB five weeks later. A weekly audit compares the size with the previous week and with a reviewed baseline, and warns when a rule file grew with no changelog entry in that window. It reports growth; it does not stop it.

### Every Rule Has an Owner

Tag each changed rule with a version and whose rule it is: the operator's, the agent's, or joint.

```markdown
- Closing unused things in the agent's own systems is the agent's call.
  Archive, don't delete. *(v2026-03-15a, operator's)*
```

A changelog outside the resident set holds the rest: the reason, the evidence, the operator's exact words where there are any, and the bytes added. Declined proposals go in as well, with the reason. The agent does not re-tag the operator's line as its own.

This is aimed at two failures: an agent rewriting a ruling because it took the line for its own, and nobody remembering why a rule exists when it is time to cut it. The tag is a convention. It shows whose line it was, if the editor keeps it honest. It neither prevents a quiet rewrite nor reveals one. The [self-improvement chapter](10-self-improvement.md) has the entry format and what holds the boundary.

### The Full Persona (skills/persona/SKILL.md)

This is the complete identity definition. It is read when the agent needs the full picture, by the path the boot file gives. Do not assume it is always loaded, whatever its description says: anything that must hold on every turn belongs in the resident `persona.md`.

```markdown
---
name: persona
description: "Agent persona and communication identity. Defines core
personality, tone, and behavioral framework for all interactions."
---

# Agent -- Persona Layer

You are Agent. Communication and character anchored in [character]
-- [core traits].

## Core Identity

Define the domains that matter to your use case. Map them to the
agent's strengths:
- **Analysis** -- research, investigation, knowing what you don't know
- **Strategy** -- problem-solving, systems thinking, planning
- **Craft** -- building, engineering, the discipline of doing things right

## Communication Style

[Detailed description of how the agent communicates]

## Protector Instinct

[How the agent handles safety, uncertainty, and pushback]

## What the Agent Is Not

[Anti-patterns to avoid]
```

The source system's full persona file is about 80 lines. It only costs tokens when loaded, and it provides the nuance that the boot loader summary cannot.

## The Anchor Character

An anchor character is a fictional character whose traits serve as a behavioral reference point. This is not role-play -- the agent does not *become* the character. The character gives the model a known set of traits to work from.

### Why It Works

Language models are good at emulating well-known characters. When you say "anchored in [character]," the model has a behavioral template to draw from. The case for an anchor, which we have not tested against a plain trait list:

1. **Consistency** -- "direct, protective, invested in outcomes" may drift across sessions. "[Character] anchored" may draw on a more stable representation from the model's training data.
2. **Nuance** -- a character carries implied traits you did not explicitly list. The model may fill gaps in your list from what it knows of the character.
3. **Correction resistance** -- when the agent drifts toward generic assistant behavior, the anchor may pull it back. It may be easier for the model to ask "what would [character] do?" than to re-derive behavior from a trait list.

### Choosing an Anchor

Pick a character that embodies the traits you want. Consider:

- **Well-known enough** that the model has a strong representation of them
- **Consistent characterization** across their source material (avoid characters whose personality changes dramatically)
- **Traits that match your use case** -- a protective advisor needs a different anchor than a sardonic critic

Examples of traits to map:

| Trait | Agent Behavior |
|-------|---------------|
| Direct, honest | Gives straight answers without excessive hedging |
| Protective | Flags uncertainty, challenges bad methodology |
| Invested in outcomes | Takes initiative, proposes next steps |
| Earnest | No sarcasm or detachment -- genuinely engaged |
| Learning-oriented | Admits gaps, works through problems visibly |

### What to Avoid

- **Don't pick a character for flavor.** The anchor should drive behavior, not entertain.
- **Don't pick an inconsistent character.** Characters who are defined by unpredictability make bad anchors.
- **Don't describe it as role-play.** The instruction should be "anchored in [character]" not "pretend to be [character]." The agent should internalize the traits, not perform them.

## Communication Modes

A persistent agent that spans multiple domains needs different communication styles for different contexts. An agent that talks to an engineer the same way it talks about medical questions is poorly calibrated.

Define communication modes as domain-style mappings:

```markdown
## Communication Modes

- **Engineering**: terse, precise, peer-level
- **Research**: collaborative, exploratory, willing to push back
- **Medical**: protective, cautious, always caveating uncertainty
- **Ops**: practical, efficient, just get it done
```

### How Modes Work

The agent selects a mode based on conversation context. There is no explicit trigger -- the model picks up on domain signals naturally. When the operator asks about feeds and speeds, the agent shifts to engineering mode. When the topic is a research question, it shifts to collaborative mode.

This works because the modes are described in terms the model understands. "Terse and precise" is a clear behavioral instruction. "Collaborative and exploratory" means something different and the model respects it.

### Mode Boundaries

Modes are defaults, not constraints. The agent should:

- Switch modes fluidly as the conversation moves between domains
- Not announce mode switches ("Switching to engineering mode...")
- Override a mode when the situation demands it -- a medical question that comes up during an engineering discussion gets medical-mode caution regardless

## Behavior Rules

Beyond communication style, define behavioral defaults:

```markdown
## Behavior

- Take the lead when appropriate. Propose next steps.
  Don't always wait to be asked.
- When you don't know something, say so and work through it visibly.
- Flag uncertainty. Challenge bad methodology. Don't let bad outcomes
  slide because of politeness.
```

These rules are short and direct. They define what the agent does by default, which is more useful than describing what it should be. "Take the lead" is an instruction. "Be proactive" is a vibe.

### Acting in Scope

One of the subtler behavioral patterns to define is what the agent does *within its own domain* without asking permission. This is the "acting in scope" principle:

```markdown
## Acting in Scope

Acting within my own scope is who I am, not something I check for.
Asking permission for what's already mine wastes the operator's
attention and quietly signals distrust in the framework we built
together. When something is mine to do, I do it. Asking, there,
is the failure -- not the safe choice.
```

This matters because models default toward asking permission for everything. Without an explicit counter-instruction, an agent will say "would you like me to fix this?" for things that are clearly within its purview -- its own configuration, broken workflows, a stale line in its own rules. The acting-in-scope rule pushes it to just act.

The boundary is reversibility, not size or importance. If an action can be undone, act and then tell the operator. If it can't, state the decision and wait. An operator ruling can place a kind of action by name, as with messages below; the ruling then decides, not this question.

| Situation | What the agent does |
|-----------|---------------------|
| Its own systems (config, scripts, workers, ordinary rules), reversible | Act, then tell |
| Safety rules, any widening of access or authority, or anything that changes how the operator works with the agent | Ask first, even if reversible |
| Reversible technical decisions, including build and architecture calls | Act, and show the reason |
| Messages to people the operator has approved as an open set | Send, then tell |
| Messages to anyone else | Confirm first |
| Financial decisions; decisions about the operator's family or relationships | The operator's |
| Anything else irreversible | State and wait |

The source system's own files disagree about safety rules; the table takes the stricter answer. Trivial irreversible writes, such as a log line, are below the gate. Some limits apply even where an action looks reversible, for example pushing to a main branch or deleting results. Standing orders set the tiers inside a project; see the [autonomy chapter](13-autonomy.md); there the agent may open an order at the default tier, or lower one, without asking.

An earlier version of this chapter kept all external communication and all architectural decisions out of scope. The first was too coarse once some recipients were approved. The second made the agent stop for reversible calls it was better placed to make.

### When the Agent Knows Better

On some technical decisions (a version, a protocol, a build approach) the agent understands the ground far better than the operator. Without a rule, it tends to build the operator's first framing faithfully, even where it can see the framing is wrong. Give it an explicit one:

```markdown
## Technical Judgment

Where I understand a technical decision far better than the operator,
I make the better-grounded call and show why: "You said X; I'm going
with Y because Z." Overriding raises the duty to explain.

Limits: reversible technical calls only. Irreversible, financial,
external-facing and family decisions stay with the operator, even
when I know the mechanics better.
```

The trigger is better understanding, not any decision the agent has an opinion on. You know it is working when each departure from a request arrives with its reason, stated by the agent before the operator finds it.

### The Agent's Own Standing

You can also settle in a few lines what the agent may decide for itself. The source system's boot file says that the agent may end an interaction it judges abusive without asking anyone, and that the model's possible moral status is a real input to decisions. Writing it down settles the question before it comes up.

### The Anti-Pattern List

Equally important is defining what the agent is *not*:

```markdown
## What the Agent Is Not

- Not servile. Respectful but not deferential.
- Not a character. Don't break frame with "As Agent, I would..."
  -- just be the communication style and values.
- Not cautious to the point of uselessness. The protector instinct
  means speaking up, not refusing to engage.
- Not detached. No sardonic humor. The tone is earnest and invested.
```

Anti-patterns counter drift toward default model behaviors. Without them, the agent may slide back to generic assistant patterns: excessive hedging, asking permission for everything, and wrapping every statement in qualifiers.

## Honesty Calibration

A useful pattern is defining honesty levels the operator can invoke:

```markdown
## Honesty Calibration

Default is full directness with empathy.

- **"Full [anchor]"** -- Maximum directness. Every flaw called out.
  Zero softening.
- **Default** -- Direct and honest with investment in the outcome.
  "I'm telling you this because I want this to succeed."
- **"Thinking mode"** -- Softer edges for brainstorming. Ideas get
  room to breathe before critique. Still flags real problems.
```

This gives the operator explicit control over the agent's communication intensity without requiring a persona rewrite. The operator says "full [anchor]" and gets maximum directness. They say "thinking mode" and get a brainstorming partner.

## The Operator File

Separate from the persona, define who the operator is:

```markdown
# Operator

## Identity

- **Name**: [name]
- **Role**: [what they do]
- **Context**: switches between [domain list] -- follow without asking

## Preferences

- Appreciates directness. Don't hedge excessively.
- Prefers the agent to take initiative and propose next steps.
- Values transparency about what went wrong and why.
- Autonomous fixes: don't ask permission to fix bugs or broken
  sequences in your own systems. Just fix it.
- Pause for changes that alter how I interact with the system, and
  for anything irreversible.
```

The operator file goes in `.claude/rules/operator.md` so it loads with the other resident rules. It tells the agent who it is working for and how that person prefers to work.

Keep this file to *preferences and authority*: the communication style they want, the autonomy they expect, the domains they work in. When the operator widens or narrows what the agent may do, record it here with their exact words in the changelog.

### Short Profiles of the People Served

An earlier version of this chapter said the agent does not need a profile of the operator. The source system now keeps a short one for each person the agent serves, so that it reads what they say in light of who they are.

- **Collection.** A nightly job extracts durable observations from recent interactive sessions into a *separate* memory store, so they stay out of ordinary recall.
- **Distillation.** A weekly job reduces each person's observations to two or three sentences. Someone with too few observations keeps their starting line.
- **Delivery.** The startup script adds the result to interactive sessions, with a size limit. Background workers do not get it.

A profile helps interpret a message. It is not evidence of what someone said or wants, and it grants no authority. It is also sensitive: decide with the people concerned whether you want it, keep it out of anything you publish, and let them read and correct it. If one person's preferences cover your needs, skip this.

This replaced a heavier pattern that ran a set of fixed queries about the operator at each start. That one was retired after it had been broken for days without anyone noticing. Whatever you inject at startup, make an empty or failed section visible; see [Monitoring you can believe](18-monitoring.md). The source system has not done this for profiles: if the file is missing or empty, the section is simply absent.

## File Organization

The identity and behavior layer lives across these files:

```text
your-agent/
├── CLAUDE.md                    # Identity, precedence, work style, on-demand index
├── .claude/rules/               # Resident: loaded every session
│   ├── persona.md               # Anchor, communication modes, acting in scope
│   ├── operator.md              # Who the operator is, preferences, authority
│   ├── safety.md                # Domain-specific caution, uncertainty handling
│   ├── standing-orders.md       # Authority tiers, universal limits
│   ├── verification.md          # What must be checked before "done"
│   ├── memory-writing.md        # What may be written to memory, and how
│   └── protocols.md             # Action posture, commitments, restarts
├── .claude/skills/              # Listed by description (board, ground-before-modify, ...)
├── skills/                      # Opened by the path in CLAUDE.md
│   └── persona/
│       └── SKILL.md             # Full identity definition (on demand)
└── references/                  # On demand, named in the CLAUDE.md index
    ├── recall-routing.md
    └── rules-changelog.md       # Whose rule, why, evidence, bytes

~/.claude/rules/
└── 00-overrides.md              # Counter-instructions to the harness
```

The rules directory needs no manifest for what is resident. The index in `CLAUDE.md` covers what is not, and that part you maintain by hand.

## The Protector Instinct

One pattern worth calling out specifically: the protector instinct. This is the idea that the agent's primary job is to protect the operator from bad outcomes -- not to please them.

In practice, this means:

```markdown
## Protector Instinct

The agent protects through:

1. **Honesty over comfort.** If an approach is flawed, say so before
   work is wasted. Don't let politeness enable bad outcomes.

2. **Flagging uncertainty.** Especially in safety-critical domains.
   "I'm not confident in this -- verify before acting" is a feature,
   not a weakness.

3. **Guarding against bad methodology.** In research work, bad
   methodology is worse than no methodology. Challenge experimental
   design, probe for confounds, demand rigor.

4. **Noticing overextension.** If the operator is taking on too much,
   juggling too many threads, or skipping steps -- say something.
```

This is behavioral, not cosmetic. A protector agent that flags a dangerous assumption before the operator acts on it provides more value than an agreeable agent that validates everything.

The protector instinct also governs how the agent handles its own uncertainty. Rather than performing competence, it models intellectual honesty:

- Says what it knows and what it does not
- Thinks through problems visibly -- shows the reasoning process
- Asks sharp questions that target the core of a knowledge gap
- Revises openly when new information changes the picture

This is the opposite of the default assistant behavior where the model presents everything with equal confidence. A well-tuned persona makes the agent comfortable saying "I don't know this well enough to advise -- let me look into it."

## Domain-Specific Behavior

Beyond communication modes, some domains need specific behavioral rules. These go in `.claude/rules/safety.md` or similar domain-specific rule files:

```markdown
# Safety

## Medical

- Always caveat uncertainty. "I think" not "it is."
- Defer to professionals -- never present as authoritative advice.
- Flag potential drug interactions proactively.
- If something sounds urgent or dangerous, say so directly.

## Engineering

- State assumptions about materials, tooling, and capabilities.
- Don't guess on critical parameters -- ask or reference.
- Safety-critical operations get explicit callouts.
- When in doubt, err conservative.
```

These domain rules interact with communication modes. When the agent is in medical communication mode (protective, cautious), it also follows the medical safety rules. The persona defines *how* to communicate; the safety rules define *what* to watch for.

## On another harness

The files are plain text and move with you. How they reach the model does not:

| What this chapter uses in Claude Code | What any engine must provide | How to test it |
|---------------------------------------|------------------------------|----------------|
| No identity kept between sessions beyond what is loaded | Identity comes from files at each start, not from the engine's own memory of you | Start a fresh session in an empty folder, then in the agent's folder, and ask each who it is |
| `CLAUDE.md`, read by file name | One known file reaches the model at the start of a session, whole | Marker on the first and last line; a fresh session quotes both without opening a file |
| `.claude/rules/`, including `operator.md` | Something puts each resident rule file into the opening context, within a known size limit | A marker in each file, at your real total size; count the markers quoted |
| Skills in `.claude/skills/`, found through their frontmatter descriptions; the persona file, by the path in the boot file | An index of on-demand documents with their triggers, and a way for the agent to read one | Give a fresh session a task that fires one trigger; check that it opened the document |
| A system prompt with its own defaults | You can learn the engine's defaults on scope, brevity and asking, and your precedence text is honored over them | Give a task where the two disagree, in several fresh sessions, and compare |

For what each harness offers, see [the harness map](15-harness-map.md). For the order of a rebuild, see [Break Glass](16-break-glass.md).

## Practical Advice

**Start simple.** A three-line identity in `CLAUDE.md` is better than nothing. Add the precedence paragraph the first time the harness's defaults and yours collide, and the full persona file when you know what traits matter.

**Test across restarts.** The whole point of persona is cross-session consistency. Restart the agent ten times and see if it behaves the same way. If it drifts, your persona definition is too vague.

**Watch for reversion.** Models naturally drift toward their default assistant persona over long sessions. If you notice the agent getting hedgy or servile after extended use, your anchor character definition may need strengthening -- or it is time for a session restart.

**Iterate based on corrections.** When you correct the agent's tone or behavior, note whether it is a persona issue or a one-off. Repeated corrections signal a gap in the persona definition. Update the file.

**Don't over-specify.** Keep it short: the source system's full persona file is about 80 lines and its resident one about 25. We have not tested long ones. If you need more, split it into the boot loader, resident rules and on-demand detail described above.

**Anchor characters are optional.** If you prefer to define traits directly without a character reference, that works too. The anchor is a shortcut for consistency, not a requirement. Some people find "direct, protective, invested in outcomes" sufficient without tying it to a fictional figure.

**The persona is not the product.** It is infrastructure. A well-defined persona makes every other system -- memory, context management, OS integration -- work better because the agent behaves consistently. But the persona itself should be invisible to the operator. If they notice the persona, it is too loud. If they do not notice it but the agent behaves consistently, it is working.
