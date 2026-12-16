#### What's New in 1.0.2
- Every operation now declares an `output_schema`, taken from real responses captured on a live FortiSOAR 8.0.1 box (each operation was executed there), so a playbook author can map a step's result into the next step without guessing the shape.
- The sample playbook collection grows from four to seven use-case playbooks: "Hunt: File IOC Sweep" (a read-only find sweep that reports which hosts carry the indicator, which are clean and which never answered), "Evidence: Host Triage Snapshot to the Alert" (host facts, uptime and logged-in users collected and posted to the alert as a comment), and "Verify: Kernel Patch Level Across the Fleet" (an ad-hoc kernel fact checked against the expected patched version).
- All seven sample playbooks ran to completion on the live box; the result is recorded in the item's `tested` entry.

#### What's New in 1.0.1
- Ships the sample playbook collection "Sample - Ansible Automation - 1.0.1" (playbooks/playbooks.json, built from playbooks/playbooks.yaml). It has four use-case playbooks: a remediation that validates, previews in check mode, gates on the preview and only then applies; a fleet check that runs an ad-hoc module and reports reachable and unreachable hosts; a long job that runs asynchronously, polls to a terminal state, collects artifacts and cancels on timeout; and a pre-run check that confirms a module is installed.
- Fixes nothing in the connector code. Known issues found while live-testing the collection are listed in tests/LIVE_RESULTS.md: cancel_run does not stop a running job, and SSH-reached hosts fail rather than go unreachable on a node without an ssh client.

#### What's New
- Initial release of the Ansible Automation connector.
- Executes playbooks from inline YAML, a path on the FortiSOAR node, or a git repository.
- Executes ad-hoc modules and single roles.
- Asynchronous runs with status polling, artifact retrieval, and cancellation.
- Collection management and module discovery.
