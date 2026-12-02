"""Shared connection rules used by action, lookup, inventory, and module plugins."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils.connection import (
    ConnectionOptionsError,
    connect_infrahub,
)


def test_environment_fallback_defaults_and_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFRAHUB_ADDRESS", "https://infrahub.test///")
    monkeypatch.setenv("INFRAHUB_API_TOKEN", "secret-token")
    factory = Mock()

    connection = connect_infrahub({}, factory=factory)

    assert connection.api_endpoint == "https://infrahub.test"
    assert connection.branch == "main"
    assert connection.timeout == 10
    assert connection.validate_certs is True
    assert connection.wrapper is factory.return_value
    assert "secret-token" not in repr(connection)
    factory.assert_called_once_with(
        api_endpoint="https://infrahub.test",
        token="secret-token",
        branch="main",
        timeout=10,
        validate_certs=True,
    )


def test_explicit_options_override_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFRAHUB_ADDRESS", "https://fallback.test")
    monkeypatch.setenv("INFRAHUB_API_TOKEN", "fallback-token")
    factory = Mock()
    display = object()
    connection = connect_infrahub(
        {
            "api_endpoint": "https://selected.test/",
            "token": "selected-token",
            "branch": "test",
            "timeout": 60,
            "validate_certs": False,
        },
        factory=factory,
        display=display,
    )

    assert connection.token == "selected-token"
    factory.assert_called_once_with(
        api_endpoint="https://selected.test",
        token="selected-token",
        branch="test",
        timeout=60,
        validate_certs=False,
        display=display,
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({}, "Missing Infrahub API Endpoint"),
        ({"api_endpoint": "https://infrahub.test"}, "Missing Infrahub TOKEN"),
        (
            {"api_endpoint": "https://infrahub.test", "token": "secret", "validate_certs": "false"},
            "validate_certs must be a boolean",
        ),
    ],
)
def test_invalid_options_do_not_construct_wrapper(monkeypatch: pytest.MonkeyPatch, args: dict, message: str) -> None:
    monkeypatch.delenv("INFRAHUB_ADDRESS", raising=False)
    monkeypatch.delenv("INFRAHUB_API_TOKEN", raising=False)
    factory = Mock()
    with pytest.raises(ConnectionOptionsError, match=message):
        connect_infrahub(args, factory=factory)
    factory.assert_not_called()


def test_injected_wrapper_is_not_constructed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INFRAHUB_ADDRESS", raising=False)
    monkeypatch.delenv("INFRAHUB_API_TOKEN", raising=False)
    factory = Mock()
    wrapper = object()
    connection = connect_infrahub(
        {"api_endpoint": "https://infrahub.test", "token": "secret"},
        factory=factory,
        existing=wrapper,
    )
    assert connection.wrapper is wrapper
    factory.assert_not_called()
