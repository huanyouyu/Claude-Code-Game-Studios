---
name: settings
description: "Old name of /project-settings. Prints one line, then runs /project-settings."
metadata:
  argument-hint: "[key | key=value | --local key=value]"
---

Before following this workflow, read `docs/CODEX-USAGE.md` once per session for tool mappings, shared resource paths, approval rules, and validation limits. Run shell steps explicitly; no Claude preprocessing or model pins apply.

# /settings — old name of /project-settings

Several AI tools keep `/settings` for a command of their own, so this skill is now
`/project-settings`.

1. Print this line exactly, as the first line of your reply:

   /settings is now /project-settings. Running /project-settings.

2. Run the `project-settings` skill with the Skill tool, passing these arguments unchanged
   (none, if this is empty): $ARGUMENTS

Do nothing else here: `/project-settings` does the work.
