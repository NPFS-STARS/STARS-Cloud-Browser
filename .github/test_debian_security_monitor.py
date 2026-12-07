import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile
import pytest
spec=importlib.util.spec_from_file_location("monitor",Path(__file__).with_name("debian_security_monitor.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

NOW=dt.datetime(2026,12,7,tzinfo=dt.timezone.utc)
Q={"image_id":"sha256:"+"a"*64,"checked_at":NOW.isoformat()}
PAIRS={("demo","2:1.0-1+deb13u1")}
def tracker(status="open",fixed=None,urgency="low"):
    return {"demo":{"CVE-example":{"releases":{"trixie":{"status":status,"fixed_version":fixed,"urgency":urgency}}}}}
def test_no_change_no_action():
    old=m.scan(PAIRS,tracker())
    r=m.report(Q,old,old,"a"*64,NOW)
    assert not r["action_required"] and not r["release_eligible"]
def test_new_high_and_changed():
    old=m.scan(PAIRS,tracker())
    new=m.scan(PAIRS,tracker(urgency="high"))
    r=m.report(Q,old,new,"a"*64,NOW)
    assert len(r["changed"])==1 and len(r["high_or_critical_vendor_urgency"])==1
    assert r["action_required"] and not r["release_eligible"]
    assert len(m.report(Q,{},new,"a"*64,NOW)["new"])==1
def test_dpkg_versions_and_resolved():
    assert not m.scan(PAIRS,tracker("resolved","2:1.0-1"))
    assert m.scan(PAIRS,tracker("resolved","2:1.0-1+deb13u2"))
    old=m.scan(PAIRS,tracker())
    r=m.report(Q,old,{},"a"*64,NOW)
    assert len(r["removed_requires_reaudit"])==1 and r["action_required"]
def test_coverage_gaps_and_expiry():
    assert next(iter(m.scan(PAIRS,{})))[-1]=="missing_source_record"
    assert next(iter(m.scan(PAIRS,{"demo":{"CVE-example":{"releases":{}}}})))[-1]=="missing_release_record"
    assert m.report(Q,{},{},"a"*64,NOW+dt.timedelta(days=8))["baseline_audit_stale"]
def test_archive_checksum_and_duplicate_rejection(tmp_path):
    p=tmp_path/"audit.zip"
    q={**Q,"records":[]}
    with zipfile.ZipFile(p,"w") as z:
        z.writestr("debian-disposition-queue.json",json.dumps(q))
        z.writestr("debian-source-map.tsv","demo\t1\tdemo\t2:1.0-1+deb13u1\n")
    with pytest.raises(ValueError,match="checksum"):m.baseline(p,"0"*64)
    assert m.baseline(p,hashlib.sha256(p.read_bytes()).hexdigest())[1]==PAIRS
