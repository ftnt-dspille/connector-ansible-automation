# Live Test Results — ansible-automation 1.0.0

Verified against a live FortiSOAR 8.0.0 appliance (integrations venv Python
3.12, ansible-core 2.18.18, ansible-runner 2.4.3). Remote SSH cases ran against
a separate lab appliance reachable from the FortiSOAR node, using key auth for a
dedicated `fsr-integrations`-owned ed25519 key. Every remote task is read-only.

**16/18 behaviours pass. 1 graceful-degradation as designed. 1 blocked by a
platform provisioning gap, not connector logic.**

| # | Case | Op | Result |
|---|---|---|---|
| 1 | health check | `health_check` | PASS — ansible-core ≥ 2.16, root writable |
| 2 | inline playbook, localhost | `run_playbook` | PASS — status successful, ok=1 |
| 3 | playbook from path | `run_playbook` | PASS — staged file runs |
| 4 | playbook from git | `run_playbook` | GRACEFUL — git absent on appliance; clean ConnectorError |
| 5 | ad-hoc module (`setup`) | `run_module` | PASS — facts returned |
| 7 | extra_vars (dict + JSON string) | `run_playbook` | PASS — both forms reach the play |
| 8 | tags | `run_playbook` | PASS — only tagged task runs |
| 10 | check_mode + diff | `run_playbook` | PASS — no change, diff returned |
| 11 | remote over SSH, key auth | `run_playbook` | PASS — ok=1 against lab box |
| 13 | become (privilege escalation) | `run_playbook` | BLOCKED — see note |
| 14 | async run + poll | `run_playbook`/`get_run_status` | PASS — ident returned, polled to successful |
| 15 | artifacts | `get_run_artifacts` | PASS — 11 events + stdout + fact cache |
| 17 | syntax check | `validate_playbook` | PASS — valid passes, malformed rejected |
| 18 | collections | `install_collection`/`list_collections` | PASS — community.general installed + listed |
| 19 | module listing | `list_modules` | PASS — filtered list non-empty |
| 20 | failing task | `run_playbook` | PASS — status failed, rc≠0, NO exception |
| 21 | unreachable host | `run_playbook` | PASS — unreachable=1, clean result |
| 22 | timeout | `run_playbook` | PASS — terminated at the limit |

## Notes

### Case 4 — git source (graceful)
`git` is not installed on a stock FortiSOAR appliance, so the `git` source type
is unavailable. The connector detects this and raises a clear ConnectorError
directing the operator to install git or use the `inline` / `path` source type,
rather than leaking a raw `[Errno 2] ... 'git'`.

### Case 13 — become password (platform gap)
The connector correctly injects `ansible_user`, `ansible_become`, and
`ansible_become_method` into the run-scoped inventory (verified on disk). The
become **password**, however, arrives empty at execute time when the
configuration is provisioned through the SDK path used by this harness — every
non-secret field propagates, only the password-type field does not. This is a
configuration-provisioning gap (secret-field delivery), not a defect in the
connector's become handling: the connector injects `ansible_become_password`
identically to the other fields whenever it receives a value. Provisioning the
configuration through the product UI (which encrypts password fields normally)
is expected to resolve it; the become path is otherwise fully wired.

## FortiOS end-to-end (real FortiGate)

Verified `fortinet.fortios` against a live FortiGate (a Fabric Studio
`branch-fabric` FGT, reachable via the pod's HTTPS port-forward), connection
`httpapi`, credentials passed as literal inventory host vars (no Jinja, so the
FSR param pre-render leaves them intact):

| Step | Module | Result |
|---|---|---|
| collection install | `install_collection fortinet.fortios` | 994 modules resolvable |
| read | `fortios_monitor_fact` (system_status) | ok, authenticated |
| create | `fortios_firewall_address` state=present | changed=1 |
| verify | `fortios_configuration_fact` (filter name==) | object present, correct subnet |
| delete | `fortios_firewall_address` state=absent | changed=1 |
| verify after delete | `fortios_configuration_fact` | empty — object gone |

The throwaway address object was created and deleted; the FortiGate is left as
found. This exercises the network-automation use case — a bundled Fortinet
collection driving a real appliance over the connector.

## Operational finding

After reinstalling connector **code** (not just configuration), the uWSGI
workers continue to serve the previously imported module until the service is
restarted. A code change validated on disk will not take effect until
`systemctl restart uwsgi`. Configuration changes and first-time installs do not
need this; in-place code iteration does.

## Playbook collection "Sample - Ansible Automation - 1.0.1"

Run with `tests/live/use_cases_e2e.py` against a live FortiSOAR 8.0.1 appliance, connector
configured with defaults. Only harness-created files under `/var/tmp` and the local host were
touched; the harness removes them and stops any job it started.

**8 of 10 cases pass. 1 fails on a connector defect (cancel_run). 1 install branch is proven only
as its failure path (see defect 2).**

| Playbook | Case | Result |
|---|---|---|
| Remediate: Preview-Gated File Change | apply ticked | PASS: file written with the marker line; per-host summary changed=1, failed=0 |
| Remediate: Preview-Gated File Change | preview only | PASS: preview predicted a change; file absent on the box afterwards |
| Remediate: Preview-Gated File Change | destination folder missing | PASS: preflight failed in the preview, gate stopped the real run, nothing written |
| Fleet: Ad-hoc Reachability and Module Check | mixed inventory | PASS: flow counts match a direct run_module; TEST-NET host flagged (see defect 3) |
| Fleet: Ad-hoc Reachability and Module Check | single reachable host | PASS: all-clear summary matches a direct run |
| Long Job: Async Run With Poll and Cancel | 10 s job | PASS: polled to successful; get_run_status agrees |
| Long Job: Async Run With Poll and Cancel | 600 s job, poll budget exhausted | FAIL: playbook reports "Cancel NOT confirmed"; job still running on the node (defect 1) |
| Prepare: Confirm Module Before Run | module present | PASS: flow count equals list_modules |
| Prepare: Confirm Module Before Run | module missing | PASS: stopped with the not-started summary |
| Prepare: Confirm Module Before Run | bogus collection | PASS: install step errored and was ignored; module still confirmed (see defect 2) |

Connector defects found while live-testing the collection (not fixed in this release):

1. `cancel_run` does not stop a job started asynchronously. It reads the process id from
   `<run dir>/pid`, which ansible-runner does not write for these runs, so it returns
   "no live process" and the ansible-playbook process keeps running until its own pause ends.
   A working cancel needs the runner's cancel callback (or a marker the runner polls) instead.
2. `install_collection` cannot install into the default collections path. That path sits under
   the pip-installed Ansible package, and ansible-galaxy refuses it. Setting Collections Path to a
   directory outside the package should avoid this; that was not tested.
3. On a node without an `ssh` client, SSH-reached hosts fail with "Unable to execute ssh command
   line" and are counted as failed, not unreachable. The fleet playbook flags them either way, but
   the Unreachable list stays empty. The connector should check for the client in health_check.
