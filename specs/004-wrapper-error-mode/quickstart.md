# Quickstart: Validate One Error Mode for the Infrahub Client Wrapper

Run from the repository root on branch `004-wrapper-error-mode`.

## Prerequisites

- `uv sync --group dev` with `uv.lock` resolving `infrahub-sdk` 1.24.0 or later:
  `uv run python -c "import infrahub_sdk; print(infrahub_sdk.__version__)"` prints `1.24.0` or later.
- Docker, for `invoke tests-sanity` and the integration suite.

## 1. The failure matrix (SC-001 to SC-004)

```bash
uv run pytest tests/unit/plugins/test_failure_matrix.py -v
```

Expected: failure coverage for each entry point and failure type, plus absence cases where a missing artifact, node,
branch, or schema has an expected result, all passing.
Each test asserts on the message in [contracts/failure-messages.md](contracts/failure-messages.md) and that the cause
appears exactly once in the captured Display output.

## 2. Classification helpers

```bash
uv run pytest tests/unit/plugins/module_utils/test_exception.py -v
```

Expected: `is_node_absence` matches `NodeNotFoundError` but excludes `NodeInvalidError`, a missing branch, and a
missing schema. `describe_error` names failures and omits the query from `GraphQLError` text.

## 3. No `None` checks remain on wrapper results (SC-006)

```bash
rg -n 'nodes_from_kind is None|result_tuple is None|artifact_result is None|loaded is None|if not artifact_result|if not result_tuple' plugins
```

Expected: no matches for the obsolete wrapper-failure checks. A remaining `node_schema is None` is correct: an
optional schema lookup returns `None` only when the schema does not exist.

## 4. Whole unit suite and sanity (SC-007)

```bash
invoke format && invoke lint && uv run mypy . && invoke tests-unit && invoke tests-sanity
```

Expected: green. `invoke tests-sanity` no longer reports `bad-except-order` in `plugins/module_utils/exception.py`.
Run `rm -rf .pytest_collections` first if an integration run happened before.

## 5. Inventory output unchanged when nothing fails (SC-005)

```bash
uv run --no-default-groups --group integration pytest tests/integration -m integration
```

Expected: the inventory and processor suites pass with their existing assertions and round-trip budgets.

## 6. By hand: an unreachable server

```bash
INFRAHUB_ADDRESS=http://127.0.0.1:9 INFRAHUB_API_TOKEN=x \
  ansible localhost -m opsmill.infrahub.artifact_fetch -a "artifact_name=startup target_id=abc"
```

Expected: the task fails with a message that starts with `ServerNotReachableError:` and does not contain
"Unable to find" or "-vvv".
