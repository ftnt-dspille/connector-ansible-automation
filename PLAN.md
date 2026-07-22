# Plan: FortiSOAR Ansible Connector

Custom FortiSOAR connector that executes Ansible playbooks and ad-hoc modules
from a playbook step, via `ansible-runner`, inside the integrations venv.

Target appliance: FSR GA 8.0.0 (`cyops-workflow-8.0.0-6034.el9`), instance `159`.

## 0. Why this exists

FortiSOAR bundles `ansible` 7.4.0 / `ansible-core` 2.14.18 in the **workflow**
venv (`/opt/cyops-workflow/.env`, `nginx:nginx` `0750`) purely to source Jinja
filter plugins — see `Miscellaneous/fortisoar/reference/ANSIBLE_RUNTIME.md`.
Connectors run as `fsr-integrations` out of `/opt/cyops-integrations/.env`, which
has **neither** `ansible` nor `ansible-runner` (verified on 159). There is no
playbook step type that executes Ansible. This connector closes that gap without
touching the workflow venv.

## 1. Runtime constraints (verified on 159)

| Fact | Value | Consequence |
|---|---|---|
| Integrations venv python | 3.12.13 | must pin `ansible-core>=2.16` (2.14 predates official py3.12 control-node support) |
| Integrations service user | `fsr-integrations` | owns all runtime paths; cannot read the workflow venv |
| Workflow service user | `nginx` | irrelevant here, do not cross into it |
| PyPI egress from 159 | works (`pip download ansible-runner` → 2.4.3 wheel) | `requirements.txt` install path is viable; no wheel pre-staging |
| SSH from 159 to lab | :22 open to 205 / 130 / 6 / 120 | real remote-target testing is possible |

## 2. Dependencies

`ansible/requirements.txt`:

```
ansible-core>=2.16,<2.19
ansible-runner>=2.4,<3
```

Collections are **not** pip dependencies. Ship none by default; add a
`install_collection` operation so operators pull what they need at runtime into a
persistent collections path. (Do not reuse the workflow venv's 108 collections —
unreadable by `fsr-integrations`, and coupling to another service's venv is
exactly the trap this connector avoids.)

## 3. Filesystem layout on the appliance

All under a connector-owned root, created `0700` by `fsr-integrations`:

```
/opt/cyops-integrations/data/ansible/          # ANSIBLE_ROOT
  runs/<ident>/                                # ansible-runner private_data_dir
    project/  inventory/  env/  artifacts/
  collections/                                 # ANSIBLE_COLLECTIONS_PATH
  keys/                                        # 0600 ephemeral SSH keys, run-scoped
  known_hosts
```

Runs are retained for `run_retention_hours` (config, default 24) and reaped on
each invocation. `env/settings` sets `suppress_ansible_output`, job timeout, and
`fact_caching` off.

## 4. Connector configuration fields

| Field | Type | Notes |
|---|---|---|
| `default_inventory` | textarea | optional INI/YAML inventory used when a step supplies none |
| `ssh_username` | text | default remote user |
| `ssh_private_key` | password | PEM, written `0600` to a run-scoped temp file, deleted in `finally` |
| `ssh_password` | password | alternative to key; passed via runner `passwords`, never argv |
| `become` / `become_method` / `become_password` | checkbox / select / password | privilege escalation |
| `host_key_checking` | checkbox | default **True**; False writes `ANSIBLE_HOST_KEY_CHECKING=False` |
| `collections_path` | text | default `<ANSIBLE_ROOT>/collections` |
| `default_timeout` | integer | seconds, default 300 |
| `forks` | integer | default 5 |
| `verbosity` | select | 0–4 |

Secrets stay in connector configuration (encrypted at rest) — never in playbook
step params, never on disk beyond the run.

## 5. Operations

| Operation | Purpose |
|---|---|
| `run_playbook` | execute a playbook from **inline YAML**, an **absolute path**, or a **git** source (`repo`/`branch`/`playbook`) |
| `run_module` | ad-hoc single module (`module`, `module_args`, `hosts`) — the `ansible -m` equivalent |
| `run_role` | execute a single role against hosts, for role-oriented shops |
| `get_run_status` | poll a run by `ident`; returns status/rc/stats/events — required because connector ops are synchronous with a timeout |
| `get_run_artifacts` | stdout, per-task events, and `fact_cache` for a finished run |
| `cancel_run` | terminate a running job by `ident` |
| `list_collections` | what's installed in `collections_path` |
| `install_collection` | `ansible-galaxy collection install` into `collections_path` |
| `list_modules` | resolvable modules (`ansible-doc --list`), for authoring |
| `validate_playbook` | `--syntax-check` without executing |
| `health_check` | import `ansible_runner`, report core version + writable root |

Shared params on the execute ops: `inventory` (overrides config), `extra_vars`
(dict), `limit`, `tags`, `skip_tags`, `check_mode`, `diff`, `verbosity`,
`timeout`, `wait` (bool — `False` returns `ident` immediately for polling).

## 6. Implementation notes

- **`ansible_runner.run()` / `run_async()`, never `subprocess`.** The point is the
  structured event stream: per-task results, `status`, `rc`, `stats`, artifact dir.
- Return shape is uniform across execute ops:
  `{ident, status, rc, ok/changed/failed/unreachable/skipped counts, hosts{}, tasks[], stdout_tail, artifacts_path}`.
  Playbook authors bind to `status` and `failed`, not to stdout scraping.
- **Non-zero rc is a result, not an exception.** Raise `ConnectorError` only for
  connector-level failures (bad config, unwritable root, missing playbook,
  timeout). A failed Ansible task returns `status: failed` so FSR playbooks can
  branch on it.
- Inline YAML is parsed with `yaml.safe_load` and re-dumped into
  `project/playbook.yml` — rejects malformed input before spawning a runner.
- Git source: `git clone --depth 1` into `project/`, `branch` optional, no
  submodules, HTTPS-with-token or the configured SSH key.
- `extra_vars` accepts a dict or a JSON string (FSR steps commonly hand over
  strings); normalize both.
- Env isolation: build the runner `envvars` explicitly
  (`ANSIBLE_COLLECTIONS_PATH`, `ANSIBLE_HOST_KEY_CHECKING`,
  `ANSIBLE_STDOUT_CALLBACK=json`, `ANSIBLE_RETRY_FILES_ENABLED=False`) rather
  than inheriting the uwsgi environment.
- pydantic v2 models for params/results, Django-free, following the
  `connector-smtp` pattern. Runtime already ships pydantic 2.13 on 8.0.
- `finally` blocks delete key material and, unless `keep_artifacts`, the run dir.

## 7. Project layout

```
connector-ansible/
  ansible/                 # connector package (installed dir name)
    info.json              # metadata, config fields, 11 operations
    connector.py           # Connector class: execute() + check_health()
    operations.py          # operation dispatch table
    runner.py              # ansible-runner wrapper, env + private_data_dir mgmt
    inventory.py           # inventory normalization (INI / YAML / dict / default)
    sources.py             # inline / path / git playbook resolution
    models.py              # pydantic v2 params + results
    constants.py
    requirements.txt
    release_notes.md
    README.md
    images/                # small + medium icons
  tests/
    conftest.py
    test_unit.py           # runner wrapper, inventory, sources, models
    test_live.py           # against 159 via pyfsr
  PLAN.md
  README.md
  pyproject.toml
```

## 8. Build & import to 159

1. Package: `tar czf ansible.tgz ansible/` (name must match `info.json.name`).
2. Import via **pyfsr** (`instance 159`) — never raw curl. Use
   `connectors.ensure_version()` so an existing configuration survives re-import.
3. Confirm FSR pip-installed the deps into the integrations venv as
   `fsr-integrations`; if the connector-install pip run is sandboxed, fall back to
   an explicit install as that user and record it in the plan.
4. Create the connector configuration (SSH creds, host key checking on).
5. `health_check` must go green before any other test.

## 9. Test matrix

Two targets, per the decision: **localhost on 159** (`connection: local`) and a
**second lab box over SSH**. For the remote target, generate a dedicated ed25519
keypair for `fsr-integrations` on 159 and install the public key on the target —
no passwords in connector config for the happy path (a password-auth case is
tested separately to cover that code path).

| # | Case | Op | Asserts |
|---|---|---|---|
| 1 | health check | `health_check` | ansible-core >= 2.16, root writable |
| 2 | inline playbook, localhost | `run_playbook` | `status=successful`, `ok=1` on `ping` |
| 3 | playbook from path | `run_playbook` | resolves + runs a staged file |
| 4 | playbook from git | `run_playbook` | shallow clone + run |
| 5 | ad-hoc module | `run_module` | `setup` returns facts dict |
| 6 | role execution | `run_role` | staged role runs |
| 7 | extra_vars (dict **and** JSON string) | `run_playbook` | var reaches the play |
| 8 | tags / skip_tags | `run_playbook` | only tagged tasks execute |
| 9 | limit | `run_playbook` | subset of a 2-host inventory runs |
| 10 | check_mode + diff | `run_playbook` | no change made, diff returned |
| 11 | remote over SSH, key auth | `run_playbook` | `ping`/`setup` against lab box |
| 12 | remote over SSH, password auth | `run_playbook` | password path works, absent from argv |
| 13 | become | `run_playbook` | privilege escalation on remote |
| 14 | async run | `run_playbook` (`wait=False`) → `get_run_status` | returns `ident`, polls to terminal state |
| 15 | artifacts | `get_run_artifacts` | stdout + events + fact_cache |
| 16 | cancel | `cancel_run` | long play terminates, status `canceled` |
| 17 | syntax check | `validate_playbook` | valid passes, malformed fails cleanly |
| 18 | collections | `install_collection` → `list_collections` | installs into `collections_path` |
| 19 | module listing | `list_modules` | non-empty, includes builtins |
| 20 | **failing task** | `run_playbook` | `status=failed`, rc≠0, **no exception** |
| 21 | **unreachable host** | `run_playbook` | `unreachable=1`, clean result |
| 22 | timeout | `run_playbook` | honors `timeout`, terminates, reports it |
| 23 | bad config | `health_check` | clear `ConnectorError`, no traceback leak |
| 24 | secret hygiene | any | key file gone after run; no secret in stdout/artifacts/argv |
| 25 | run reaping | repeated runs | old run dirs removed past retention |

All test playbooks are **read-only** on the remote target (`ping`, `setup`,
`stat`, `debug`, `uri`, `command: uptime`) except the deliberate `check_mode`
case. Nothing mutates the lab boxes.

Live results recorded in `tests/LIVE_RESULTS.md` — generically, no IPs, no creds,
no capture dates, per repo hygiene.

## 10. Open items

- **Second SSH test target not yet chosen.** All four probed lab hosts are
  reachable from 159 on :22. Default pick: the 7.6.x FSR box, since it is a
  throwaway lab appliance and read-only modules against it are harmless.
- Whether `install_collection` should be gated off in the shipped connector
  (it reaches out to galaxy.ansible.com at runtime).
- Long-run story beyond `get_run_status`: an FSR schedule or a callback into the
  triggering playbook. Out of scope for v1.0.0.
