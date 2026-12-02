# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Resolve Infrahub connection options and construct a synchronous client wrapper."""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

WrapperT = TypeVar("WrapperT")


class ConnectionOptionsError(ValueError):
    """An endpoint, token, or TLS option needed for a connection is invalid."""


@dataclass(frozen=True)
class InfrahubConnection(Generic[WrapperT]):
    """A connected wrapper and the resolved options inventory needs for its cache key."""

    wrapper: WrapperT = field(repr=False)
    api_endpoint: str
    token: str = field(repr=False)
    branch: str = "main"
    timeout: int = 10
    validate_certs: bool = True


def connect_infrahub(
    args: Mapping[str, Any],
    *,
    factory: Callable[..., WrapperT],
    display: Any | None = None,
    existing: WrapperT | None = None,
) -> InfrahubConnection[WrapperT]:
    """Apply the shared connection rules and return a connected wrapper.

    ``factory`` is supplied by the caller so this module can also be imported from
    ``infrahub_utils.py`` without an import cycle. An injected wrapper is still
    subject to the same option validation, but is not constructed again.
    """
    api_endpoint = args.get("api_endpoint") or os.getenv("INFRAHUB_ADDRESS")
    token = args.get("token") or os.getenv("INFRAHUB_API_TOKEN")
    if api_endpoint is None:
        raise ConnectionOptionsError("Missing Infrahub API Endpoint")
    if token is None:
        raise ConnectionOptionsError("Missing Infrahub TOKEN")

    validate_certs = args.get("validate_certs", True)
    if not isinstance(validate_certs, bool):
        raise ConnectionOptionsError("validate_certs must be a boolean")

    api_endpoint = api_endpoint.strip("/")
    branch = args.get("branch") or "main"
    timeout = args.get("timeout")
    if timeout is None:
        timeout = 10

    if existing is None:
        kwargs: dict[str, Any] = {
            "api_endpoint": api_endpoint,
            "token": str(token),
            "branch": branch,
            "timeout": timeout,
            "validate_certs": validate_certs,
        }
        if display is not None:
            kwargs["display"] = display
        wrapper = factory(**kwargs)
    else:
        wrapper = existing

    return InfrahubConnection(
        wrapper=wrapper,
        api_endpoint=api_endpoint,
        token=str(token),
        branch=branch,
        timeout=timeout,
        validate_certs=validate_certs,
    )
