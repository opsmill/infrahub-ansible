# Contract: Messages an Operator Reads When a Call to Infrahub Fails

This is the user-facing interface this feature changes. Every row is checked by the failure-matrix tests
(see [quickstart.md](../quickstart.md)). `<description>` is `"<error type>: <error text>"`, for example
`ServerNotReachableError: Unable to connect to 'https://infrahub.example.com'.`

Wording outside `<description>` is kept from today, except where a row says "changed".

## Failure (any error that is not an absence)

| Entry point | Before | After |
|---|---|---|
| Inventory, one of several kinds fails | Warning from the wrapper, then "Failed to fetch_nodes for kind 'X'" never fires; the kind is recorded as "fetch failed; a line was logged for it above -- re-run with -vvv for the reason" | One warning: `Failed to fetch_nodes for kind 'X': <description>`; the other kinds' hosts are returned |
| Inventory, schema lookup for one of several kinds fails | The wrapper logs the failure, then the processor warns `No schema available for kind 'X', skipping it` and records `no schema found, or the schema lookup failed` | One warning: `Failed to fetch schema for kind 'X': <description>`; the other kinds' hosts are returned |
| Inventory, every kind fails | `No nodes could be fetched. Failures -- X: fetch failed; a line was logged for it above -- re-run with -vvv for the reason` | `No nodes could be fetched. Failures -- X: <description>` |
| Inventory, peer kind fails | Warning from the wrapper, then `Failed to fetch peers for kind 'X': fetch failed; a line was logged for it above -- re-run with -vvv for the reason` | One warning: `Failed to fetch peers for kind 'X': <description>` |
| Lookup plugin | Warning from the wrapper, then `Failed to execute the GraphQL query: the call returned no response. A line was logged above … re-run with -vvv to see the reason itself.` | `Failed to execute the GraphQL query: <description>` |
| `query_graphql` | Same as lookup | Same as lookup |
| `artifact_fetch` | Warning from the wrapper, then `Unable to find '<name>' for '<target>'.` or `Unable to find artifact with id '<id>'` | `<description>` |
| `artifact_fetch`, storage returns 401/403 | Task succeeds and returns the error page as `text`/`json` | `AuthenticationError: <text>` |
| `artifact_fetch`, storage returns another non-success status | Task succeeds and returns the error page | `HTTPStatusError: <status line and URL>` |
| `artifact_generate` | Warning from the wrapper, then `No artifact found for target '<id>' with filters: …` | `<description>` |
| `artifact_generate`, generate request fails | `Failed to trigger artifact regeneration for definition '<id>': <text>` | `Failed to trigger artifact regeneration for definition '<id>': <description>` |
| `object_file_fetch` | Warning from the wrapper, then `Failed to fetch <kind> node (id=<id>). Check Infrahub server logs or run with -vvv for details.` | `<description>` |
| `node`, `branch`, `schema` modules | Message built from the error's text | Unchanged, except the next row |
| `branch` module, branch lookup fails | `An error occurred while retrieving InfrahubBranch <name> due to <class 'Exception'> <text>` | Changed: `An error occurred while retrieving InfrahubBranch <name> due to <class '<SDK error class>'> <text>`, for example `<class 'infrahub_sdk.exceptions.base.ServerNotReachableError'>` |

## Absence

| Entry point | Before | After |
|---|---|---|
| Inventory, kind with no schema | `No schema available for kind 'X', skipping it`; recorded as "no schema found, or the schema lookup failed" | Changed: the recorded reason is `no schema found` |
| `artifact_fetch` | `Unable to find '<name>' for '<target>'.` or `Unable to find artifact with id '<id>'` | Unchanged |
| `artifact_generate` | `No artifact found for target '<id>' with filters: …` | Unchanged |
| `object_file_fetch` | `Failed to fetch <kind> node (id=<id>). Check Infrahub server logs or run with -vvv for details.` | Changed: `<kind> node (id=<id>) not found` |
| `branch` module, `state: absent`, branch missing | Before SDK 1.24: reported as already absent. With SDK 1.24 before this change: failed because the wrapper caught the absence as a GraphQL error (research R2). | With SDK 1.24: reports already absent again. |
| `node` module, node missing | The node is created (`state: present`) or reported as already absent | Unchanged |

## Output rules

- At default verbosity, the cause appears exactly once: in the row's "After" message.
- The collection's wrapper prints nothing on failure.
- No message in the "After" columns asks the operator to re-run with `-vvv`.
