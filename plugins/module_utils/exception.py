# Copyright (c) 2025 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

try:
    from infrahub_sdk.exceptions import (
        BranchNotFoundError,
        GraphQLError,
        NodeInvalidError,
        NodeNotFoundError,
        SchemaNotFoundError,
    )

    HAS_INFRAHUBCLIENT = True
except ImportError:
    HAS_INFRAHUBCLIENT = False


def is_absence(exc: BaseException) -> bool:
    """Return whether the error says that the requested node, branch or schema does not exist.

    Every other error is a failure. The SDK makes the three absence classes subclasses of
    `GraphQLError`, so callers test this before any broader class. `NodeInvalidError` is a
    subclass of `NodeNotFoundError` but reports a node of the wrong kind, so it is a failure.
    Without the SDK, nothing is an absence.
    """
    if not HAS_INFRAHUBCLIENT:
        return False
    if isinstance(exc, NodeInvalidError):
        return False
    return isinstance(exc, (NodeNotFoundError, BranchNotFoundError, SchemaNotFoundError))


def is_node_absence(exc: BaseException) -> bool:
    """Return whether a node lookup failed because the node does not exist."""
    return HAS_INFRAHUBCLIENT and isinstance(exc, NodeNotFoundError) and not isinstance(exc, NodeInvalidError)


def describe_error(exc: BaseException) -> str:
    """Describe an error on one line without including a GraphQL query or variables."""
    if HAS_INFRAHUBCLIENT and isinstance(exc, GraphQLError):
        text = "; ".join(str(error.get("message", "")) for error in exc.errors or [] if error.get("message"))
    else:
        text = str(exc)
    text = " ".join(text.split())
    name = type(exc).__name__
    return f"{name}: {text}" if text else name


class QueryExecutionError(Exception):
    """A query processor failure whose message already describes its cause."""
