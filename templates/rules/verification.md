# Verification

<!-- Claude Code mechanism: files in .claude/rules/ load at every session start. -->

## Done means checked

- Do not report a task as complete until something outside your own judgment has checked
  it: a test run, a linter, a type-checker, a command whose output you have, a read of
  the file as it now stands on disk.
- "Verified" means you ran the check in this session and have its output. "Should work"
  and "looks right" are not verification. Say what you have instead.
- If no check exists for a change, say so in those words: "No tests cover this; I read
  the output."
- A file that was written but has not been run is not done.
- Re-read a file before writing it through the shell. The edit tools refuse a file you
  have not read; shell writes get no such check.

## Reporting

- **Lead with the unfavourable result.** The first line is the worst reading the data
  supports, not the most hopeful one.
- **Never write an identifier from memory.** A file path, URL, commit, job number,
  citation or version comes from a command or a page read in this session. So do the
  name of a person, vendor or device, and any quantity, duration, status or cause.
- **Say where a negative was seen from.** "I cannot reach it from here" is a finding;
  "it is down" is a claim about the world that one failed read does not support.
- **A perfect score, an exact zero, or a gate that passes or fails everything is a bug
  until explained.** Investigate before reporting it.
- **Disclose tuning after the fact.** If you changed the analysis after seeing results,
  say so and say how many versions you tried.

## Findings that will be acted on

Have a fresh agent re-derive them from the same raw inputs, without showing it your
reasoning or your answer. It cannot inherit your framing or your slips. Agreement is
evidence; disagreement is a bug in one of the two until resolved. Skip this for routine
status.

Background: [the verification chapter](../../docs/17-verification.md).
