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

Expected: one test per entry point and failure type (8 x 5), plus one absence test per entry point, all passing.
Each test asserts on the message in [contracts/failure-messages.md](contracts/failure-messages.md) and that the cause
appears exactly once in the captured Display output.

## 2. Classification helpers

```bash
uv run pytest tests/unit/plugins/module_utils/test_exception.py -v
```

Expected: `NodeNotFoundError`, `BranchNotFoundError`, `SchemaNotFoundError` are absences; `NodeInvalidError`,
`GraphQLError`, `AuthenticationError`, `ServerNotReachableError` and a plain `ValueError` are not.

## 3. No `None` checks remain on wrapper results (SC-006)

```bash
grep -rnE 'is None|if not (artifact_result|response|result_tuple|loaded)\b' plugins --include=*.py
```

Expected: none of the six sites listed in research R4 remain (`infrahub_utils.py` `nodes_from_kind is None`,
`response`, `peers.py` `loaded is None`, `object_file_fetch.py` `result_tuple is None`, `artifact_fetch.py`
`artifact_result`, and the schema `None` that meant "lookup failed"). A remaining `node_schema is None` is correct: it
now means only "no schema".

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
