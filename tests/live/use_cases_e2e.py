"""
End-to-end proof for the use-case playbook collection "Sample - Ansible Automation - <version>".

Runs the playbooks on a live FortiSOAR with the Ansible Automation connector configured, then
checks each run's summary against the real state on the box: a preview run really changed
nothing, an applied run wrote the file, a fleet run's per-host counts match a direct
run_module on the same inventory, and an async job that was cancelled is no longer running.

Only targets the harness creates are touched: files named soar-uc-e2e-* under /var/tmp, and the
local host through a connection-local inventory. Every file is removed at the end. Hosts in the
demo inventory are the local host and a TEST-NET address (192.0.2.10) that never answers.

A case passes when the run ended in the state the playbook is designed for. A run may end
"finished with error" only when the step named by the case failed and the playbook carried on
(ignore_errors); any other failed step fails the case.

Usage:
    python tests/live/use_cases_e2e.py --fsr-alias <pyfsr registry alias> \
        [--config "Lab Ansible Automation"] [--only "Fleet: Ad-hoc Reachability and Module Check"]
"""

import argparse
import re
import secrets
import sys
import time
import warnings

warnings.filterwarnings("ignore")
from pyfsr.instances import InstanceRegistry  # noqa: E402

COLLECTION_PREFIX = "Sample - Ansible Automation"
CONNECTOR = "ansible-automation"
LOCAL_INV = "localhost ansible_connection=local"
FLEET_INV = """all:
  children:
    lab:
      hosts:
        lab-local:
          ansible_connection: local
        lab-unreach:
          ansible_host: 192.0.2.10
          ansible_connection: ssh
          ansible_user: nobody
          ansible_timeout: 5
          ansible_ssh_common_args: "-o BatchMode=yes -o ConnectTimeout=5"
"""
FILE_PREFIX = "/var/tmp/soar-uc-"
NAME_PREFIX = "soar-uc-e2e-"


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def text_of(steps):
    out = []
    for s in steps.values():
        res = s.get("result") if isinstance(s, dict) else None
        if isinstance(res, dict) and isinstance(res.get("summary"), str):
            out.append(res["summary"])
    return "\n".join(out)


class Ctx:
    def __init__(self, a, fsr):
        self.a, self.fsr = a, fsr
        self.uuids = {}
        self.created_files = []  # absolute paths the harness expects the playbooks to write
        self.jobs = []  # run identifiers the harness started (stopped in cleanup if still alive)

    def op(self, opname, **params):
        return self.fsr.connectors.execute(CONNECTOR, opname, config=self.a.config, params=params).data

    def shell_ok(self, cmd):
        """True when a shell command succeeds on the local host (run through the connector)."""
        r = self.op(
            "run_module",
            module="ansible.builtin.shell",
            module_args=cmd,
            inventory=LOCAL_INV,
            hosts="all",
            wait=True,
            timeout=60,
        )
        return r["failed"] == 0 and r["unreachable"] == 0 and r["ok"] >= 1

    def file_exists(self, path):
        return self.shell_ok(f"test -f {path}")

    def run(self, name, **env):
        self.fsr.system_settings.set_playbook_debug_logging(True)
        r = self.fsr.playbooks.run_and_wait(playbook_uuid=self.uuids[name], env=env, timeout=self.a.timeout)
        # An ignored failing step sets the run to "finished with error" while the playbook carries on,
        # so the run can look done before its End step has written results. Wait for End.
        deadline = time.time() + 120
        while True:
            e = self.fsr.playbooks.run_env(r.pk)
            if "End" in (e.steps or {}) or time.time() > deadline:
                break
            time.sleep(2)
        steps = {k: {"status": v.status, "result": v.result} for k, v in (e.steps or {}).items()}
        return r, steps


def run_ok_or_expected_error(r, steps, expected_error_step):
    """Accept 'finished'; accept 'finished with error' only when the failing step is the expected one."""
    if r.status == "finished":
        return
    failed = [
        k
        for k, v in steps.items()
        if "error" in str(v.get("status", "")).lower()
        or (isinstance(v.get("result"), dict) and "Error message" in v["result"])
    ]
    check(
        r.status == "finished with error" and failed and all(f == expected_error_step for f in failed),
        f"run {r.pk} ended {r.status}; failed steps {failed}",
    )


def rand():
    return secrets.token_hex(3)


# ---------------------------------------------------------------------------------------
# Remediate: Preview-Gated File Change
# ---------------------------------------------------------------------------------------


def c_remediate_apply(c):
    name = f"{NAME_PREFIX}apply-{rand()}.txt"
    path = FILE_PREFIX + name
    marker = "soar-e2e-" + rand()
    c.created_files.append(path)
    check(not c.file_exists(path), "target file already present before the run")
    r, s = c.run("Remediate: Preview-Gated File Change", target_name=name, content=marker, apply=True)
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    check("Applied:" in t and "changed=1, failed=0, unreachable=0" in t, f"apply summary: {t[:400]}")
    check(c.shell_ok(f"grep -qxF {marker} {path}"), "applied file does not carry the marker line")
    return f"applied: file on box holds the marker; summary per host: {t.splitlines()[-1][:90]}"


def c_remediate_preview_only(c):
    name = f"{NAME_PREFIX}preview-{rand()}.txt"
    path = FILE_PREFIX + name
    c.created_files.append(path)
    check(not c.file_exists(path), "target file already present before the run")
    r, s = c.run(
        "Remediate: Preview-Gated File Change", target_name=name, content="soar-e2e-preview", apply=False
    )
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    check("Preview only: nothing was changed" in t, f"preview-only summary: {t[:400]}")
    check(not c.file_exists(path), "preview run created the file: check mode changed the box")
    return "preview predicted a change; file absent on box after the run (no change made)"


def c_remediate_gate(c):
    name = f"{NAME_PREFIX}gate-{rand()}/missing-dir.txt"  # parent directory does not exist: preview must fail
    path = FILE_PREFIX + name
    r, s = c.run(
        "Remediate: Preview-Gated File Change", target_name=name, content="soar-e2e-gate", apply=True
    )
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    check("Blocked:" in t and "nothing was applied" in t, f"gate summary: {t[:400]}")
    check(not c.file_exists(path), "gate let a change through")
    return "preview failed on the box; gate stopped the real run; nothing written"


# ---------------------------------------------------------------------------------------
# Fleet: Ad-hoc Reachability and Module Check
# ---------------------------------------------------------------------------------------


def c_fleet_attention(c):
    direct = c.op(
        "run_module", module="ansible.builtin.ping", hosts="all", inventory=FLEET_INV, wait=True, timeout=120
    )
    check(direct["hosts"]["lab-local"]["ok"] >= 1, f"direct local run not ok: {direct['hosts']}")
    check(
        direct["hosts"]["lab-unreach"]["unreachable"] + direct["hosts"]["lab-unreach"]["failures"] >= 1,
        f"direct run shows the TEST-NET host as answering: {direct['hosts']}",
    )
    r, s = c.run("Fleet: Ad-hoc Reachability and Module Check", host_pattern="", module="")
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    m = re.search(r"ATTENTION: (\d+) unreachable and (\d+) failed", t)
    check(m, f"no attention line: {t[:400]}")
    check(
        int(m.group(1)) == direct["unreachable"] and int(m.group(2)) == direct["failed"],
        f"flow says {m.group(0)}, direct run says "
        f"unreachable={direct['unreachable']} failed={direct['failed']}",
    )
    flagged = [ln for ln in t.splitlines() if ln.startswith(("Unreachable:", "Failed:"))]
    check(any("lab-unreach" in ln for ln in flagged), f"TEST-NET host not listed as flagged: {t[:400]}")
    check(
        any(ln.startswith("Reachable and clean:") and "lab-local" in ln for ln in t.splitlines()),
        f"local host not listed as reachable: {t[:400]}",
    )
    kind = (
        "unreachable"
        if direct["hosts"]["lab-unreach"]["unreachable"]
        else "failed (no ssh client on the node)"
    )
    return (
        f"flow matches direct run (unreachable={direct['unreachable']}, failed={direct['failed']}); "
        f"lab-unreach listed as {kind}; lab-local clean"
    )


def c_fleet_clean(c):
    direct = c.op(
        "run_module",
        module="ansible.builtin.ping",
        hosts="lab-local",
        inventory=FLEET_INV,
        wait=True,
        timeout=120,
    )
    check(
        direct["unreachable"] == 0 and direct["failed"] == 0 and direct["ok"] >= 1,
        f"direct local run not clean: {direct}",
    )
    r, s = c.run("Fleet: Ad-hoc Reachability and Module Check", host_pattern="lab-local", module="")
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    check("All clear:" in t and "no host unreachable" in t, f"all-clear summary: {t[:400]}")
    return "single reachable host: all-clear summary, matches direct run"


# ---------------------------------------------------------------------------------------
# Long Job: Async Run With Poll and Cancel
# ---------------------------------------------------------------------------------------


def _ident(summary):
    m = re.search(r"job (\S+) (?:reached|did not finish)", summary)
    return m.group(1) if m else None


def c_longjob_finish(c):
    r, s = c.run("Long Job: Async Run With Poll and Cancel", pause_seconds=10)
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    check("Finished:" in t and "reached status successful" in t, f"finish summary: {t[:400]}")
    ident = _ident(t)
    check(ident, f"no identifier in summary: {t[:300]}")
    st = c.op("get_run_status", ident=ident)
    check(
        st["status"] == "successful" and st["is_terminal"] is True, f"box says {st.get('status')} for {ident}"
    )
    return f"job {ident} polled to successful; box agrees (status successful)"


def _job_running(c, ident):
    """Count live ansible processes whose command line names this run's private data directory."""
    r = c.op(
        "run_module",
        module="ansible.builtin.shell",
        module_args=f"ps -eo args | grep -c '[r]uns/{ident}/' || true",
        inventory=LOCAL_INV,
        hosts="all",
        wait=True,
        timeout=60,
    )
    out = (r.get("stdout_tail") or "").strip().splitlines()
    return bool(out) and out[-1].strip().isdigit() and int(out[-1].strip()) > 0


def c_longjob_cancel(c):
    r, s = c.run("Long Job: Async Run With Poll and Cancel", pause_seconds=600)
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    ident = _ident(t)
    check(ident, f"no identifier in summary: {t[:300]}")
    c.jobs.append(ident)
    claimed = "Cancelled:" in t
    unconfirmed = "Cancel NOT confirmed" in t
    check(claimed or unconfirmed, f"cancel path not reported: {t[:400]}")
    time.sleep(10)
    running = _job_running(c, ident)
    if claimed:
        check(not running, f"playbook says job {ident} was cancelled but it is still running on the node")
        return f"job {ident} cancelled and no longer running on the node"
    check(
        not running,
        f"connector defect: cancel_run did not stop job {ident} (the playbook correctly "
        f"reported 'Cancel NOT confirmed', but the job is still running on the node)",
    )
    return (
        f"job {ident} not running; playbook reported Cancel NOT confirmed "
        "(connector did not confirm the stop)"
    )


# ---------------------------------------------------------------------------------------
# Prepare: Confirm Module Before Run
# ---------------------------------------------------------------------------------------


def c_module_present(c):
    r, s = c.run("Prepare: Confirm Module Before Run", collection="", module_filter="ansible.builtin.copy")
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    listed = c.op("list_modules", filter="ansible.builtin.copy")
    check(
        listed["count"] > 0 and f"Present: {listed['count']} installed module(s)" in t,
        f"flow vs box: box count {listed['count']}; summary {t[:300]}",
    )
    return f"module present: flow reports {listed['count']} match(es), same as list_modules"


def c_module_missing(c):
    r, s = c.run("Prepare: Confirm Module Before Run", collection="", module_filter="community.nosuch.module")
    t = text_of(s)
    run_ok_or_expected_error(r, s, None)
    check("Missing:" in t and "The run was NOT started." in t, f"missing summary: {t[:400]}")
    return "missing module: flow stopped with the not-started summary"


def c_module_install_fails(c):
    r, s = c.run(
        "Prepare: Confirm Module Before Run",
        collection="nosuchns.nosuchcol",
        module_filter="ansible.builtin.copy",
    )
    t = text_of(s)
    run_ok_or_expected_error(r, s, "Install Collection")
    check("the install call failed" in t and "Present:" in t, f"install-failure summary: {t[:400]}")
    return "bogus collection: install step errored and was ignored; module still confirmed present"


CASES = [
    ("Remediate: Preview-Gated File Change", c_remediate_apply),
    ("Remediate: Preview-Gated File Change (preview only)", c_remediate_preview_only),
    ("Remediate: Preview-Gated File Change (gate stops)", c_remediate_gate),
    ("Fleet: Ad-hoc Reachability and Module Check", c_fleet_attention),
    ("Fleet: Ad-hoc Reachability and Module Check (all clear)", c_fleet_clean),
    ("Long Job: Async Run With Poll and Cancel", c_longjob_finish),
    ("Long Job: Async Run With Poll and Cancel (cancelled)", c_longjob_cancel),
    ("Prepare: Confirm Module Before Run", c_module_present),
    ("Prepare: Confirm Module Before Run (missing)", c_module_missing),
    ("Prepare: Confirm Module Before Run (install fails)", c_module_install_fails),
]


def cleanup(c):
    for ident in c.jobs:
        try:
            c.op(
                "run_module",
                module="ansible.builtin.shell",
                module_args=f"pkill -f 'runs/{ident}/' || true",
                inventory=LOCAL_INV,
                hosts="all",
                wait=True,
                timeout=60,
            )
        except Exception as e:  # noqa: BLE001
            print(f"cleanup job {ident}: {type(e).__name__}: {str(e)[:150]}")
    for path in c.created_files:
        try:
            if not path.startswith(FILE_PREFIX + NAME_PREFIX):
                continue
            c.op(
                "run_module",
                module="ansible.builtin.file",
                module_args=f"path={path} state=absent",
                inventory=LOCAL_INV,
                hosts="all",
                wait=True,
                timeout=60,
            )
        except Exception as e:  # noqa: BLE001
            print(f"cleanup {path}: {type(e).__name__}: {str(e)[:150]}")
    # the gate case writes nothing, but remove any leftovers of the directory-style name
    try:
        c.shell_ok(f"rm -rf {FILE_PREFIX}{NAME_PREFIX}gate-*")
    except Exception as e:  # noqa: BLE001
        print(f"cleanup gate dirs: {type(e).__name__}: {str(e)[:150]}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fsr-alias", required=True)
    p.add_argument("--config", default="Lab Ansible Automation")
    p.add_argument("--only")
    p.add_argument("--timeout", type=int, default=600)
    a = p.parse_args()
    fsr = InstanceRegistry.load().client(a.fsr_alias)
    c = Ctx(a, fsr)
    cols = fsr.get("/api/3/workflow_collections", params={"name$like": f"{COLLECTION_PREFIX}%", "$limit": 10})
    newest = sorted(cols["hydra:member"], key=lambda x: x["name"])
    check(newest, "sample collection not installed")
    wfs = fsr.get(
        "/api/3/workflows",
        params={"collection": newest[-1]["@id"], "$limit": 100, "$export": "false", "$fields": "name,uuid"},
    )
    c.uuids = {w["name"]: w["uuid"] for w in wfs["hydra:member"]}
    print(f"collection {newest[-1]['name']}: {len(c.uuids)} playbooks", flush=True)
    only = {x.strip() for x in a.only.split(",")} if a.only else None
    results = []
    try:
        for name, fn in CASES:
            key = name.split(" (")[0] if " (" in name else name
            if only and name not in only and key not in only:
                continue
            t0 = time.time()
            try:
                ev = fn(c)
                results.append((name, "PASS", f"{ev} [{time.time() - t0:.0f}s]"))
            except Exception as e:  # noqa: BLE001
                results.append((name, "FAIL", f"{type(e).__name__}: {e}"[:500]))
            print(f"{results[-1][1]:<5} {name}: {results[-1][2]}", flush=True)
    finally:
        cleanup(c)
        fsr.system_settings.set_playbook_debug_logging(False)
    fails = [r for r in results if r[1] == "FAIL"]
    print(f"\n{sum(r[1] == 'PASS' for r in results)} passed, {len(fails)} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
