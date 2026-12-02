The minimum `infrahub-sdk` version is now 1.24.0, declared without the `[all]` extra. When a call to Infrahub fails, the inventory, the lookup plugin and the `artifact_fetch`, `artifact_generate`, `object_file_fetch` and `query_graphql` actions now report the error type and its text once, for example `ServerNotReachableError: Unable to connect to 'https://infrahub.example.com'.`, and no longer ask you to re-run with `-vvv`. Messages that change:

- Inventory: a kind that fails is reported as `Failed to fetch_nodes for kind 'X': <error type>: <text>`, and a peer kind that fails as `Failed to fetch peers for kind 'X': <error type>: <text>`. A kind with no schema is recorded as `no schema found`.
- Lookup plugin and `query_graphql`: `Failed to execute the GraphQL query: <error type>: <text>`.
- `artifact_fetch`, `artifact_generate` and `object_file_fetch`: a failed call is reported as `<error type>: <text>` instead of "Unable to find …", "No artifact found …" or "Failed to fetch … node". A missing artifact or target keeps its not-found message.
- `artifact_fetch`: a storage response that is not a success now fails the task with `AuthenticationError` (401 or 403) or `HTTPStatusError`, instead of returning the error page as the artifact content.
- `artifact_generate`: a failed generate request is reported as `Failed to trigger artifact regeneration for definition '<id>': <error type>: <text>`.
- `object_file_fetch`: a missing node is reported as `<kind> node (id=<id>) not found`.
- `branch` module: the lookup-failure message names the SDK error class, for example `<class 'infrahub_sdk.exceptions.base.ServerNotReachableError'>`, where it printed `<class 'Exception'>`. A failure that the `node` or `branch` module does not catch is reported with the SDK error class instead of `Exception`; its text is unchanged.

The full list of messages, before and after, is in [specs/004-wrapper-error-mode/contracts/failure-messages.md](https://github.com/opsmill/infrahub-ansible/blob/stable/specs/004-wrapper-error-mode/contracts/failure-messages.md).
