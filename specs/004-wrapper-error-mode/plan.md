# Implementation Plan: One Error Mode for the Infrahub Client Wrapper

**Branch**: `004-wrapper-error-mode` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-wrapper-error-mode/spec.md`

## Summary

`InfrahubclientWrapper` stops wrapping its methods in `handle_infrahub_exceptions_decorator`, so calls without
explicit local handling let SDK errors through regardless of how the wrapper was built. `is_node_absence` and
`describe_error` in `plugins/module_utils/exception.py` let actions preserve expected missing-node messages and
report other failures once as `"<type>: <text>"`. The `None`
branches that compensated for the decorator are deleted. The artifact fetch reads content through the SDK's public
object store. The minimum SDK becomes 1.24.0, which also repairs the scheduled sanity runs that have failed on
`stable` since 2026-11-11 ([research R2](research.md)).

## Technical Context

**Language/Version**: Python >=3.11, <3.15 (`pyproject.toml`)

**Primary Dependencies**: `ansible-core>=2.19.0`; `infrahub-sdk[all]>=1.19.0,<2.0` becomes
`infrahub-sdk>=1.24.0,<2.0` without the `[all]` extra (synchronous client only); `httpx` (already a dependency of the
SDK). The `[all]` extra pulls the `ctl` extra, whose `ariadne-codegen` 0.18.0 requires `ruff<0.16`, which conflicts
with the dev group's `ruff==0.16.4`; the collection uses only the core SDK. `autoflake>=2.3.3` is added to the `dev`
group, because `invoke lint` runs autoflake and it was only installed through `ariadne-codegen`. `requirements.txt`
declares `infrahub-sdk>=1.24.0,<2.0`. The user approved this change on 2026-12-02.

**Storage**: N/A

**Testing**: pytest with `pytest-httpx` for the failure matrix; `ansible-test sanity` in Docker
(`invoke tests-sanity`); the testcontainers integration suite for SC-005

**Target Platform**: Ansible controller (inventory, lookup and action plugins) and managed host (modules)

**Project Type**: Ansible collection (library of plugins)

**Performance Goals**: No change. The request budgets set by PR #374 are unchanged (SC-005).

**Constraints**:

- Inventory output is identical when nothing fails.
- Module failure messages are unchanged (FR-005).
- The conditional `HAS_INFRAHUBCLIENT` import pattern stays in every touched file.

**Scale/Scope**: 8 entry points; about 10 production call sites; 3 existing test files rewritten; 2 new test files.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | Note |
|---|---|---|
| I. Ansible collection standards | Pass | Touched files keep the copyright header, `__future__` imports and `__metaclass__`. Sanity must pass, and this change is what makes it pass again on SDK 1.24. |
| II. Two plugin patterns | Pass | No plugin changes pattern. |
| III. Idempotency and state | Pass | Modules keep their behaviour; `_get_branch` recognises a missing branch again, which restores idempotent `state: absent`. |
| IV. SDK abstraction layer | Amend | The "Exception handling" line names `handle_infrahub_exceptions_decorator`, which this feature removes. Amended by FR-010: the line points at ADR-0006. All calls still go through the wrapper, except the existing direct reads tracked in #380 and the `schema` module's direct `client.schema` calls, which this feature does not touch. |
| V. Test coverage and quality gates | Pass | New tests use pytest-httpx instead of `@patch` on the client; the principle's text already differs from practice and is tracked in #376. Documentation that describes the decorator is updated (see Project Structure). |
| Boundaries: Ask First | Approved | Dependency range in `pyproject.toml` and edits to `infrahub_utils.py`, both approved on 2026-12-02. |
| Boundaries: Never | Pass | No async SDK use, no hard-coded credentials, no edits to generated docs. |

Post-design re-check: unchanged. The only amendment is Principle IV, carried by FR-010.

## Project Structure

### Documentation (this feature)

```text
specs/004-wrapper-error-mode/
├── spec.md
├── plan.md                         # this file
├── research.md                     # R1-R8
├── data-model.md                   # error classification
├── quickstart.md
├── contracts/
│   └── failure-messages.md         # before/after message per entry point
└── checklists/
    └── requirements.md
```

### Source Code (repository root)

```text
plugins/
├── module_utils/
│   ├── exception.py            # rewritten: is_node_absence(), describe_error(); decorator removed
│   ├── infrahub_utils.py       # wrapper: no decoration, fetch_single_artifact on object_store,
│   │                           #   fetch_artifacts deleted, unwrap_wrapped_error deleted;
│   │                           # _fetch_host_nodes, InfrahubQueryProcessor, _get_branch adapted
│   └── peers.py                # PeerWarmer.warm: None branch deleted
├── action/
│   ├── artifact_fetch.py       # absence vs failure
│   ├── artifact_generate.py    # failure described
│   ├── object_file_fetch.py    # absence vs failure
│   └── query_graphql.py        # failure described
├── lookup/lookup.py            # failure described
└── inventory/inventory.py      # unchanged unless the message path needs describe_error at :518-519

tests/unit/plugins/
├── test_failure_matrix.py                          # new: 8 entry points x 5 failures + absence
└── module_utils/
    ├── test_exception.py                           # new: is_node_absence, describe_error
    ├── test_query_processor_errors.py              # rewritten to the new contract
    ├── test_peers.py                               # None-batch tests replaced
    └── test_fetch_and_process_resolution.py        # swallowed-fetch test replaced

pyproject.toml, uv.lock                             # infrahub-sdk >=1.24.0
dev/adr/0006-wrapper-lets-sdk-errors-through.md     # new
dev/adr/0002-sdk-abstraction-wrapper.md             # error-mapping bullet marked superseded
dev/constitution.md                                 # Principle IV line; version 1.1.0 -> 1.2.0
dev/knowledge/infrahub-sdk-usage.md, architecture.md, plugin-patterns.md, plugins/AGENTS.md
                                                    # decorator descriptions replaced
changelog/+wrapper-error-mode.changed.md            # news fragment
```

**Structure Decision**: Existing single-collection layout. No new module; the classification lives in the existing
`exception.py`, which keeps its role as the collection's error module.

## Design

### D1. Wrapper

- Delete the decoration loop in `__init__` (`infrahub_utils.py:167-171`). Keep the `display` parameter, unused, so
  the eight construction sites do not change in this feature (candidate 2 replaces them). Its docstring says it is
  kept for compatibility and ignored.
- Delete `unwrap_wrapped_error` (`:80-92`).
- `fetch_single_artifact`: `raise_when_missing=True`; content from `self.client.object_store.get(identifier=...)`;
  `json.loads` for `application/json` (research R7).
- `generate_artifact`: keep `_post` and `?branch=`; its request-failure message uses `describe_error`.
- Delete `fetch_artifacts`.

### D2. Classification helpers (`exception.py`)

- `is_node_absence(exc)`: true for `NodeNotFoundError` and false for `NodeInvalidError` or any other error; false when
  the SDK import failed. Apply it only to an expected node lookup.
- `describe_error(exc)`: prepend the type name to one-line error text. For `GraphQLError`, join the server's
  `message` values from `exc.errors`, omitting query and variables; use the type alone when text is empty.
- Delete `_handle_exc`, `handle_infrahub_exceptions`, `handle_infrahub_exceptions_decorator`,
  `INFRAHUBCLIENT_IMPORT_ERROR`.

### D3. Inventory

- `_fetch_host_nodes`: the existing `except` records `describe_error(exc)` and warns once; the
  `nodes_from_kind is None` branch is deleted; a `None` schema records `"no schema found"`; a schema lookup that
  raises is caught and recorded with `describe_error`.
- `PeerWarmer.warm`: the `loaded is None` branch is deleted; the processor's `on_error` callback formats with
  `describe_error`.

### D4. Lookup and `query_graphql`

- `InfrahubQueryProcessor.fetch_and_process`: the `except` raises
  `QueryExecutionError(f"Failed to execute the GraphQL query: {describe_error(exc)}") from exc`; the `if not response:`
  branch is deleted.
- `lookup.py` and `action/query_graphql.py` use the processor's complete message for `QueryExecutionError` and
  `describe_error` for other exceptions, without appending the cause twice.

### D5. Action plugins

- `artifact_fetch`: catch `is_node_absence(exc)` and return today's `failure_msg`; any other error raises
  `ansible_error(exc)`.
- `artifact_generate`: a `None` lookup keeps "No artifact found …"; other errors raise with `describe_error`.
- `object_file_fetch`: node-lookup absence gives "{kind} node (id=…) not found"; storage download and other errors
  use `describe_error`.

### D6. Modules

- `_get_branch`: `except BranchNotFoundError: return None`, then the existing generic `except` for other errors.
- No other module change; messages built from `str(exc)` keep their text because the SDK error is no longer boxed in
  `Exception(exc)`, whose text was the same.

### D7. Records and documentation

- ADR-0006 with context (three modes, ten compensating sites, SDK 1.24 class tree, red sanity), decision, consequences.
- ADR-0002: mark the error-mapping bullet superseded by ADR-0006.
- Constitution Principle IV: replace the "Exception handling" line; bump to 1.2.0 with a Sync Impact Report entry.
- Replace the decorator descriptions in `dev/knowledge/*.md` and `plugins/AGENTS.md`.
- News fragments `changelog/+wrapper-error-mode.changed.md` and `.removed.md`; PR label `changes/major`. They name the new
  minimum SDK version and lists the messages that change, with a link to the contract table (critique P1).

### D8. Testing

- New: `tests/unit/plugins/module_utils/test_exception.py` and `tests/unit/plugins/test_failure_matrix.py`
  (pytest-httpx). The failure matrix asserts, for every case, the message from
  [contracts/failure-messages.md](contracts/failure-messages.md), that the cause appears once in the captured Display
  output, and that the token value appears nowhere in the message or the output (critique E3).
- Rewritten: `test_query_processor_errors.py`, `test_peers.py`, `test_fetch_and_process_resolution.py`. Record
  `uv run pytest --collect-only -q` for these three files before and after; the pull request names every removed
  test and the test that replaces it (critique E4).
- `invoke tests-sanity` must pass with SDK 1.24.0 installed (SC-007).
- The integration suite runs once before merge (SC-005); it does not run on pull requests.

## Complexity Tracking

No constitution violation needs justification. The Principle IV amendment is part of the feature (FR-010).
