#!/usr/bin/env python3
"""Build an auditable, fail-closed Debian disposition queue from an audit bundle."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from pathlib import Path


def load(path):
    return json.loads(path.read_text())


def fingerprint(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def suite(row):
    if row['status'] != 'open' or row.get('nodsa_reason') == 'ignored':
        return 'A'
    if row.get('nodsa_reason') == 'postponed':
        return 'C'
    if row.get('urgency') == 'unimportant':
        return 'B'
    if row.get('nodsa') and row.get('nodsa_reason') in ('', None):
        return 'C'
    return 'A'


def build(audit):
    summary = load(audit / 'debian-summary.json')
    findings = load(audit / 'debian-findings.json')
    image = load(audit / 'image-inspect.json')
    image_id = image[0]['Id']
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
        raise ValueError('Missing exact image identity')
    sources = set()
    binaries_by_source = {}
    for line in (audit / 'debian-source-map.tsv').read_text().splitlines():
        binary, version, source, source_version = line.split('\t')
        if not all((binary, version, source, source_version)):
            raise ValueError('Incomplete package identity')
        sources.add((source, source_version))
        binaries_by_source.setdefault((source, source_version), []).append({'binary': binary, 'version': version})
    if len(sources) != summary['source_version_pairs'] or len(findings) != summary['unresolved_or_unclassified_pairs']:
        raise ValueError('Audit summary does not reconcile')
    records = []
    keys = set()
    def add(row, kind, group):
        key = (kind, row['source'], row['installed'], row.get('advisory', ''))
        if key in keys or (row['source'], row['installed']) not in sources:
            raise ValueError('Duplicate or unrecognized package record')
        keys.add(key)
        installed_binaries = sorted(binaries_by_source[(row['source'], row['installed'])], key=lambda b: (b['binary'], b['version']))
        records.append({'id': fingerprint({'image_id': image_id, 'kind': kind, 'record': row, 'installed_binaries': installed_binaries}), 'kind': kind, 'suite': group, 'record': row, 'installed_binaries': installed_binaries, 'applicability': 'not_assessed', 'mitigation_status': 'not_assessed', 'review_status': 'pending'})
    for row in findings:
        add(row, 'advisory', suite(row))
    for source, version in summary['source_pairs_without_tracker_record']:
        add({'source': source, 'installed': version}, 'missing_source_record', 'D')
    missing_release = summary.get('advisories_without_release_record')
    if missing_release is not None:
        for row in missing_release:
            add(row, 'missing_release_record', 'D')
    tracker_digest = (audit / 'debian-tracker.sha256').read_text().split()[0]
    if not re.fullmatch(r'[0-9a-f]{64}', tracker_digest):
        raise ValueError('Invalid tracker digest')
    return {'schema': 2, 'image_id': image_id, 'checked_at': summary['checked_at'],
            'tracker_sha256': tracker_digest,
            'source_version_pairs': len(sources), 'release_record_coverage_measured': missing_release is not None,
            'suite_counts': dict(sorted(Counter(r['suite'] for r in records).items())), 'records': records}


def evaluate(queue, reviews, now):
    """Validate explicit, time-limited review evidence; never infer acceptance."""
    if reviews.get('image_id') != queue['image_id']:
        reviews = {}
    decisions = reviews.get('decisions', [])
    indexed = {r['id']: r for r in decisions}
    if len(indexed) != len(decisions):
        raise ValueError('Duplicate review decision')
    unknown = set(indexed) - {r['id'] for r in queue['records']}
    if unknown:
        raise ValueError('Stale or unrecognized decision ID')
    pending = []
    for record in queue['records']:
        record['review_status'] = 'pending'
        record['applicability'] = 'not_assessed'
        record['mitigation_status'] = 'not_assessed'
        record.pop('applicability_evidence', None)
        record.pop('mitigation_evidence', None)
        decision = indexed.get(record['id'], {})
        allowed = ('coverage_verified',) if record['suite'] == 'D' else ('not_affected', 'accepted_residual_risk')
        required = ('reviewer', 'rationale', 'evidence', 'expires_at', 'applicability_evidence', 'mitigation_evidence')
        valid = decision.get('decision') in allowed and all(isinstance(decision.get(k), str) and decision[k].strip() for k in required)
        if valid:
            try:
                expires = datetime.fromisoformat(decision['expires_at'])
                valid = expires.tzinfo is not None and expires > now
            except ValueError:
                valid = False
        if not valid:
            pending.append(record['id'])
        else:
            record['review_status'] = 'documented_review'
            record['applicability'] = decision['decision']
            record['mitigation_status'] = 'documented_not_independently_verified'
            record['applicability_evidence'] = decision['applicability_evidence']
            record['mitigation_evidence'] = decision['mitigation_evidence']
    # Documentation is not proof of approval; this is one gate, not a release authorization.
    blockers = []
    checked = datetime.fromisoformat(queue['checked_at'])
    if checked.tzinfo is None or not timedelta(0) <= now - checked <= timedelta(days=7):
        blockers.append('stale_or_invalid_audit_time')
    if pending:
        blockers.append('pending_or_expired_reviews')
    if not queue['release_record_coverage_measured']:
        blockers.append('missing_release_record_coverage_not_measured')
    return {'pending_count': len(pending), 'blockers': blockers, 'disposition_documentation_complete': not blockers, 'release_eligible': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('audit', type=Path)
    p.add_argument('--reviews', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--require-reviewed', action='store_true')
    args = p.parse_args()
    report = build(args.audit)
    report.update(evaluate(report, load(args.reviews) if args.reviews else {}, datetime.now(timezone.utc)))
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'records'}, indent=2))
    return int(args.require_reviewed and not report['disposition_documentation_complete'])


if __name__ == '__main__':
    raise SystemExit(main())
