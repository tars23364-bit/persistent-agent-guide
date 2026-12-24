# Writing to Memory

<!-- Claude Code mechanism: files in .claude/rules/ load at every session start. -->
<!-- Fill in your store's real numbers and commands. Read them from the tool, not its docs. -->

These rules apply to every writer: this session, its helpers and scheduled jobs.

1. **Know which level survives.** Many stores prune on their own. Write down the
   threshold here: importance [N] and above is kept; anything lower is temporary by
   definition and may be gone within hours. If a fact must last, do not write it below
   [N].
2. **One write path.** Writes go through [the queue folder, or the wrapper script], never
   the store's own command. The wrapper verifies that the new entry is live and that no
   other entry was removed by the write. In the system this comes from, plain writes
   sometimes deleted related entries without saying so. A guard on the shell tool
   refuses the direct command.
3. **The store is the authority, not the tool's message.** "Saved" in the output is not
   evidence. The entry read back from the store is.
4. **Content never passes through a double-quoted shell string.** Backticks and `$(...)`
   inside it are run by the shell. Send content on standard input or as a JSON file.
5. **Store conclusions, not episodes.** An entry is the rule or fact, the reason, and
   where it came from (which work, which date, who said it).
6. **Tests and drills never enter memory as events.** A later session cannot tell a
   rehearsed outage from a real one. Store what the drill taught, marked as from a drill.
   A shortcut that broke a rule and happened to work is stored as an incident, never as
   a how-to.
7. **Correcting an entry.** With outside evidence (a file, a commit, a transcript), fix it
   and leave a trail. Before replacing or deleting, check that the new entry carries every
   lasting claim of the old one. If the "fact" is a judgment or something two people
   remember differently, it is the operator's call: state and wait.
8. **Never store** secrets, passwords or passing noise.

How you know it works: write a test entry through the path, read it back from the store
in a new session, and compare the count of live entries before and after.

Background: [the memory chapter](../../docs/02-memory.md).
