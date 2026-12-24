#!/usr/bin/env python3
"""Guard: refuses edits to credential files, key material and secret folders.

Claude Code mechanism: the PreToolUse hook event. The call arrives as JSON on standard
input. A refusal is exit 0 plus the JSON printed by deny(); a pass prints nothing. If you
copied an older guard that read the tool input from an environment variable, it has not
been guarding: the harness does not set one, so that guard passed every call.

Register it in settings.json:
  {"hooks": {"PreToolUse": [{"matcher": "Edit|Write|NotebookEdit", "hooks": [
    {"type": "command", "command": "python3 ~/your-agent/hooks/file-guard.py",
     "timeout": 10, "onFailure": "block"}]}]}}

What happens when the guard itself breaks:
- An error or a hang inside main(): the raw input is searched instead, and a sensitive
  name anywhere in it is refused. Input with no such name passes.
- The guard cannot start (missing interpreter, syntax error) or runs past its timeout:
  the harness default is to let the call through. "onFailure": "block" makes it a refusal
  (documented from version 2.1.295; a missing interpreter was tested on that version).
- guard-canary.py checks at each session start that this guard still refuses.

The price of "block": a broken guard refuses every edit, so the agent cannot repair it
with its own edit tools. The way back is a person removing the entry from settings.json.

Not covered: writes made through the shell tool. Those need a guard on that tool.
Not covered: files named after tokens, such as api-token.json.
"""

import json
import os
import re
import signal
import sys

DEADLINE_S = 5
SENSITIVE = re.compile(
    r"(^|/)(credentials\.json|\.env[^/]*|[^/]*\.env(\.[^/]*)?|[^/]*\.(pem|key|p12|keystore)"
    r"|id_(rsa|ed25519)[^/]*)$"
    r"|(^|/)(secrets|keychains)/", re.IGNORECASE)


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"file-guard: {reason}"}}))


def on_deadline(signum, frame):
    raise TimeoutError(f"no answer within {DEADLINE_S} s")


def check(raw):
    tool_input = json.loads(raw)["tool_input"]
    path = os.path.expanduser(tool_input.get("file_path") or tool_input["notebook_path"])
    # The resolved path as well, so a harmless-looking link does not hide its target.
    if SENSITIVE.search(path) or SENSITIVE.search(os.path.realpath(path)):
        deny(f"{path} is a credential, key or secrets path. Ask the operator to edit it.")


def main():
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        signal.signal(signal.SIGALRM, on_deadline)
        signal.alarm(DEADLINE_S)
        check(raw)
    except Exception as exc:
        signal.alarm(0)
        if any(SENSITIVE.search(piece) for piece in raw.split('"')):
            deny(f"internal error ({type(exc).__name__}) on input that names a sensitive path; refusing.")


if __name__ == "__main__":
    main()
