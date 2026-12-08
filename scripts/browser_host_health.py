#!/usr/bin/env python3
"""Read-only, fixed-scope host health evidence. Never reads credentials."""
import json
import subprocess
import urllib.request
import urllib.error


def tunnel_status():
    try:
        result = subprocess.run(
            ["systemctl", "show", "stars-cloud-browser-tunnel.service",
             "-p", "ActiveState", "-p", "SubState", "-p", "NRestarts"],
            capture_output=True, text=True, timeout=5, check=True)
        fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        active = fields.get("ActiveState")
        substate = fields.get("SubState")
        restarts = fields.get("NRestarts", "")
        return {"state": active if active in ("active","inactive","activating","failed","deactivating") else "unknown",
                "running": active=="active" and substate=="running",
                "restarts": int(restarts) if restarts.isdecimal() else None}
    except (OSError,subprocess.SubprocessError,ValueError):
        return {"state":"unavailable","running":None,"restarts":None}


def browser_status():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:8811/healthz",timeout=3) as r:
            if r.status != 200:
                return {"ready":False}
            data=json.loads(r.read(1024))
        return {"ready":data.get("service")=="stars-cloud-browser" and data.get("ready") is True}
    except (OSError,ValueError):
        return {"ready":False}


def main():
    print(json.dumps({"browser":browser_status(),"tunnel":tunnel_status(),
        "external_mcp":"not_verified_by_host_probe"},sort_keys=True))


if __name__=="__main__":
    main()
