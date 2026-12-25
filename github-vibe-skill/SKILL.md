---
name: github-vibe-skill
description: Set up, explain or respond to the vibe guard, a git hook that stops commits containing files the session never touched or rewritten line endings. Use when a commit prints "vibe guard", when the user wants safer commits from coding agents, or to create a GitHub repository that deploys a Cloudflare Worker.
---

# GitHub Vibe Skill

## When the guard stops a commit

Nothing was committed. The message names the files.

- **Never named in this session:** the file may be someone else's work. Leave it out with `git restore --staged -- FILE`. If you think it belongs, read `git diff --cached -- FILE` and commit again. Reading it by name is enough to clear it.
- **Line endings were rewritten:** restore the original endings and stage the file again.
- **All of it is intended:** `git -c vibe.guard=off commit ...` skips the guard once. Tell the user when you do this.

If a generated file is stopped often, suggest marking it `linguist-generated` in `.gitattributes`.

## Set up

Installing changes git's configuration, so do it when the user asks.

    python <skill>/scripts/guard.py install          every repository on this machine
    python <skill>/scripts/guard.py install --here   this repository only

`uninstall` takes the same option. It needs git 2.54 or newer.

## New Cloudflare Worker repository

Read `references/cloudflare-worker.md`.
