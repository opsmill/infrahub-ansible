# Tasks: One Error Mode for the Infrahub Client Wrapper

**Input**: Design documents from `specs/004-wrapper-error-mode/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/failure-messages.md](contracts/failure-messages.md), [quickstart.md](quickstart.md)

**Tests**: Requested. The spec's success criteria SC-001 to SC-004 are checked by a failure-matrix test module, and
plan D8 names the test files.

**Organization**: The three user stories ship in one pull request, because removing the wrapper's decorator
(Phase 2) changes every caller at once. Each story phase still ends at a checkpoint that its own tests verify.

All paths are relative to the repository root
`/Users/bkohler/automation/opsmill/ansible_collections/opsmill/infrahub`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1, US2 or US3 from spec.md

---

## Phase 1: Setup

**Purpose**: Move to SDK 1.24.0 and record the test baseline before any code changes.

- [X] T001 Record the test baseline: run `uv run pytest --collect-only -q tests/unit/plugins/module_utils/test_query_processor_errors.py tests/unit/plugins/module_utils/test_peers.py tests/unit/plugins/module_utils/test_fetch_and_process_resolution.py` and save the list of test ids to `specs/004-wrapper-error-mode/test-baseline.txt` (plan D8, critique E4)
- [X] T002 Raise the SDK minimum: change `"infrahub-sdk[all]>=1.19.0,<2.0"` to `"infrahub-sdk[all]>=1.24.0,<2.0"` in `pyproject.toml`, then run `uv lock --upgrade-package infrahub-sdk` and `uv sync --group dev` so `uv.lock` resolves `infrahub-sdk` 1.24.0; confirm with `uv run python -c "import infrahub_sdk; print(infrahub_sdk.__version__)"` (amended 2026-12-02: no [all] extra; autoflake added to dev; requirements.txt declares >=1.24.0)
- [X] T003 Run `uv run pytest tests/unit -q` on SDK 1.24.0 before any code change and record which tests fail in `specs/004-wrapper-error-mode/test-baseline.txt` (expected: tests that depend on the decorator's `GraphQLError` ordering; research R2)

---

## Phase 2: Foundational (blocks every user story)

**Purpose**: The classification helpers and the wrapper with one error mode.

- [X] T004 [P] Write `tests/unit/plugins/module_utils/test_exception.py`: `is_absence` is true for `NodeNotFoundError`, `BranchNotFoundError`, `SchemaNotFoundError` and false for `NodeInvalidError`, `GraphQLError`, `AuthenticationError`, `ServerNotReachableError`, `ValueError`; `describe_error` returns `"<type>: <text>"` and the type name alone when the text is empty (data-model.md rules 1-3). Construct SDK errors with the keyword arguments their 1.24 constructors require.
- [X] T005 Rewrite `plugins/module_utils/exception.py`: keep the license header, `__future__` imports, `__metaclass__` and a conditional import of `BranchNotFoundError`, `NodeInvalidError`, `NodeNotFoundError`, `SchemaNotFoundError` from `infrahub_sdk.exceptions`; add `is_absence(exc: BaseException) -> bool` and `describe_error(exc: BaseException) -> str` per plan D2 (`is_absence` returns `False` when the import failed); delete `_handle_exc`, `handle_infrahub_exceptions`, `handle_infrahub_exceptions_decorator` and `INFRAHUBCLIENT_IMPORT_ERROR`. T004 passes.
- [X] T006 In `plugins/module_utils/infrahub_utils.py` `InfrahubclientWrapper.__init__`: delete the loop that decorates public methods (lines 167-171) and the import of `handle_infrahub_exceptions_decorator` (line 14); keep `self.display = display` and add to the docstring that `display` is ignored and kept for compatibility (plan D1)
- [X] T007 In `plugins/module_utils/infrahub_utils.py`: delete `unwrap_wrapped_error` (lines 80-92) and `InfrahubclientWrapper.fetch_artifacts` (lines 270-305, no caller); add a test in `tests/unit/plugins/module_utils/test_exception.py` that builds `InfrahubclientWrapper(...)` with and without `display=` and through `InfrahubclientWrapper.__new__`, makes `fetch_single_node` fail through pytest-httpx (connection error), and asserts that all three raise the same SDK error type (FR-001)
- [X] T008 Create the failure-matrix harness in `tests/unit/plugins/test_failure_matrix.py`: pytest-httpx fixtures for the five failure types (unreachable via `httpx.ConnectError`, timeout via `httpx.ReadTimeout`, 401, 403, a GraphQL response with an `errors` list), a fake token value, a Display capture fixture, and a helper `assert_reported_once(message, captured_output, cause)` that also asserts the token appears nowhere (plan D8, critique E3)
- [X] T008a Fix the SDK 1.24 fixture in tests/unit/plugins/module_utils/test_graphql_roundtrip_benchmark.py (attribute kind "String" is rejected by SDK 1.24; use a kind 1.24 accepts, e.g. "Text")

**Checkpoint**: `uv run pytest tests/unit/plugins/module_utils/test_exception.py` passes. Other unit tests that relied on `None` may fail until their story phase.

---

## Phase 3: User Story 1 - A failing task names the cause (Priority: P1) 🎯 MVP

**Goal**: The lookup plugin and the four action plugins report a failure as `"<type>: <text>"` once, and keep their
not-found messages for an absence.

**Independent Test**: The US1 cases of `tests/unit/plugins/test_failure_matrix.py` (5 entry points x 5 failures, plus
absence cases) pass.

### Tests for User Story 1

- [X] T009 [US1] Add matrix tests to `tests/unit/plugins/test_failure_matrix.py` for the lookup plugin, `query_graphql`, `artifact_fetch`, `artifact_generate` and `object_file_fetch` (run `ActionModule.run` with `ActionBase.run` patched as `tests/unit/plugins/modules/test_object_file_fetch.py` does, and `LookupModule.run` directly), asserting the "After" messages of [contracts/failure-messages.md](contracts/failure-messages.md); add absence cases: `artifact_fetch` with no matching artifact gives `Unable to find '<name>' for '<target>'.`, `artifact_generate` gives `No artifact found for target …`, `object_file_fetch` gives `<kind> node (id=<id>) not found`
- [X] T010 [US1] Add `artifact_fetch` storage cases to `tests/unit/plugins/test_failure_matrix.py`: the storage endpoint returns JSON content (parsed into `json`), text content (`text`), 401 and 403 (`AuthenticationError: …`), 404 (`HTTPStatusError: …`); no case returns an error body as content (FR-007)
- [X] T011 [US1] Rewrite `tests/unit/plugins/module_utils/test_query_processor_errors.py` to the new contract: no hand-applied decorator; a failing `execute_graphql` raises `Exception("Failed to execute the GraphQL query: <description>")` chained to the SDK error; delete the tests for "the call returned no response"; record each removed test and its replacement in `specs/004-wrapper-error-mode/test-baseline.txt`

### Implementation for User Story 1

- [X] T012 [US1] In `plugins/module_utils/infrahub_utils.py` `InfrahubQueryProcessor.fetch_and_process` (lines 1759-1793): the `except` raises `Exception(f"Failed to execute the GraphQL query: {describe_error(exc)}") from exc`; delete the `if not response:` branch and its comment; import `describe_error` from `exception.py` (plan D4)
- [X] T013 [US1] In `plugins/module_utils/infrahub_utils.py` `fetch_single_artifact` (lines 173-203): call `fetch_single_node(kind="CoreArtifact", filters=filters, branch=branch, raise_when_missing=True)`; read content with `self.client.object_store.get(identifier=node.storage_id.value)`; set `result["json"] = json.loads(content)` when `node.content_type.value == "application/json"`, otherwise `result["text"] = content` (research R7)
- [X] T014 [US1] In `plugins/module_utils/infrahub_utils.py` `generate_artifact` (lines 205-268): keep the `_post` request with `?branch=`; change the request-failure message to `f"Failed to trigger artifact regeneration for definition '{result['definition_id']}': {describe_error(exc)}"`
- [X] T015 [P] [US1] In `plugins/action/artifact_fetch.py`: replace the `if not artifact_result:` branch with `except Exception as exp:` that returns `{"failed": True, "msg": failure_msg}` when `is_absence(exp)` and otherwise raises `AnsibleError(describe_error(exp)) from exp`
- [X] T016 [P] [US1] In `plugins/action/artifact_generate.py`: the `except Exception` raises `AnsibleError(describe_error(exp)) from exp`
- [X] T017 [P] [US1] In `plugins/action/object_file_fetch.py`: delete the `if result_tuple is None:` branch; in the `except Exception as exp:` handler, raise `AnsibleError(f"{kind} node (id={identifier}) not found")` when `is_absence(exp)`, otherwise `AnsibleError(describe_error(exp))`; leave the `except AnsibleError: raise` handler and the CoreFileObject schema check (a `None` schema now means only "no schema")
- [X] T018 [P] [US1] In `plugins/action/query_graphql.py` and `plugins/lookup/lookup.py`: keep `raise AnsibleError(str(exc)) from exc` for exceptions from the processor (they already carry the description); for any other exception in the same `try` (for example the wrapper constructor), use `describe_error(exc)` so the type is named

**Checkpoint**: T009 to T011 pass. US1 is complete.

---

## Phase 4: User Story 2 - An inventory run names the cause for each kind that failed (Priority: P2)

**Goal**: Each failed kind or peer kind gets one warning that names the cause; other kinds' hosts are returned; an
unknown kind is reported as "no schema found".

**Independent Test**: The US2 cases of `tests/unit/plugins/test_failure_matrix.py` and the rewritten peer and
resolution tests pass; the inventory integration suite passes unchanged (SC-005).

### Tests for User Story 2

- [X] T019 [US2] Add inventory matrix tests to `tests/unit/plugins/test_failure_matrix.py`, driving `InventoryModule.parse()` as `tests/unit/plugins/inventory/test_inventory_population.py` does but with pytest-httpx instead of a patched `fetch_and_process`: two kinds where one kind's query returns 403 (other kind's hosts present, one warning `Failed to fetch_nodes for kind 'X': <description>`); every kind fails (run fails with `No nodes could be fetched. Failures -- X: <description>; Y: <description>`); a kind with no schema (reason `no schema found`); each of the five failure types on a single kind
- [X] T020 [P] [US2] Rewrite the `None`-batch tests in `tests/unit/plugins/module_utils/test_peers.py` (around lines 251 and 290-312): a fetch that raises reaches `on_error` with the original exception and counts as `failed`; delete tests that assert the placeholder `RuntimeError`; record removed tests in `specs/004-wrapper-error-mode/test-baseline.txt`
- [X] T021 [P] [US2] Rewrite the swallowed-fetch test in `tests/unit/plugins/module_utils/test_fetch_and_process_resolution.py` (around line 468): a `fetch_nodes` that raises records `describe_error(exc)` for that kind; record removed tests in `specs/004-wrapper-error-mode/test-baseline.txt`

### Implementation for User Story 2

- [X] T022 [US2] In `plugins/module_utils/infrahub_utils.py` `_fetch_host_nodes` (lines 1236-1342): wrap the `fetch_single_schema` call in `try/except Exception` that warns once and records `describe_error(exc)` in `fetched.failures`; a `None` schema records `"no schema found"`; the existing `except` around `fetch_nodes` records `describe_error(exc)`; delete the `nodes_from_kind is None` branch and its comment (plan D3)
- [X] T023 [US2] In `plugins/module_utils/infrahub_utils.py` `fetch_and_process` (around line 1056): make the `PeerWarmer` `on_error` callback warn `f"Failed to fetch peers for kind '{kind}': {describe_error(exc)}"` through `self.display.warning` directly, so the description is not repeated by `_handle_display`
- [X] T024 [US2] In `plugins/module_utils/peers.py` `PeerWarmer.warm` (lines 290-312): delete the `if loaded is None:` branch and its comments; the existing `except Exception` handles a failed batch
- [X] T025 [US2] Check that the inventory warns once per failed kind: `_handle_display(level="WARNING")` calls both `display.debug` and `display.warning`; confirm in the T019 tests that the cause appears once at default verbosity, and adjust the call in T022 if it does not

**Checkpoint**: T019 to T021 pass. US2 is complete.

---

## Phase 5: User Story 3 - Module failures read the same as today (Priority: P3)

**Goal**: The `node`, `branch` and `schema` modules keep their `fail_json` messages; a missing branch is reported as
already absent again.

**Independent Test**: The US3 cases of `tests/unit/plugins/test_failure_matrix.py` pass.

### Tests for User Story 3

- [X] T026 [US3] Add module matrix tests to `tests/unit/plugins/test_failure_matrix.py`: for `NodeModule` and `BranchModule`, each failure type gives the same `fail_json` message as before the change (record the expected strings from the current code's `f"… due to {exc}"` templates); the uncaught `node` module calls (`node.py:39, 76, 85, 121`) raise the SDK error type with its text; `BranchModule` with `state: absent` on a missing branch (`BranchNotFoundError`) returns `changed: false`

### Implementation for User Story 3

- [X] T027 [US3] In `plugins/module_utils/infrahub_utils.py` `InfrahubModule._get_branch` (lines 1926-1936): add `except BranchNotFoundError: return None` before the generic `except Exception`, and delete the `exc.__class__ == BranchNotFoundError` comparison and its TODO comment (plan D6)

**Checkpoint**: T026 passes. US3 is complete.

---

## Phase 6: Polish and cross-cutting concerns

- [X] T028 [P] Write `dev/adr/0006-wrapper-lets-sdk-errors-through.md` (Status Accepted, Date 2026-12-02): context (three error modes, ten compensating call sites, SDK 1.24 class tree, scheduled sanity red since 2026-11-11), decision (the wrapper lets SDK errors through; `is_absence` and `describe_error` classify; each plugin reports once), consequences; add it to `dev/adr/README.md` if that file lists ADRs
- [X] T029 [P] In `dev/adr/0002-sdk-abstraction-wrapper.md`: mark the bullet about `handle_infrahub_exceptions_decorator` as superseded by ADR-0006, with a link
- [X] T030 [P] In `dev/constitution.md` (also read through the `.specify/memory/constitution.md` symlink): replace the Principle IV "Exception handling" line with one that points at ADR-0006; bump the version to 1.2.0 and the Last Amended date to 2026-12-02; add a Sync Impact Report entry
- [X] T031 [P] Replace the descriptions of `handle_infrahub_exceptions_decorator` and of the "wrapper swallows exceptions" behaviour in `dev/knowledge/infrahub-sdk-usage.md` (lines 227-240 and the section at line 295), `dev/knowledge/architecture.md` (line 79), `dev/knowledge/plugin-patterns.md` (line 270) and `plugins/AGENTS.md` (line 85) with the new contract: the wrapper raises SDK errors; plugins use `is_absence` and `describe_error`
- [X] T032 [P] Create `changelog/+wrapper-error-mode.changed.md` with `uv run towncrier create`: the minimum `infrahub-sdk` is 1.24.0; failure messages from the inventory, lookup and action plugins now name the error type and its text; list the changed messages from [contracts/failure-messages.md](contracts/failure-messages.md); note that `artifact_fetch` no longer returns an error page as content
- [X] T032a Record the branch lookup message change (FR-005 deviation) in spec.md FR-005, contracts/failure-messages.md and the news fragment
- [ ] T033 Run `grep -rnE 'is None|if not (artifact_result|response|result_tuple|loaded)\b' plugins --include=*.py` and confirm none of the six `None` checks listed in quickstart step 3 remain (SC-006)
- [ ] T034 Compare `uv run pytest --collect-only -q` for the three rewritten files with `specs/004-wrapper-error-mode/test-baseline.txt`; every removed test id has a named replacement in that file (critique E4)
- [ ] T035 Run `invoke format`, `invoke lint` (review the diff that autoflake leaves), `uv run mypy .`, `invoke tests-unit`, `invoke tests-sanity` (run `rm -rf .pytest_collections` first if an integration run happened) and `invoke generate-doc`; all pass, and sanity reports no `bad-except-order` (SC-007)
- [ ] T036 Run `uv run --no-default-groups --group integration pytest tests/integration -m integration` (Docker required); the inventory and processor suites pass with their existing assertions and round-trip budgets (SC-005)
- [ ] T037 Run quickstart step 6 by hand (`artifact_fetch` against an unreachable address) and confirm the message starts with `ServerNotReachableError:` and contains neither "Unable to find" nor "-vvv"

---

## Dependencies and execution order

- **Phase 1** (T001-T003) first. T001 must run before T002 so the baseline reflects the code before the change.
- **Phase 2** (T004-T008) blocks every story. T005 before T006 and T007. T008 before any matrix test.
- **US1, US2, US3** can run in any order after Phase 2. They touch different functions of
  `plugins/module_utils/infrahub_utils.py`, so tasks in that file are not marked [P] across stories. All three share
  `tests/unit/plugins/test_failure_matrix.py`; add their test sections one story at a time.
- **Phase 6**: T028-T032 can start any time after Phase 2. T033-T037 run last, in order.

## Parallel opportunities

- Phase 2: T004 with T008 (different files).
- US1: T015, T016, T017, T018 (four different plugin files) after T012-T014.
- US2: T020 with T021.
- Phase 6: T028, T029, T030, T031, T032.

## Implementation strategy

- **MVP**: Phases 1, 2 and 3 (US1). It fixes the messages that point at the wrong cause and the artifact fetch
  defects, and Phase 2 alone already removes the `bad-except-order` sanity failure.
- **Same pull request**: US2 and US3 must land with US1. Without US2 the inventory still reports failures but without
  their type; without US3 the `branch` module still fails on a missing branch under SDK 1.24.
- **Before opening the pull request**: Phase 6, with the `changes/minor` label. After it opens, comment on #404 that
  defect 1 remains, and on #37 that the generate path remains.
