#!/usr/bin/env python3
"""Protected interrupted offline release disposition and finalization.

Historical recording and retirement require separate protected approvals.
Retirement preserves exact journal bytes and leaves automatic startup held;
it grants no successor approval or production acceptance.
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
    return persist_bytes(path, (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode())


def persist_bytes(path, data):
    """Durable exclusive publication of independent bytes, not a shared inode."""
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


def validate_finalization(review, observed, history_digest, *, completed=False):
    g.need(review.get("schema") == 1 and review.get("approved") is True
           and review.get("direction") == "retire-interrupted-transaction"
           and review.get("journal_sha256") == observed["journal_sha256"]
           and review.get("observation_sha256") == o.fingerprint(observed)
           and review.get("history_sha256") == history_digest,
           "Specific protected finalization approval required")
    g.need(review.get("external_acceptance") == "unverified"
           and review.get("successor_approved") is False
           and review.get("scheduler_state") == "disabled"
           and review.get("ingress_state") == "quiesced",
           "Incomplete acceptance or maintenance coordination")
    for key in ("reviewer", "evidence_ref", "recovery_evidence_ref",
                "scheduler_evidence_ref", "ingress_evidence_ref"):
        value = review.get(key)
        g.need(isinstance(value, str) and 1 <= len(value.strip()) <= 512,
               "Missing finalization evidence: " + key)
    expires = dt.datetime.fromisoformat(review["expires_at"])
    now = dt.datetime.now(dt.timezone.utc)
    g.need(expires.tzinfo is not None and
           (completed or now < expires <= now + dt.timedelta(hours=24)),
           "Finalization approval expired or too broad")


def read_history(plan_path, journal_digest):
    g.need(isinstance(journal_digest, str) and g.SHA.fullmatch(journal_digest),
           "Invalid historical journal digest")
    path = receipt_path({"journal_sha256": journal_digest})
    g.protected(path)
    g.need(0 < path.stat().st_size <= 131072, "Invalid historical receipt size")
    data = path.read_bytes()
    history = json.loads(data, object_pairs_hook=g.unique_keys)
    observed = history["observation"]
    raw = base64.b64decode(history["historical_journal_base64"], validate=True)
    g.need(history.get("schema") == 1 and history.get("pending_journal_retired") is False
           and observed["journal_sha256"] == sha(raw) == journal_digest
           and observed.get("disposition") == DISPOSITION
           and observed.get("external_acceptance") == "unverified"
           and observed.get("successor_approved") is False
           and observed.get("production_eligible") is False
           and history["historical_plan_sha256"] == g.digest(plan_path),
           "Historical receipt does not match original transaction")
    prior_review = history["review"]
    # Prior review is evidence only: the fresh finalization review authorizes
    # retirement. Check that the original review actually bound this receipt.
    g.need(prior_review.get("approved") is True
           and prior_review.get("direction") == "record-interrupted-disposition"
           and prior_review.get("external_acceptance") == "unverified"
           and prior_review.get("observation_sha256") == o.fingerprint(observed),
           "Historical disposition review mismatch")
    return raw, observed, sha(data)


def finalization_paths(journal_digest, review_digest):
    g.need(g.SHA.fullmatch(journal_digest) and g.SHA.fullmatch(review_digest),
           "Invalid retirement identity")
    return (g.APPROVALS / ("retired-journal-" + journal_digest + ".json"),
            g.APPROVALS / ("retirement-authorization-" + journal_digest + "-" + review_digest + ".json"),
            g.APPROVALS / "successor-startup.hold.json")


def exact_archive(path, raw):
    g.protected(path)
    g.need(path.stat().st_size == len(raw) and path.read_bytes() == raw,
           "Archived journal differs from historical bytes")


def finalize(plan_path, review_path):
    """Retire only the independently reviewed historical transaction.

    Under the shared release lock, persist a startup hold, authorization
    receipt and byte-exact archive before removing the pending name. No
    container, network, configuration or persistent application data is
    modified. A later successor must independently qualify and activate.
    """
    with o.lock():
        plan = g.read_record(plan_path)
        review = g.read_record(review_path)
        raw, observed, history_digest = read_history(plan_path, review.get("journal_sha256"))
        review_digest = g.digest(review_path)
        archive, authorization, hold = finalization_paths(observed["journal_sha256"], review_digest)
        pending = g.pending_path()
        completed = not os.path.lexists(pending)
        validate_finalization(review, observed, history_digest, completed=completed)
        # Deterministic authorization receipt: describes intent, never claims
        # the prior release passed external acceptance or the successor passed.
        auth = {"schema": 1, "kind": "interrupted-retirement-authorization",
                "history_sha256": history_digest, "observation": observed,
                "review": review, "review_sha256": review_digest,
                "successor_approved": False, "external_acceptance": "unverified"}
        hold_record = {"schema": 1, "kind": "successor-acceptance-hold",
                       "journal_sha256": observed["journal_sha256"],
                       "history_sha256": history_digest,
                       "successor_approved": False}
        if completed:
            # Duplicate after committed retirement is read-only, not a new
            # permission. A later transaction with a pending journal cannot
            # enter this branch.
            exact_archive(archive, raw)
            g.protected(authorization)
            g.need(authorization.read_bytes() ==
                   (json.dumps(auth, sort_keys=True, separators=(",", ":")) + "\n").encode(),
                   "Conflicting retirement authorization")
            # A crash after removal but before directory fsync is recoverable.
            g.fsync_directory(pending.parent)
            return False

        current_raw, record = read_pending()
        g.need(current_raw == raw and verify_history(plan, current_raw, record) == observed,
               "Pending transaction differs from reviewed history")
        g.need(input("Type exact historical journal SHA-256 to FINALIZE disposition: ").strip()
               == observed["journal_sha256"], "Cancelled")
        g.need(g.read_record(plan_path) == plan and g.read_record(review_path) == review
               and g.digest(review_path) == review_digest
               and read_history(plan_path, observed["journal_sha256"]) ==
                   (raw, observed, history_digest), "Finalization evidence changed")
        current_raw, record = read_pending()
        g.need(current_raw == raw and verify_history(plan, current_raw, record) == observed,
               "Pending transaction changed")
        validate_finalization(review, observed, history_digest)

        # The hold is durable BEFORE retirement and is not cleared here.
        # Existing scheduler must also remain externally disabled until the
        # journal-aware scheduler has been independently installed/qualified.
        persist_receipt(hold, hold_record)
        persist_receipt(authorization, auth)
        if os.path.lexists(archive):
            exact_archive(archive, raw)
        # Use a separate durable copy, so a pending-record writer cannot
        # mutate archived bytes through a shared inode.
        persist_bytes(archive, raw)
        exact_archive(archive, raw)
        g.fsync_directory(archive.parent)
        g.need(read_pending()[0] == raw, "Pending journal changed before retirement")
        g.need(g.read_record(review_path) == review and g.digest(review_path) == review_digest,
               "Finalization review changed")
        validate_finalization(review, observed, history_digest)
        # Only the exact pending directory entry is retired; its original
        # bytes have been preserved and synced under an exclusive name.
        pending.unlink()
        g.fsync_directory(pending.parent)
        exact_archive(archive, raw)
        g.need(not os.path.lexists(pending), "Pending journal retirement not verified")
        return True


# Successful running-candidate closeout is deliberately independent of the
# interrupted/stopped disposition. It cannot grant stable production status.
RUNNING_GATES = ("phone", "physical_passkey", "tls", "live_mcp",
                 "recovery_review", "stability_24h", "scheduler_review")


def running_observation(plan, raw, record, hold_raw, *, pre_reboot=False):
    o.validate(plan)
    g.need(plan.get("approved") is True and plan.get("activation_approved") is True
           and all(plan.get("gates", {}).get(k) == "passed" for k in g.REQUIRED),
           "Missing historical activation approval")
    g.need(record.get("schema") == 1 and record.get("offline") is True
           and record.get("baseline") == plan["baseline"] and record.get("phase") == PHASE
           and record.get("plan_identity") == o.core_hash(plan)
           and all(record.get(k) == plan[k] for k in
                   ("old_image", "new_image", "checkpoint_id", "checkpoint_sha256"))
           and record.get("staged_boundary_sha256") == plan.get("target_boundary_sha256")
           and record.get("backup_verification", "required") == plan.get("backup_verification", "required")
           and record.get("backup_risk_accepted", False) == plan.get("backup_risk_accepted", False),
           "Running transaction does not match approved activation")
    hold = json.loads(hold_raw, object_pairs_hook=g.unique_keys)
    g.need(hold.get("schema") == 1 and hold.get("kind") == "successor-acceptance-hold"
           and hold.get("successor_approved") is False, "Unexpected startup hold")
    o.checkpoint(plan)
    c = o.staged_candidate(plan, record["candidate_id"])
    state = c["State"]
    g.need(state.get("Running") is True and state.get("Status") == "running"
           and state.get("Health", {}).get("Status") == "healthy"
           and state.get("OOMKilled") is False and not state.get("Paused")
           and not state.get("Restarting") and c.get("RestartCount") == 0
           and c["HostConfig"]["RestartPolicy"]["Name"] == "no",
           "Candidate is not a healthy uninterrupted running instance")
    started = dt.datetime.fromisoformat(state["StartedAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)
    g.need(started.tzinfo is not None and started <= now, "Invalid running instance start time")
    if not pre_reboot:
        g.need(now-started >= dt.timedelta(hours=24),
               "24-hour running observation not yet complete")
    g.need(o.boundary_hash(c) == record["staged_boundary_sha256"],
           "Running candidate boundary changed")
    if plan["baseline"] == "stopped":
        g.need(g.image(plan["old_tag"])["Id"] == plan["old_image"], "Rollback image mismatch")
    o.containment(c)
    g.need(c.get("AppArmorProfile") == "docker-default" and
           g.run("docker", "exec", c["Id"], "cat", "/proc/self/attr/current").strip()
           == "docker-default (enforce)", "Runtime AppArmor enforcement not verified")
    g.need(g.healthy(), "Local application readiness failed")
    # staged_candidate already verifies all persistent-volume attachments
    # against the project inventory. For running closeout the expected
    # candidate must additionally be the sole *running* consumer.
    for mount in c["Mounts"]:
        if mount["Type"] == "volume":
            consumers = set(g.run("docker", "ps", "--no-trunc", "--filter",
                                  "volume="+mount["Name"], "--format", "{{.ID}}").splitlines())
            g.need(consumers == {c["Id"]}, "Running volume consumer mismatch")
    o.compose_check(plan["new_tag"])
    g.run("python3", "security/firewall.py", "--check")
    wrapper = g.ROOT / "security/scheduled_startup.py"
    g.protected(wrapper, private=False)
    return {"schema": 1, "journal_sha256": sha(raw), "hold_sha256": sha(hold_raw),
            "plan_identity": o.core_hash(plan), "candidate_id": c["Id"],
            "candidate_image": c["Image"], "started_at": state["StartedAt"],
            "restart_count": c["RestartCount"], "boundary_sha256": o.boundary_hash(c),
            "checkpoint_sha256": plan["checkpoint_sha256"],
            "configuration_sha256": {n: g.digest(g.ROOT / n) for n in o.CONFIGS},
            "scheduler_wrapper_sha256": g.digest(wrapper),
            "backup_verification": plan.get("backup_verification", "required"),
            "stable_production": False, "reboot_acceptance": "pending",
            **({"qualification_order": "reboot-then-stability",
                "stability_24h": "pending"} if pre_reboot else {})}


def validate_running_review(review, observed, plan_digest, *, completed=False, pre_reboot=False):
    g.need(review.get("schema") == 1 and review.get("approved") is True
           and review.get("direction") == ("prepare-reboot-qualification" if pre_reboot else "finalize-running-candidate")
           and review.get("journal_sha256") == observed["journal_sha256"]
           and review.get("hold_sha256") == observed["hold_sha256"]
           and review.get("activation_plan_sha256") == plan_digest
           and review.get("observation_sha256") == o.fingerprint(observed),
           "Specific running closeout approval required")
    g.need(review.get("external_acceptance") == "passed"
           and review.get("scheduler_state") == "disabled"
           and review.get("ingress_state") == "private-tailnet-verified"
           and review.get("stable_production") is False
           and review.get("reboot_acceptance") == "pending"
           and review.get("backup_verification") == observed["backup_verification"],
           "Missing independent acceptance or invalid production claim")
    if pre_reboot:
        g.need(review.get("qualification_order") == "reboot-then-stability"
               and review.get("stability_24h") == "pending"
               and observed.get("qualification_order") == "reboot-then-stability"
               and observed.get("stability_24h") == "pending",
               "Post-reboot stability must remain pending")
    gates = review.get("gates")
    g.need(isinstance(gates, dict) and set(gates) == set(RUNNING_GATES),
           "Incomplete running closeout gate inventory")
    for name in RUNNING_GATES:
        gate = gates[name]
        expected = "pending" if pre_reboot and name == "stability_24h" else "passed"
        g.need(isinstance(gate, dict) and gate.get("status") == expected
               and isinstance(gate.get("evidence_ref"), str)
               and 1 <= len(gate["evidence_ref"].strip()) <= 512,
               "Independent gate evidence missing: " + name)
    g.need(isinstance(review.get("reviewer"), str) and 1 <= len(review["reviewer"].strip()) <= 512,
           "Missing independent reviewer")
    expires = dt.datetime.fromisoformat(review["expires_at"])
    now = dt.datetime.now(dt.timezone.utc)
    g.need(expires.tzinfo is not None and
           (completed or now < expires <= now + dt.timedelta(hours=24)),
           "Running closeout approval expired or too broad")


def read_hold(path):
    g.protected(path)
    g.need(0 < path.stat().st_size <= 16384, "Invalid startup hold size")
    return path.read_bytes()


def observe_running(plan_path, *, pre_reboot=False):
    with o.lock():
        plan = g.read_record(plan_path)
        raw, record = read_pending()
        hold_raw = read_hold(g.APPROVALS / "successor-startup.hold.json")
        return running_observation(plan, raw, record, hold_raw, pre_reboot=pre_reboot)


def finalize_running(plan_path, review_path, *, pre_reboot=False):
    """Retire only a fully reviewed running candidate's pending journal/hold.

    The scheduler must be independently reviewed and remain disabled; this
    function never enables it, restarts a service, or promotes stable status.
    The hold is removed last, after durable exact archives and authorization.
    A partial retirement resumes only with the same bound evidence.
    """
    with o.lock():
        plan = g.read_record(plan_path)
        review = g.read_record(review_path)
        plan_digest, review_digest = g.digest(plan_path), g.digest(review_path)
        jd, hd = review.get("journal_sha256"), review.get("hold_sha256")
        g.need(isinstance(jd, str) and g.SHA.fullmatch(jd)
               and isinstance(hd, str) and g.SHA.fullmatch(hd), "Invalid closeout identities")
        pending = g.pending_path()
        hold = g.APPROVALS / "successor-startup.hold.json"
        archive = g.APPROVALS / ("accepted-journal-" + jd + ".json")
        hold_archive = g.APPROVALS / ("accepted-hold-" + hd + ".json")
        auth_path = g.APPROVALS / ("running-closeout-" + jd + "-" + review_digest + ".json")

        def read_bound():
            if os.path.lexists(pending):
                raw, record = read_pending()
                g.need(os.path.lexists(hold), "Pending journal without startup hold")
            else:
                g.protected(auth_path)
                raw = read_hold(archive)
                record = json.loads(raw, object_pairs_hook=g.unique_keys)
            hr = read_hold(hold if os.path.lexists(hold) else hold_archive)
            g.need(sha(raw) == jd and sha(hr) == hd, "Closeout journal or hold changed")
            return raw, record, hr

        raw, record, hold_raw = read_bound()
        observed = running_observation(plan, raw, record, hold_raw, pre_reboot=pre_reboot)
        completed = not os.path.lexists(pending) and not os.path.lexists(hold)
        validate_running_review(review, observed, plan_digest, completed=completed, pre_reboot=pre_reboot)
        auth = {"schema": 1, "kind": "running-candidate-closeout",
                "observation": observed, "review": review, "review_sha256": review_digest,
                "activation_plan_sha256": plan_digest,
                "stable_production": False, "reboot_acceptance": "pending",
                **({"qualification_order": "reboot-then-stability",
                    "stability_24h": "pending"} if pre_reboot else {})}
        auth_bytes = (json.dumps(auth, sort_keys=True, separators=(",", ":")) + "\n").encode()
        if not os.path.lexists(pending):
            exact_archive(archive, raw)
            exact_archive(hold_archive, hold_raw)
            exact_archive(auth_path, auth_bytes)
            if completed:
                g.fsync_directory(pending.parent)
                return False

        def recheck():
            g.need(g.digest(plan_path) == plan_digest and g.digest(review_path) == review_digest
                   and g.read_record(plan_path) == plan and g.read_record(review_path) == review,
                   "Closeout approval changed")
            current_raw, current_record, current_hold = read_bound()
            g.need((current_raw, current_record, current_hold) == (raw, record, hold_raw)
                   and running_observation(plan, current_raw, current_record, current_hold,
                                           pre_reboot=pre_reboot) == observed,
                   "Running closeout state changed")
            validate_running_review(review, observed, plan_digest, pre_reboot=pre_reboot)

        g.need(input("Type exact running journal SHA-256 to FINALIZE candidate: ").strip()
               == jd, "Cancelled")
        recheck()
        persist_bytes(archive, raw)
        persist_bytes(hold_archive, hold_raw)
        persist_bytes(auth_path, auth_bytes)
        recheck()
        exact_archive(archive, raw)
        exact_archive(hold_archive, hold_raw)
        exact_archive(auth_path, auth_bytes)
        if os.path.lexists(pending):
            g.need(read_pending()[0] == raw, "Pending journal changed")
            pending.unlink()
            g.fsync_directory(pending.parent)
        # Keep the hold until the archived receipt and pending retirement are
        # durable. Revalidate even on a resumed partially committed closeout.
        recheck()
        g.need(not os.path.lexists(pending) and read_hold(hold) == hold_raw,
               "Unexpected maintenance state")
        hold.unlink()
        g.fsync_directory(hold.parent)
        g.need(not os.path.lexists(pending) and not os.path.lexists(hold),
               "Running closeout retirement not verified")
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("observe", "record", "finalize", "observe-running", "finalize-running",
                                         "observe-pre-reboot", "prepare-reboot"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    try:
        g.need(os.geteuid() == 0, "Run through authorized root administration")
        if args.mode == "observe":
            print(json.dumps(observe(args.plan), sort_keys=True))
        elif args.mode in ("observe-running", "observe-pre-reboot"):
            print(json.dumps(observe_running(args.plan, pre_reboot=args.mode=="observe-pre-reboot"), sort_keys=True))
        elif args.mode in ("finalize-running", "prepare-reboot"):
            g.need(args.review is not None, "Specific running closeout approval required")
            created = finalize_running(args.plan, args.review, pre_reboot=args.mode=="prepare-reboot")
            print("Running candidate closeout recorded." if created else "Running candidate already closed out.")
            print("Scheduler remains disabled; separate restart/reboot acceptance required. Not stable production.")
            if args.mode=="prepare-reboot":
                print("24-hour stability remains pending and begins after verified reboot recovery.")
        elif args.mode == "finalize":
            g.need(args.review is not None, "Specific finalization review required")
            created = finalize(args.plan, args.review)
            print("Historical journal retired." if created else "Historical journal already retired.")
            print("Stopped baseline retained; startup held and successor qualification required.")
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
