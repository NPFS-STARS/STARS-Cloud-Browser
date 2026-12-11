import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import install_inputs as inp
import install_lifecycle as lc
import install_host as host
import install_fresh_config as fresh
from test_install_lifecycle import manifest

def profile():
    return dict(schema=1,mode="absent",version="0.9.1-rc1",revision="a"*40,image_id="sha256:"+"b"*64,
                artifact="local",checkpoint="checkpoint",stage_plan="stage.json",activation_plan="activate.json",review_plan="review.json",
                host_os=inp.OS_BASELINE,host_image=inp.OS_IMAGE,host_image_sha256="c"*64)

class Integration(unittest.TestCase):
    def test_manifest_pin_version(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=manifest(root);p=root/"manifest.json";h=hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(lc.verify_manifest(p,m["revision"],m["image_id"],m["version"],h)["evidence_hashes"],"MATCH")
            for version,digest in (("0.9.1-rc2",h),(m["version"],"f"*64)):
                with self.assertRaises(ValueError):lc.verify_manifest(p,m["revision"],m["image_id"],version,digest)
    def test_manifest_inputs_propagate(self):
        p=profile();p.update(release_manifest="/review/manifest.json",manifest_sha256="e"*64)
        self.assertIn("--release-manifest",inp.phases(p)["preflight"])
        self.assertIn("e"*64,inp.phases(p)["preflight"])
        del p["manifest_sha256"]
        with self.assertRaises(ValueError):inp.validate(p)
    def test_sample(self):
        def q(*a):
            if a[0]=="inspect":return "a"*64+" 2026-12-10T01:00:00Z 0 true"
            if a[0]=="stats":return "100.5MiB / 1.5GiB"
            if a[0]=="info":return "/var/lib/docker"
            raise AssertionError(a)
        r=lc.collect_sample(q,lambda p:SimpleNamespace(free=10**10),lambda:123)
        self.assertEqual(r["memory_bytes"],int(100.5*1024**2))
        self.assertEqual(r["restarts"],0)
    def test_sample_generation_drift(self):
        q=Mock(side_effect=["a"*64+" 2026-12-10T01:00:00Z 0 true","1MiB / 1GiB","/var/lib/docker","b"*64+" 2026-12-10T01:00:00Z 0 true"])
        with self.assertRaises(ValueError):lc.collect_sample(q,lambda p:SimpleNamespace(free=10**10))
    def test_memory_parse(self):
        self.assertEqual(lc.memory_bytes("1.5GiB"),int(1.5*1024**3))
        with self.assertRaises(ValueError):lc.memory_bytes("unknown")
    def packages(self):
        return ({k:"1.0" for k in host.PACKAGES},{},[],[])
    def identity(self,p):
        return {"release_identity":{"version":p["version"],"image_id":p["image_id"],"hostname":"localhost"}}
    @patch.object(inp.os,"geteuid",return_value=0)
    @patch.object(inp.os.path,"lexists",return_value=False)
    def test_resume_reuses(self,*m):
        p=profile();r=Mock()
        self.assertEqual(inp.resume_local(p,lambda:{"baseline":"absent"},self.packages,r,lambda _: "complete_unapproved",lambda _:self.identity(p)),"reused_complete_draft")
        r.assert_not_called()
    @patch.object(inp.os,"geteuid",return_value=0)
    @patch.object(inp.os.path,"lexists",return_value=False)
    def test_resume_only_missing_draft(self,*m):
        p=profile();r=Mock(return_value=SimpleNamespace(returncode=0))
        check=Mock(side_effect=["not_created","complete_unapproved"])
        self.assertEqual(inp.resume_local(p,lambda:{"baseline":"absent"},self.packages,r,check,lambda _:self.identity(p)),"completed_missing_draft")
        r.assert_called_once()
        self.assertTrue(r.call_args.args[0][3].endswith("install_fresh_config.py"))
    @patch.object(inp.os,"geteuid",return_value=0)
    @patch.object(inp.os.path,"lexists",return_value=False)
    def test_resume_stops_partial_and_wrong_identity(self,*m):
        p=profile();r=Mock()
        for status in ("partial_or_changed","legacy_review_required","complete_unapproved"):
            with self.assertRaises(ValueError):inp.resume_local(p,lambda:{"baseline":"absent"},self.packages,r,lambda _:status,lambda _:{})
        r.assert_not_called()
    @patch.object(inp.os,"geteuid",return_value=0)
    @patch.object(inp.os.path,"lexists",return_value=False)
    def test_resume_stops_missing_packages_and_unknown_baseline(self,*m):
        r=Mock()
        with self.assertRaises(ValueError):inp.resume_local(profile(),lambda:{"baseline":"unknown"},self.packages,r)
        with self.assertRaises(ValueError):inp.resume_local(profile(),lambda:{"baseline":"absent"},lambda:({},{"docker.io":"1"},[],[]),r)
        r.assert_not_called()

if __name__=="__main__":unittest.main()
