#!/bin/bash
set -Eeuo pipefail
umask 0077
export XAUTHORITY=/tmp/stars-xauthority XDG_RUNTIME_DIR=/tmp/stars-runtime
mkdir -m 0700 "$XDG_RUNTIME_DIR"
# The lock is on the shared socket volume, not the browser profile. Never remove a live endpoint.
exec 9>/run/stars-personal/desktop.lock
flock -n 9 || { echo "Personal desktop already owns the socket"; exit 1; }
rm -f /run/stars-personal/rfb.sock
pids=()
cleanup() {
    trap - EXIT TERM INT
    if (("${#pids[@]}")); then kill "${pids[@]}" 2>/dev/null || true; wait "${pids[@]}" 2>/dev/null || true; fi
    rm -f /run/stars-personal/rfb.sock
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
touch "$XAUTHORITY"
xauth -f "$XAUTHORITY" add "$DISPLAY" MIT-MAGIC-COOKIE-1 "$(python -c 'import secrets; print(secrets.token_hex(16))')"
Xvfb "$DISPLAY" -screen 0 1280x800x24 -nolisten tcp -auth "$XAUTHORITY" &
pids+=("$!")
for i in {1..50}; do
    if xdpyinfo >/dev/null 2>&1; then break; fi
    sleep .2
done
xdpyinfo >/dev/null
openbox --sm-disable & pids+=("$!")
# RFB is loopback-only inside the desktop container. No clipboard/file-transfer or remote-control channel.
x11vnc -norc -display "$DISPLAY" -auth "$XAUTHORITY" -localhost -no6 -listen 127.0.0.1 -rfbport 5900 -nopw -forever -nevershared -dontdisconnect -input KMB -noclipboard -nosetclipboard -noremote -novncconnect & pids+=("$!")
# Only the dedicated gateway can read this socket volume; it never mounts the browser profile.
socat UNIX-LISTEN:/run/stars-personal/rfb.sock,fork,mode=0660 TCP4:127.0.0.1:5900 & pids+=("$!")
start_url=about:blank
if [[ "${STARS_PERSONAL_OFFLINE_PROBE:-0}" == 1 ]]; then
    start_url=file:///opt/stars-personal/offline-probe.html
fi
case "${STARS_PERSONAL_ENGINE:-chromium}" in
    chromium)
        mkdir -p /data/personal/chromium
        chromium --user-data-dir=/data/personal/chromium --start-maximized "$start_url" &
        ;;
    chrome)
        command -v google-chrome-stable >/dev/null
        mkdir -p /data/personal/chrome
        google-chrome-stable --user-data-dir=/data/personal/chrome --start-maximized "$start_url" &
        ;;
    firefox)
        mkdir -p /data/personal/firefox
        firefox-esr --no-remote --profile /data/personal/firefox "$start_url" &
        ;;
    *) echo "Unsupported personal browser engine" >&2; exit 1 ;;
esac
pids+=("$!")
# Any component exit closes the whole service. Never leave a stale viewer running.
wait -n "${pids[@]}" || true
exit 1
