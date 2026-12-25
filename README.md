# GitHub Vibe Skill

[![Tests](https://github.com/Ally-for-Hire/github-vibe-skill/actions/workflows/test.yml/badge.svg)](https://github.com/Ally-for-Hire/github-vibe-skill/actions/workflows/test.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)

**A git guard for AI coding agents. It says nothing until a commit or push is about to go wrong.**

Git rarely tells an agent it made a mistake. Sweeping in someone else's half-finished file and rewriting every line ending
in a file both exit with success. The usual answer is to give the agent more instructions, which cost attention on
every task and are forgotten in the long, busy sessions where they matter.

This guard runs inside git instead. The agent has nothing to read, nothing to remember and no new command to use.

## What it looks like

An agent runs `git add -A` in a folder it shares with other people and agents:

```console
$ git commit -m "Fix turret drift"
vibe guard: nothing was committed.
Never named in this session, so possibly someone else's work (1):
  src/radar.py
Unstage them with `git restore --staged -- FILE`, or read them with `git diff --cached -- FILE`
and commit again if they belong.
If all of this is intended: git -c vibe.guard=off commit ...
```

An ordinary commit prints nothing extra.

## How it works

```mermaid
flowchart TD
    Commit([git commit]) --> Files[Read the exact files<br/>in this commit]
    Files --> Endings{Line endings<br/>rewritten?}
    Endings -->|no| Named{Has the session<br/>named every file?}
    Named -->|yes| Done([Commit, silently])
    Endings -->|yes| Stop([Stop and say why])
    Named -->|no| Stop
```

- **It asks git, not the command line.** A pre-commit hook sees exactly what is about to be recorded, however the agent
  staged it.
- **It knows what the agent touched.** Claude Code keeps a log of each session. A file whose name appears in none of the
  session's tool calls was never opened, edited or staged by name.
- **Looking is the way through.** Reading the file by name clears it, so the quickest way past the guard is the check it
  asks for.
- **It fails open.** An error inside the guard never blocks a commit.

Merges, rebases, exact moves and files marked `linguist-generated` are left alone.

### Before a push

A second check stops a push to a public repository when its new commits contain the path of your home folder, which
gives away your account name. It reads every new commit and message, because deleting the path later leaves it in the
history. Private repositories may hold it. If the guard cannot tell whether a repository is public, it stops and says so.

Making a private repository public involves no push, so check it first:

```sh
python github-vibe-skill/scripts/guard.py audit
```

## Does it help?

The first version of this project was a skill with its own commit command. In 20 small trial runs, agents with it made
no fewer mistakes than agents without it, and used more tool calls. It was removed.

The commit checks were then tested by replaying them over 2,102 real commits made by coding agents:

| | Commits |
| --- | --- |
| Passed in silence | 97.9% |
| Stopped for files the session never named | 38 |
| Stopped for rewritten line endings | 9 |

Three commits were stopped for both. One stop was a 9-line edit that had been committed as 5,844 changed lines. With no generated files marked, the
share of stopped commits rises from 2.1% to 5.4%. The replay shows what the guard would have stopped. It does not show
that every stop was a mistake, and the commits all come from one developer's machine.

## Install

You need Git 2.54 or newer and Python 3.10 or newer.

```sh
git clone https://github.com/Ally-for-Hire/github-vibe-skill.git
cd github-vibe-skill
python github-vibe-skill/scripts/guard.py install
```

This covers every repository on the machine and runs beside any hooks they already have. Add `--here` for a single
repository, or use `uninstall` to remove it. Keep the cloned folder, because git runs the guard from there.

To let an agent set up and explain the guard itself, copy the inner `github-vibe-skill` folder to `~/.claude/skills`
for Claude Code or `~/.codex/skills` for Codex. When updating, delete the old copy first.

## Limits

- The check for unknown files needs a Claude Code session. Everywhere else, only line endings are checked.
- It works by file name. If a session has named a file, someone else's edits inside it are not noticed.
- The push check looks for the home folder and nothing else. It is not a secret scanner. It asks the GitHub CLI whether a
  repository is public.
- It does not run your tests.

## Also included

A generator for GitHub repositories that deploy a [Cloudflare Worker](github-vibe-skill/references/cloudflare-worker.md),
with tests, a deploy workflow pinned to exact action versions, and secrets that never touch the command line.

```sh
python github-vibe-skill/scripts/scaffold_worker_repo.py owner/my-worker --output ../my-worker
```

## Project structure

| Path | Purpose |
| --- | --- |
| [`scripts/guard.py`](github-vibe-skill/scripts/guard.py) | The guard and its installer |
| [`scripts/scaffold_worker_repo.py`](github-vibe-skill/scripts/scaffold_worker_repo.py) | The Cloudflare Worker generator |
| [`SKILL.md`](github-vibe-skill/SKILL.md) | What an agent reads when it needs help |
| [`references/`](github-vibe-skill/references) | Worker setup, security and troubleshooting |

## Tests

```sh
python github-vibe-skill/scripts/test_guard.py
python github-vibe-skill/scripts/test_scaffold_worker_repo.py
```

The guard tests make real commits in temporary repositories. They run on Linux, Windows and macOS.

## License

[MIT](LICENSE)
