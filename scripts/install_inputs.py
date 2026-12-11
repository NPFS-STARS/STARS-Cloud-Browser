#!/usr/bin/env python3
"""Collect reviewed non-secret installer inputs once; render individual stage arguments."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys

APPROVALS = "/opt/stars-cloud-browser/security/release-approvals/"
OS_BASELINE = "Ubuntu 26.04.1 LTS amd64 (resolute)"
OS_IMAGE = "ubuntu-26.04-cloudimg-amd64-20261129.img"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?"
HEX = r"[0-9a-f]{64}"
NAME = r"[A-Za-z0-9_-]{1,80}"
PLAN = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\.json"
BASE_KEYS = {"schema", "mode", "version", "revision", "image_id", "artifact",
             "checkpoint", "stage_plan", "activation_plan", "review_plan"}
FRESH_KEYS = {"host_os", "host_image", "host_image_sha256"}
FRESH_OPTIONAL = {"allowed_host"}
MANIFEST_FIELDS = {"release_manifest","manifest_sha256"}
HOSTNAME = r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*"
BUNDLE_KEYS = {"bundle_dir", "run", "sums_sha256"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate(p):
    require(isinstance(p, dict), "Expected an installer input object")
    require(type(p.get("schema")) is int and p["schema"] == 1, "Unknown input schema")
    require(p.get("mode") in ("absent", "healthy", "stopped"), "Invalid baseline")
    require(p.get("artifact") in ("local", "bundle"), "Invalid artifact source")
    keys = BASE_KEYS | (FRESH_KEYS if p["mode"] == "absent" else set()) | (BUNDLE_KEYS if p["artifact"] == "bundle" else set())
    optional = (FRESH_OPTIONAL if p["mode"] == "absent" else set()) | MANIFEST_FIELDS
    require(keys <= set(p) <= keys | optional, "Missing or unexpected input fields; no secrets or approval fields accepted")
    require(match(VERSION, p["version"]), "Invalid version")
    if set(p)&MANIFEST_FIELDS:
        require(MANIFEST_FIELDS <= set(p),"Both release manifest inputs required")
        require(isinstance(p["release_manifest"],str) and Path(p["release_manifest"]).is_absolute() and all(ord(c)>=32 for c in p["release_manifest"]), "Absolute manifest path required")
        require(match(HEX,p["manifest_sha256"]),"Independent manifest digest required")
    require(match(r"[0-9a-f]{40}", p["revision"]), "Exact source commit required")
    require(match("sha256:" + HEX, p["image_id"]), "Exact image ID required")
    require(match(NAME, p["checkpoint"]), "Invalid checkpoint ID")
    plans = [p[k] for k in ("stage_plan", "activation_plan", "review_plan")]
    require(all(match(PLAN, v) for v in plans), "Use simple protected plan filenames")
    if p["mode"] == "healthy":
        require(plans[0] == p["version"]+".json" and plans[0] == plans[1]
                and plans[2] != plans[0], "Healthy path uses the version plan and a distinct closeout review")
    else:
        require(len(set(plans)) == 3, "Offline stage, activation and closeout records must be distinct")
    if p["mode"] == "absent":
        require(p["host_os"] == OS_BASELINE and p["host_image"] == OS_IMAGE,
                "Different host image requires separate review")
        require(match(HEX, p["host_image_sha256"]), "Independently verified OS-image checksum required")
        require(match(HOSTNAME, p.get("allowed_host","localhost")), "Invalid exact DNS hostname")
    if p["artifact"] == "bundle":
        path = p["bundle_dir"]
        require(isinstance(path, str) and Path(path).is_absolute()
                and not any(ord(c) < 32 for c in path), "Absolute bundle directory required")
        require(match(r"[1-9][0-9]*", p["run"]), "Exact qualification run required")
        require(match(HEX, p["sums_sha256"]), "Independent checksum-list digest required")
    return p


def ask(label, default=None, check=lambda x: bool(x)):
    while True:
        value = input(label + (f" [{default}]" if default is not None else "") + ": ").strip()
        if not value and default is not None:
            value = default
        if check(value):
            return value
        print("Invalid value; use the independently reviewed identity or allowed choice.")


def questionnaire():
    print("STARS Cloud Browser — non-secret setup inputs; no installation or approval is performed.")
    mode = ask("Baseline (absent/healthy/stopped)", check=lambda x:x in ("absent","healthy","stopped"))
    version = ask("Reviewed Cloud Browser version", "0.9.1-rc1", lambda x:match(VERSION,x))
    p = {"schema":1,"mode":mode,"version":version,
         "revision":ask("Reviewed 40-character source revision",check=lambda x:match(r"[0-9a-f]{40}",x)),
         "image_id":ask("Reviewed exact sha256: image ID",check=lambda x:match("sha256:"+HEX,x)),
         "artifact":ask("Artifact (local/bundle)", "local", lambda x:x in ("local","bundle")),
         "checkpoint":ask("Reviewed recovery checkpoint identifier",version.replace(".","-")+"-recovery",lambda x:match(NAME,x))}
    if mode == "absent":
        print("Host baseline:", OS_BASELINE, "—", OS_IMAGE)
        p.update(host_os=OS_BASELINE,host_image=OS_IMAGE,
                 host_image_sha256=ask("Independently verified OS-image SHA-256",check=lambda x:match(HEX,x)),
                 allowed_host=ask("Exact browser DNS hostname (local draft)", "localhost",lambda x:match(HOSTNAME,x)))
    if p["artifact"]=="bundle":
        p.update(bundle_dir=ask("Absolute bundle directory",check=lambda x:Path(x).is_absolute() and all(ord(c)>=32 for c in x)),
                 run=ask("Qualification run ID",check=lambda x:match(r"[1-9][0-9]*",x)),
                 sums_sha256=ask("Independently reviewed SHA256SUMS digest",check=lambda x:match(HEX,x)))
    if re.fullmatch(r"0\.9\.1(?:-rc[1-9][0-9]*)?",version):
        p["release_manifest"]=ask("Absolute reviewed release manifest path",check=lambda x:Path(x).is_absolute() and all(ord(c)>=32 for c in x))
        p["manifest_sha256"]=ask("Independently reviewed release manifest SHA-256",check=lambda x:match(HEX,x))
    stem=version.replace(".","-")
    p["stage_plan"]=version+".json" if mode=="healthy" else ask("Stage plan filename",stem+"-stage.json",lambda x:match(PLAN,x))
    p["activation_plan"]=p["stage_plan"] if mode=="healthy" else ask("Activation plan filename",stem+"-activate.json",lambda x:match(PLAN,x) and x!=p["stage_plan"])
    p["review_plan"]=ask("Closeout review filename",stem+"-review.json",lambda x:match(PLAN,x) and x not in (p["stage_plan"],p["activation_plan"]))
    return validate(p)


def unique(pairs):
    result={}
    for k,v in pairs:
        require(k not in result,"Duplicate input field")
        result[k]=v
    return result


def save(path, p):
    raw=(json.dumps(validate(p),indent=2,sort_keys=True)+"\n").encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(raw);f.flush();os.fsync(f.fileno())


def load(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid() and not st.st_mode&0o077,
                "Use your own private regular input file")
        raw=f.read(16385)
        require(len(raw)<=16384,"Input file too large")
    return validate(json.loads(raw,object_pairs_hook=unique))


def phases(p):
    validate(p)
    tag="stars-cloud-browser:"+p["version"]+"-local"
    ids=["--tag",tag,"--image-id",p["image_id"]]
    plan=APPROVALS+p["stage_plan"]
    activation=APPROVALS+p["activation_plan"]
    review=APPROVALS+p["review_plan"]
    start=["sudo","python3","scripts/"]
    def cmd(script,*args):
        return start[:2]+[start[2]+script,*args]
    pre=["--version",p["version"],"--revision",p["revision"],"--image-id",p["image_id"]]
    if p["artifact"]=="local":
        pre=["--local-only"]+pre
    else:
        pre=[p["bundle_dir"]]+pre+["--run",p["run"],"--sums-sha256",p["sums_sha256"]]
    if "release_manifest" in p:
        pre+=["--release-manifest",p["release_manifest"],"--manifest-sha256",p["manifest_sha256"]]
    common={"readiness":cmd("install_readiness.py"),"preflight":cmd("install_preflight.py",*pre)}
    if p["mode"]=="absent":
        common["host-packages"]=cmd("install_host.py","packages")
        common["host-provision"]=cmd("install_provision.py")
        common["fresh-config"]=cmd("install_fresh_config.py","--version",p["version"],"--image-id",p["image_id"],
                                   "--hostname",p.get("allowed_host","localhost"),"--output","/root/stars-install-"+p["version"])
    if p["mode"]=="healthy":
        common.update(prepare=cmd("install_steps.py","healthy-prepare",*ids),
                      review=cmd("install_steps.py","healthy-review","--plan",plan),
                      activate=cmd("install_steps.py","healthy-cutover","--plan",plan))
    else:
        common.update(draft=cmd("install_steps.py","offline-draft","--baseline",p["mode"],*ids,"--checkpoint-id",p["checkpoint"],"--plan",plan),
                      prepare=cmd("install_steps.py","offline-prepare","--plan",plan),
                      stage=cmd("install_steps.py","offline-stage","--plan",plan),
                      activate=cmd("install_steps.py","offline-activate","--plan",activation))
    common.update(observe=cmd("install_steps.py","observe-running","--plan",activation),
                  closeout=cmd("install_steps.py","finalize-running","--plan",activation,"--review",review),
                  journal=cmd("install_steps.py","journal"))
    return common


def prepare_local(p, runner=None):
    import subprocess
    if runner is None:
        runner=subprocess.run
    validate(p)
    require(os.geteuid()==0 and p["mode"]=="absent","Use root-owned absent-baseline inputs only")
    require(not os.path.lexists("/opt/stars-cloud-browser"),"Existing installation; stop")
    choices=phases(p)
    require(not os.path.lexists(choices["fresh-config"][-1]),"Existing configuration draft; review before retry")
    for phase in ("host-provision","fresh-config"):
        argv=choices[phase]
        script=Path(__file__).resolve().parent/Path(argv[2]).name
        result=runner([sys.executable,"-E","-s",str(script),*argv[3:]],check=False)
        if result.returncode:
            return 2
    return 0


def resume_local(p, assess=None, packages=None, runner=None, draft_check=None, manifest_read=None):
    """Resume only inert local preparation, never an installation transaction."""
    import subprocess
    import install_lifecycle as lifecycle
    import install_readiness as readiness
    import install_host as host
    validate(p)
    require(os.geteuid()==0 and p["mode"]=="absent","Fresh local preparation only")
    require(not os.path.lexists("/opt/stars-cloud-browser"),"Existing installation; review transaction")
    assess=assess or readiness.assessment
    packages=packages or host.inventory
    runner=runner or subprocess.run
    draft_check=draft_check or lifecycle.draft_status
    manifest_read=manifest_read or lifecycle.json_private
    report=assess()
    require(report["baseline"]=="absent","Actual baseline not verified absent")
    present,missing,unavailable,attention=packages()
    require(not missing and not unavailable and not attention and set(host.PACKAGES)<=set(present),"Package state requires review")
    argv=phases(p)["fresh-config"]
    output=Path(argv[-1])
    status=draft_check(output)
    if status=="complete_unapproved":
        m=manifest_read(output/"draft-manifest.json")
        require(m.get("release_identity")=={"version":p["version"],"image_id":p["image_id"],"hostname":p.get("allowed_host","localhost")},
                "Saved draft belongs to different inputs")
        return "reused_complete_draft"
    require(status=="not_created","Incomplete or legacy draft; preserve for review")
    # No package operation, no approval generation and no application start.
    script=Path(__file__).resolve().parent/"install_fresh_config.py"
    result=runner([sys.executable,"-E","-s",str(script),*argv[3:]],check=False)
    require(result.returncode==0,"Draft preparation failed")
    require(draft_check(output)=="complete_unapproved","Draft verification failed after preparation")
    m=manifest_read(output/"draft-manifest.json")
    require(m.get("release_identity")=={"version":p["version"],"image_id":p["image_id"],"hostname":p.get("allowed_host","localhost")},"Prepared draft identity differs")
    return "completed_missing_draft"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    a=sub.add_parser("new");a.add_argument("--output",type=Path,required=True)
    b=sub.add_parser("show");b.add_argument("--inputs",type=Path,required=True)
    b.add_argument("--phase",required=True)
    c=sub.add_parser("prepare-local");c.add_argument("--inputs",type=Path,required=True)
    d=sub.add_parser("resume-local");d.add_argument("--inputs",type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.action=="new":
            p=questionnaire()
            save(args.output,p)
            print("Private inputs saved; no credentials, installation or approvals generated.")
        elif args.action=="resume-local":
            print(resume_local(load(args.inputs)))
            print("STOP: independent configuration and recovery review; no activation.")
        elif args.action=="prepare-local":
            if prepare_local(load(args.inputs)):
                return 2
            print("STOP: review private configuration draft and independent recovery. No service activated.")
        else:
            p=load(args.inputs); choices=phases(p)
            require(args.phase in choices,"Phase unavailable for this baseline")
            print(shlex.join(choices[args.phase]))
            print("STOP: review this one command and its existing prerequisites before invoking.",file=sys.stderr)
        return 0
    except (ValueError,OSError,EOFError,KeyboardInterrupt):
        print("STOP: inputs missing, invalid, interrupted or already exist; no phase executed.",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
