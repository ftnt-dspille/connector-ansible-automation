"""Offline unit tests for the Ansible Automation connector.

Pure logic only — parameter coercion, inventory normalization, and playbook
source validation. The FortiSOAR runtime framework and ansible-runner are not
required; live end-to-end results are in tests/LIVE_RESULTS.md.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

# --------------------------------------------------------------------------- models


def test_extra_vars_accepts_dict_json_and_empty(load_module):
    m = load_module("models")
    assert m.ExecuteParams(extra_vars={"a": 1}).extra_vars == {"a": 1}
    assert m.ExecuteParams(extra_vars='{"a": 1}').extra_vars == {"a": 1}
    assert m.ExecuteParams(extra_vars="").extra_vars == {}
    assert m.ExecuteParams().extra_vars == {}


def test_extra_vars_rejects_non_object(load_module):
    m = load_module("models")
    with pytest.raises(ValidationError):
        m.ExecuteParams(extra_vars="not json")
    with pytest.raises(ValidationError):
        m.ExecuteParams(extra_vars="[1, 2, 3]")  # array is not a mapping


def test_tags_accept_list_or_csv(load_module):
    m = load_module("models")
    assert m.ExecuteParams(tags=["a", "b"]).tags == ["a", "b"]
    assert m.ExecuteParams(tags="a, b ,c").tags == ["a", "b", "c"]
    assert m.ExecuteParams(tags="").tags == []


def test_verbosity_default_sentinel(load_module):
    m = load_module("models")
    assert m.Config(verbosity="Default").verbosity == 0
    assert m.Config(verbosity="3").verbosity == 3
    assert m.ExecuteParams(verbosity="Default").verbosity is None
    assert m.ExecuteParams(timeout="").timeout is None


def test_bool_coercion(load_module):
    m = load_module("models")
    assert m.ExecuteParams(check_mode="true").check_mode is True
    assert m.ExecuteParams(check_mode="no").check_mode is False
    assert m.ExecuteParams(wait=None).wait is False


# ------------------------------------------------------------------------ inventory


def test_inventory_none_defaults_to_localhost(load_module):
    inv = load_module("inventory")
    out = inv.normalize(None, None)
    assert out["all"]["hosts"]["localhost"]["ansible_connection"] == "local"


def test_inventory_uses_default_when_empty(load_module):
    inv = load_module("inventory")
    out = inv.normalize("", "web1,web2")
    # comma string is not YAML-mapping, so returned as raw INI-ish text
    assert "web1" in out


def test_inventory_dict_passthrough_and_list_wrap(load_module):
    inv = load_module("inventory")
    d = {"all": {"hosts": {"h1": {}}}}
    assert inv.normalize(d, None) is d
    wrapped = inv.normalize(["h1", "h2"], None)
    assert set(wrapped["all"]["hosts"]) == {"h1", "h2"}


def test_apply_connection_vars_injects_user_and_become(load_module):
    inv = load_module("inventory")
    m = load_module("models")
    cfg = m.Config(ssh_username="svc", become=True, become_method="sudo",
                   become_password="secret")
    out = inv.apply_connection_vars({"all": {"hosts": {"h": {}}}}, cfg)
    v = out["all"]["vars"]
    assert v["ansible_user"] == "svc"
    assert v["ansible_become"] is True
    assert v["ansible_become_password"] == "secret"


def test_apply_connection_vars_noop_on_raw_ini(load_module):
    inv = load_module("inventory")
    m = load_module("models")
    cfg = m.Config(ssh_username="svc")
    raw = "[web]\nhost1\n"
    assert inv.apply_connection_vars(raw, cfg) == raw  # strings untouched


# -------------------------------------------------------------------------- sources


def test_inline_rejects_empty_and_non_list(load_module, tmp_path):
    src = load_module("sources")
    from connectors.core.connector import ConnectorError

    class P:
        source_type = "inline"
        playbook = ""
    with pytest.raises(ConnectorError):
        src.resolve(P(), str(tmp_path))

    class P2:
        source_type = "inline"
        playbook = "just: a mapping\n"  # not a list of plays
    with pytest.raises(ConnectorError):
        src.resolve(P2(), str(tmp_path))


def test_inline_valid_playbook_written(load_module, tmp_path):
    src = load_module("sources")

    class P:
        source_type = "inline"
        playbook = "- hosts: all\n  tasks: []\n"
    name = src.resolve(P(), str(tmp_path))
    assert (tmp_path / name).is_file()


def test_path_source_requires_absolute_existing(load_module, tmp_path):
    src = load_module("sources")
    from connectors.core.connector import ConnectorError

    class P:
        source_type = "path"
        playbook = "relative/play.yml"
    with pytest.raises(ConnectorError):
        src.resolve(P(), str(tmp_path))
