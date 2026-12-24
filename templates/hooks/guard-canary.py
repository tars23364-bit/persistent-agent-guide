#!/usr/bin/env python3
"""Session-start proof that each registered guard still refuses what it must refuse.

A guard that stopped working looks the same as a guard with nothing to refuse. This runs
every registered guard the way the harness does (the registered command string, the call
on standard input) with one call it must refuse, one it must allow, and two broken inputs.
Nothing in a fixture is executed; it only reaches the guard as text.

Claude Code mechanism: reads hooks.PreToolUse from ~/.claude/settings.json and expects its
deny format. session-startup.py calls this and shows the line it prints. Run it under the
system interpreter, not the one your guards use, so one broken upgrade cannot take both.

  PASS           refused the bad call, allowed the good one, survived the broken inputs
  FAIL-OPEN      did not refuse, could not run, or is no longer registered
  FAIL-CLOSED    refused the good call
  FAIL-DEGRADED  answered a fixture through its crash handler, so it refuses only what that
                 handler refuses (file-guard.py's refuses a sensitive name in the raw input
                 and passes the rest)
  UNTESTED       registered, but has no fixture here

If the guard could not run and is registered with onFailure: block, the harness is refusing
its calls; it is reported as FAIL-OPEN here either way.

Exit 0 when nothing failed, 1 on a failure, 2 when this check itself could not run. On
exit 1 or 2, also page the operator from here with your own script.

To test the canary: in an ordinary editor, point a guard's registered command at an
interpreter that does not exist, run this, and put the command back. It must say FAIL-OPEN.
Renaming the guard file is a different test: python exits 2, which reads as a refusal.
"""

import json
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SETTINGS = Path.home() / ".claude" / "settings.json"
TIMEOUT_S = 8      # above a guard's own deadline, below session-startup.py's limit on this script


def call(tool, **tool_input):
    return {"hook_event_name": "PreToolUse", "session_id": "guard-canary",
            "tool_name": tool, "tool_input": tool_input}


# guard file name -> (a call it must refuse, a call it must allow)
FIXTURES = {
    "file-guard.py": (call("Write", file_path="/tmp/guard-canary/x.pem", content="x"),
                      call("Write", file_path="/tmp/guard-canary/notes.md", content="x")),
}


def run_guard(command, stdin_text):
    """Returns 'deny', 'pass', 'crashed' (refused, with "internal error" in the reason, as
    file-guard.py does), or a description of how the guard broke."""
    try:
        done = subprocess.run(["/bin/sh", "-c", command], input=stdin_text,
                              capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "timed out"
    if done.returncode == 2:
        return "deny"
    if done.returncode != 0:
        return f"exit {done.returncode}"
    if not done.stdout.strip():
        return "pass"
    try:
        answer = json.loads(done.stdout)["hookSpecificOutput"]
        decision = answer["permissionDecision"]
    except Exception:
        return "unreadable answer"
    if decision == "deny" and "internal error" in str(answer.get("permissionDecisionReason")):
        return "crashed"
    return "deny" if decision == "deny" else "pass"


def judge(command, fixture):
    bad, good = fixture
    inputs = [json.dumps(bad), json.dumps(good), "not json", "[]"]
    with ThreadPoolExecutor(len(inputs)) as pool:
        refused, allowed, *broken = pool.map(lambda text: run_guard(command, text), inputs)
    for result in (refused, allowed, *broken):
        if result not in ("deny", "pass", "crashed"):
            return f"FAIL-OPEN ({result})"
    if "crashed" in (refused, allowed):
        return "FAIL-DEGRADED (guard crashed on a fixture)"
    if refused != "deny":
        return "FAIL-OPEN (bad call allowed)"
    return "PASS" if allowed == "pass" else "FAIL-CLOSED (good call refused)"


def main():
    try:
        settings = json.loads(SETTINGS.read_text())
        commands = {}
        for entry in settings.get("hooks", {}).get("PreToolUse", []):
            for hook in entry.get("hooks", []):
                if hook.get("type") == "command":
                    commands[Path(shlex.split(hook["command"])[-1]).name] = hook["command"]
    except Exception as exc:
        print(f"[guard-canary] COULD NOT RUN ({type(exc).__name__}: {exc}). Guards untested.")
        return 2
    results = {name: "FAIL-OPEN (not registered)" for name in FIXTURES if name not in commands}
    known = {name: command for name, command in commands.items() if name in FIXTURES}
    results.update({name: "UNTESTED" for name in commands if name not in FIXTURES})
    if known:
        with ThreadPoolExecutor(len(known)) as pool:
            results.update(zip(known, pool.map(lambda n: judge(known[n], FIXTURES[n]), known)))
    passed = sum(r == "PASS" for r in results.values())
    line = f"[guard-canary] {passed}/{len(results)} PASS"
    line += "".join(f"; {name}: {r}" for name, r in results.items() if r != "PASS")
    print(line)
    return 1 if any(r.startswith("FAIL") for r in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
