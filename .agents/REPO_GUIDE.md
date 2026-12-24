# cbz2kindle: agent guide

Converts CBZ/CBR comics to `.kfx` for a Kindle Colorsoft with calibre and the KFX Output plugin, in Docker. This file is the single source for `AGENTS.md` and `CLAUDE.md` (both are symlinks to it). Edit it here.

## Skills (canonical: `.agents/skills/`)

| Skill | Use for |
|---|---|
| `cbz2kindle` | Convert a comic, set or verify an ASIN, check a cover |
| `cbz2kindle-dev` | Change code, Dockerfile, plugin or calibre version, fix build or self-test failures |
| `verified-delivery-workflow` | Evidence-based delivery, review triage, autonomous or overnight runs |

Discovery paths are symlinks to the same folders, never copies:
- Codex and Gemini CLI read `.agents/skills/` directly.
- Claude Code reads `.claude/skills/<name>` (symlink). Gemini CLI also gets `.gemini/skills/<name>` (symlink).
- Add a skill: create `.agents/skills/<name>/SKILL.md`, then `ln -s ../../.agents/skills/<name> .claude/skills/<name>` and the same for `.gemini/skills/`.

## Layout

- `cbz2kindle/` Python package. `__main__.py` and the other modules run in the image venv. `calibre_job.py` runs only in calibre's bundled Python via `calibre-debug`.
- `Dockerfile` pins calibre (official installer, `ARG CALIBRE_VERSION`) and installs the KFX Output plugin. The build runs `--self-test`.
- `compose.yaml` services: `cbz2kindle` (no network, converts) and `online` (network, checks ASIN/ISBN/cover).
- `books/` input and output (mounted `/books`). `library/` calibre library (mounted `/library`). `plugins/` optional plugin zip. `scratch/` reports, ledgers, probe scripts.
- `README.md` user guide for Windows WSL2.

## Commands

```bash
docker compose build                                   # rebuild after any code change
docker compose run --rm online FILE --asin B... --check-only
docker compose run --rm cbz2kindle FILE --asin B... [-o DIR]
```

## Rules

- Code is copied into the image. Rebuild before testing a change.
- Never mix the two Pythons: `calibre_job.py` imports only calibre and the stdlib; the venv code never imports calibre.
- A Kindle ASIN is `B` plus 9 characters. A print ISBN is not one. Verify user-given ASINs with `--check-only` before converting; never adopt a suggested ASIN without the user's confirmation.
- The build self-test must not use the network.
- After a behavior or option change, update `README.md`.
- Never claim a cover shows on a device without a device test.
- Do not delete user files in `books/` or `library/`. Remove only what the task generated.
