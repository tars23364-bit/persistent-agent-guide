# Skills

A persistent agent that operates across multiple domains needs structured
knowledge -- not dumped into one massive prompt, but organized so the right
knowledge loads at the right time. Skills are the mechanism for this: packaged
expertise that the agent loads on demand.

This chapter covers skill files, what should be loaded all the time and what
should not, slash commands, role files and briefs for helpers, and how skills
relate to rules and memory.

If you copied an earlier version of this chapter, change three things:

- **It sent too much into the always-loaded rules.** "Every session should know
  this" is not a good enough test. Use the tiers under "The Resident Budget".
- **It relied on "plan mode" to keep helper agents from writing.** In the system
  this guide was written from, that setting turned out to be ignored, and the
  helpers could write all along. Use role files with a tool list.
- **It put commands in a top-level `commands/` folder** and left out the link that
  makes this work. Claude Code reads `.claude/commands/`. In the source system that
  is a symlink to the top-level folder.

## What Is a Skill

A skill is a markdown file containing domain-specific knowledge, behavior
rules, and communication calibration for a particular area. Skills are not
code -- they're structured instructions that shape how the agent operates.

There are two flavors, and they reach the model differently:

- **Domain skills** (`skills/`) -- deep expertise files. Your boot file lists
  them, and the agent opens one when the conversation enters its domain.
- **Operational skills** (`.claude/skills/`) -- how to do a specific task: CLI
  conventions, tool protocols, service workflows. Claude Code lists their
  descriptions to the model, and the body loads when the model or the operator
  invokes the skill.

Example structure of a skill file:

```markdown
---
name: home-automation
description: "Smart home devices, routines, and integrations. Trigger when the user discusses lights, thermostats, sensors, automations, or any home control topic."
---

# Home Automation -- Smart Home Knowledge

The operator understands the basics well but relies on the agent for
debugging automations and integrating new devices.

## Platform Context

- **Hub:** Home Assistant in Docker
- **Protocol:** Zigbee (via Zigbee2MQTT), some Wi-Fi devices
- **Automations:** YAML-based, triggered by time/presence/sensor

## Communication Calibration

Explain non-obvious concepts (like Zigbee mesh health or automation
race conditions) but don't over-explain basic networking or Docker.

Exception: anything involving mains wiring. Always defer to a
licensed electrician.

## Key References

- references/device-inventory.md -- load to find a device or its ID
- references/automation-patterns.md -- load when writing an automation

## Safety

- Don't assume a device is in a known state -- query first
- Automations that control locks or garage doors need confirmation
- When debugging, disable automations before manual testing
```

### Anatomy of a Skill File

1. **YAML frontmatter** -- `name` and `description`. The description is the
   most consequential field: it is what the model reads when deciding whether to
   load the rest. Write it as a trigger condition, not a prose summary.

2. **Domain knowledge** -- equipment, terminology, active projects.

3. **Communication calibration** -- how the agent should talk when this skill
   is active. Terse and peer-level for expert domains, protective and precise
   for safety-critical ones, collaborative for shared territory.

4. **Safety rules** -- what to flag, what not to guess on, when to defer.

5. **References** -- pointers to supplemental docs, each with the condition for
   loading it.

### Writing the Description

```yaml
---
name: vault
description: "Store and look up credentials in the system keychain. Use whenever a task needs a secret, asks to store/rotate/find a password or API key, mentions keychain, or when a credential is found in plaintext on disk and needs to be secured."
---
```

- **List triggers.** Use the words the operator uses and the situations the agent
  will be in, including the ones where nobody asks for the skill by name.
- **Put a hard limit in the description** when the skill has one ("checkout is
  never automated"). It is then in view before the body loads.
- **Keep everything else in the body.** Descriptions are in context whether or not
  the skill is used, so they count against the budget below.

Matching is the model's judgment, not a rule engine. A skill can fail to load when
it was needed. Test each trigger in a fresh session with a sentence you would
really say, and check that the skill loaded.

## The Resident Budget

Text that loads at every start is resident. Each fresh session pays for it again,
and so does each worker and scheduled run that loads the same files. It also
competes for attention with the rules around it. So sort rules into three tiers:

| Tier | What belongs there | Where it lives |
|---|---|---|
| **Resident** | Safety, authority, identity, and the checks that apply on any turn | `.claude/rules/`, whole |
| **Slim** | A rule that must hold on any turn but carries a long manual | The rule stays in `.claude/rules/`; the manual moves to `references/` |
| **On demand** | A rule with a recognizable trigger: voice work, posting to a board, changing a third-party tool | A skill or a reference, plus one index line |

**Keep an index line for each thing that moved.** The boot file names the trigger
and the place to go. That line is the part of the rule that stays resident.
Without it, a moved rule is a file that nobody opens.

**Don't thin safety text to save space.** Take the savings from manuals, formats
and procedures.

**Move in phases, and be ready to move back:**

1. List each rule file with its size and its tier.
2. Find every script that starts a headless session and relies on a rule you are
   about to move. Put that rule in the script's own prompt.
3. Move the pure on-demand files first, as one commit. Split the slim ones second,
   as another. Either can then be reverted alone.
4. In a fresh session, say something that should fire each trigger and check that
   the right file loads.
5. For at least a week, log each time a moved rule was needed and not loaded. The
   first miss sends that rule back to resident.

In the system this guide was written from, one such move cut the resident rules by
an estimated 65 percent, and no miss was logged in the week that followed. That
shows that none was noticed, not that none happened.

It did not stay small. A baseline measured later was about 35 KB, and a little over
five weeks after that the rules stood at about 50 KB. More than a third of that was
one file, a list of learned pitfalls that had been deliberately kept whole. A diet
is not a budget. You also need something that weighs the result.

### Weigh It Weekly

A scheduled script measures the resident set, compares it with last week and with
a reviewed baseline, and reports. The core is two numbers:

```bash
# Bytes of always-loaded rules, then bytes of skill descriptions
cat .claude/rules/*.md | wc -c
grep -h '^description:' .claude/skills/*/SKILL.md | wc -c
```

The second count reads one line per skill, so keep each description on one line or
it will be undercounted. In the source system the audit counts both skill folders: 37
descriptions, about 12 KB, a third of the size of the rules at the time. Only those in
`.claude/skills/` are listed by Claude Code itself, so the command above gives a smaller
number.

Have the script report four things:

- growth since last week and since the baseline,
- a rule file that grew with no dated entry in your rules changelog,
- a rule file that disappeared,
- the failures logged since the last run.

The last one is for judgment. For each logged failure, ask which resident rule was
supposed to prevent it. You cannot read off disk which rules are earning their
space, because nobody logs the times a rule worked. You can see which ones leak. **A
rule that keeps being broken needs a mechanism (a hook, a guard, a wrapper), not more
words.**

The script reports and does not edit or block, so growth stops only if somebody acts
on the report. To check that it works, add a line to a rule file without a
changelog entry and run it: it should name the file and say that the entry is missing.
Then add another line, plus a changelog entry about a different file, and run it again.
The source system's version accepts any entry dated since the last run, so there the
unexplained change passes as explained. Match entries to files if you can.

## The Boot Loader Pattern

You can't load every skill at startup. The solution is a boot loader: a slim file
that says what exists and when to load it. In Claude Code that is the project's
`CLAUDE.md`. It carries:

1. A short identity statement and a pointer to the full persona
2. The index of on-demand rules, each with its trigger
3. The list of domain skills
4. Where things live

```markdown
# Your Agent

Personal agent framework. [One-line identity description.]
Full definition: `skills/persona/SKILL.md`

## Rules

`.claude/rules/` loads every session: safety, authority, identity,
verification. The rest loads when its trigger fires:

- Voice, speech or wake-word work -> `voice-ops` skill
- Creating or closing a task -> `task-files` skill
- Correction or notable error -> `self-improvement` skill
- Installing or changing a third-party tool -> `ground-before-modify` skill
- Restart and relay detail -> `references/protocols-manual.md`

## Domain skills (open the file when the topic comes up)

- `skills/woodworking/SKILL.md` -- joinery, finishes, shop tools
- `skills/medical/SKILL.md` -- symptoms, medications, lab results
- `skills/ops/SKILL.md` -- system administration
```

The [identity chapter](01-identity.md) covers what else belongs in this file.

### What Auto-Loads vs What Doesn't

| Text | When it reaches the model |
|---|---|
| `CLAUDE.md` | At every start |
| `.claude/rules/*.md` | At every start, unless a file is scoped to a path |
| Descriptions of the skills in `.claude/skills/` | At every start. The bodies are not loaded |
| Body of an operational skill | When the model or the operator invokes it |
| `skills/*/SKILL.md` | When the agent opens the file, because the boot file told it to |
| `references/*.md` | When a skill, a command or the boot file sends the agent there |

This holds for a normal start. `claude -p --bare` skips `CLAUDE.md` and skills, and the
documentation says it is to become the default for `-p` in a future release. Check what
your scheduled runs load, rule files included, with a marker line.

Loaded is not the same as still there. Text that was read on demand can be lost when
a long conversation is compacted. The next section deals with that.

### Load Once, Point Again

A command you run many times a day should not carry its full rules each time. In the
source system, two message-queue commands of 4 to 5 KB each had been pasted into one
conversation 36 times, and made up about a tenth of its context.

Split such a command in two:

- **The stub**, a few hundred bytes. It says what the command does, and ends: "If you
  cannot see the rules for this command in context, read `references/…` before
  acting."
- **The full rules**, in a reference file that is read once.

A hook on `UserPromptSubmit` decides when "once" is over. It prints a one-line
pointer the first time the command runs in a session, after a compaction, or when the
command has not run for an hour. Otherwise it prints nothing.

```python
#!/usr/bin/env python3
"""UserPromptSubmit hook: point at a command's full rules when context may have lost them."""
import json
import os
import pathlib
import sys
import time

STATE_DIR = pathlib.Path.home() / ".agent" / "state"
SEEN = STATE_DIR / "rules-pointer.json"
COMPACTED = STATE_DIR / "compacted"      # touched by a PreCompact hook
RULES = {"inbox": "references/inbox-rules.md"}
STALE_AFTER = 60 * 60


def main():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.load(sys.stdin)
    prompt = (payload.get("prompt") or "").strip()
    command = prompt[1:].split()[0] if prompt.startswith("/") and prompt[1:].strip() else ""
    if command not in RULES:
        return
    try:
        seen = json.loads(SEEN.read_text())
    except (OSError, ValueError):
        seen = {}
    if not isinstance(seen, dict) or not all(isinstance(t, (int, float)) for t in seen.values()):
        seen = {}
    key = f"{payload.get('session_id')}:{command}"
    now, last = time.time(), seen.get(key, 0)
    compacted = COMPACTED.stat().st_mtime if COMPACTED.exists() else 0
    if compacted > last or now - last > STALE_AFTER:
        print(f"[rules for /{command}: read {RULES[command]} before acting]")
    seen[key] = now
    seen = {k: t for k, t in seen.items() if now - t < 7 * 86400}
    tmp = SEEN.with_suffix(".tmp")
    tmp.write_text(json.dumps(seen))
    os.replace(tmp, SEEN)


try:
    main()
except Exception:
    pass
```

The `PreCompact` hook is one command:
`mkdir -p ~/.agent/state && touch ~/.agent/state/compacted`. Register both in
`.claude/settings.json`.

This hook is a reminder, not a guard, so it stays silent on an error and the prompt goes
through. That is why the stub carries its own fallback line. If the state file is lost,
the pointer prints again, which costs one extra read.

To check it, run the command twice: the pointer appears the first time and not the
second. Then compact and run it again: the pointer is back.

## Directory Structure

```text
your-agent/
├── CLAUDE.md                      # Boot loader
├── skills/                        # Domain knowledge (opened by topic)
│   ├── persona/SKILL.md
│   ├── woodworking/
│   │   ├── SKILL.md
│   │   └── reference/             # Loaded only when needed
│   │       ├── shop-tools.md
│   │       └── finish-notes.md
│   ├── medical/SKILL.md
│   └── ops/SKILL.md
├── references/                    # Manuals that rules, commands and skills point to
├── commands/                      # Slash commands (linked from .claude/)
└── .claude/
    ├── rules/                     # Resident
    ├── skills/                    # Operational skills (listed by description)
    │   ├── vault/SKILL.md
    │   ├── reminders-cli/SKILL.md
    │   └── google-cli/SKILL.md
    ├── agents/                    # Role files for helpers
    └── commands -> ../commands    # Symlink
```

### Operational Skill Patterns

Operational skills are less about expertise and more about *how to operate* a
tool or service correctly. They capture:

- Exact CLI syntax with working examples
- Gotchas that aren't obvious from docs (discovered through use)
- Hard rules that must not be bypassed
- Output format conventions

A credential skill, for example, holds the exact `security` command syntax for the
keychain, the rule that secrets don't appear in chat or synced messages, and the
rotation workflow. It's procedural, not encyclopedic.

### Skills That Stop Before the Commit

Some skills touch money, forms or other people: filling a cart, preparing a
timesheet, drafting an email. Build these to do everything except the last action.
The agent opens the page, fills it in, says what it filled and where the values came
from, and stops. The operator presses the button.

- **Name the stopping point** for each task: Submit, Send, Pay. The agent stops there
  even if the page changed or the button looks harmless.
- **Everything before that point must be inert.** If a step in the middle notifies
  somebody or saves on the server, the task can't be staged. Remind the operator
  instead.
- **Doing nothing is safe.** If the operator walks away, nothing is sent.
- **Put the boundary in the description**, so the model sees it even when the body
  is not loaded.

This is still an instruction. Where the action goes through a tool you can deny, deny
it as well. The [safety chapter](08-safety.md) covers guards. To check a new skill, run it
to its stopping point with the operator watching, and confirm that nothing arrived on
the other side.

## Slash Commands

A slash command is a named procedure defined in a markdown file:

```text
commands/
├── status.md    # /status  -- system health check
├── restart.md   # /restart -- clean restart with handoff
├── brief.md     # /brief   -- morning briefing
├── inbox.md     # /inbox   -- process message queue
└── reflect.md   # /reflect -- reflection cycle
```

Claude Code looks for them in `.claude/commands/`. If you prefer to keep them at the
top level of the repository, link the folder:

```bash
# From the repository root, when .claude/commands does not exist yet
ln -s ../commands .claude/commands
```

Then type `/status` in a fresh session. If the command is unknown, the link is missing
or points to the wrong place.

### Command File Structure

```markdown
---
description: "Quick health check on the agent's environment and services."
---

# /status -- System Status

Check and report:

- Working directory and git status
- Disk space on primary volumes
- Message watchers: running, and when each last did something
- MCP servers: configured and reachable

Output one short dashboard. No prose. If a check could not run, say
"could not check", not "ok".
```

This is a declarative pattern: you describe the behavior, and the agent carries it
out. The last line matters: see
[Monitoring you can believe](18-monitoring.md).

### Commands vs Skills

Claude Code's documentation now treats custom commands as a form of skill, and the
older folder still works. The difference that remains is mostly how you use them.

| | Domain skills | Operational skills | Commands |
|---|-----------|-----------|----------|
| **Location** | `skills/` | `.claude/skills/` | `.claude/commands/`, or a folder it links to |
| **Purpose** | Domain expertise | Tool/service procedures | A named procedure |
| **Who starts it** | The agent, on topic | The agent, on the description; or the operator, by name | The operator; a script; or the agent, if the command has a description |
| **How long it holds** | Until its text leaves the context | Until its text leaves the context | One run, unless it sets a mode for the session |
| **Examples** | Woodworking, medical reference | Credentials, CLI patterns | Status check, restart, directness mode |

Two corrections to the earlier version of this table:

- **People are not the only ones who start commands.** In the source system a message
  watcher types one when a message arrives, and the agent is told to start the scout
  command unasked before it installs something from outside. So write a command file to be
  safe when nobody is watching. Text typed into a terminal by a script has its own
  hazards; see the [relay chapter](06-async-relay.md).
- **Loaded text does not reliably last for the session.** Neither does a mode that a
  command switched on. After a compaction, load it again.

A command can use a skill. A `/brief` command might load calendar data and present it
in the style the persona skill defines.

## Role Files: Limit Helpers by Tool List

A helper agent that was told in prose not to write can still write. Restrict it with a
file that lists exactly the tools it may use. In Claude Code these live in
`.claude/agents/`:

```text
---
name: reviewer
description: Reads a proposal and the files it names, and reports problems. Read-only.
tools: Read, Glob, Grep
model: opus
---

You are the REVIEWER. Read the proposal and every file it names.
You have no write tool; your report is the deliverable, and the main
session files it.

Report, then stop:
1. The most serious problem
2. The assumption the proposal depends on
3. A concrete alternative
```

A tool that is not on the list is not offered to the helper, so there is nothing to
call. The failure this prevents is a real one. The source system asked for "plan mode"
when it started its reviewers, the parameter was ignored, the helpers inherited the
parent's permissions, and both had write access behind a sentence that said they did
not.

- **Leave out the write and shell tools for roles that only reason.** The main session
  saves their report word for word.
- **Keep the role's text in the role file only.** The prompt that starts it carries the
  case, not a second copy of the rules that will drift.
- **Probe a new role.** Start it and ask it to list its tools. You should see your list
  and nothing else, including no tool for finding other tools. This tells you what the
  role is offered. It does not show that no other route to a write exists.
- **Allow for a delay.** In one case a new role file took about nine minutes to become
  callable in a session that was already running. Project role files also resolve only from
  inside the project.

## A Standing Brief for Workers

Workers that do write need a different limit: a shared understanding of what is theirs.
Without it, a worker tidies something that belonged to someone else. In one incident a
helper stashed uncommitted work to get a clean baseline, and five files went back to
their old state for over a minute.

Write one short document that each worker gets. It says:

- **What is yours:** the paths the lead names, and nothing else.
- **What is shared:** the rest of the repository, the state directory, memory, other
  machines. If the task needs a change there, stop and report it.
- **What done means:** completed as specified, or reported as not doable with the
  reason. Both are successful outcomes. A file exists only if you checked it on disk.
- **A refusal is a finding.** Record the refused call and don't look for another way to
  the same effect.

Then let each task brief add **numbered yes/no checks, written before the work starts**,
each decidable by a command run on the result, and end with when to stop. The lead runs
the checks on the files and does not grade the report. See
[What "verified" means](17-verification.md) for why.

Get the standing brief to workers by more than one route, because one can fail
quietly. The source system uses four. For workers started as separate headless sessions,
the launcher reads the brief from the skill file and puts it in the prompt. For helpers
inside the session: a skill preloaded by the worker's role file, a copy of the same text
embedded in that file, and a `SubagentStart` hook that adds a one-paragraph floor to each
helper. The copy exists because the preload turned out
not to reach helpers started in one particular way.

The copy brought its own problem. A script generates it and has a check mode, but we
found nothing that runs the check, and the copy had fallen several sections behind its
source. **If you generate a copy, schedule the comparison too.** To test delivery, ask a
fresh worker to quote a line from the newest section of the brief.

The [multi-agent chapter](12-multi-agent.md) covers when to use helpers at all.

## The Persona Skill

The persona is split. A brief version in `.claude/rules/persona.md` is resident: the
identity anchor, the communication modes, the core behavior. The full definition in
`skills/persona/SKILL.md` is read when needed: detailed calibration per domain,
the protector instinct, learning behavior, and what the agent is not.

For most interactions the resident version is enough. Anything that must hold on
every turn belongs there, because the full skill may not be loaded.

## Building Your Own Skills

**Pick a coherent domain.** "Building things" is too broad. "Drying times for one
wood finish" is reference data, not a skill. "Woodworking" is about right: a clear
domain with its own communication needs.

**Define communication calibration.** The most valuable part of a skill often isn't
the facts, since the model already knows many of them. It's how to talk about this
domain with your operator:

- Is the operator an expert here? (Be terse, peer-level)
- Is this shared territory? (Be collaborative, push back)
- Is the operator a novice? (Be educational, thorough)
- Is this safety-critical? (Be protective, explicit about uncertainty)

**Capture the stable context.** Equipment, long-running projects, known preferences
("imperial units for cabinet work"), and pointers to references. Day-to-day state
belongs in [memory](02-memory.md).

**Set safety boundaries.** Say what the agent must not guess on, which assumptions it
must state, and when to defer to a professional.

### Template

```markdown
---
name: your-domain
description: "The domain in a few words. Trigger on [topics, terms, situations]. [Hard limit, if there is one.]"
---

# Domain Name -- Knowledge & Reference

[One paragraph: what this domain is and the operator's level in it.]

## Context

- **Tools/Equipment:** [relevant items]
- **Active Projects:** [long-running work in this domain]
- **Key Terminology:** [terms the operator uses]

## Communication Calibration

[Expert peer? Collaborative partner? Protective advisor?]

## Key Knowledge

[Facts and patterns the agent should know. Don't dump a textbook.]

## References

- `references/some-doc.md` -- [when to load it]

## Safety

- [What not to guess on]
- [When to defer]
```

## Building Skills From Research

When the agent needs to learn a new technical domain (an API, a protocol, a
tool), the temptation is to have a subagent research the topic and produce a
complete skill file. The result looks authoritative but lacks the operational
knowledge that makes a good skill trustworthy.

A good skill file is *earned*. It knows which finish blotches on which wood
because someone ruined a table top. It knows which package manager works because
someone tried the wrong one first. A subagent reading official documentation
cannot supply that.

### The Split: Reference Docs vs Skill Files

**Tier 1: Automated reference docs.** A subagent researches the domain and
produces a reference document -- API surfaces, function signatures, code
examples, known limitations. Save it to `references/`. This can be checked against
the source, and it saves researching the same thing again next session.

**Tier 2: Scaffold skill files.** The same subagent produces a *skeleton* skill
file with frontmatter, section headers, and a brief overview. The operational
sections -- gotchas, communication calibration, domain-specific patterns -- are
left as placeholders. Mark it explicitly:

```yaml
---
name: some-domain
status: scaffold
description: "Domain API integration. Built from research, not experience yet."
last-verified: 2026-03-19
---
```

The skill file fills in as the operator actually uses the domain with the agent.
Don't collapse that progression into a single subagent call.

### Why This Matters

The distinction is about **source of authority**. A reference doc's authority
comes from the upstream documentation. A skill file's authority comes from
experience. If you mix them, the agent starts treating summarized documentation
as hard-won operational knowledge, and the quality bar silently erodes.

Automate the reference docs. Earn the skill files.

## Skills, Rules, and Memory: When to Use What

| System | In context | Content |
|--------|-----------|---------|
| **Rules** (`.claude/rules/`) | Every session | Safety, authority, identity, per-turn checks |
| **Domain skills** (`skills/`) | On topic | Domain expertise, communication calibration |
| **Operational skills** (`.claude/skills/`) | Description at every start, body on trigger | Tool and service procedures |
| **References** (`references/`) | When something points there | Manuals, formats, background |
| **Memory** | Recalled by query | Decisions, preferences, facts, context |

### Decision Tree

**1. "Is it a specific fact, decision or passing state?"**
- Yes -> Memory

**2. "Could breaking it on any turn do harm, with no warning sign beforehand?"**
(safety, authority, identity, per-turn checks)
- Yes -> Resident rule. If it has a long manual, move the manual to a reference

**3. "Is there a recognizable moment when it applies?"**
- A tool or a procedure -> Operational skill, plus an index line in the boot file
- A subject -> Domain skill, plus an index line
- One step of something that already has a skill -> Reference, named in that skill

**4. "Has it been broken more than once although it was loaded?"**
- Yes -> Build a mechanism: a hook, a guard, a wrapper

### Example: Operator Prefers Imperial Units

This preference affects the woodworking domain specifically:
- **Not in rules** -- it's domain-specific, and it has a clear trigger
- **In the woodworking skill** -- "use imperial units for dimensions"
- **Also in memory** -- so the agent can recall it even if the skill isn't loaded

The overlap between skills and memory is intentional. Skills capture stable
patterns; memory captures the specific instances.

## Multi-Skill Sessions

The operator may switch domains mid-conversation. The agent should notice the shift
from context, load the relevant skill if it isn't in view, and adjust its style without
announcing it ("I'm now switching to medical mode").

Skills stack. A woodworking question that involves a dangerous cut brings in both the
woodworking skill and the resident safety rules.

## Worked Examples: Behavioral Skills

Most skills are domain knowledge: what the agent knows about *your* workshop, *your*
medical history, *your* codebase. Those don't generalize. But a handful are
*behavioral*. They encode how the agent should reason, and those travel well. Four are
included as starter templates in `templates/skills/`. Copy each to
`.claude/skills/<name>/SKILL.md` and put its description on one line; it can then be
started by name. Each exists to counter a specific failure mode.

### Anti-Sycophancy ([`anti-sycophancy.md`](../templates/skills/anti-sycophancy.md))

A switch that turns off softening and turns on direct, calibrated assessment:
correct errors immediately, say "I don't know," challenge flawed premises, match
confidence to certainty, stop when done. **Failure mode it counters:**
instruction-tuned models drift toward agreement, and an agent that agrees with
everything launders your bad ideas back to you with a confident tone. Making it an
explicit *mode* keeps directness available without making every routine exchange
abrasive. It is a mode held only by text in context, so switch it on again after a
compaction.

### Devil's Advocate ([`devils-advocate.md`](../templates/skills/devils-advocate.md))

A structured debate before a high-stakes commit: one helper builds the strongest case
*for* a proposal, a second one (running with the anti-sycophancy directive and
**forbidden from agreeing**) attacks it, and the main agent sets out the tension for
you to decide. **Failure mode it counters:** a single agent reasoning alone tends to
rationalize, especially when you're excited about the idea. The hard rule is that the
adversary may not conclude "actually this is fine". It should still separate "this is
wrong" from "this is right but fragile here". Both roles are role files with read tools
only, as described above.

### Quarantine Scout ([`quarantine-scout.md`](../templates/skills/quarantine-scout.md))

Untrusted content (a repo, a package, a URL) is fetched and examined in containers, and a
*different, local* model writes a report on it. A model from another vendor audits that
report. The report stays sealed by file permissions until the audit passes. The source
system makes two exceptions: if the auditor cannot run, or if its result is inconclusive,
the report may be read with that caveat, and nothing is added to the trust list.
A report with a hostile verdict stays sealed whatever the audit says.
The stricter choice is to unseal only on a pass.
For a web page, the agent may then also get the rendered text, but only after a
clean verdict, full coverage, a passed audit and a mechanical check for hidden text addressed to a
reader or an AI. **Failure mode it counters:** an agent with real authority is a
prompt-injection target, and the moment it reads a hostile README that payload is in its
context.

An earlier version called these layers independent barriers. That was too generous. On
one planted hostile page, the model's verdict and the audit each failed at least once.
The mechanical check for hidden text was the only layer that held in every run. Keep the
layers, and do not lean on the two that are models. The hidden-text check sees only
hidden text, and one page is a reason to have it, not a measure of it. What does reach
the agent is still data; see [Provenance](19-provenance.md).

### Session Continuity ([`session-continuity.md`](../templates/skills/session-continuity.md))

Three artifacts at three timescales that make a restart cheap: a **task lock** (the
next concrete step, so a session that dies mid-task can be resumed), a **handoff**
(pointers, the *why* behind decisions, and surprises, in past tense, for the next session
and the operator), and an optional **pulse** (one-line same-day texture). **Failure mode
it counters:** a persistent agent restarts often, and without this discipline a restart
is a cold start that quietly kills long-running work.

They compose: the debate's adversary runs with anti-sycophancy active, the debate and
the scout both rest on a reviewer that is kept away from what it could damage, and
continuity carries work across the restart that clears a full context.

## Scaling Considerations

An earlier version said that a personal agent needs only a handful of skills and none
of this section. The system this guide was written from is a personal agent, and it has
grown to about 30 operational skills plus a smaller set of domain skills. What to watch
at that size:

- **Description weight.** This is the cost that grows with each new skill. Weigh it as
  above, and shorten a description before you delete a useful skill.
- **Overlapping triggers.** Two skills that answer to the same phrase compete. Say in
  each description when to use the other one.
- **One home per fact.** When a skill and a rule both carry a procedure, they drift.
  Keep it in one and point from the other.
- **History.** Keep skills in version control, so a change that made one worse can be
  undone.

## Keep Your Instructions Portable

If your rules live only in one harness's folders, losing that harness means assembling
them by hand on a bad day. Have a plain script, with no model in it, generate a boot
bundle for a second engine from the live files:

- **One instruction file:** a short preamble, then the boot file, each rule file and the
  working memory, verbatim, each with a hash of its source.
- **A hook list** in the other engine's format.
- **A report** of what was not carried, and why.

Two behaviors make it trustworthy. The build **fails when a guard exists that the
mapping table does not list**, so a guard added next month stops the build until someone
decides what to do with it.
And a check mode rebuilds from the live files and compares, so you can see when the bundle
has gone stale. Rebuild it on a schedule and after changes to the rules.

The bundle described here does not contain skill bodies. Those are plain folders that you
copy separately, and any tool names inside them may need rewriting.

Status: built and replayed offline, not yet run under the other engine. The
[break-glass chapter](16-break-glass.md) has the full design, including what the replay
missed.

## On another harness

| What this chapter uses in Claude Code | What has to exist underneath | How to test it |
|---|---|---|
| Descriptions from `.claude/skills/` listed at start, bodies loaded on use | A cheap index of what exists is in context, and the full text loads when its trigger appears | In a fresh session, ask which skills it can see. Then say a trigger sentence and check that the body was loaded |
| `CLAUDE.md` and `.claude/rules/` load at start | A fixed set of files is put in front of the model at every start, whole | Put a marker line at the end of each file and ask a fresh session to quote them without opening anything |
| `.claude/commands/` | The operator or a script can start a named procedure | Start one by hand, then from the script that will use it |
| Role files in `.claude/agents/` with a `tools` list | The runtime, not the prompt, limits which tools a helper is offered | Ask the helper to list its tools, then tell it to write a scratch file. No file should appear |
| Two helpers for a debate | Separate contexts that see only what they are handed | Put a code word in the first helper's prompt and ask the second one for it |
| A launcher that puts the brief in the prompt, a skill preloaded by a role file, a copy in that file, and a `SubagentStart` hook | Standing text reaches each worker, however it is started | Start a worker each way you use, and have it quote the newest line of the brief |
| `UserPromptSubmit` hook | A script can add a line of text to a turn, and can tell sessions apart | Run a stubbed command twice and look for the pointer once |
| `PreCompact` hook | Something records that context was compacted | Compact, then check that the record's time changed |

For the scout's audit you also need a reviewer on a different model that cannot open the
content itself. That can be a separate script and does not depend on the harness.

See [the harness map](15-harness-map.md) for per-harness detail.
