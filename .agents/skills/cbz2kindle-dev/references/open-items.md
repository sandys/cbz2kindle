# Open items (read before choosing work)

Source: sub-agent review `scratch/review1.md` and later runs. Items below are NOT fixed.

## Needs a user decision
- **Plugin pinning (F-2.2):** the KFX Output zip is downloaded from a mutable URL with no checksum. Recommended: commit the zip to `plugins/` (already supported).
- **Library collisions (F-1.9):** `calibre_job.find_existing` matches by amazon id or title plus authors, so two volumes with the same title and authors overwrite each other in `/library`. Output `.kfx` is unaffected. Recommended: also match on ISBN.

## Waiting, with reason
- F-1.6 container assumes root (`give_back` chowns). Documented behavior.
- F-1.10, F-1.12 library holds the source and the KFX (about 2x size); `give_back(LIBRARY)` walks the whole tree each run. Minor.
- F-1.11 no timeout on the calibre subprocess. A 420 MB comic took about 65 s. Add one if hangs appear.
- F-3.2 temp files (about 2 GB per 420 MB book) live in the container `/tmp`. Revisit on a small WSL disk.
- F-3.3, F-3.4, F-3.10, F-3.11 performance and memory (duplicate JPEG copy, KFX read twice, double resize, full decode of passthrough JPEGs). No measured problem.
- F-3.5 any non-zero `unrar` exit is treated as damage; harmless warnings may fail a good archive.
- F-3.7 no zip-bomb cap. F-3.14 no size cap on ComicInfo.xml.
- F-4.4 to F-4.11 metadata edge cases: unicode digits in ComicInfo, "Last, First" authors split on commas, default `xmlns` hides fields, cover.jpg reordering shifts bookmark indexes by one, a year read as a series number (`Secret Wars (2015)`), multi-paragraph descriptions truncated to one paragraph, years below 1000.

## Known limits
- No test on a real Kindle Colorsoft. Cover display from the ASIN is reported by users, not verified here.
- Online checks scrape Amazon HTML. A layout change or a captcha yields `?`. The build self-test uses a saved sample, not live Amazon.
- Open Library lacks some books (ISBN check returns `?`). One Amazon store is checked per run.
- `7z` is `/usr/bin/7z` and Pillow 13.0.0 installs on Python 3.12 (both confirmed; earlier concerns closed).

## Fixed in this line of work
Repeated `Author` lines (now accumulate); direction default for non-ja/zh/ko; non-numeric ComicInfo number (dropped); per-file crash isolation; calibre traceback in `answer.json`; `PYTHONPATH` kept out of calibre; image workers capped at 4; `--book` probe removed; official calibre 9.21.0; print-ISBN warning; online checks; `-o` folder ownership.
