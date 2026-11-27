#!/usr/bin/env python3
"""Translate Codex hook events into the existing studio hook contracts.

Only reads patch previews; file writes remain the responsibility of Codex.
Requires Python 3.9+ and Bash (Git Bash on native Windows).
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

IGNORED = {"deploy", "target"}


def checked_path(root, value):
    """Resolve a project path and exclude ignored directories before any read."""
    # Step1: Resolve separators and require the path to remain in this project.
    path = (root / str(value).replace("\\", "/")).resolve()
    relative = path.relative_to(root.resolve())
    # Step2: Return no target for directories the user has explicitly excluded.
    return None if any(part.lower() in IGNORED for part in relative.parts) else path


def find_bash():
    """Select executable Bash, preferring Git Bash over the Windows WSL shim."""
    # Step1: On Windows derive Git Bash from the installed Git executable.
    candidates = []
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            candidates.extend(Path(git).resolve().parent.parent / part
                              for part in ("bin/bash.exe", "usr/bin/bash.exe"))
    # Step2: Use PATH only when it does not point to the Windows WSL launcher.
    found = shutil.which("bash")
    if found and not (os.name == "nt" and "system32" in found.lower()):
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("Bash unavailable; install Git for Windows or add Bash to PATH.")


def rebuild(original, body):
    """Preview exact-context patch hunks, refusing ambiguous or unsupported edits."""
    # Step1: Split native patch hunks without altering the real file.
    lines = original.splitlines()
    cursor = 0
    index = 0
    while index < len(body):
        marker = body[index]
        if marker == "*** End of File":
            index += 1
            continue
        if not marker.startswith("@@"):
            raise ValueError("unsupported update hunk")
        anchor = marker[2:].strip()
        if anchor:
            matches = [i for i in range(cursor, len(lines)) if lines[i] == anchor]
            if not matches:
                raise ValueError("jump anchor not found")
            cursor = matches[0] + 1
        index += 1
        old, new = [], []
        end_of_file = False
        while index < len(body) and not body[index].startswith("@@"):
            line = body[index]
            if line == "*** End of File":
                end_of_file = True
                index += 1
                break
            if not line or line[0] not in " +-":
                raise ValueError("unsupported patch line")
            if line[0] in " -":
                old.append(line[1:])
            if line[0] in " +":
                new.append(line[1:])
            index += 1
        # Step2: Apply a unique exact match; a missing preview is reported, never guessed.
        if old:
            positions = [i for i in range(cursor, len(lines) - len(old) + 1)
                         if lines[i:i + len(old)] == old
                         and (not end_of_file or i + len(old) == len(lines))]
            if len(positions) != 1:
                raise ValueError("patch context missing or ambiguous")
            start = positions[0]
        else:
            start = len(lines) if end_of_file else cursor
        lines[start:start + len(old)] = new
        cursor = start + len(new)
    # Step3: Native patches normally produce newline-terminated text.
    return "\n".join(lines) + ("\n" if lines else "")


def patch_changes(root, patch, after=False):
    """Return per-file write/delete previews and explicit unassessed diagnostics."""
    # Step1: Require a complete native patch envelope before inspecting file paths.
    if not isinstance(patch, str):
        return [], ["Patch checks not assessed: patch is not text."]
    lines = patch.splitlines()
    if not lines or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        return [], ["Patch checks not assessed: unsupported patch envelope."]
    changes, notes = [], []
    index = 1
    while index < len(lines) - 1:
        header = lines[index]
        kinds = {"*** Add File: ": "add", "*** Update File: ": "update",
                 "*** Delete File: ": "delete"}
        prefix = next((key for key in kinds if header.startswith(key)), None)
        if prefix is None:
            return changes, notes + ["Patch checks not assessed: unknown file header."]
        kind = kinds[prefix]
        name = header[len(prefix):]
        index += 1
        destination = name
        if kind == "update" and lines[index].startswith("*** Move to: "):
            destination = lines[index][len("*** Move to: "):]
            index += 1
        body = []
        while index < len(lines) - 1 and not any(
                lines[index].startswith(key) for key in kinds):
            body.append(lines[index])
            index += 1
        # Step2: Exclude paths before reading old or new contents.
        try:
            source = checked_path(root, name)
            target = checked_path(root, destination)
            if source is None or target is None:
                continue
            if kind == "delete":
                changes.append((source, None, "delete"))
                continue
            if after:
                content = target.read_text(encoding="utf-8")
            elif kind == "add":
                if any(not line.startswith("+") for line in body):
                    raise ValueError("unsupported add-file content")
                content = "\n".join(line[1:] for line in body) + ("\n" if body else "")
            else:
                content = rebuild(source.read_text(encoding="utf-8"), body)
            # Step3: Record both sides of a move for path and deletion feedback.
            if source != target:
                changes.append((source, None, "delete"))
            changes.append((target, content, "write"))
        except (OSError, ValueError, IndexError) as error:
            notes.append("File checks not assessed for %s: %s" % (name, error))
    return changes, notes


def run_legacy(root, script, payload):
    """Run a fixed shared hook with structured input; never execute tool commands."""
    # Step1: Supply an explicit project root and UTF-8 to the original hooks.
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(root), PYTHONIOENCODING="utf-8")
    # Step2: Pass JSON on stdin without shell interpolation.
    return subprocess.run(
        [find_bash(), str(root / ".claude/hooks" / script)],
        input=json.dumps(payload, ensure_ascii=False), capture_output=True,
        text=True, encoding="utf-8", errors="replace", cwd=str(root),
        env=env, timeout=15)


def dispatch(root, event, runner=run_legacy):
    """Route one event and merge all warnings into a valid Codex hook response."""
    # Step1: Normalize the event, retaining user/session/subagent metadata.
    root = root.resolve()
    event = dict(event)
    event["cwd"] = str(root)
    phase = event.get("hook_event_name", "")
    tool = event.get("tool_name", "")
    raw = event.get("tool_input", {})
    data = dict(raw) if isinstance(raw, dict) else {"command": raw}
    tasks, notes = [], []
    if phase in ("PreToolUse", "PostToolUse"):
        before = phase == "PreToolUse"
        if tool in ("Bash", "PowerShell", "exec_command", "shell", "shell_command"):
            if before:
                data["command"] = data.get("command", data.get("cmd", ""))
                payload = dict(event, tool_name="Bash", tool_input=data)
                tasks.extend((name, payload) for name in
                             ("validate-commit.sh", "validate-push.sh"))
        elif tool == "apply_patch":
            patch = data.get("command", data.get("patch", data.get("input", "")))
            changes, diagnostics = patch_changes(root, patch, after=not before)
            notes.extend(diagnostics)
            for path, content, kind in changes:
                if kind == "delete":
                    notes.append("Deletion/move source requires review: " + str(path.relative_to(root)))
                    continue
                payload = dict(event, tool_name="Write",
                               tool_input={"file_path": str(path), "content": content})
                names = ("validate-write.sh", "validate-registry.sh") if before else ("validate-assets.sh",)
                tasks.extend((name, payload) for name in names)
                if not before and path.is_relative_to(root / ".agents/skills"):
                    notes.append("Codex skill changed; run python -B -m unittest discover -s studio-tests/codex.")
        elif tool in ("Write", "Edit", "Read"):
            try:
                path = checked_path(root, data.get("file_path", ""))
                if path and path != root:
                    payload = dict(event, tool_input=dict(data, file_path=str(path)))
                    names = (("validate-read.sh",) if tool == "Read" and before else
                             ("validate-write.sh", "validate-registry.sh") if before else
                             ("validate-assets.sh",))
                    tasks.extend((name, payload) for name in names)
            except (ValueError, OSError) as error:
                notes.append("File checks not assessed: " + str(error))
    else:
        # Step2: Reuse lifecycle hooks whose input formats remain compatible.
        lifecycle = {"SessionStart": ("session-start.sh", "detect-gaps.sh"),
                     "PreCompact": ("pre-compact.sh",),
                     "SubagentStart": ("log-agent.sh",),
                     "SubagentStop": ("log-agent-stop.sh",)}
        tasks.extend((name, event) for name in lifecycle.get(phase, ()))
    # Step3: Execute validations and preserve blocking status plus model-visible output.
    blocked = []
    for script, payload in tasks:
        try:
            result = runner(root, script, payload)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            notes.append("%s not assessed: %s" % (script, error))
            continue
        for stream in (result.stdout.strip(), result.stderr.strip()):
            if not stream:
                continue
            try:
                response = json.loads(stream)
            except (ValueError, TypeError):
                notes.append(stream)
                continue
            if not isinstance(response, dict):
                notes.append(stream)
                continue
            specific = response.get("hookSpecificOutput", {})
            message = response.get("systemMessage") or specific.get("additionalContext") or response.get("reason")
            if message:
                notes.append(str(message))
            if response.get("decision") == "block" or specific.get("permissionDecision") == "deny":
                blocked.append(message or specific.get("permissionDecisionReason", script + " blocked"))
        if result.returncode == 2:
            blocked.append(result.stderr.strip() or result.stdout.strip() or script + " blocked")
        elif result.returncode:
            notes.append("%s not assessed: exit %s" % (script, result.returncode))
    # Step4: Emit a single JSON object; SubagentStop context must not restart an agent.
    messages = "\n".join(dict.fromkeys(notes + blocked))
    response = {}
    if messages:
        response["systemMessage"] = messages
        if phase in ("SessionStart", "SubagentStart", "PreToolUse", "PostToolUse"):
            response["hookSpecificOutput"] = {"hookEventName": phase, "additionalContext": messages}
    if blocked:
        if phase == "PreToolUse":
            response.setdefault("hookSpecificOutput", {}).update(
                hookEventName=phase, permissionDecision="deny",
                permissionDecisionReason="\n".join(blocked))
        return response, 2
    return response, 0


def main():
    """Read one native hook event and emit valid feedback without changing source."""
    # Step1: Decode native hook JSON as UTF-8, including Chinese paths.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    # Step2: Anchor the adapter to its own project.
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            raise ValueError("hook payload must be an object")
        root = Path(__file__).resolve().parents[2]
        # Step3: Route the event and print one JSON response.
        response, status = dispatch(root, event)
    except (ValueError, TypeError, OSError) as error:
        response, status = {"systemMessage": "Codex checks not assessed: " + str(error)}, 0
    sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
    if status == 2:
        sys.stderr.write(response.get("systemMessage", "Studio hook blocked the operation.") + "\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
