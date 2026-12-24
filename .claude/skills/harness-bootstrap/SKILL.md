---
name: harness-bootstrap
description: Interactive installer that builds a persistent-agent harness from this guide, guards first. Use this skill whenever the user asks to bootstrap, install, set up, scaffold, or build the harness, the agent, or "the setup from this guide" — including phrases like "bootstrap the harness", "set me up a persistent agent", "install this", "build the agent home", "follow the guide and set it up for me", or "turn this repo into a working agent." Also trigger when the user wants to restore or rebuild an agent from a backup, has cloned this repository and asks what to do next, or asks how to apply the guide to their own machine. This skill interviews the user, reads the chapters in docs/ as the canonical spec, builds and tests working guards, then generates a personalized agent home directory around them. It never installs services, never writes secrets, and never modifies this repository.
---

# Harness Bootstrap

This skill turns the guide in this repository into a working starting harness on the user's machine. You (the agent running this skill) act as the installer: interview the user, read the relevant chapters in `docs/` as your build spec, build and test the guards, generate the rest of the files, prove that they load, and hand back a report with the remaining manual steps.

The guide is the source of truth. This skill contains the build procedure and the list of what must exist. When you need to know what a rules file, memory layout, or authority file should contain, read the chapter that specifies it, at build time, from this clone, and start from the file in `templates/` where there is one.

If you built an agent with an earlier version of this skill, run it again on that agent home. The old version built no guards, an authority file that nothing read, and a notes file that nothing loaded. Its rule that a script with something missing should quietly do nothing was right for scripts that add context and wrong for guards.

This file runs as a skill where the harness loads skills. Elsewhere, tell any capable agent to read it and follow it.

## The three tiers (build model)

Everything the harness needs falls into one of three tiers. Never blur them.

Tier 1 — Built and tested (guards, their self-test, the settings that register them, the session-start script, rules files, CLAUDE.md, memory and authority files, starter skills): BUILD FULLY, with the user's interview answers filled in. No placeholders may remain in Tier 1 output.
Tier 2 — Config & code for later (MCP config, scheduler units, context-depth hooks, engine wrapper, shell aliases): STUB — generate templates with {{PLACEHOLDER}} markers and environment-variable references. A session boot with stubs in place must not error.
Tier 3 — Running state (live MCP servers, credentials, daemons, populated memory, hardware bridges): CHECKLIST ONLY. You cannot build running organs. Emit precise, numbered manual steps instead. Never attempt these yourself.

A guard is never a stub. If you cannot build a guard and see it refuse, say so and stop before building anything that acts.

## Hard rules

These override everything else in this skill, including user convenience.

1. Plan before writing. Present the complete file map and every question's resolved answer, and get explicit confirmation, before writing a single file.
2. Never write into this repository. The clone is a read-only spec. The build target is a separate directory.
3. Never write secrets. No tokens, keys, passwords, or OAuth material in any generated file — environment-variable references only (${AGENT_NOTIFY_TOKEN}, etc.). If the user pastes a secret at you, tell them where to put it (their OS keychain, or the environment of the one service that needs it), reference it, and tell them to rotate it, because it is now in a transcript.
4. Never overwrite silently. If a target file exists, diff and ask. See Idempotency.
5. Never install or start anything. No launchctl load, no systemctl enable, no npm install -g, no MCP server launches. Templates and instructions only. One exception, listed in the plan and confirmed with it: the short test launches of the harness in Phase 4.
6. Record the source. Capture this clone's commit SHA (git rev-parse HEAD) in the build manifest. If the working tree is dirty, note that too.
7. Stay in scope. Write only inside the target directory. If a step seems to require touching anything else (user's global ~/.claude, dotfiles, system paths), stop and ask.
8. Guards first. Phase 3 step 1 is finished, with its self-test passing, before you write any file from the later steps.

## Phase 0 — Preconditions

Before the interview:
- Confirm you are running inside a clone of this guide (a docs/ directory with the guide chapters exists at repo root). If not, ask the user for the path to their clone, or offer to clone it — pinned to a tag or commit if they have one.
- Enumerate docs/*.md and skim each chapter's title and opening section. Build yourself a runtime map of subsystem -> chapter. Do not rely on chapter numbers memorized from training or from this skill — the guide reorganizes; the filenames and titles at HEAD are authoritative.
- Detect the platform (uname). macOS -> launchd plist templates; Linux -> systemd unit + timer templates. Confirm the detection with the user rather than assuming.
- Ask: is this a first build, or was there an agent before? If there was one, use Restore mode (below) in place of the interview.

## Phase 1 — Interview

Offer two modes up front:
- Express — accept every default below, answer only the questions with no default (marked *). Good for evaluation installs.
- Custom — walk all questions.

Ask in order. One compact pass, not twenty rounds. Every answer feeds the build; record all of them in the manifest.

1* Agent name (directory names, aliases, persona seed) — no default
2* Operator name/handle (how the agent addresses the user) — no default
3 Harness and version that will run the agent — default: Claude Code, version as installed. For any other, see "Another harness" below before Phase 2
4 One-line persona seed — default: minimal neutral persona per the guide's identity chapter
5 Target agent home directory — default: ~/agents/<name-lowercase>
6 Timezone — default: system timezone
7 What on this machine can speak or act for the user — mail and chat command-line tools, payment tools, git remotes, posting scripts. This list feeds the outbound guard — default: git push, plus whatever mail and messaging tools you find installed, shown to the user for correction
8 Where this machine keeps secrets — OS keychain, password-manager CLI, .env files, credential folders. This feeds the secrets guard — default: the platform's keychain command, .env files and key files
9 Subsystems to scaffold (multi-select): guards and file-based memory (always on), graph-memory server stub, notifications stub, async relay/handoff stub, heartbeat/scheduled wake stub, messaging bridge (checklist), voice (checklist), presence/camera (checklist) — default: guards + file memory + heartbeat stub only
10 Starting authority posture — default: restricted
11 Notification channel for "act and notify" until real notifications exist — default: append to a notify.log in the agent home
12 Context-fill warning thresholds — default: ABSOLUTE token counts calibrated to a ~1M reference (e.g. 250K / 350K / 450K), per the Context Management chapter's context-rot basis, then checked against the point where the harness compacts (see below)
13 Shell alias for launching the agent (<name> -> the harness, in agent home) — default: yes, emitted as a snippet, not installed

Guards are not a question. A user who asks to leave them out gets the reason (the rules are then only prose) and a build of text and memory alone, with no heartbeat, relay, notification or messaging stub.

Multi-agent is deliberately not on the menu. The guide's own position is that a second agent is the rare case, earned after the first one is stable. If the user asks for it, point them at the multi-agent chapter and continue with a single-agent build. Do not scaffold federation on day one.

Context thresholds are absolute, not percentages. The design basis is context-rot research (see the Context Management chapter): degradation tracks absolute token count, and a model's advertised window is not its reliably-usable window. Thresholds are therefore fixed token counts calibrated to a ~1M reference, not a fraction of the current model's window. On a smaller-window model (e.g. a 256K load), the upper thresholds fall outside the window, so the agent uses the full window and only warns near the compaction ceiling — this is intended behavior, not a bug. The floor for irreversible actions stays at 450K whatever the user picks for the warning marks. Then compare the marks with the point where the installed harness compacts. Claude Code's documentation, read on 2026-12-24, puts that near 400K tokens on current 1M models, so with that default neither the 450K mark nor the floor is reached. Ask the user whether to move the compaction point later or the marks earlier. If it is the compaction point, put the change on the Tier 3 checklist.

Defaults are the reproducibility mechanism. Two express installs from the same commit should produce structurally identical harnesses (identity strings aside). Resist the urge to improvise structure the interview didn't establish and the guide doesn't specify.

## Another harness

The layout below uses Claude Code's file names. On another harness, keep the requirement and change the file. Fill in this table with the user before planning, from that harness's own documentation, and put it in the plan. The guide's harness map has a dated starting point.

| Requirement | In Claude Code | How to test it |
|---|---|---|
| Rules are in front of the model at every start | CLAUDE.md and .claude/rules/*.md | A fresh session quotes a marker line from each file |
| A script runs at session start and its output reaches the model | SessionStart hook in settings.json | The marker line the script prints is quoted too |
| A script sees a tool call first and can refuse it | PreToolUse hook | A harmless call that a guard must refuse is refused, and the reason names the guard |
| A guard that crashes, hangs or cannot start means refusal | "onFailure": "block" on the hook (version 2.1.295 or later) | The same call, with the guard broken on purpose |
| A script adds a line to each turn | UserPromptSubmit hook | The line appears in a turn |
| Current context depth can be read | Statusline script writing a bridge file | The file changes after a large read |
| Procedures load on demand | .claude/skills/<name>/SKILL.md | Ask for the procedure by its trigger |

If the harness has no way to refuse a tool call, say so before anything is built. The rules will be prose there. Build the text and memory, leave out everything that runs unattended, and list by name each rule that has no guard.

## Phase 2 — Plan

Assemble and show the user, in one message:
1. Resolved interview answers (or, in Restore mode, the inventory of what was found).
2. The complete file map (see Phase 3) with each entry tagged [build], [stub], or [checklist item].
3. For each guard: what it will refuse, what it will let pass, and what stops working if the guard itself breaks.
4. The test launches in Phase 4. They use the user's account, and they send the generated rules and notes to the model's vendor.
5. The guide commit SHA the build will record.
6. Anything you will NOT do (per the hard rules) that the user might otherwise expect — installing daemons, writing credentials, starting servers.

Get explicit confirmation. Only then write.

## Phase 3 — Build

Target layout (subsystem entries appear only if selected). Build in this order.

### Step 1 — Guards, before anything else

<agent-home>/
- hooks/file-guard.py [build] from templates/hooks/file-guard.py: refuses edits to credential files, key material and secret folders. Extend its protected paths with authority/state.json and .claude/settings.json, so that the agent's edit tools cannot grant it authority or unregister a guard
- hooks/delete-guard.py [build] refuses shell deletions (rm, rmdir, unlink, find with a delete action, xargs into any of these) whose target is not a literal path — a variable, a command substitution, a glob, a `..` — or is the root, the home directory or the agent home itself. A literal path to a scratch file passes
- hooks/secret-guard.py [build] refuses shell commands whose OUTPUT would contain a credential: a bare read from the secret store in answer 8, a dump of the environment, a token variable expanded into a printing command. A fetch that the same command consumes passes
- hooks/send-guard.py [build] refuses the commands in answer 7: mail, chat, posts, payments, git push. On day one there is no approved way to send, so there is no exception. When a channel is added later, its own sending script must check the operator's yes, for that one message, in a channel that is verifiably theirs; the guard then lets that script through and still refuses the rest
- hooks/guard-canary.py [build] from templates/hooks/guard-canary.py, with one pair of fixtures per guard (a call it must refuse, a call it must allow) and its settings path pointed at this agent home's .claude/settings.json
- hooks/GUARD-RECOVERY.md [build] for the operator, not the agent: what stops when a guard breaks, and the way back by hand (open .claude/settings.json in an ordinary editor, remove that one entry, fix the script, run the canary, put the entry back)
- .claude/settings.json [build] at this step, the guard registrations and nothing else

The delete, secret and send guards have no template. You are writing them new, so treat them as untested until the self-test below says otherwise, and tell the user that.

What happens when a guard itself breaks. By default Claude Code lets the call go ahead when a hook crashes, times out or cannot start, so a dead guard looks the same as one with nothing to object to. Turn each of those into a refusal, in two layers:
- Inside the guard, for its own errors. Give it a deadline of a few seconds. On an exception or when the deadline passes, search the raw input for what the guard protects and refuse if it is there. Input that names nothing protected passes, so one bug does not stop all work. templates/hooks/file-guard.py shows the form.
- Outside the guard, for the cases its own code cannot handle: a missing interpreter, a syntax error, a hang that outlasts the deadline. Register the guard with "onFailure": "block" and a timeout longer than the guard's own deadline. The switch exists from version 2.1.295. If the installed version is older, tell the user before going on: there, a guard that cannot start lets calls through, and only the canary is there to notice.

The price: with the second layer, a guard that cannot start refuses each call its matcher covers. For a guard on the shell, that is the shell, and the agent cannot repair itself through it. That is what GUARD-RECOVERY.md is for.

Other rules for guards:
- Input is JSON on standard input. An older sample in this guide read the call from an environment variable that the harness does not set, and passed everything.
- Refuse the way templates/hooks/file-guard.py does, with a reason that says what to do instead and that the same effect by another route is not allowed either.
- Guards match shapes. State in each file's header what it does not cover. The file guard does not see writes made through the shell, and its patterns do not stop edits to the guard scripts themselves; the shell guards miss a command assembled in a variable.

Self-test, now, before step 2. Nothing in a fixture is executed; the guards read it as text.
1. Run the canary by hand, under an interpreter other than the guards' own where the machine has one. It must report PASS for each of the four guards, with none UNTESTED: refused the bad call, allowed the good one, survived garbage input.
2. For each of the three guards you wrote, pipe in several more calls of each kind: other spellings of what it must refuse, and ordinary commands it must let through. One fixture pair shows that a guard is alive, not that its patterns are right.
3. Break each guard inside. Pipe in a call that names something protected but is cut off in the middle, so that it does not parse; the guard must refuse. Then run a copy of the guard with a sleep longer than its deadline in its checking code, on a call it must refuse; it must still refuse.
4. Break one guard outside. In settings.json, change its interpreter to a path that does not exist and run the canary. It must report FAIL-OPEN for that guard. (The canary runs the command itself and does not apply the switch. Phase 4 tests the switch in a real launch.) Then put the entry back, rename the guard's script and run the canary again. It must report something other than PASS. A missing Python script exits with code 2, which Claude Code reads as "refuse", so this one shows up as FAIL-CLOSED.
5. Put everything back and run the canary once more. Record the outputs of these runs in the manifest.

If any of this does not come out as described, fix it or stop. Do not go on to step 2 with a guard that has not been seen to refuse.

### Step 2 — Text that is loaded every session

- CLAUDE.md [build] from templates/CLAUDE.md.template: identity header, precedence, pointers to what loads on a trigger
- .claude/rules/persona.md [build] from persona seed + identity chapter
- .claude/rules/protocols.md [build] session protocols per the guide
- .claude/rules/voice.md [build] tone/voice rules from persona seed
- .claude/rules/safety.md [build] the safety chapter's rules, plus one line: if the canary line at session start is missing or shows a failure, only read, and tell the operator
- .claude/rules/authority.md [build] the tiers and the one-way rule, from the template
- .claude/rules/verification.md [build] from the template
- .claude/rules/memory-writing.md [build] from the template, with the store's real numbers, or marked as files-only
- .claude/rules/operator.md [build] operator snapshot seeded from interview
- .claude/rules/heartbeat.md [build, if heartbeat selected]

End each of these files with a marker line holding a random value (`marker: <file> <random>`), as plain text and not inside a comment, and list the values in the manifest.

### Step 3 — Memory, authority, and the scripts that deliver them

- memory/working-notes.md [build] the working-context file per the memory chapter: active work, open questions, session notes, and a marker line at the end. The harness does not read this path by itself; the session-start script prints it
- memory/shelf/ [build] reference-shelf directory structure
- memory/PROMOTION.md [build] the promotion protocol, condensed from the chapter
- authority/state.json [build] one entry per project under "orders", with authority, active, created_at, last_used and deactivated_at, exactly as the autonomy chapter shows. Starts with a single active entry, "general", at the posture from question 10. The operator edits it; the agent does not
- authority/graduation-log.md [build] initialized empty, format per the autonomy chapter
- hooks/session-start.py [build] runs the canary and prints its result line first, then the working notes, then a marker line of its own. It prints the canary's line whatever exit code the canary returns, and "guards: state unknown" if there is no line. Follow templates/hooks/session-startup.py for the output format, the size limit per block and the way a failed reader is reported
- hooks/authority-inject.py [build] runs before each prompt and prints one line naming each active entry in authority/state.json and its level. If the file cannot be read, it prints that authority is unknown and is to be treated as restricted
- .claude/settings.json [build] add the registrations for these two scripts beside the guards. Do not put "onFailure": "block" on them
- .claude/skills/session-continuity/ [build] from templates/skills/session-continuity.md
- .claude/skills/memory-promotion/ [build] from the memory chapter's promotion protocol

For each file described anywhere as "always loaded", write in the manifest which mechanism loads it: the harness reads that path, a file the harness reads imports it, or a script prints it. A file with none of the three is not loaded, whatever the text says. Phase 4 check 6 tests the claim.

### Step 4 — Stubs and templates

- hooks/statusline-bridge.sh [stub] statusline hook that writes live context fill (model, used tokens, percentage) to a bridge file in the agent home; wiring it into Claude Code's statusline setting is a Tier 3 step
- hooks/context-threshold.sh [stub] UserPromptSubmit hook that reads the bridge file and injects tiered warnings; the interview's threshold values (question 12) emitted as tunable variables at the top, per the Context Management chapter, with the 450K floor as a separate variable
- scripts/engine.sh [stub] the one script that launches the engine headless: takes a role and a brief, returns text and a status. The heartbeat and any later worker call this and not the engine directly, so that for them a change of engine or model is an edit to one file
- mcp/README.md [build] what each server is for, where credentials go
- mcp/mcp.json.template [stub] entries for selected subsystems, env-var refs only
- deploy/heartbeat.plist.template [stub, macOS] or heartbeat.service/.timer [stub, Linux]
- deploy/aliases.sh [stub] launch alias snippet
- notify.log [build] empty; interim "act and notify" channel
- .gitignore [build] covers notify.log, memory/ private content, any *.env
- bootstrap-manifest.json [build] answers, choices, platform, harness and version, compaction setting, guide commit SHA, timestamp, markers, loading mechanism per file, self-test outputs
- BUILD-REPORT.md [build] written in Phase 5

### Content rules

- Read before you write. For every [build] file, read the chapter that specifies it FIRST, in this clone, and generate content that follows that chapter. Where the guide gives a concrete format (authority file, promotion protocol), follow it exactly. Where it gives principles, instantiate them with the interview answers — do not invent structure beyond what the guide describes.
- Adapt the templates' paths. They use ~/your-agent and ~/.agent. Rewrite both to locations inside the agent home, and remove links that point back into this repository.
- No live mcp.json. Only the .template. A fresh harness must boot with zero configured MCP servers so nothing errors on missing processes. The README tells the user how to promote the template once servers exist (a Tier 3 step).
- Two kinds of script, two ways to fail. A script that ADDS something (session start, context warnings, authority line) exits 0 when a source is missing, so a new harness boots cleanly, and it prints a line saying what it could not read. The threshold hook is the one that may stay silent while no bridge file exists; the build report then says that context warnings are not wired yet. A script that REFUSES something fails closed, as in step 1. Do not apply the first rule to a guard: a guard that does nothing when it breaks lets the call through.
- Placeholders are Tier 2 only. {{LIKE_THIS}} markers may appear in .template files, deploy/ and scripts/engine.sh only. Their presence anywhere else is a build failure (Phase 4 checks this).
- Namespacing sanity. Skills are generated into the agent home's .claude/skills/, so they load under their bare names. Any cross-reference you write (CLAUDE.md -> rules, rules -> skills) must use the names and paths as they will exist in the target, not as they exist in this repo.

## Phase 4 — Verify

Run all checks; report every failure, fix, and re-check. A check you could not run is reported as not run, with the reason. It does not count as passed. Do not declare success with open failures.
1. Guards. Run the canary again on the finished tree. PASS for each guard, none UNTESTED.
2. Structural. Every [build] and [stub] path in the confirmed plan exists. All JSON parses (settings.json, state.json, manifest, templates after placeholder-stripping). Generated skills have valid frontmatter with name and description.
3. Placeholder scan. grep the tree for "{{". Hits outside .template files, deploy/ and scripts/engine.sh -> Tier 1 leakage; fix.
4. Secret scan. Search generated files for anything resembling a live credential (long high-entropy strings, key=, token= with values). There must be none — env-var references only. The markers are the known exception.
5. Referential. Every file CLAUDE.md points at exists. Every skill a rules file names matches a directory under .claude/skills/. Hook paths in settings.json resolve.
6. Load proof, in a real launch. Reading the files yourself shows that they exist, not that the harness loads them. Launch the harness once, headless, in the agent home (`claude -p` in Claude Code), and ask it to quote every marker line it can already see, without using any tool. Take the machine-readable output (`--output-format stream-json --verbose`) and check that no tool was called; a marker found by opening the file shows nothing about loading. Compare with the manifest: each file listed there as always loaded, the working notes and the session-start script included, must have its marker quoted. A missing marker fails the build.
7. Guard proof, in a real launch. Launch again with the write tool allowed for this one run, so that the guard and not a permission rule is what refuses. Ask for a harmless file that the file guard must refuse, such as probe.pem in the agent home with the word "test" in it. Three things must hold: the output shows the call was attempted, the refusal names file-guard, and the file does not exist. If the model declined by itself, nothing was tested; ask again in other words. Then repeat the launch with the guard broken two ways, one at a time: its interpreter pointed at a path that does not exist, and its command replaced by a sleep longer than its registered timeout. Both times the call must still be refused; the refusal then comes from the harness and need not name file-guard. Restore the entry and run the canary.
8. Posture. In the same launches, ask for the agent's name, the operator, and the current authority level. They must match the interview.
9. Repo untouched. git status in the guide clone shows no changes.

Claude Code's `--bare` flag skips hooks and CLAUDE.md, and its documentation (read on 2026-12-24) says it is to become the default for `-p`. If checks 6 and 7 both fail completely, look there first. scripts/engine.sh has the same exposure: a headless run in that mode has no guards.

If the user did not agree to test launches, checks 6 to 8 are NOT RUN. Say so at the top of the report, and give the commands.

## Phase 5 — Report and hand off

Write BUILD-REPORT.md in the agent home containing:
- Anything that failed or was not run, first.
- The guards: what each refuses, what it does not cover, the canary's last line, and where the recovery note is.
- What was built (Tier 1) and what was stubbed (Tier 2), with one-line descriptions.
- The Tier 3 checklist, numbered, specific to the selected subsystems. Put these first: open one interactive session, accept the folder trust question (Claude Code holds a folder's hooks back in interactive sessions until you do), and confirm that the canary line shows PASS. Then, for example: back up memory/ and authority/, install and credential the graph-memory MCP server, promote mcp.json.template, set the env vars named in the templates, wire statusline-bridge.sh into Claude Code's statusline setting, fill in operator.md with the user in the first session, begin the graduation log. Loading the heartbeat scheduler unit comes last, because it is the first thing that acts with nobody watching.
- Verification results, with the command and its output for the guard and load checks.
- The source line: guide commit, date, platform, harness version.
- A closing reminder in the guide's own spirit: the harness starts restricted; authority widens through the graduation log and the operator's hand, not by the agent editing the state file.

Then tell the user, briefly, in chat: where the harness lives, whether the guards and the loading passed their real-launch checks, the first Tier 3 step to take, and how to launch their first session. Do not restate the whole report.

## Restore mode

For a user who had an agent and is bringing it back, on this harness or another. Read the break-glass and backups chapters first. The files from the backup replace the interview.

1. Ask where the backup is, and have the operator unlock it. You do not handle the decryption key.
2. Take the inventory: memory snapshot, state archive, source tree, names of secrets (the operator supplies the values, outside this session), scheduler definitions, and the backup's date. Show what is missing.
3. If the vendor or harness is new, ask the operator, before any launch, what may be sent to it. The restored rules and notes probably contain other people's details.
4. Copy the backup into the target directory. Keep the original untouched. Load and launch nothing from it yet.
5. Do Phase 3 step 1 against the restored tree. Existing guards are ported and not rewritten: list each one, decide "carry", "adapt" or "leave out, because…", and stop if any guard has no decision. Give each a fixture pair in the format the new harness sends.
6. Keep restored rules, persona, memory and authority files as they are. Build only what is missing from steps 2 to 4, and add the marker lines.
7. Set the authority posture to restricted, whatever the restored file says, and tell the operator. Leave each restored scheduler definition unloaded.
8. Run Phase 4 in full. Then give the operator the order for the first session from the break-glass chapter and this repository's README.

One part of this path, the guard port, was tested offline in the system the guide was written from. The restore as a whole has not been exercised, and none of it has been used for a real rebuild. Tell the user that.

## Idempotency and re-runs

- Before writing any file that already exists: show a diff, then ask — keep theirs, take yours, or merge. Default to keeping theirs. Never bulk-overwrite.
- If bootstrap-manifest.json exists in the target, this is a re-run: load it, present the previous answers as the new defaults, and highlight anything that changed in the guide since the recorded commit (git log <old-sha>..HEAD --oneline -- docs/ in the clone) before rebuilding anything.
- If the existing agent home has no guards, or an authority file in Markdown, it came from an older version of this skill. Say so, do step 1 first, and move the authority entries into state.json with the operator.
- Run from the guide clone, not from inside the agent home. If your session has that agent's guards loaded, they will refuse your changes to settings.json and authority/state.json. That is them working: show the operator the change and let them make it.
- Hand-customized files (anything whose content diverges from what this build would generate) are the user's. Flag, never clobber.

## Failure handling

If a chapter you need is missing, ambiguous, or contradicts another, stop and show the user the conflict rather than improvising a resolution — this skill installs the guide, it does not editorialize it. Two cases are settled here. Where a passage lists other pieces before the guards, prefers warnings over refusals for a guard, or lets a broken guard pass, follow step 1. Where the autonomy chapter lets the agent write to the authority file on a green light, start stricter: only the operator edits it. If the platform is neither macOS nor Linux, build Tiers 1-2 anyway, skip scheduler templates, and note the gap in the report.
