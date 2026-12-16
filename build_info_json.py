"""Generate ansible-automation/info.json.

Keeping the schema in Python avoids hand-maintaining ~900 lines of repetitive
JSON where every field needs title/description/tooltip triplicated.
"""

import json
import pathlib


def f(name, title, ftype, desc, required=False, value=None, options=None,
      placeholder=None, visible=True):
    field = {
        "name": name,
        "title": title,
        "type": ftype,
        "editable": True,
        "visible": visible,
        "required": required,
        "description": desc,
        "tooltip": desc,
    }
    if value is not None:
        field["value"] = value
    if options is not None:
        field["options"] = options
    if placeholder:
        field["placeholder"] = placeholder
    return field


SHARED = [
    f("inventory", "Inventory", "textarea",
      "Specify the inventory to run against, as YAML, INI, or a JSON object. Leave blank to use the "
      "default inventory from the connector configuration, or implicit localhost if that is also blank."),
    f("extra_vars", "Extra Variables", "json",
      "Specify extra variables to pass to the play, as a JSON object. Equivalent to ansible-playbook --extra-vars.",
      placeholder='For example: {"target_path": "/etc/hosts"}'),
    f("limit", "Limit", "text",
      "Specify a host pattern to restrict the run to a subset of the inventory. Equivalent to --limit.",
      placeholder="For example: webservers"),
    f("tags", "Tags", "text",
      "Specify a comma-separated list of tags. Only tasks carrying these tags run. Equivalent to --tags."),
    f("skip_tags", "Skip Tags", "text",
      "Specify a comma-separated list of tags whose tasks are skipped. Equivalent to --skip-tags."),
    f("check_mode", "Check Mode", "checkbox",
      "Select this option to run without making changes, i.e. a dry run. Equivalent to --check.", value=False),
    f("diff", "Diff", "checkbox",
      "Select this option to return the differences that would be applied to changed files. Equivalent to --diff.",
      value=False),
    f("verbosity", "Verbosity", "select",
      "Select the Ansible verbosity level for this run. Leave at Default to inherit the connector configuration.",
      value="Default", options=["Default", "0", "1", "2", "3", "4"]),
    f("timeout", "Timeout", "integer",
      "Specify the maximum number of seconds this run may take before it is terminated. Leave blank to use the "
      "connector configuration default."),
    f("wait", "Wait For Completion", "checkbox",
      "Select this option to block until the run finishes and return the full result. Clear it to start the run "
      "asynchronously and return an identifier you can poll with Get Run Status.", value=True),
    f("keep_artifacts", "Keep Artifacts", "checkbox",
      "Select this option to retain the run directory after completion so that Get Run Artifacts can read it. "
      "Retained runs are removed after the configured retention period.", value=False),
]

HOST_PATTERN = f("hosts", "Host Pattern", "text",
                 "Specify the host pattern to target within the inventory.", value="all")

OPERATIONS = [
    {
        "operation": "run_playbook",
        "title": "Run Playbook",
        "description": "Executes an Ansible playbook supplied inline, read from a path on the FortiSOAR node, or "
                       "cloned from a git repository, and returns the per-host and per-task results.",
        "category": "investigation",
        "parameters": [
            f("source_type", "Source Type", "select",
              "Select where the playbook comes from: inline YAML, an absolute path on the FortiSOAR node, or a git "
              "repository.", required=True, value="inline", options=["inline", "path", "git"]),
            f("playbook", "Playbook", "textarea",
              "Specify the playbook. For the inline source type this is the playbook YAML itself; for the path "
              "source type an absolute path; for the git source type the path to the playbook within the "
              "repository.", required=True),
            f("git_repo", "Git Repository", "text",
              "Specify the repository URL to clone when the source type is git.",
              placeholder="For example: https://git.example.com/team/playbooks.git"),
            f("git_branch", "Git Branch", "text",
              "Specify the branch to clone when the source type is git. Leave blank for the default branch."),
            f("git_token", "Git Token", "password",
              "Specify an access token for a private http(s) repository. Leave blank to use the SSH key from the "
              "connector configuration."),
        ] + SHARED,
    },
    {
        "operation": "run_module",
        "title": "Run Module",
        "description": "Executes a single Ansible module against a host pattern, i.e. the equivalent of an ad-hoc "
                       "ansible command, and returns the per-host results.",
        "category": "investigation",
        "parameters": [
            f("module", "Module", "text",
              "Specify the module to run, optionally fully qualified.", required=True,
              placeholder="For example: ansible.builtin.ping"),
            f("module_args", "Module Arguments", "text",
              "Specify the module arguments in Ansible's key=value form.",
              placeholder="For example: path=/etc/hosts"),
            HOST_PATTERN,
        ] + SHARED,
    },
    {
        "operation": "run_role",
        "title": "Run Role",
        "description": "Executes a single Ansible role against a host pattern and returns the per-host and per-task "
                       "results.",
        "category": "investigation",
        "parameters": [
            f("role", "Role", "text", "Specify the name of the role to execute.", required=True),
            f("roles_path", "Roles Path", "text",
              "Specify an absolute path on the FortiSOAR node containing the role. Leave blank to resolve the role "
              "from the configured collections path."),
            HOST_PATTERN,
        ] + SHARED,
    },
    {
        "operation": "get_run_status",
        "title": "Get Run Status",
        "description": "Retrieves the current status, return code, and statistics of a run started asynchronously, "
                       "based on the run identifier you have specified.",
        "category": "investigation",
        "parameters": [
            f("ident", "Run Identifier", "text",
              "Specify the identifier returned when the run was started.", required=True),
        ],
    },
    {
        "operation": "get_run_artifacts",
        "title": "Get Run Artifacts",
        "description": "Retrieves the full event stream, standard output, and gathered fact cache of a retained run, "
                       "based on the run identifier you have specified.",
        "category": "investigation",
        "parameters": [
            f("ident", "Run Identifier", "text",
              "Specify the identifier of a run that was executed with Keep Artifacts selected.", required=True),
        ],
    },
    {
        "operation": "cancel_run",
        "title": "Cancel Run",
        "description": "Terminates a run that is currently executing, based on the run identifier you have specified.",
        "category": "containment",
        "parameters": [
            f("ident", "Run Identifier", "text",
              "Specify the identifier of the run to terminate.", required=True),
        ],
    },
    {
        "operation": "validate_playbook",
        "title": "Validate Playbook",
        "description": "Performs a syntax check on a playbook without executing it, and returns whether it is valid.",
        "category": "investigation",
        "parameters": [
            f("source_type", "Source Type", "select",
              "Select where the playbook comes from: inline YAML, an absolute path on the FortiSOAR node, or a git "
              "repository.", required=True, value="inline", options=["inline", "path", "git"]),
            f("playbook", "Playbook", "textarea",
              "Specify the playbook to validate. For the inline source type this is the playbook YAML itself; for "
              "the path source type an absolute path; for the git source type the path within the repository.",
              required=True),
            f("git_repo", "Git Repository", "text",
              "Specify the repository URL to clone when the source type is git."),
            f("git_branch", "Git Branch", "text",
              "Specify the branch to clone when the source type is git."),
            f("git_token", "Git Token", "password",
              "Specify an access token for a private http(s) repository."),
        ],
    },
    {
        "operation": "list_collections",
        "title": "List Collections",
        "description": "Retrieves the Ansible collections installed in the connector's collections path.",
        "category": "investigation",
        "parameters": [],
    },
    {
        "operation": "install_collection",
        "title": "Install Collection",
        "description": "Installs an Ansible collection from Ansible Galaxy into the connector's collections path.",
        "category": "miscellaneous",
        "parameters": [
            f("collection", "Collection", "text",
              "Specify the collection to install, optionally with a version.", required=True,
              placeholder="For example: fortinet.fortios"),
            f("force", "Force", "checkbox",
              "Select this option to reinstall the collection even if it is already present.", value=False),
        ],
    },
    {
        "operation": "list_modules",
        "title": "List Modules",
        "description": "Retrieves the Ansible modules resolvable in the connector's environment, optionally filtered "
                       "by a substring.",
        "category": "investigation",
        "parameters": [
            f("filter", "Filter", "text",
              "Specify a substring to filter the module names by. Leave blank to return every resolvable module.",
              placeholder="For example: fortios_firewall"),
        ],
    },
]

# Output schemas: template shapes of each operation's return object, taken from
# real responses captured on a live FortiSOAR 8.0.1 appliance where every
# operation was executed (see tests/LIVE_RESULTS.md). Leaf values are
# placeholders; `result` stays open because its keys are the module's own.
RUN_RESULT = {
    "ident": "",
    "status": "",
    "rc": 0,
    "ok": 0,
    "changed": 0,
    "failed": 0,
    "unreachable": 0,
    "skipped": 0,
    "hosts": {
        "<host>": {
            "ok": 0,
            "changed": 0,
            "failures": 0,
            "unreachable": 0,
            "skipped": 0,
            "rescued": 0,
            "ignored": 0,
        }
    },
    "tasks": [
        {
            "task": "",
            "host": "",
            "event": "",
            "changed": False,
            "failed": False,
            "msg": "",
            "stdout": "",
            "result": {},
        }
    ],
    "stdout_tail": "",
    "artifacts_path": "",
}

RUN_STATUS = {
    "ident": "",
    "status": "",
    "rc": 0,
    "is_terminal": False,
    "stdout_tail": "",
}

OUTPUT_SCHEMAS = {
    "run_playbook": RUN_RESULT,
    "run_module": RUN_RESULT,
    "run_role": RUN_RESULT,
    "get_run_status": RUN_STATUS,
    "get_run_artifacts": {
        **RUN_STATUS,
        "events": [
            {
                "uuid": "",
                "counter": 0,
                "stdout": "",
                "start_line": 0,
                "end_line": 0,
                "runner_ident": "",
                "event": "",
                "pid": 0,
                "created": "",
                "event_data": {},
            }
        ],
        "fact_cache": {"<host>": {}},
    },
    "cancel_run": {
        "ident": "",
        "canceled": False,
        "message": "",
    },
    "validate_playbook": {
        "valid": False,
        "rc": 0,
        "stdout": "",
        "stderr": "",
    },
    "list_collections": {
        "collections_path": "",
        "count": 0,
        "collections": [
            {
                "name": "",
                "version": "",
            }
        ],
    },
    "install_collection": {
        "installed": "",
        "collections_path": "",
        "stdout": "",
    },
    "list_modules": {
        "count": 0,
        "modules": [""],
    },
}

for op in OPERATIONS:
    op.setdefault("annotation", op["operation"])
    op["is_config_required"] = True
    op["visible"] = True
    op["enabled"] = True
    schema = OUTPUT_SCHEMAS.get(op["operation"])
    if schema is not None:
        op["output_schema"] = schema

INFO = {
    "name": "ansible-automation",
    "label": "Ansible Automation",
    "version": "1.0.2",
    "description": (
        "Executes Ansible playbooks, ad-hoc modules, and roles directly from FortiSOAR playbooks using "
        "ansible-runner, returning structured per-host and per-task results. Ansible is agentless, so this "
        "connector drives remote hosts over SSH or WinRM without requiring a separate Ansible Automation Platform "
        "deployment."
    ),
    "publisher": "Fortinet CSE",
    "cs_approved": False,
    "cs_compatible": True,
    "category": "Automation",
    "icon_small_name": "ansible_small.png",
    "icon_large_name": "ansible_medium.png",
    "help_online": "",
    "configuration": {
        "fields": [
            f("default_inventory", "Default Inventory", "textarea",
              "Specify the inventory used when a playbook step does not supply one, as YAML, INI, or a JSON object. "
              "Leave blank to default to implicit localhost."),
            f("ssh_username", "SSH Username", "text",
              "Specify the default user to connect to remote hosts as."),
            f("ssh_private_key", "SSH Private Key", "password",
              "Specify the PEM-encoded private key used to connect to remote hosts. The key is written to a "
              "run-scoped file with owner-only permissions and removed when the run completes."),
            f("ssh_password", "SSH Password", "password",
              "Specify the password used to connect to remote hosts, as an alternative to a private key. The "
              "password is supplied to Ansible through its prompt channel and never appears on the command line."),
            f("become", "Become", "checkbox",
              "Select this option to escalate privileges on remote hosts.", value=False),
            f("become_method", "Become Method", "select",
              "Select the privilege escalation method to use when Become is selected.", value="sudo",
              options=["sudo", "su", "pbrun", "pfexec", "doas", "dzdo", "ksu", "runas"]),
            f("become_user", "Become User", "text",
              "Specify the user to escalate to. Leave blank to escalate to root."),
            f("become_password", "Become Password", "password",
              "Specify the password used for privilege escalation, if one is required."),
            f("host_key_checking", "Verify Host Keys", "checkbox",
              "Specifies whether the SSH host keys of remote hosts are to be verified against the connector's "
              "known_hosts file. Clearing this option disables host key verification.", value=True),
            f("collections_path", "Collections Path", "text",
              "Specify an absolute path in which Ansible collections are installed and resolved from. Leave blank "
              "to use the connector's default path."),
            f("default_timeout", "Default Timeout", "integer",
              "Specify the maximum number of seconds a run may take before it is terminated, used when a playbook "
              "step does not specify its own timeout.", value=300),
            f("forks", "Forks", "integer",
              "Specify the number of hosts Ansible configures in parallel.", value=5),
            f("verbosity", "Verbosity", "select",
              "Select the default Ansible verbosity level.", value="0", options=["0", "1", "2", "3", "4"]),
            f("run_retention_hours", "Run Retention (Hours)", "integer",
              "Specify the number of hours retained run directories are kept for before they are removed.", value=24),
        ]
    },
    "operations": OPERATIONS,
}

out = pathlib.Path(__file__).parent / "ansible-automation" / "info.json"
out.write_text(json.dumps(INFO, indent=2) + "\n")
print(f"wrote {out} — {len(OPERATIONS)} operations, "
      f"{len(INFO['configuration']['fields'])} config fields")
