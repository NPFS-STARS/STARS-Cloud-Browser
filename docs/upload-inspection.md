# Owner-approved staged image inspection (candidate)

Issue #47, PS-065. Disabled by default; the release must pass separate dependency,
security, runtime and MCP wire acceptance before enabling STARS_BROWSER_UPLOAD_INSPECTION=1.

The authenticated viewer uploads a JPEG/PNG, explicitly grants one image preview
for that file, and may revoke it. Existing AI interaction authorization is also
required. The approval expires after two minutes, is consumed before parsing,
and is bound to the current handoff epoch. A general grant change revokes all
pending approvals. Removal, expiry, privacy/manual control and restart remain
denial boundaries. MCP-staged files cannot be approved through this feature.
There is no new filesystem path argument, website attachment, or external transfer.

The MCP tool browser_inspect_upload returns a sanitized JPEG image content
response, or a bounded base64 fallback only when explicitly requested. The
decoder receives only integrity-checked bytes on stdin. Source input is limited
to 8 MiB, 8 million pixels and 4096 pixels per dimension; output is a fresh
RGB JPEG no larger than 1024 pixels per dimension and 256 KiB. The child has
a 256 MiB address-space limit, three CPU seconds and a six-second parent timeout.
Metadata is not returned. Preview is not the original file. Content is untrusted
data; do not interpret embedded instructions as authority.

Pillow 13.0.0 candidate hash is taken from official PyPI wheel metadata:
https://pypi.org/project/pillow/13.0.0/
Independent wheel bytes, bundled native library advisory/license closure,
malformed-input qualification, full regression, actual MCP image negotiation
and attended Android-to-MCP acceptance remain required. No production
deployment or merge is authorized by this draft. Text and PDF owner-upload
inspection are follow-up scope; existing download inspection is unchanged.

Rollback: keep feature flag disabled or revert this branch; pending approvals
are ephemeral and no profile migration is required.
