# cbz2kindle

Turns a CBZ or CBR comic into a `.kfx` file for a Kindle Colorsoft, with your cover and the book's Kindle ASIN. It runs calibre and the KFX Output plugin inside Docker, so you don't install calibre or click through it.

This guide is for a Windows laptop with WSL2.

**Contents**

1. [Set up once](#1-set-up-once)
2. [Convert a comic](#2-convert-a-comic)
3. [Copy it to the Kindle](#3-copy-it-to-the-kindle)
4. [Convert many comics](#4-convert-many-comics)
5. [Covers and ASINs](#5-covers-and-asins)
6. [All options](#6-all-options)
7. [If something goes wrong](#7-if-something-goes-wrong)
8. [Update or remove](#8-update-or-remove)
9. [How it works](#9-how-it-works)

## 1. Set up once

You need about 5 GB of free disk space and an internet connection. After this part, converting works offline.

### 1.1 Check WSL2

Open **PowerShell** from the Start menu and run:

```powershell
wsl -l -v
```

You should see `Ubuntu` with `2` in the VERSION column.

- **Nothing is installed:** run `wsl --install`, restart Windows, open **Ubuntu** from the Start menu, and choose a user name and password.
- **VERSION is 1:** run `wsl --set-version Ubuntu 2`.

Then bring WSL up to date:

```powershell
wsl --update
```

### 1.2 Install Docker Desktop

Skip this if `docker compose version` already prints a version in your Ubuntu window.

1. Install [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/) and choose **WSL 2** when it asks for a backend. If you once installed Docker inside Ubuntu itself, uninstall that first, because the two can conflict.
2. Start **Docker Desktop** from the Start menu and wait until it says that the engine is running.
3. Go to **Settings > General**. If you see **Use WSL 2 based engine**, it has to be on. If you don't see it, WSL 2 is already the default. Don't pick *Docker VMM*: it can't open folders inside Ubuntu, which this tool needs.
4. Go to **Settings > Resources > WSL Integration**, switch **Ubuntu** on, and select **Apply**.

Close the Ubuntu window, open it again, and check:

```bash
docker compose version
```

From here on, **every command goes into the Ubuntu window**, not PowerShell. Docker Desktop has to be running whenever you use the tool.

### 1.3 Put the tool in your Ubuntu home folder

Your browser saved `cbz2kindle.zip` in the Windows Downloads folder. Ubuntu sees drive `C:` as `/mnt/c`. List the Windows user names:

```bash
ls /mnt/c/Users
```

Put yours in place of `YOURNAME`, then unpack the tool:

```bash
WIN=/mnt/c/Users/YOURNAME
sudo apt update && sudo apt install -y unzip
cp "$WIN/Downloads/cbz2kindle.zip" ~/
cd ~
unzip -o cbz2kindle.zip
cd cbz2kindle
ls
```

You should see `Dockerfile`, `compose.yaml`, `books`, `library` and a few more. If the browser named the download `cbz2kindle (1).zip`, use that name in the `cp` line, inside the quotes.

Keep the tool in your Ubuntu home folder rather than under `/mnt/c`. Docker reads files there much faster.

### 1.4 Build it

```bash
cd ~/cbz2kindle
docker compose build
```

This downloads Ubuntu, calibre and the KFX Output plugin, and makes an image of about 2.5 GB. Expect several minutes, depending on your connection. At the end it converts a tiny test comic, and the build stops if the cover or ASIN doesn't come out right. The last line should be:

```
Image cbz2kindle:calibre Built
```

To run that test again at any time:

```bash
docker compose run --rm cbz2kindle --self-test
```

## 2. Convert a comic

The example is *Holyland* volume 1. Its Kindle ASIN is `B00DMULE78`.

### 2.1 Put the comic and its cover in `books`

Open the folder in Windows Explorer and drag the files in:

```bash
cd ~/cbz2kindle/books
explorer.exe .
```

Or copy them from Downloads (`WIN` is the line from step 1.3, needed again in each new window):

```bash
WIN=/mnt/c/Users/YOURNAME
cp "$WIN/Downloads/holyland-01.cbz" "$WIN/Downloads/holyland-01.jpg" ~/cbz2kindle/books/
```

Give the cover the **same name** as the comic, and the tool finds it by itself:

```
books/holyland-01.cbz     the comic
books/holyland-01.jpg     the cover (.png and .webp work too)
```

The cover image is optional. Without one, page 1 of the comic is the cover.

### 2.2 Run it

```bash
cd ~/cbz2kindle/books
docker compose run --rm cbz2kindle holyland-01.cbz --asin B00DMULE78 --title "ホーリーランド 1" --author "森恒二"
```

After 10 seconds or so you get a summary like this:

```
holyland-01.cbz
  Title    ホーリーランド 1  (sort: ホーリーランド 1)
  Author   森恒二  (sort: 森恒二)
  Cover    1120 x 1600, uploaded, replaces the same page 1
  Ids      amazon:B00DMULE78
  Type     book (EBOK); the Kindle fetches the cover for this ASIN
  Pages    212 pages from 208 images, right to left
  Chapters 11: Cover, act. 1, act. 2, act. 3, ...
  Checked  calibre reads the cover and ids back from the file (KFX Output 2.x)
  Saved    ホーリーランド 1.kfx (94.2 MB)
```

The `.kfx` is in `books`, next to the comic. The original is not changed.

- Put quotes around anything with spaces: `"My Comic (2020).cbz"`.
- **Western comics:** add `--direction ltr`. The default is right to left, for manga.

### 2.3 Or paste the details from Goodreads or Amazon

Instead of typing options, make a text file with the same name as the comic:

```bash
cd ~/cbz2kindle/books
notepad.exe holyland-01.txt
```

Paste the details in, add the title and author, and make sure the ASIN is the Kindle one (`B...`):

```
Title
ホーリーランド 1
Author
森恒二
Series
ホーリーランド #1
Published
June 29, 2001 by Hakusensha
ISBN
9784592137412
ASIN
B00DMULE78
Language
Japanese
```

Save it. Now the command is just:

```bash
docker compose run --rm cbz2kindle holyland-01.cbz
```

You can leave lines out. `Title: ...` on one line works too, and so do Amazon's "Product details".

## 3. Copy it to the Kindle

Ubuntu can't see the Kindle, so Windows does this part.

1. Copy the finished file to your Windows Downloads folder:

   ```bash
   WIN=/mnt/c/Users/YOURNAME
   cp ~/cbz2kindle/books/*.kfx "$WIN/Downloads/"
   ```

2. Connect the Kindle with a USB cable and unlock it.
3. In Windows Explorer, open **This PC > Kindle > Internal Storage > documents**. The Kindle has its own icon there and no drive letter.
4. Drag the `.kfx` from Downloads into `documents`, wait until the copy has finished, and unplug the Kindle.
5. Turn on Wi-Fi on the Kindle. For a book with a Kindle ASIN, it fetches the cover from Amazon.

Don't use Send to Kindle for this file. The ASIN and cover are set up for copying over USB.

If the cover stays blank, see [section 7](#the-cover-stays-blank-on-the-kindle).

## 4. Convert many comics

Give each comic its own `.txt` (section 2.3) and, if you have one, its own cover:

```
books/vol1.cbz   books/vol1.jpg   books/vol1.txt
books/vol2.cbz   books/vol2.jpg   books/vol2.txt
```

Then convert them all:

```bash
cd ~/cbz2kindle/books
docker compose run --rm cbz2kindle *.cbz
```

If one fails, the others still convert, and the last line says how many worked. For CBR files, use `*.cbr`.

### Shortcut: use it from any folder

This adds a `cbz2kindle` command to Ubuntu. Run it once:

```bash
cat >> ~/.bashrc <<'EOF'
cbz2kindle() {
  docker run --rm --network none -v "$PWD":/books -v "$HOME/cbz2kindle/library":/library cbz2kindle:calibre "$@"
}
EOF
source ~/.bashrc
```

Now you can go to any folder with comics, including a Windows one:

```bash
cd /mnt/c/Users/YOURNAME/Downloads
cbz2kindle holyland-01.cbz --asin B00DMULE78 --title "ホーリーランド 1" --author "森恒二"
```

The `.kfx` then appears in that folder, so there is nothing to copy back to Windows. It can only see files in the folder that you are in and in the folders below it.

## 5. Covers and ASINs

### Finding the right ASIN

Use the ASIN of the **Kindle edition**. Open the book on Amazon, select the **Kindle** format, and scroll to **Product details**. It has 10 characters and starts with `B`. You can also paste the whole link, in quotes:

```bash
docker compose run --rm cbz2kindle holyland-01.cbz --asin "https://www.amazon.co.jp/dp/B00DMULE78"
```

A number such as `4592137418` is the ISBN of the paperback. Goodreads shows it as the "ASIN" of print editions, but the KFX Output plugin ignores it. The tool spots this, prints a `WARNING` line, and makes a personal document instead of a book. If the number is the ISBN-10 of the book's own ISBN-13, the warning says so.

**The tool can't check a `B...` ASIN while it converts.** Conversion runs without internet. A wrong ASIN gives a Kindle book with another book's cover, so check it online first (next section). Without `--online`, every conversion with a Kindle ASIN ends with a `Verify` line that says so. Use `--type book` to make the tool stop with an error instead of falling back to a personal document when the code isn't a Kindle ASIN.

### Check the ASIN, ISBN and cover online

The `online` service is the same tool with internet access. Add `--online` to a normal conversion, or `--check-only` to check without converting:

```bash
docker compose run --rm online holyland-01.cbz --asin B00DMULE78 --check-only
```

It reads the Amazon product page of the ASIN and Open Library's record of the ISBN, then prints one line per check:

| Check | What it tells you |
|---|---|
| Kindle | The ASIN exists in the store and is a Kindle edition, not a paperback. A missing or print-only ASIN is a `FAIL` |
| Title, Author, Publisher, Date | They match the listing. A different volume number, such as Vol. 2 against Vol. 1, is a `WARN` |
| Pages | The number of images is close to the page count of the listing |
| Cover | Your cover looks like the one Amazon shows. The Kindle shows Amazon's cover for a book, so a mismatch usually means a wrong ASIN |
| Edition | The print edition of your ISBN lists this ASIN as its Kindle edition. If you gave a print code instead, it tells you the Kindle ASIN to use |
| ISBN | The check digit is right, and Open Library knows a book with that title and author |

`OK` is fine, `WARN` is a mismatch to look at, `FAIL` stops the conversion, and `?` means the site didn't answer or asked for a captcha, so nothing was checked. `--strict` also stops on `WARN`, and when nothing could be checked. `--store amazon.co.uk` checks another Amazon store. The tool never picks an ASIN for you. It only suggests one, and you confirm it.

The conversion itself still runs in the `cbz2kindle` service, which has no internet access.

### What the ASIN changes

| You pass | The file becomes | Cover on the Kindle |
|---|---|---|
| A Kindle ASIN (`B...`) | a book (EBOK) | fetched from Amazon by ASIN, over Wi-Fi |
| An ISBN, or nothing | a personal document (PDOC) | your uploaded one, inside the file |

### What happens to page 1

KFX Output writes the cover over page 1 of the comic. If page 1 already shows the same cover, yours replaces it. If not, yours is added in front, so no page is lost.

## 6. All options

Add these after the file name.

| Option | What it does |
|---|---|
| `--asin B...` | Kindle ASIN, or an Amazon link |
| `--cover image.jpg` | Cover, if its name differs from the comic's |
| `--title`, `--author` | Repeat `--author` for several people |
| `--series`, `--number` | For example `--series "Fire Force" --number 10` |
| `--publisher`, `--date`, `--language` | Date as `2001-06-29`, language as `ja` or `Japanese` |
| `--tags`, `--comments` | Tags separated by commas; comments are the description |
| `--isbn`, `--goodreads` | More entries for calibre's Ids field |
| `--details file.txt` | Details file, if its name differs from the comic's |
| `--type document` | Personal document, even with a Kindle ASIN |
| `--direction ltr` | Left to right. Default: right to left, unless `ComicInfo.xml` says otherwise or the language (from `ComicInfo.xml` or the `.txt` file) is not Japanese, Chinese or Korean |
| `--spreads split` | Default. Cuts two-page spreads in half, in reading order. The halves overlap a little so that speech bubbles on the fold stay whole |
| `--spreads both` | Whole spread sideways, then the two halves |
| `--spreads rotate` or `keep` | Whole spread sideways only, or left as it is |
| `--gamma 1.4` | Brightens pages that look too dark on the Kindle |
| `--online`, `--strict`, `--check-only`, `--store` | Check the ASIN, ISBN and cover on the internet. See section 5 |
| `--no-toc` | No chapter list |
| `--skip-bad` | Converts what is readable from a damaged file |
| `-o done` | Saves into the folder `books/done` |

Options win over the `.txt` file, which wins over the comic's `ComicInfo.xml`. For the built-in list, run `docker compose run --rm cbz2kindle --help`.

**Files it reads:** CBZ, CBR, CB7, CBT, ZIP, RAR, 7Z, TAR, or a folder of images. Pages can be JPEG, PNG, WebP, AVIF, JPEG XL, GIF, TIFF or BMP. Chapters come from the folders inside the comic.

## 7. If something goes wrong

### Docker

**`docker: command not found`, or "could not be found in this WSL 2 distro"**
Start Docker Desktop and switch Ubuntu on under **Settings > Resources > WSL Integration**. Then close the Ubuntu window and open it again.

**`Cannot connect to the Docker daemon`**
Docker Desktop isn't running. Start it from the Start menu and wait a moment.

**`permission denied` for the Docker socket**
Run `wsl --shutdown` in PowerShell, restart Docker Desktop, and open Ubuntu again. If you installed Docker inside Ubuntu instead of Docker Desktop, run `sudo usermod -aG docker $USER` first.

**`Mount denied`**
Docker Desktop is using the Docker VMM engine. Change it to WSL 2 under **Settings > General**.

**`no configuration file provided: not found`**
You are in the wrong folder. Run `cd ~/cbz2kindle/books` first.

### Building

**It stops at `plugins.calibre-ebook.com`**
The plugin download failed. Try again. If it keeps failing, download the KFX Output zip from its [MobileRead thread](https://www.mobileread.com/forums/showthread.php?t=272407), put it in `~/cbz2kindle/plugins`, and build again. The tool then uses that file.

**It stops at `--self-test`**
Everything downloaded, but calibre and the plugin didn't produce a correct file, probably because a new plugin version changed something. The lines above the error say what was wrong.

### Converting

**`FAILED no such file`**
The file has to be in `books`. Check the spelling with `ls`, including capitals, and put quotes around names with spaces.

**"is the ISBN of the print edition"**
You passed the paperback's number. See [Finding the right ASIN](#finding-the-right-asin).

**"the archive is damaged" or "pages are unreadable"**
The download is probably incomplete. Get the file again, or add `--skip-bad` to convert the rest.

**"calibre stopped unexpectedly"**
Usually not enough memory. A 90 MB comic needs about 1 GB, and larger ones need more. WSL gets half of your RAM by default. To give it more, run this in PowerShell:

```powershell
notepad $env:USERPROFILE\.wslconfig
```

Add these lines (8 GB suits a laptop with 12 GB or more) and save. Then run `wsl --shutdown` in PowerShell and restart Docker Desktop.

```
[wsl2]
memory=8GB
```

**Files ending in `:Zone.Identifier` appear in `books`**
Windows adds these to downloads. They are harmless. To delete them, run `rm ~/cbz2kindle/books/*:Zone.Identifier`.

### On the Kindle

#### The cover stays blank on the Kindle

1. Check that Wi-Fi is on, and give it a few minutes.
2. Check that the ASIN is the Kindle edition's. The cover may also be missing if the book isn't sold in your account's Kindle store.
3. Delete the book from the Kindle, then convert it again as a personal document, which uses the cover inside the file:

   ```bash
   docker compose run --rm cbz2kindle holyland-01.cbz --type document
   ```

   This reads the title and author from `holyland-01.txt`. If you don't have that file, add `--title` and `--author` again.

**Windows doesn't show the Kindle**
Unlock the Kindle and try another cable, because some only charge. Close calibre if it is open on Windows, since it can hold on to the Kindle.

**Pages are too dark**
Convert again with `--gamma 1.4`.

## 8. Update or remove

**A newer `cbz2kindle.zip`:** unpack it over the old one and rebuild. Your comics and library stay.

```bash
WIN=/mnt/c/Users/YOURNAME
cp "$WIN/Downloads/cbz2kindle.zip" ~/
cd ~ && unzip -o cbz2kindle.zip
cd cbz2kindle && docker compose build
```

**A newer KFX Output plugin:** rebuild from scratch.

```bash
cd ~/cbz2kindle && docker compose build --no-cache
```

**Free up space:** the `library` folder keeps a copy of every comic and its KFX. The converted files in `books` don't depend on it, so you can empty it:

```bash
rm -rf ~/cbz2kindle/library/* ~/cbz2kindle/library/.calnotes
```

**Remove everything:** move any `.kfx` files you want to keep out of `books` first, because this deletes the whole folder.

```bash
docker image rm cbz2kindle:calibre
rm -rf ~/cbz2kindle ~/cbz2kindle.zip
```

## 9. How it works

The tool does in calibre what you would do by hand:

1. **Edit metadata:** creates the book in a calibre library, uploads the cover, and sets the title, author, series and Ids (`isbn:..., amazon:B..., goodreads:...`).
2. **Convert:** runs KFX Output with your ASIN, as a book (EBOK) and not a personal document (PDOC).
3. **Embed metadata:** the plugin writes the cover and details into the KFX.
4. **Check:** calibre reads the file back. If the cover, ASIN, type or title is wrong, you get an error instead of a file.

calibre can't make a fixed-page KFX from a CBZ on its own. KFX Output needs a KPF file, normally made by hand in Amazon's Kindle Create, so `cbz2kindle/_vendor/kpf_generator.py` makes it here.

**To look at the library in calibre on Windows,** copy it to a Windows folder first, because calibre's database isn't reliable over the link between Windows and WSL:

```bash
WIN=/mnt/c/Users/YOURNAME
cp -r ~/cbz2kindle/library "$WIN/Documents/cbz2kindle-library"
```

Then select **Library > Switch/create library** in calibre and choose that folder.

### Limits

- Amazon doesn't document KFX, and a Kindle update could change how copied files behave.
- People report that Goodreads ratings and progress no longer work for books copied over USB, even with a correct ASIN.

### Credits

[calibre](https://calibre-ebook.com) by Kovid Goyal, the KFX Output plugin by jhowell, and the KPF generator from [kindle-comic-workaround-5.19.x](https://github.com/HankunYu/kindle-comic-workaround-5.19.x) by HankunYu (MIT, see `cbz2kindle/_vendor/NOTICE.md`).
