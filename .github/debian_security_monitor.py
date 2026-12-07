#!/usr/bin/env python3
"""Read-only monitoring of frozen Debian source versions; not a release gate."""
import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import urllib.request
import zipfile

MAX=128*1024*1024
URL="https://security-tracker.debian.org/tracker/data/json"
def sha(data): return hashlib.sha256(data).hexdigest()
def baseline(path, expected):
    raw=path.read_bytes()
    if sha(raw)!=expected: raise ValueError("Audit archive checksum mismatch")
    with zipfile.ZipFile(path) as z:
        names=("debian-disposition-queue.json","debian-source-map.tsv")
        if any(z.getinfo(n).file_size>32*1024**2 for n in names):raise ValueError("Oversize audit")
        queue=json.loads(z.read(names[0]))
        rows=[l.split("\t") for l in z.read(names[1]).decode().splitlines()]
    if not all(len(r)==4 and all(r) for r in rows):raise ValueError("Invalid inventory")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}",queue["image_id"]):raise ValueError("Invalid image identity")
    pairs={(r[2],r[3]) for r in rows}
    ids=set()
    old={}
    for item in queue["records"]:
        r=item["record"]; key=(r["source"],r["installed"],r.get("advisory"),item["kind"])
        if key in old or item["id"] in ids or key[:2] not in pairs:raise ValueError("Invalid review record")
        old[key]=r;ids.add(item["id"])
    return queue,pairs,old
def resolved(version,row):
    fixed=row.get("fixed_version")
    if row.get("status")!="resolved" or not fixed:return False
    if fixed=="0":return True
    r=subprocess.run(["dpkg","--compare-versions",version,"ge",fixed],check=False,capture_output=True)
    if r.returncode not in (0,1):raise ValueError("Version comparison failed")
    return r.returncode==0
def scan(pairs,tracker):
    current={}
    for s,v in sorted(pairs):
        if s not in tracker:
            current[(s,v,None,"missing_source_record")]={"source":s,"installed":v}
            continue
        for adv,entry in tracker[s].items():
            row=entry.get("releases",{}).get("trixie")
            if row is None:
                current[(s,v,adv,"missing_release_record")]={"source":s,"installed":v,"advisory":adv}
            elif not resolved(v,row):
                current[(s,v,adv,"advisory")]={
                   "source":s,"installed":v,"advisory":adv,"status":row.get("status","unknown"),
                   "fixed_version":row.get("fixed_version"),"urgency":row.get("urgency"),
                   "nodsa":row.get("nodsa"),"nodsa_reason":row.get("nodsa_reason")}
    return current
def report(queue,old,current,tracker_sha,now):
    new=current.keys()-old.keys();removed=old.keys()-current.keys()
    changed=[k for k in current.keys() & old.keys() if old[k]!=current[k]]
    high=[r for r in current.values() if r.get("urgency") in ("high","high**","critical")]
    stale=not dt.timedelta(0)<=now-dt.datetime.fromisoformat(queue["checked_at"])<=dt.timedelta(days=7)
    sort=lambda keys:sorted(keys,key=lambda k:tuple(v or "" for v in k))
    return {"image_id":queue["image_id"],"checked_at":now.isoformat(),"fresh_tracker_sha256":tracker_sha,
            "baseline_audit_checked_at":queue["checked_at"],"baseline_audit_stale":stale,
            "new":[current[k] for k in sort(new)],"removed_requires_reaudit":[old[k] for k in sort(removed)],
            "changed":[{"previous":old[k],"current":current[k]} for k in sort(changed)],
            "high_or_critical_vendor_urgency":high,"current_count":len(current),
            "action_required":bool(new or removed or changed or high or stale),
            "limitations":"Tracker delta only; signed repository, support, OSV, upstream CPython and optional Chrome require separate refresh. No package install or risk approval.",
            "release_eligible":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("audit",type=pathlib.Path);p.add_argument("--sha256",required=True)
    p.add_argument("--output",type=pathlib.Path,required=True);a=p.parse_args()
    q,pairs,old=baseline(a.audit,a.sha256)
    req=urllib.request.Request(URL,headers={"User-Agent":"STARS-security-monitor/1"})
    with urllib.request.urlopen(req,timeout=120) as response:raw=response.read(MAX+1)
    if len(raw)>MAX:raise ValueError("Oversize tracker")
    result=report(q,old,scan(pairs,json.loads(raw)),sha(raw),dt.datetime.now(dt.timezone.utc))
    with a.output.open("x") as f:json.dump(result,f,indent=2);f.write("\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("new","changed","removed_requires_reaudit","high_or_critical_vendor_urgency")},indent=2))
    return 2 if result["action_required"] else 0
if __name__=="__main__":raise SystemExit(main())
