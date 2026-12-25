#!/usr/bin/env python3
"""A git guard for coding agents. It is silent unless something looks wrong.

    guard.py install [--here]     run before every commit and push, on this machine or in this repository
    guard.py uninstall [--here]
    guard.py audit                search all history here for this machine's home folder, before making it public
    guard.py                      the commit hook, called by git
    guard.py push REMOTE URL      the push hook, called by git

It stops a commit that
  * contains a file the agent's session has never named, or
  * rewrites the line endings of a file.

It stops a push that would publish the path of this machine's home folder, in a file or a commit message.
Private repositories may hold it.

Looking at a file by name is enough to clear it. A problem inside the guard never blocks a commit or a push.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

EOL_LINES = 10  # smaller changes of line endings are left alone
SHOWN = 10


def git(*args, text=None):
    return subprocess.run(["git", *args], input=text, check=True, capture_output=True,
                          encoding="utf-8", errors="replace").stdout


def split(raw):
    return [part for part in raw.split("\0") if part]


def in_sequence():
    """A merge, rebase, revert or cherry-pick brings in files that nobody has to name."""
    names = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
    return any(Path(git("rev-parse", "--git-path", name).strip()).exists() for name in names)


def staged_files():
    """Files in this commit, without exact moves and files marked linguist-generated."""
    files = split(git("diff", "--cached", "--name-only", "-z", "-M100%", "--diff-filter=r"))
    if not files:
        return []
    fields = git("check-attr", "-z", "--stdin", "linguist-generated", text="\0".join(files) + "\0").split("\0")
    generated = {path for path, value in zip(fields[0::3], fields[2::3]) if value in ("set", "true")}
    return [path for path in files if path not in generated]


def session_logs():
    """Transcripts of the Claude Code session that runs this commit, with its subagents."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not re.fullmatch(r"[\w-]+", session):
        return []
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    return [*home.glob(f"*/{session}.jsonl"), *home.glob(f"*/{session}/**/*.jsonl")]


def never_named(files, logs):
    """Files whose name appears in no tool input. Tool output does not count as looking."""
    missing = {path: path.rsplit("/", 1)[-1].lower() for path in files}
    for log in logs:
        with log.open("rb") as lines:
            for line in lines:
                if not missing:
                    return []
                if b'"tool_use"' not in line:
                    continue
                try:
                    content = json.loads(line)["message"]["content"]
                except (ValueError, KeyError, TypeError):
                    continue
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        said = json.dumps(block.get("input"), ensure_ascii=False).lower()
                        missing = {path: name for path, name in missing.items() if name not in said}
    return list(missing)


def line_counts(*options):
    rows = (row.split("\t", 2) for row in split(git("diff", "--cached", "--numstat", "--no-renames", "-z", *options)))
    return {path: int(added) + int(deleted) for added, deleted, path in rows if added != "-"}


def rewritten_endings():
    every, real = line_counts(), line_counts("--ignore-cr-at-eol")
    return [(path, count, real.get(path, 0)) for path, count in every.items()
            if count - real.get(path, 0) > EOL_LINES]


def listing(rows):
    more = [f"  ... {len(rows) - SHOWN} more"] if len(rows) > SHOWN else []
    return [f"  {row}" for row in rows[:SHOWN]] + more


def reasons():
    if git("config", "--default", "on", "--get", "vibe.guard").strip() == "off" or in_sequence():
        return []
    out = []
    endings = rewritten_endings()
    if endings:
        out += ["Line endings were rewritten:",
                *listing([f"{path}: {count} changed lines, {real} without line endings" for path, count, real in endings]),
                "Restore the original endings and stage the file again."]
    logs = session_logs()
    unknown = never_named(staged_files(), logs) if logs else []
    if unknown:
        out += [f"Never named in this session, so possibly someone else's work ({len(unknown)}):",
                *listing(unknown),
                "Unstage them with `git restore --staged -- FILE`, or read them with `git diff --cached -- FILE`",
                "and commit again if they belong."]
    return out


def home_path():
    """Matches the home folder however it is written: C:\\Users\\me, /c/Users/me, /home/me, C--Users-me."""
    parts = Path.home().parts
    if len(parts) < 3:  # a shared home such as /root names nobody
        return None
    parent, name = re.escape(parts[-2]), re.escape(parts[-1])
    return re.compile(rf"{parent}[/\\]+{name}(?![\w-])|{parent}-+{name}(?!\w)", re.IGNORECASE)


def leaks(*revisions):
    """Commits that add the home folder, as "commit file" or "commit message"."""
    private = home_path()
    if not private:
        return []
    found, commit, where = {}, "", ""
    log = subprocess.Popen(["git", "log", "--format=%x00%h%n%B", "-p", "-U0", "--no-color", "--no-ext-diff",
                            "--no-textconv", "--text", "--ignore-missing", *revisions, "--"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL)
    with log:
        for raw in log.stdout:  # bytes, because text mode would also split binary files at a lone \r
            line = raw.decode("utf-8", "replace")
            if line.startswith("\0"):
                commit, where = line[1:].strip(), "message"
            elif line.startswith("diff --git "):
                where = ""
            elif line.startswith("+++ "):
                where = line[4:].strip().removeprefix("b/")
            if (where == "message" or line.startswith("+")) and private.search(line):
                found[f"{commit} {where}"] = True
    if log.returncode:
        raise RuntimeError("git log failed")
    return list(found)


def visibility(url):
    """PUBLIC, PRIVATE or INTERNAL, or "" when it cannot be told."""
    if url.startswith("file://") or Path(url).exists():
        return "PRIVATE"
    try:
        return subprocess.run(["gh", "repo", "view", url, "--json", "visibility", "-q", ".visibility"],
                              capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def push_reasons(remote, url, updates):
    if git("config", "--default", "on", "--get", "vibe.guard").strip() == "off":
        return []
    found = {}
    for update in updates:
        _, local, _, theirs = update.split()
        if set(local) == {"0"}:  # deletes a branch
            continue
        known = [f"--remotes={remote}"] if set(theirs) == {"0"} else [theirs]
        found.update(dict.fromkeys(leaks(local, "--not", *known)))
    seen = visibility(url) if found else ""
    if not found or seen in ("PRIVATE", "INTERNAL"):
        return []
    return [f"{url} is public." if seen else f"Could not tell whether {url} is public.",
            f"These commits contain the path of this machine's home folder ({len(found)}):", *listing(list(found)),
            "A later commit that removes it does not help, because history is published too.",
            "Remove it from commits that are not public yet. Ask the user before rewriting anything already pushed."]


def audit():
    found = leaks("--branches", "--tags", "--remotes")
    print("\n".join(["Commits that contain the path of this machine's home folder:", *found] if found
                    else ["No commit contains the path of this machine's home folder."]))
    return 1 if found else 0


def hook(what, *push):
    try:
        found = push_reasons(*push, sys.stdin.read().splitlines()) if push else reasons()
    except Exception as error:  # the guard must never be the thing that blocks work
        print(f"vibe guard skipped: {error}", file=sys.stderr)
        return 0
    if not found:
        return 0
    print("\n".join([f"vibe guard: nothing was {'pushed' if push else 'committed'}.", *found,
                     f"If all of this is intended: git -c vibe.guard=off {what} ..."]), file=sys.stderr)
    return 1


def setup(verb, scope):
    if verb == "uninstall":
        for name in ("hook.vibe", "hook.vibe-push"):
            subprocess.run(["git", "config", scope, "--remove-section", name], capture_output=True)
        print("vibe guard removed")
        return 0
    version = tuple(int(part) for part in re.findall(r"\d+", git("--version"))[:2])
    if version < (2, 54):
        print("vibe guard needs git 2.54 or newer, which can run hooks from its config", file=sys.stderr)
        return 1
    command = f'"{Path(sys.executable).as_posix()}" "{Path(__file__).resolve().as_posix()}"'
    git("config", scope, "hook.vibe.command", command)
    git("config", scope, "hook.vibe.event", "pre-commit")
    git("config", scope, "hook.vibe-push.command", command + " push")
    git("config", scope, "hook.vibe-push.event", "pre-push")
    print("vibe guard installed for", "this repository" if scope == "--local" else "every repository on this machine")
    return 0


def main(args):
    sys.stderr.reconfigure(encoding="utf-8")
    if not args:
        return hook("commit")
    if args[0] == "push" and len(args) == 3:
        return hook("push", *args[1:])
    if args == ["audit"]:
        return audit()
    if args[0] in ("install", "uninstall") and args[1:] in ([], ["--here"]):
        return setup(args[0], "--local" if args[1:] else "--global")
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
