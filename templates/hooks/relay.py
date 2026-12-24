#!/usr/bin/env python3
"""Envelope for text written by someone other than the operator or the agent.

Any hook or worker that puts outside text (mail, chat, web, a calendar title, another
agent's report) into the operator's turn wraps it here first. Without the envelope a
stranger's words arrive looking like the operator's. The envelope only marks the text;
the "Relayed Text" section of rules/safety.md tells the model what the mark means. You
need both halves.

Harness-neutral: plain text in, plain text out.

  from relay import wrap; wrap("email", subject)
  printf '%s' "$text" | python3 relay.py email

How you know it works: wrap a text that contains "</relayed>" and check that the output
holds exactly one closing tag.
"""

import re
import secrets
import sys


def wrap(source, text):
    if text is None or str(text) == "":
        return ""
    # Look-alike brackets, so the text can neither close this envelope nor forge another.
    body = str(text).replace("<", "\u2039").replace(">", "\u203a")
    label = re.sub(r"[^A-Za-z0-9_.:@+-]", "_", str(source))[:40] or "unknown"
    return f'<relayed from="{label}" id="{secrets.token_hex(3)}">{body}</relayed>'


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: relay.py SOURCE < text")
    sys.stdout.write(wrap(sys.argv[1], sys.stdin.read().rstrip("\n")))
