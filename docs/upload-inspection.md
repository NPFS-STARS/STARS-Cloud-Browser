# Shared AI workspace file inspection (candidate)

Issue #47, PS-065. Owner direction supersedes the initial per-file approval
design. Ready staged uploads and downloads are part of the AI browser workspace.
Existing authorized unattended AI access or an active interaction grant permits
inspection immediately and repeatedly; no per-file approval, one-shot token or
additional expiry is imposed. Existing private human-control, secure-session,
authentication, revocation, staging lifetime and filesystem boundaries remain.

The MCP tool browser_inspect_upload produces a sanitized JPEG image response,
with an explicit base64 fallback. browser_read_staged_file reads original bytes
of any ready staged file in 256 KiB chunks, including non-image formats. No
original image is resized or replaced in staging. Decoding is separate from
file access; unsupported image formats remain readable as original bytes.

Source images: JPEG/PNG, up to 64 million pixels and 16384 pixels per
dimension. Input transfer limit is 64 MiB per file, with the existing 64 MiB
aggregate staging budget and single concurrent HTTP upload. Preview is at
most 2048 pixels per dimension and 768 KiB. The decoder uses an 896 MiB
virtual address-space ceiling, eight CPU seconds and 15-second parent timeout.
JPEG reduced-resolution decoding is preferred. Large PNGs use staged integer reduction; alpha images reduce in aligned strips rather than allocating a second full-resolution image. Input pipe writes are bounded to 256 KiB. The existing 1536 MiB service memory ceiling remains unchanged. The worker is not a general
file execution facility. Image preview can be disabled through
STARS_BROWSER_UPLOAD_INSPECTION=0 without removing original file reads.

The reviewed minimal Pillow 13.0.0 wheel replaces the upstream binary; see
pillow-minimal-build.md and security/pillow-minimal-build.json. Exact wheel
and 64 MP decoder qualification passed in isolation. Full candidate native
package/notice review, concurrent large upload/browser memory pressure, privacy
regression, wire negotiation and attended Android acceptance remain required.
No live change is implied.
Rollback: revert the branch or disable image previews; no migration is required.
