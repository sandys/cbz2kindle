FROM ubuntu:24.04

# unrar (reads every RAR version) and 7zip for the archives, plus what calibre's
# official binary needs. python3-venv is the system Python of the image-handling
# code; calibre brings its own, separate Python.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      curl ca-certificates wget xz-utils python3-venv unrar 7zip libjpeg-turbo-progs \
      libegl1 libopengl0 libglx0 libxkbcommon0 libxkbfile1 libnss3 libxcomposite1 \
      libxdamage1 libxrandr2 libxtst6 libfontconfig1 libxcb-cursor0 libasound2t64 \
 && rm -rf /var/lib/apt/lists/*

# The official calibre (Ubuntu's own package is years behind), pinned
ARG CALIBRE_VERSION=9.21.0
RUN wget -nv -O- https://download.calibre-ebook.com/linux-installer.sh \
 | sh /dev/stdin install_dir=/opt isolated=y version=${CALIBRE_VERSION}

ENV PATH=/opt/calibre:$PATH CALIBRE_CONFIG_DIRECTORY=/opt/calibre-config \
    QT_QPA_PLATFORM=offscreen QTWEBENGINE_DISABLE_SANDBOX=1 \
    XDG_RUNTIME_DIR=/tmp LANG=C.UTF-8

# jhowell's KFX Output plugin, from calibre's plugin index.
# A zip placed in plugins/ is used instead of the download.
COPY plugins/ /tmp/plugins/
RUN zip="$(ls /tmp/plugins/*.zip 2>/dev/null | head -n 1)" \
 && if [ -z "$zip" ]; then zip=/tmp/plugins/272407.zip; \
      curl -fsSL --retry 3 -o "$zip" https://plugins.calibre-ebook.com/272407.zip; fi \
 && calibre-customize -a "$zip" \
 && rm -rf /tmp/plugins

# The image handling has its own Python packages, apart from calibre's
COPY requirements.txt /app/
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /app/requirements.txt

COPY cbz2kindle /app/cbz2kindle
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Converts a tiny comic with the installed calibre and plugin; stops the build if
# the cover, the ASIN or the book type do not come out right
RUN /opt/venv/bin/python -m cbz2kindle --self-test

WORKDIR /books
ENTRYPOINT ["/opt/venv/bin/python", "-m", "cbz2kindle"]
CMD ["--help"]
