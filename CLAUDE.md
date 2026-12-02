@AGENTS.md

<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
at `specs/004-wrapper-error-mode/plan.md`
<!-- SPECKIT END -->

## Active Technologies

Supported versions of Python, `ansible-core` and `infrahub-sdk` are declared in `pyproject.toml` (`requires-python`,
`[project] dependencies`); `requirements.txt` declares what Ansible users install. Read them there; do not copy
version numbers into this file.

## Recent Changes

- 004-wrapper-error-mode: `InfrahubclientWrapper` lets SDK errors through; plugins report a failure once as `<type>: <text>` (`is_absence`, `describe_error` in `plugins/module_utils/exception.py`); minimum `infrahub-sdk` 1.24.0
- 001-inventory-fetch-performance: Cut dynamic inventory fetch round-trips — query projection, bounded peer fetches, batched refill
