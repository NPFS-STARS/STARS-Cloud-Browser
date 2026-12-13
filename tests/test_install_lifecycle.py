import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import install_lifecycle as l

def put(path,data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    path.write_bytes(data);path.chmod(0o600)

def manifest(root):
    evidence={}
    for k in l.EVIDENCE:
        raw=b'{"fixture":true}'
        put(root/(k+".json"),raw)
        evidence[k]=hashlib.sha256(raw).hexdigest()
    m=dict(schema=1,installer_version="0.9.1",config_schema=1,version="0.9.1-rc1",
           revision="a"*40,image_id="sha256:"+"b"*64,tag="stars-cloud-browser:0.9.1-rc1-local",
           evidence=evidence,qualification_status="source_tested")
    put(root/"manifest.json",json.dumps(m).encode())
    return m

class P0(unittest.TestCase):
    def test_absence(self):
        self.assertEqual(l.resume_report("absent","not_created",False)["next_review"],"prepare_local")
    def test_journal_precedence(self):
        self.assertEqual(l.resume_report("healthy","complete_unapproved",True)["next_review"],"review_protected_transaction")
    def test_partial_no_auto_resume(self):
        r=l.resume_report("absent","partial_or_changed",False)
        self.assertEqual(r["next_review"],"review_incomplete_draft")
        self.assertFalse(r["automatic_resume"])
    def test_healthy_not_reprovisioned(self):
        self.assertEqual(l.resume_report("healthy","not_created",False)["next_review"],"review_existing_upgrade_evidence")
    def test_draft_hash(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            files={}
            for name in l.PUBLIC_FILES:
                put(root/name,b"fixture");files[name]=hashlib.sha256(b"fixture").hexdigest()
            put(root/".env",b"synthetic")
            (root/"backups").mkdir(mode=0o700)
            (root/"security/release-approvals").mkdir(mode=0o700)
            put(root/"draft-manifest.json",json.dumps(dict(schema=1,config_schema=1,installer_version="0.9.1",kind="unapproved-configuration-draft",approved=False,release_eligible=False,files=files)).encode())
            self.assertEqual(l.draft_status(root),"complete_unapproved")
            put(root/"compose.yaml",b"changed")
            self.assertEqual(l.draft_status(root),"partial_or_changed")
    def test_missing_draft(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(l.draft_status(Path(d)/"not-created"),"not_created")
            self.assertEqual(l.draft_status(Path(d)),"partial_or_changed")
    def test_manifest_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=manifest(root)
            r=l.verify_manifest(root/"manifest.json",m["revision"],m["image_id"])
            self.assertEqual(r["evidence_hashes"],"MATCH")
            self.assertFalse(r["release_eligible"])
    def test_manifest_drift(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=manifest(root)
            put(root/"qualification.json",b"changed")
            with self.assertRaises(ValueError):l.verify_manifest(root/"manifest.json",m["revision"],m["image_id"])
    def test_manifest_no_approval(self):
        with tempfile.TemporaryDirectory() as d:
            m=manifest(Path(d));m["qualification_status"]="approved"
            with self.assertRaises(ValueError):l.validate_manifest(m,m["revision"],m["image_id"])
    def test_manifest_wrong_revision(self):
        with tempfile.TemporaryDirectory() as d:
            m=manifest(Path(d))
            with self.assertRaises(ValueError):l.validate_manifest(m,"c"*40,m["image_id"])
    def test_manifest_wrong_installer(self):
        with tempfile.TemporaryDirectory() as d:
            m=manifest(Path(d));m["installer_version"]="0.8.0"
            with self.assertRaises(ValueError):l.validate_manifest(m,m["revision"],m["image_id"])

class P1(unittest.TestCase):
    def test_migrations_legacy(self):
        r=l.migration_report(0,1200,160,None,"legacy","legacy")
        self.assertEqual(len(r["migrations"]),5)
        self.assertFalse(r["automatic_apply"])
    def test_no_repeat(self):
        self.assertEqual(l.migration_report(1,1536,256,55,"canonical","shared")["migrations"],[])
    def test_schema_drift(self):
        self.assertEqual(l.migration_report(1,1200,256,55,"canonical","shared")["status"],"review_schema_drift")
    def test_unknown_schema(self):
        self.assertEqual(l.migration_report(9,1536,256,55,"canonical","shared")["status"],"review_unknown_schema")
    def test_unknown_config(self):
        self.assertEqual(l.migration_report(0,512,256,55,"canonical","shared")["status"],"review_unknown_configuration")
    def test_sanitized_diagnostic(self):
        r=l.diagnostic(lambda:dict(baseline="healthy",missing_commands=[],files={".env":"present"},next="review",secret="not-output"),lambda _:SimpleNamespace(free=100))
        self.assertNotIn("secret",r);self.assertEqual(r["runtime_acceptance"],"NOT_TESTED")
    def samples(self):
        return [dict(time=1,memory_bytes=100,disk_free_bytes=8*1024**3,restarts=0,generation="a"*64),
                dict(time=2,memory_bytes=300*1024**2,disk_free_bytes=4*1024**3,restarts=1,generation="a"*64)]
    def test_resource_trend(self):
        r=l.trend(self.samples());self.assertTrue(r["memory_review"] and r["disk_review"] and r["restart_review"])
    def test_generation_change(self):
        s=self.samples();s[1]["generation"]="b"*64
        self.assertFalse(l.trend(s)["compare"])
    def test_unordered(self):
        with self.assertRaises(ValueError):l.trend(list(reversed(self.samples())))
    def test_bad_counter(self):
        s=self.samples();s[0]["restarts"]=2
        with self.assertRaises(ValueError):l.trend(s)
    def test_no_unbounded_samples(self):
        with self.assertRaises(ValueError):l.trend(self.samples()*73)

class P2(unittest.TestCase):
    def test_manual_exists_and_names_gates(self):
        root=Path(__file__).resolve().parents[1]
        text=(root/"docs/INSTALL_RECOVERY_MANUAL.md").read_text()
        for x in ("P0","P1","P2","NoCloud","STOP","independent","rollback","INSTALL_STAGES.md","INSTALL_INPUTS.md"):
            self.assertIn(x,text)

if __name__=="__main__":unittest.main()
