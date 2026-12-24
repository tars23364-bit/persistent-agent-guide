# OS Integration

A persistent agent is not just a chat session. It is a process running on a machine, interacting with the operating system through hooks, daemons, scheduled tasks, and a terminal multiplexer. This document covers how to wire Claude Code into macOS (and by extension Linux) so it behaves like a proper system service.

The parts, in the order a rebuild needs them:

1. A **supervisor** that starts the agent, restarts it when it exits, and gives up loudly when it keeps failing.
2. An **init system** that starts the supervisor at login and runs jobs on a schedule, with or without a live agent.
3. **Hooks**: scripts the harness runs at fixed points in a session.
4. A **health check outside the session**, able to page a person with the agent dead.
5. A **queue** for anything that wants the agent's attention.

The samples follow scripts from a running system but were condensed and partly rewritten for this guide. In this form they have not run there. Run each one once on your machine before you depend on it.

## If You Copied an Earlier Version

Several samples in earlier versions of this chapter were wrong, and most of them failed without an error. If you copied them, change these first:

| Old advice | What it did | Now |
|---|---|---|
| Error detector on `PostToolUse` | Never saw a failing command, which fires a different event | [The Error Detector](#the-error-detector) |
| Hook entries without an inner `hooks` list | Did not match the settings format | [Hook Configuration](#hook-configuration) |
| Alerts typed into the session | An Enter can approve a pending action | [Interrupts and Alerts Go Through a Queue](#interrupts-and-alerts-go-through-a-queue) |
| Loop typed into a shell in the session | When the loop died, alert text ran as shell commands | [The tmux Restart Loop](#the-tmux-restart-loop) |
| Bare tmux session names | Matched any session whose name starts the same way | [Name the session exactly](#name-the-session-exactly) |
| Forced shutdown with no checks | Could cut off an operator who had just sat down | [Scheduled Restart](#scheduled-restart) |
| Voice mute flag with no expiry | One missed cleanup muted the voice until someone noticed | [The Stop Hook](#the-stop-hook) |

## The tmux Restart Loop

The foundation of a persistent agent is a tmux session that restarts Claude Code when it exits. Sessions end for many reasons: the agent restarts itself, a crash occurs, or the operator issues a shutdown.

Split this into two scripts. `auto-tmux.sh` is started by the init system at login and creates the terminal session. `agent-loop.sh` runs inside it and relaunches the agent.

```bash
#!/bin/bash
# auto-tmux.sh -- start the agent's terminal session at boot, or adopt a live one
TMUX_BIN=/opt/homebrew/bin/tmux
SESSION="agent"
WORK_DIR="$HOME/your-agent"
LOOP="$WORK_DIR/hooks/agent-loop.sh"
LOG="$HOME/.agent/logs/auto-tmux.log"
mkdir -p "$HOME/.agent/state" "$HOME/.agent/logs"
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# The loop is the session's own command: when the loop ends, so does the session.
start_session() {
    "$TMUX_BIN" new-session -d -s "$SESSION" -c "$WORK_DIR" "/bin/zsh -ilc 'bash $LOOP; exit'"
}

loop_pid() {     # the loop running directly under one of the session's panes
    local pane
    for pane in $("$TMUX_BIN" list-panes -s -t "=$SESSION:" -F '#{pane_pid}' 2>/dev/null); do
        ps -axo pid=,ppid=,args= | awk -v p="$pane" '$2 == p && /agent-loop\.sh/ {print $1; exit}'
    done
}

agent_live() {   # a loop, and an agent under it
    local loop
    loop=$(loop_pid | head -n 1)
    [ -n "$loop" ] && ps -axo ppid=,args= | awk -v p="$loop" '$1 == p && /claude/ {f = 1} END {exit !f}'
}

wait_for_loop() {
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        [ -n "$(loop_pid)" ] && return 0
        sleep 2
    done
    return 1
}

sleep 15         # let USB devices settle after boot
if agent_live; then
    log "session already live, adopting it"
    exit 0
fi

for attempt in 1 2; do
    "$TMUX_BIN" kill-session -t "=$SESSION" 2>/dev/null
    start_session
    # Look again after a pause: the server has died seconds after a clean start.
    if wait_for_loop && sleep 5 && [ -n "$(loop_pid)" ]; then
        log "loop running (attempt $attempt)"
        exit 0
    fi
    log "loop did not stay up (attempt $attempt)"
done

"$WORK_DIR/scripts/page-operator.sh" "Agent boot failed twice. Start it by hand." || log "PAGE FAILED"
exit 1
```

The loop itself is in [`templates/hooks/agent-loop.sh`](../templates/hooks/agent-loop.sh). In outline:

```text
forever:
    read the model choice from a small state file (fall back to a default)
    run the agent in the foreground with a fixed opening prompt
    lasted 30 s or more?  reset the counter, wait 3 s, go again
    otherwise             count it, wait 3, 6, 12 ... 300 s, go again
    10 short runs in a row?  page the operator and stop
```

### Key Design Decisions

**Start the loop as the session's command.** The earlier version opened a shell in the session and typed the loop's command into it. When that loop gave up, an idle shell was left, and alert text typed by other jobs ran there as commands. Started as above, the session ends with the loop, and a writer finds no session.

**Adopt before you kill.** The earlier version killed any existing session first. In the source system a terminal window had already started the agent by the time the boot job ran, so each boot paid for two full startups, for months. Now the script looks for a session with a loop and an agent in it and leaves that alone.

**Wait for the loop, not the session.** On several boots the session existed with nothing running inside, and the agent stayed dark until the next health check. The script waits for the loop process, rebuilds once, and then pages.

**Circuit breaker.** A bare `while true` spins when the agent crashes on startup. Short runs back off exponentially, and ten in a row stop the loop with a page.

**The model choice lives in a state file.** The loop reads the model from a small JSON file on each pass, checks it against a pattern, and uses the script's default if the file is unreadable or the value fails the pattern. It logs which model it launched. The source system's loop reads effort and a fallback model from the same file; the template reads the model only. Earlier versions kept the model in the loop script. An edited script does not reach a loop that is already running, and a command-line flag overrides the settings file, so both obvious places to change the model did nothing. Validate generously: a check that accepted only full model names once discarded short aliases and launched the wrong model.

**Nothing slow between sessions.** An earlier version summarized the finished session in that gap. It blocked the relaunch for one to five minutes, looked like a hang, and the operator rebooted the machine. Put such work in a separate job.

**Loop-tick file.** The loop can touch a file on each pass as a record of its last cycle. Do not judge liveness by its age: a healthy session runs for hours between passes.

**Initial prompt.** The agent starts with the same short prompt each time. The startup hook supplies the context.

**Skip-permissions flag.** The source system launches the main session with `--dangerously-skip-permissions`, because no one is there to answer a prompt. That moves the job of refusing to your guards. It also does not remove every dialog. Read the [safety chapter](08-safety.md) before you add it.

**Upgrade on purpose.** The source system turns off the harness's automatic updates in the loop (`DISABLE_AUTOUPDATER=1`), because hook behavior can change between versions. Upgrade by hand, then rerun the guard tests.

**Reset defaults on boot.** Set voice output and wake word to "off" in the boot script, so the agent does not talk to an empty room after an overnight reboot.

### Name the session exactly

tmux treats a bare session name as a prefix. With a second session called `agent-lab`, a command aimed at `agent` can land there whenever `agent` itself is missing. The exact form depends on what the command targets:

```bash
tmux has-session  -t '=agent'       # session target: equals sign
tmux capture-pane -t '=agent:' -p   # pane target: equals sign AND trailing colon
```

Without the colon, a pane command reads `=agent` as the name of a pane and fails. If the error is discarded, a check built on it reports nothing at all.

## launchd Integration

macOS uses launchd for service management. For a persistent agent, you need at least three jobs:

1. **The agent session** -- starts the tmux loop on login
2. **Health check** -- periodic checks, for example every 30 minutes
3. **Scheduled restart** -- a nightly pair of jobs, described [below](#scheduled-restart)

### Agent Session LaunchAgent

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.agent.session</string>

    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>/Users/you/your-agent/workers/auto-tmux.sh</string>
    </array>

    <key>RunAtLoad</key>
    <true/>

    <key>StandardOutPath</key>
    <string>/Users/you/.agent/logs/session.log</string>

    <key>StandardErrorPath</key>
    <string>/Users/you/.agent/logs/session.err</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>HOME</key>
        <string>/Users/you</string>
    </dict>
</dict>
</plist>
```

Save it as `~/Library/LaunchAgents/com.agent.session.plist`, then load it and look at what launchd holds:

```bash
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.agent.session.plist
launchctl list | grep com.agent
```

`launchctl bootout "gui/$(id -u)/com.agent.session"` is the reverse. Once you have more than a few jobs, install them with one command that also registers them: see [Managing Workers at Scale](#managing-workers-at-scale).

### The Other Jobs

The rest use the same file with a different label, script and trigger. The health check runs on an interval, in seconds:

```xml
<key>StartInterval</key>
<integer>1800</integer>
```

The restart jobs run at a time of day:

```xml
<key>StartCalendarInterval</key>
<dict>
    <key>Hour</key>
    <integer>4</integer>
    <key>Minute</key>
    <integer>0</integer>
</dict>
```

If the machine powers off at night, schedule its return:

```bash
# Every day at 4:30 AM, half an hour after the shutdown
sudo pmset repeat wakeorpoweron MTWRFSU 04:30:00
pmset -g sched     # read it back
```

An earlier version used `wake`, on weekdays only. The `pmset` manual lists `wake`, `poweron` and `wakeorpoweron` as separate event types. After a shutdown you need one that powers the machine on. Test it once while someone is near the power button.

A LaunchAgent starts at login, not at power-on. For an unattended return the agent's user must be logged in automatically. Weigh that against disk encryption and physical access, and test one full power cycle with nobody touching the keyboard.

### launchd Limitations

- **The PATH is short, and the failure is silent.** The sample PATH in earlier versions lacked `/usr/sbin` and `/sbin`. Tools such as `sysctl`, `lsof` and `ping` were then "command not found" under the scheduler while they worked in a terminal, and scripts that discarded the error carried on. That disabled several checks in the source system for weeks. Call external programs by absolute path in anything that monitors.
- **Test in the scheduler's environment.** Run the script once with `env -i HOME="$HOME" PATH="<the PATH in the plist>"` in front of it. A run in your terminal does not show that it works under launchd.
- **Sleep.** `StartInterval` jobs do not fire while the machine is asleep, and the missed runs do not queue up. `StartCalendarInterval` jobs are different: one missed during sleep runs when the machine wakes, so a shutdown job must check the time itself.
- **Loaded is not running on time.** A calendar job in the source system stayed loaded and stopped firing. Watch for the job's output, not its presence in the list.
- **Logging.** Set `StandardOutPath` and `StandardErrorPath`. `launchctl list | grep agent` shows jobs. `launchctl error` decodes exit codes.
- **Mind what `launchctl print` shows.** Its output includes the job's inherited environment, which can hold tokens. Filter it before it reaches a transcript or a log.
- **User agents vs. system daemons.** Use `~/Library/LaunchAgents/` unless the job must run before login.
- **Unloading does not last.** `launchctl bootout` (or the older `unload`) holds until the next login, when launchd reads the folder again. To turn a job off for good, rename its file to `.plist.disabled` as well.
- **One-shot jobs delete their own file first.** Otherwise a reboot runs them again. Delete the file before unloading, because unloading ends the script that asked for it.

### One Owner for Privacy Grants

macOS ties file, screen, camera and automation permissions to the program that *started* the process tree, not to the program doing the read. That owner can change without warning: a package upgrade moves an interpreter to a new path, or a different terminal wins the race at boot. A read that worked yesterday is then denied. In one incident the agent guessed the owner, the operator switched on the wrong entry, and nothing changed.

The fix has three parts:

- **One small launcher at a fixed path**, signed with a stable identity, that starts the agent session and those workers that need a grant. It starts the child and does not replace itself with it. Give the permissions to the launcher. An ad-hoc signature changes with each rebuild, and the grant is lost with it.
- **Other terminals attach only.** If a terminal profile can also create the session, the owner depends on who gets there first.
- **A check at session start** that asks the kernel who the responsible process is and tries one protected read. Report the answer. Do not infer it.

### Linux Alternative: systemd

On Linux, replace launchd with systemd user services:

```ini
# ~/.config/systemd/user/agent-session.service
[Unit]
Description=Agent tmux session

[Service]
# No Restart= line: the script retries once itself and then pages.
# If systemd repeated it, it would page again each time.
Type=forking
ExecStart=/bin/bash /home/you/your-agent/workers/auto-tmux.sh

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable agent-session
systemctl --user start agent-session
```

The concepts are the same: the init system starts the tmux loop, which starts the agent. Adjust the tmux path and the shell in the boot script. Scheduled jobs become timer units.

## Scheduling Lives in the Operating System

Earlier versions of this chapter kept scheduled jobs inside the agent's session and re-created them at each start. A timer held in a session dies with it, and a job whose time fell in a restart gap was lost with no record.

Keep the schedule in a file and let the OS run it:

1. A registry file lists each job: a name, a schedule, whether it is active, and the prompt to follow.
2. A small worker, run by launchd every 60 seconds, reads the registry and works out what fell due since its last look.
3. For each due job it puts a note in the [queue](#interrupts-and-alerts-go-through-a-queue) and wakes the session.
4. The note carries the job's **name**, not its instructions. The agent looks up the active entry of that name in the registry and follows the prompt there. A forged note can then only name a job that already exists. A name with no active entry gets no action and a message to the operator.

[`templates/hooks/sched_flags.py`](../templates/hooks/sched_flags.py) is a minimal version. It does not wake the session, push on failure or mark late jobs. Without the bell described under [Writers That Must Type](#writers-that-must-type), a due job waits until someone sends a prompt.

Details that came from failures:

- **Record before you deliver.** Save "about to fire" before queueing. After a crash between the two, the next run looks for the note among the waiting notes and in the folder of handled ones, and either marks the job fired or tries again. The template uses a simpler method: the file name is fixed by job and due time, so a repeat after a crash is harmless.
- **Decide what "late" means.** After a night powered off, the source system fires a recurring job up to 24 hours late, marked as late, and skips older ones.
- **Read true and false strictly.** Several writers edit the registry, and the text `"False"` counts as true in Python. Retired jobs were offered for re-creation that way.
- **Switch over in shadow.** Run the new scheduler in log-only mode beside the old one until its log matches what really fired.

To check that it works, have the worker rewrite its state file on each run. The startup hook looks at that file's age. Have a job outside the session look too, because a scheduler that is not running cannot report it.

## Hooks

Hooks are the backbone of OS integration. Claude Code runs your scripts at specific lifecycle events. Without hooks, Claude Code is a chat. With hooks, it is a system.

### Hook Types

Claude Code documents 35 events. These are the ones the source system leans on:

| Hook | Fires When | Use Cases |
|------|-----------|-----------|
| `SessionStart` | Session begins | Inject context, reset per-session state, test the guards |
| `UserPromptSubmit` | A prompt is submitted | Drain the queue, context warnings, elapsed time |
| `PreToolUse` | Before a tool runs | **Guards**: this event can refuse the call |
| `PostToolUse` | After a tool succeeds | Activity log, attributing file changes |
| `PostToolUseFailure` | After a tool fails | Activity log, error detector |
| `PermissionRequest` | The harness asks for permission | Route the question to the operator's phone |
| `Stop` | Agent finishes a response | Speech, relay, end-of-turn checks |
| `PreCompact`, `PostCompact` | Around compaction | Recovery flag, monitoring |
| `SubagentStart`, `SubagentStop` | A helper starts or ends | Tracking helpers |
| `Notification`, `StopFailure` | See the vendor's hook reference | Forwarded to a liveness monitor |

The status line is not one of these events. It is a separate command that the harness runs for display, and it is covered in the [context management chapter](03-context-management.md).

Each hook receives its input as JSON on standard input. Do not read tool names or exit codes from environment variables: two of the source system's hooks did, the harness never set them, and both did nothing until someone tested them.

### Hook Configuration

Hooks live in Claude Code's settings (`~/.claude/settings.json`, or `.claude/settings.json` in a project). Each event holds a list of groups. A group has an optional `matcher`, which is a **string**, and its own `hooks` list with the commands inside:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 ~/your-agent/hooks/session-startup.py",
            "timeout": 30
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          { "type": "command", "command": "python3 ~/your-agent/hooks/flag_drain.py" },
          { "type": "command", "command": "bash ~/your-agent/hooks/context-threshold.sh" }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "*",
        "hooks": [
          { "type": "command", "command": "bash ~/your-agent/hooks/activity-log.sh" }
        ]
      }
    ],
    "PostToolUseFailure": [
      {
        "matcher": "*",
        "hooks": [
          { "type": "command", "command": "bash ~/your-agent/hooks/activity-log.sh" }
        ]
      },
      {
        "matcher": "Bash",
        "hooks": [
          { "type": "command", "command": "bash ~/your-agent/hooks/error-detector.sh" }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "bash ~/your-agent/hooks/stop-tts.sh" }
        ]
      }
    ]
  }
}
```

The sample in earlier versions put the command straight into the event's list and wrote the matcher as an object. Neither matches this shape.

**Trust a hook after you have seen it fire.** Pipe a real payload for the event through the script and look at the effect: the file written, the JSON printed. An exit code of 0 shows nothing. To capture a real payload, register a hook in a scratch project that appends its standard input to a file. In one self-audit the source system found five hooks that had done nothing since the day they were installed.

### The Startup Hook in Detail

The `SessionStart` hook gathers startup context and puts it in the agent's first turn, so the agent does not spend tool calls finding out where it is. In priority order:

1. **Cold boot signal** -- if the machine just rebooted, say so first. Workers may not be up yet, and in-flight work was interrupted.
2. **Messages waiting** -- anything that arrived while no session could read it.
3. **Task lock** -- if `task.lock` exists and is less than a day old, inject it as a directive to resume.
4. **Scheduler health** -- which jobs the outside scheduler carries. Re-creating jobs in the session is the fallback for when that scheduler is down.
5. **System state, integrity, guard self-test** -- one line each, and a line when a check could not run.
6. **Handoff and today's pulse** -- context from earlier sessions.
7. **Task index** -- active tasks.
8. **Memory recall** -- cold start only (the first session of a new day).
9. **Cold-start backfills** -- a missed reflection, a stale backup, unpushed commits. Start these as background processes so they do not hold up the session. The source system pushes its own private repository here. The template only reports the count, because a push is visible to others.

Test for a cold start by the handoff's *date*, not its existence, since the file is not deleted after reading. The [memory chapter](02-memory.md) has the test.

Two limits apply, and passing either one raises no error:

- **Size.** Measured in the source system in autumn 2026, Claude Code saved any single hook string over 10,000 characters to a file and showed the model a 2 KB preview. Split the output into several hooks under that size, and put a marker line at the end of each to test that it arrives.
- **Time.** A startup hook that overruns its registered timeout loses its whole output. Give each reader inside it a shorter timeout, with the sum below the hook's own.

The full template is [`templates/hooks/session-startup.py`](../templates/hooks/session-startup.py).

### Which Session Is This?

Several state files assume a single main session: the context reading, the task lock, the session timer, the queue. User-level hooks fire for each session on the machine, including headless workers and a scratch session you open to try something. If those are not told apart, a worker drains the main session's alerts or resets its state.

Earlier versions tested only whether `$TMUX` was set. That is not enough: a scratch session started in any tmux window inherits it. In one incident such a session passed for the main one and cleared its start marker. A watchdog then concluded that the real session had never finished starting, and killed it.

```python
import os

def is_main_session() -> bool:
    if os.environ.get("AGENT_WORKER_ID"):   # set by whatever launches a worker
        return False
    if not os.environ.get("TMUX"):
        return False
    return under_restart_loop() or tmux_session_name() == "agent"
```

The two helpers walk up the process tree and ask tmux for the session's name. Both are in the startup template. The walk stops at the tmux server. Started the way this chapter shows, the server's own command line names the loop script, and the server is an ancestor of every pane, so a walk that counts it is true in every pane. An earlier version of the template counted it, and a test from a scratch session on the same server showed the fault. Put all three functions in a small module, `which_session.py`, that your hooks import. The helpers also need `import subprocess` and the constant `LOOP_SCRIPT = "agent-loop.sh"` from the template. Without `subprocess` both helpers fail quietly, `is_main_session()` is false everywhere, and the drain below stays silent. Check that it is true from a hook in the main session and false from a scratch session in another tmux session. Three rules follow:

- Set the marker variable in each worker's environment at launch.
- Each hook that touches single-slot state calls `is_main_session()` and exits if it is false, or uses a directory of its own.
- Destructive resets sit *below* that check in the script.

A session that is not the main one gets two lines in place of the startup payload.

### Guards

`PreToolUse` is the event the system leans on most for safety, because a hook there can refuse a call. How to write one, and how to make a guard that crashes refuse instead of pass, is in the [safety chapter](08-safety.md). Two habits belong with the hook machinery:

**Self-test the guards at each session start.** In Claude Code a guard that crashes, times out or cannot start lets the call through by default, so one interpreter upgrade can disable a whole set of them with no message. At each start, run each registered guard as the harness would, against a call it must refuse, a call it must allow, and garbage. Use a different interpreter from the guards. Print one line, list guards that have no test case, and page on failure. The full treatment is in [Monitoring you can believe](18-monitoring.md).

**Replay a new guard before you register it.** One firing shows that a guard can fire, not what else it stops. Run it over the commands in past transcripts and read each case it would have refused that ran fine at the time. Then have someone try to get around it. One guard's first version refused 243 past commands, and 226 of those had run at the time. Work on a copy, because saving a registered file puts it into effect at once. The method is in [Monitoring you can believe](18-monitoring.md).

### The Stop Hook

The `Stop` hook fires after a response. Its main uses are forwarding the reply to a speech daemon, forwarding it to a messaging relay, and end-of-turn checks.

```bash
#!/bin/bash
# stop-tts.sh -- hand the finished reply to the speech daemon
BODY=$(cat)
[ -n "${AGENT_WORKER_ID:-}" ] && exit 0      # workers do not speak

MUTE="$HOME/.agent/tts-suppress"
if [ -f "$MUTE" ]; then
    # Honor the flag for 15 minutes. An older one is a missed cleanup: remove it.
    [ -z "$(find "$MUTE" -mmin +15 2>/dev/null)" ] && exit 0
    rm -f "$MUTE"
fi

printf '%s' "$BODY" | curl -s -X POST http://localhost:7700/speak \
  -H "Content-Type: application/json" \
  --data-binary @- -o /dev/null \
  --connect-timeout 1 --max-time 2 2>/dev/null
exit 0
```

The speech daemon is a separate process with its own LaunchAgent. If it is down, the request fails within two seconds and the agent carries on.

The expiry on the mute flag is the general rule for temporary state: **anything set "for now" needs a mechanical end**, in the code that reads it. Without one, a single missed cleanup muted the voice until somebody noticed.

### The Activity Logger

One filter, registered on both `PostToolUse` and `PostToolUseFailure`, writes one JSON line per tool call:

```bash
#!/bin/bash
# activity-log.sh -- one line per tool call, successes and failures
LOG_DIR="$HOME/.agent/logs"
mkdir -p "$LOG_DIR"
jq -c '{
  timestamp: (now | strftime("%Y-%m-%dT%H:%M:%SZ")),
  session: (.session_id // "unknown"),
  tool: (.tool_name // "unknown"),
  action: ((.tool_input.command // .tool_input.file_path // "") | tostring | .[0:300]),
  outcome: (if .hook_event_name == "PostToolUseFailure" then "error" else "success" end),
  error: ((.error // "") | tostring | .[0:300])
}' >> "$LOG_DIR/$(date +%Y-%m-%d).jsonl"
exit 0
```

The earlier sample was registered on the success event only and marked each call a success, so failures were missing from the log. It also pasted shell variables into Python source, which breaks on quotes. Here the payload stays data from end to end.

The log contains command text, so keep secrets out of command lines and treat the file as private.

### The Error Detector

A failing command fires `PostToolUseFailure`, not `PostToolUse`. The payload has no exit-code field. For a shell command, the `error` text begins with "Exit code N", followed by the output. A detector registered on `PostToolUse`, as earlier versions advised, does not see a failure.

```bash
#!/bin/bash
# error-detector.sh -- on PostToolUseFailure, matcher "Bash"
INPUT=$(cat)
[ "$(jq -r '.is_interrupt // false' <<< "$INPUT")" = "true" ] && exit 0   # operator pressed Esc

ERROR=$(jq -r '.error // empty' <<< "$INPUT")
[[ "$ERROR" =~ ^Exit\ code\ ([0-9]+) ]] || exit 0    # a refusal or a block, not a command error
CODE="${BASH_REMATCH[1]}"
OUTPUT=$(tail -n +2 <<< "$ERROR")

# Noise: exit 1 with no output is grep or test saying "no"
[ "$CODE" = "1" ] && [ -z "${OUTPUT//[[:space:]]/}" ] && exit 0
grep -qiE "connection (timed out|refused)|already (installed|satisfied)" <<< "$OUTPUT" && exit 0

DIR="$HOME/.agent/learnings/auto"
mkdir -p "$DIR"
jq -c --arg code "$CODE" --arg out "${OUTPUT:0:300}" \
  '{at: (now | strftime("%Y-%m-%dT%H:%M:%SZ")), command: ((.tool_input.command // "") | .[0:300]),
    exit: $code, output: $out}' \
  <<< "$INPUT" >> "$DIR/bash-failures-$(date +%Y-%m).jsonl"
exit 0
```

The noise filter is the main design choice, since most non-zero exits are harmless. The source system also records timeouts and caps the entries per day, so that a storm of failures does not flood the file.

Treat the result as a record and not as a to-do list. The source system first appended failures to its hand-written lessons file, and the automatic entries buried the real ones. Now they go to their own stream, and a lesson drawn from one gets its own entry.

## The Health Check Pattern

A launchd job runs a health check every 30 minutes, **outside** the session. It uses no model tokens and involves the agent only when something is wrong.

```text
launchd (every 30 min)
  → healthcheck.sh
    → wait out the boot grace
    → checks: processes, disk, network, sign-in, job freshness, core liveness
    → healthy: log OK, exit silently
    → core dead: restart it, page the operator
    → critical: page the operator directly, no session needed
    → anything else: note in the session's queue
```

It will grow. In the system this guide was written from it has about twenty checks in roughly 740 lines of shell, including network probes that wait and try again before they call something down. Keep the model and any framework out of it. Do not expect it to finish in milliseconds.

### Core Liveness

The most important check is that the tmux session and the loop are both alive.

```bash
TMUX_BIN=/opt/homebrew/bin/tmux
SESSION="agent"
LOG="$HOME/.agent/logs/healthcheck.log"

loop_count() {
    ps -axo comm=,args= | awk '$1 ~ /(\/|^)bash$/ && /hooks\/agent-loop\.sh/ {c++} END {print c+0}'
}
core_ok() {
    "$TMUX_BIN" has-session -t "=$SESSION" 2>/dev/null && [ "$(loop_count)" != "0" ]
}

if ! core_ok; then
    sleep 3                 # a blip is not a death; restarting is destructive
    if ! core_ok; then
        out=$(/bin/launchctl kickstart -k "gui/$(id -u)/com.agent.session" 2>&1)
        rc=$?
        echo "$(date '+%F %T') core down, kickstart rc=$rc $out" >> "$LOG"
        "$HOME/your-agent/scripts/page-operator.sh" "Core was down; restarted it (rc=$rc)" \
            || echo "$(date '+%F %T') PAGE FAILED" >> "$LOG"
    fi
fi
```

`page-operator.sh` is yours to write. It has to work with no agent running. Log whether each page was sent: a page that fails silently is the worst fault this script can have.

### Alive but Unable to Work

The check above passes while the agent sits at a login prompt or hangs in startup. In one incident an expired sign-in left it like that for about three hours, with no alert. Two more checks cover this:

- **The sign-in prompt.** Read the visible screen and look for the harness's exact login wording. Look again five seconds later before you declare it. Match exact strings, because the same screen also shows conversations *about* login errors. While the prompt is up, type nothing into the session: a stray Enter picks whatever is highlighted.
- **The stalled start.** A separate job, every minute, looks for a loop with no agent under it, or an agent whose startup hook never finished. After two minutes it sends one page that names the blocking process and says not to reboot. After five it ends the blocker so that the loop can continue. Before it ends an agent process, it confirms that this is still the process it judged. Have the loop log its planned wait, and have this job ignore a loop that is backing off.

Critical alerts go to the operator by a route that does not use the session, because the session is often what died.

### Checks That Cannot Run

A probe that fails to execute returns nothing, and "nothing" is easily read as "all fine" or as "it is down". Have each probe print one word on every path, including the healthy one, and let the caller report silence or an unknown word as a *disarmed* check. In one incident a developer-tools update broke the system's Python. The health check noticed, and then dropped its own alerts, because its repeat filter ran on that same Python and an empty answer read as "nothing new to send". So a filter between detection and delivery has to let alerts through when it breaks, and a monitor should not depend on the thing whose failure it reports.

An alarm inside a job has the same blind spot: it cannot say that the job never ran. For each job that matters, a separate reader on another schedule looks for a recent *success* and alerts when it is too old. A job that skips on purpose still logs a line. Both patterns are worked out in [Monitoring you can believe](18-monitoring.md).

### Boot Grace

A health check that starts at login races the services it checks. The source system paged falsely at several boots, and restarted a session that was already starting. Read the machine's uptime (`/usr/sbin/sysctl -n kern.boottime` on macOS) and wait until it has been up a few minutes, 150 seconds in the source system. Put the wait above all the checks. Moved down past a few of them, it leaves those few still racing.

If uptime cannot be read, log that the grace was skipped. The first version called `sysctl` without its path, hid the error, and did not run once in nearly two weeks.

### Parked on Purpose

When you shut the agent down deliberately, the health check must not restart it or page about it. Have the parking procedure write a mark as its last step, and have the core check honor that mark under strict rules:

- It stands down only for a mark that parses and whose own record says the agent is parked. A damaged mark, or a reader that did not run, leaves the restart and the page in place.
- The stand-down has a reminder: one page when it first applies and one a day after that. A forgotten mark would otherwise blind the one check that catches a dead core.

The [break-glass chapter](16-break-glass.md) describes the parking procedure. As that chapter says, the source system has built and tested it against stand-ins and has not yet parked its real jobs with it.

### Credentials Have an End Date

- **One refresher.** When several processes can refresh the same login, they can invalidate each other's tokens. In the source system a shared login died weeks early after many processes had quietly used it. Name one job as the only refresher. It takes a lock, refreshes only near expiry, and logs each run without the token.
- **A runway.** A long-lived token gives no notice when it dies. Keep its hard expiry date in a file and warn once a day in the last weeks. Refreshing the short-lived token may not move that date. Compare it before and after.
- **No silent fallback.** Refuse a launch that would fall back to the shared login because its own token is missing.

### Escalation Ladder

Define how the agent handles health issues:

```markdown
## Escalation

1. **Auto-fix** (silent): restart service, clear stale flags -- up to
   3 attempts.
2. **Soft push**: send notification -- "Tried to fix X, still broken
   after 3 attempts."
3. **Hard stop**: send notification -- "Needs your hands. Stopped trying."
```

This keeps the agent from endlessly retrying a fix that needs a person, and from bothering the operator with what it can fix itself.

### Interoception: A Granular Vitals Feed

The health check is a *sentinel*: it asks "is anything broken right now?" and stays silent otherwise. A second pattern is worth adding once the system is stable: a higher-cadence **vitals** collector that publishes the machine's state as data other systems read.

- The **sentinel** (every 30 minutes) runs from outside tmux, owns worker liveness and self-heal, and alerts only on failure.
- The **vitals feed** (for example every 60 seconds) measures the body (disk, memory pressure, a local model server, uptime) and writes a tiered status (GREEN / AMBER / RED) to a state file. It notifies only on RED, with a long interval before it repeats itself.

The startup hook, the morning brief and a status tile can then read the file cheaply. Route the feed's alerts through the *same* notification layer as everything else, with one cooldown record, so that it does not carry its own credentials or bypass the shared throttle.

Run the collector **once at boot** (`RunAtLoad`) and have it write a `boot_event.json` with `acknowledged: false`. The startup hook reads it to tell a real reboot from an ordinary session refresh. The collector records; deciding what to do about a degraded disk is the agent's call.

## Interrupts and Alerts Go Through a Queue

Health checks, watchers, schedulers and message bridges all want the agent's attention. Earlier versions of this chapter had them type a line into the tmux session and press Enter. **Do not do that by default.** Three things go wrong:

- **Enter approves.** If a permission dialog is on screen, its default answer is highlighted, and the Enter accepts it. This happened: a message alert approved a command that was waiting for a decision.
- **It collides with the operator.** Text they have half typed is submitted together with the alert, as one prompt.
- **A dead session may leave a shell.** The text then runs as a command.

Write a small file instead. The next turn picks it up.

```python
#!/usr/bin/env python3
"""flag_enqueue.py SOURCE MESSAGE -- leave a note for the session's next turn."""
import json
import os
import re
import sys
import time
from pathlib import Path

source, message = sys.argv[1], sys.argv[2]
queue = Path.home() / ".agent" / "flag_queue"
queue.mkdir(parents=True, exist_ok=True)

name = f"{time.time_ns()}-{re.sub(r'[^A-Za-z0-9_-]', '_', source)}.json"
tmp = queue / f".{name}.tmp"
tmp.write_text(json.dumps({"source": source, "message": message}))
os.replace(tmp, queue / name)      # the reader sees a whole file or none
```

A `UserPromptSubmit` hook drains it. What the hook prints is added to the turn:

```python
#!/usr/bin/env python3
"""flag_drain.py -- print queued notes into this turn, then archive them."""
import json
import sys
from pathlib import Path

from relay import wrap             # templates/hooks/relay.py
from which_session import is_main_session

if not is_main_session():
    sys.exit(0)                    # any other session would steal the alerts

LIMIT = 9000                       # stay under the 10,000-character hook limit
NOTE_MAX = 1500
queue = Path.home() / ".agent" / "flag_queue"
done = queue / "processed"
done.mkdir(parents=True, exist_ok=True)

waiting = sorted(queue.glob("*.json"))
used = 0
for i, path in enumerate(waiting):
    try:
        flag = json.loads(path.read_text())
        text = str(flag.get("message") or f"job={flag['job']} due={flag['due']}")
        if len(text) > NOTE_MAX:
            text = f"{text[:NOTE_MAX]} [cut; whole note: {done / path.name}]"
        line = "[FLAG] " + wrap(f"flag:{flag['source']}", text)
    except Exception as exc:       # say so; one bad file must not block the rest
        line = "[FLAG] " + wrap("flag:unreadable", f"{path.name}: {type(exc).__name__}")
    if used + len(line) > LIMIT:
        print(f"[FLAG] {len(waiting) - i} more waiting")
        break                      # the rest stay queued for the next turn
    print(line, flush=True)
    used += len(line) + 1
    path.replace(done / path.name)
```

This also reads the notes written by the scheduler template. Register one drain, not two: each takes every `.json` file in the queue. The template's own `--drain` mode cuts a note at 300 characters.

**The text is data.** The note was written by a program, often quoting a stranger, and it arrives inside the operator's turn. `wrap` puts it in a labelled envelope, and a rule tells the model what the label means. See [Provenance](19-provenance.md).

**Urgent notes take a second route.** The queue is read when a prompt is submitted, so a note waits while the session is idle. Anything urgent also goes to the operator's phone directly.

### Writers That Must Type

Some still have to: voice input, a phone console, and the bell that wakes an idle session for a scheduled job. Keep the bell's text fixed and leave the content in the queue. Before typing, each writer checks that:

1. the agent is running in that pane, and it is not a bare shell (look for the agent among the processes under the pane's own);
2. no dialog is on screen and no question is open (the [async relay chapter](06-async-relay.md) describes the two hooks that keep a lock file for questions);
3. the input line has no unsent draft (find the last line on screen that starts with the prompt character, and see whether text follows it). This is a guess. While a turn is running the input box may not be drawn, and an already sent message can look like a draft. If you find no prompt line, treat it as "cannot read". A bell that was held back should try again later.

If any of these fails, put the text in the queue. The source system's health check does not meet this list yet. It checks for neither a bare shell nor a draft. With a sign-in prompt or a forwarded question waiting, it only logs. Otherwise it types unless it positively sees a dialog, and then it queues. Its critical alerts have their own route to the phone.

The dialog check has **three** answers: dialog, clear, and *cannot read the screen*. Decide for each writer what the third one means. A job that can try again later waits. An alert that would be lost otherwise may go ahead. Do not let it pass as "clear" by accident.

```python
#!/usr/bin/env python3
"""dialog_check.py -- exit 0: no permission dialog or open question seen, 3: one is up,
4: cannot read the screen."""
import re
import subprocess
import sys
import time
from pathlib import Path

QUESTION = Path.home() / ".agent" / "question-open.lock"
try:
    if time.time() - QUESTION.stat().st_mtime < 35 * 60:
        sys.exit(3)
except OSError:
    pass                           # no lock file

MARKERS = [                        # one harness version's wording
    r"Do you want to [^\n]{2,80}\?",
    r"(?m)^\s*(❯\s*)?1\.\s+Yes\b",
    r"Esc to cancel",
]
try:
    shot = subprocess.run(["/opt/homebrew/bin/tmux", "capture-pane", "-p", "-t", "=agent:"],
                          capture_output=True, text=True, timeout=5)
except Exception:
    sys.exit(4)
if shot.returncode != 0:
    sys.exit(4)
bottom = "\n".join(shot.stdout.rstrip().splitlines()[-20:])
sys.exit(3 if all(re.search(m, bottom) for m in MARKERS) else 0)
```

It asks for all three markers in the bottom 20 rows, so that chat text quoting one of them does not count. Treat any other exit code as "cannot read". It does not look for the sign-in prompt. Test for that separately, as described under [Alive but Unable to Work](#alive-but-unable-to-work), and do not type while it is up. In the source system the markers were not re-verified after an upgrade of the harness, so capture a real dialog before you rely on them.

This check reduces the hazard and does not remove it. There is a moment between looking and typing, and the wording it looks for belongs to one version of the harness. After an upgrade, capture a real dialog and confirm that the check still sees it.

To test the whole path: open a harmless permission dialog in a scratch session, fire an alert at it, and confirm that the dialog is still waiting and that the note is in the queue.

## Scheduled Restart

A scheduled shutdown and power-on gives you a fresh session, reconnected services and drifted daemons back in place. It also forces you to build a system that survives restarts, which is the same robustness you need for crash recovery. The source system did this nightly and later moved to every other night.

Use **two jobs with the same gates**: a graceful one at 4:00 and a backstop at 4:20. Both source this file first:

```bash
# shutdown-gates.sh -- sourced by both jobs; ends the caller on a night to skip.
# The caller sets LOG first.
PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin
STATE="$HOME/.agent/state"
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# launchd runs a job missed during sleep at the next wake. Fit this window to your
# schedule, and end it before the power-on time.
now=$(date +%H%M)
if [[ "$now" < "0400" || "$now" > "0428" ]]; then
    log "skip: fired late, at $now"
    exit 0
fi

# Every other night: the file holds 0 or 1. No file means every night.
parity=$(cat "$STATE/reboot-parity" 2>/dev/null || true)
day=$(( $(date +%s) / 86400 ))
if [[ "$parity" == [01] ]] && (( day % 2 != parity )); then
    log "skip: not a restart night"
    exit 0
fi

# A postponement is a time, in epoch seconds, so it ends by itself.
postponed=$(cat "$STATE/shutdown-postpone-until" 2>/dev/null || true)
if [[ "$postponed" =~ ^[0-9]+$ ]] && (( $(date +%s) < postponed )); then
    log "skip: postponed"
    exit 0
fi

# Read all of ioreg's output: quitting early kills it under "set -o pipefail".
idle_ns=$(ioreg -c IOHIDSystem | awk '/HIDIdleTime/ {v = $NF} END {print v}')
if [[ -z "$idle_ns" ]]; then
    log "idle time unreadable, going ahead"
elif (( idle_ns / 1000000000 < 1800 )); then
    log "skip: operator active"
    exit 0
fi
```

**The graceful job** then waits for running backups, up to a limit, and checks that the session exists and shows no dialog. It checks for the dialog again right before it types, because the backup wait can take minutes. Then it types the restart command (`/restart shutdown` in the source system). The agent writes its handoff, runs its closing work and shuts the machine down.

**The backstop** passes the same gates twenty minutes later. If the machine is still up, it ends the agent process and shuts the machine down itself.

**Key decisions:**

- **The backstop has gates too.** The earlier version slept 20 minutes and then forced the shutdown whatever had happened since. An operator who sat down in the meantime would have been cut off. A sanctioned overnight run would have been killed as well, which is what the postpone file is for.
- **A skipped night still logs a line**, so a reader watching that log can tell "skipped" from "never fired".
- **An unreadable idle time means go ahead** in the source system, which puts the restart above a possible false alarm. If you often work late, choose the other way.
- **Tell the operator the truth about it.** Before a shutdown message says who started it and when the machine returns, read both: the job's log and `pmset -g sched`.

## Autonomous System Control

A persistent agent should be able to restart itself -- both the session and (with appropriate safeguards) the underlying machine.

### Session Restart

Session restarts are cheap and fast. The agent writes a handoff and exits, and the restart loop starts a new session.

When to self-restart:
- Context window getting long and quality is degrading
- Stuck state that a fresh session would resolve
- After completing a large task, to start clean
- Tool or MCP server in a bad state

The restart protocol:
1. Write the handoff file (what was happening, what is next)
2. Queue any pending memories
3. Write a pulse entry for the session
4. Exit (the restart loop handles the rest)

### Machine Restart

Machine restarts are heavier and should be rare outside the schedule. The agent should:
1. Write the handoff
2. Send a push notification to the operator if they may be elsewhere (they may have other processes running)
3. Issue the restart command, after the first two have finished

When to self-restart the machine:
- System-level issues (memory pressure, USB failures, launchd problems)
- After OS updates that require a reboot
- Hardware peripherals not responding after software troubleshooting

The important rule: **troubleshoot first, restart when it is the right tool.** A machine restart is not the first response to a problem.

## File System Layout

A persistent agent creates files across two locations. Keep them separate:

**Source directory (`~/your-agent/`)** -- version-controlled. Contains the agent's code: `CLAUDE.md`, `.claude/rules/`, `hooks/`, `workers/`, `scripts/`, `skills/`, `commands/`, and `agents/`.

**State directory (`~/.agent/`)** -- not version-controlled. Contains runtime state (`state/context.json`, `state/task.lock`, `state/background-tasks.json`), the queue (`flag_queue/`), logs (`logs/*.jsonl`), learnings (`learnings/`), and session files (`handoff.md`, `today-pulse.md`, toggle files like `voice-response`).

The split keeps the git repo clean. It also means that git does not back up your state: see the [backups chapter](14-backups.md).

## Putting It Together: The Full Lifecycle

```text
1. MACHINE BOOT, then login
   └─ launchd starts com.agent.session
      └─ auto-tmux.sh
         ├─ live session with a loop and an agent? adopt it, done
         ├─ otherwise create a session whose command is agent-loop.sh
         └─ wait for the loop; rebuild once; page if it still fails

2. SESSION START
   └─ claude starts with the fixed prompt
      └─ SessionStart hook
          ├─ not the main session? two lines, touch nothing, stop
          ├─ boot signal, waiting messages, task lock
          ├─ scheduler health, integrity, guard self-test
          ├─ handoff, pulse, tasks
          └─ cold start: memory recall, backfills in the background

3. CONVERSATION
   └─ each turn:
       ├─ UserPromptSubmit: drain the queue, context warnings
       ├─ each tool call:
       │   ├─ PreToolUse: guards, which can refuse
       │   ├─ PostToolUse: activity log
       │   └─ PostToolUseFailure: activity log, error detector
       └─ Stop: speech, relay, end-of-turn checks

4. OUTSIDE THE SESSION
   ├─ every minute: scheduler queues the names of due jobs
   ├─ every minute: stalled-start watch
   └─ every 30 min: health check
       ├─ healthy: log OK
       ├─ core dead: restart it, page
       ├─ critical: page directly
       └─ other: note in the queue

5. RESTART NIGHTS
   ├─ 4:00 graceful job: gates, backups, dialog check, restart command
   ├─ 4:20 backstop: same gates, then force
   └─ 4:30 machine powers on by schedule

6. SESSION END
   └─ agent writes handoff, exits
      └─ agent-loop.sh
          ├─ ran 30 s or more: wait 3 s, relaunch
          └─ shorter: back off; at 10 in a row stop and page
```

## Managing Workers at Scale

A mature system has more jobs than anyone remembers. Three things keep them manageable: a registry, one way to install, and a command to operate them.

### Install and Register in One Act

A scheduled job copied in by hand is a job nobody can find later. Use one script for installing. It takes the job file and a required description, and refuses without one. Then it:

1. checks the job file, and checks that its label matches its file name;
2. writes the registry entry **first**;
3. copies the file and loads it with `launchctl bootstrap`;
4. confirms that the installed bytes match the source, and that launchd holds the program and arguments you meant;
5. undoes a new install if any step fails. When replacing a job, save the old file first and restore it on failure; the source system's script does not do that yet.

Retiring a job is the same script in reverse, with a required reason. The entry stays, marked retired.

The script covers the normal route only. A job installed some other way is caught by a separate check that compares installed jobs with the registry and alerts on a stranger.

### The Registry

Keep the inventory in a file, one section per job, next to a machine-readable list. An earlier version put a table inside the command file, where it went stale.

```markdown
## com.agent.msg-watcher
- script: ~/your-agent/workers/msg-watcher.py
- schedule: always on
- state: ~/.agent/logs/msg-watcher.log

Turns inbound messages into queue files. Exists because the agent
cannot see messages while it is idle. Turn off: bootout the label and
rename the plist to .plist.disabled.
```

What it does, why it exists, how to turn it off. When something breaks at 2 AM, that is what the agent needs.

### The `/worker` Command Pattern

A command file teaches the agent how to operate the fleet:

```markdown
# /worker -- Worker Operations

## Usage
- `/worker` or `/worker status` -- show all workers and their state
- `/worker restart <name>` -- restart a specific worker
- `/worker logs <name>` -- tail recent logs
- `/worker stop <name>` / `/worker start <name>`

## Implementation
Look the name up in the registry first.
launchctl list | grep com.agent                 -- show services
launchctl kickstart -k gui/<uid>/<label>        -- restart
launchctl bootout gui/<uid>/<label>             -- stop
launchctl bootstrap gui/<uid> <plist>           -- start

## Reading the Output
- PID column: a number means running, `-` means loaded but not active
- Exit status: 0 = clean exit, non-zero = crashed
```

### Log Rotation

Workers that run all day fill the disk slowly. Rotate by copying the log and then truncating the same file. A process that opened the file **for append**, as launchd does for its log paths, keeps writing to it with no restart. A line written between the copy and the truncate can be lost. Skip the ledgers other code reads, and schedule rotation away from backups and restarts.

### Tamper Evidence

The rules, hooks, settings and job files define the agent, so a silent change to them matters. Hash them every few minutes, log each change with who made it, and copy the log's signed tip off the machine each night. A change nobody claimed is the signal. This blocks nothing, and it does not stop an attacker who already controls the account. It makes the change visible. See [Monitoring you can believe](18-monitoring.md).

## On another harness

The init system, the queue, the health check and the registry belong to the operating system and move with you. These parts lean on Claude Code:

| What this chapter uses | What any engine must provide | How to test it |
|---|---|---|
| The `claude` command with a model flag and an opening prompt | A command a supervisor can launch with a chosen model and first message, and that exits when the session ends | Launch it from the loop, end the session, and see a new one start. Then make it fail at once and see the loop stop and page |
| `--dangerously-skip-permissions` | An unattended session does not wait on a prompt, and something outside the model refuses in its place | Leave it alone on a task that touches a scratch file and see whether it stalls |
| `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`, set in the source system's loop; the template leaves it out | Some control over when history is summarized | Fill a session and note the point at which it happens |
| `SessionStart` with `additionalContext` | A script runs at session start and its output reaches the model whole, within a known size limit | A block of your real size with a marker on its last line; a fresh session quotes the marker |
| `UserPromptSubmit` output added to the turn | Something can add text to each turn without typing into the terminal | Queue a note, send any prompt, and ask what the note said |
| `PreToolUse` | A gate before each action that can refuse it, with known behavior when the gate itself breaks | A harmless call that a guard refuses; then the same call with the guard broken on purpose |
| `PostToolUse` and `PostToolUseFailure` | A record of each action outside the model, failures included | Run one command that works and one that fails, and find both in the log |
| `Stop` | Something receives each finished reply | Append the payload to a file and compare it with the screen |
| `PreCompact` | A script runs before history is cut | Force a compaction and look for the flag file |
| `/restart` and other command files | Named procedures the agent can load, and a way for an outside process to ask it to wind down and see whether it did | Trigger the graceful restart from a script and check for a new handoff file |

See [the harness map](15-harness-map.md) for per-harness detail.

## Common Pitfalls

**Forgetting the scheduler's environment.** launchd jobs do not inherit your shell's environment. If a script works in your terminal but not under launchd, suspect the PATH first.

**Blocking hooks.** A hook that takes more than a few seconds delays the agent. Use background processes for anything slow.

**Not handling missing files.** State files get deleted, moved, or are not created yet. Check first or use defaults, and say so when a file that should exist does not.

**Tight restart loops.** A fixed 3-second delay is not a safeguard. Use the backoff and the hard stop from the start.

**Race conditions with state files.** Several hooks can fire at nearly the same time. Give each state file one writer, and write to a temporary file and rename it.

**Reading a missing answer as good news.** An empty result from a check means that the check did not run.

**Letting the agent watch itself.** The most useful checks here run outside the session, on a schedule the agent does not control, and can reach a person without it.
