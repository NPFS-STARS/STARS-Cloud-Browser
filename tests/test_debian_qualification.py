"""Qualification evidence tests: absence is not automatic clearance."""
import json
from datetime import datetime, timedelta, timezone

from scripts.check_minimal_packages import check, REQUIRED
from scripts.check_debian_dispositions import build, evaluate


def test_minimal_package_inventory():
    inventory = "\n".join(f"{name}\t1" for name in REQUIRED)
    assert check(inventory)["required_missing"] == []
    assert check(inventory + "\nlibcups2t64:amd64\t1")["forbidden_installed"] == []
    assert check(inventory + "\ncups-daemon\t1\nsystemd\t1")["forbidden_installed"] == ["cups-daemon", "systemd"]


def test_disposition_binds_installed_binaries_and_requires_mitigation(tmp_path):
    now = datetime.now(timezone.utc)
    image_id = "sha256:" + "a" * 64
    files = {
        "debian-summary.json": {
            "source_version_pairs": 1,
            "unresolved_or_unclassified_pairs": 1,
            "source_pairs_without_tracker_record": [],
            "advisories_without_release_record": [],
            "checked_at": now.isoformat(),
        },
        "debian-findings.json": [{"source": "fixture", "installed": "1",
                                  "advisory": "fixture-advisory", "status": "open"}],
        "image-inspect.json": [{"Id": image_id}],
    }
    for name, data in files.items():
        (tmp_path / name).write_text(json.dumps(data))
    (tmp_path / "debian-source-map.tsv").write_text("fixture-client\t1\tfixture\t1\n")
    (tmp_path / "debian-tracker.sha256").write_text("b" * 64 + " tracker\n")
    queue = build(tmp_path)
    record = queue["records"][0]
    assert record["installed_binaries"] == [{"binary": "fixture-client", "version": "1"}]
    decision = {"id": record["id"], "decision": "not_affected",
                "reviewer": "test reviewer", "rationale": "synthetic",
                "evidence": "synthetic", "expires_at": (now + timedelta(days=1)).isoformat()}
    reviews = {"image_id": image_id, "decisions": [decision]}
    assert evaluate(queue, reviews, now)["pending_count"] == 1
    decision.update(applicability_evidence="synthetic binary evidence", mitigation_evidence="synthetic review evidence")
    assert evaluate(queue, reviews, now)["pending_count"] == 0
    assert evaluate(queue, reviews, now)["release_eligible"] is False
    assert evaluate(queue, {"image_id": "sha256:" + "c" * 64}, now)["pending_count"] == 1
    (tmp_path / "debian-source-map.tsv").write_text("fixture-daemon\t1\tfixture\t1\n")
    assert build(tmp_path)["records"][0]["id"] != record["id"]
