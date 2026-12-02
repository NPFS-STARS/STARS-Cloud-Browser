FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS desktop
RUN apt-get update && apt-get install -y --no-install-recommends chromium firefox-esr ca-certificates fonts-liberation xvfb xauth x11-utils openbox x11vnc socat util-linux dbus-x11 xdotool && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 browser && useradd -u 10001 -g 10001 -d /data/personal -M -s /usr/sbin/nologin browser \
    && install -d -m 0700 -o 10001 -g 10001 /data/personal \
    && install -d -m 0770 -o 10001 -g 10001 /run/stars-personal \
    && touch /run/stars-personal/.volume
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
       rm -rf "$GNUPGHOME" /tmp/google-signing.asc /var/lib/apt/lists/* /var/cache/apt/* ;; \
    *) exit 1 ;; esac
COPY personal/desktop.sh personal/offline-probe.html /opt/stars-personal/
USER 10001:10001
ENV HOME=/data/personal DISPLAY=:99
ENTRYPOINT ["dbus-run-session", "--", "/bin/bash", "/opt/stars-personal/desktop.sh"]

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS gateway
RUN apt-get update && apt-get install -y --no-install-recommends nginx novnc websockify ca-certificates && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 viewer && useradd -u 10002 -g 10001 -d /tmp -M -s /usr/sbin/nologin viewer \
    && /usr/bin/websockify --help | grep -q -- '--unix-target' \
    && test -r /usr/share/novnc/vnc.html
COPY personal/gateway.py personal/nginx.conf.in personal/acceptance.py /opt/stars-personal/
COPY personal/index.html personal/stars-personal.css /usr/share/novnc/
USER 10002:10001
ENTRYPOINT ["python", "/opt/stars-personal/gateway.py"]
