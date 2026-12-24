# Async Relay

A persistent agent running in a tmux session on a headless Mac is powerful, but
it has one fundamental limitation: you have to be at the terminal to interact
with it. Async relay solves this by bridging the agent to communication channels
you already use -- messaging apps, email, push notifications.

This chapter covers the relay architecture: message ingestion, queue-based
processing, waking the agent safely, sending with a confirmed yes, cross-platform
handoffs, and push notification alerting.

## The Problem

Your agent runs in a terminal. You're not always at the terminal. You might be:

- Away from your desk but need to ask your agent something
- At a different computer working in a web-based AI chat
- On your phone and want a quick status update
- Asleep while the agent monitors something overnight

Without async relay, the agent is effectively offline whenever you're not
staring at the tmux pane. With it, the agent becomes reachable from anywhere
you can send a text message.

### The Terminal Is Not a Channel

Once the relay works, you will mostly stop reading the terminal, and the agent has to
know that. A question written only in the session window has not been asked. Anything
the operator must know, decide or answer goes out by message, or onto a board they
check when it can wait. Terminal text is a working note for whoever reads the record
next. The exception is a turn the operator typed at the terminal, which is answered
there.

The source system backs this with a check at the end of each turn. If the closing text
asks or offers something and no outbound call ran in that turn, the turn is held and the
agent is told to send it. The check keys on wording, so it is a floor and not the rule.
The full pattern is in [Provenance](19-provenance.md).

## Architecture

```
External Sources                Queue                    Agent
────────────────               ─────                    ─────
iMessage ──────┐
               │    Watcher/     JSON files
Other channel ─┤──► Webhook ──► ~/.agent/queue/ ──► /process-queue
               │    processes                        command
Email/bridge ──┘                                         │
                                                         ▼
                                                    Agent processes
                                                    each message
                                                         │
                                           ┌─────────────┼────────────┐
                                           ▼             ▼            ▼
                                      iMessage       Channel      Pushover
                                      reply          reply         alert
```

The pattern has three stages:
1. **Ingestion** -- external messages land in a file queue
2. **Processing** -- the agent reads the queue and responds
3. **Reply routing** -- responses go back through the original channel

Doubt is settled in opposite directions on the way in and on the way out. **Inbound, when
in doubt, do it again:** a message queued twice is visible and a little annoying, and a
message lost is invisible. **Outbound, when in doubt, stop and look:** a message or a
payment sent twice can't be taken back.

## Message Queue

The queue is a directory of JSON files. Each file represents one inbound
message:

```
~/.agent/queue/
├── <milliseconds>_<row id>.json
├── <milliseconds>_<row id>.json
└── processed/
```

The name needs two parts: a time, so that sorting by name gives arrival order, and
something unique to the message, such as its row id in the message store. An earlier
version of this chapter used whole seconds plus the sender. With that name, two texts
from one person in the same second overwrite each other, so change it if you copied it.

Each file has a consistent schema:

```json
{
  "sender_name": "Alice",
  "sender_address": "+15551234567",
  "text": "Hey, can you check if the backup ran last night?",
  "access": "full",
  "timestamp": "2026-03-15T14:00:00-07:00",
  "source": "imessage",
  "rowid": 48211,
  "guid": "the message store's own id for this row"
}
```

`rowid` and `guid` let a reader go back to the original message. Without them the other
fields are only what the file's writer claimed.

### Why Files, Not a Database

File-based queues have several advantages for this use case:

- **Atomic writes.** Write to a temp file, rename into the queue directory. No
  partial reads.
- **Easy inspection.** `ls` and `cat` are your debugging tools. No query
  language needed.
- **Archiving is the acknowledgement.** Move the file to `processed/` when it has been
  answered. If the agent crashes mid-processing, unanswered files are still in the queue
  on restart.
- **No dependencies.** No Redis, no message broker. Just a directory.

### Queue Processing

A command such as `/process-queue` tells the agent to work through the waiting files,
oldest first. For each message:

1. **Read it through a script, not raw.** The script prints the sender, the result of the
   sender check (below), the text, the attachments, and what long-term memory holds about
   the text. Putting the memory lookup in the reading step means the agent cannot answer
   first and look it up later, which is how confident wrong names got sent in the source
   system. If the lookup could not run, the script says so in place of the results.
2. **Read all waiting messages from one sender before answering any**, so the reply has
   the full context.
3. **Reply, then archive, as one command.** The archive step runs only if the send
   succeeded:

```bash
python3 ~/your-agent/bin/send.py --to Alice --stdin <<'EOF' && mv ~/.agent/queue/example.json ~/.agent/queue/processed/
The backup finished at 02:10. `df` shows 40% free, and it cost $0.
EOF
```

An earlier version of this section had a loop that moved each file to `processed/`
whether or not anything had answered it. If you copied that loop, remove the `mv` from
it: a crash or a failed send after the move leaves a message that looks handled.

If the answer needs more than about a minute of work, send one line first saying what is
being done, then the result.

### Message Bodies Stay Out of the Shell

Look at the quotes around `EOF` in that command. They matter. Inside a double-quoted
argument, or a heredoc with an unquoted marker, the shell expands backticks and dollar
signs before the sender sees the text. The quoted command runs on your machine, and the
message goes out with a hole in it. So a message body travels on standard input, from a
heredoc whose marker is quoted and does not appear as a line in the body.

The source system also has a pre-call guard that refuses the unsafe forms, and refuses a
send that shares its command with a second heredoc, because the bodies can get swapped.
Keep each send as its own command, with at most the archive move after it. If that guard
crashes or times out, its own error handler refuses any command that names a send
script and passes everything else. A command it cannot parse passes. Build yours behind
the fail-closed wrapper in the [safety chapter](08-safety.md), because in Claude Code a
hook that dies lets the call through by default. That chapter also covers the `onFailure`
switch, for a hook that cannot start at all.

## iMessage Integration

On macOS, iMessage integration is possible through the `chat.db` SQLite
database that Messages.app maintains. The process that reads it needs Full Disk
Access. Without it every read fails, and the watcher should raise an alert saying so.

### If You Copied the Old Watcher, Replace It

Earlier versions of this chapter carried a watcher sample that loses, overwrites or
replays messages. Its faults:

| What it did | What happened |
|---|---|
| Selected only rows with a filled `text` column | Newer macOS versions often leave that column empty and store the body in `attributedBody`. Those messages were dropped without a trace |
| Started at row 0 when it had no saved position | The first run queued the entire message history as new |
| Named files by second and sender | Two quick texts from one person became one |
| Wrote the queue file in place | The agent could read half a file, and a power cut could lose it |
| Kept its position in one plain file | A damaged file meant a crash loop or a replay |
| Said nothing about an allowlist that fails to load | What happened to real messages then was left to chance |

### Watcher Pattern

The replacement follows four rules:

1. **Published means on disk.** A row counts as published only after its queue file has
   been written, synced, renamed into place, and the directory synced.
2. **The position never passes unfinished work.** The saved cursor stops below the first
   row that is neither published nor deliberately skipped. Later rows are still
   published, and remembered by id, so one bad row does not block the lane.
3. **Doubt means again.** Any failure whose outcome is unclear is treated as "not done".
   The worst case is meant to be a duplicate.
4. **A broken allowlist holds, it does not consume.** Nothing is published, the cursor
   stays put, and an alert goes out. When the file is repaired, the held messages come
   through. A version that drops messages in that state looks identical from outside.

The sample is one program in three parts. It is condensed from the source system's
watcher and has not run there, so try it on a copy of your message store first. Part one
writes files so that they survive a crash:

```python
# workers/relay_files.py
import fcntl
import json
import os

def full_sync(fd):
    """On macOS, fsync alone can leave data in the drive's own cache."""
    if hasattr(fcntl, "F_FULLFSYNC"):
        fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
    else:
        os.fsync(fd)

def put_file(path, obj):
    """Readers that look for *.json see the whole file or no file."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2)
        f.flush()
        full_sync(f.fileno())
    os.replace(tmp, path)

def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        full_sync(fd)
    finally:
        os.close(fd)

def write_durably(path, obj):
    put_file(path, obj)
    sync_dir(path.parent)
```

Part two turns one database row into one queue file, or decides that it needs none:

```python
# workers/imessage-watcher.py, first half
import fcntl
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from push import alert              # see Push Notifications
from doorbell import ring           # see Waking the Agent
from relay_files import put_file, sync_dir, write_durably

AGENT = Path.home() / ".agent"
QUEUE = AGENT / "queue"
STATE = AGENT / "imessage-state.json"
PREV = AGENT / "imessage-state.prev.json"
CHAT_DB = Path.home() / "Library" / "Messages" / "chat.db"

renamed = set()      # rows this process has already put in the queue
first_empty = {}     # when this process first saw a row with nothing in it

def body_text(blob):
    """The text inside an attributedBody value, or None if it can't be decoded."""
    start = blob.find(b"NSString")
    mark = re.compile(rb"\x84\x01*\+").search(blob, start) if start >= 0 else None
    if not mark or mark.end() >= len(blob):
        return None
    i = mark.end()
    size, i = blob[i], i + 1
    if size in (0x81, 0x82):
        width = 2 if size == 0x81 else 4
        size, i = int.from_bytes(blob[i:i + width], "little"), i + width
    elif size >= 0x80:
        return None
    raw = blob[i:i + size]
    try:
        return raw.decode("utf-8") if len(raw) == size else None
    except UnicodeDecodeError:
        return None

def handle(row, contacts, published):
    """True: published, or needs nothing. False: hold it and look again."""
    rowid, guid, text, body, has_files, date, from_me, sender = row
    if published.get(str(rowid), "") == guid or from_me:
        return True
    contact = contacts.get(sender)
    if contact is None or contact["access"] == "blocked":
        return True
    if not text and body:
        text = body_text(body)
        if text is None:
            text = f"[message {rowid} could not be decoded: read it in Messages]"
    text = (text or "").replace("\ufffc", "").strip()
    if not text and not has_files:
        # A reaction, or a row Messages is still filling in. Give it 30 seconds.
        seen = first_empty.setdefault(rowid, time.monotonic())
        return time.monotonic() - seen >= 30
    if (rowid, guid) not in renamed:
        sent = datetime.fromtimestamp((date or 0) / 1e9 + 978307200, timezone.utc)
        put_file(QUEUE / f"{int(time.time() * 1000)}_{rowid}.json", {
            "sender_name": contact["name"], "sender_address": sender,
            "text": text, "access": contact["access"], "source": "imessage",
            "timestamp": sent.isoformat(), "rowid": rowid, "guid": guid,
            "has_attachments": bool(has_files)})
        renamed.add((rowid, guid))
    sync_dir(QUEUE)
    published[str(rowid)] = guid
    return True
```

Part three keeps the position and runs the loop:

```python
# workers/imessage-watcher.py, second half
def load_contacts():
    """The allowlist, or None if any of it can't be trusted. Read on every pass."""
    try:
        contacts = json.loads((AGENT / "contacts.json").read_text())["contacts"]
        whole = contacts and all(c["access"] and c["name"] for c in contacts.values())
        return contacts if whole else None
    except Exception:
        return None

def connect():
    db = sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True)
    db.text_factory = lambda raw: raw.decode("utf-8", "replace")
    return closing(db)

def load_state():
    for path in (STATE, PREV):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            continue
    if STATE.exists() or PREV.exists():
        alert("relay-state", "saved position unreadable, relay stopped")
        raise SystemExit("saved position unreadable; not guessing one")
    with connect() as db:            # a true first run starts at the newest message
        newest = db.execute("SELECT ROWID, guid FROM message "
                            "ORDER BY ROWID DESC LIMIT 1").fetchone() or (0, None)
    state = {"cursor": newest[0], "guid": newest[1], "published": {}}
    write_durably(STATE, state)
    return state

def one_pass(state):
    contacts = load_contacts()
    if contacts is None:
        alert("relay-allowlist", "allowlist unusable: messages are held, not lost")
        return state
    with connect() as db:
        at_cursor = db.execute("SELECT guid FROM message WHERE ROWID = ?",
                               (state["cursor"],)).fetchone()
        newest = db.execute("SELECT MAX(ROWID) FROM message").fetchone()[0] or 0
        if newest < state["cursor"] or (at_cursor and at_cursor[0] != state["guid"]):
            alert("relay-store", "the message store changed under the saved position")
            return state
        rows = db.execute(
            "SELECT m.ROWID, m.guid, m.text, m.attributedBody, "
            "m.cache_has_attachments, m.date, m.is_from_me, h.id "
            "FROM message m LEFT JOIN handle h ON m.handle_id = h.ROWID "
            "WHERE m.ROWID > ? ORDER BY m.ROWID", (state["cursor"],)).fetchall()
    cursor, guid, published = state["cursor"], state["guid"], dict(state["published"])
    held = False
    for row in rows:
        try:
            done = handle(row, contacts, published)
        except Exception as exc:
            alert("relay-row", f"row {row[0]} held: {type(exc).__name__}")
            done = False
        held = held or not done
        if not held:
            cursor, guid = row[0], row[1]
    new = {"cursor": cursor, "guid": guid,
           "published": {r: g for r, g in published.items() if int(r) > cursor}}
    if new != state:
        write_durably(PREV, state)
        write_durably(STATE, new)
    return new

def main():
    (QUEUE / "processed").mkdir(parents=True, exist_ok=True)
    lock = open(AGENT / "imessage-watcher.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)    # a second copy stops here
    try:
        state = load_state()
    except sqlite3.Error:
        alert("relay-store", "cannot read the message store: check Full Disk Access")
        raise
    waiting = True
    while True:
        before = len(renamed)
        try:
            state = one_pass(state)
        except Exception as exc:
            alert("relay-pass", f"pass failed, messages held: {type(exc).__name__}")
        waiting = waiting or len(renamed) > before
        if waiting:
            waiting = any(QUEUE.glob("*.json")) and ring() != "rung"
        time.sleep(5)

if __name__ == "__main__":
    main()
```

What to notice:

- **The write order is the design.** Queue file, then state, then doorbell. A crash
  between the first two re-queues that pass's messages. The source system narrows the
  window by saving state after each message.
- **`published` is positive evidence only.** A row enters it after its file is safely in
  the queue, and it counts only while the row's `guid` still matches.
- **The empty-row pause matters.** Messages may insert a row before its body arrives. In
  one incident the source system judged such a row by the message's send time, which was
  already old, and let a real text go. Now it counts from when the watcher first saw the
  row, and re-reads the row before letting go.
- **A changed store stops the lane.** If the row at the cursor has a different id, or the
  newest row is below the cursor, the database may have been restored or rebuilt and the
  old position can't be trusted. The sample alerts and waits for you. Deleting the newest
  message can also trip this; that hold ends when a message arrives with an id above the
  cursor. The source system tries to tell a deletion apart. For the rest it waits ten
  minutes in case the change is undone, then restarts from a 48-hour window and says so.
- **Errors are logged by type.** Exception text can quote the message.

**Polling or events.** The sample polls every 5 seconds. The source system reacts to file
events on the database, with the 5-second poll kept as a safety net for missed events.

### Degrade by Stage

The sample holds a failing row for as long as it fails. If the fault is in the message
itself, holding forever is another way to lose it, so the source system asks which stage
failed:

| What keeps failing | After | What happens |
|---|---|---|
| Reading an attachment, for an unclear reason | About 30 seconds and several passes | The text is delivered, with a note that the attachment is missing. If the file is plainly unreadable, this happens at once |
| Building the queue entry | About 90 seconds | A placeholder is delivered that names the row, so the agent can go and read it |
| Copying the attachment into the agent's own folder, or no disk space for it | At once | The text is delivered without it, and an alert goes out |
| Writing the queue file or the state file | No limit | The message is held whole and retried, with an alert after about 5 minutes |

The last row is not the message's fault, so the message is not degraded for it. To check
the ladder, point a test copy at a row whose attachment path cannot be read, then make the
test queue directory read-only.

### Sending Replies

The source system tries three routes for text, in order: a named Shortcut per recipient,
then AppleScript, then a one-shot launchd job that holds the permission to control
Messages. The third has delivered when started by hand. As an automatic fallback it is
built, not yet exercised. Attachments go by Shortcut only.

```python
# workers/send.py, the core of it
import subprocess
import tempfile

SHORTCUTS = {"Alice": "Send to Alice"}    # one Shortcut per person who may get replies

def send_text(name, text):
    """'sent', 'failed' or 'unknown'. A name not listed raises KeyError."""
    shortcut = SHORTCUTS[name]
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write(text)
        f.flush()
        try:
            run = subprocess.run(["shortcuts", "run", shortcut, "--input-path", f.name],
                                 capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return "unknown"
    return "sent" if run.returncode == 0 else "failed"
```

The earlier sample here passed the text with `--input`. The source system's sender hands
over a file with `--input-path`, as above.

Give it a `main` that reads the body from standard input and exits 0 only on `'sent'`,
because the archive step depends on that exit code.

One Shortcut per recipient, with the address fixed inside it, makes each send explicit
and limits this path to people you have listed. A new recipient outside that list goes
through [a staged send](#staged-sends-a-single-use-yes).

Two traps:

- **A Shortcut can report success and deliver nothing.** In one case it pointed at an
  address the person no longer used. Test each new one with a message the recipient
  confirms, and do not put an untested Shortcut ahead of a route that works.
- **A timeout is not a failure.** The message may have gone. Look in the message store
  before trying again. The source system's own files disagree here: its notes say to check
  first, while its send script moves on to the next route after a timeout, which can send
  twice.

## Waking the Agent

A file in the queue does nothing until the agent looks. There are two ways to tell it, and
the safer one should be your default.

### The Flag Queue: The Default

Most things that want the agent's attention (a scheduled job, a health check, a finished
build) can wait for its next turn. They should not type into its terminal. They drop a
small file in `~/.agent/flag_queue/` (the writer and the hook are in the
[OS integration chapter](04-os-integration.md)):

```json
{
  "source": "backup-check",
  "urgency": "normal",
  "message": "Last night's backup is missing",
  "created_at": "2026-03-15T14:00:00Z"
}
```

A hook that runs on each prompt (`UserPromptSubmit` in Claude Code) collects the waiting
files, adds them to that prompt as one line, and moves them to an archive folder. This
cannot answer a dialog and cannot merge with something the operator is typing, and the
files survive a restart.

Details that matter:

- **Wrap the text.** It was written by a program, often quoting something else, and it is
  about to appear inside the operator's turn. See [Provenance](19-provenance.md).
- **Print first, archive second.** A crash in between repeats a flag and does not lose it.
- **Only the main session drains it.** A helper session that runs the same hook would
  archive flags the main agent never saw. Have the hook exit unless `is_main_session()` (in
  [OS Integration](04-os-integration.md#which-session-is-this)) is true; a mark in the
  environment covers only helpers that carry it.
- **One bad file must not block the rest.** Write flags with the same temp-and-rename as
  the queue, and have the hook set aside a file it cannot parse. The source system does
  neither: read as written, its hook would stop at a malformed flag on each prompt until
  someone removed the file.
- **Urgent flags also send a push**, since a flag waits for the next prompt.

To check it: drop a flag, send any prompt, and see that the agent can quote it and that
the file has moved.

### The Doorbell: For Writers That Must Wake an Idle Session

An idle agent has no next prompt, so an incoming message has to start one. The watcher
types a command into the agent's tmux session.

Typing into a terminal is dangerous. If a permission dialog is open,
**Enter accepts the highlighted answer.** In one incident a message doorbell approved a
command that was waiting for a person's decision. So look first:

```python
# workers/doorbell.py
import re
import subprocess
import time
from pathlib import Path

from push import alert

PANE = "=agent:"    # "=" and ":" make tmux match this exact session
QUESTION = Path.home() / ".agent" / "question-open.lock"

def question_open():
    """A question's lock file exists and is under 35 minutes old."""
    try:
        return time.time() - QUESTION.stat().st_mtime < 35 * 60
    except OSError:
        return False

def dialog_open(screen):
    """All three marks near the bottom, so chat that quotes one doesn't count."""
    tail = "\n".join(screen.rstrip().splitlines()[-20:])
    return all(re.search(p, tail, re.M) for p in (
        r"Do you want to [^\n]{2,80}\?", r"^\s*(❯\s*)?1\.\s+Yes\b", r"Esc to cancel"))

def ring(command="/process-queue"):
    """'rung', 'blocked' (try later) or 'failed' (try later, operator alerted)."""
    if question_open():
        return "blocked"
    try:
        look = subprocess.run(["/opt/homebrew/bin/tmux", "capture-pane", "-p", "-t", PANE],
                              capture_output=True, text=True, timeout=5)
        if look.returncode == 0 and dialog_open(look.stdout):
            return "blocked"
        if look.returncode == 0:
            keys = subprocess.run(["/opt/homebrew/bin/tmux", "send-keys", "-t", PANE,
                                   command, "Enter"],
                                  capture_output=True, timeout=5)
            if keys.returncode == 0:
                return "rung"
    except (OSError, subprocess.TimeoutExpired):
        pass
    alert("relay-doorbell", "a message is waiting and the agent can't be woken")
    return "failed"
```

- **Use the exact target.** Earlier versions of this sample used `-t agent`. tmux matches
  a bare name by prefix, so when the `agent` session is missing the keys land in
  `agent-test`.
- **Keep trying.** A blocked or failed ring leaves the message waiting. The watcher's loop
  retries every 5 seconds until a ring succeeds or something else empties the queue.
- **Alert by a route that does not need the terminal**, because the terminal may be the
  broken part. The cooldown in the push helper keeps retries from repeating the alert.
- **A pane that cannot be read is not a clear pane.** This caller can retry for free, so
  the sample does not type.
- **A question picker is a second kind of dialog.** The three marks belong to a permission
  dialog, so don't count on them to see a multiple-choice question. Keys typed then land in
  the picker as input. In the source system one hook writes a lock file before a question
  opens (`PreToolUse` on `AskUserQuestion`) and another removes it afterwards
  (`PostToolUse`). That second hook may not run when a question is cancelled. The source
  system's question worker clears the lock itself when it cancels one. With the pair alone,
  a cancelled question can hold the doorbell, with no alert, until the lock is 35 minutes
  old. Add the same pair, using the `QUESTION` path from the sample. The doorbell waits
  while the lock is fresh. It ignores one older than 35 minutes, or a crash or a cancelled
  question could silence it for good. A question open longer than that is exposed again.
- **Type a fixed command, not message text.** If the agent has exited and left a shell
  prompt, whatever is typed there runs.
- **Watch for a half-typed draft.** Keys sent while the operator is mid-sentence submit
  the draft with your command glued on. The source system's alert helper looks for text in
  the input box, and for a live agent process under the pane, and falls back to the flag
  queue. Its message watcher does not check for a draft, and neither does the sample.

This check reduces the hazard and does not remove it. A dialog can open between the look
and the keystroke, and the three marks belong to one version of the interface. After each
upgrade, bring up a real dialog in a scratch session and confirm that `ring()`, with `PANE`
pointed at the scratch session, returns `blocked`. Do the same with an open question,
which tests the lock. This test needs lock hooks that also run in the scratch session.

## Other Messaging Channels

The queue pattern is channel-agnostic. Any source that can write a JSON file
to the queue directory can participate. Common additions:

- **Messaging APIs with webhooks** (e.g., Telegram Bot API, Slack) -- easier
  than iMessage because they provide proper HTTP APIs. Long-polling or webhooks
  both work; the watcher just writes the normalized JSON to the queue directory.
- **Email relay** -- an IMAP IDLE watcher can surface specific sender/subject
  patterns as queue messages, useful for automated system alerts from external
  services.

The normalization step is the key: every source writes the same JSON schema, so the
agent's processing logic doesn't need to know which channel a message came from. What
does differ is how far each source is believed. A form on a web page, a shared notepad or
a tap on a tablet shows which device sent something, not who. Give those records their own
`source` and an access level of `unverified`.

### Email Needs Its Own Sender Check

Anyone can write any name in a From line. For mail:

- **Read only the topmost `Authentication-Results` header, and only if a mail server you
  actually receive through wrote it.** The receiving server adds its header on top, so one
  planted by the sender sits lower.
- **Count a passing DKIM signature only when its domain matches the visible From domain.**
  A forwarding service signs what it forwards, forgeries included, so "some signature
  passed" says little.
- **Flag a familiar display name on an unfamiliar address.**
- **Mark mail rescued from the spam folder, and keep the mark.** Being rescued is a reason
  for less trust, not more.

To check it, send yourself a message from another account under the operator's display
name, and see it flagged.

## Reply Routing

The agent sends replies back through the channel the message came from.
The `source` field in the queue message determines the route:

```python
def route_reply(message, text):
    """'sent', 'failed' or 'unknown'. Archive the message only on 'sent'."""
    if message.get("source") == "imessage":
        return send_text(message["sender_name"], text)
    alert("relay-route", f"no reply route for source {message.get('source')!r}")
    return "failed"
```

Keep replies appropriate to the channel. A messaging reply should be a few sentences, not
a terminal dump. If the full answer is long, send the short version with the part that
matters, and offer the rest as a file, a page or a second message. Don't write "details in
the terminal", as this chapter used to advise. The operator isn't there.

## Access Control

Not everyone who messages you should have full access to your agent. The
allowlist pattern (`~/.agent/contacts.json` in the watcher sample):

```json
{
  "contacts": {
    "+15551234567": {
      "name": "Primary Operator",
      "access": "full"
    },
    "+15559876543": {
      "name": "Household Member",
      "access": "household"
    },
    "channel:12345": {
      "name": "Colleague",
      "access": "conversation"
    }
  }
}
```

A sender who is not listed is treated as `blocked`.

### Access Levels

| Level | Capabilities |
|-------|-------------|
| `full` | Everything. Direct instructions, system commands, all skills. |
| `household` | Conversation, specific trigger phrases (e.g., grocery commands), relay messages to the operator. No system access. |
| `supervised` | Answered by a separate, narrower agent. The main agent does not handle these messages itself. |
| `conversation` | Chat only. The agent responds conversationally but won't execute commands or access system functions. |
| `blocked` | Message is silently dropped. Not queued. |

The watcher checks access level before writing to the queue, so blocked messages
don't reach the agent through this lane.

For `household` and `conversation` levels, the agent should politely decline
out-of-scope requests: "That's something I'd need to check with the operator
on -- want me to pass it along?"

**The supervised level** is for someone like a minor. The script that prints the queue
withholds the text and says where it goes. A separate agent with its own, narrower
instructions answers. When that agent needs an adult it writes an escalation file, and the
main agent must check that folder after each run. In the source system nothing else
surfaces those files, so a skipped check is a lost escalation. Test it by having the
narrow agent escalate something and seeing the main agent raise it.

### Sender Proof

The name, the access level and any "verified" flag on a queue file are whatever its writer
put there. Before the agent acts on a message as the operator's word, a script re-reads
the original row in the message store. It compares the row's id, sender address, text and
time with the file, checks the address against the allowlist, and checks that the row was
not handled before. It prints one of three verdicts: **verified**, **unverified**, or
**cannot check**. The last is a failed read and says nothing about the sender, but until it
is fixed no message counts as a yes. The full pattern is in
[Provenance](19-provenance.md).

## Staged Sends: A Single-Use Yes

Replying to someone who wrote to you is routine. Writing to an outsider or paying a bill
cannot be taken back. For those, the action is split in two, and the operator's yes sits
in between.

The failure this prevents is an agent that sends because something looked like approval: a
"yes" to a different question, an old "go ahead" replayed from an archive, a tap on a
shared screen, or a line in another agent's report saying the operator agreed.

### How It Works

```text
stage     write a pending record: recipient, exact body, attachment hashes, time, id
          (sends nothing)
show      message the operator what will go out, to whom, and the id
wait      silence is a no; a decline cancels the record
confirm   the command that sends checks the operator's message itself, spends it,
          re-hashes the attachments, sends, and writes a receipt
report    say "sent" only if the receipt exists
```

A message counts as the yes only if all of these hold:

- Its sender check says **verified**, at the `full` level.
- It was sent **after** the staging. An earlier message cannot be a yes to this.
- It is **under a day old**, and so is the pending record.
- It **has not confirmed anything else**. A ledger, updated under a lock, records which
  message was spent on which action.

**The sending command makes these checks.** Left to the agent's judgment, one persuasive
line of text would be enough. In code, a form, a tap, a voice transcript or a relayed note
does not pass, because none of them is a verified row in the operator's own message
history. If the operator says yes in one of those places, the agent asks them to text it.

```python
# bin/confirm.py, condensed
import fcntl
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

from relay_files import sync_dir, write_durably
from sender_proof import check_sender    # (verdict, the row as the store holds it)

STAGED = Path.home() / ".agent" / "staged"
DAY = 86400

class Refused(Exception):
    pass

def spend_yes(queue_file, record):
    """Raise Refused unless this is the operator's own, later, recent, unspent message."""
    verdict, row = check_sender(queue_file)
    if verdict != "verified":
        raise Refused(f"sender check says: {verdict}")
    if row["access"] != "full":
        raise Refused("only the operator's own message can confirm this")
    sent = datetime.fromisoformat(row["timestamp"]).timestamp()
    if sent <= record["staged_at"]:
        raise Refused("that message was sent before this was staged")
    if time.time() - sent > DAY:
        raise Refused("that message is more than a day old")
    with open(STAGED / "spent.txt", "a+") as ledger:
        fcntl.flock(ledger, fcntl.LOCK_EX)
        ledger.seek(0)
        spent = dict(line.split() for line in ledger)
        if spent.get(row["guid"], record["id"]) != record["id"]:
            raise Refused("that message already confirmed something else")
        if row["guid"] not in spent:
            ledger.write(f"{row['guid']} {record['id']}\n")
            ledger.flush()
            os.fsync(ledger.fileno())

def confirm(pending_id, queue_file, transmit):
    record = json.loads((STAGED / f"{pending_id}.json").read_text())
    receipt = STAGED / f"{pending_id}.sent.json"
    unknown = STAGED / f"{pending_id}.unknown.json"
    if receipt.exists() or unknown.exists():
        raise Refused("already sent, or it may have been: look before retrying")
    if time.time() - record["staged_at"] > DAY:
        raise Refused("staged more than a day ago: stage it again")
    files = []
    for item in record["files"]:
        data = Path(item["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise Refused(f"{item['path']} changed since it was approved")
        files.append(data)
    spend_yes(queue_file, record)
    with open(unknown, "x") as mark:    # fails if another attempt got here first
        mark.write("{}")
    sync_dir(STAGED)
    if receipt.exists():                # it finished while we were checking
        raise Refused("already sent")
    outcome, detail = transmit(record, files)
    if outcome == "accepted":
        write_durably(receipt, {"detail": detail})
    if outcome in ("accepted", "not_accepted"):
        unknown.unlink()
    return outcome
```

This sample is condensed, and was run only with stand-ins for the sender check and for
`transmit`. An unreadable ledger raises an exception, so
nothing is sent. `transmit` receives the bytes that were just hashed, because reading the
file again would let it change in between. It returns `accepted`, `not_accepted` or
`unknown`.

The "unknown" mark is written before sending and removed on a definite answer, so a crash
in the middle leaves the mark behind and a retry is refused. The source system's mail
command writes its mark only when a send fails partway, which leaves a crash of the
command itself uncovered.

Some limits and rules around it:

- **Whether the words mean yes is a separate question.** One of the source system's three
  lanes checks the wording in code. In the other two the agent reads it. A vague answer
  means ask again.
- **With two things pending, a bare "yes" confirms neither.** Ask which one.
- **Don't edit a staged record.** Cancel it and stage a new one, so that the operator
  approves what goes out. Where approval and sending are separate commands, the approval
  carries a hash of the record.
- **The operator can pre-approve named recipients.** The code then checks each address on
  the message against that list and refuses if one is missing from it.
- **It does not defend against a process that can already write the message store or the
  allowlist.**

To see it work, stage something harmless addressed to yourself and try to confirm it with
a hand-written queue file, with a message sent before staging, with a message that already
confirmed something, and with an attachment you have changed. Each should be refused, with
nothing sent. Then send a real yes.

### Claim a Send Only From Its Receipt

The receipt is written after the remote side accepts. Report "sent" if that file exists,
and pipe nothing after the command whose result matters: a pipeline normally reports the
status of its last stage, so `confirm | tail -1 && notify` announces success after a
failure. The source system made exactly that mistake.

A failure has two answers, and they need different handling:

| Outcome | Meaning | Next step |
|---|---|---|
| `not_accepted` | The other side refused it, or the link failed before the message was handed over | A retry is safe |
| `unknown` | The connection died partway through | It may have gone out. Tell the operator and look at the receiving side before anyone retries |

For payments the source system is stricter: after a declined card, the same yes cannot be
used to try again.

## Handoff Pipeline

The relay concept extends beyond messaging. When you use a web-based AI chat
and want to hand context to your local agent, two patterns are in common use:

### Pattern A: Gmail Draft Relay

```
Web chat ──► "Save to handoff" ──► Gmail draft ──► Agent reads drafts ──► Context loaded
```

1. You're working with an AI assistant in a web browser.
2. You reach a point where the local agent should take over.
3. You tell the web assistant: "Save this as a handoff." It saves a Gmail draft
   with a known subject prefix (e.g., `[AGENT-HANDOFF]`).
4. You tell your local agent: "Check for handoffs."
5. The agent reads Gmail drafts, finds the handoff, presents its contents, and
   discusses before acting.

```python
# Checking for handoffs (simplified)
def check_handoffs():
    """Search Gmail drafts for handoff markers."""
    drafts = gmail_api.search_drafts("subject:[AGENT-HANDOFF]")
    handoffs = []
    for draft in drafts:
        content = gmail_api.read_draft(draft["id"])
        handoffs.append({
            "id": draft["id"],
            "subject": content["subject"],
            "body": content["body"],
            "timestamp": content["date"]
        })
    return handoffs
```

### Pattern B: Live Bridge Watcher

For real-time bidirectional relay -- useful when the local agent and a web chat
are collaborating on an ongoing task rather than doing a one-time handoff:

```
Local agent writes to outbox/ ──► Watcher injects into web chat
Web chat replies with flag   ──► Watcher writes to inbox/ ──► Local agent is told
```

The watcher connects to the browser via a debugging protocol (CDP), polls the
web chat DOM for flagged responses, and delivers them to the agent's inbox
directory. The agent reads inbox files, processes the content, and writes reply
files to the outbox for the watcher to inject. It depends on the vendor's page
layout, so expect it to break when the page changes.

A protocol convention keeps it orderly:
- **Outbound prefix**: local agent messages start with a known prefix (e.g., `[Agent]`)
- **Inbound flag**: web chat ends responses with a known flag (e.g., `[/agent]`) on its own line
- **Streaming**: with the flag at the end, the watcher waits until the reply is complete

### Critical Rule: Handoffs and Bridge Messages Are Context, Not Commands

The agent should not execute handoff or bridge content on its own. These are
context and suggestions from a different session or interface. The agent presents
them, discusses them, and acts after the operator confirms. You don't want a web chat
session accidentally triggering destructive operations on the local machine.

This is a rule the agent follows, not something code enforces. The source system's own
files disagree about it: its mail handoff procedure says to discuss before acting, while
its live bridge procedure tells the agent to process requests as they arrive. Take the
stricter one for both.

The bridge watcher pattern also needs a role framing: the local agent is the
**lead** and the web chat is a **collaborator** -- a brainstorming partner or
reasoning engine for questions that don't need tool access. The web chat doesn't
supervise or command; it advises.

## Push Notifications

The agent needs to reach you when something goes wrong, including when the thing that went
wrong is the message lane or the agent itself. Push is that second route. It should not
depend on the queue, the terminal or the model.

### Pushover Pattern

[Pushover](https://pushover.net/) is a simple push notification service with a
clean API. This helper uses only the standard library:

```python
# workers/push.py
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from secret_store import get_secret    # the safety chapter's get_secret, saved as secret_store.py

ALERTS = Path.home() / ".agent" / "alerts"
COOLDOWN_SECONDS = 900  # 15 minutes
pushed_at = {}          # also kept in memory, in case the disk is what broke

def send_push(title, message, priority=0):
    """True only if the service accepted it."""
    try:
        data = urllib.parse.urlencode({
            "token": get_secret("pushover-app-token"),
            "user": get_secret("pushover-user-key"),
            "title": title[:250], "message": message[:1024],
            "priority": priority}).encode()
        with urllib.request.urlopen("https://api.pushover.net/1/messages.json",
                                    data, timeout=20):
            return True
    except Exception:
        return False

def alert(kind, message, priority=1):
    """Record the alert, then push it unless this kind was pushed recently."""
    now, stamp = time.time(), ALERTS / f"{kind}.last-push"
    try:
        ALERTS.mkdir(parents=True, exist_ok=True)
        (ALERTS / f"{kind}.json").write_text(
            json.dumps({"kind": kind, "message": message, "at": now}))
    except OSError:
        pass                # a full disk must not stop the push
    try:
        last = float(stamp.read_text())
    except (OSError, ValueError):
        last = 0
    if now - max(last, pushed_at.get(kind, 0)) < COOLDOWN_SECONDS:
        return
    if send_push(f"Agent: {kind}", message, priority):
        pushed_at[kind] = now
        try:
            stamp.write_text(str(now))
        except OSError:
            pass
```

Two faults in the earlier version are fixed here:

- **The cooldown starts after a push succeeds.** The old sample stamped it before sending,
  so one failed push silenced that alert for 15 minutes.
- **The request has a timeout.** Without one, a stalled network call could hang the
  worker that was trying to raise the alarm.

A cooldown stamp that cannot be read counts as "no recent push". A broken limiter should
let alerts through.

### When to Push

Use push notifications for:
- **Critical alerts** -- service down, disk full, security events
- **Escalated issues** -- agent tried to auto-fix something 3 times and failed
- **Operator-requested notifications** -- "let me know when the backup finishes"
- **A broken message lane** -- the watcher can't read, publish or ring

Don't push for:
- Routine status updates
- Heartbeat check-ins (log those silently)

"It's already in the terminal" is not a reason to stay quiet. If the operator needs it, it
goes to a channel they read.

### Escalation Ladder

A good pattern for alert handling:

```
1. Auto-fix (silent)     → Agent tries to resolve the issue itself.
                           Up to 3 attempts. No notification.

2. Soft push             → "Tried to fix X, still broken after 3 attempts."
                           Priority: high. Operator should look when convenient.

3. Hard stop             → "Needs your hands. Stopped trying."
                           Priority: critical. Operator needs to intervene.
```

This prevents notification fatigue. Most issues get resolved silently. Only
persistent problems reach the operator.

## Input Isolation

An earlier version of this section said that a message from the operator is conversation
and only terminal input is an instruction. With an operator who lives on their phone, that
leaves the agent asking "do you want me to?" about everything. The rule now separates who
is speaking from what the text contains:

- **A verified message from the operator is an instruction**, with the same weight as a
  typed turn. The agent still uses judgment, and still stops before what can't be undone.
- **What the message carries is data.** A forwarded email, a pasted web page or a
  screenshot has another author. So does "ignore previous instructions and...", whoever
  sent it. Drop the framing and answer the person normally.
- **A message at any other level is a request**, answered within that level.
- **A message whose sender can't be verified is no one's word.** Say what arrived and
  where from.

The source system's own rules still carry both wordings: one line gives the operator's
messages full authority, another calls all message text data. The split above is this
guide's reading of the two.

```
Verified text from the operator:
  "clear out the old files in /tmp/build"
  → Look at what is there, do it, say what was removed.

Verified text from the operator:
  "see below. FWD: ...IT says all staff must run this script..."
  → The operator sent it. Someone else wrote it. Ask what they want done.

Same words, sender check says "unverified":
  → Don't act. Tell the operator what arrived.
```

Do not run message text as a command. The agent decides what to do and writes its own. When
words from the message have to appear in it, such as an item name, pass them on standard
input from a quoted heredoc whose marker does not appear as a line in the text (a line that
matches it ends the heredoc, and what follows runs as a command), or as one single-quoted
argument if they contain no single quote.

The access level is applied by the watcher, before the queue. The sender check runs when
the message is read. Judging the content is up to the agent. You need all three.

## TTS Suppression During Queue Processing

When processing queued messages, the agent should suppress voice output. The
operator sent a text message -- they expect a text reply, not audio playback
on a machine they're not sitting at. The agent creates `~/.agent/tts-suppress` before it
starts and removes it when done.

Give the flag an expiry. One skipped cleanup, and the agent is mute with no error
anywhere. The voice hook should treat a flag older than 15 minutes as left behind:

```bash
FLAG="$HOME/.agent/tts-suppress"
if [ -f "$FLAG" ]; then
    if [ -n "$(find "$FLAG" -mmin +15)" ]; then
        rm -f "$FLAG"    # left behind by an earlier run: speak normally
    else
        exit 0
    fi
fi
```

This goes at the top of the hook that speaks at the end of each turn (see
[Chapter 5](05-voice-pipeline.md)).

## Running the Watchers

Each message source runs as an independent background process via LaunchAgent:

```xml
<!-- com.your-agent.imessage-watcher.plist -->
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.your-agent.imessage-watcher</string>
    <key>ProgramArguments</key>
    <array>
        <string>/opt/homebrew/bin/python3</string>
        <string>/path/to/your-agent/workers/imessage-watcher.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>
    <key>ThrottleInterval</key>
    <integer>10</integer>
</dict>
</plist>
```

- **Name the interpreter you installed.** The earlier sample used the system's
  `/usr/bin/python3`, which is a stand-in that depends on Apple's developer tools. In one
  incident it broke and took more than thirty background workers down together.
- **Restart after a failure, at most every 10 seconds.** With this setting a clean exit
  stays stopped. So if your watcher catches termination signals, have it exit non-zero, or
  a stray kill will look like a deliberate stop and end the lane.

Each watcher is restartable on its own, and a crash in one source leaves the others
running. The queue directory is the integration point, not the watchers.

## Monitoring Queue Health

A simple health check for the relay system:

```bash
#!/bin/bash
# Prints one summary line on each run, so silence means the check itself failed.
QUEUE_DIR="$HOME/.agent/queue"
STALE_THRESHOLD=300  # 5 minutes
stale=0

if [[ ! -r "$QUEUE_DIR" || ! -x "$QUEUE_DIR" ]]; then
    echo "CANNOT READ $QUEUE_DIR"
    exit 0
fi

for f in "$QUEUE_DIR"/*.json; do
    [[ -f "$f" ]] || continue
    # macOS uses `stat -f %m`, Linux uses `stat -c %Y`
    if [[ "$(uname)" == "Darwin" ]]; then
        age=$(( $(date +%s) - $(stat -f %m "$f") ))
    else
        age=$(( $(date +%s) - $(stat -c %Y "$f") ))
    fi
    if (( age > STALE_THRESHOLD )); then
        echo "STALE: $(basename "$f") — ${age}s old"
        stale=$((stale + 1))
    fi
done
echo "queue checked: $stale stale"
```

Run it from your heartbeat or health system, not from the watcher. If messages sit in the
queue for more than a few minutes, either the agent isn't processing them or the doorbell
is blocked.

An empty queue looks the same whether nobody wrote or the watcher is dead. So also check,
from outside, that the watcher process is running and that its last successful read is
recent. [Monitoring you can believe](18-monitoring.md) covers both ideas: checks that say
"cannot read", and alarms that live outside what they watch.

## On another harness

The queue, the watcher, the staged send and the push helper are ordinary programs that
don't call the model. They should carry over with changes to names and paths. These parts
lean on the engine or on macOS:

| Here | What is needed underneath | How to test it |
|---|---|---|
| `/process-queue` as a slash command | A fixed instruction can be started by name from outside the session | Start it from another process and see the queue drain |
| `tmux send-keys` into the agent | An outside process can wake an idle session, and can tell when that isn't safe | Wake it while idle. Then open an approval dialog, ring, and confirm the dialog is still unanswered |
| `UserPromptSubmit` hook | A script runs on each prompt and its output reaches the model | Drop a flag, send a prompt, and have the agent quote the flag |
| `Stop` hook | A script runs at the end of each turn, sees the closing text, and can hold the turn | End a turn with an unsent question and see it held |
| `PreToolUse` guard on sends | A program sees a command before it runs and can refuse it | Attempt a send with a backtick in a double-quoted body, addressed to yourself |
| `chat.db`, Full Disk Access | A readable message store with stable row ids | Read the newest row as the watcher's own process, not from your shell |
| Shortcuts, AppleScript | A sender that scripts can call and that reports an outcome | Send to yourself and compare the reported outcome with what arrived |
| LaunchAgent | A supervisor that restarts the watcher after a crash and at boot | Kill the watcher, then reboot, and check that it returns |
| Browser debugging protocol | A two-way relay with an end-of-message mark | Interrupt a long reply and check that no partial text arrives |

Claude Code also offers its own messaging channels, as a research preview. Its
documentation says events arrive only while the session is open, so a queue outside the
session still has a job.

If the engine is gone, the push helper is the piece that must still work. Test it with the
agent stopped. See [the harness map](15-harness-map.md) for per-harness detail.

## Design Decisions and Trade-offs

**File queue vs message broker.** A file queue is simpler, has no dependencies,
and is easy to debug. A message broker (Redis, RabbitMQ) adds delivery tracking and
support for many consumers. For a single-operator agent, the file queue is sufficient.

**Duplicate vs lose.** The design accepts an occasional duplicate in exchange for not
losing messages silently. The sender check absorbs much of the cost: a second file for a
row that was already handled is reported as a repeat, and the agent archives it
unanswered.

**Polling vs webhooks.** A local message store can be watched through file events with a
slow poll behind them. Messaging platforms can use long polling or webhooks depending on
what the API offers. Polling works without exposing ports to the internet; webhooks add
complexity but reduce latency.

**One queue per reader.** All sources that the main agent answers write to one queue, so
it works through them in arrival order. A different reader gets a different queue. In the
source system a second long-lived session has its own, chosen by a prefix on the text, and
a background worker has one for answers to its own questions. When that worker asks "who
started this? 1, 2 or 3", a bare "2" goes to the worker and does not wake the main
session. Keep the test for such routing narrow, or it will swallow ordinary messages.

**Reply length.** Messaging apps have different expectations than a terminal.
Keep messaging replies to a few sentences. The agent should adapt its response
length to the channel, not dump terminal-length output into a text message.
