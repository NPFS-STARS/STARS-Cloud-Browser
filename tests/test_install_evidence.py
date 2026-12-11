import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import install_evidence as e
import install_fresh_config as fresh
import release_guard as guard

def sample(t,g="a",restart=0):
    return dict(time=t,memory_bytes=100,disk_free_bytes=9*1024**3,restarts=restart,generation=g*64)

class Evidence(unittest.TestCase):
    def test_persist_reload(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);self.assertEqual(e.store_sample(p,sample(1)),1)
            self.assertEqual(e.store_sample(p,sample(2)),2)
            self.assertEqual(e.load_history(p),[sample(1),sample(2)])
            self.assertEqual((p/"samples.json").stat().st_mode&0o777,0o600)
            self.assertTrue(e.report(p)["compare"])
    def test_generation_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);e.store_sample(p,sample(1,restart=5));e.store_sample(p,sample(2,"b"))
            self.assertEqual(e.report(p)["status"],"need_more_current_samples")
            e.store_sample(p,sample(3,"b"))
            self.assertEqual(e.report(p)["current_generation_samples"],2)
    def test_bounded_history(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for i in range(1,147):e.store_sample(p,sample(i))
            rows=e.load_history(p);self.assertEqual(len(rows),144);self.assertEqual(rows[0]["time"],3)
    def test_regression_and_corruption_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);e.store_sample(p,sample(2,restart=2));f=p/"samples.json";raw=f.read_bytes()
            for s in (sample(1),sample(3,restart=1)):
                with self.assertRaises(ValueError):e.store_sample(p,s)
                self.assertEqual(f.read_bytes(),raw)
            f.write_bytes(b"invalid")
            with self.assertRaises(ValueError):e.store_sample(p,sample(4))
            self.assertEqual(f.read_bytes(),b"invalid")
    def test_interrupted_replace_preserves_history(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);e.store_sample(p,sample(1));raw=(p/"samples.json").read_bytes()
            with patch.object(e.os,"replace",side_effect=OSError("synthetic interruption")):
                with self.assertRaises(OSError):e.store_sample(p,sample(2))
            self.assertEqual((p/"samples.json").read_bytes(),raw)
    def test_unprotected_folder(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);p.chmod(0o755)
            with self.assertRaises(ValueError):e.store_sample(p,sample(1))
    def test_schema_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"draft"
            files={name:b"synthetic" for name in e.lifecycle.PUBLIC_FILES}
            files[".env"]=b"synthetic"
            identity=dict(version="0.9.1-rc1",image_id="sha256:"+"b"*64,hostname="localhost")
            fresh.write_draft(p,files,identity)
            r=e.schema_evidence(p,**{"version":identity["version"],"image":identity["image_id"],"hostname":"localhost"})
            self.assertEqual(r["config_schema"],1);self.assertEqual(r["deployed_schema_acceptance"],"NOT_TESTED")
            (p/"compose.yaml").write_bytes(b"changed")
            with self.assertRaises(ValueError):e.schema_evidence(p,identity["version"],identity["image_id"],"localhost")

class JournalPrimitives(unittest.TestCase):
    def test_exclusive_durable_intent_and_advance(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=dict(old_image="sha256:"+"a"*64,new_image="sha256:"+"b"*64,checkpoint_id="fixture",checkpoint_sha256="c"*64)
            with patch.object(guard,"APPROVALS",root):
                first=guard.begin_journal(p)
                pending=root/"cutover.pending.json"
                self.assertEqual(json.loads(pending.read_text()),first)
                raw=pending.read_bytes()
                with self.assertRaises(FileExistsError):guard.begin_journal(p)
                self.assertEqual(pending.read_bytes(),raw)
                after=guard.advance_journal(first,"fixture-interrupted")
                self.assertEqual(json.loads(pending.read_text()),after)
                self.assertEqual(after["checkpoint_sha256"],p["checkpoint_sha256"])

if __name__=="__main__":unittest.main()
