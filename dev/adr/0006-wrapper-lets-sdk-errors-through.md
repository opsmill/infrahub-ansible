# ADR-0006: The Client Wrapper Lets SDK Errors Through

**Status**: Accepted
**Date**: 2026-12-02
**Source**: [specs/004-wrapper-error-mode](../../specs/004-wrapper-error-mode/spec.md)
(research R1-R7) — supersedes the error-mapping bullet of
[ADR-0002](0002-sdk-abstraction-wrapper.md)

## Context

ADR-0002 put error mapping in `handle_infrahub_exceptions_decorator`, which
`InfrahubclientWrapper.__init__` applied to every public wrapper method. The
decorator gave the wrapper three error modes, chosen by how the wrapper was
built:

- With a `Display`: the decorator logged a warning and returned `None`. The
  inventory, the lookup plugin and the four action plugins all pass a
  `Display`.
- Without a `Display`: the decorator raised `Exception(exc)`, except for a
  `BranchNotFoundError`, which it re-raised unchanged. The `node` and `branch`
  modules use this mode.
- Built with `__new__`, as three test helpers do: no decorator, so the SDK error
  escaped unchanged.

Because of the first mode, about ten call sites in the plugins compensated for
a `None` return:

- They could not tell a missing node from a failed call, so `artifact_fetch`
  reported "Unable to find" when the server was down.
- Messages asked the operator to re-run with `-vvv` to read the cause.
- The cause was printed twice: once by the decorator, once by the plugin.

`infrahub-sdk` 1.24.0, released on 2026-11-10, changed its class tree:
`NodeNotFoundError`, `BranchNotFoundError` and `SchemaNotFoundError` became
subclasses of `GraphQLError`. The decorator caught `GraphQLError` before the two
narrower classes, so:

- Every scheduled sanity run on `stable` since 2026-11-11 failed with pylint
  `bad-except-order` at `exception.py:92` and `:99`. The sanity jobs install the
  latest SDK; the unit tests passed because they ran against the lock file.
- On 1.24, a missing branch arrived as `Exception`, so the `branch` module with
  `state: absent` failed instead of reporting the branch as already absent.

## Decision

The wrapper has one error mode for calls that fail without explicit local handling: they let SDK errors through
unchanged. `generate_artifact` converts regeneration failures into a failed result, and optional node and schema
lookups can return `None` for missing objects.

- `handle_infrahub_exceptions_decorator` and its helpers are deleted. The
  wrapper's `display` parameter is ignored and kept so that existing callers do
  not change. The wrapper logs nothing on failure.
- `plugins/module_utils/exception.py` holds the classification and description helpers that plugins call
  when they catch an error:
  - `describe_error(exc)` returns `"<error type>: <error text>"`, or the type
    alone when the text is empty. GraphQL errors use only the server's error
    messages, without echoing the query.
  - `is_node_absence(exc)` matches `NodeNotFoundError` for a node lookup but
    excludes `NodeInvalidError` (a node of the wrong kind). A missing branch or
    schema kind is handled by its caller or reported with its error type.
- Each plugin reports a failure once. A missing artifact or node keeps the
  plugin's not-found message. Other errors use `describe_error`.
  `plugins/plugin_utils/errors.py` sets `_include_cause_message = False` on
  the `AnsibleError`, so ansible-core 2.19 does not append the chained cause.
- The query processor raises `QueryExecutionError` when it has already built
  the complete failure message. The action and lookup distinguish that class
  from an ordinary exception raised by the wrapper.
- `InfrahubModule._get_branch` catches `BranchNotFoundError` by class.
- The minimum `infrahub-sdk` is 1.24.0, declared without the `[all]` extra.
  Supporting older versions would need a second absence check: before 1.24, a
  lookup miss reported by the server is a plain `GraphQLError` that can only be
  recognised by its message text.

## Consequences

- A new wrapper method needs no error-handling code.
- The plugins no longer test whether a wrapper call returned `None`; the six
  places that did are deleted.
- At default verbosity, a failure message names the error type and its text,
  once, and a failure is never reported as "not found". The messages that
  change are listed in
  [contracts/failure-messages.md](../../specs/004-wrapper-error-mode/contracts/failure-messages.md).
- `artifact_fetch` reads content through `client.object_store.get`, so a
  storage response that is not a success fails the task instead of returning
  the error page as content.
- The `node`, `branch` and `schema` modules keep the text of their `fail_json`
  messages. A failure a module does not catch is reported with the SDK class as
  its type instead of `Exception`. The `branch` module's lookup-failure message
  prints the error class, so it now shows the SDK class (for example
  `<class 'infrahub_sdk.exceptions.base.ServerNotReachableError'>`) where it
  printed `<class 'Exception'>`.
- Installations with `infrahub-sdk` older than 1.24.0 must upgrade it.

## Alternatives Considered

- **A collection error class that wraps every SDK error**: rejected — the
  operator would read the collection's class name instead of the SDK's, and the
  class would only forward another error.
- **Keep the decorator but make it always raise**: rejected — it would still be
  applied twice on nested wrapper calls, and it would still need to know which
  errors are absences.
- **A classification method on the wrapper**: rejected — the plugins classify
  an error after the wrapper has raised it, and some callers do not hold a
  wrapper.
