# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit cover for the integration harness's collection staging and broker address.

The staging branch only runs where no ancestor directory provides the
``ansible_collections`` layout -- which is every CI checkout and no developer
checkout. That is exactly the shape of thing that stays broken for weeks, so it
is asserted here, in the suite that runs on every pull request, rather than only
in the nightly that needs docker.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

import pytest

_INTEGRATION_ROOT = Path(__file__).resolve().parents[1] / "integration"
if str(_INTEGRATION_ROOT) not in sys.path:
    sys.path.insert(0, str(_INTEGRATION_ROOT))

import _harness

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _remove_staged_roots(monkeypatch: pytest.MonkeyPatch):
    """Delete the staging trees these tests create.

    `_staged_collection_root` mkdtemps outside the repo and hands the path back with
    nobody owning it, so every call leaks a `/tmp/infrahub-ansible-collection-*` tree.
    Three tests here reach it -- two directly, one through `collection_root` -- and
    this suite runs on every pull request, so a developer's `/tmp` accumulates a pair
    per run.

    Patched rather than cleaned per-test so a test added later is covered without
    remembering to opt in. `rmtree` unlinks the symlink into the checkout rather than
    descending through it.
    """
    staged: list[Path] = []
    stage = _harness._staged_collection_root

    def record() -> Path:
        root = stage()
        staged.append(root)
        return root

    monkeypatch.setattr(_harness, "_staged_collection_root", record)
    yield
    for root in staged:
        shutil.rmtree(root, ignore_errors=True)


def test_staging_puts_the_collection_where_ansible_looks_for_it():
    """`opsmill.infrahub` only resolves from a `<root>/ansible_collections/opsmill/infrahub` path."""
    staging = _harness._staged_collection_root()

    link = staging.joinpath(*_harness.COLLECTION_PATH)
    assert link.is_symlink()
    # Resolving through the link has to reach this checkout's real plugin files.
    assert (link / "plugins" / "inventory" / "inventory.py").is_file()
    assert (link / "plugins" / "module_utils" / "infrahub_utils.py").is_file()


def test_staging_lives_outside_the_repository():
    """A link planted inside the repo would point at its own ancestor.

    The collection loader walks the tree it is given; a self-referential link makes
    that walk descend through the checkout into itself.
    """
    staging = _harness._staged_collection_root()

    assert REPO_ROOT not in staging.parents
    assert staging != REPO_ROOT


def _fake_checkout(base: Path, *, with_layout: bool) -> Path:
    """A stand-in checkout to walk up from, with or without the collections layout."""
    workspace = base / "workspace"
    checkout = (
        workspace / "ansible_collections" / "opsmill" / "infrahub" if with_layout else workspace / "infrahub-ansible"
    )
    start = checkout / "tests" / "integration" / "_harness.py"
    start.parent.mkdir(parents=True)
    start.touch()
    return start


def test_collection_root_prefers_an_existing_layout(tmp_path: Path):
    """A developer checkout already sits under `ansible_collections`; don't stage over it.

    Asserted as an identity, not by probing the returned path for the layout: a staged
    tree also contains `ansible_collections/opsmill/infrahub`, so `is_dir()` on the
    result holds in *both* branches and would pass even if this always staged.
    """
    start = _fake_checkout(tmp_path, with_layout=True)

    assert _harness.collection_root(start) == tmp_path / "workspace"


def test_collection_root_stages_when_nothing_provides_the_layout(tmp_path: Path):
    """The CI shape: a plain checkout with no `ansible_collections` ancestor to find."""
    start = _fake_checkout(tmp_path, with_layout=False)

    root = _harness.collection_root(start)

    assert root != tmp_path / "workspace"
    # Staged, and pointing back at the real checkout rather than the fake one.
    assert (root / "ansible_collections" / "opsmill" / "infrahub").is_symlink()
    assert (root / "ansible_collections" / "opsmill" / "infrahub" / "plugins").is_dir()


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        pytest.param({}, None, id="unset"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": ""}, None, id="empty"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "1.11.11"}, None, id="1.11.11"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "1.12"}, None, id="1.12"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "1.12.7"}, None, id="1.12.7"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "stable"}, None, id="stable"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "1.13"}, "cache", id="1.13"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "1.13.0b1"}, "cache", id="1.13.0b1"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "2.0.0"}, "cache", id="2.0.0"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "develop"}, "cache", id="develop"),
        pytest.param({"INFRAHUB_TESTING_IMAGE_VER": "dev-20261231-9141231"}, "cache", id="dev"),
        pytest.param(
            {"INFRAHUB_TESTING_IMAGE_VER": "develop", "INFRAHUB_TESTING_BROKER_ADDRESS": "broker"},
            "broker",
            id="explicit-address-wins",
        ),
    ],
)
def test_broker_address_follows_the_infrahub_version(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str], expected: str | None
):
    """The harness sets the address when it is imported, so the test runs the module again."""
    spec = importlib.util.spec_from_file_location("_harness_under_test", _harness.__file__)
    with monkeypatch.context() as patch:
        patch.setattr(os, "environ", environment)
        spec.loader.exec_module(importlib.util.module_from_spec(spec))

    assert environment.get("INFRAHUB_TESTING_BROKER_ADDRESS") == expected
