# Installation and independent recovery preflight

Use this checklist for a fresh installation or a disposable recovery host. For an existing production installation, the protected stopped/absent or healthy release path remains authoritative: [OFFLINE_RELEASE.md](OFFLINE_RELEASE.md) and [SETUP_AND_SECURITY.md](SETUP_AND_SECURITY.md). This checklist neither approves a release nor changes a historical transaction.

## 1. Verify host and exact artifact

Run each command separately on mobile terminals that cannot paste multiple lines. Establish the expected host identity, free disk and memory, authorized Docker access, advertised security options and CPU count. Use the existing authorized sudo path where required. Do not alter the Docker socket permissions or enroll extra users merely to run a diagnostic.

Use the existing read-only recovery host preflight, from a trusted reviewed source tree:

```sh
sudo python3 security/recovery_host_preflight.py
```

If Docker reports fewer than 1.25 CPUs, use the recommended ceiling for the disposable host only. The reviewed recovery portability overlay exists for constrained recovery hosts; it does not override the sandbox. An advertised security option does not demonstrate effective confinement.

Pin the archive against its independently reviewed outer digest and all inner checksums before importing. Confirm the image identity and source revision after import. A tag is not provenance. Docker image-store formats may report a manifest digest or config digest; establish which one is in use against the verified archive, rather than accepting an arbitrary mismatch. Preserve previous images, and do not use an unverified partial download.

## 2. Canonical disposable smoke

Use the exact locally verified image ID and the reviewed, protected seccomp file from the same release's source tree. Check its hash against reviewed release evidence first. Replace the two placeholders below, and replace 1.25 only if the host preflight requires a lower recovery-host ceiling. This command is intentionally one physical line. It does not bind host directories, publish ports, use real credentials or access a production profile.

```sh
sudo docker run --rm --pull=never --network none --read-only --init --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges:true --security-opt seccomp=/ABSOLUTE/REVIEWED/seccomp_profile.json --pids-limit 256 --memory 1536m --cpus 1.25 --shm-size 256m --env STARS_BROWSER_CHROMIUM_SANDBOX=1 --env STARS_BROWSER_RENDER_MODE=headless --env STARS_BROWSER_UNATTENDED_AI=0 --tmpfs /tmp:size=192m,mode=1777,nosuid,nodev --tmpfs /data/profile:size=128m,uid=10001,gid=10001,mode=0700,nosuid,nodev --tmpfs /data/passkeys:size=16m,uid=10001,gid=10001,mode=0700,nosuid,nodev --tmpfs /home/browser/.cache:size=64m,uid=10001,gid=10001,mode=0700,nosuid,nodev --entrypoint python VERIFIED_IMAGE_ID -m browser_control.diag
```

For graphical smoke, use the separate command below. Setting graphical mode alone does not start Xvfb: invoking the diagnostic directly bypasses the application entrypoint's local X display supervisor. The wrapper creates an authenticated, non-TCP X display and cleans up after the client exits.

```sh
sudo docker run --rm --pull=never --network none --read-only --init --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges:true --security-opt seccomp=/ABSOLUTE/REVIEWED/seccomp_profile.json --pids-limit 256 --memory 1536m --cpus 1.25 --shm-size 256m --env STARS_BROWSER_CHROMIUM_SANDBOX=1 --env STARS_BROWSER_RENDER_MODE=graphical --env STARS_BROWSER_UNATTENDED_AI=0 --tmpfs /tmp:size=192m,mode=1777,nosuid,nodev --tmpfs /data/profile:size=128m,uid=10001,gid=10001,mode=0700,nosuid,nodev --tmpfs /data/passkeys:size=16m,uid=10001,gid=10001,mode=0700,nosuid,nodev --tmpfs /home/browser/.cache:size=64m,uid=10001,gid=10001,mode=0700,nosuid,nodev --entrypoint /usr/bin/xvfb-run VERIFIED_IMAGE_ID -a -s "-screen 0 1280x900x24 -nolisten tcp" python -m browser_control.diag
```

Require both exit status zero and `STARS_BROWSER_CHROMIUM_SMOKE_OK`. The module checks blank-page startup and JPEG capture. Use the existing full isolated runtime acceptance in the protected release helpers for both graphical and headless modes; do not treat this smoke as a substitute. Check effective AppArmor enforcement, seccomp mode, non-root UID, zero effective capabilities and no-new-privileges independently. Stop on an AppArmor namespace denial; never switch to unconfined mode or disable Chromium sandboxing.

The image's default `XDG_CONFIG_HOME=/data/profile/.config` and `XDG_CACHE_HOME=/home/browser/.cache` require writable parent mounts. A bare `chromium --dump-dom` test on a read-only root omits application lifecycle and may fail at Crashpad before sandbox qualification. Keep the generic image free of baked machine identity; do not copy a host machine ID into an image to silence D-Bus warnings.

## 3. Restore rehearsal and application readiness

A disposable empty-profile smoke is not data recovery. Use the separately reviewed restore procedure and protected backup transport, verify hashes and metadata before starting, ensure exclusive access, and preserve the source archive. Use synthetic credentials for test-only probes; do not export real passkeys through an unapproved path. Do not expose recovery ports.

Match the production entrypoint and health endpoint. Allow a bounded startup window consistent with the configured 90-second health start period; verify `ready: true`. Separate interpreter/HTTP probe failure from browser startup failure. Record exact exit status, time to readiness, controlled shutdown and cleanup. Check for stale Chromium SingletonCookie, SingletonLock and SingletonSocket entries only in a disposable restored copy. Remove only the known transient symlinks after exclusive ownership and absence of the former process are verified. Never delete them from the original archive or live profile as an automatic repair.

A recovery rehearsal must distinguish local restored state, independent host execution, actual passkey authentication, host reboot and independently reviewed rollback. Forward-only release intent does not waive evidence or approval requirements.

## 4. Production installation and restart

Follow the existing release helper and firewall-first procedure. The current release template uses 1536 MiB memory, 256 PIDs, 256 MiB shared memory, a 55-second stop grace period and 90-second health start period. Changes to an existing installation require the exact reviewed migration; do not replace configuration wholesale. Keep ingress quiesced and scheduler disabled during maintenance. Verify the firewall and exact staged boundary before activation. Maintain the protected historical journal and successor startup hold until their separately authorized disposition.

For the optional tunnel, compare the installed unit with the reviewed staged template and verify readiness prerequisites and runtime behavior. A source template is not proof that a previously installed unit was updated. Do not weaken service confinement or increase privilege as a troubleshooting shortcut.

## 5. Evidence and known limitations

Historical recovery testing observed writable XDG paths and a host-appropriate CPU limit resolving initial Crashpad/CPU errors, followed by a distinct AppArmor namespace denial on a different host. The Ubuntu recovery host subsequently passed owner-reported graphical Chromium/Chrome and confinement tests. In the current release, the exact successor archive was imported on an independent host and its image identity and basic confinement were confirmed by the operator. The bare Chromium smoke then reproduced the Crashpad error. The operator subsequently verified the source-pinned seccomp file SHA-256 `05f1eb585f560ad4c1301b1be3e3fd560bf77c59b6abaee65cb53697767f8ee5` and reported `STARS_BROWSER_CHROMIUM_SMOKE_OK` for both headless and graphical modes on the exact candidate `sha256:bf5fb6279f1a6de129fef0458906805024756d3a0d1c1a876b5ab25eed8c8c34` (revision `38d3193b311e8d1a8515992bba6cf2914cb146e4`). Direct graphical invocation without Xvfb first failed with `Graphical backend requires a local X display`; the corrected `xvfb-run` invocation passed. The DSA deprecation warning is separate from that failure. These are operator-reported disposable smoke results from 2026-12-08, with the CPU flag omitted; the explicit CPU ceiling shown above follows the reviewed release profile, but was not part of these VM commands. Raw exit statuses were not captured. No full application recovery or production gate is promoted by these observations.

A separate local restore became ready after transient singleton cleanup in scratch storage and a longer readiness window; the sole cause has not been isolated. These observations do not establish full production recovery, real passkey login, live ingress acceptance or restart qualification. Record new host results in PS-065 and keep workarounds separate from verified permanent fixes.
