---
name: help
description: "Old name of /next-step. Prints one line, then runs /next-step."
metadata:
  argument-hint: "[optional: what you just finished, e.g. 'finished design-review' or 'stuck on ADRs']"
---

Before following this workflow, read `docs/CODEX-USAGE.md` once per session for tool mappings, shared resource paths, approval rules, and validation limits. Run shell steps explicitly; no Claude preprocessing or model pins apply.

# /help — old name of /next-step

Most AI tools keep `/help` for a command of their own, so this skill is now
`/next-step`.

1. Print this line exactly, as the first line of your reply:

   /help is now /next-step. Running /next-step.

2. Run the `next-step` skill with the Skill tool, passing these arguments unchanged
   (none, if this is empty): $ARGUMENTS

Do nothing else here: `/next-step` does the work.
