---
name: cbz2kindle
description: Convert a CBZ/CBR/CB7/ZIP/RAR comic into a .kfx file for a Kindle Colorsoft with the dockerized cbz2kindle tool (calibre + KFX Output plugin), and verify its Kindle ASIN, ISBN, cover and metadata against Amazon and Open Library. Use when asked to convert a comic or manga to Kindle/KFX, set or check an ASIN, fix a missing Kindle cover, or run docker compose in this repo.
---

# cbz2kindle: convert a comic to a verified KFX

## Context & Purpose

Trigger on: converting a comic archive to Kindle format, a Kindle ASIN or ISBN question, a blank cover on a sideloaded Kindle book, or any `docker compose run ... cbz2kindle` request.

Model of the tool:
- Page images become a KPF (vendored generator). calibre plus jhowell's KFX Output plugin turn the KPF into KFX. Everything runs in the image `cbz2kindle:calibre`.
- A Kindle ASIN (`B` + 9 chars) makes an EBOK book. The Kindle then fetches the cover from Amazon by ASIN. No ASIN, or an ISBN, makes a PDOC personal document that shows the cover embedded in the file.
- The `cbz2kindle` compose service has no network. The `online` service is the same image with network, for checks.

Never state that a cover shows on a Colorsoft. Only a test on the device proves it.

## Step-by-Step Workflow

1. Read `README.md` for the user-facing flow and `references/options-and-checks.md` for every flag.
2. Run `docker image ls cbz2kindle:calibre`. If it is missing or code changed, run `docker compose build` (several minutes; run it in the background with output to a log file).
3. Copy the comic into `books/`. The container sees only `books/` (as `/books`) and `library/`.
4. Collect the details. Ask the user only for what blocks: the Kindle edition ASIN, and the title or authors when the archive has none. Treat every user-supplied ASIN, ISBN, author or publisher as a claim to verify, not a fact.
5. Write `books/<name>.txt` next to the comic (`Title`, `Author`, `Series`, `Publisher`, `ISBN`, `ASIN`, `Language`, `Comments`, one label per line, value on the next line). Repeat `Author` for several authors. Do not invent values; list what you added and ask the user to confirm.
6. Check the ASIN online before converting:
   `docker compose run --rm online <file> --asin B... --check-only`
7. Convert:
   `docker compose run --rm cbz2kindle <file> --asin B... [-o DIR]`
   Use `--online --strict` through the `online` service to check and convert in one run.
   Add `--direction ltr` for a Western comic only if the language is missing from the details.
8. Read the printed summary. Confirm Type (EBOK or PDOC), Pages, direction, Cover source and Ids.
9. Verify the output file independently of the tool:
   `docker run --rm --network none -v "$PWD/.agents/skills/cbz2kindle/scripts":/s -v "$PWD/books":/b --entrypoint calibre-debug cbz2kindle:calibre /s/verify_kfx.py -- "/b/<out>.kfx" --kind EBOK --asin B...`
   Use `--kind PDOC` and no `--asin` for a personal document. The script exits 1 on a missing cover or any mismatch.
10. Copy to a Windows folder (`/mnt/c/Users/<name>/Downloads/`) only when asked. Tell the user which files you placed.

## Decision Points & Branching Logic

- **ASIN does not start with `B`, or is an ISBN-10/13:** it is a print code. The tool warns and makes a PDOC. Run `--check-only` through `online`; it prints the Kindle edition's ASIN when Amazon lists one. Show it to the user and ask. Never adopt it silently.
- **`FAIL` in the online checks:** stop. The ASIN does not exist in the store or is not a Kindle edition. Report the line and ask for a corrected ASIN.
- **`WARN` on title, author, pages or cover:** treat as a probable wrong book. Report all WARN lines and ask before converting. `--strict` enforces this.
- **`?` (unknown):** Amazon blocked the request or there is no network. This is not a pass. Say it was unchecked and give the Amazon link `https://www.amazon.com/dp/<ASIN>` for a manual check.
- **Build fails at `--self-test`:** a plugin or calibre change broke the interface. Read the lines above the error, then follow the `cbz2kindle-dev` skill.
- **"calibre stopped unexpectedly":** memory. Large files need more RAM (a 420 MB CBR peaked fine on 15 GB). Retry after freeing memory.
- **Archive damaged or unreadable pages:** retry with `--skip-bad` only if the user accepts missing pages. Say so in the report.
- **Cover blank on the Kindle:** check Wi-Fi, check the ASIN is the Kindle edition's, then rebuild as `--type document` (embedded cover).
- **Wrong reading direction:** pass `--direction ltr` or `rtl` and rerun. Default is rtl unless ComicInfo.xml or a non-ja/zh/ko language says otherwise.
- **Output folder root-owned or leftover files:** remove them from inside the container (`docker run --rm --entrypoint sh -v "$PWD/books":/b cbz2kindle:calibre -c "rm -rf /b/<dir>"`). Delete only files this task generated.

## Quality Criteria & Completion Checks

Report a conversion as done only with this evidence:
- The tool printed `Checked ... calibre reads the cover and ids back` and `Saved <file>`.
- `verify_kfx.py` output shows the expected kind (EBOK with the ASIN, or PDOC), title, every author and a cover.
- For an EBOK, the online checks showed Kindle, Title, Author, Edition and Cover as OK, or each non-OK line was reported to the user.
- The report states what is unverified: the cover on a real device, any `?` check, and any value you supplied yourself.
- The report lists every file created and where.
