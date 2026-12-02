# Feature Specification: One Error Mode for the Infrahub Client Wrapper

**Feature Branch**: `004-wrapper-error-mode`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: the idea brief grilled on 2026-12-02 ("One error mode for InfrahubclientWrapper: the
wrapper lets SDK errors through, and every plugin names the cause of a failure"), from candidate 1 of the
2026-12-01 architecture review.

## Clarifications

### Session 2026-12-02

- Q: Who is the primary user? → A: The playbook author or operator whose task or inventory run fails while talking
  to Infrahub. The collection contributor who adds wrapper methods is a secondary user and the reason to do it now.
- Q: What is the smallest change the operator notices? → A: At default verbosity, the failure message names the
  cause (the error type and its text), once, and a failure is never reported as "not found". Wording around the
  cause, exit status and the inventory's warn-and-continue behaviour stay as they are.
- Q: Which errors mean "it does not exist"? → A: Exactly the SDK's `NodeNotFoundError`, `BranchNotFoundError` and
  `SchemaNotFoundError`. `NodeInvalidError` (a subclass of `NodeNotFoundError` that means "wrong kind") is a failure.
- Q: Does the wrapper get an error type of its own? → A: No. The wrapper lets the SDK's errors through unchanged.
- Q: Which SDK version is the minimum? → A: `infrahub-sdk` 1.24.0. It is the release that puts every lookup miss in
  one of the three absence classes.
- Q: Is the artifact path in scope? → A: The fetch half is: it moves to supported SDK API, which closes defects 2
  and 3 of issue #404. The generate half keeps its current request, because the SDK's public call drops the branch.
- Q: How is the change of decision recorded? → A: A new ADR-0006 supersedes the error-mapping bullet of ADR-0002;
  the constitution's Principle IV points at it.
- Q: Does CI already run on SDK 1.24? → A: Yes. The sanity jobs install the latest SDK, and every scheduled run on
  `stable` has failed since 2026-11-11 with `bad-except-order` in `plugins/module_utils/exception.py:92` and `:99`
  ("GraphQLError is an ancestor class of SchemaNotFoundError / BranchNotFoundError"). The last passing run is from
  2026-11-10, the day SDK 1.24.0 was released. This feature removes those `except` clauses.

## User Scenarios & Testing *(mandatory)*

The three stories ship together. Every plugin uses the same client wrapper, so when the wrapper stops returning
nothing on failure, every caller that tests for nothing has to change in the same release. Each story can still be
tested and demonstrated on its own.

### User Story 1 - A failing task names the cause (Priority: P1)

An operator runs a playbook that fetches an artifact, generates an artifact, fetches a file object, runs a GraphQL
query, or uses the lookup plugin. The Infrahub server is down, slow, or rejects their token. Today the task tells
them the artifact could not be found, or asks them to re-run with `-vvv`. They want the first run to tell them what
went wrong.

**Why this priority**: This is where the current message points the operator at the wrong cause. "Unable to find"
sends them to check the artifact name while the real problem is the server or the token.

**Independent Test**: For each of the five entry points, simulate an unreachable server, a timeout, a 401, a 403 and
a GraphQL error. Run the task at default verbosity and read the failure message.

**Acceptance Scenarios**:

1. **Given** the Infrahub server is unreachable, **When** a playbook runs `artifact_fetch`, `artifact_generate`,
   `object_file_fetch`, `query_graphql` or the lookup plugin, **Then** the task fails and its message contains the
   error type (for example `ServerNotReachableError`) and the error's text.
2. **Given** the same failure, **When** the task fails, **Then** the message does not say "Unable to find", "No
   artifact found" or "re-run with -vvv".
3. **Given** the server rejects the token, **When** `artifact_fetch` reads the stored artifact content, **Then** the
   task fails and names the failure as an authentication failure, and no error page is returned as content.
4. **Given** the requested artifact does not exist, **When** `artifact_fetch` runs, **Then** the task fails with
   the current not-found message, which names the filters, and not with an internal error.

---

### User Story 2 - An inventory run names the cause for each kind that failed (Priority: P2)

An operator builds an inventory that requests several node kinds. The fetch of one kind fails. Today the hosts of
the other kinds are returned and a warning says that a line was logged above and to re-run with `-vvv` for the
reason. They want the warning itself to say why.

**Why this priority**: The inventory already admits that something failed and keeps going, so the operator is not
misled; they only lose a run. It is second for that reason.

**Independent Test**: Build an inventory that requests two kinds where the query for one kind is refused with a
permission error. Compare the hosts with a run where nothing fails, and read the warning.

**Acceptance Scenarios**:

1. **Given** an inventory that requests two kinds, and the query for one kind is refused with a permission error
   (403), **When** the inventory is built, **Then** the hosts of the other kind are returned as today, and the warning
   for the failed kind contains the error type and its text.
2. **Given** an inventory whose every kind fails, for example because the token is rejected, **When** the inventory
   is built, **Then** the run fails, and its message lists each kind with the error type and its text.
3. **Given** an inventory that requests a kind that does not exist in the schema, **When** the inventory is built,
   **Then** the warning says that no schema was found for that kind, and does not suggest that the lookup failed.
4. **Given** an inventory where nothing fails, **When** the inventory is built, **Then** its output is identical to
   the output before this change.

---

### User Story 3 - Module failures read the same as today (Priority: P3)

An operator uses the `node`, `branch` or `schema` module. These modules already report the error's text when a call
fails. This story makes sure that they keep doing so after the change.

**Why this priority**: It protects behaviour that already works. It adds no new value for the operator; its value
is that the change does not break them.

**Independent Test**: Record each module's failure message for the failure matrix before the change, and compare
after the change.

**Acceptance Scenarios**:

1. **Given** any failure in the failure matrix, **When** the `node`, `branch` or `schema` module runs, **Then** the
   message it reports is the same as before the change.
2. **Given** a branch that does not exist, **When** the `branch` module runs with `state: absent`, **Then** it
   reports the branch as already absent, as today.

---

### Edge Cases

- **A node of the wrong kind**: the SDK raises `NodeInvalidError`, a subclass of `NodeNotFoundError`. It means the
  identifier points at a node of another kind, not that the node is missing. It is reported as a failure with its
  cause, not as "not found".
- **An inventory kind with no schema**: today's message is "no schema found, or the schema lookup failed", because
  the plugin cannot tell the two apart. After the change, a missing schema gives "no schema found for kind X", and any
  other error is named with its cause.
- **A file object that does not exist**: `object_file_fetch` reports a missing node and a failed call with the same
  message today, which asks to run with `-vvv`. After the change, a missing node gives "{kind} node (id=…) not
  found", and any other error is named with its cause.
- **Artifact generate**: it keeps its current request to Infrahub, because the SDK's public generate call does not
  pass the branch. A failure of that request is still named with its cause. Whether the generation itself succeeds
  is not checked (issue #404, defect 1).
- **A storage response that is not a success while fetching artifact content**: the task fails and names the status.
  Before the change, the error page was returned as the artifact content.
- **Nested wrapper calls**: a wrapper method that calls another wrapper method no longer passes through the error
  mapping twice, so a timeout inside an artifact fetch can no longer turn into "Unable to find".
- **A failure the `node` module does not catch**: the schema lookup and node lookups at the start of a `node` task
  are not inside an error handler. Ansible reports such a failure as a module failure. Before the change its type was
  `Exception`; after the change it is the SDK's class (for example `ServerNotReachableError`), with the same text.
- **A failure that is not an Infrahub error** (for example an invalid `validate_certs` value, or a network error
  raised below the SDK): it is reported with its type and text like any other failure.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: For wrapper calls that raise, the exception path MUST be independent of whether the wrapper was
  constructed with a display, without one, or around an existing Infrahub client.
- **FR-002**: For inventory, lookup, and action-plugin failures other than an expected absence, the message at default
  verbosity MUST contain the error type and its text; module messages remain governed by FR-005.
- **FR-003**: Where a missing node, branch, schema, or artifact has an expected result, preserve that entry point's
  existing not-found or already-absent result. `NodeInvalidError` is a failure, even though it inherits from
  `NodeNotFoundError`. A missing branch or schema at an action that does not expect it is a failure.
- **FR-004**: The inventory MUST keep returning the hosts of the kinds that were fetched, and MUST name the error type
  and its text in the warning for each kind that failed.
- **FR-005**: Except for the `branch` lookup-failure message below, the messages that the `node`, `branch` and `schema`
  modules pass to `fail_json` MUST be unchanged. A
  failure that a module does not catch is reported by Ansible as a module failure; its error type changes from
  `Exception` to the SDK's class, and its text is unchanged. One message changes: the `branch` module's
  lookup-failure message prints the error class, so it now names the SDK class (for example
  `<class 'infrahub_sdk.exceptions.base.ServerNotReachableError'>`) where it printed `<class 'Exception'>`; its error
  text is unchanged.
- **FR-006**: A failure MUST appear once in the operator's output at default verbosity, in the message of the plugin
  that handles it. The wrapper MUST NOT log failures itself. Debugging detail, such as the parameters of the failed
  call, MUST stay available at `-vvv`.
- **FR-007**: An artifact fetch MUST read the stored content through supported SDK API. A storage response that is
  not a success MUST fail the task and name the status. A 401 or 403 MUST be named as an authentication failure.
- **FR-008**: An artifact that does not exist MUST be reported as not found under FR-003, and never as an internal
  error.
- **FR-009**: The collection MUST declare `infrahub-sdk` 1.24.0 as its minimum supported version.
- **FR-010**: The change of decision MUST be recorded in a new ADR that supersedes the error-mapping part of ADR-0002,
  and the constitution's Principle IV MUST point at it.
- **FR-011**: The release MUST carry a news fragment of type `changed` that names the new minimum SDK version and the
  change to failure messages.

### Key Entities

- **Infrahub client wrapper**: the one place the collection reaches Infrahub through. After this change it has one
  failure behaviour: it lets the SDK's error through unchanged.
- **Absence**: the requested node, branch or schema kind does not exist. One of three SDK error classes.
- **Failure**: any other error from a call to Infrahub, including errors raised below the SDK.
- **Entry point**: one of the eight places an operator meets a failure: the inventory, the lookup plugin, the
  `artifact_fetch`, `artifact_generate`, `object_file_fetch` and `query_graphql` actions, and the `node` and `branch`
  modules. The `schema` module is covered by FR-005.
- **Failure matrix**: the eight entry points crossed with five failure types: server unreachable, timeout, 401, 403,
  GraphQL error.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In 100% of the 40 cases of the failure matrix, the message at default verbosity names the cause, and
  no message asks the operator to re-run with `-vvv`. For the inventory, the lookup plugin and the four actions, the
  cause is the error type and its text (FR-002). For the `node` and `branch` modules, it is the error text, as today
  (FR-005).
- **SC-002**: No case of the failure matrix is reported as "not found".
- **SC-003**: For each entry point, a request for something that does not exist gives the same not-found message as
  before the change, except the inventory's unknown-kind line and the `object_file_fetch` line described in Edge
  Cases.
- **SC-004**: In every case of the failure matrix, the cause appears exactly once in the output at default
  verbosity.
- **SC-005**: When nothing fails, the inventory output is identical to the output before the change for the four
  inventory shapes that the integration suite checks, and the request budgets set by PR #374 are unchanged.
- **SC-006**: Adding a wrapper method needs no error-handling code in the wrapper, and the number of places in the
  plugins that test whether a wrapper call returned nothing goes from 6 to 0.
- **SC-007**: The scheduled sanity runs on the default branch pass again with SDK 1.24.0 installed.

## Assumptions

- Users who upgrade the collection also install `infrahub-sdk` 1.24.0 or later. The removed helpers and changed
  failure-message contract make this a major release (`changes/major` label).
- In SDK 1.24.0, a lookup miss arrives as one of the three absence classes on every SDK call the collection uses,
  whether the server reported it or the SDK decided it. This comes from the 1.24.0 release notes, and SC-003 checks
  it for each entry point.
- The Infrahub server versions the collection supports do not change. They are the versions the integration suite
  runs against (the `infrahub-testcontainers` version pinned in `uv.lock`). SDK 1.24.0 is not known to drop support
  for an older server; the integration run before merge checks the pinned version.
- Failure messages that change are listed in the release's news fragment, so users who match on message text in a
  playbook can find them.
- The arguments of every plugin stay as they are. The standard argument specification does not change.
- No CI workflow changes. The scheduled sanity runs already install the latest SDK.

### Out of Scope

- One shared module that builds the connection for every plugin (candidate 2 of the architecture review). It
  follows as a separate change after this one.
- Making the action plugins apply their module's argument specification. It would make them stricter and gets its
  own issue.
- Generating an artifact through the SDK's public call, and checking whether a generation succeeded (issue #404,
  defect 1, which depends on issue #398).
- Changing the wording of messages beyond adding the cause and the inventory's unknown-kind line.
- Type checking of `infrahub_utils.py` (issue #378) and direct reads of the SDK's node store (issue #380).
