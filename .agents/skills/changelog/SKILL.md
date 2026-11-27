---
name: changelog
description: "Old name of /write-changelog. Prints one line, then runs /write-changelog."
metadata:
  argument-hint: "[version|sprint-number]"
---

Before following this workflow, read `docs/CODEX-USAGE.md` once per session for tool mappings, shared resource paths, approval rules, and validation limits. Run shell steps explicitly; no Claude preprocessing or model pins apply.

# /changelog — old name of /write-changelog

Several AI tools keep `/changelog` for a command of their own, so this skill is now
`/write-changelog`.

1. Print this line exactly, as the first line of your reply:

   /changelog is now /write-changelog. Running /write-changelog.

2. Run the `write-changelog` skill with the Skill tool, passing these arguments unchanged
   (none, if this is empty): $ARGUMENTS

Do nothing else here: `/write-changelog` does the work.
