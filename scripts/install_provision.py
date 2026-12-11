#!/usr/bin/env python3
"""Install missing Ubuntu host packages after explicit review; no browser operation."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import install_host as host

ROOT = Path("/opt/stars-cloud-browser")
BASE = ["apt-get", "--no-install-recommends", "--no-remove"]
PKG = re.compile(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9-]+)?")


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def simulation_changes(output):
    changes = {}
    for line in output.splitlines():
        if line.startswith(("Remv ", "Purg ")):
            raise ValueError("Package removal proposed")
        if line.startswith("Inst "):
            # Existing-version brackets identify upgrades: defer to a separate OS review.
            m = re.fullmatch(r"Inst (\S+) \((\S+)(?: [^)]*)?\)(?: .*)?", line)
            need(m is not None, "Upgrade or unrecognized APT change proposed")
            name, version = m.groups()
            need(PKG.fullmatch(name) and host.VERSION.fullmatch(version) and name not in changes,
                 "Invalid package change")
            changes[name] = version
    return changes


def plan(query=host.query, inventory=host.inventory):
    present, missing, unavailable, attention = inventory()
    need(not unavailable and not attention, "Incomplete package state or missing metadata")
    if not missing:
        return None
    need(all(name in host.PACKAGES and host.VERSION.fullmatch(v) for name,v in missing.items()),
         "Invalid missing package candidates")
    direct = [k+"="+missing[k] for k in sorted(missing)]
    first = query(BASE+["--simulate","install"]+direct)
    need(first.returncode == 0, "APT simulation failed")
    changes = simulation_changes(first.stdout)
    # Resolve every proposed new dependency to its exact simulated version.
    for name,version in missing.items():
        need(changes.get(name)==version or changes.get(name+":amd64")==version,
             "Simulation does not contain all missing prerequisites")
    pinned = [k+"="+changes[k] for k in sorted(changes)]
    second = query(BASE+["--simulate","install"]+pinned)
    need(second.returncode==0 and simulation_changes(second.stdout)==changes,
         "Pinned dependency closure differs")
    record = {"installed":present, "missing":missing, "changes":changes, "argv":BASE+["--assume-yes","install"]+pinned}
    raw = json.dumps(record,sort_keys=True,separators=(",",":")).encode()
    return record,hashlib.sha256(raw).hexdigest()


def verify_closure(changes, query=host.query):
    for name, expected in changes.items():
        p=query(["dpkg-query","-W","-f="+chr(36)+"{Status}\t"+chr(36)+"{Version}",name])
        need(p.returncode==0 and host.installed_version(p.stdout)==expected,
             "Installed dependency version differs")


def apply(reviewed, replan=plan, run=subprocess.run, inventory=host.inventory, verify=verify_closure):
    need(replan()==reviewed, "Package inventory or simulation changed; review again")
    record,digest=reviewed
    result=run(record["argv"],env=host.ENV,check=False)
    need(result.returncode==0, "APT failed; inspect package state before retry")
    present,missing,unavailable,attention=inventory()
    need(not missing and not unavailable and not attention, "Prerequisites incomplete after APT")
    need(all(present.get(k)==v for k,v in record["missing"].items()),"Installed direct version differs")
    verify(record["changes"])
    return present


def main():
    try:
        need(os.geteuid()==0,"Use authorized local root administration")
        need(not os.path.lexists(ROOT),"Existing installation directory; separate upgrade/repair procedure")
        arch=host.query(["dpkg","--print-architecture"])
        need(arch.returncode==0 and host.supported(host.os_release(),arch.stdout.strip()),
             "Host platform requires separate review")
        reviewed=plan()
        if reviewed is None:
            print("Prerequisites already installed; no package changes.")
            return 0
        record,digest=reviewed
        # Avoid replacing a separately installed Docker distribution.
        import shutil
        if "docker.io" in record["missing"]:
            need(shutil.which("docker", path=host.ENV["PATH"]) is None,
                 "Existing Docker executable requires separate review")
        print(json.dumps(record,indent=2,sort_keys=True))
        print("Review package sources, dependency closure, free space and service effects; use dedicated fresh host only.")
        print("Plan SHA256:",digest)
        need(input("Enter exact plan SHA256 to authorize package installation: ").strip()==digest,
             "Package plan not approved")
        apply(reviewed)
        print("Installed direct and newly resolved dependency versions verified. STOP: independent host and configuration review remains.")
        return 0
    except (ValueError,OSError,EOFError,KeyboardInterrupt,subprocess.SubprocessError) as exc:
        print("STOP: package preparation blocked or incomplete; inspect state before retry.",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
