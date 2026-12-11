# Small glibc Linux base. Alpine/musl is not supported by Chromium/Playwright.
# Trixie evaluation only; digest resolved and verified against official registry.
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    STARS_BROWSER_PROFILE=/data/profile \
    STARS_BROWSER_EXECUTABLE=/usr/bin/chromium \
    STARS_BROWSER_CHROMIUM_SANDBOX=1 \
    HOME=/home/browser \
    XDG_CACHE_HOME=/home/browser/.cache \
    XDG_CONFIG_HOME=/data/profile/.config

# Install ONLY distro Chromium and required CA/fonts; Debian supplies native libs.
# Xvfb is a local-only optional graphical display. No VNC or public debugging port.
COPY security/debian-security-floors.txt scripts/check_debian_security_floors.py /tmp/stars-build/
# Update installed base packages, and prefer Debian's non-systemd session bus.
RUN apt-get update \
    && apt-get upgrade -y --no-remove --no-install-recommends \
    && apt-get install -y --no-remove --no-install-recommends \
       chromium ca-certificates fonts-liberation xvfb xauth dbus-x11 \
       libzstd1 libpam-modules libpam-modules-bin libpam-runtime libpam0g zlib1g libjpeg62-turbo \
       libssl3t64 openssl openssl-provider-legacy login.defs passwd \
    && dpkg-query -W > /tmp/stars-build/debian-inventory.txt \
    && python /tmp/stars-build/check_debian_security_floors.py \
       --floor /tmp/stars-build/debian-security-floors.txt \
       --inventory /tmp/stars-build/debian-inventory.txt \
    # Exclude only disposable build-transaction records and regenerable linker cache.
    # CI build logs and exact installed package inventories remain qualification evidence.
    && rm -f /var/log/apt/history.log /var/log/apt/term.log /var/log/dpkg.log /var/log/alternatives.log /var/cache/ldconfig/aux-cache \
    # Generic images must not contain installation-generated machine identities.
    # Fontconfig cache files encode build-time state; fonts remain installed and
    # can be discovered at runtime using the existing writable per-user cache.
    && rm -f /var/lib/dbus/machine-id /var/cache/fontconfig/*.cache-* \
    && : > /etc/machine-id \
    && rm -rf /tmp/stars-build /var/lib/apt/lists/* /var/cache/apt/* \
    && groupadd -g 10001 browser \
    && useradd -u 10001 -g browser -d /home/browser -M -s /usr/sbin/nologin browser \
    && install -d -m 0700 -o browser -g browser /home/browser /home/browser/.cache /data /data/profile /data/passkeys

ARG STARS_INSTALL_CHROME=0
# Local build only: Google Chrome is not redistributed by this project.
RUN case "$STARS_INSTALL_CHROME" in \
    0) ;; \
    1) set -eu; test "$(dpkg --print-architecture)" = amd64; \
       apt-get update; apt-get install -y --no-install-recommends curl gnupg; \
       export GNUPGHOME="$(mktemp -d)"; chmod 0700 "$GNUPGHOME"; \
       curl --fail --silent --show-error --proto '=https' https://dl.google.com/linux/linux_signing_key.pub -o /tmp/google-signing.asc; \
       gpg --batch --import /tmp/google-signing.asc; \
       gpg --batch --export EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796 > /usr/share/keyrings/stars-google-chrome.gpg; \
       test -s /usr/share/keyrings/stars-google-chrome.gpg; \
       printf '%s\n' 'deb [arch=amd64 signed-by=/usr/share/keyrings/stars-google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main' > /etc/apt/sources.list.d/stars-google-chrome.list; \
       apt-get update; apt-get install -y --no-install-recommends google-chrome-stable; \
       rm -f /var/lib/dbus/machine-id /var/cache/fontconfig/*.cache-*; \
       : > /etc/machine-id; \
       rm -rf "$GNUPGHOME" /tmp/google-signing.asc /var/lib/apt/lists/* /var/cache/apt/* ;; \
    *) exit 1 ;; esac

WORKDIR /app
COPY requirements.txt requirements.lock requirements.wheels-linux-amd64-cp312.lock /app/
# Fail closed: a reviewed, locally staged wheel is mandatory; never substitute the upstream binary.
COPY wheelhouse/pillow-13.0.0-cp312-cp312-linux_x86_64.whl /tmp/stars-wheelhouse/
COPY scripts/check_pillow_runtime.py /tmp/stars-wheelhouse/
RUN test "$(dpkg --print-architecture)" = amd64 \
    && python -c 'import sys; assert sys.version_info[:2] == (3, 12)' \
    # Resolve the reviewed local wheel separately: pip otherwise prefers a manylinux candidate. \
    && grep '^Pillow==' /app/requirements.wheels-linux-amd64-cp312.lock > /tmp/stars-wheelhouse/pillow.lock \
    && test "$(wc -l < /tmp/stars-wheelhouse/pillow.lock)" = 1 \
    && python -m pip install --no-index --no-deps --no-cache-dir --require-hashes --only-binary=:all: --no-compile \
       --find-links /tmp/stars-wheelhouse -r /tmp/stars-wheelhouse/pillow.lock \
    && python -m pip install --no-cache-dir --require-hashes --only-binary=:all: --no-compile \
       -r /app/requirements.wheels-linux-amd64-cp312.lock \
    && python -m pip check \
    && python /tmp/stars-wheelhouse/check_pillow_runtime.py \
    && rm -rf /tmp/stars-wheelhouse
COPY --chown=browser:browser browser_control /app/browser_control

USER 10001:10001
EXPOSE 8811
CMD ["python", "-m", "browser_control.entrypoint"]
