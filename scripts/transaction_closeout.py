#!/usr/bin/env python3
"""Review-only interrupted offline release evidence and durable historical receipt.

This module deliberately does not retire the pending journal or grant successor
approval. A separately authorized administrator must complete the protected
transaction disposition; the existing release gates remain in force.
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile

try:
    from . import offline_release as o
except ImportError:
    import offline_release as o
g = o.g

PHASE = "local-checks-passed-external-acceptance-pending"
DISPOSITION = "interrupted-release-verified-stopped-baseline"


def read_pending():
    path = g.pending_path()
    g.protected(path)
    g.need(0 < path.stat().st_size <= 16384, "Invalid journal size")
    raw = path.read_bytes()
    record = json.loads(raw, object_pairs_hook=g.unique_keys)
    g.need(isinstance(record, dict), "Invalid journal")
    return raw, record


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def verify_history(plan, raw, record):
    # Historical approval is evidence, not a live permission. In particular,
    # do not use the activation validator to revive an expired approval.
    o.validate(plan)
    g.need(plan.get("approved") is True and plan.get("activation_approved") is True
           and plan["baseline"] == "stopped", "Missing historical activation approval")
    g.need(record.get("schema") == 1 and record.get("offline") is True
           and record.get("baseline") == "stopped" and record.get("phase") == PHASE,
           "Unsupported historical transaction state")
    g.need(record.get("plan_identity") == o.core_hash(plan)
           and all(record.get(k) == plan[k] for k in
                   ("old_image", "new_image", "checkpoint_id", "checkpoint_sha256"))
           and record.get("staged_boundary_sha256") == plan.get("target_boundary_sha256")
           and record.get("backup_verification", "required") ==
               plan.get("backup_verification", "required")
           and record.get("backup_risk_accepted", False) == plan.get("backup_risk_accepted", False),
           "Historical approval/journal mismatch")
    o.checkpoint(plan)
    c = o.staged_candidate(plan, record["candidate_id"])
    g.need(o.stopped(c) and c["State"]["Status"] == "exited"
           and bool(c["State"].get("StartedAt"))
           and c["State"]["StartedAt"] != "0001-01-01T00:00:00Z",
           "Previously started candidate must be stopped")
    g.need(o.boundary_hash(c) == record["staged_boundary_sha256"],
           "Historical container boundary changed")
    g.need(g.image(plan["old_tag"])["Id"] == plan["old_image"], "Rollback image mismatch")
    g.exclusive_profile(c)
    o.compose_check(plan["new_tag"])
    g.run("python3", "security/firewall.py", "--check")
    return {
        "schema": 1, "disposition": DISPOSITION, "journal_sha256": sha(raw),
        "prior_phase": PHASE, "plan_identity": o.core_hash(plan),
        "candidate_id": c["Id"], "candidate_image": c["Image"],
        "boundary_sha256": o.boundary_hash(c),
        "checkpoint_id": plan["checkpoint_id"],
        "checkpoint_sha256": plan["checkpoint_sha256"],
        "configuration_sha256": {n: g.digest(g.ROOT / n) for n in o.CONFIGS},
        "external_acceptance": "unverified",
        "backup_verification": plan.get("backup_verification", "required"),
        "successor_approved": False, "production_eligible": False,
    }


def validate_review(review, observed, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    g.need(review.get("schema") == 1 and review.get("approved") is True
           and review.get("direction") == "record-interrupted-disposition",
           "Fresh protected disposition review required")
    g.need(review.get("observation_sha256") == o.fingerprint(observed),
           "Review does not bind current observation")
    g.need(review.get("external_acceptance") == "unverified",
           "Cannot promote incomplete external acceptance")
    expires = dt.datetime.fromisoformat(review["expires_at"])
    g.need(expires.tzinfo is not None and now < expires <= now + dt.timedelta(hours=24),
           "Disposition review expired or too broad")
    for key in ("reviewer", "evidence_ref", "recovery_evidence_ref", "scheduler_evidence_ref",
                "ingress_evidence_ref"):
        value = review.get(key)
        g.need(isinstance(value, str) and 1 <= len(value.strip()) <= 512,
               "Missing independent review evidence: " + key)
    # The root-protected file is a record of externally authorized review,
    # not authentication of a person by a self-asserted reviewer name.
    return True


def receipt_path(observed):
    return g.APPROVALS / ("interrupted-history-" + observed["journal_sha256"] + ".json")


def persist_receipt(path, receipt):
    """Publish immutable-by-convention evidence without replacing prior records.

    The pending journal is not removed. If interrupted before publication it
    remains the authoritative record; if interrupted afterward both records
    exist. A repeated identical receipt is a read-only success.
    """
    data = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if os.path.lexists(path):
        g.protected(path)
        g.need(path.stat().st_size == len(data) and path.read_bytes() == data,
               "Conflicting historical receipt")
        # A previous process may have stopped after linking but before its
        # directory fsync. Re-establish durable publication on identical retry.
        g.fsync_directory(path.parent)
        return False
    fd, name = tempfile.mkstemp(prefix=".interrupted-receipt-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        # Same-filesystem exclusive publication; never overwrite history.
        os.link(temp, path, follow_symlinks=False)
        g.fsync_directory(path.parent)
        g.protected(path)
        g.need(path.read_bytes() == data, "Historical receipt readback failed")
        return True
    finally:
        temp.unlink(missing_ok=True)
        g.fsync_directory(path.parent)


def observe(plan_path):
    with o.lock():
        plan = g.read_record(plan_path)
        raw, record = read_pending()
        return verify_history(plan, raw, record)


def record_disposition(plan_path, review_path):
    with o.lock():
        plan = g.read_record(plan_path)
        review = g.read_record(review_path)
        raw, record = read_pending()
        observed = verify_history(plan, raw, record)
        validate_review(review, observed)
        g.need(input("Type exact historical journal SHA-256 to RECORD disposition: ").strip()
               == observed["journal_sha256"], "Cancelled")
        g.need(g.read_record(plan_path) == plan and g.read_record(review_path) == review,
               "Historical plan or review changed")
        current_raw, current = read_pending()
        g.need(current_raw == raw and verify_history(plan, current_raw, current) == observed,
               "Historical transaction changed")
        validate_review(review, observed)
        receipt = {"schema": 1, "observation": observed,
                   "historical_journal_base64": base64.b64encode(raw).decode("ascii"),
                   "historical_plan_sha256": g.digest(plan_path),
                   "review_sha256": g.digest(review_path),
                   "review": review, "pending_journal_retired": False}
        created = persist_receipt(receipt_path(observed), receipt)
        g.need(read_pending()[0] == raw, "Pending journal changed")
        return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("observe", "record"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    try:
        g.need(os.geteuid() == 0, "Run through authorized root administration")
        if args.mode == "observe":
            print(json.dumps(observe(args.plan), sort_keys=True))
        else:
            g.need(args.review is not None, "Specific disposition review required")
            created = record_disposition(args.plan, args.review)
            print("Historical evidence recorded." if created else "Historical evidence already recorded.")
            print("Pending journal retained; successor deployment still requires protected closeout.")
    except (g.Stop, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as exc:
        print("STOP: " + (str(exc) if isinstance(exc, g.Stop) else type(exc).__name__))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
