"""Source-only release orchestration regressions; no Docker or live host writes."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from scripts import release_guard as g

TAG="stars-cloud-browser:0.7.0-rc3-local"
DIG="sha256:"+"b"*64
OLD="sha256:"+"a"*64

def test_embedded_probe_compiles():
    compile(g.RUNTIME_PROBE,"runtime_probe","exec")

def test_isolated_both_modes(monkeypatch,tmp_path):
    root=tmp_path
    sec=root/"security"; sec.mkdir()
    profile=sec/"seccomp_profile.json"; profile.write_text("{}")
    (sec/"startup_guard.py").write_text("SECCOMP = '"+g.digest(profile)+"'\n")
    monkeypatch.setattr(g,"ROOT",root)
    monkeypatch.setattr(g,"protected",lambda *a,**kw:None)
    monkeypatch.setattr(g,"preflight",lambda *a:None)
    monkeypatch.setattr(g,"image",lambda *a:{"Id":DIG,"Config":{"User":"10001:10001"}})
    calls=[]
    def run(*args,**kwargs):
        calls.append(args)
        return "STARS_RUNTIME_PROBE_OK\n"
    monkeypatch.setattr(g,"run",run)
    g.runtime_acceptance(TAG,DIG)
    assert len(calls)==2
    assert {next(x for x in a if x.startswith("STARS_BROWSER_RENDER_MODE=")) for a in calls} == {
        "STARS_BROWSER_RENDER_MODE=headless","STARS_BROWSER_RENDER_MODE=graphical"}
    for a in calls:
        assert a[a.index("--network")+1]=="none"
        assert a[a.index("--user")+1]=="10001:10001"
        assert a[a.index("--entrypoint")+2]==DIG
        assert "--read-only" in a and "--pull=never" in a
        assert not any(x in a for x in ("-v","--volume","--mount","--publish","-p","--env-file"))
        assert a.count("--tmpfs")==4
        # Inspect Docker options, not the embedded Python program. The latter
        # creates independent ephemeral secrets INSIDE the disposable container.
        code_index = a.index("--entrypoint") + 4
        assert a[code_index] == g.RUNTIME_PROBE
        docker_args = a[:a.index("--entrypoint")]
        assert not any("STARS_BROWSER_UI_SECRET=" in x or "STARS_BROWSER_MCP_TOKEN=" in x
                       for x in docker_args)
        assert a[code_index-1] == "-c"
        assert "UI = secrets.token_urlsafe(48)" in g.RUNTIME_PROBE
        assert "TOKEN = secrets.token_urlsafe(48)" in g.RUNTIME_PROBE
    assert calls[0][calls[0].index("--name")+1]!=calls[1][calls[1].index("--name")+1]

def test_probe_failure_cleans_only_disposable(monkeypatch,tmp_path):
    sec=tmp_path/"security"; sec.mkdir()
    profile=sec/"seccomp_profile.json"; profile.write_text("{}")
    (sec/"startup_guard.py").write_text("SECCOMP = '"+g.digest(profile)+"'\n")
    monkeypatch.setattr(g,"ROOT",tmp_path)
    monkeypatch.setattr(g,"protected",lambda *a,**kw:None)
    monkeypatch.setattr(g,"preflight",lambda *a:None)
    monkeypatch.setattr(g,"image",lambda *a:{"Id":DIG,"Config":{"User":"10001:10001"}})
    calls=[]
    def run(*a,**kw):
        calls.append(a)
        if a[:2]==("docker","run"): raise g.Stop("synthetic failure")
        return ""
    monkeypatch.setattr(g,"run",run)
    with pytest.raises(g.Stop): g.runtime_acceptance(TAG,DIG)
    assert len(calls)==2
    assert calls[1]==("docker","rm","-f",calls[0][calls[0].index("--name")+1])

def test_upgrade_no_plan_creates_draft_never_cutover(monkeypatch,tmp_path):
    monkeypatch.setattr(g,"APPROVALS",tmp_path)
    with patch.object(g,"smoke") as smoke, patch.object(g,"runtime_acceptance") as accept, \
         patch.object(g,"prepare_draft") as draft, patch.object(g,"cutover") as cutover:
        assert g.upgrade("0.7.0-rc3",DIG) is False
        smoke.assert_called_once_with(TAG,DIG)
        accept.assert_called_once_with(TAG,DIG)
        draft.assert_called_once_with("0.7.0-rc3",TAG,DIG)
        cutover.assert_not_called()

def test_draft_cannot_approve_and_does_not_overwrite(monkeypatch,tmp_path):
    sec=tmp_path/"security"; sec.mkdir()
    approvals=sec/"release-approvals"
    monkeypatch.setattr(g,"ROOT",tmp_path)
    monkeypatch.setattr(g,"APPROVALS",approvals)
    monkeypatch.setattr(g,"protected",lambda *a,**kw:None)
    monkeypatch.setattr(g,"container",lambda:{"Config":{"Image":"stars-cloud-browser:0.6.0-local"},"Image":OLD})
    monkeypatch.setattr(g,"image",lambda *a:{"Id":DIG,"Config":{"Labels":{"org.opencontainers.image.revision":"c"*40}}})
    for p in (tmp_path/"compose.yaml",sec/"startup_guard.py",sec/"seccomp_profile.json",tmp_path/".env"):
        p.write_text("synthetic")
    path=g.prepare_draft("0.7.0-rc3",TAG,DIG)
    p=json.loads(path.read_text())
    assert p["approved"] is False
    assert all(v!="passed" for v in p["gates"].values())
    assert p["observations"]["restart_scope"]=="service-process only"
    assert path.stat().st_mode & 0o077 == 0
    assert "checkpoint_sha256" not in p
    with pytest.raises(g.Stop): g.validate_plan(p)
    with pytest.raises(g.Stop): g.prepare_draft("0.7.0-rc3",TAG,DIG)

def test_upgrade_stops_on_failed_probe(monkeypatch,tmp_path):
    monkeypatch.setattr(g,"APPROVALS",tmp_path)
    with patch.object(g,"smoke"), patch.object(g,"runtime_acceptance",side_effect=g.Stop("failure")), \
         patch.object(g,"prepare_draft") as draft, patch.object(g,"cutover") as cutover:
        with pytest.raises(g.Stop): g.upgrade("0.7.0-rc3",DIG)
        draft.assert_not_called(); cutover.assert_not_called()

def test_upgrade_wrong_plan_never_cutover(monkeypatch,tmp_path):
    monkeypatch.setattr(g,"APPROVALS",tmp_path)
    (tmp_path/"0.7.0-rc3.json").write_text("{}")
    with patch.object(g,"smoke"), patch.object(g,"runtime_acceptance"), \
         patch.object(g,"read_record",return_value={"new_tag":TAG,"new_image":OLD}), \
         patch.object(g,"cutover") as cutover:
        with pytest.raises(g.Stop,match="does not match"): g.upgrade("0.7.0-rc3",DIG)
        cutover.assert_not_called()
