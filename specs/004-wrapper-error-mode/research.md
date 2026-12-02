# Research: One Error Mode for the Infrahub Client Wrapper

All findings below were read in the code on branch `004-wrapper-error-mode` (based on `stable` at `b925e57`), in
the `infrahub-sdk` source at tag `v1.24.0`, and in CI history. Statements marked "read, not run" were not executed.

## R1. How the error mode is chosen today

**Finding**:

- `InfrahubclientWrapper.__init__` wraps every public method in `handle_infrahub_exceptions_decorator(self.display)`
  (`plugins/module_utils/infrahub_utils.py:167-171`). That is the only use of `self.display` in the wrapper.
- `handle_infrahub_exceptions` (`plugins/module_utils/exception.py:58-124`) catches every exception:
  - With a Display, it logs a warning (an error for an unreachable or unresponsive server) and returns `None`.
  - Without a Display, it raises `Exception(exc)`, except a `BranchNotFoundError`, which `_handle_exc` re-raises as is.
- Built with `__new__`, as three test helpers do, the wrapper has no decorator and the SDK error escapes unchanged.

**Decision**: Remove the decoration loop and the decorator. Every wrapper method lets the error through unchanged.

**Rationale**: The third mode already exists and is the only one that needs no compensating code. Removing a mode
meets FR-001 without adding one.

**Alternatives considered**:

- A collection error class that wraps every SDK error. Rejected in the idea brief: the operator would read the
  collection's class name instead of the SDK's, and it adds an entity whose only role is to forward another.
- Keep the decorator but make it always raise. Rejected: it would still be applied twice on nested wrapper calls,
  and it would still need to know which errors are absences.

## R2. SDK 1.24.0 changes the class tree, and CI already runs on it

**Finding**:

- In `infrahub_sdk/exceptions/base.py` at `v1.24.0`: `ApiError(Error)`, `GraphQLError(ApiError)`,
  `AuthenticationError(ApiError)`, and `NodeNotFoundError`, `BranchNotFoundError`, `SchemaNotFoundError` are now
  subclasses of `GraphQLError`. `NodeInvalidError` is still a subclass of `NodeNotFoundError`.
- The release notes state that a lookup miss reported by the server (`NODE_NOT_FOUND`, `BRANCH_NOT_FOUND`,
  `SCHEMA_NOT_FOUND`) now raises the matching class instead of a generic `GraphQLError`, and that `NodeInvalidError`
  means a node of the wrong kind, with no catalogue code.
- The sanity jobs install the latest SDK. Every scheduled run of `workflow-ansible-linter-and-tests.yml` on `stable`
  since 2026-11-11 failed with pylint `bad-except-order` at `exception.py:92` and `:99`. The last passing run is from
  2026-11-10, the release date of SDK 1.24.0. The unit tests pass, because they run against the lock file (1.20.0).
- Consequence, read and not run: on 1.24, `BranchNotFoundError` is caught by the `except GraphQLError` branch at
  `exception.py:73`, which raises `Exception(exc)`. `InfrahubModule._get_branch` (`infrahub_utils.py:1929-1931`)
  compares `exc.__class__ == BranchNotFoundError`, so it no longer recognises a missing branch, and the `branch`
  module with `state: absent` on a missing branch would fail instead of reporting it as already absent.

**Decision**: Raise the minimum to `infrahub-sdk>=1.24.0,<2.0` without extras, update `uv.lock`, and test expected absence by
class before any other failure.

**Rationale**: The current code is already broken on the SDK version that CI and new installs get. Supporting both
class trees would need two absence checks: before 1.24, a server-reported miss is a plain `GraphQLError` that can only
be recognised by its message text.

**Amendment (2026-12-02)**: The dependency becomes `infrahub-sdk>=1.24.0,<2.0` without the `[all]` extra. With
`[all]`, SDK 1.24.0 pulls the `ctl` extra, whose `ariadne-codegen` 0.18.0 requires `ruff<0.16`, so the lock cannot
resolve against the dev group's `ruff==0.16.4`. The collection uses only the core SDK. `autoflake>=2.3.3` is added to
the `dev` group because `invoke lint` runs autoflake, which was only installed through `ariadne-codegen`.
`requirements.txt` declares `infrahub-sdk>=1.24.0,<2.0`. The user approved this change on 2026-12-02.

## R3. One shared classification helper

**Finding**: After the decorator is removed, the plugins need two answers for any caught error: is it an absence,
and what is the one-line description to show. Today each plugin builds its message from `str(exc)` only, which omits
the type (`action/*.py`, `lookup.py:180-181`, `inventory.py:518-519`, `infrahub_utils.py:1300`).

**Decision**: Use these helpers in `plugins/module_utils/exception.py`:

- `is_node_absence(exc) -> bool`: true for `NodeNotFoundError` only during an expected node lookup, false for
  `NodeInvalidError` and everything else.
- `describe_error(exc) -> str`: `"<type name>: <text>"`, using only server `message` values for `GraphQLError` and
  collapsing whitespace. When the text is empty, the type name alone.

The file keeps its conditional SDK import. When the SDK is missing, `is_node_absence` returns false.

**Rationale**: Two small functions keep the node classification rule in one place (FR-003, and the edge case of
`NodeInvalidError`) without adding an error type. They are pure and can be unit tested without a server.

**Alternatives considered**: A method on the wrapper. Rejected: the plugins call the helper while handling an error
that was raised from the wrapper, and the module-utils classes that never hold a wrapper (the processors' callers)
would need one.

## R4. What each entry point does after the change

**Finding and decision**, per entry point (the full before/after message table is in
[contracts/failure-messages.md](contracts/failure-messages.md)):

| Entry point | Today on failure | After |
|---|---|---|
| Inventory, one kind fails | `_fetch_host_nodes` receives `None` (decorator) and records "fetch failed; a line was logged for it above -- re-run with -vvv for the reason" (`infrahub_utils.py:1303-1316`) | The existing `except` at `:1294-1301` fires; it records `describe_error(exc)`. The `None` branch is deleted. |
| Inventory, unknown kind | `fetch_single_schema(raise_when_missing=False)` returns `None` for a miss and for a swallowed failure; message "no schema found, or the schema lookup failed" | `None` now means only a miss: "no schema found". A failure raises; it is caught and recorded with `describe_error`. |
| Inventory, peer warming | `PeerWarmer.warm` treats `None` as a swallowed failure and reports a placeholder `RuntimeError` (`peers.py:290-312`) | The `None` branch is deleted; the existing `except` at `peers.py:327-330` passes the real error to `on_error`, which names it with `describe_error`. |
| Lookup, `query_graphql` | `InfrahubQueryProcessor.fetch_and_process` reaches `if not response:` and raises "the call returned no response … re-run with -vvv" (`infrahub_utils.py:1779-1793`) | The `except` at `:1762-1777` fires and names the cause; `unwrap_wrapped_error` and the `if not response:` branch are deleted. An empty dict from a successful query is a valid answer and is no longer treated as failure. |
| `artifact_fetch` | Any failure inside `fetch_single_artifact` returns `None`; the action reports "Unable to find …" (`artifact_fetch.py:108-112`) | Absence (`NodeNotFoundError` from `raise_when_missing=True`) keeps "Unable to find …"; every other error fails with `describe_error`. |
| `artifact_generate` | A failed lookup returns `None`; the wrapper reports "No artifact found for target …" (`infrahub_utils.py:243-246`) | The lookup keeps `raise_when_missing=False`, so a real miss still gives "No artifact found …"; a failure raises and the action names it. |
| `object_file_fetch` | A missing node and a failed call both return `None`; message "Failed to fetch {kind} node (id=…). Check Infrahub server logs or run with -vvv for details." (`object_file_fetch.py:90-95`) | Absence gives "{kind} node (id=…) not found"; any other error is named. See R5. |
| `node`, `branch` modules | No Display: `Exception(exc)`, whose text equals the SDK error's text | The SDK error arrives unchanged, so `str(exc)` and every message built from it is unchanged (FR-005). `_get_branch` catches `BranchNotFoundError` by class, which also repairs R2's consequence. |
| `schema` module | Calls `self.wrapper.client.schema.*` directly, so the decorator never applied | Unchanged. |
| `node` module, uncaught calls | `node.py:39` (`fetch_single_schema`), `:76` (`fetch_file_content`), `:85` and `:121` (`fetch_single_node`) are outside any `try`; without a Display the decorator raised `Exception(exc)`, which Ansible reports as a module failure of type `Exception` | The SDK error is reported as a module failure with its own type and the same text (spec FR-005, edge case). No code change. |
| `object_file_fetch`, schema check | `object_file_fetch.py:99` `fetch_single_schema(raise_when_missing=False)` inside the action's `try`; a swallowed failure returned `None`, reported as "not a CoreFileObject kind" | A failure raises and is described by the action's `except`; `None` now means only "no schema". |

(The last two rows were added by the critique, finding E1.)

**Rationale**: In every case the plugin already has an `except` that fires once the wrapper raises; most of the
change is deleting the `None` branches beside them.

## R5. Two absence messages change wording

**Finding**: Two entry points cannot tell absence from failure today, so their current "not found" message is not a
not-found message:

- Inventory: "no schema found, or the schema lookup failed".
- `object_file_fetch`: "Failed to fetch {kind} node (id=…). Check Infrahub server logs or run with -vvv for details."

**Decision**: Both become plain not-found messages: "no schema found" and "{kind} node (id=…) not found". The spec's
edge case for the inventory line is extended to `object_file_fetch` (spec update applied with this plan).

**Rationale**: Keeping the old text would keep "-vvv" in a message after the plugin knows the answer, which is what
SC-001 removes.

## R6. Messages at default verbosity appear once

**Finding**: With a Display, the decorator logs its own line before the plugin reports its message. Inventory,
lookup and the four action plugins all pass a Display, so every failure is printed at least twice today. Modules pass
none and print once.

**Decision**: No logging in the wrapper (FR-006). Each plugin reports the failure once. The parameters of the failed
call, which the decorator printed at `-vvv`, are printed by the inventory and the lookup at `-vvv` through their
existing `display.vvv`/`_handle_display(level="VVV")` calls next to the message.

## R7. Artifact content through supported SDK API

**Finding** (SDK `v1.24.0`):

- `ObjectStoreSync.get(identifier)` (`infrahub_sdk/object_store.py`) calls `raise_for_status()`, re-raises
  `ServerNotReachableError`, and turns a 401 or 403 into an `AuthenticationError`. It returns the response text.
- `InfrahubNodeSync.artifact_fetch(name)` needs the target node object, supports lookup by name only, and returns
  `object_store.get(...)` without parsing JSON, although its docstring says it returns a parsed object for JSON.
- `InfrahubNodeSync.generate(nodes)` on an artifact definition posts to `/api/artifact/generate/{id}` with no branch
  query parameter. The collection adds `?branch={branch}` (`infrahub_utils.py:253`).

**Decision**:

- `fetch_single_artifact` calls `fetch_single_node(..., raise_when_missing=True)`, then
  `self.client.object_store.get(identifier=storage_id)`, and parses JSON with `json.loads` when the content type is
  `application/json`.
- A non-success storage response that is not a 401/403 arrives as `httpx.HTTPStatusError`; `describe_error` names
  it with its status line.
- `generate_artifact` keeps its private `_post`. Its `try/except` that turns a request failure into a result dict
  with `failed: true` is changed to name the cause with `describe_error`.
- `fetch_artifacts` is deleted: it has no caller in `plugins/` or `tests/`.

**Alternatives considered**: `node.artifact_fetch(name)`. Rejected for the three reasons in the finding.

## R8. Tests

**Finding**:

- `pytest-httpx>=0.30` is a dev dependency, and `test_graphql_roundtrip_benchmark.py` already uses it.
- Tests that encode the current error modes, and must change:
  - `tests/unit/plugins/module_utils/test_query_processor_errors.py` (9 tests) applies the decorator to a mock by hand
    (line 68) and asserts the "returned no response" text.
  - `tests/unit/plugins/module_utils/test_peers.py:251, 290-312` asserts the placeholder for a `None` batch.
  - `tests/unit/plugins/module_utils/test_fetch_and_process_resolution.py` around line 468 covers the `None` from a
    swallowed fetch.
- No test imports `action/artifact_fetch.py`, `action/artifact_generate.py`, `action/query_graphql.py` or
  `lookup/lookup.py`.

**Decision**:

- Unit tests for `is_node_absence` and `describe_error`.
- A failure-matrix test module that drives each of the eight entry points through pytest-httpx (server unreachable,
  timeout, 401, 403, GraphQL error) and one absence case each, asserting on the operator-facing message and on the
  number of times the cause appears in the captured Display output (SC-001 to SC-004).
- Rewrite the three existing test files above to the new contract; delete the tests that only describe the `None`
  mode.
- The integration suite (`tests/integration/`) is run once before merge for SC-005.
