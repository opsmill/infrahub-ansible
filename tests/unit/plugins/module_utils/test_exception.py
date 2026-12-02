"""Classification of errors raised by a call to Infrahub, and the wrapper that lets them through.

Rules are in specs/004-wrapper-error-mode/data-model.md: absence is tested before any broader
class, `NodeInvalidError` is a failure, and a description is `"<type>: <text>"`.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils import infrahub_utils as iu
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import (
    describe_error,
    is_absence,
    is_node_absence,
)
from infrahub_sdk import Config, InfrahubClientSync
from infrahub_sdk.exceptions import (
    AuthenticationError,
    BranchNotFoundError,
    GraphQLError,
    NodeInvalidError,
    NodeNotFoundError,
    SchemaNotFoundError,
    ServerNotReachableError,
)

ADDRESS = "http://infrahub.test"


@pytest.mark.parametrize(
    "exc",
    [
        NodeNotFoundError(identifier={"id": ["abc"]}, node_type="BuiltinTag"),
        BranchNotFoundError(identifier="feature-1"),
        SchemaNotFoundError(identifier="BuiltinTag"),
    ],
    ids=lambda exc: type(exc).__name__,
)
def test_is_absence_true_for_not_found_errors(exc):
    assert is_absence(exc) is True


@pytest.mark.parametrize(
    "exc",
    [
        NodeInvalidError(identifier={"id": ["abc"]}, node_type="BuiltinTag"),
        GraphQLError(errors=[{"message": "bad field"}], query="query { x }"),
        AuthenticationError(message="token expired"),
        ServerNotReachableError(address=ADDRESS),
        ValueError("not an SDK error"),
    ],
    ids=lambda exc: type(exc).__name__,
)
def test_is_absence_false_for_failures(exc):
    assert is_absence(exc) is False


def test_is_absence_false_without_sdk(monkeypatch):
    from ansible_collections.opsmill.infrahub.plugins.module_utils import exception

    monkeypatch.setattr(exception, "HAS_INFRAHUBCLIENT", False)
    assert exception.is_absence(SchemaNotFoundError(identifier="BuiltinTag")) is False


def test_describe_error_names_type_and_text():
    exc = ServerNotReachableError(address=ADDRESS)
    assert describe_error(exc) == f"ServerNotReachableError: Unable to connect to '{ADDRESS}'."


def test_describe_error_type_alone_when_text_empty():
    assert describe_error(GraphQLError(errors=[], message="")) == "GraphQLError"
    assert describe_error(ValueError()) == "ValueError"


def test_describe_error_omits_graphql_query_and_flattens_messages():
    exc = GraphQLError(
        errors=[{"message": "bad\n field"}, {"message": "another\tproblem"}],
        query="query { secretToken }",
    )
    assert describe_error(exc) == "GraphQLError: bad field; another problem"
    assert "secretToken" not in describe_error(exc)
    assert describe_error(RuntimeError("first\nsecond")) == "RuntimeError: first second"


def test_node_absence_excludes_other_not_found_errors():
    assert is_node_absence(NodeNotFoundError(identifier={"id": ["abc"]}, node_type="BuiltinTag"))
    assert not is_node_absence(NodeInvalidError(identifier={"id": ["abc"]}, node_type="BuiltinTag"))
    assert not is_node_absence(BranchNotFoundError(identifier="missing"))
    assert not is_node_absence(SchemaNotFoundError(identifier="MissingKind"))


def _wrapper_with_display():
    return iu.InfrahubclientWrapper(api_endpoint=ADDRESS, token="unit-test-token", display=MagicMock())


def _wrapper_without_display():
    return iu.InfrahubclientWrapper(api_endpoint=ADDRESS, token="unit-test-token")


def _wrapper_from_new():
    wrapper = iu.InfrahubclientWrapper.__new__(iu.InfrahubclientWrapper)
    wrapper.client = InfrahubClientSync(config=Config(address=ADDRESS, api_token="unit-test-token"))
    return wrapper


@pytest.mark.parametrize(
    "build",
    [_wrapper_with_display, _wrapper_without_display, _wrapper_from_new],
    ids=["with_display", "without_display", "via_new"],
)
@pytest.mark.httpx_mock(can_send_already_matched_responses=True)
def test_wrapper_lets_sdk_error_through_however_built(build, httpx_mock):
    """FR-001: however the wrapper is built, a failed call raises the SDK's own error."""
    httpx_mock.add_exception(httpx.ConnectError("connection refused"))
    wrapper = build()
    display = getattr(wrapper, "display", None)

    with pytest.raises(ServerNotReachableError):
        wrapper.fetch_single_node(kind="BuiltinTag", id="abc")

    if isinstance(display, MagicMock):
        assert display.mock_calls == []
