"""Failure matrix: the message an operator reads when a call to Infrahub fails.

The rows to check are in specs/004-wrapper-error-mode/contracts/failure-messages.md. This module holds the
harness the matrix tests use:

- `failure`: a fixture, parametrized over the five failure types, that makes every HTTP request to the mock
  Infrahub fail that way and tells the test which SDK error the failure produces;
- `captured_display`: a fixture that records every line Ansible's `Display` prints;
- `assert_reported_once`: checks that the cause appears exactly once and that the token appears nowhere.

The self-tests at the end pin the SDK error type of each failure and the helper's counting rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from unittest.mock import patch

import httpx
import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import describe_error
from infrahub_sdk import Config, InfrahubClientSync
from infrahub_sdk.exceptions import (
    AuthenticationError,
    GraphQLError,
    ServerNotReachableError,
    ServerNotResponsiveError,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

ADDRESS = "http://infrahub.failure-matrix.test"
# A fake token. The matrix tests check that it appears nowhere in a message or the output.
FAKE_TOKEN = "fm-token-5c0ffee5-do-not-print"
DISPLAY_METHODS = ("display", "warning", "error", "deprecated", "verbose", "v", "vv", "vvv", "vvvv", "vvvvv", "debug")


@dataclass(frozen=True)
class FailureCase:
    """One way a call to Infrahub fails, and the SDK error type the call raises because of it."""

    name: str
    install: Callable[[object], None]
    error_type: type[BaseException]


def _install_unreachable(httpx_mock) -> None:
    httpx_mock.add_exception(httpx.ConnectError("connection refused"), is_reusable=True, is_optional=True)


def _install_timeout(httpx_mock) -> None:
    httpx_mock.add_exception(httpx.ReadTimeout("read timed out"), is_reusable=True, is_optional=True)


def _install_status(status_code: int) -> Callable[[object], None]:
    def install(httpx_mock) -> None:
        httpx_mock.add_response(
            status_code=status_code,
            json={"errors": [{"message": f"request refused with status {status_code}"}]},
            is_reusable=True,
            is_optional=True,
        )

    return install


def _install_graphql_errors(httpx_mock) -> None:
    httpx_mock.add_response(
        json={"data": None, "errors": [{"message": "Cannot query field 'nope' on type 'Query'."}]},
        is_reusable=True,
        is_optional=True,
    )


FAILURE_CASES = [
    FailureCase("unreachable", _install_unreachable, ServerNotReachableError),
    FailureCase("timeout", _install_timeout, ServerNotResponsiveError),
    FailureCase("http_401", _install_status(401), AuthenticationError),
    FailureCase("http_403", _install_status(403), AuthenticationError),
    FailureCase("graphql_errors", _install_graphql_errors, GraphQLError),
]


@pytest.fixture(params=FAILURE_CASES, ids=lambda case: case.name)
def failure(request, httpx_mock) -> FailureCase:
    """Make every request to the mock Infrahub fail in one of the five ways."""
    case: FailureCase = request.param
    case.install(httpx_mock)
    return case


@dataclass
class CapturedDisplay:
    """Every line printed through Ansible's `Display`, in order, with the method that printed it."""

    lines: list[tuple[str, str]] = field(default_factory=list)

    @property
    def output(self) -> str:
        return "\n".join(text for _, text in self.lines)


@pytest.fixture
def captured_display() -> Iterator[CapturedDisplay]:
    """Record what Ansible's `Display` prints, at every level, instead of printing it."""
    captured = CapturedDisplay()

    def recorder(method: str) -> Callable[..., None]:
        def record(_self, msg: object = "", *args: object, **kwargs: object) -> None:
            captured.lines.append((method, str(msg)))

        return record

    patches = [patch(f"ansible.utils.display.Display.{name}", recorder(name)) for name in DISPLAY_METHODS]
    for active in patches:
        active.start()
    try:
        yield captured
    finally:
        for active in reversed(patches):
            active.stop()


def make_client(timeout: int = 1) -> InfrahubClientSync:
    """A synchronous SDK client pointed at the mock Infrahub, using the fake token."""
    return InfrahubClientSync(config=Config(address=ADDRESS, api_token=FAKE_TOKEN, timeout=timeout))


def assert_reported_once(message: str, captured_output: str | list[str], cause: str) -> None:
    """Check that the operator reads the cause exactly once and never reads the token.

    Counting rule: `cause` (usually `describe_error(exc)`) must occur exactly once in the text formed by
    `message` (the failure message of the task or inventory run) and `captured_output` (everything
    `Display` printed). `FAKE_TOKEN` must occur in neither.
    """
    output = captured_output if isinstance(captured_output, str) else "\n".join(captured_output)
    combined = f"{message}\n{output}"
    occurrences = combined.count(cause)
    assert occurrences == 1, f"expected the cause once, found it {occurrences} times: {cause!r}\n---\n{combined}"
    assert FAKE_TOKEN not in combined, "the API token appears in the message or the output"


# Self-tests of the harness.


def test_failure_raises_expected_sdk_error(failure):
    """Each failure fixture produces the SDK error type it declares."""
    with pytest.raises(failure.error_type) as excinfo:
        make_client().execute_graphql(query="query { nope }")
    assert describe_error(excinfo.value).startswith(f"{failure.error_type.__name__}: ")
    assert FAKE_TOKEN not in str(excinfo.value)


def test_captured_display_records_every_level(captured_display):
    from ansible.utils.display import Display

    display = Display()
    display.warning("warned")
    display.vvv("verbose detail")
    display.error("failed")
    assert [method for method, _ in captured_display.lines] == ["warning", "vvv", "error"]
    assert "verbose detail" in captured_display.output


def test_assert_reported_once_accepts_one_occurrence():
    assert_reported_once("Task failed: GraphQLError: boom", ["unrelated line"], "GraphQLError: boom")


@pytest.mark.parametrize(
    ("message", "output"),
    [
        ("Task failed", []),
        ("Task failed: GraphQLError: boom", ["GraphQLError: boom"]),
        ("Task failed: GraphQLError: boom", [f"token={FAKE_TOKEN}"]),
    ],
    ids=["cause_missing", "cause_twice", "token_leaked"],
)
def test_assert_reported_once_rejects(message, output):
    with pytest.raises(AssertionError):
        assert_reported_once(message, output, "GraphQLError: boom")
