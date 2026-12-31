# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Which handler ``handle_infrahub_exceptions`` uses for each SDK error.

The not-found tests run under both class hierarchies of the SDK, see the
``not_found_errors`` fixture.
"""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import handle_infrahub_exceptions
from infrahub_sdk.exceptions import GraphQLError


def _call(error, display=None):
    """Raise ``error`` inside a function that the real decorator wraps."""

    @handle_infrahub_exceptions(display=display)
    def operation():
        raise error

    return operation()


def test_missing_branch_keeps_its_class_without_display(not_found_errors):
    """The ``branch`` module recognizes a missing branch by this exact class."""
    error = not_found_errors.branch(identifier="feature-x")

    with pytest.raises(not_found_errors.branch) as excinfo:
        _call(error)

    assert excinfo.value is error


def test_missing_branch_is_reported_as_a_branch_with_display(mocker, not_found_errors):
    display = mocker.Mock()

    assert _call(not_found_errors.branch(identifier="feature-x"), display=display) is None

    display.warning.assert_called_once_with("An error occurred while looking for a Branch in Infrahub. ()")
    display.verbose.assert_any_call(
        "Full error: Unable to find the branch 'feature-x' in the Database.",
        caplevel=2,
    )


def test_missing_schema_is_reported_as_a_schema_with_display(mocker, not_found_errors):
    display = mocker.Mock()

    assert _call(not_found_errors.schema(identifier="InfraFile"), display=display) is None

    display.warning.assert_called_once_with("An error occurred while looking for a Schema in Infrahub. ()")
    display.verbose.assert_any_call("Full error: Unable to find the schema 'InfraFile'.", caplevel=2)


def test_missing_schema_is_chained_as_the_cause_without_display(not_found_errors):
    """Only the schema handler chains the error: the ``GraphQLError`` handler sets no cause."""
    error = not_found_errors.schema(identifier="InfraFile")

    with pytest.raises(Exception, match="Unable to find the schema 'InfraFile'") as excinfo:
        _call(error)

    assert excinfo.value.__class__ is Exception
    assert excinfo.value.__cause__ is error


def test_other_graphql_error_is_reported_with_its_reason_with_display(mocker):
    display = mocker.Mock()

    assert _call(GraphQLError(errors=[{"message": "first"}, {"message": "second"}]), display=display) is None

    assert [call.args[0] for call in display.warning.call_args_list] == [
        "A GraphQL error occurred while executing Infrahub operation. ()",
        "Reason: first, second",
    ]


def test_other_graphql_error_is_raised_as_a_plain_exception_without_display():
    error = GraphQLError(errors=[{"message": "first"}])

    with pytest.raises(Exception, match="first") as excinfo:
        _call(error)

    assert excinfo.value.__class__ is Exception
    assert excinfo.value.args == (error,)
