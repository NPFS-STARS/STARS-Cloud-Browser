# Guided installer inputs — v0.9.1

Reuse the previously qualified compact host approach: Ubuntu 26.04.1 LTS amd64 (resolute), the historical Ubuntu cloud image `ubuntu-26.04-cloudimg-amd64-20261129.img`, and cloud-init NoCloud. The previous recovery VM used 2 vCPU, 4 GiB RAM and a 40 GiB dynamic disk. These are historical host choices, not a new certification of that OS artifact. Obtain its exact trusted checksum independently, check support/security status and qualify the host anew. The browser container remains the separately reviewed Debian-based artifact. Do not reinstall the OS on an upgrade.

From a trusted, reviewed source checkout, collect non-secret inputs once:
```sh
python3 scripts/install_inputs.py new --output ./install-inputs.json
```
Choose absent, healthy or stopped according to independently observed readiness. Select the reviewed release identity, local verified image or bundle, checkpoint identifier and protected approval filenames. Fresh installs also record the selected historical cloud image and independently reviewed digest. No tokens, passwords, SSH private keys, profile data or approval flags are accepted. Installation-specific authentication is provisioned through the existing protected local setup procedure. Keep the input file private and do not commit it. An existing file is never overwritten.

To render a single stage with the saved variables:
```sh
python3 scripts/install_inputs.py show --inputs ./install-inputs.json --phase readiness
python3 scripts/install_inputs.py show --inputs ./install-inputs.json --phase preflight
```
Available phases: readiness, preflight, prepare, activate, observe, closeout, journal; healthy also has review; absent/stopped also have draft and stage; absent alone has host-packages for the [minimal host provisioning inventory](INSTALL_HOST.md). The package helper only proposes a simulation and reports missing prerequisites. Each call prints exactly one shell-quoted command for operator review. It never runs the command. The underlying installer validates actual baseline, exact image, recovery records, protected approvals and transaction state. The questionnaire cannot manufacture acceptance, turn a failed test into a pass, create credentials or start the browser. See INSTALL_FROM_EMPTY_OR_UPGRADE.md and INSTALL_STAGES.md for the mandatory intervening stop points. Actual clean-host provision, installation, upgrade and recovery acceptance remain unqualified.

For an absent baseline, the questionnaire also accepts the exact DNS hostname (defaults to localhost for a local draft). See [local preparation](INSTALL_HOST.md#reviewed-local-preparation) for the optional single command that performs the separately approved missing-package install and creates an unapproved configuration draft. It never runs staging or activation.
