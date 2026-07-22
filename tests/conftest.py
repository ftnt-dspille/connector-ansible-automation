"""Shared fixtures for the Ansible Automation connector test suite.

The connector imports ``connectors.core.connector`` from FortiSOAR's runtime,
which is not installable off-appliance. This conftest installs a lightweight stub
into ``sys.modules`` *before* any test imports a connector module, so the pure
logic in ``models.py`` / ``inventory.py`` / ``sources.py`` can be unit-tested in
isolation. It also exposes a ``load_module`` fixture that imports a named submodule
from the sibling ``ansible-automation/`` package under an isolated alias.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
import types
from pathlib import Path

import pytest


def _install_framework_stubs() -> None:
    if "connectors" in sys.modules:
        return

    connectors_pkg = types.ModuleType("connectors")
    connectors_pkg.__path__ = []
    core_pkg = types.ModuleType("connectors.core")
    core_pkg.__path__ = []
    core_connector = types.ModuleType("connectors.core.connector")

    class ConnectorError(Exception):
        """Stub matching FortiSOAR's ConnectorError."""

    class Connector:
        """Stub base — connectors only override execute() / check_health()."""

        def execute(self, config, operation, params, **kwargs):  # pragma: no cover
            raise NotImplementedError

        def check_health(self, config):  # pragma: no cover
            return True

    def get_logger(name):
        return logging.getLogger(name)

    core_connector.ConnectorError = ConnectorError
    core_connector.Connector = Connector
    core_connector.get_logger = get_logger

    sys.modules["connectors"] = connectors_pkg
    sys.modules["connectors.core"] = core_pkg
    sys.modules["connectors.core.connector"] = core_connector


_install_framework_stubs()


CONNECTOR_DIR = Path(__file__).resolve().parent.parent / "ansible-automation"
PKG_ALIAS = "fsr_ansible_pkg"


def _load_module(name: str):
    """Import ``ansible-automation/<name>.py`` under an isolated package alias so
    its ``from .constants import ...`` relative imports resolve."""
    if PKG_ALIAS not in sys.modules:
        pkg = types.ModuleType(PKG_ALIAS)
        pkg.__path__ = [str(CONNECTOR_DIR)]
        sys.modules[PKG_ALIAS] = pkg

    dotted = f"{PKG_ALIAS}.{name}"
    if dotted in sys.modules:
        return sys.modules[dotted]

    # Preload constants so `from .constants import ...` in other modules works.
    if name != "constants":
        _load_module("constants")

    path = CONNECTOR_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(dotted, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[dotted] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def load_module():
    return _load_module
