# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Minimal self-contained schema for the module integration tests.

``TestingThing`` (unique ``name`` + optional ``description``) has no
relationships, to exercise the node module's create / update / idempotent /
delete and check-mode behaviour on attributes.

``TestingDevice`` has an optional cardinality-one ``site`` and an optional
cardinality-many ``tags``, to exercise the relationships that the node module
writes.

``TestingPort`` inherits from the ``TestingEndpoint`` generic and adds a
cardinality-one ``site`` that the generic does not have, to exercise an update
that uses the generic as ``kind``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from infrahub_sdk.schema.main import AttributeKind, GenericSchema, NodeSchema, RelationshipKind, SchemaRoot
from infrahub_sdk.schema.main import AttributeSchema as Attr
from infrahub_sdk.schema.main import RelationshipSchema as Rel

if TYPE_CHECKING:
    from collections.abc import Callable

    from infrahub_sdk import InfrahubClientSync

NAMESPACE = "Testing"
THING = f"{NAMESPACE}Thing"
ENDPOINT = f"{NAMESPACE}Endpoint"
PORT = f"{NAMESPACE}Port"
SITE = f"{NAMESPACE}Site"
DEVICE = f"{NAMESPACE}Device"
TAG = f"{NAMESPACE}Tag"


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
    )
    endpoint = GenericSchema(
        name="Endpoint",
        namespace=NAMESPACE,
        human_friendly_id=["name__value"],
        attributes=[
            Attr(name="name", kind=AttributeKind.TEXT, unique=True),
            Attr(name="description", kind=AttributeKind.TEXT, optional=True),
        ],
    )
    site = NodeSchema(
        name="Site",
        namespace=NAMESPACE,
        human_friendly_id=["name__value"],
        attributes=[Attr(name="name", kind=AttributeKind.TEXT, unique=True)],
    )
    port = NodeSchema(
        name="Port",
        namespace=NAMESPACE,
        inherit_from=[ENDPOINT],
        human_friendly_id=["name__value"],
        relationships=[
            Rel(name="site", peer=SITE, kind=RelationshipKind.ATTRIBUTE, cardinality="one", optional=True),
        ],
    )
    tag = NodeSchema(
        name="Tag",
        namespace=NAMESPACE,
        human_friendly_id=["name__value"],
        # Infrahub returns the peers in this order, and the node module compares the lists in order.
        order_by=["name__value"],
        attributes=[Attr(name="name", kind=AttributeKind.TEXT, unique=True)],
    )
    device = NodeSchema(
        name="Device",
        namespace=NAMESPACE,
        human_friendly_id=["name__value"],
        attributes=[Attr(name="name", kind=AttributeKind.TEXT, unique=True)],
        relationships=[
            Rel(name="site", peer=SITE, kind=RelationshipKind.ATTRIBUTE, cardinality="one", optional=True),
            Rel(name="tags", peer=TAG, kind=RelationshipKind.ATTRIBUTE, cardinality="many", optional=True),
        ],
    )
    return SchemaRoot(version="1.0", generics=[endpoint], nodes=[thing, site, port, tag, device])


def load_schema(
    client: InfrahubClientSync, branch: str | None = None, loader: Callable[..., Any] | None = None
) -> None:
    """Load the test schema (on ``branch`` if given, else default).

    ``loader`` is the retrying ``schema.load`` from the integration harness; the
    direct call is the fallback for anyone driving this outside pytest.
    """
    kwargs = {"branch": branch} if branch else {}
    load = loader or (lambda schemas, **kw: client.schema.load(schemas=schemas, wait_until_converged=True, **kw))
    resp = load([build_schema().to_schema_dict()], **kwargs)
    if resp.errors:
        raise RuntimeError(f"schema load failed: {resp.errors}")
