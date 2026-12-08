"""Launch Uvicorn with a bounded, graceful graphical supervisor."""
import os
import fcntl
import signal
import subprocess
import sys
import threading
import time


def server_config():
    import uvicorn
    return uvicorn.Config("browser_control.service:app",host="0.0.0.0",port=8811,
                          access_log=False,workers=1,limit_concurrency=32,backlog=64,
                          timeout_keep_alive=5,timeout_graceful_shutdown=20)


def serve_graphical(fd):
    import uvicorn
    server=uvicorn.Server(server_config())

    def relay():
        try:
            os.read(fd,1)
        finally:
            os.close(fd)
            server.should_exit=True

    threading.Thread(target=relay,daemon=True).start()
    server.run()
    return 0


def shutdown_pipe():
    # Debian xvfb-run reserves fd 3 and closes it before invoking the client.
    # Preserve an independent high-numbered descriptor across that wrapper.
    reader,writer=os.pipe()
    try:
        safe_reader=fcntl.fcntl(reader,fcntl.F_DUPFD_CLOEXEC,10)
    except BaseException:
        os.close(writer)
        raise
    finally:
        os.close(reader)
    return safe_reader,writer


def graphical():
    # Retain xvfb-run's authenticated local display setup and cleanup.
    # The private inherited pipe asks only the service to drain first.
    reader,writer=shutdown_pipe()
    proc=None
    requested=False
    deadline=None

    def request_stop(*_):
        nonlocal requested
        requested=True

    previous={sig:signal.signal(sig,request_stop) for sig in (signal.SIGTERM,signal.SIGINT)}
    try:
        proc=subprocess.Popen(["xvfb-run","-a","-s","-screen 0 1280x900x24 -nolisten tcp",
                               sys.executable,"-m","browser_control.entrypoint","--serve",str(reader)],
                              pass_fds=(reader,),start_new_session=True)
        os.close(reader)
        reader=None
        while proc.poll() is None:
            if requested and deadline is None:
                os.close(writer)
                writer=None
                deadline=time.monotonic()+45
            if deadline is not None and time.monotonic()>=deadline:
                # A forced stop is explicitly unsuccessful.
                return 1
            time.sleep(0.1)
        return proc.returncode
    finally:
        if reader is not None:
            os.close(reader)
        if writer is not None:
            os.close(writer)
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)
        for sig,handler in previous.items():
            signal.signal(sig,handler)


def main():
    mode=os.environ.get("STARS_BROWSER_RENDER_MODE","headless")
    if len(sys.argv)==3 and sys.argv[1]=="--serve" and mode=="graphical":
        return serve_graphical(int(sys.argv[2]))
    if len(sys.argv)!=1:
        raise RuntimeError("Unsupported entrypoint arguments")
    if mode=="graphical":
        return graphical()
    if mode!="headless":
        raise RuntimeError("Unsupported rendering mode")
    import uvicorn
    uvicorn.Server(server_config()).run()
    return 0


if __name__=="__main__":
    raise SystemExit(main())
