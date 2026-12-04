"""Launch the existing service, optionally inside a local Xvfb display."""
import os

def main():
    cmd = ["python", "-m", "uvicorn", "browser_control.service:app", "--host", "0.0.0.0", "--port", "8811", "--no-access-log", "--workers", "1"]
    mode = os.environ.get("STARS_BROWSER_RENDER_MODE", "headless")
    if mode == "graphical":
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x900x24 -nolisten tcp", *cmd]
    elif mode != "headless":
        raise RuntimeError("Unsupported rendering mode")
    os.execvp(cmd[0], cmd)

if __name__ == "__main__":
    main()
