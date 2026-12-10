# Minimal Pillow 13.0.0 — candidate

PR #49; PS-065. The official 7,144,542-byte wheel contained bundled Brotli 1.2.0. For JPEG/PNG inspection, avoid this dependency by compiling the verified upstream source without optional native codecs. The custom wheel dynamically links only the distro JPEG, zlib and libc/math/loader libraries. Other staged formats remain available as original bytes, not decoded previews.

## Build and provenance

Use the retained Debian trixie amd64 CPython 3.12 builder identity and inputs in `security/pillow-minimal-build.json`. Verify all input hashes before use. Install matching Debian JPEG/zlib development packages in a separate build image, never the running browser. Install the three pinned Python build-tool wheels offline; do not enable network access for the subsequent compilation. The upstream source archive and tool inputs are available from PyPI. The first two clean compiles without explicit compiler flags produced different hashes. With the recorded `CFLAGS`, `CXXFLAGS`, `SOURCE_DATE_EPOCH`, `PYTHONHASHSEED` and single worker, three clean compiles produced the same 586,746-byte wheel and SHA-256.

Build command inside the retained prepared toolchain:

```sh
python -m pip wheel --no-deps --no-index --no-build-isolation --no-cache-dir \\
  --wheel-dir /out /build/pillow-13.0.0.tar.gz \\
  -C parallel=1 -C jpeg=enable -C zlib=enable \\
  -C tiff=disable -C freetype=disable -C raqm=disable -C lcms=disable \\
  -C webp=disable -C jpeg2000=disable -C imagequant=disable -C xcb=disable -C avif=disable
```

Stage only the matching wheel in `wheelhouse/`. The runtime hash lock and link/feature check reject substitution. The exact wheel passed six isolated CPython 3.12.16 tests (49.9 MP JPEG and PNG, 64 MP RGB and RGBA PNG, two invalid inputs); original hashes unchanged; peak 585,572,352 bytes under 1536 MiB cgroup, zero OOM events. No independent machine replication or complete image release qualification is implied. The initial builder used glibc dev deb13u6; the wheel also passed against the retained deb13u5 runtime. A new production image requires native package and full regression requalification.

## License/security disposition

Pillow MIT-CMU LICENSE is present in the wheel. Distro libjpeg-turbo, zlib, libc and loader notices are owned by their Debian packages; retain their copyright files and corresponding-source information. The source archive is retained. The official binary's bundled Brotli is absent from the custom wheel and from all four Pillow extension link closures. This does not imply the entire browser image is free of Brotli or every advisory. Review the retained exact runtime package versions against Debian security tracker, and complete full-image SBOM/notice closure. See https://security-tracker.debian.org/tracker/source-package/libjpeg-turbo and https://security-tracker.debian.org/tracker/source-package/zlib .

## Remaining gates

Independent host repeat build, complete build input/package closure, full candidate image build and regression, concurrent browser memory-pressure testing and actual MCP/mobile acceptance remain outstanding. Rollback: retain existing running image and previous lock/branch; no production change or migration performed.
