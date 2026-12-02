# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Make the collection loadable by Ansible's inventory plugin loader.

The inventory unit tests and the inventory rows of ``test_failure_matrix.py``
drive the real ``opsmill.infrahub.inventory`` plugin through ``inventory_loader``
so the options contributed by the ``constructed`` doc fragment (compose /
keyed_groups / groups / strict / leading_separator) are registered. That loader
resolves collections from ``ANSIBLE_COLLECTIONS_PATH``.

Point it at the collection shim that the top-level ``tests/unit/conftest.py``
builds (a temp dir containing ``ansible_collections/opsmill/infrahub`` symlinked
to the repo). Using the shim — rather than walking parents for an
``ansible_collections`` directory — works regardless of where the repo is checked
out (in CI it is not nested under such a path).

The loader must be initialised before a test module imports the collection, or
the loader cannot find the plugin; ``test_failure_matrix.py`` imports it at the
top, so this conftest sits above it. It is scoped to the plugin tests (not the
top-level conftest) so the other unit tests' import paths stay as they are.
"""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

import hashlib
import os
import tempfile
from pathlib import Path

_repo_root = Path(__file__).resolve().parents[3]
_repo_id = hashlib.sha256(str(_repo_root).encode()).hexdigest()[:12]
_shim = str(Path(tempfile.gettempdir()) / f"opsmill-infrahub-collection-shim-{_repo_id}")
_existing = os.environ.get("ANSIBLE_COLLECTIONS_PATH", "")
if _shim not in _existing.split(os.pathsep):
    os.environ["ANSIBLE_COLLECTIONS_PATH"] = os.pathsep.join(p for p in (_shim, _existing) if p)

# Initialise the collection-aware plugin loader against the path set above so
# inventory_loader.get("opsmill.infrahub.inventory") resolves the plugin.
from ansible.plugins.loader import init_plugin_loader

init_plugin_loader()
