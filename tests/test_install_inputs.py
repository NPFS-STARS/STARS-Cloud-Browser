import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import install_inputs as m

def fixture(mode="healthy",artifact="local"):
    p=dict(schema=1,mode=mode,version="0.9.1-rc1",revision="a"*40,image_id="sha256:"+"b"*64,
           artifact=artifact,checkpoint="checkpoint",stage_plan="stage.json",activation_plan="activate.json",review_plan="review.json")
    if mode=="healthy":p.update(stage_plan=p["version"]+".json",activation_plan=p["version"]+".json")
    if mode=="absent":p.update(host_os=m.OS_BASELINE,host_image=m.OS_IMAGE,host_image_sha256="c"*64)
    if artifact=="bundle":p.update(bundle_dir="/tmp/bundle with spaces",run="12",sums_sha256="d"*64)
    return p

class Inputs(unittest.TestCase):
    def test_healthy(self):
        phases=m.phases(fixture())
        self.assertIn("healthy-prepare",phases["prepare"])
        self.assertIn("--local-only",phases["preflight"])
        self.assertNotIn("stage",phases)
        self.assertNotIn("host-packages",phases)
    def test_absent(self):
        p=fixture("absent","bundle");phases=m.phases(p)
        self.assertIn("absent",phases["draft"])
        self.assertEqual(phases["host-packages"][-2:],["scripts/install_host.py","packages"])
        self.assertIn(p["bundle_dir"],phases["preflight"])
        self.assertIn(m.APPROVALS+p["activation_plan"],phases["activate"])
    def test_stopped(self):
        self.assertIn("stopped",m.phases(fixture("stopped"))["draft"])
    def test_no_auto_approval(self):
        p=fixture();p["approved"]=True
        with self.assertRaises(ValueError):m.validate(p)
    def test_no_secret_fields(self):
        p=fixture();p["token"]="example"
        with self.assertRaises(ValueError):m.validate(p)
    def test_distinct_offline_records(self):
        p=fixture("absent");p["review_plan"]=p["stage_plan"]
        with self.assertRaises(ValueError):m.validate(p)
    def test_os_checksum_required(self):
        p=fixture("absent");p["host_image_sha256"]="unknown"
        with self.assertRaises(ValueError):m.validate(p)
    def test_bad_identity(self):
        p=fixture();p["revision"]="main"
        with self.assertRaises(ValueError):m.validate(p)
    def test_private_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"answers.json";p=fixture()
            m.save(path,p)
            self.assertEqual(m.load(path),p)
            with self.assertRaises(FileExistsError):m.save(path,p)
    def test_no_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"answers.json";m.save(path,fixture())
            alias=Path(d)/"alias";alias.symlink_to(path)
            with self.assertRaises(OSError):m.load(alias)
    def test_no_shared_profile(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"answers.json";m.save(path,fixture());path.chmod(0o644)
            with self.assertRaises(ValueError):m.load(path)

if __name__=="__main__":unittest.main()
