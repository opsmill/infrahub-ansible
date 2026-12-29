# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Minimal self-contained schema for the module integration tests.

A single ``TestingThing`` kind (unique ``name``, optional ``description`` and
``tags``) is enough to exercise the node module's create / update / idempotent /
delete and check-mode behaviour, on an attribute and on a many relationship.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from infrahub_sdk.schema.main import AttributeKind, NodeSchema, RelationshipCardinality, SchemaRoot
from infrahub_sdk.schema.main import AttributeSchema as Attr
from infrahub_sdk.schema.main import RelationshipSchema as Rel

if TYPE_CHECKING:
    from collections.abc import Callable

    from infrahub_sdk import InfrahubClientSync

NAMESPACE = "Testing"
THING = f"{NAMESPACE}Thing"


def build_schema() -> SchemaRoot:
    thing = NodeSchema(
        name="Thing",
        namespace=NAMESPACE,
        default_filter="name__value",
        human_friendly_id=["name__value"],
        display_labels=["name__value"],
        attributes=[
            Attr(name="name", kind=AttributeKind.TEXT, unique=True),
            Attr(name="description", kind=AttributeKind.TEXT, optional=True),
        ],
        relationships=[
            Rel(name="tags", peer="BuiltinTag", cardinality=RelationshipCardinality.MANY, optional=True),
        ],
    )
    return SchemaRoot(version="1.0", nodes=[thing])


def load_schema(
    client: InfrahubClientSync, branch: str | None = None, loader: Callable[..., Any] | None = None
) -> None:
    """Load the TestingThing schema (on ``branch`` if given, else default).

    ``loader`` is the retrying ``schema.load`` from the integration harness; the
    direct call is the fallback for anyone driving this outside pytest.
    """
    kwargs = {"branch": branch} if branch else {}
    load = loader or (lambda schemas, **kw: client.schema.load(schemas=schemas, wait_until_converged=True, **kw))
    resp = load([build_schema().to_schema_dict()], **kwargs)
    if resp.errors:
        raise RuntimeError(f"schema load failed: {resp.errors}")
