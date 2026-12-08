from scripts import browser_host_health as h
from types import SimpleNamespace
import subprocess


def test_fixed_service_status(monkeypatch):
    def run(args,**kwargs):
        assert args==["systemctl","show","stars-cloud-browser-tunnel.service","-p","ActiveState","-p","SubState","-p","NRestarts"]
        assert kwargs["timeout"]==5
        return SimpleNamespace(stdout="ActiveState=active\nSubState=running\nNRestarts=0\n")
    monkeypatch.setattr(h.subprocess,"run",run)
    assert h.tunnel_status()=={"state":"active","running":True,"restarts":0}


def test_unavailable_does_not_report_healthy(monkeypatch):
    def fail(*args,**kwargs):raise subprocess.TimeoutExpired("systemctl",5)
    monkeypatch.setattr(h.subprocess,"run",fail)
    assert h.tunnel_status()["running"] is None
