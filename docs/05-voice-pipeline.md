# Voice Pipeline

A persistent agent that only communicates through text in a terminal is useful
but limited. Adding voice input and output transforms the interaction model --
you can talk to your agent while your hands are busy, and it can speak alerts
without you watching a screen.

It also puts a live microphone and a loudspeaker in a room where people live. This
chapter covers both halves: the pipeline (speech output, speech input, wake word,
push-to-talk, echo suppression) and the gates that keep it from talking to the wrong
person or recording a room that did not ask for it.

If you copied samples from an earlier version of this chapter, several of them fail as
printed. [What to change](#if-you-copied-the-earlier-samples) is listed near the end.

## Architecture Overview

The voice system has two independent halves:

```text
Voice Input                          Voice Output
─────────────                        ─────────────
Wake word ─────────────┐             Agent response
Push-to-talk key ──────┤                  │
  (presence gate:      │                  ▼
   closed on doubt)    ▼             Stop hook (POST)
                  Recorder                │
                  (hard length limit)     ▼
                       │             Speech daemon (:7700)
                       ▼             toggle, quiet hours,
                  Speech-to-text     presence gate (open on doubt),
                       │             digest, budget
                       ▼                  │
                  Reject artefacts        ▼
                       │             Audio playback
                       ▼                  │
                  Dialog check,           ▼
                  then typed or      Echo suppression flag
                  queued             (pauses the listener)
```

Input and output are controlled by separate toggles. This separation matters:
you might want voice output without wake word listening, or push-to-talk input
without the agent speaking back.

One design clarification worth calling out early: **push-to-talk (PTT) is purely an
input method.** It delivers transcribed text into the agent session. Whether the
agent speaks back is controlled by the Voice Response toggle, not by how the input
arrived.

## Two Gates, Opposite Defaults

If you have any sensor that says who is at the desk (a radar, a camera, a keyboard idle
timer), both halves can use it. They need opposite answers when the sensor is unsure:

| Gate | Refuses when | On a missing or old reading | Why |
|---|---|---|---|
| **Speaking** | The sensor positively says the operator is away, or that someone else is at the desk | Speaks | A broken sensor should not mute the agent for weeks |
| **Recording** | Anything other than a fresh, positive "the operator is here" | Refuses, with a distinct sound | A broken sensor should not open a microphone on other people |

```python
# workers/presence_gates.py
import json
import time
from pathlib import Path

PRESENCE = Path.home() / ".agent" / "presence.json"

def read_presence(max_age):
    """(state, who), or None if the reading is missing, damaged or old."""
    try:
        if time.time() - PRESENCE.stat().st_mtime > max_age:
            return None
        data = json.loads(PRESENCE.read_text())
        return data["state"], data.get("identity")
    except (OSError, ValueError, KeyError, TypeError):
        return None

def may_speak():
    seen = read_presence(180)
    if seen is None:
        return True                      # doubt: speak
    state, who = seen
    return state != "away" and who in (None, "operator")

def may_record():
    return read_presence(120) == ("present", "operator")      # doubt: refuse
```

Two details go with the recording gate. **Stopping a recording is always allowed**, with
no check. And the refusal makes a sound, so a refused press does not look like a dead key.

In the system this guide was written from, the recording gate covers the push-to-talk
key. The wake word is not presence-gated: it listens while its toggle is on. Gate it too
if other people share the room.

**To check both:** press the key with the presence file fresh, then with it deleted, then
with it an hour old. The last two should refuse. Then ask for speech in the same three
states. It should speak in each.

## The TTS Daemon Pattern

The core design decision: speech output runs as a **separate HTTP daemon**, not inside
the agent process. This matters for several reasons:

1. **No tokens spent on speaking.** The agent does not call a "speak" tool for normal
   responses. A Stop hook POSTs the response text to the daemon after each turn.
2. **Decoupled lifecycle.** The daemon survives session restarts. Voice doesn't
   break when the agent reboots.
3. **One place for the gates.** The daemon checks the toggle, quiet hours and presence
   before speaking. The agent doesn't need to know the current state.
4. **Selective override.** The agent can still ask for forced speech through a small tool
   (e.g., an urgent escalation when voice is off), but this is the exception.

### Daemon Implementation

The daemon is a lightweight HTTP server on localhost. The sample is one program in two
parts, and it has been run only with stand-ins for the audio parts. The samples import
each other by bare name. Keep `server.py`, `presence_gates.py`, `doorbell.py`, `push.py`
(the last two are in the [async relay chapter](06-async-relay.md)), the `secret_store.py`
that `push.py` imports (its import line says where that comes from) and the voice files in
one folder, or set `PYTHONPATH` in each LaunchAgent to the folders that hold them.

Part one plays audio:

```python
# workers/tts-daemon/server.py, first half
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from presence_gates import may_record, may_speak

STATE = Path.home() / ".agent"
SPEAKING = STATE / "voice-speaking"
FOLLOWUP = STATE / "voice-followup"
OVERRIDE = STATE / "voice-quiet-override"
PLAYER = ["afplay"] if sys.platform == "darwin" else ["mpv", "--no-video"]
MAX_PLAY = 120           # seconds; the listener's stale limit must be longer

_lock = threading.Lock()
_player = None
_ticket = 0              # only the newest request may play

def setting(name, default):
    try:
        return (STATE / name).read_text().strip()
    except OSError:
        return default

def take_turn():
    """Stop whatever is playing and claim the speaker."""
    global _ticket
    with _lock:
        _ticket += 1
        if _player and _player.poll() is None:
            _player.kill()
        SPEAKING.unlink(missing_ok=True)
        return _ticket

def speak(text, ticket):
    global _player
    path = synthesize(text)
    finished = False
    try:
        with _lock:
            if ticket != _ticket:
                return           # a newer request or a stop arrived meanwhile
            SPEAKING.touch()
            _player = player = subprocess.Popen([*PLAYER, path])
        try:
            finished = player.wait(timeout=MAX_PLAY) == 0
        except subprocess.TimeoutExpired:
            player.kill()
    finally:
        os.unlink(path)
        with _lock:
            if ticket == _ticket:
                SPEAKING.unlink(missing_ok=True)
    if finished:
        offer_followup(text)     # see Follow-Up Listening

def synthesize(text):
    """Return the path of a new audio file."""
    raise NotImplementedError("wire in your speech backend here")
```

Part two decides whether to speak, and answers at once:

```python
# workers/tts-daemon/server.py, second half
def quiet_hours():
    hour = time.localtime().tm_hour
    if 7 <= hour < 22:
        return False
    try:
        if time.time() - OVERRIDE.stat().st_mtime < 10 * 3600:
            return False
        OVERRIDE.unlink()        # last night's override: remove it
    except OSError:
        pass
    return True

def refusal():
    if setting("voice-response", "off") != "on":
        return "voice off"
    if quiet_hours():
        return "quiet hours"
    return None if may_speak() else "presence"

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/stop":
            take_turn()
            return self.reply(200, "stopped")
        if self.path != "/speak":
            return self.reply(404, "not found")
        try:
            data = json.loads(body)
        except ValueError:
            return self.reply(400, "bad json")
        forced = data.get("force") is True
        text = clean(data.get("text") or data.get("last_assistant_message") or "")
        text = text[:1500] if forced else digest(text)     # see Selective Speech
        why_not = None if forced else refusal()
        if why_not or not text:
            return self.reply(200, f"skipped: {why_not or 'nothing to say'}")
        threading.Thread(target=speak, args=(text, take_turn()), daemon=True).start()
        self.reply(200, "speaking")

    def reply(self, code, status):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps({"status": status}).encode())

    def log_message(self, *_):
        pass

# Put offer_followup and the clean/digest sample, both printed later, above this line.
if __name__ == "__main__":
    SPEAKING.unlink(missing_ok=True)     # left by a daemon that was killed
    HTTPServer(("127.0.0.1", 7700), Handler).serve_forever()
```

**Key design points:**

- **Speech runs on its own thread.** The earlier sample synthesized and played inside the
  request on a single-threaded server, so a `/stop` or a newer reply waited until the
  audio had ended. Here a new request cuts off the old one ("drop semantics").
- **The ticket covers the slow part.** A reply cancelled while it is still being
  synthesized does not start playing afterwards.
- **"speaking" means accepted, not heard.** A synthesis failure appears in the daemon's
  log and not in the reply. Check the pipeline by ear.
- **The gates sit in the daemon, not the hook**, so they apply to each caller. A request
  with `force: true` skips them.

The sample leaves out the speech budget, the backend breaker and the full-length mode.
Each is described below.

### Running the Daemon

Use a LaunchAgent so the daemon starts at login and survives terminal restarts:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.your-agent.tts-daemon</string>
    <key>ProgramArguments</key>
    <array>
        <string>/path/to/tts-venv/bin/python3</string>
        <string>/path/to/your-agent/workers/tts-daemon/server.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/tmp/tts-daemon.log</string>
    <key>StandardErrorPath</key>
    <string>/tmp/tts-daemon.log</string>
</dict>
</plist>
```

Point it at the interpreter of the daemon's own environment, which it needs for its audio
libraries anyway. The earlier sample named macOS's `/usr/bin/python3`. That path is a
stand-in for Apple's developer tools, and in one incident an unattended update left it
refusing to run until a licence was accepted, which stopped more than thirty workers.

## The Stop Hook: Automatic Speech

A Claude Code **Stop hook** fires at the end of a response. It forwards the event, which
carries the last assistant message, to the daemon:

```bash
#!/bin/bash
# hooks/stop-tts.sh -- hand the finished reply to the speech daemon
BODY=$(cat)

# 1. Workers carry a mark in their environment, and do not speak.
[ -n "${AGENT_WORKER_ID:-}" ] && exit 0

# 2. Honor the mute flag for 15 minutes. An older one is a missed cleanup.
MUTE="$HOME/.agent/tts-suppress"
if [ -f "$MUTE" ]; then
    [ -z "$(find "$MUTE" -mmin +15 2>/dev/null)" ] && exit 0
    rm -f "$MUTE"
fi

# 3. Speak only for the main session: the folder its transcripts are saved in.
MAIN_DIR="$HOME/.claude/projects/your-project-folder"
FROM=$(printf '%s' "$BODY" | python3 -c '
import json, os, sys
try:
    print(os.path.dirname(json.load(sys.stdin).get("transcript_path", "")))
except Exception:
    print("")')
[ -n "$FROM" ] && [ "$FROM" != "$MAIN_DIR" ] && exit 0

printf '%s' "$BODY" | curl -s -X POST http://localhost:7700/speak \
  -H "Content-Type: application/json" --data-binary @- \
  -o /dev/null --connect-timeout 1 --max-time 2 2>/dev/null
exit 0
```

Register it in your settings file. The event holds a list of groups, and each group has
its own inner `hooks` list. The earlier sample left out that inner list, so fix yours if
you copied it:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "/path/to/your-agent/hooks/stop-tts.sh"
          }
        ]
      }
    ]
  }
}
```

If the daemon is down, the request fails within two seconds and the agent carries on.
Voice failure is not a blocking failure.

### Which Replies Deserve a Voice

A hook in the user-level settings fires for each agent process on the machine, including
headless helpers. In one incident a summarizing helper finished its job and its whole
output, nearly ten kilobytes, was read aloud. Two filters came out of that:

- **Only the main session speaks.** Step 3 above compares the transcript's folder with the
  main session's. Checking for `$TMUX` does not work, because a helper started from the
  session inherits it. If the event has no transcript path, the hook speaks. A helper
  started in the main project's own folder still passes this step, which is why step 1
  exists.
- **Turns started by machinery stay silent.** A scheduled job, a finished background task
  or an injected alert also produces a reply. In the source system a small worker
  classifies each prompt as it arrives and remembers the answer for that turn. The Stop
  hook asks it, and speaks if the worker cannot be reached.

**To check:** run a headless helper from another folder with voice on and hear nothing.
Then type a prompt and hear the reply. Do the second part too: a wrong `MAIN_DIR` silences
the agent without an error.

## Voice Toggle System

Two independent toggles control voice behavior, stored as simple text files:

| Toggle | File | Controls |
|--------|------|----------|
| Voice Response | `~/.agent/voice-response` | Speech output |
| Wake Word | `~/.agent/wake-word` | Wake word detection |

Each file contains the text `on` or `off`. Test the content, not whether the file exists:
a file that says `off` still exists.

```bash
# toggle voice-response   or   toggle wake-word
toggle() {
    local flag="$HOME/.agent/$1"
    if [[ "$(cat "$flag" 2>/dev/null)" == "on" ]]; then
        echo -n "off" > "$flag"
    else
        echo -n "on" > "$flag"
    fi
    echo "$1: $(cat "$flag")"
}
```

The wake-word toggle stops detection. It does not switch off the microphone: the source
system's listener keeps the device open so that push-to-talk responds at once, and
discards what it reads. If you want the microphone closed, close the device.
Turning the wake word off does not stop follow-up windows: a spoken reply can still open
the microphone unless `voice-followup-mode` is `off`.

### Boot Defaults

Both toggles reset to OFF on system reboot, in the script that starts the agent:

```bash
echo -n "off" > "$HOME/.agent/voice-response"
echo -n "off" > "$HOME/.agent/wake-word"
```

This prevents the agent from speaking into an empty room after a reboot. The operator
turns voice on when they sit down. In the source system the presence sensor can do it
too: it turns speech output on when it recognizes the operator arriving, outside quiet
hours, and off when they leave. It does not touch the wake word.

### Quiet Hours

Even when the Voice Response toggle is ON, the daemon refuses unforced speech in a
quiet-hours window (e.g., 22:00-07:00 local). A toggle is easy to leave on overnight, and
a background alert at 2am would otherwise speak aloud.

Deliberate escalations bypass it with `force: true` in the POST body. To allow ordinary
speech for one night, `touch ~/.agent/voice-quiet-override`. The daemon honors the flag
for 10 hours by its age, then deletes it.

## Voice Input: Wake Word + Push-to-Talk

Both input modes feed one listener process, which owns the microphone. It records,
transcribes, rejects noise, and hands the text to the session. Its shared pieces:

```python
# workers/voice/listener.py, shared pieces
# (simplified; run only with stand-ins for the audio parts, inject and the functions you supply)
import re
import time
from pathlib import Path

from inject import inject
from presence_gates import may_record

STATE = Path.home() / ".agent"
SPEAKING = STATE / "voice-speaking"
RECORDING = STATE / "ptt-recording"
FOLLOWUP = STATE / "voice-followup"
RATE, FRAME = 16000, 1280        # one frame is 80 ms
PTT_MAX_SECONDS = 180
ARTEFACT = re.compile(r"[\W_]*|\s*(?:[(\[][^)\]]*[)\]][\s.,!?]*)+")

def handle_audio(samples):
    if len(samples) < RATE:      # under a second: a slip of the key
        return
    text = transcribe(samples).strip()
    if text.lower().strip(" .,!") in ("cancel", "never mind", "nevermind"):
        play_tone("cancel")
    elif ARTEFACT.fullmatch(text) or len(text.split()) < 2:
        note_reject()            # see Reject Transcription Artefacts
    else:
        play_tone("done")
        inject(text)             # see Getting the Text Into the Session
```

Yours to supply: `transcribe`, `play_tone`, `note_reject`, `wake_word_on`,
`record_until_silence`, `room_is_loud`, `loudness` (the RMS level of a frame, for example)
and `SILENCE_LEVEL`. `play_tone` waits for the sound to end.

### Wake Word Detection

The source system uses [openWakeWord](https://github.com/dscripka/openWakeWord), an
open-source engine that runs locally, with a custom model for the agent's name. An earlier
version of this chapter used a commercial engine that needs an access key.

An engine gives a score for each frame. Two rules turn scores into a trigger: a
**threshold** (0.5 here) and **patience** (three frames in a row above it). Patience
filters the single-frame spikes that a slammed door produces.

```python
# workers/voice/listener.py, the loop
import numpy as np
from openwakeword.model import Model
from pvrecorder import PvRecorder

def run(model_path):
    model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
    recorder = PvRecorder(frame_length=FRAME, device_index=-1)
    recorder.start()
    streak = 0
    RECORDING.unlink(missing_ok=True)        # left over; no audio is held yet
    while True:
        if RECORDING.exists():
            record_ptt(recorder)
            continue
        if FOLLOWUP.exists() and not is_speaking():
            followup_window(recorder)
            continue
        frame = recorder.read()              # read even when the frame is unwanted
        if is_speaking() or not wake_word_on():
            streak = 0
            continue
        score = max(model.predict(np.array(frame, dtype=np.int16)).values())
        streak = streak + 1 if score >= 0.5 else 0
        if streak >= 3:
            streak = 0
            model.reset()
            play_tone("wake")
            handle_audio(record_until_silence(recorder))
```

`record_until_silence` needs its own limit, so that a noisy room does not record forever.
The source system stops after 2.5 seconds of silence or 15 seconds in total. The silence
level depends on the microphone: measure the room, and again when the microphone or its
settings change.

Keep the engine behind one function that takes a frame and returns a score. The source
system can switch to a second engine through a one-word file. If that engine fails to load
or fails while running, the listener goes back to the first one.

### Push-to-Talk

A simpler input mode that needs no detection. A hotkey starts recording and the same key
stops it. The hotkey process only sets or clears a flag, and the listener does the
recording:

```python
# workers/voice/hotkey.py: call this once per key press
from listener import RECORDING, play_tone
from presence_gates import may_record

def on_hotkey():
    if RECORDING.exists():
        RECORDING.unlink(missing_ok=True)    # stopping needs no permission
    elif may_record():
        RECORDING.touch()
        play_tone("start")
    else:
        play_tone("refused")
```

When the hotkey process starts, it leaves a flag it finds alone. Removing it would tell the
listener to transcribe. The next press, or the length limit, ends that recording. The
listener clears the flag once when it starts, before its loop, while it holds no audio.

You can use PTT with voice output off for a "dictation" mode.

### A Hard Limit on Any Recording

Earlier versions of this chapter described a key you hold down. A toggle is more
comfortable, and it has a failure that a held key does not: pressed by accident, it
records until someone notices. In the source system that happened twice in one day.
Minutes of household talk were recorded, transcribed, and typed into the session.

So a recording has a maximum length, and passing it means something went wrong. The
overrun is thrown away **unheard**. It is not transcribed, because the transcript is the
harm:

```python
def record_ptt(recorder):
    samples = []
    while RECORDING.exists():
        samples.extend(recorder.read())
        if len(samples) > PTT_MAX_SECONDS * RATE:
            RECORDING.unlink(missing_ok=True)
            play_tone("cancel")
            return
    handle_audio(samples)
```

In this design, a removed flag means "the operator pressed stop". So no other process may
tidy it away. The source system's own health check, which runs every half hour, removes
this flag if it is over 60 seconds old. By a reading of the code, a run that lands between 60
seconds and the limit would turn a forgotten recording into a transcript. Leave this flag
out of any general stale-flag cleanup.

**To check:** set the limit to 10 seconds, start a recording and talk past it. You should
hear the cancel sound and find no transcript in the log or the session.

### Reject Transcription Artefacts

Speech models fed silence or noise return stock captions: `[music]`, `(birds chirping)`,
a lone musical note. Typed into the session, each becomes a prompt that the agent tries to
answer. The `ARTEFACT` pattern above drops text that is only bracketed or only symbols,
and the word count drops single words.

Several rejects close together mean the trigger is firing on noise. After three in five
minutes, the source system looks at presence. If nobody is at the desk it turns the wake
word off and sends a notification. If someone is there it sends a warning and keeps
listening. A successful transcription resets the count.

### Getting the Text Into the Session

The transcript goes to the agent's terminal session. The earlier sample sent the text and
Enter in one call to a loosely named session, which had three faults:

- **Enter answers an open permission dialog.** A spoken phrase could approve an action
  that was waiting for a person.
- **tmux reads key names.** Without `-l` (literal), text that matches a key name is
  pressed as that key.
- **A bare session name matches by prefix.** If `agent` is missing, the text lands in
  `agent-test`.

```python
# workers/voice/inject.py
import subprocess
from pathlib import Path

# see the async relay chapter; question_open needs the two hooks described there
from doorbell import PANE, dialog_open, question_open

def tmux(*args):
    return subprocess.run(["/opt/homebrew/bin/tmux", *args], capture_output=True,
                          text=True, timeout=5, check=True).stdout

def safe_to_type():
    """The agent is running in the pane and no dialog or question is open."""
    if question_open():
        return False
    tty = tmux("display-message", "-p", "-t", PANE, "#{pane_tty}").strip()
    if not tty:         # tmux exits 0 with an empty line when the session is missing
        return False
    names = subprocess.run(["ps", "-o", "comm=", "-t", tty],
                           capture_output=True, text=True, timeout=5).stdout
    running = any(Path(n.strip()).name in ("claude", "node") for n in names.splitlines())
    return running and not dialog_open(tmux("capture-pane", "-p", "-t", PANE))

def inject(text):
    line = "[input: voice] " + " ".join(text.split())
    typed = False
    try:
        if safe_to_type():
            # tmux drops a bare ";" at the end of an argument, even with -l
            keys = line[:-1] + "\\;" if line.endswith(";") else line
            tmux("send-keys", "-t", PANE, "-l", keys)
            typed = True
            tmux("send-keys", "-t", PANE, "Enter")
            return
    except (OSError, ValueError, subprocess.SubprocessError):
        if typed:       # parking it as well could deliver it twice
            print("voice text typed, Enter not confirmed", flush=True)
            return
    park(line)          # a flag-queue file, delivered with the next prompt
```

When it is not safe to type, the text goes into the flag queue. `park` is yours to write:
have it run `flag_enqueue.py` from the [OS integration chapter](04-os-integration.md). The
text arrives wrapped as relayed data, so the agent should show it to the operator and ask,
not act on it as if it had been typed.

The check for a running agent matters because this types words that came from a
microphone. If the agent has exited and left a shell prompt, those words would run as a
command. The source system's listener checks for the dialog but not for the running
agent, and it types when it cannot read the pane. The sample is stricter on both. A
dialog can still open between the look and the keystroke, and a half-typed draft in the
input box would be submitted together with the spoken text. If your engine offers a real
input channel, use it.

**To check:** open a permission dialog in a scratch session, speak, and confirm that the
dialog is still waiting and the text is in the queue.

### Voice Text Is Not Proof of Who Spoke

A microphone hears whoever is in the room, and the television. A transcript line, a
speaker label or a "from" field is part of the data, not evidence of who spoke. Before the
agent treats something as the operator's word, or tells anyone the operator said it, it
should trace to a channel that is the operator's own: a message from their account, or a
turn they typed. In particular, a voice transcript does not count as the yes for something
that can't be undone.

Two habits support this:

- **Tag voice as voice when it is injected**, as the sample does. The source system leaves
  a timestamp file instead, and a prompt-time hook prints the tag if the file is under ten
  seconds old. A tag inside the text needs no hook and stays with text that was parked.
- **Test audio says it is a test**, in its own spoken or written words. In one incident a
  worker's test turn landed in a transcript under the operator's name, and the agent
  answered it as if the operator had spoken.

The full pattern is in [Provenance](19-provenance.md).

**Speaker recognition, observe only.** You can score each capture against a voice profile
in a separate process that does not delay the command. The source system logs the scores
and enforces nothing, and will not until the logged data supports a threshold.

## Echo Suppression

Without echo suppression, the listener hears the agent's own speech and tries to
transcribe it, creating a feedback loop. The solution is a flag file that the daemon
manages:

```text
1. Stop hook POSTs text to the daemon
2. Daemon synthesizes, then touches ~/.agent/voice-speaking
3. Daemon plays audio
4. Daemon removes ~/.agent/voice-speaking
5. Listener resumes
```

The listener checks the flag on each frame while it waits. That is accurate to about a tenth
of a second, which is enough here. It does not check during a recording, so speech that
plays then is recorded too. The samples leave this open. For push-to-talk, send `/stop` when
a recording starts, and refuse unforced speech while `ptt-recording` exists and is younger
than the recording limit.

### Edge Cases

**The daemon dies mid-playback.** The flag stays, and the listener is deaf until someone
notices. So the listener ignores a flag that is too old, and the daemon removes any
leftover when it starts:

```python
def is_speaking():
    try:
        age = time.time() - SPEAKING.stat().st_mtime
    except OSError:
        return False
    if age > 150:                    # longer than the daemon's MAX_PLAY of 120
        SPEAKING.unlink(missing_ok=True)
        return False
    return True
```

The limit has to be longer than the longest playback. The earlier sample gave up after 60
seconds, so in a longer reply the listener would start hearing the agent while it was still
talking. Look for other copies of the number, too. The source system's listener has it
right, and its half-hourly health check still deletes the same flag if it is over 60 seconds
old.

**Other sounds.** The agent's own tones can be recorded as well. Raise the flag while they
play, and let a tone clear it only if no speech is playing.

**Other audio in the room.** Music or a television can trigger the wake word. Raise the
threshold or the patience, and expect to miss more real calls in exchange.

## Follow-Up Listening

The agent asks a question, and the operator answers without repeating the wake word. A
file, `~/.agent/voice-followup-mode`, picks one of three behaviors:

| Mode | When the microphone opens |
|---|---|
| `question` (default) | After a spoken reply that ends in a question, with a tone |
| `always` | After each spoken reply. Silent, except that a question still gets the tone |
| `off` | It doesn't |

The daemon leaves a flag whose content says which kind it is:

```python
# In the daemon
def offer_followup(text):
    mode = setting("voice-followup-mode", "question")
    if mode == "off" or not may_record():
        return
    if text.rstrip().endswith("?"):
        FOLLOWUP.write_text("question")
    elif mode == "always":
        FOLLOWUP.write_text("auto")
```

An open microphone is input, so the sample uses the recording gate. The source system uses
the speaking gate's logic here and opens the window unless the sensor says "away". By the
rule in [Two Gates, Opposite Defaults](#two-gates-opposite-defaults), the stricter one is
the better choice.

The listener opens the window. The flag's name must match on both sides. The earlier
samples used two different names, so the signal was never seen.

```python
# In the listener
def followup_window(recorder):
    age = time.time() - FOLLOWUP.stat().st_mtime
    kind = FOLLOWUP.read_text().strip()
    FOLLOWUP.unlink(missing_ok=True)
    if age > 10 or not may_record():
        return                       # an old flag, or the gate refuses
    if kind == "question":
        play_tone("wake")
    recorder.stop()                  # throw away what was buffered
    recorder.start()
    if kind == "auto" and room_is_loud(recorder):
        return
    for _ in range(5 * RATE // FRAME):       # five seconds to start talking
        if is_speaking():
            return                   # the agent has started again
        frame = recorder.read()
        if loudness(frame) >= SILENCE_LEVEL:
            handle_audio(list(frame) + list(record_until_silence(recorder)))
            return
```

**Flush the recorder first.** It keeps buffering while the listener is paused or busy, so
without the restart the window replays the agent's own speech at high speed and closes
early. The source system saw a five-second window close in two.

**Sample the room before a silent window.** The source system listens for a little over
half a second and skips the window if the room is loud. Otherwise a television becomes the
answer.

One trap if you limit `question` mode to exchanges that began by voice: measure from the
end of the reply. The source system allows ten seconds from the spoken input and checks
after the reply has played, which most exchanges will exceed.

## Selective Speech

Not all of a response should be spoken. The daemon filters, so each caller gets the same
treatment. The earlier version did this in the hook, using a variable the hook never set.

### Clean, Then Digest

First drop what makes no sense aloud: code blocks, tables, list items, paths and links.
Then, if the rest is still long, speak the opening and the ending, and leave the middle on
screen. The ending is the last question if there is one, because that is what needs an
answer.

```python
SKIP = re.compile(r"[-*+] |\||---|/|\d+\. |https?://")
# Paths under other roots are still read aloud: add the ones you use.
URL_OR_PATH = re.compile(r"(https?://|~/|/(?:Users|home|opt|usr|etc|tmp)/)(?:\S*[^\s.,;:!?)*\"'_])?")

def clean(text):
    kept, in_code = [], False
    for line in map(str.strip, text.splitlines()):
        if line.startswith("```"):
            in_code = not in_code
        elif line and not in_code and not SKIP.match(line):
            line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)    # keep link text
            line = URL_OR_PATH.sub("", line)
            kept.append(re.sub(r"[*_`#]", "", line).strip())
    return " ".join(kept)

def digest(text, cap=400):
    if len(text) <= cap:
        return text
    parts = re.split(r"(?<=[.!?])\s+", text)
    questions = [p for p in parts if p.endswith("?")]
    tail = (questions or parts)[-1][-cap:]
    if parts[0].endswith(tail):
        return parts[0][:cap]
    return f"{parts[0][:cap - len(tail)]} ... {tail}"
```

### Full Length on Request

A morning brief is worth hearing in full. Ask for it per request, with a field in the POST
body, or with a one-shot flag file that the daemon deletes on use and ignores after two
minutes. Full length does not bypass the toggle or quiet hours.

A long private reading deserves a **fresh** look at who is there, not the last reading. The
source system asks its presence sensor for a new check and waits up to 40 seconds. The
operator confirmed: read in full. Someone else, or nobody: stay silent. No answer: fall
back to the digest. This adds some seconds before the reading starts.

Make the length cap and the playback cap agree. In the source system they don't: it accepts
6,000 characters and stops playback after 120 seconds, so by a reading of the code a long
report is cut off partway.

### Speech Budget

Gates decide whether to speak. A budget limits the damage when something loops or a huge
output reaches the speaker. There are two parts:

1. **A cap per utterance**, which applies to forced speech too.
2. **A rolling count of characters spoken.** In the source system, 15,000 characters in 15
   minutes trips it. Unforced speech is then refused for 30 minutes, and one notification
   goes out. Forced speech still gets through, and still counts.

Show the tripped state in the daemon's status output, or the silence will look like a bug.
**To check:** lower the budget to a few hundred characters, send three replies, and see one
notification and one refusal per further reply.

### Short Sounds

A few system sounds (attention, error, done) carry state without words. They obey the same
toggle and quiet hours, are rate-limited per sound, and don't interrupt speech. For many
events a sound is enough.

## TTS Suppression for Non-Voice Channels

When the agent processes messages from other channels (inbound messaging, automated
monitoring), you don't want it speaking those responses aloud. Use a suppression flag:

```bash
# Set it first, before any agent turn
touch "$HOME/.agent/tts-suppress"

# ... process the messages ...

rm -f "$HOME/.agent/tts-suppress"
```

The Stop hook honors the flag for 15 minutes and deletes an older one. That expiry is new.
As printed before, one missed cleanup muted the voice until somebody noticed, so add it if
you copied the old hook. If a batch runs longer than 15 minutes, touch the flag again.

Where another file already marks the work in progress, such as a pending reply that is
cleared on sending, let the hook test that file. One flag fewer is left to clean up by
hand. Heartbeat results should stay silent as well, unless they escalate a genuine alert.

## Showing the Toggles

The operator should be able to see whether voice is on, and change it, without opening the
terminal. The source system used a small floating window for this, then retired it when a
general status app took over. The two flag files stayed the source of truth, so the change
needed no work in the daemon or the listener.

Whatever you build, have it read and write the same two files, and show:

1. Whether speech output and the wake word are on
2. Whether the listener is recording right now
3. Which speech backend is active, and whether the budget has tripped

## TTS Backend Options

The daemon wraps the synthesis call, so swapping providers means changing one function.

**Recommended for a rebuild: a local model first, a cloud voice as fallback.** It works
with no network, no key and no bill. The source system started that way and now runs the
reverse, by preference for one cloud voice, with the local model as automatic fallback.

The figures below are rough, and were not measured again for this revision:

| Provider | Latency | Quality | Cost | Offline |
|----------|---------|---------|------|---------|
| **Kokoro (mlx)** | ~40ms | Good | Free | Yes |
| Piper | ~200ms | Good | Free | Yes |
| Coqui/XTTS | ~500ms | Good | Free | Yes |
| macOS `say` | Instant | Basic | Free | Yes |
| OpenAI TTS | ~400ms | Good | ~$0.015/1K chars | No |
| ElevenLabs | ~300ms | Excellent | ~$0.30/1K chars | No |

**Kokoro** ([mlx-community/Kokoro-82M-bf16](https://huggingface.co/mlx-community/Kokoro-82M-bf16))
is a good local option on Apple Silicon: an 82M-parameter model that runs offline with no
per-character cost. The source system loads it through the `mlx-audio` package, in its own
environment, with the `bf_emma` voice. Load the model once and warm it up, because the
first generation is slow.

A backend file (e.g., `~/.agent/tts-backend` containing `kokoro` or `elevenlabs`) lets the
daemon switch at runtime without a restart.

### A Breaker Between Backends

If the cloud voice comes first, a dead key or a lost network would add a timeout to each
reply. So when the cloud fails **while producing audio**, speak the same reply with the
local voice and skip the cloud for ten minutes.

Do not fall back on a **playback** failure. The audio may have been cancelled on purpose,
and a fallback would start the same reply again in another voice.

Report the active voice and the last failure reason in the status output. Otherwise the
fallback hides the fault it covers. **To check:** put a wrong key in a test copy, send two
replies, and see both spoken locally, the second without the delay.

For speech-to-text, with the same caveat about figures:

| Provider | Latency | Quality | Cost | Offline |
|----------|---------|---------|------|---------|
| Whisper API | ~1-2s | Excellent | $0.006/min | No |
| Local Whisper | ~2-5s | Excellent | Free | Yes |
| Deepgram | ~300ms | Excellent | ~$0.01/min | No |
| macOS Dictation | ~500ms | Good | Free | Yes |

The source system transcribes locally with whisper.cpp and a small English model. Local is
the better default for input: the audio stays on the machine. Rejected speech is not sent
to the agent's model, but the source system's listener writes each transcript, rejected ones
included, to a local log. Leave the text out of the log, or expire it. A transcript that is injected still reaches whatever model the
agent runs on.

## Putting It All Together

```text
LaunchAgent
├── Speech daemon (localhost:7700)     ← Toggle, quiet hours, presence, budget
├── Listener (owns the microphone)     ← Wake word, recording, transcription
└── Hotkey process                     ← Presence gate, sets the recording flag

Claude Code hooks
└── Stop hook → POST to the daemon     ← Main session only

Flag files (~/.agent/)
├── voice-response                     ← Speech output toggle ("on"/"off")
├── wake-word                          ← Wake word toggle ("on"/"off")
├── voice-followup-mode                ← "question", "always" or "off"
├── presence.json                      ← Who is at the desk, written by the sensor
├── voice-speaking                     ← Echo suppression, set by the daemon, stale at 150 s
├── voice-followup                     ← Open the mic once: "question" or "auto", expires after 10 s
├── ptt-recording                      ← Recording in progress; removing it means "stop"
├── tts-suppress                       ← Temporary mute, expires after 15 minutes
└── voice-quiet-override               ← Permit overnight speech, expires after 10 hours
```

Each component is simple on its own. The complexity comes from their interactions, and
flag files let each component check state without shared memory. The price is that two
programs must agree on each name, content and age limit. Most of the faults this chapter
corrects were disagreements of that kind.

A presence sensor that has died is quiet: speech carries on and recording is refused.
Something outside the voice pipeline should notice that its readings have stopped. See
[Monitoring you can believe](18-monitoring.md).

## If You Copied the Earlier Samples

| Earlier sample | What goes wrong | Now |
|---|---|---|
| Daemon played audio inside the request | Stop and newer replies waited for the audio to end | [Daemon Implementation](#daemon-implementation) |
| Hook settings without the inner `hooks` list | The entry does not have the shape the settings need | [The Stop Hook](#the-stop-hook-automatic-speech) |
| Mute flag without an expiry | One missed cleanup mutes the voice | [The Stop Hook](#the-stop-hook-automatic-speech) |
| Hook spoke for any session | Helpers' output is read aloud | [Which Replies Deserve a Voice](#which-replies-deserve-a-voice) |
| Echo flag stale after 60 seconds | The listener hears long replies | [Echo Suppression](#echo-suppression) |
| Two names for the follow-up flag | The microphone does not open | [Follow-Up Listening](#follow-up-listening) |
| Text and Enter typed in one call | Speech can approve a pending action | [Getting the Text Into the Session](#getting-the-text-into-the-session) |

## On another harness

The daemon, the toggles, quiet hours, the echo flag and the listener are ordinary programs
that don't call the model, so they should carry over with changes to names and paths. These
parts lean on the engine:

| Here | What is needed underneath | How to test it |
|---|---|---|
| `Stop` hook | Something hands each finished reply to the speech service without holding up the agent | With voice on, ask for one sentence and hear it once. Stop the daemon and see the next turn finish normally |
| `last_assistant_message`, `transcript_path` | A small adapter turns the engine's event into text, session and trigger, so that only the adapter changes | Save one real event to a file and check that the adapter finds all three |
| User-level hooks firing for helpers | A way to tell the main session from its helpers | Run a helper with voice on and hear nothing |
| `speak` tool | The agent can ask for forced speech, by a tool or a plain HTTP call | Turn voice off, have the agent raise a test alert, and hear it |
| Hook entry in the settings file | The adapter is registered, and seen to fire | Have it write one log line, then end one turn |
| `tmux send-keys` into the session | An input channel into the live session, and a way to know when using it is unsafe. Prefer an API or a queue if there is one | Open an approval dialog, speak, and confirm that the dialog is unanswered |
| `[input: voice]` tag | The agent can tell spoken input from typed input | Speak a sentence, then ask the agent how it arrived |

Claude Code also has its own dictation. Its documentation says the audio is transcribed on
the vendor's servers, and we found no speech output described there. If your engine has
built-in voice, check where the audio goes and whether the gates in this chapter can sit
in front of it.

See [the harness map](15-harness-map.md) for per-harness detail.

## Common Pitfalls

**Feedback loops.** Without echo suppression, the agent hears itself and responds to its
own speech. Solve this before enabling voice.

**Blocking the agent.** If the Stop hook waits for speech to finish, the agent is held up
for as long as it talks. The daemon should answer first and speak afterwards.

**Stale flags.** A crash can leave a flag behind. Put the expiry in the code that reads the
flag, and make it longer than the longest legitimate use.

**Wake word false positives.** Tune the threshold and the patience, and count rejects so
that a noisy room turns the listener off instead of filling the session.

**Someone else in the room.** Test the gates with another person at the desk, not only with
yourself.

**Network dependency.** Cloud speech means voice breaks when the network is down. A local
fallback, even if lower quality, keeps it working.
