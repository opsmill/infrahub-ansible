# Data Model: One Error Mode for the Infrahub Client Wrapper

This feature stores no data. Its "model" is the classification of an error raised by a call to Infrahub, which every
entry point applies in the same order.

## Error classification

| Class | Members | Reported as |
|---|---|---|
| Absence | `NodeNotFoundError`, `BranchNotFoundError`, `SchemaNotFoundError` from `infrahub_sdk.exceptions` | The entry point's not-found message (FR-003) |
| Failure | Every other exception, including `NodeInvalidError`, `AuthenticationError`, `GraphQLError`, `ServerNotReachableError`, `ServerNotResponsiveError`, `httpx.HTTPStatusError`, and exceptions raised below the SDK | `"<type name>: <text>"` in the entry point's failure message (FR-002) |

### Rules

1. Absence is tested first. In SDK 1.24 the three absence classes are subclasses of `GraphQLError`, so a check for
   `GraphQLError` first would classify an absence as a failure.
2. `NodeInvalidError` is a subclass of `NodeNotFoundError` but is a failure. The absence test excludes it explicitly.
3. The description is built from the error itself: its class name and `str(exc)`. When `str(exc)` is empty, the class
   name alone.
4. When the SDK is not installed, nothing is an absence. Plugins already stop earlier with "infrahub_sdk must be
   installed".

## Where the classification is applied

| Entry point | Absence handling | Failure handling |
|---|---|---|
| Inventory, host kind | Missing schema: "no schema found" for that kind, run continues | Warning for that kind with the description, run continues; all kinds failed: run fails listing each kind's description |
| Inventory, peer warming | Not applicable (fetch by ids returns what exists) | Warning for that peer kind with the description |
| Lookup | Not applicable (a query returns data or an error) | Task fails with "Failed to execute the GraphQL query: <description>" |
| `query_graphql` | Not applicable | Same as lookup |
| `artifact_fetch` | "Unable to find …" (unchanged) | Task fails with the description |
| `artifact_generate` | "No artifact found for target …" (unchanged) | Task fails with the description |
| `object_file_fetch` | "{kind} node (id=…) not found" | Task fails with the description |
| `node`, `branch` modules | Unchanged (`_get_object` uses `raise_when_missing=False`; `_get_branch` catches `BranchNotFoundError`) | Unchanged message built from `str(exc)` |
