# Reviewed local Pillow wheel

Stage the exact artifact specified in `security/pillow-minimal-build.json` here before building Cloud Browser. The Dockerfile requires this file and pip verifies its SHA-256 against the runtime wheel lock. Do not substitute the upstream manylinux binary, which introduces bundled native dependencies. The wheel is retained in the approved local engineering artifact store, not published with this source branch. See `docs/pillow-minimal-build.md` for the build inputs and qualification evidence.
