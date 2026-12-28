# AGENTS.md — Rules for AI agents working on HeroesMapConverter

Instructions for AI coding agents (Codex, Copilot, Cursor, Claude Code, Vibe, …).
Rules apply to files in this directory only.

## Project overview

- Python 3.12, **standard library only** (no `pip install`): `struct`, `zlib`,
  `gzip`, `json`, `argparse`, `os`.
- Repository layout: Each UI personalisation will have its own directory in this
  directory.  

## Golden rule

- a [main directory] for UI will include the data
- a new sub directory will be created for each personalized interface, with all
  visual elements pertaining this interface included in the directory
 

## Workflow

- Commit messages: conventional style, short, English — `fix:`, `docs:`,
  `test:`, `chore:`, `feat:`.
- One logical change per commit.
- Unless specified otherwise, merge into the current working branch. When starting
  a new session ask what branch to use


## House rules

This directory will include all data pertaining Tool UI.

