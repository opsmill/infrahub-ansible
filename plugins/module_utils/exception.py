# Copyright (c) 2025 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

try:
    from infrahub_sdk.exceptions import (
        GraphQLError,
        NodeInvalidError,
        NodeNotFoundError,
    )

    HAS_INFRAHUBCLIENT = True
except ImportError:
    HAS_INFRAHUBCLIENT = False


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
