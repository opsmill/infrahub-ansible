# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Fixtures shared by the plugin unit tests."""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

from types import SimpleNamespace

import pytest
from infrahub_sdk.exceptions import BranchNotFoundError, GraphQLError, SchemaNotFoundError


class _GraphQLBranchNotFoundError(GraphQLError):
    """``BranchNotFoundError`` as infrahub-sdk 1.24.0 and later define it: a subclass of ``GraphQLError``."""

    def __init__(self, identifier):
        super().__init__(errors=[])
        self.message = f"Unable to find the branch '{identifier}' in the Database."
        self.args = (self.message,)


class _GraphQLSchemaNotFoundError(GraphQLError):
    """``SchemaNotFoundError`` as infrahub-sdk 1.24.0 and later define it: a subclass of ``GraphQLError``."""

    def __init__(self, identifier):
        super().__init__(errors=[])
        self.message = f"Unable to find the schema '{identifier}'."
        self.args = (self.message,)


@pytest.fixture(params=["installed_sdk", "sdk_1_24_hierarchy"])
def not_found_errors(request, monkeypatch):
    """The not-found errors of the SDK, under each class hierarchy the collection supports.

    Before infrahub-sdk 1.24.0 ``BranchNotFoundError`` and ``SchemaNotFoundError`` have no
    link to ``GraphQLError``; from 1.24.0 they are subclasses of it. ``uv.lock`` can hold
    either kind of release, and a test that relied on the installed one alone would pass with
    an earlier release whatever the order of the ``except`` clauses.

    ``installed_sdk`` gives the classes of the installed release. ``sdk_1_24_hierarchy`` puts
    classes with the later hierarchy in the two collection modules that import them, so the
    code under test is still the collection's own.
    """
    if request.param == "installed_sdk":
        return SimpleNamespace(branch=BranchNotFoundError, schema=SchemaNotFoundError)

    # Imported here because the inventory tests need Ansible's plugin loader set up before the first collection import.
    from ansible_collections.opsmill.infrahub.plugins.module_utils import exception, infrahub_utils

    for module in (exception, infrahub_utils):
        monkeypatch.setattr(module, "BranchNotFoundError", _GraphQLBranchNotFoundError)
        monkeypatch.setattr(module, "SchemaNotFoundError", _GraphQLSchemaNotFoundError)
    return SimpleNamespace(branch=_GraphQLBranchNotFoundError, schema=_GraphQLSchemaNotFoundError)
