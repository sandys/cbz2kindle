---
name: cbz2kindle-dev
description: Maintain, debug and extend the cbz2kindle codebase (Python package, Dockerfile, compose, calibre job, online checks). Use when changing code in cbz2kindle/, updating calibre or the KFX Output plugin, fixing a failed docker build or --self-test, adding a CLI option or an online check, or reviewing the repo for bugs.
---

# cbz2kindle-dev: change the code safely

## Context & Purpose

Trigger on any edit to `cbz2kindle/*.py`, `Dockerfile`, `compose.yaml`, `requirements.txt`, `plugins/`, or on a build or self-test failure. For running conversions use the `cbz2kindle` skill instead.

Architecture (two Pythons, never mix them):
- `cbz2kindle/__main__.py` runs in the image venv `/opt/venv/bin/python` (Python 3.12, Pillow). It parses options, reads the archive, prepares pages, writes the KPF, then runs `calibre-debug calibre_job.py job.json` as a subprocess without `PYTHONPATH`.
- `cbz2kindle/calibre_job.py` runs in calibre's bundled Python. It imports only calibre and the stdlib. It creates the library record, runs `calibre-debug -r "KFX Output" -- --book --asin B... in.kpf out.kfx` (or `--doc`), embeds metadata, reads the KFX back and compares. Its answer goes to `answer.json` because the plugin logs to stdout.
- `archive.py` (unpack, sort), `pages.py` (JPEG passthrough, spreads, strips), `meta.py` (details, ComicInfo, ASIN/ISBN parsing, `isbn10_of`), `online.py` (Amazon and Open Library checks), `_vendor/kpf_generator.py` (MIT, edits marked `cbz2kindle:`).
- calibre is installed from the official installer, pinned by `ARG CALIBRE_VERSION` (currently 9.21.0), on `PATH=/opt/calibre`. The plugin comes from `plugins/*.zip` if present, else from plugins.calibre-ebook.com.
- Code is copied into the image. Edits take effect only after `docker compose build`.

## Step-by-Step Workflow

1. Read the files you will touch and `README.md`. Read `references/open-items.md` for known gaps before choosing work.
2. Make the smallest change that fixes the problem. Edit files with the edit tools. Keep shell commands short; put multi-step logic in a Python script under `scratch/`.
3. Add or extend a check in `self_test()` (`__main__.py`) for every new behavior or bug fixed. The self-test must not use the network.
4. Run `docker compose build > /tmp/build.log 2>&1` in the background (about 1 minute when cached, 7 when not). Read the tail of the log and grep it for `self-test:`, `Error`, `Traceback`.
5. Run a real conversion with a real input. Use `-o <dir>` to keep earlier outputs.
6. Verify the output with the `cbz2kindle` skill's `verify_kfx.py`.
7. If behavior or options changed, update `README.md` and `.agents/skills/cbz2kindle/references/options-and-checks.md`.
8. Update `references/open-items.md`: move fixed items out, add new ones with a reason.

## Decision Points & Branching Logic

- **Build fails at plugin download:** put the KFX Output zip in `plugins/` and rebuild.
- **Self-test fails after a calibre or plugin update:** run `docker run --rm --entrypoint calibre-customize cbz2kindle:calibre -l` and `calibre-debug -r "KFX Output" -- --help` in the failing image. Compare the options with `calibre_job.kfx_output()`. Fix the call, not the test.
- **Changing calibre version:** set `CALIBRE_VERSION`, rebuild, rerun the self-test, rerun one real conversion. Never leave it unpinned.
- **A calibre import fails inside `calibre_job.py`:** the code ran in the wrong Python or the calibre API changed. Check `PYTHONPATH` is stripped in `run_calibre()` and that the script is started by `calibre-debug`, not the venv.
- **Online parser stops matching Amazon:** fetch the page from the `online` service, save the HTML under `scratch/`, adjust the regex in `online.py`, and update the sample page in `online_parser_works()`. Unparseable pages must return `unknown`, never `ok`.
- **A finding needs a product decision** (pinning the plugin, library de-duplication, new defaults): ask the user with a recommendation; do not decide silently.
- **Root-owned files in `books/` or `library/`:** remove them from inside the container. Do not use `sudo` or delete user data.
- **Large input fails (memory or disk):** reduce worker count in `pages.py` (`max_workers`, currently capped at 4) and check `/tmp` space (about 2 GB per 420 MB comic).

## Quality Criteria & Completion Checks

A change is complete only when all of these hold, with the output quoted in the report:
- `docker compose build` ends with `Built` and the log contains no `self-test:` failure line.
- One real conversion ran on the new image and `verify_kfx.py` printed `RESULT: OK`.
- Online changes were exercised live through the `online` service with at least one passing and one failing case (a correct ASIN, a print ISBN or wrong ASIN).
- `README.md` and `options-and-checks.md` describe the new behavior.
- Anything not run (device test, unreachable sites) is named as unverified. A claim made earlier that turned out wrong is corrected in the same report.
