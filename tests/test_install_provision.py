import sys,tempfile,unittest,hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import install_provision as p
import install_fresh_config as c
import install_inputs as inputs

class Provision(unittest.TestCase):
    def test_simulated_dependencies(self):
        self.assertEqual(p.simulation_changes("Inst docker.io (29.1.3 Ubuntu [amd64])\nInst containerd (2.0.1 Ubuntu [amd64])"),{"docker.io":"29.1.3","containerd":"2.0.1"})
    def test_removal_and_upgrade_rejected(self):
        for line in ("Remv docker.io [29.1.3]", "Inst docker.io [29.1.3] (29.1.4 Ubuntu [amd64])"):
            with self.assertRaises(ValueError):p.simulation_changes(line)
    def test_pin_closure(self):
        inv=lambda:({"python3":"3.14.0"},{"docker.io":"29.1.3"},[],[])
        q=Mock(return_value=SimpleNamespace(returncode=0,stdout="Inst docker.io (29.1.3 Ubuntu [amd64])\nInst containerd (2.0.1 Ubuntu [amd64])"))
        record,digest=p.plan(q,inv)
        self.assertIn("containerd=2.0.1",record["argv"])
        self.assertIn("--no-remove",record["argv"])
        self.assertEqual(len(digest),64)
        self.assertEqual(q.call_count,2)
    def test_changed_plan_no_write(self):
        run=Mock()
        with self.assertRaises(ValueError):p.apply(({}, "a"),lambda:({}, "b"),run)
        run.assert_not_called()
    def test_exact_apply_and_postcheck(self):
        record={"missing":{"docker.io":"29.1.3"},"changes":{"docker.io":"29.1.3"},"argv":["apt-get","install","docker.io=29.1.3"]}
        reviewed=(record,"a")
        run=Mock(return_value=SimpleNamespace(returncode=0))
        verify=Mock()
        self.assertEqual(p.apply(reviewed,lambda:reviewed,run,lambda:({"docker.io":"29.1.3"},{},[],[]),verify),{"docker.io":"29.1.3"})
        verify.assert_called_once_with(record["changes"])
        run.assert_called_once()
    def test_already_present(self):
        self.assertIsNone(p.plan(Mock(),lambda:({"python3":"3.14.0"},{},[],[])))

    def test_closure_mismatch(self):
        q=Mock(return_value=SimpleNamespace(returncode=0,stdout="install ok installed\t1.2.3"))
        with self.assertRaises(ValueError):p.verify_closure({"containerd":"1.2.4"},q)
    def test_closure_match(self):
        q=Mock(return_value=SimpleNamespace(returncode=0,stdout="install ok installed\t1.2.3"))
        p.verify_closure({"containerd":"1.2.3"},q)
        q.assert_called_once()


class PrepareLocal(unittest.TestCase):
    def fixture(self):
        return {"schema":1,"mode":"absent","version":"0.9.1-rc1","revision":"a"*40,
                "image_id":"sha256:"+"b"*64,"artifact":"local","checkpoint":"recovery",
                "stage_plan":"stage.json","activation_plan":"activate.json","review_plan":"review.json",
                "host_os":inputs.OS_BASELINE,"host_image":inputs.OS_IMAGE,"host_image_sha256":"c"*64}
    @patch.object(inputs.os,"geteuid",return_value=0)
    @patch.object(inputs.os.path,"lexists",return_value=False)
    def test_fail_fast(self,*mocks):
        run=Mock(return_value=SimpleNamespace(returncode=2))
        self.assertEqual(inputs.prepare_local(self.fixture(),run),2)
        run.assert_called_once()
        self.assertTrue(run.call_args.args[0][3].endswith("install_provision.py"))
    @patch.object(inputs.os,"geteuid",return_value=0)
    @patch.object(inputs.os.path,"lexists",return_value=False)
    def test_only_two_preparation_stages(self,*mocks):
        run=Mock(return_value=SimpleNamespace(returncode=0))
        self.assertEqual(inputs.prepare_local(self.fixture(),run),0)
        self.assertEqual([Path(call.args[0][3]).name for call in run.call_args_list],
                         ["install_provision.py","install_fresh_config.py"])
    @patch.object(inputs.os,"geteuid",return_value=0)
    @patch.object(inputs.os.path,"lexists",side_effect=[False,True])
    def test_existing_draft_no_package_action(self,*mocks):
        run=Mock()
        with self.assertRaises(ValueError):inputs.prepare_local(self.fixture(),run)
        run.assert_not_called()


class Config(unittest.TestCase):
    def fixture(self,root):
        (root/"security").mkdir()
        (root/"compose.yaml").write_text('    image: stars-cloud-browser:0.8.0-rc1-local\n    restart: "no"\n    ports:\n      - "127.0.0.1:8811:8811"\n    environment:\n      STARS_BROWSER_UNATTENDED_AI: ${STARS_BROWSER_UNATTENDED_AI:-0}\n      STARS_BROWSER_CHROMIUM_SANDBOX: "1"\n')
        sec=b"{}"
        (root/"security/seccomp_profile.json").write_bytes(sec)
        (root/"security/firewall.py").write_bytes(b"# fixture\n")
        (root/"security/startup_guard.py").write_text("IMAGE = 'sha256:"+"a"*64+"'\nSECCOMP = '"+hashlib.sha256(sec).hexdigest()+"'\ntag = 'stars-cloud-browser:0.4.1-local'\n")
    def test_draft_no_activation_and_distinct_secret(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.fixture(root)
            tokens=iter(["a"*64,"b"*64])
            files=c.render(root,"0.9.1-rc1","sha256:"+"c"*64,"localhost",lambda n:next(tokens))
            self.assertIn(b"STARS_BROWSER_UNATTENDED_AI=0",files[".env"])
            self.assertIn(b"stars-cloud-browser:0.9.1-rc1-local",files["compose.yaml"])
            self.assertIn(b"stars-cloud-browser:0.9.1-rc1-local",files["security/startup_guard.py"])
            out=root/"draft";result=c.write_draft(out,files)
            self.assertFalse(result["approved"])
            self.assertFalse(result["release_eligible"])
            self.assertNotIn(".env",result["files"])
            self.assertEqual((out/".env").stat().st_mode&0o777,0o600)
            with self.assertRaises(FileExistsError):c.write_draft(out,files)
    def test_reject_hostname(self):
        with self.assertRaises(ValueError):c.render(Path("/not-used"),"0.9.1-rc1","sha256:"+"c"*64,"https://host")
    def test_seccomp_drift(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.fixture(root);(root/"security/seccomp_profile.json").write_text("changed")
            with self.assertRaises(ValueError):c.render(root,"0.9.1-rc1","sha256:"+"c"*64,"localhost")

if __name__=="__main__":unittest.main()
