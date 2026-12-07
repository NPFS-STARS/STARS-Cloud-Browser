"""Disposable CI diagnostic supervisor; no application or production state changes."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

CGROUP = Path("/sys/fs/cgroup")
FILES = (
    "pids.current", "pids.peak", "pids.max", "pids.events",
    "memory.current", "memory.peak", "memory.max", "memory.events",
    "cpu.stat",
)
def sample():
    out = {}
    for name in FILES:
        try:
            text = (CGROUP / name).read_text()[:2048].strip()
        except OSError:
            continue
        if all(c.isascii() and (c.isalnum() or c in "_ \n\t") for c in text):
            out[name] = text
    for name in ("/dev/shm", "/tmp", "/data/profile"):
        try:
            st = os.statvfs(name)
            out[name + "_free_bytes"] = st.f_bavail * st.f_frsize
        except OSError:
            pass
    return out

def emit(phase, data):
    print("CHROME_DIAG " + json.dumps({"phase": phase, **data}, sort_keys=True), flush=True)

def main():
    mode = sys.argv[1]
    if os.environ.get("STARS_BROWSER_OFFLINE_SMOKE") != "1":
        raise RuntimeError("Disposable diagnostic only")
    if mode == "smoke":
        args = ["xvfb-run", "-a", "-s", "-screen 0 1280x900x24 -nolisten tcp",
                sys.executable, "-m", "browser_control.handoff_smoke"]
        limit = 90
    elif mode == "runtime":
        args = [sys.executable, "-c", sys.argv[2]]
        limit = 250  # existing runtime probe has its own 240-second total bound
    else:
        raise ValueError("Invalid diagnostic mode")
    initial = sample()
    emit("start", {"mode": mode, "resources": initial})
    started = time.monotonic()
    proc = subprocess.Popen(args, start_new_session=True)
    peak_tasks = 0
    last = -5.0
    events = None
    timed_out = False
    try:
        while proc.poll() is None:
            elapsed = time.monotonic() - started
            state = sample()
            peak_tasks = max(peak_tasks, int(state.get("pids.current", "0")))
            now_events = (state.get("pids.events"), state.get("memory.events"))
            if now_events != events or elapsed - last >= 5:
                emit("sample", {"mode": mode, "elapsed_s": round(elapsed, 2),
                                "observed_peak_tasks": peak_tasks, "resources": state})
                last, events = elapsed, now_events
            if elapsed >= limit:
                timed_out = True
                emit("deadline", {"mode": mode, "resources": state})
                break
            time.sleep(0.2)
    finally:
        # Capture counters before terminating the disposable test process group.
        emit("end", {"mode": mode, "elapsed_s": round(time.monotonic()-started, 2),
                     "returncode": proc.poll(), "timed_out": timed_out,
                     "observed_peak_tasks": peak_tasks, "resources": sample()})
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
            except ProcessLookupError:
                pass
    return 124 if timed_out else proc.returncode

if __name__ == "__main__":
    raise SystemExit(main())
