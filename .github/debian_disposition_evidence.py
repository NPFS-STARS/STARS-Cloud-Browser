#!/usr/bin/env python3
"""Read-only candidate-specific evidence sweep. No risk acceptance or release approval."""
import collections
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import urllib.request

P=pathlib.Path
def read_json(p): return json.loads(P(p).read_text())
def save(path,data): P(path).write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")
def fetch_json(url, payload=None):
    req=urllib.request.Request(url,data=None if payload is None else json.dumps(payload).encode(),
                               headers={"User-Agent":"STARS-debian-evidence-review/1","Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=120) as r:
        body=r.read(128*1024*1024+1)
    if len(body)>128*1024*1024: raise ValueError("Oversize evidence")
    return json.loads(body),hashlib.sha256(body).hexdigest()
def compare(a,b):
    return subprocess.run(["dpkg","--compare-versions",a,"ge",b],check=False).returncode==0
def inventory(path):
    rows=[line.split("\t") for line in P(path).read_text().splitlines()]
    if not all(len(r)==4 and all(r) and re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9]+)?",r[0]) for r in rows):
        raise ValueError("Bad binary inventory")
    assert len(rows)==255
    return rows
def apt_metadata():
    # Separate official base image, not the audited candidate; only authenticated
    # apt metadata retrieval. No candidate installation, no private volumes.
    rows=inventory("/input/debian-source-map.tsv")
    results=[]
    for binary,version,source,source_version in rows:
        out=subprocess.check_output(["apt-cache","policy",binary],text=True)
        m=re.search(r"(?m)^\s*Candidate:\s*(\S+)\s*$",out)
        candidate=m[1] if m and m[1]!="(none)" else None
        results.append({"binary":binary,"installed":version,"source":source,
                        "source_version":source_version,"repository_candidate":candidate,
                        "comparison":"unavailable" if candidate is None else "same" if candidate==version else
                            "newer_available" if compare(candidate,version) else "older_repository_version"})
    support=pathlib.Path("/tmp/support")
    lists=list(support.rglob("security-support.deb13"))
    if len(lists)!=1: raise RuntimeError("Expected one stable support list")
    raw=lists[0].read_bytes()
    patterns=[]
    for line in raw.decode().splitlines():
        fields=line.split(None,2)
        if not fields or fields[0].startswith("#"): continue
        if len(fields)<2: raise ValueError("Malformed support list")
        patterns.append({"pattern":fields[0],"status":fields[1],"note":fields[2] if len(fields)>2 else ""})
    support_version=subprocess.check_output(["dpkg-deb","-f",str(next(P("/tmp").glob("debian-security-support_*.deb"))),"Version"],text=True).strip()
    print(json.dumps({"package_version":support_version,"support_list_sha256":hashlib.sha256(raw).hexdigest(),
                      "support_patterns":patterns,"binary_repository_comparison":results}))
def main():
    audit=P("audit"); output=P("evidence")
    queue=read_json(audit/"debian-disposition-queue.json")
    rows=inventory(audit/"debian-source-map.tsv")
    assert queue["image_id"]=="sha256:c837586dc43bcaea9e8b89ea15113d197066d3ee4e8d24008034a48439531b7e"
    assert len(queue["records"])==366 and len({r["id"] for r in queue["records"]})==366
    sources=sorted({(r[2],r[3]) for r in rows})
    assert len(sources)==174
    meta=read_json(output/"signed-repository-metadata.json")
    assert len(meta["binary_repository_comparison"])==255
    tracker,tracker_hash=fetch_json("https://security-tracker.debian.org/tracker/data/json")
    known_source={s:{v for v in tracker.get(s,{})} for s,_ in sources}
    coverage=[]
    for source,version in sources:
        matching=[p for p in meta["support_patterns"] if re.fullmatch(p["pattern"],source)]
        exact=[p for p in matching if p["pattern"]==source]
        effective=exact or matching
        coverage.append({"source":source,"version":version,"tracker_present":source in tracker,
                         "tracker_entries":len(known_source[source]),"support_matches":matching,
                         "effective_support_matches":effective,
                         "limited_or_ended":any(x["status"]!="supported" for x in effective)})
    save(output/"source-coverage.json",coverage)
    by_source={(r["source"],r["version"]):r for r in coverage}
    osv_errors=[]; osv={}
    for start in range(0,len(sources),40):
        batch=sources[start:start+40]
        try:
            res,sha=fetch_json("https://api.osv.dev/v1/querybatch",{"queries":[{"package":{"ecosystem":"Debian:13","name":s},"version":v} for s,v in batch]})
            if len(res["results"])!=len(batch): raise ValueError("OSV response mismatch")
            for (s,v),item in zip(batch,res["results"]):
                osv[(s,v)]={"ids":[a["id"] for a in item.get("vulns",[])],"pagination_pending":bool(item.get("next_page_token"))}
        except Exception as exc:
            osv_errors.append({"start":start,"exception":type(exc).__name__})
    records=[]
    for old in queue["records"]:
        rec=old["record"]; s,v=rec["source"],rec["installed"]; name=rec.get("advisory")
        entry=tracker.get(s,{}).get(name) if name else None
        releases=entry.get("releases",{}) if entry else {}
        stable=releases.get("trixie")
        fixed=stable.get("fixed_version") if stable else None
        fixed_at_installed=bool(stable and stable.get("status")=="resolved" and fixed and (fixed=="0" or compare(v,fixed)))
        # Do not rekey, approve, or silently discard changed tracker rows.
        records.append({"id":old["id"],"kind":old["kind"],"suite":old["suite"],"record":rec,
                        "installed_binaries":old["installed_binaries"],"current_vendor_entry":entry,
                        "current_trixie_record":stable,"fixed_at_installed_by_current_tracker":fixed_at_installed,
                        "source_support":by_source[(s,v)],"osv_source_version":osv.get((s,v)),
                        "vendor_reference":"https://security-tracker.debian.org/tracker/"+(name if name else "source-package/"+s),
                        "review_status":"pending","release_eligible":False})
    save(output/"all-records-vendor-evidence.json",records)
    current_open=[]; gaps=[]
    for s,v in sources:
        if s not in tracker: gaps.append({"source":s,"installed":v,"kind":"missing_source_record"});continue
        for name,entry in tracker[s].items():
            row=entry.get("releases",{}).get("trixie")
            if row is None: gaps.append({"source":s,"installed":v,"advisory":name,"kind":"missing_release_record"});continue
            fixed=row.get("fixed_version")
            if row.get("status")=="resolved" and fixed and (fixed=="0" or compare(v,fixed)): continue
            current_open.append({"source":s,"installed":v,"advisory":name,"status":row.get("status","unknown"),"fixed_version":fixed,
                                 "urgency":row.get("urgency"),"nodsa":row.get("nodsa"),"nodsa_reason":row.get("nodsa_reason")})
    save(output/"current-open-and-gaps.json",{"advisories":current_open,"gaps":gaps})
    old_keys={(x["record"]["source"],x["record"]["installed"],x["record"].get("advisory"),x["kind"]) for x in queue["records"]}
    new_keys={(x["source"],x["installed"],x.get("advisory"),"advisory") for x in current_open}|{(x["source"],x["installed"],x.get("advisory"),x["kind"]) for x in gaps}
    ordered=lambda items:sorted([list(x) for x in items],key=lambda x:tuple(y or "" for y in x))
    summary={"image_id":queue["image_id"],"audit_checked_at":queue["checked_at"],"reviewed_at":dt.datetime.now(dt.timezone.utc).isoformat(),
             "original_tracker_sha256":queue["tracker_sha256"],"fresh_tracker_sha256":tracker_hash,
             "old_records":len(old_keys),"current_open":len(current_open),"current_gaps":len(gaps),
             "new_records":ordered(new_keys-old_keys),"removed_records":ordered(old_keys-new_keys),
             "fixed_at_installed_by_current_tracker":[r["id"] for r in records if r["fixed_at_installed_by_current_tracker"]],
             "support_limited_or_ended":[r for r in coverage if r["limited_or_ended"]],
             "binary_repository_status":dict(collections.Counter(r["comparison"] for r in meta["binary_repository_comparison"])),
             "newer_repository_binaries":[r for r in meta["binary_repository_comparison"] if r["comparison"]=="newer_available"],
             "osv_source_queries_completed":len(osv),"osv_errors":osv_errors,"osv_matches":sum(len(x["ids"]) for x in osv.values()),
             "osv_pagination_pending":sum(x["pagination_pending"] for x in osv.values()),"review_status":"evidence_only_no_approval","release_eligible":False}
    save(output/"summary.json",summary)
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="apt": apt_metadata()
    else: main()
