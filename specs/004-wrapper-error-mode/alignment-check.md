# Alignment Check: Spec Against the Idea Brief

**Date**: 2026-12-02

## Source

The idea brief grilled with the user on 2026-12-02 (status "Ready for next step"), passed inline as the input of
`speckit-specify`. No URL was involved. The brief is the full input text recorded in the conversation and summarised
in `spec.md` under Clarifications.

## Verdict

⚠️ MINOR DRIFT (proceeding). Every requirement, success criterion, governance gate and out-of-scope item of the brief
is in the spec. Four differences change wording or narrow a statement; each was introduced by research or the
critique for a stated reason, and none removes scope.

## Findings

| Severity | Category | Brief reference | Spec reference | Description |
|---|---|---|---|---|
| Minor | Changed | FR-003 ("current not-found message") | Edge Cases, SC-003, contract | `object_file_fetch`'s absence message changes to "{kind} node (id=…) not found". The brief allowed one wording change (the inventory's unknown-kind line). Research R5 found the `object_file_fetch` message has the same problem: it asks for `-vvv` for an answer the plugin already has. |
| Minor | Changed | P2 journey ("fails with an authentication error") | User Story 2, scenarios 1-2 | The partial failure is now a 403 on one kind, and a new scenario covers every kind failing. Critique P2: with one token, an authentication failure fails every kind, so the brief's scenario could not be tested against a real server. |
| Minor | Changed | FR-005 ("messages unchanged") | FR-005, Edge Cases | Narrowed to messages passed to `fail_json`. A failure the `node` module does not catch now reports the SDK's error type instead of `Exception`, with the same text (critique E1). |
| Minor | Added | Open question (CI and SDK 1.24) | Clarifications, SC-007, FR-009 | The open question was answered from CI history: scheduled sanity has failed on `stable` since 2026-11-11 because of the decorator's `except` order. SC-007 makes "sanity passes again" a success criterion. This was the brief's own open question, resolved, not new scope. |

## Action

Proceed. No remediation pass was needed (0 of 2 used). The four findings should be confirmed by the user when they
review `tasks.md`.
