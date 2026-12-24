# Backups & Durability

A persistent agent accumulates something no other software on the machine has: months of operator-specific state that exists nowhere else. The code is in git. The model is downloadable. But the memory graph, the tuned configuration, the task history, the accreted decisions — those live on one disk, and that disk will eventually fail. This chapter covers how to back up the irreplaceable state without the regenerable bulk, where each copy may go, how to know a backup is real, and how to come back from one.

The scripts in this chapter were written for this guide and run only on scratch folders, with stand-ins for the git remote, the cloud commands, the alert sender and the storage watchdog's `ssh`. The mirror was not run over ssh or with GNU `rsync`, and the job file was not loaded. Try them on a scratch folder and a scratch destination first.

## The Problem

When the primary machine dies, here is what you do and do not lose.

**Not lost** — what you committed and pushed. The agent's source directory (`~/your-agent/`) is a git repo: instructions, rules, hooks, workers, scripts, skills. If a scheduled job pushes it to a private remote, the committed part survives a dead disk.

**Lost forever, if you did nothing** — the state directory (`~/.agent/`) and the memory store. These stay out of git on purpose (the file layout in [OS Integration](04-os-integration.md) keeps source and state apart), so git does not back them up:

- **The graph memory store** — months of slowly-accreted preferences, decisions, insights, and entity links, created one fact at a time over hundreds of sessions. This is the single most valuable artifact the agent owns.
- **Task files and history** — in-flight work, completed-task context, the commitments the agent is tracking.
- **Learnings and reflections** — the corrections and patterns the self-improvement system has captured ([Self-Improvement](10-self-improvement.md)).
- **Raw transcripts** — the record of what was said. The harness may delete it on its own schedule.

**Forgotten until the restore** — the wiring: which hooks are registered, which jobs are scheduled, which permissions were granted, which secrets exist. It usually lives outside both directories.

The asymmetry is the whole point. Code and checkpoints are *reproducible*: re-clone, re-download, re-train. The memory graph is *not*. Back up what you cannot rebuild.

## What to Back Up vs. What to Skip

| State | Back up? | Why |
|-------|----------|-----|
| Graph memory store | **Yes, and offsite, as a snapshot** | Irreplaceable. The crown jewels. |
| `~/.agent/` state dir (tasks, learnings, handoffs, pulse) | **Yes** | Not in git, not reproducible. |
| The wiring: harness settings, job definitions, permission list, secret *names* | **Yes** | Without it, restored files do not run. |
| Raw transcripts | **Yes, append-only** | Cannot be regenerated, and may be pruned at the source. |
| Agent source tree (`~/your-agent/`) minus excludes | **Yes** | In git, but a mirror also holds uncommitted work and speeds recovery. |
| Operator-specific working dirs (notes, project docs) | **Yes** | Often not in git; irreplaceable if hand-written. |
| Model checkpoints / training artifacts | **No** | Large and reproducible. |
| `node_modules/`, `.venv/`, `__pycache__/`, caches, `.DS_Store` | **No** | Regenerable, or junk. |
| Socket files, transient flags | **No** | Meaningless off the live machine. |
| Secret files, credential dirs, API tokens | **No, hard rule** | A backup that contains secrets leaks them to a second host or the cloud. See [Safety](08-safety.md). |

### What Wires the Agent Together

An earlier version of this chapter listed source, state and memory, and stopped there. An agent restored from those three starts with no guards and no scheduled jobs, and nothing says so. Four things are missing:

- **The harness's user-level settings:** which hooks exist and in what order.
- **The scheduler's installed job definitions,** including the ones you switched off.
- **Permissions granted by the operating system:** file, screen, microphone and automation access, and which program holds each.
- **The names of the secrets in the keychain.** Names and purpose only, no values.

Export the first two on a schedule into the state directory, where the backup picks them up:

```bash
#!/bin/bash
# export-wiring.sh: copy what lives outside the backed-up trees into the state directory
set -euo pipefail
OUT="$HOME/.agent/wiring"
mkdir -p "$OUT/jobs"
cp "$HOME/.claude/settings.json" "$OUT/harness-settings.json"
rsync -a --delete \
    --include='com.your-agent.*.plist' --include='com.your-agent.*.plist.disabled' \
    --exclude='*' "$HOME/Library/LaunchAgents/" "$OUT/jobs/"
```

Keep the other two as short lists beside it, and add a line whenever you grant a permission or store a secret. Settings and job files can carry tokens in their environment blocks. Look before the first export, move any token to the secret store, and add the shapes you find to the secret scan described below: its sample patterns would not match a token inside a job file. The nightly mirror has no scan, so a token left in these files is stored unencrypted on the second host.

**How you know it works:** `diff` the export against the installed files. After a restore, the same comparison tells you what is not wired yet.

**State of the evidence.** The source system has only parts of this: some job definitions kept in the repository, a register of its jobs, one hand-made copy of the hook settings. Its backup jobs, as I read them, do not list the settings file or the scheduler's folder. Treat the script as the fix for that gap, not as something seen in use.

### Large regenerable files: a correctness *and* a hardware lesson

The first backup run on the reference system OOM-crashed. macOS ships `openrsync`, not GNU `rsync`, and `openrsync` builds the **entire file list in memory before transferring a single byte**. Point it at a tree with tens of GB of model checkpoints on a RAM-constrained machine and that can be enough for the kernel to kill the process. The backup died before it copied anything.

The fix was the same as the correct design choice: **exclude the large, regenerable directory.** That dropped the backup from ~65 GB to ~7 GB and took the run time from "crashes" to about five minutes.

1. **Exclude reproducible bulk on principle**, not just to save space. It belongs to other recovery paths (lockfiles, re-download, re-train).
2. **Know which `rsync` you're running, on both ends.** An earlier version said to install GNU `rsync` if the *destination* lacks it. The memory spike is on the *sending* machine. GNU `rsync` builds its list in pieces, but only when both ends run version 3 or later, so install it on both. With the bulk excluded, `openrsync` can cope: the error lines in the source system's recent runs still have its format.

### Secrets: exclude them the same way git does

Treat the backup exclude list as an extension of your `.gitignore` and your secrets discipline ([Safety](08-safety.md)):

- Exclude pre-redaction copies (e.g. `*.presweep-bak`). They may contain unmasked secrets.
- Exclude project subdirectories that hold device configs or API keys.
- Do **not** add `~/.ssh`, credential config dirs, or token stores as backup *sources* in the first place. The safest secret is the one the backup job never sees.

## Architecture

Three layers, three purposes.

```text
PRIMARY MACHINE (~/your-agent, ~/.agent, memory store, working dirs)
   │
   ├── daily ────── git push ──────────►  PRIVATE REMOTE
   │   (committed source, all branches)   → code recovery and history
   │
   ├── nightly ──── rsync over ssh ────►  PEER HOST (second machine at home)
   │   (full tree, minus excludes)        → fast full recovery, same building
   │
   └── daily ────── gated archive ─────►  CLOUD DRIVE (offsite, dated copies)
       (state + memory snapshot)          → survives the building, IF the key does too
```

Together they cover a dead disk (restore from the peer host), the loss of the building (state from the cloud, source from git), and a bad commit (git history). One condition sits on the offsite layer: if it is encrypted, it is worth exactly as much as your copy of the key. See "The Key Must Outlive Both Machines".

**Each backup job must run with no engine at all.** They are plain scripts started by the operating system's scheduler. None of them may need a session, a model or a harness tool. The day you need backups most may be the day the engine is gone.

## Layer 1: Daily Git Push

The source tree is already versioned. What you add is a job that pushes it to a private remote on a schedule. In the source system that is once a day, with another push in the shutdown routine and at a cold start. It is not a push per commit, as an earlier version of this chapter claimed: a day's commits can be lost with the disk.

```bash
#!/bin/bash
# git-autopush.sh: push all local branches and tags to one private remote
set -u
REPO="$HOME/your-agent"
REMOTE=origin
LOG="$HOME/.agent/logs/git-autopush.log"
ALERT="$HOME/your-agent/workers/alert.sh"      # your sender: <title> <message>
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }

cd "$REPO" || { log "FAILED no repo"; "$ALERT" "Git push failed" "no repo"; exit 1; }
git fetch --quiet "$REMOTE" 2>> "$LOG" || log "WARN fetch failed, trying the push anyway"

git push --all "$REMOTE" >> "$LOG" 2>&1; branches=$?
git push --tags "$REMOTE" >> "$LOG" 2>&1; tags=$?

if [ "$branches" -eq 0 ] && [ "$tags" -eq 0 ]; then
    log "OK head=$(git rev-parse --short HEAD)"
    exit 0
fi
log "FAILED branches=$branches tags=$tags"
"$ALERT" "Git push failed" "branches=$branches tags=$tags" || log "alert was not delivered"
exit 1
```

The earlier sample computed a count of branches ahead that nothing used, and it counted the wrong thing. If you copied it, replace it.

- **The permission is given once, in writing.** The operator allows this push for one named private remote ([Autonomy](13-autonomy.md)). A public remote needs a separate decision.
- **No force.** A rejected push is a finding for a person.
- **It does not carry uncommitted work.** The mirror in Layer 2 does.
- **The "no repo" alert needs a sender outside the repository.** The sample's sender lives inside it, so point `ALERT` at a copy kept elsewhere, or leave this case to an outside reader (see "An Outside Reader for Each Backup").
- Large checkpoints belong in `.gitignore`, not in the repo being pushed.

**How you know it works:** compare `git ls-remote origin` with your local branches now and then.

## Layer 2: The rsync Mirror

One script, run nightly. It mirrors each source into its own folder on the backup host, says which legs worked, and writes a success stamp only when each of them did.

```bash
#!/bin/bash
# backup-to-host.sh: nightly mirror of the agent to a second machine
set -uo pipefail
DEST="user@backup-host:agent-backup"           # create this folder there once
SSH="ssh -o BatchMode=yes -o ConnectTimeout=10"
LOG="$HOME/.agent/logs/backup-to-host.log"
STAMP="$HOME/.agent/state/backup-last-success.json"
ALERT="$HOME/your-agent/workers/alert.sh"      # your sender: <title> <message>
OK=()
FAILED=()
EXCLUDES=(
    --exclude='*.presweep-bak' --exclude='secrets/' --exclude='credentials/'
    --exclude='.env*' --exclude='*.pem' --exclude='*.key' --exclude='*.p8' --exclude='*.p12'
    --exclude='*token.json' --exclude='id_rsa' --exclude='id_ed25519'   # *.key also drops Keynote files
    --exclude='checkpoints/' --exclude='node_modules/' --exclude='.venv/' --exclude='venv/'
    --exclude='__pycache__/' --exclude='.DS_Store' --exclude='*.sock'
)
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }

only_vanished() {        # <rsync exit> <rsync output>: true if vanished files are the only errors
    [[ "$1" == 23 || "$1" == 24 ]] || return 1
    local errors vanished
    errors=$(grep -cE '^(rsync(\([0-9]+\))?: |file has vanished: )' <<< "$2")
    vanished=$(grep -cE '^file has vanished: |^rsync\([0-9]+\): error: .*No such file' <<< "$2")
    (( errors > 0 && errors == vanished ))
}

mirror() {               # <name> <source dir> [extra rsync flags]
    local name=$1 src=$2 out rc=0 del="--delete --delete-excluded"
    [[ "$name" == transcripts ]] && del=""      # additive: nothing is deleted on the peer, but a changed file is still replaced
    shift 2
    if [[ ! -d "$src" ]]; then
        log "FAILED $name: $src is missing"
        FAILED+=("$name(missing)")
        return
    fi
    out=$(rsync -az $del --stats -e "$SSH" \
        "${EXCLUDES[@]}" "$@" "$src/" "$DEST/$name/" 2>&1) || rc=$?
    printf '%s\n' "$out" >> "$LOG"
    if (( rc == 0 )) || only_vanished "$rc" "$out"; then
        log "OK $name (exit $rc)"
        OK+=("$name")
    else
        log "FAILED $name (exit $rc)"
        FAILED+=("$name(exit $rc)")
    fi
}

log "backup START"
mirror memory      "$HOME/.agent-snapshots/memory"     # small and irreplaceable first
mirror agent-state "$HOME/.agent"
mirror notes       "$HOME/notes"
mirror agent-src   "$HOME/your-agent"
mirror transcripts "$HOME/transcript-archive"          # built under "Transcripts" below

if (( ${#FAILED[@]} > 0 )); then
    msg="synced: ${OK[*]:-none}; failed: ${FAILED[*]}"
    log "backup INCOMPLETE $msg"
    "$ALERT" "Backup failed" "$msg" || log "alert was not delivered"
    exit 1
fi
printf '{"last_success": %s}\n' "$(date +%s)" > "$STAMP.tmp" && mv "$STAMP.tmp" "$STAMP" || {
    log "FAILED stamp not written"
    "$ALERT" "Backup stamp failed" "all legs synced, stamp not written" || log "alert was not delivered"
    exit 1
}
log "backup COMPLETE"
```

**Why a non-zero exit is not enough to say "failed".** The state directory changes while it is being read. A file listed at the start can be gone when its turn comes, and `rsync` then exits 23 or 24. The earlier sample called that a failed backup. In one incident a good run was marked that way, and a day later it read as "no backup in 2 days". The rule is stated positively: there is at least one error line, *and* each one is a vanished file. No error lines with exit 23 stays a failure, because then the script could not read the output.

**Notes on the flags:**

- **`--delete` and `--delete-excluded`** make a *mirror*, not an accumulating pile. **This is double-edged:** if a bad command empties your state on the primary, the next run empties the copy too. A mirror protects against disk failure, *not* against bad writes. The dated copies in Layer 3 do that job. The transcripts leg runs without it, because no dated copy stands behind that archive. A file damaged on the primary still replaces its copy there. The source system's leg does delete.
- **`BatchMode=yes`** makes `ssh` fail instead of waiting for a password nobody will type.
- **One folder per source** keeps the backup browsable and allows a partial restore.

### Leg Order, Windows and Resume

When one job copies several trees, the order decides what you have if it is cut short. In one run a slow 20 GB leg went first, and the machine shut down for its scheduled restart before any agent state had been copied.

- **Small and irreplaceable first, large and additive last.** An additive leg (no `--delete`) catches up on the next run. A missed state leg is a night with no copy.
- **Fit the job between the power-off times,** with room for a slow night.
- **Wait for jobs that write into a tree you are about to read, with a limit.** The source system waits up to 20 minutes and then goes ahead.
- **Let large files resume.** On the additive leg, `--partial-dir=.rsync-partial` keeps what arrived. Without it, one interrupted transfer threw away 6 GB of 10.
- **Give each leg a time limit,** so that a hung one does not take the others with it. The source system's script does not have this yet.
- **Say which legs did sync.** "No offsite copy" was the alert text on a night when six of seven legs had worked.

**How you know it works:** the log shows a finish time well before the next shutdown, and a run you interrupt continues where it stopped.

## Layer 3: The Offsite Archive

The mirror lives in the same building as the primary. State and memory need a second, independent copy elsewhere, dated, so you can go back past a corruption you noticed late.

### Snapshot Databases, Do Not Copy Them

A memory store that is being written cannot be backed up safely by copying its file. The copy can be torn, or miss recent writes still held in a side file. Use the database's own backup call, check the result, and archive that.

```python
#!/usr/bin/env python3
"""memory-snapshot.py: a consistent, checked copy of the memory store; keeps 7."""
import sqlite3
from datetime import date
from pathlib import Path

STORE = Path.home() / ".agent-memory/memory.db"
OUT = Path.home() / ".agent-snapshots/memory"
KEEP = 7
COUNT = "SELECT count(*) FROM YOUR_MAIN_TABLE"
MAX_DROP = 0.10    # refuse if more than this share of the rows is gone

OUT.mkdir(parents=True, exist_ok=True, mode=0o700)
final = OUT / f"memory-{date.today().isoformat()}.db"
partial = OUT / (final.name + ".partial")
partial.unlink(missing_ok=True)

source = sqlite3.connect(f"file:{STORE}?mode=ro", uri=True)
target = sqlite3.connect(partial)
try:
    source.backup(target)
    verdict = target.execute("PRAGMA quick_check").fetchone()[0]
    rows = target.execute(COUNT).fetchone()[0]
finally:
    target.close()
    source.close()

if verdict != "ok":
    raise SystemExit(f"snapshot failed its check: {verdict}")
existing = sorted(OUT.glob("memory-*.db"))
if existing:
    newest = sqlite3.connect(f"file:{existing[-1]}?immutable=1", uri=True)
    before = newest.execute(COUNT).fetchone()[0]
    newest.close()
    if rows < before * (1 - MAX_DROP):
        raise SystemExit(f"refused: {rows} rows, the newest snapshot has {before}")
partial.replace(final)
for old in sorted(OUT.glob("memory-*.db"))[:-KEEP]:
    old.unlink()
```

**Do not fall back to a plain file copy if the backup call fails.** The source system's older memory job does that and logs a warning, which turns a loud failure into a doubtful copy. Its newer job for private stores has no fallback and runs `quick_check`.

**Keep this as its own small job, with its own upload and its own retention.** Then a refused or failed state archive does not stop the most valuable copy. A full cloud quota still stops both. `quick_check` passes on an empty database too, so the sample also counts the rows of one table and stops if more than 10% are gone since the newest snapshot. `offsite.sh` below then alerts and does not prune. A slower loss gets past it. If a person confirms that the drop is real, raise `MAX_DROP` for one run. The source system's memory job has no such count check.

### Build, Then Open What You Built

An earlier version said to scan for secrets "before archiving", above a script that contained no scan, only two excluded folder names. Exclusions say what you meant to leave out. The gate has to open the **built archive** and look at what is in it.

```python
#!/usr/bin/env python3
"""offsite-archive.py OUT: build the archive, then refuse it if it is too big or holds a secret."""
import io
import os
import re
import sys
import tarfile
from pathlib import Path

HOME = Path.home()
SOURCES = [".agent", "notes"]                       # the memory snapshot travels on its own
LAST = HOME / ".agent/state/offsite-last-size"      # bytes, written after a checked upload
CEILING_MB, JUMP_MB = 150, 10
MB = 1024 * 1024
SKIP_DIR = re.compile(r"secrets|credentials|logs|\.?venvs?|node_modules"
                      r"|.*(chrome|chromium|browser|firefox)-profile|(quarantine|untrusted).*")
SECRET_NAME = re.compile(r".*\.(pem|key|p8|p12)|.*token\.json|id_(rsa|ed25519)|\.env.*", re.I)
SECRET_TEXT = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY( BLOCK)?-----|\bAKIA[0-9A-Z]{16}\b"
    rb'|"[A-Za-z0-9_]*(api_?key|client_secret|password|access_token|refresh_token)"\s*:\s*"[^"]{8,}"', re.I)


def walk_error(error):
    if not isinstance(error, FileNotFoundError):    # a folder that vanished is normal
        raise error


def build(out):
    skipped = []
    with tarfile.open(out, "w:gz") as tar:
        for source in SOURCES:
            if not (HOME / source).is_dir():
                sys.exit(f"REFUSED: source is missing: {source}")
            for root, dirs, files in os.walk(HOME / source, onerror=walk_error):
                skipped += [os.path.join(root, d) for d in dirs if SKIP_DIR.fullmatch(d)]
                dirs[:] = [d for d in dirs if not SKIP_DIR.fullmatch(d)]
                paths = [os.path.join(root, name) for name in dirs + files]
                skipped += [p for p in paths if os.path.islink(p)]      # links are not followed
                for path in (Path(root) / name for name in files):
                    if path.is_symlink() or not path.is_file():
                        continue
                    try:
                        data = path.read_bytes()
                        info = tar.gettarinfo(path, str(path.relative_to(HOME)))
                    except FileNotFoundError:
                        continue
                    info.type, info.size = tarfile.REGTYPE, len(data)
                    tar.addfile(info, io.BytesIO(data))
    return skipped


def problems(out):
    size = out.stat().st_size
    if size > CEILING_MB * MB:
        yield f"{size / MB:.1f} MB is over the {CEILING_MB} MB ceiling"
    if LAST.exists() and size - int(LAST.read_text()) > JUMP_MB * MB:
        yield f"grew more than {JUMP_MB} MB since the last uploaded archive"
    with tarfile.open(out) as tar:
        for member in tar:
            if SECRET_NAME.fullmatch(os.path.basename(member.name)):
                yield f"secret-named file: {member.name}"
            elif SECRET_TEXT.search(tar.extractfile(member).read()):
                yield f"secret-shaped text in: {member.name}"      # name the file, not the value


archive = Path(sys.argv[1])
skipped = build(archive)
found = list(problems(archive))
if found:
    sys.exit("REFUSED:\n" + "\n".join(found))
print(f"OK {archive.stat().st_size} bytes; skipped folders and links: {', '.join(skipped) or 'none'}")
```

If this program crashes, it exits non-zero, and the caller below stops before the upload. The scan matches known shapes. A secret in another form gets past it, so it backs up the exclude list and the encryption and replaces neither. Symbolic links inside a source folder are not followed: the `OK` line names those it meets, and what they point to is not added.

### Encrypt, Upload, Fetch It Back

One script, run as two scheduled jobs: `offsite.sh memory` and `offsite.sh state`. A refused state archive then does not hold back the memory copy.

```bash
#!/bin/bash
# offsite.sh memory|state: make the file, encrypt, upload, fetch it back, and only then prune
set -euo pipefail
umask 077
LANE=${1:-}
HERE="$HOME/your-agent/workers/backup"
LOG="$HOME/.agent/logs/offsite-$LANE.log"
ALERT="$HOME/your-agent/workers/alert.sh"      # your sender: <title> <message>
KEY="YOUR_BACKUP_KEY_FINGERPRINT"
TODAY=$(date +%F)
WORK=$(mktemp -d)
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }
finish() {
    local rc=$?
    rm -rf "$WORK"
    [ "$rc" -eq 0 ] && return
    log "FAILED (exit $rc)" || true            # an unwritable log must not stop the alert
    "$ALERT" "Offsite backup failed: $LANE" "exit $rc, see $LOG" || log "alert was not delivered"
}
trap finish EXIT
[ -d "${LOG%/*}" ] || mkdir "${LOG%/*}"        # no -p: a missing ~/.agent must stay a failure
exec 2>> "$LOG"                                # gpg and cloud errors go where the alert points

case "$LANE" in
    memory) FILE="$HOME/.agent-snapshots/memory/memory-$TODAY.db"
            python3 "$HERE/memory-snapshot.py" >> "$LOG" 2>&1 ;;
    state)  FILE="$WORK/state-$TODAY.tar.gz"
            python3 "$HERE/offsite-archive.py" "$FILE" >> "$LOG" 2>&1 ;;
    *)      log "unknown lane"; exit 2 ;;
esac
NAME="$(basename "$FILE").gpg"
gpg --batch --yes --encrypt --recipient "$KEY" --output "$WORK/$NAME" "$FILE"

# cloud-put, cloud-get, cloud-prune: small commands you write over your provider's API
cloud-put "$WORK/$NAME" "backups/$LANE/$NAME"
cloud-get "backups/$LANE/$NAME" "$WORK/fetched.gpg"
gpg --batch --quiet --decrypt "$WORK/fetched.gpg" | cmp - "$FILE" >&2

if [ "$LANE" = state ]; then
    wc -c < "$FILE" > "$HOME/.agent/state/offsite-last-size"
fi
cloud-prune "backups/$LANE" 7
log "COMPLETE $NAME"
```

- **Dated archives, not one overwriting file.** The source system keeps 7 daily copies of the state archive and of the memory database, and 3 weekly copies of large encrypted snapshots. A corruption older than your oldest copy is not recoverable, so choose the window by how late you tend to notice.
- **Prune after the proof.** If the new copy does not come back intact, the old ones stay.
- **Plain API client, no harness tool.** An earlier version suggested an MCP tool for the upload. That ties the backup to a running engine.
- **The proof needs the private key on this machine,** usable without a prompt. That is a real exposure, and it is why the key also has to exist somewhere else.

**How the source system differs.** It encrypts its private stores and the large snapshots of a second agent. Its daily state archive is filtered and scanned but **not encrypted**, and the daily memory copy is not encrypted either. The advice here is stricter: a scan misses things, and a memory graph is private even when it holds no credentials.

### The Key Must Outlive Both Machines

An earlier version of this chapter kept the private key "on both local machines" and said the cloud copy survives the loss of both. That is wrong. If both are lost, the cloud holds ciphertext that nobody can open. **If you followed it, fix this first.**

1. **Put a copy of the private key, of whatever unlocks it, and of the sign-ins for the cloud account and the git host (with any second factor they need) somewhere that shares no fate** with the two machines or with the cloud account holding the archive. A password manager the operator can open from any device works. So does paper in another building.
2. **Add a line to your [break-glass page](16-break-glass.md) saying where they are.** The person who needs them may have no agent to ask. Note the version of the encryption tool too: some of the source system's archives need GnuPG 2.3 or later.
3. **Try it once:** decrypt an archive on a machine that has never held the key, using only what the page says. Then remove the key from that machine.
4. **If the operator decides not to escrow a key, write that down as an accepted loss,** with what it covers.

The source system has the shape of the old mistake, as its written procedure names only the two machines. So this section is the correction and not a report of something exercised.

## Gates and Classes

### Size Gates

State directories attract bulk: downloads, build output, browser profiles, model files. One day's debris can fill the cloud quota, or turn a five-minute job into one that is still running at shutdown. Two limits, checked on the finished archive before the upload:

- **A hard ceiling.** In the source system, 150 MB.
- **A limit on growth since the last *uploaded* archive.** There, 10 MB. Comparing with the last uploaded one matters: a refused night must not become the new normal.

When a gate trips, name the folder that grew and fix the exclusion. Do not raise the ceiling to quiet the alarm. If the growth is real state, a person can waive the growth limit for one run. Record the size of each top-level folder every night, so "what grew" is a subtraction and not a search.

**The blind spot: both limits look for an archive that is too big.** Neither the source system's state job nor the sample above refuses one that shrank. If the state folder lost most of its files, the small archive could upload as a good one, and after seven such uploads the last good copy would be pruned.

**Do the build as a dry run hours earlier.** `offsite-archive.py` uploads nothing, so running it in the evening tells you whether the night's run will pass while there is time to act. Use the same code for both verdicts, or they will drift apart.

### Exclude by Shape, Declare Bulk by Class

A list of excluded folder names reopens the hole with each new sibling. The source system had excluded `staged` and `staging` when `stage` came along. So:

- **Exclude by kind:** any browser profile, any quarantine folder, any build archive.
- **Inside output trees, deny by default** and list what to keep.
- **Test the rules in both directions.** An exclusion that is too wide loses state silently. Each rule gets a path it must drop and a similar path it must keep.

Then keep a small registry in which each large path is declared:

| Class | Meaning | Where it may go |
|---|---|---|
| durable | State you cannot rebuild | The destinations named in its row |
| regenerable | Can be built or downloaded again | Usually nowhere |
| third-party | Someone else's material | Not to the cloud |
| private | Personal data under a rule of its own | Not in the general cloud archive |

A nightly scan asks the backup jobs themselves what they would carry and compares that with the registry. It reports what is undeclared, what has grown past its row, and what reaches a destination it should not. The last kind repeats each night until it is fixed, and so does "could not read a tree". See [Monitoring you can believe](18-monitoring.md).

### Each Destination Has Its Own Privacy Rule

"Backed up" is not one permission. Some data may go to a second machine at home but not to a cloud provider. Some may go to the cloud only encrypted. Some may not leave the primary machine in any form. In the source system, learned personal profiles, medical images, identity documents and signatures each needed a rule of their own. Whose data it is decides who sets the rule.

For a sensitive folder, use an **allow-list**: a file leaves only if it is named. Being encrypted is not in itself permission to leave. If the list is missing or unreadable, nothing from the folder is sent and an alert goes out. The alert matters, because "send nothing" also means that the one file you did want offsite has stopped going.

**How you know it works:** drop a test file into the folder, build the archive, and look for it in the listing.

### Before Removing a "Redundant" Copy, Find What Reads It

A copy that looks redundant by count can be the link through which the other copies arrive. In one case a local folder of large snapshots was nearly dropped because two other places held them. Both were fed from that folder.

Search the backup jobs for the path first. Release an older copy only after the next destination confirms that it holds the same size or hash.

## Transcripts: Archive, Do Not Mirror

The conversation record cannot be regenerated, and a harness may prune it. Claude Code deletes transcripts after 30 days by default (the `cleanupPeriodDays` setting). Copy them nightly **without deletion**, so that a cleanup upstream does not reach the archive. Keep the archive outside the harness's folder, and give it a leg of its own in the mirror. In the source system it reaches the second machine and by decision not the cloud, so the loss of the building loses it.

- **Compress per file and test each one** before it replaces the old copy.
- **Check the count:** the archive must hold at least as many files as the source.
- **Keep that check separate per source.** A combined count was silently disarmed for three nights because one retired machine could not be read, and the live source went unchecked with it. A count that could not be read is a failure to report, not a pass.
- **Include each agent and each harness you run.** An audit found that a second agent's newer transcripts were held only in a snapshot that rolls over after seven days.

Transcripts can hold secrets and other people's words. Give the archive its own destination rule.

**How you know it works:** put a dummy file in the archive that the source does not have. It should still be there after the next run.

## Storage Watchdog

What happens when a destination runs out of space? A small daily job checks and warns before the backups start failing.

```python
#!/usr/bin/env python3
"""storage-watchdog.py: daily free-space check for each backup destination."""
import shutil
import subprocess
from pathlib import Path

ALERT = str(Path.home() / "your-agent/workers/alert.sh")    # your sender: <title> <message>
WARN_BELOW = 10.0    # percent free


def local_free(path):
    usage = shutil.disk_usage(path)
    return 100 * usage.free / usage.total


def remote_free(host):
    line = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, "df -P / | tail -1"],
        capture_output=True, text=True, timeout=20, check=True).stdout
    return 100 - float(line.split()[4].rstrip("%"))


for name, probe, target in [("primary", local_free, "/"),
                            ("backup host", remote_free, "user@backup-host")]:
    try:
        free = probe(target)
        message = f"{name}: {free:.1f}% free" if free < WARN_BELOW else None
    except Exception as error:
        message = f"{name}: cannot read free space ({type(error).__name__})"
    if message:
        subprocess.run([ALERT, "Backup storage", message], timeout=60, check=True)
```

Run it once a day, and you get at most one alert per destination per day. Add your cloud quota and the size limit of your git host. The source system's own watchdog only *logs* a destination it could not reach. The sample alerts on that, because a check that could not look should say so.

## Scheduling

The jobs run from the operating system's scheduler (launchd here; systemd timers on Linux, see [OS Integration](04-os-integration.md)). Here is the nightly mirror:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.your-agent.backup</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>/Users/you/your-agent/workers/backup/backup-to-host.sh</string>
    </array>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>0</integer>
        <key>Minute</key><integer>30</integer>
    </dict>
    <key>StandardErrorPath</key>
    <string>/Users/you/.agent/logs/backup.err</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>HOME</key>
        <string>/Users/you</string>
    </dict>
</dict>
</plist>
```

- **Pick the hour by when the machine goes off.** An earlier version started in the small hours, close to a scheduled restart. In the source system that layout cut off the long leg, and left no failure line, because a killed job does not write one. It now starts at 00:30.
- **Load it** with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.your-agent.backup.plist`.
- **Order the chain.** The memory job runs before the mirror, which carries its snapshot to the peer host.
- **Sleep and power-off differ.** A calendar job whose time passes while the machine sleeps runs when it next wakes, possibly mid-morning. If the machine was off, the run is missed.
- **Backfill and duplicates.** A script at boot or cold start can notice a missed run and start it. Then the job has to skip when the last *success* is recent, or it uploads twice. The marker pattern, and its limits, are in [Lessons Learned](11-lessons-learned.md).

## Verification and Failure Alerting

> A backup you have never restored is a hope, not a backup.

### Let the Job Prove the Restore

An earlier version said to test a restore once a quarter, by hand. For the encrypted copies the source system now has the job do it: fetch the object back, compare size and hash with what was sent, then decrypt and list it through a pipe, with no plaintext archive on disk. The private store does this on each run, before old copies are pruned. The large snapshot does it when it first lands and again every 7 days, because fetching 10 GB each night was most of the machine's inbound traffic.

The `offsite.sh` sample compares the decrypted bytes with the original instead of listing them.

Know what that shows. The bytes came back, and the key on *this* machine opens them. It does not show that the database loads, or that anyone could do it without this machine. I found no such proof for the source system's plain state archive or its daily memory copy.

So keep the manual drill as well: restore into a scratch folder, run the database's integrity check, count the entries, and ask the restored store a question whose answer you know. More on what counts as verified is in [Verification](17-verification.md).

### An Outside Reader for Each Backup

A job that alerts only from inside itself cannot report that it never started, was killed by a shutdown, or hung. All three have happened. So a **separate** health job should read each backup's last success and warn when it is older than one period plus a margin. The source system has such a reader for three of its backups: the mirror, the state archive and the memory copy. For the mirror and the memory copy, no log, an unreadable log and a log with no success line are three different warnings, and a reader that printed nothing is a fourth. Treat a run that began and left no final line as a failure, because a killed job writes none.

`backup-to-host.sh` writes the stamp such a reader needs. Give each of the other jobs its own. The reader and the reasons behind it are in [Monitoring you can believe](18-monitoring.md).

**How you know it works:** stop the backup job for two days and wait for the complaint.

### Alert on Failure, Loudly

Silent backup failure is the worst kind. In the source system one job logged `FAILED` and exited non-zero for three nights with nobody told, because no alert had been wired to it. Send one alert per run, naming the legs that failed and those that worked.

## Restore

Write this down before you need it, and keep a copy where a person can read it with no agent running. **Overwriting live state from a backup is the operator's decision.** Restore into a scratch folder first, and ask before anything replaces a file in use.

**Before you start, keep the backup jobs off,** on the new machine and on any survivor. A mirror run from a half-restored machine deletes the good copy.

1. **Get the key, and the sign-ins for the cloud account and the git host,** from the place on the break-glass page.
2. **Fetch the newest memory snapshot and state archive** into a scratch folder. If the peer host survived, copy its folders there instead; its `memory/` folder holds the dated snapshots. Decrypt what came from the cloud, run the integrity check, count the entries. If it fails, take the one before.
3. **Clone the source** from the private remote. Take uncommitted work from the peer host if that survived.
4. **Re-create the secrets** from the list of names. Issue new ones where you can. If a machine was stolen, replace them all.
5. **Install the harness and sign in.** This needs a person.
6. **Put back the settings and the job definitions,** with the jobs not yet loaded. Grant the operating system's permissions from your list. Compare the installed set with the export and account for each difference.
7. **Test the guards,** including one you broke on purpose, and see the refusals. Then the instructions: a fresh session quotes the marker lines.
8. **Test recall** with questions whose answers you know.
9. **Start the scheduled jobs, one at a time.** The health job goes first. The backups go last, after the operator agrees that the restored state is the good one.
10. **Tell the operator what is missing.**

The gap is larger than people expect. With daily jobs you lose up to a day of memory and state if the last run worked, and more for each night that failed. Commits since the last push are gone unless the mirror has them. A weekly lane can lose a week.

Loss of the engine, as opposed to the machine, is a different case, covered in [Break Glass](16-break-glass.md).

**State of the evidence.** In one drill, a full encrypted archive from a second agent was decrypted, unpacked into a scratch folder and counted against the sender's record, and each of its databases passed an integrity check. That was done on the machine that owns the key, so it says nothing about losing it. The full procedure above has been assembled from its parts and has not been exercised from start to finish.

## On another harness

Little here depends on the harness, and that is deliberate.

| Here, in Claude Code | What is needed underneath | How to test it |
|---|---|---|
| `CLAUDE.md`, rules, hooks, skills as the source tree | The instruction set and scripts are plain files in one repository | Clone it into an empty folder and list what is missing |
| `~/.claude/settings.json` holds the hook registrations | You know where the engine keeps its user-level settings, and can export them | Export, then compare with the installed copy |
| Transcripts under `~/.claude/projects/`, deleted after 30 days by default | You know where the raw record is and when the engine deletes it | Find last month's oldest session on disk and in the archive |
| Auto memory notes, in the same folder | Anything the engine remembers by itself is found and backed up, or switched off | Search the engine's own folders for a fact it told you it saved |
| Push during the session's shutdown routine | An OS-scheduled job does it, whatever the session does | Stop the engine for a night. The push still happens |
| Cold-start hook that backfills a missed run | A script at boot or session start notices an old stamp | Make the stamp two days old and start the machine |

The scheduler (launchd) is tied to the operating system and not to the engine. The test for the whole chapter: with the engine uninstalled, tonight's backups still run.

See [the harness map](15-harness-map.md) for per-harness detail.

## Common Mistakes

- **Keeping the key only on the machines the backup is for.** The offsite copy then dies with them.
- **Backing up the files and not the wiring.** The restored agent looks complete and has no guards.
- **Copying a live database.** Use its backup call.
- **Backing up the reproducible bulk.** It hides growth, eats the time window, and can kill the job.
- **Letting secrets in.** The exclude list says what you meant. Open the built archive and look.
- **Trusting `--delete` to protect you from yourself.** Keep dated copies as well.
- **One target instead of three.** A copy at home dies with the building. A cloud copy is slow to restore a whole system from. Git holds what you committed.
- **Raising the size ceiling to stop the alert.**
- **Alerting only from inside the job.** It cannot report that it never ran.
- **No written restore.** You will be doing it on a bad day, possibly without the agent that knew how.

## Design Decisions and Trade-offs

| Decision | Choice | Trade-off |
|----------|--------|-----------|
| What to back up | Irreplaceable state, plus the wiring | Smaller and faster; you must trust git and lockfiles for the rest |
| Source tree | Daily push, no force | Simple, and a revert surface; up to a day of commits at risk |
| Peer host | `--delete` mirror | Clean and exact; no protection against bad writes |
| Memory store | Own snapshot job, own retention | One more job; a refused big archive does not stop it |
| Offsite | Dated, gated, encrypted, fetched back | More steps that can fail, and each needs its alert |
| Encryption key | Copy in a third place, tried once | Another place to protect; without it the offsite copy is useless on the worst day |
| Size gates | Ceiling and growth limit | A refused night now and then; bulk and private data get noticed |
| Sensitive folders | Allow-list per destination | New files stay home until someone decides |
| Transcripts | Append-only archive | It grows without limit, so the watchdog has to cover it |
| Alerts | One per run, plus an outside reader | Two mechanisms; the second catches the job that never started |

The throughline: a backup is not the rsync command, it is the *restore you have actually performed*. Build around the asset you cannot rebuild, keep the key somewhere the disaster cannot reach, and make each failure loud.
