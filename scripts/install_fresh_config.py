#!/usr/bin/env python3
"""Generate a protected fresh-install configuration draft, never activate it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys

SOURCE=Path(__file__).resolve().parents[1]
LIVE=Path("/opt/stars-cloud-browser")
VERSION=re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?")
IMAGE=re.compile(r"sha256:[0-9a-f]{64}")
HOST=re.compile(r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*")


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def replace_once(text,pattern,replacement):
    changed,count=re.subn(pattern,lambda m:replacement,text,flags=re.M)
    need(count==1,"Template pin is missing or ambiguous")
    return changed


def render(source, version, image, hostname, token_factory=secrets.token_urlsafe):
    need(VERSION.fullmatch(version) and IMAGE.fullmatch(image),"Exact release identity required")
    need(HOST.fullmatch(hostname),"Use exact DNS hostname without scheme or port")
    compose=(source/"compose.yaml").read_text()
    guard=(source/"security/startup_guard.py").read_text()
    seccomp=(source/"security/seccomp_profile.json").read_bytes()
    firewall=(source/"security/firewall.py").read_bytes()
    # Preserve the reviewed policy and resources; change only unique release pins.
    tag="stars-cloud-browser:"+version+"-local"
    compose=replace_once(compose,r"^    image: stars-cloud-browser:[A-Za-z0-9_.-]+$","    image: "+tag)
    guard=replace_once(guard,r"^IMAGE = 'sha256:[0-9a-f]{64}'$","IMAGE = '"+image+"'")
    guard=replace_once(guard,r"'stars-cloud-browser:[A-Za-z0-9_.-]+'","'"+tag+"'")
    sec_hash=hashlib.sha256(seccomp).hexdigest()
    need(re.findall(r"(?m)^SECCOMP = '([0-9a-f]{64})'$",guard)==[sec_hash],"Reviewed seccomp pin mismatch")
    # A fresh draft never enables unattended AI or adds public ingress.
    need('restart: "no"' in compose and '"127.0.0.1:8811:8811"' in compose and
         'STARS_BROWSER_UNATTENDED_AI: ${STARS_BROWSER_UNATTENDED_AI:-0}' in compose and
         'STARS_BROWSER_CHROMIUM_SANDBOX: "1"' in compose,"Expected safe template differs")
    ui,api=token_factory(48),token_factory(48)
    need(ui!=api and all(re.fullmatch(r"[A-Za-z0-9_-]{40,128}",t) for t in (ui,api)),
         "Local secret generation failed")
    env=("STARS_BROWSER_UI_SECRET="+ui+"\nSTARS_BROWSER_MCP_TOKEN="+api+
         "\nSTARS_BROWSER_ALLOWED_HOST="+hostname+
         "\nSTARS_BROWSER_PROFILE=/data/profile\nSTARS_BROWSER_EXECUTABLE=/usr/bin/chromium"+
         "\nSTARS_BROWSER_CHROMIUM_SANDBOX=1\nSTARS_BROWSER_UNATTENDED_AI=0\n")
    compile(guard,"startup_guard.py","exec")
    return {"compose.yaml":compose.encode(),"security/startup_guard.py":guard.encode(),
            "security/seccomp_profile.json":seccomp,"security/firewall.py":firewall,".env":env.encode()}


def write_draft(output,files,identity=None):
    # Only a new private draft below a protected parent. Never write the live root.
    output=Path(output)
    need(output.is_absolute() and output.parent==output.parent.resolve()
         and output.resolve()!=LIVE and LIVE not in output.resolve().parents,"Choose separate absolute draft location")
    st=output.parent.lstat()
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.geteuid() and not st.st_mode&0o022,"Unprotected draft parent")
    output.mkdir(mode=0o700)
    (output/"security").mkdir(mode=0o700)
    (output/"security/release-approvals").mkdir(mode=0o700)
    (output/"backups").mkdir(mode=0o700)
    for name,data in files.items():
        path=output/name
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
    manifest={"schema":1,"config_schema":1,"installer_version":"0.9.1","kind":"unapproved-configuration-draft","approved":False,
              "release_eligible":False,"files":{k:hashlib.sha256(v).hexdigest() for k,v in files.items() if k!=".env"},
              "private_configuration": "generated locally; not printed",
              "checkpoint": "not created; independent recovery review required"}
    if identity is not None:
        manifest["release_identity"]=identity
    fd=os.open(output/"draft-manifest.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as f:
        json.dump(manifest,f,indent=2,sort_keys=True);f.write("\n");f.flush();os.fsync(f.fileno())
    return manifest


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",required=True);p.add_argument("--image-id",required=True)
    p.add_argument("--hostname",required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    try:
        need(os.geteuid()==0,"Use authorized local root administration")
        need(not os.path.lexists(LIVE),"Existing installation; never replace configuration")
        files=render(SOURCE,a.version,a.image_id,a.hostname)
        write_draft(a.output,files,{"version":a.version,"image_id":a.image_id,"hostname":a.hostname})
        print("Private configuration draft created. STOP: review exact artifact, host containment and recovery before any install.")
        return 0
    except (ValueError,OSError,KeyboardInterrupt):
        print("STOP: configuration draft blocked or incomplete; preserve existing files for review.",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
