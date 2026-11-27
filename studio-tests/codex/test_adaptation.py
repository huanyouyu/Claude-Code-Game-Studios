"""Codex adaptation checks, using temporary projects rather than game content."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("studio_dispatch", ROOT / ".codex/hooks/dispatch.py")
ADAPTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ADAPTER)


class RepositoryTests(unittest.TestCase):
    """Check native configuration and the resources the workflows actually use."""

    def test_skills_and_explicit_policies(self):
        """Every skill has portable metadata and explicit-only policies survive."""
        # Step1: Parse all skill entries with the available YAML parser.
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML unavailable; skill structure NOT ASSESSED")
        entries = sorted((ROOT / ".agents/skills").glob("*/SKILL.md"))
        self.assertEqual(len(entries), 78)
        explicit = set()
        for entry in entries:
            with self.subTest(skill=entry.parent.name):
                text = entry.read_text(encoding="utf-8")
                fields = yaml.safe_load(text.split("---", 2)[1])
                self.assertEqual(fields["name"], entry.parent.name)
                self.assertTrue(fields["description"])
                self.assertEqual(set(fields), {"name", "description", "metadata"})
                self.assertTrue(fields["metadata"]["argument-hint"])
                self.assertNotIn("CLAUDE_SKILL_DIR", text)
                self.assertFalse(".Codex/" in text, "stale resource path: " + entry.parent.name)
                self.assertNotRegex(text, r"(?m)^!`")
                # Step2: Confirm executable helper references point to real shared scripts.
                for name in re.findall(r"\.claude/(?:scripts|hooks)/[\w-]+\.sh", text):
                    self.assertTrue((ROOT / name).is_file(), name)
                policy = entry.parent / "agents/openai.yaml"
                if policy.exists():
                    self.assertFalse(yaml.safe_load(policy.read_text(encoding="utf-8"))["policy"]["allow_implicit_invocation"])
                    explicit.add(entry.parent.name)
        self.assertEqual(explicit, {"changelog", "day-one-patch", "dev-story", "help",
                                    "hotfix", "launch-checklist", "settings", "story-done"})

    def test_native_agents(self):
        """Native TOML parsing must find 49 distinct and usable role definitions."""
        # Step1: Use the standard parser, or the existing Python 3.9 pip parser.
        try:
            import tomllib as toml
        except ImportError:
            try:
                from pip._vendor import tomli as toml
            except ImportError:
                self.skipTest("TOML parser unavailable; agent structure NOT ASSESSED")
        names = []
        # Step2: Validate required fields and reject stale resource paths.
        for entry in (ROOT / ".codex/agents").glob("*.toml"):
            data = toml.loads(entry.read_text(encoding="utf-8"))
            for key in ("name", "description", "developer_instructions"):
                self.assertTrue(data[key], (entry.name, key))
            self.assertEqual(data["name"], entry.stem)
            self.assertNotIn(".Codex/", data["developer_instructions"])
            names.append(data["name"])
        self.assertEqual(len(names), 49)
        self.assertEqual(len(set(names)), 49)

    def test_encoding_and_hook_configuration(self):
        """Adapted text has no BOM and portable hooks use the native dispatcher."""
        # Step1: Restrict the scan to adaptation files, ignoring excluded directories.
        files = [ROOT / "AGENTS.md", ROOT / "docs/CODEX-USAGE.md", Path(__file__)]
        for base in (".agents/skills", ".codex/agents", ".codex/hooks"):
            files.extend(p for p in (ROOT / base).rglob("*")
                         if p.is_file() and not set(p.parts) & {"deploy", "target", "__pycache__"})
        for entry in files:
            data = entry.read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), str(entry))
            data.decode("utf-8")
        # Step2: Require a single adapter per event and no machine-specific paths.
        hooks = json.loads((ROOT / ".codex/hooks.json").read_text(encoding="utf-8"))
        self.assertNotIn("D:\\cooguo", json.dumps(hooks))
        for groups in hooks["hooks"].values():
            self.assertEqual(len(groups), 1)
            handler = groups[0]["hooks"][0]
            self.assertIn("git", handler["command"])
            self.assertIn("dispatch.py", handler["commandWindows"])
            self.assertEqual(handler["type"], "command")


class AdapterTests(unittest.TestCase):
    """Exercise hook behavior using isolated files and injected validation results."""

    def setUp(self):
        """Create a fresh disposable project and a recording validator."""
        # Step1: Isolate every file operation in an explicitly created temp directory.
        self.temp = tempfile.TemporaryDirectory(prefix="studio-codex-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.calls = []

    def record(self, root, script, payload):
        """Record a validation request without executing the pending tool operation."""
        # Step1: Retain the exact normalized payload for behavioral assertions.
        self.calls.append((script, payload))
        return subprocess.CompletedProcess([], 0, "", "")

    def event(self, patch, phase="PreToolUse"):
        """Create a native patch event with subagent context retained."""
        # Step1: Use the documented native command field, not legacy file_path.
        return {"hook_event_name": phase, "tool_name": "apply_patch",
                "agent_type": "prototyper", "tool_input": {"command": patch}}

    def test_add_chinese_file_and_multiple_files(self):
        """New files become independent checks and are never created by previews."""
        # Step1: Preview two files including Unicode content and a spaced path.
        patch = "*** Begin Patch\n*** Add File: src/中文 file.js\n+const 文本 = '你好';\n*** Add File: assets/data/items.json\n+{}\n*** End Patch"
        response, code = ADAPTER.dispatch(self.root, self.event(patch), self.record)
        # Step2: Both files get both pre-write checks, with agent context retained.
        self.assertEqual(code, 0)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.calls[0][1]["tool_input"]["content"], "const 文本 = '你好';\n")
        self.assertEqual(self.calls[0][1]["agent_type"], "prototyper")
        self.assertFalse((self.root / "src").exists())

    def test_update_multiple_hunks_without_writing(self):
        """Different exact-context hunks reconstruct one complete content preview."""
        # Step1: Prepare an existing file with two separated changes.
        path = self.root / "game.txt"
        path.write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
        patch = "*** Begin Patch\n*** Update File: game.txt\n@@\n a\n-b\n+B\n@@\n d\n-e\n+E\n*** End of File\n*** End Patch"
        changes, notes = ADAPTER.patch_changes(self.root, patch)
        # Step2: Inspect preview while confirming the real file is unchanged.
        self.assertFalse(notes)
        self.assertEqual(changes[0][1], "a\nB\nc\nd\nE\n")
        self.assertEqual(path.read_text(encoding="utf-8"), "a\nb\nc\nd\ne\n")

    def test_append_and_jump_anchor(self):
        """Explicit anchors and end-of-file markers restrict the preview location."""
        # Step1: Exercise the two supported positioning forms.
        self.assertEqual(ADAPTER.rebuild("a\nb\n", ["@@ a", "-b", "+B"]), "a\nB\n")
        self.assertEqual(ADAPTER.rebuild("a\n", ["@@", "+b", "*** End of File"]), "a\nb\n")

    def test_ambiguous_patch_reports_unassessed(self):
        """Ambiguous contexts must not produce a false successful content check."""
        # Step1: Create duplicate context that cannot identify a unique edit.
        (self.root / "x.txt").write_text("a\na\n", encoding="utf-8")
        patch = "*** Begin Patch\n*** Update File: x.txt\n@@\n-a\n+b\n*** End Patch"
        response, _ = ADAPTER.dispatch(self.root, self.event(patch), self.record)
        # Step2: Expect a visible diagnostic and no fabricated validation input.
        self.assertIn("not assessed", response["systemMessage"])
        self.assertFalse(self.calls)

    def test_missing_file_does_not_skip_other_files(self):
        """One failed preview leaves independent valid files available for checks."""
        # Step1: Combine an unavailable update with a valid new file.
        patch = "*** Begin Patch\n*** Update File: missing.txt\n@@\n-a\n+b\n*** Add File: good.txt\n+ok\n*** End Patch"
        response, code = ADAPTER.dispatch(self.root, self.event(patch), self.record)
        # Step2: The unavailable file is named and the valid file is checked.
        self.assertEqual(code, 0)
        self.assertIn("missing.txt", response["systemMessage"])
        self.assertEqual(len(self.calls), 2)

    def test_move_and_delete_require_review(self):
        """Moves check destination contents and identify deletions for review."""
        # Step1: Preview a move and deletion without performing either operation.
        (self.root / "old.txt").write_text("a\n", encoding="utf-8")
        patch = "*** Begin Patch\n*** Update File: old.txt\n*** Move to: new.txt\n@@\n-a\n+b\n*** Delete File: obsolete.txt\n*** End Patch"
        response, _ = ADAPTER.dispatch(self.root, self.event(patch), self.record)
        # Step2: Validate the new contents and preserve both deletion notices.
        self.assertEqual(self.calls[0][1]["tool_input"]["content"], "b\n")
        self.assertIn("old.txt", response["systemMessage"])
        self.assertIn("obsolete.txt", response["systemMessage"])
        self.assertTrue((self.root / "old.txt").exists())
        self.assertFalse((self.root / "new.txt").exists())

    def test_excluded_and_outside_paths(self):
        """Excluded folders are not read, and paths cannot escape the project."""
        # Step1: Include two excluded updates and an escaping file creation.
        patch = "*** Begin Patch\n*** Update File: nested/target/x\n@@\n-a\n+b\n*** Update File: deploy/x\n@@\n-a\n+b\n*** Add File: ../escape.txt\n+bad\n*** End Patch"
        response, _ = ADAPTER.dispatch(self.root, self.event(patch), self.record)
        # Step2: No file is checked; only the escaping path needs a diagnostic.
        self.assertFalse(self.calls)
        self.assertIn("escape.txt", response["systemMessage"])
        self.assertNotIn("nested/target", response["systemMessage"])

    def test_shell_command_is_normalized_and_never_run(self):
        """A native cmd field reaches validators without executing a git commit."""
        # Step1: Feed command text to recording validators only.
        event = {"hook_event_name": "PreToolUse", "tool_name": "exec_command",
                 "tool_input": {"cmd": "git commit -m example"}}
        ADAPTER.dispatch(self.root, event, self.record)
        # Step2: Both validators receive a legacy command field.
        self.assertEqual([name for name, _ in self.calls], ["validate-commit.sh", "validate-push.sh"])
        self.assertEqual(self.calls[0][1]["tool_input"]["command"], "git commit -m example")
        self.assertFalse((self.root / ".git").exists())

    def test_after_patch_checks_actual_contents(self):
        """Post-write validation sees the on-disk result rather than patch guesses."""
        # Step1: Simulate the state after the native tool completed.
        (self.root / "items.json").write_text("{broken", encoding="utf-8")
        event = self.event("*** Begin Patch\n*** Add File: items.json\n+{}\n*** End Patch", "PostToolUse")
        ADAPTER.dispatch(self.root, event, self.record)
        # Step2: Confirm that invalid actual data, not the advertised patch, is checked.
        self.assertEqual(self.calls[0][1]["tool_input"]["content"], "{broken")

    def test_blocking_status_and_json_feedback_survive(self):
        """A validator rejection remains blocking and visible in native output."""
        # Step1: Return a structured warning alongside a blocking validator status.
        result = subprocess.CompletedProcess([], 2, json.dumps({"systemMessage": "数据无效"}), "invalid JSON")
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git status"}}
        response, code = ADAPTER.dispatch(self.root, event, lambda *args: result)
        # Step2: Require both native denial and the original feedback.
        self.assertEqual(code, 2)
        self.assertEqual(response["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("数据无效", response["systemMessage"])

    def test_session_output_and_subagent_stop_do_not_loop(self):
        """Lifecycle text reaches context, while subagent completion cannot restart it."""
        # Step1: Supply the plain text emitted by the shared lifecycle scripts.
        result = subprocess.CompletedProcess([], 0, "session context", "")
        start, _ = ADAPTER.dispatch(self.root, {"hook_event_name": "SessionStart"}, lambda *args: result)
        stop, _ = ADAPTER.dispatch(self.root, {"hook_event_name": "SubagentStop"}, lambda *args: result)
        # Step2: Only the start event receives model context.
        self.assertIn("additionalContext", start["hookSpecificOutput"])
        self.assertNotIn("hookSpecificOutput", stop)

    def test_missing_runtime_is_explicit(self):
        """Runtime failure must be reported as unassessed instead of disappearing."""
        # Step1: Simulate an unavailable Bash executable.
        def unavailable(*args):
            """Represent a missing validator runtime without launching processes."""
            raise RuntimeError("Bash unavailable")
        response, code = ADAPTER.dispatch(self.root, {"hook_event_name": "SessionStart"}, unavailable)
        # Step2: Preserve an actionable non-success diagnostic without blocking the session.
        self.assertEqual(code, 0)
        self.assertIn("not assessed", response["systemMessage"])
        self.assertIn("Bash unavailable", response["systemMessage"])

    def test_malformed_patch_is_visible(self):
        """Invalid patch types and truncated envelopes produce explicit diagnostics."""
        # Step1: Cover malformed native inputs without touching any file.
        for patch in (None, {}, "*** Begin Patch\n*** Add File: x"):
            with self.subTest(patch=patch):
                changes, notes = ADAPTER.patch_changes(self.root, patch)
                # Step2: Never convert invalid input into an apparent successful check.
                self.assertFalse(changes)
                self.assertIn("not assessed", notes[0])

    def test_returned_deny_is_preserved_without_exit_two(self):
        """A native denial in JSON must block even when its process exits zero."""
        # Step1: Return the documented native denial format.
        result = subprocess.CompletedProcess([], 0, json.dumps({"hookSpecificOutput": {
            "permissionDecision": "deny", "permissionDecisionReason": "review required"}}), "")
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git status"}}
        response, code = ADAPTER.dispatch(self.root, event, lambda *args: result)
        # Step2: Require a blocking result with the original reason retained.
        self.assertEqual(code, 2)
        self.assertIn("review required", response["systemMessage"])

    def test_direct_write_respects_ignored_paths(self):
        """Legacy-compatible writes must observe the same directory exclusions."""
        # Step1: Send a direct tool call beneath an excluded directory.
        event = {"hook_event_name": "PreToolUse", "tool_name": "Write",
                 "tool_input": {"file_path": "nested/target/config.json", "content": "{}"}}
        response, code = ADAPTER.dispatch(self.root, event, self.record)
        # Step2: Excluded resources must not reach the original validators.
        self.assertEqual((response, code), ({}, 0))
        self.assertFalse(self.calls)


class IntegrationTests(unittest.TestCase):
    """Run shared scripts and the configured launcher without native hook trust."""

    def test_config_from_root_and_subfolder(self):
        """A fixture project's configuration is identical from both locations."""
        # Step1: Prepare a separate configured project with a nested working directory.
        with tempfile.TemporaryDirectory(prefix="studio-config-") as folder:
            root = Path(folder)
            (root / "design").mkdir()
            (root / "project.yaml").write_text("schema_version: 1\nmodes:\n  rigor: minimal\n", encoding="utf-8")
            env = dict(os.environ, CLAUDE_PROJECT_DIR=str(root))
            command = [ADAPTER.find_bash(), str(ROOT / ".claude/hooks/yaml-helper.sh"),
                       "resolve_config", "--keys", "workflow,automation,engine_values"]
            # Step2: Run the same read-only helper with the two working directories.
            results = [subprocess.run(command, cwd=str(cwd), env=env, capture_output=True,
                                      text=True, encoding="utf-8", timeout=30)
                       for cwd in (root, root / "design")]
            for result in results:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("workflow: minimal", result.stdout)
            self.assertEqual(results[0].stdout, results[1].stdout)

    def test_real_asset_validator_rejects_invalid_json(self):
        """The reused Bash validator really detects invalid on-disk resource JSON."""
        # Step1: Copy just the validator into a disposable project.
        with tempfile.TemporaryDirectory(prefix="studio-assets-") as folder:
            root = Path(folder)
            (root / ".claude/hooks").mkdir(parents=True)
            (root / "assets/data").mkdir(parents=True)
            shutil.copy2(ROOT / ".claude/hooks/validate-assets.sh", root / ".claude/hooks/validate-assets.sh")
            (root / "project.yaml").write_text("schema_version: 1\n", encoding="utf-8")
            path = root / "assets/data/items.json"
            path.write_text("{broken", encoding="utf-8")
            # Step2: Dispatch native post-edit input through the actual legacy validator.
            event = {"hook_event_name": "PostToolUse", "tool_name": "apply_patch", "tool_input": {
                "command": "*** Begin Patch\n*** Add File: assets/data/items.json\n+{}\n*** End Patch"}}
            response, code = ADAPTER.dispatch(root, event)
            self.assertEqual(code, 2, response)
            self.assertIn("JSON", response["systemMessage"])
            # Step3: The same real validator must accept a corrected valid JSON file.
            path.write_text("{}", encoding="utf-8")
            _, code = ADAPTER.dispatch(root, event)
            self.assertEqual(code, 0)

    def test_cli_utf8_and_invalid_json(self):
        """The actual stdin/stdout interface remains valid UTF-8 for native clients."""
        # Step1: Feed both malformed JSON and a valid Unicode patch to the adapter.
        command = [sys.executable, "-B", str(ROOT / ".codex/hooks/dispatch.py")]
        payloads = (b"{broken", json.dumps({"hook_event_name": "PreToolUse", "tool_name": "apply_patch",
                    "tool_input": {"command": "*** Begin Patch\n*** Delete File: obsolete-中文.txt\n*** End Patch"}},
                    ensure_ascii=False).encode("utf-8"))
        for payload in payloads:
            result = subprocess.run(command, input=payload, capture_output=True, cwd=str(ROOT), timeout=20)
            # Step2: Every result is a JSON object, including actionable error feedback.
            self.assertEqual(result.returncode, 0)
            response = json.loads(result.stdout.decode("utf-8"))
            self.assertIn("systemMessage", response)

    def test_configured_launcher_from_subfolder(self):
        """The exact configured hook command locates the adapter from a subfolder."""
        # Step1: Select the command appropriate to the platform.
        hooks = json.loads((ROOT / ".codex/hooks.json").read_text(encoding="utf-8"))
        handler = hooks["hooks"]["PreToolUse"][0]["hooks"][0]
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git status"}}
        if os.name == "nt":
            shell = shutil.which("pwsh") or shutil.which("powershell")
            command = [shell, "-NoProfile", "-Command", handler["commandWindows"]]
        else:
            command = [ADAPTER.find_bash(), "-c", handler["command"]]
        # Step2: Run only validation; the pending git command is never executed.
        result = subprocess.run(command, cwd=str(ROOT / "design"), input=json.dumps(event),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsInstance(json.loads(result.stdout), dict)


if __name__ == "__main__":
    unittest.main()
