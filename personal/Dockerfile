FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS desktop
RUN apt-get update && apt-get install -y --no-install-recommends chromium firefox-esr ca-certificates fonts-liberation xvfb xauth x11-utils openbox x11vnc socat util-linux dbus-x11 xdotool && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 browser && useradd -u 10001 -g 10001 -d /data/personal -M -s /usr/sbin/nologin browser \
    && install -d -m 0700 -o 10001 -g 10001 /data/personal \
    && install -d -m 0770 -o 10001 -g 10001 /run/stars-personal \
    && touch /run/stars-personal/.volume
COPY personal/desktop.sh personal/offline-probe.html /opt/stars-personal/
USER 10001:10001
ENV HOME=/data/personal DISPLAY=:99
ENTRYPOINT ["dbus-run-session", "--", "/bin/bash", "/opt/stars-personal/desktop.sh"]

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS gateway
RUN apt-get update && apt-get install -y --no-install-recommends nginx novnc websockify ca-certificates && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 viewer && useradd -u 10002 -g 10001 -d /tmp -M -s /usr/sbin/nologin viewer \
    && /usr/bin/websockify --help | grep -q -- '--unix-target' \
    && test -r /usr/share/novnc/vnc.html
COPY personal/gateway.py personal/nginx.conf.in /opt/stars-personal/
USER 10002:10001
ENTRYPOINT ["python", "/opt/stars-personal/gateway.py"]
