---
name: github-vibe-skill
description: Set up, explain or respond to the vibe guard, git hooks that stop commits containing files the session never touched or rewritten line endings, and pushes that publish the home folder path. Use when a commit prints "vibe guard", when the user wants safer commits from coding agents, before making a private repository public, or to create a GitHub repository that deploys a Cloudflare Worker.
---

# GitHub Vibe Skill

## When the guard stops a commit

Nothing was committed. The message names the files.

- **Never named in this session:** the file may be someone else's work. Leave it out with `git restore --staged -- FILE`. If you think it belongs, read `git diff --cached -- FILE` and commit again. Reading it by name is enough to clear it.
- **Line endings were rewritten:** restore the original endings and stage the file again.
- **All of it is intended:** `git -c vibe.guard=off commit ...` skips the guard once. Tell the user when you do this.

If a generated file is stopped often, suggest marking it `linguist-generated` in `.gitattributes`.

## When the guard stops a push

Nothing was pushed. Commits on their way to a public repository contain the path of this machine's home folder, which holds the user's account name.

- If those commits are not public yet, take the path out of each one. A later commit that removes it does not help.
- If an old branch or clone brought them back, use the current remote branch instead.
- Ask the user before rewriting anything already pushed. `git -c vibe.guard=off push ...` skips the guard once. Tell the user when you do this.

## Before making a repository public

No push happens then, so run `python <skill>/scripts/guard.py audit` in the repository first. It searches all branches and tags.

## Set up

Installing changes git's configuration, so do it when the user asks.

    python <skill>/scripts/guard.py install          every repository on this machine
    python <skill>/scripts/guard.py install --here   this repository only

`uninstall` takes the same option. It needs git 2.54 or newer.

## New Cloudflare Worker repository

Read `references/cloudflare-worker.md`.
