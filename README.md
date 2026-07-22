# Ansible Automation Connector

The full connector documentation is the README that ships inside the connector package:

**→ [`ansible-automation/README.md`](ansible-automation/README.md)**

That file is the single source of truth (it ships in the bundle and renders in the
FortiSOAR connector store). This root README is intentionally a thin pointer to avoid
keeping two copies in sync.

Executes Ansible playbooks, ad-hoc modules, and roles directly from FortiSOAR playbooks
using [`ansible-runner`](https://ansible.readthedocs.io/projects/runner/), returning
structured per-host and per-task results. Ansible is agentless, so the connector drives
remote hosts over SSH/WinRM without a separate Ansible Automation Platform deployment.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -v
```

The offline unit suite (`tests/test_unit.py`) exercises the pure logic — parameter
coercion, inventory normalization, and playbook-source validation — with the FortiSOAR
runtime framework stubbed. End-to-end results against a live 8.0 appliance (including a
real FortiGate driven via `fortinet.fortios`) are in
[`tests/LIVE_RESULTS.md`](tests/LIVE_RESULTS.md).

## Build

`info.json` is generated to avoid hand-maintaining repetitive field JSON:

```bash
python3 build_info_json.py
tar --exclude='._*' --exclude='__pycache__' -czf ansible-automation.tgz ansible-automation/
```

Tagging `vX.Y.Z` builds the tarball and publishes a GitHub Release (see
`.github/workflows/release.yml`).
