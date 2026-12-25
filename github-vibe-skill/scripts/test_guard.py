import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).with_name("guard.py")
GIT = tuple(int(n) for n in re.findall(r"\d+", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)[:2])


class GuardTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "repo"
        self.log = Path(folder.name) / "claude" / "projects" / "p" / "session-1.jsonl"
        self.root.mkdir()
        self.log.parent.mkdir(parents=True)
        self.log.touch()
        (Path(folder.name) / "gitconfig").touch()
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(Path(folder.name) / "claude"),
                        CLAUDE_CODE_SESSION_ID="session-1", GIT_CONFIG_GLOBAL=str(Path(folder.name) / "gitconfig"),
                        GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q", "-b", "main")
        for key, value in {"user.name": "Test", "user.email": "test@example.com"}.items():
            self.git("config", key, value)
        self.write("a.txt", "".join(f"line {n}\n" for n in range(50)))
        self.write("b.txt", "b\n")
        self.git("add", ".")
        self.git("commit", "-qm", "seed")
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{GUARD.as_posix()}"\n'.encode())
        hook.chmod(0o755)

    def git(self, *args, check=True):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env, check=check,
                              capture_output=True, encoding="utf-8")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def name(self, text, kind="tool_use", log=None):
        with (log or self.log).open("a", encoding="utf-8") as file:
            block = {"type": kind, "input" if kind == "tool_use" else "content": {"command": text}}
            file.write(json.dumps({"message": {"content": [block]}}, ensure_ascii=False) + "\n")

    def commit_all(self, *options):
        self.git("add", "-A")
        return self.git(*options, "commit", "-qm", "change", check=False)

    def test_silent_when_files_were_named(self):
        self.write("b.txt", "mine\n")
        self.name("edit b.txt")
        result = self.commit_all()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_stops_on_a_file_nobody_named(self):
        self.write("a.txt", "mine\n")
        self.write("d/theirs.txt", "x\n")
        self.name("edit a.txt")
        self.name("d/theirs.txt", kind="tool_result")
        result = self.commit_all()
        self.assertEqual(result.returncode, 1)
        self.assertIn("d/theirs.txt", result.stderr)
        self.assertNotIn("a.txt", result.stderr)
        self.name("git diff --cached -- d/theirs.txt")
        self.assertEqual(self.commit_all().returncode, 0)

    def test_commit_of_named_path_ignores_other_staged_files(self):
        self.write("a.txt", "mine\n")
        self.write("b.txt", "theirs\n")
        self.git("add", "b.txt")
        self.name("a.txt")
        self.assertEqual(self.git("commit", "-qm", "change", "--", "a.txt", check=False).returncode, 0)

    def test_subagent_work_counts(self):
        self.write("b.txt", "mine\n")
        log = self.log.with_suffix("") / "subagents" / "agent-1.jsonl"
        log.parent.mkdir(parents=True)
        self.name("b.txt", log=log)
        self.assertEqual(self.commit_all().returncode, 0)

    def test_unusual_file_name(self):
        self.write("caf\u00e9 [1].txt", "x\n")
        self.name("caf\u00e9 [1].txt")
        self.assertEqual(self.commit_all().returncode, 0)

    def test_generated_files_are_exempt(self):
        self.write(".gitattributes", "tree.md linguist-generated\n")
        self.write("tree.md", "x\n")
        self.name(".gitattributes")
        self.assertEqual(self.commit_all().returncode, 0)

    def test_moved_folder_is_exempt(self):
        self.write("old/x.txt", "content\n")
        self.name("x.txt")
        self.commit_all()
        self.log.write_text("")
        self.name("git mv old new")
        self.git("mv", "old", "new")
        self.assertEqual(self.commit_all().returncode, 0)

    def test_stops_on_rewritten_line_endings(self):
        self.write("a.txt", (self.root / "a.txt").read_text().replace("line 7\n", "line seven\n").replace("\n", "\r\n"))
        self.name("a.txt")
        result = self.commit_all()
        self.assertEqual(result.returncode, 1)
        self.assertIn("a.txt: 100 changed lines, 2 without line endings", result.stderr)

    def test_can_be_switched_off(self):
        self.write("theirs.txt", "x\n")
        self.assertEqual(self.commit_all("-c", "vibe.guard=off").returncode, 0)

    def test_only_line_endings_without_a_session(self):
        del self.env["CLAUDE_CODE_SESSION_ID"]
        self.write("theirs.txt", "x\n")
        self.assertEqual(self.commit_all().returncode, 0)

    def test_merge_is_left_alone(self):
        self.git("checkout", "-qb", "side")
        self.write("c.txt", "c\n")
        self.commit_all("-c", "vibe.guard=off")
        self.git("checkout", "-q", "main")
        self.git("merge", "--no-commit", "--no-ff", "side")
        self.assertEqual(self.git("commit", "-qm", "merge", check=False).returncode, 0)

    def test_broken_log_does_not_block(self):
        self.write("b.txt", "mine\n")
        self.log.write_text('{"tool_use" broken\n{"message": {"content": "\\"tool_use\\""}}\n')
        self.name("b.txt")
        self.assertEqual(self.commit_all().returncode, 0)

    def push(self, url, theirs="0" * 40, *options):
        """Calls the push hook as git does, for a machine whose home folder is /home/someone."""
        head = self.git("rev-parse", "HEAD").stdout.strip()
        home = str(self.root.parent / "home" / "someone")
        env = dict(self.env, HOME=home, USERPROFILE=home, PATH=os.environ["PATH"])
        return subprocess.run(["git", *options, "-c", f'alias.guard=!"{Path(sys.executable).as_posix()}" "{GUARD.as_posix()}" push',
                               "guard", "origin", url], cwd=self.root, env=env, encoding="utf-8", capture_output=True,
                              input=f"refs/heads/main {head} refs/heads/main {theirs}\n")

    def test_push_stops_on_the_home_folder(self):
        clean = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertEqual(self.push("https://example.invalid/r.git").returncode, 0)
        for text in ("C:\\\\Home\\\\someone\\\\x", "/home/someone", "C--Home-someone-x"):
            self.write("tool.py", text + "\n")
            self.git("add", ".")
            self.git("-c", "vibe.guard=off", "commit", "-qm", "tool")
            result = self.push("https://example.invalid/r.git", clean)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("tool.py", result.stderr)
            self.git("reset", "-q", "--hard", clean)

    def test_push_reads_binary_files(self):
        self.write("tool.exe", "\0\1\r\0abc\r+++ x\r/home/someone/src/main.c\0")
        self.git("add", ".")
        self.git("-c", "vibe.guard=off", "commit", "-qm", "build")
        result = self.push("https://example.invalid/r.git")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr, r"\(1\):\n  [0-9a-f]{7,} tool\.exe\n")

    def test_push_sees_history_and_messages_but_not_what_is_already_there(self):
        self.git("-c", "vibe.guard=off", "commit", "--allow-empty", "-qm", "ran in /home/someone/x")
        leaked = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("commit", "--allow-empty", "-qm", "later, near /home/someone-else and /home/someones")
        result = self.push("https://example.invalid/r.git")
        self.assertEqual(result.returncode, 1)
        self.assertIn("(1)", result.stderr)
        self.assertIn(f"{leaked[:7]} message", result.stderr)
        self.assertEqual(self.push("https://example.invalid/r.git", leaked).returncode, 0)
        self.assertEqual(self.push(str(self.root)).returncode, 0)
        self.assertEqual(self.push("https://example.invalid/r.git", "0" * 40, "-c", "vibe.guard=off").returncode, 0)

    @unittest.skipIf(GIT < (2, 54), "git runs hooks from config since 2.54")
    def test_install_and_uninstall(self):
        (self.root / ".git" / "hooks" / "pre-commit").unlink()
        run = lambda verb: subprocess.run([sys.executable, str(GUARD), verb], cwd=self.root, env=self.env, check=True)
        self.write("theirs.txt", "x\n")
        run("install")
        self.assertEqual(self.commit_all().returncode, 1)
        events = self.git("config", "--global", "--get-regexp", r"^hook\..*event$").stdout.split()
        self.assertEqual(events[1::2], ["pre-commit", "pre-push"])
        run("uninstall")
        self.assertEqual(self.git("config", "--global", "--get-regexp", "^hook", check=False).stdout, "")
        self.assertEqual(self.commit_all().returncode, 0)


if __name__ == "__main__":
    unittest.main()
