# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""What ``InfrahubQueryProcessor.fetch_and_process`` says when a query does not work.

The lookup plugin and ``query_graphql`` show this message to the playbook author as it is. The client wrapper lets
every SDK error through, so a failed ``execute_graphql`` reaches the processor as an exception, and the processor
raises ``QueryExecutionError("Failed to execute the GraphQL query: <type>: <text>")`` chained to it.
"""

from __future__ import annotations

import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils import infrahub_utils as iu
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import QueryExecutionError, describe_error
from infrahub_sdk.exceptions import GraphQLError, ServerNotResponsiveError

QUERY = {"ZoneBNG": {"edges": {"node": {"name": {"value": None}}}}}
RENDERED = "query { ZoneBNG { edges { node { name { value } } } } }"


def _processor(mocker, *, side_effect=None, return_value=None):
    """A query processor whose ``execute_graphql`` behaves as the test asks."""
    wrapper = mocker.MagicMock()
    wrapper._render_query.return_value = RENDERED
    wrapper.execute_graphql.side_effect = side_effect
    if side_effect is None:
        wrapper.execute_graphql.return_value = return_value
    return iu.InfrahubQueryProcessor(client=wrapper)


@pytest.mark.parametrize(
    "error",
    [
        GraphQLError(errors=[{"message": "Zone 'bng' does not exist"}]),
        ServerNotResponsiveError(url="https://infrahub.example"),
        RuntimeError("Server returned HTTP 502"),
    ],
    ids=["graphql_error", "server_not_responsive", "unexpected_error"],
)
def test_failure_names_the_cause_and_chains_it(mocker, error):
    """The message is the fixed prefix and ``"<type>: <text>"`` of the SDK error, and the error is the cause."""
    processor = _processor(mocker, side_effect=error)

    with pytest.raises(QueryExecutionError) as excinfo:
        processor.fetch_and_process(query=QUERY)

    assert str(excinfo.value) == f"Failed to execute the GraphQL query: {describe_error(error)}"
    # The cause is chained, so `-vvv` and any traceback still reach the SDK error.
    assert excinfo.value.__cause__ is error


def test_failure_message_does_not_send_the_author_to_verbose_output(mocker):
    """The cause is in the message, so it no longer points at a line logged above or at ``-vvv``."""
    processor = _processor(mocker, side_effect=RuntimeError("boom"))

    with pytest.raises(Exception) as excinfo:
        processor.fetch_and_process(query=QUERY)

    message = str(excinfo.value)
    assert "-vvv" not in message
    assert "logged above" not in message
    assert RENDERED not in message


def test_typo_free_message(mocker):
    """The word is "GraphQL". Pinned because the old message shipped `grapqhl`."""
    processor = _processor(mocker, side_effect=RuntimeError("boom"))

    with pytest.raises(Exception) as excinfo:
        processor.fetch_and_process(query=QUERY)

    assert "grapqhl" not in str(excinfo.value)


def test_successful_query_is_returned_unchanged(mocker):
    """The happy path is untouched: a query response comes back as-is."""
    payload = {"ZoneBNG": {"edges": [{"node": {"name": {"value": "bng-01"}}}]}}
    processor = _processor(mocker, return_value=payload)

    assert processor.fetch_and_process(query=QUERY) == payload


def test_empty_response_is_a_valid_answer(mocker):
    """An empty response from a successful query is returned, not reported as a failure."""
    processor = _processor(mocker, return_value={})

    assert processor.fetch_and_process(query=QUERY) == {}
