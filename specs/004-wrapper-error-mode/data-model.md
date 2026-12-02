# Data Model: One Error Mode for the Infrahub Client Wrapper

This feature stores no data. Its "model" is the classification of an error raised by a call to Infrahub, which every
entry point applies in the same order.

## Error classification

| Class | Members | Reported as |
|---|---|---|
| Expected absence | A missing node, branch, or schema at a lookup that explicitly permits it | The entry point's existing not-found or already-absent result (FR-003) |
| Failure | Every other exception, including `NodeInvalidError`, `AuthenticationError`, `GraphQLError`, `ServerNotReachableError`, `ServerNotResponsiveError`, `httpx.HTTPStatusError`, and exceptions raised below the SDK | `"<type name>: <text>"` in the entry point's failure message (FR-002) |

### Rules

1. Classify an expected missing node only at the node lookup. A missing branch or schema outside an operation that
   explicitly permits absence is a failure. In SDK 1.24 these errors inherit from `GraphQLError`.
2. `NodeInvalidError` inherits from `NodeNotFoundError` but is a failure; `is_node_absence` excludes it.
3. A description uses the error's class name and text. For `GraphQLError`, the text joins only the `message` values
   in `exc.errors`, without the query or variables. Whitespace becomes one line. Empty text yields the class name alone.
4. Without the SDK, plugins stop earlier with "infrahub_sdk must be installed".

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
