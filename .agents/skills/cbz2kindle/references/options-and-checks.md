# Options and online checks

Run through `docker compose run --rm cbz2kindle <FILE...> [options]` (offline) or `... online ...` (network).
Options win over the `.txt` details file, which wins over `ComicInfo.xml`, which wins over the file name.

## Options

| Option | Effect |
|---|---|
| `--asin B...` / Amazon link | Kindle ASIN. A print ISBN is accepted but yields a PDOC with a warning |
| `--cover IMG` | Cover to upload. Default: `<name>.jpg/.png/.webp` beside the comic, else page 1 |
| `--title`, `--author` (repeatable), `--series`, `--number`, `--publisher`, `--date YYYY-MM-DD`, `--language`, `--tags a,b`, `--comments`, `--isbn`, `--goodreads` | Metadata |
| `--details TXT` | Details file if not `<name>.txt` |
| `--type auto\|book\|document` | `book` errors unless the code is a Kindle ASIN. `document` forces PDOC |
| `--direction rtl\|ltr` | Default rtl, ltr when ComicInfo or the language is not ja/zh/ko |
| `--spreads split\|rotate\|both\|keep` | Two-page spread handling (default split, overlapping halves) |
| `--gamma 0.2-5` | Brighten dark pages (e.g. 1.4) |
| `--no-toc` | No chapter list. Chapters come from folders inside the archive or ComicInfo bookmarks |
| `--skip-bad` | Convert readable pages of a damaged archive |
| `-o DIR` | Output folder (default next to the input) |
| `--online` | Run online checks, stop on `FAIL` |
| `--strict` | With online checks: also stop on `WARN` or when nothing could be checked |
| `--check-only` | Online checks only, no conversion |
| `--store DOMAIN` | Amazon store to check (default `amazon.com`) |
| `--self-test` | Convert a tiny comic (the build runs it) |

Several FILE arguments: `--asin --title --details --cover --isbn --goodreads --number --comments` are refused; put per-book details in each `.txt`.

## Online checks (needs the `online` service)

| Line | Meaning |
|---|---|
| Kindle | Product page exists and is a Kindle edition. Missing or print-only is `FAIL` |
| Collects | What the listing says it contains (e.g. issue range) |
| Title / Author / Publisher / Date | Compared with the listing. A different volume number is `WARN` |
| Pages | Image count within 25% (min 10) of the listing's print length |
| Cover | Your cover looks like Amazon's (same picture test). Amazon's cover is what the Kindle shows for an EBOK |
| Edition | The print edition of your ISBN lists this ASIN in its Kindle format switch. Given only a print code, it names the Kindle ASIN |
| ISBN | Check digit valid and Open Library knows a matching title and author |

Status: `OK`, `WARN` mismatch, `FAIL` stops conversion, `?` unknown (blocked or offline; never a pass).
Sources: Amazon product page and cover image, Open Library API. Markup changes on Amazon can break the parser; the build self-test only covers a saved sample.

## Facts worth remembering

- Goodreads shows the print ISBN-10 as "ASIN" for paperbacks. It is not a Kindle ASIN.
- KFX Output overwrites page 1 with the library cover; the tool replaces or prepends so no story page is lost.
- Typical timings: 420 MB CBR, 283 images, 300 pages, about 65 s, 473 MB KFX, about 2 GB temporary disk.
