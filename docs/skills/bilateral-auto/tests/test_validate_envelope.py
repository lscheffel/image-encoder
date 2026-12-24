"""Standard-library unittest suite for validate_envelope.py (no PyYAML)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "validate_envelope.py"
EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"

_spec = importlib.util.spec_from_file_location("validate_envelope", SCRIPT_PATH)
assert _spec and _spec.loader
ve = importlib.util.module_from_spec(_spec)
sys.modules["validate_envelope"] = ve
_spec.loader.exec_module(ve)


def _make_envelope(
    root: str = "bilateral_handoff",
    role: str = "GIVER",
    *,
    stream_id: str = "bilat-test-stream",
    serial: str = "BILAT-20261224-101",
    end_status: str = "IN_PROGRESS",
    end_complete: bool = True,
    extra_after_end: str = "",
    outer_end: bool = False,
    omit_end: bool = False,
    nested_end: bool = False,
    include_target: bool = False,
    profile: str = "STANDARD",
    ledger_block: str | None = None,
    auth_block: str | None = None,
    worktree_block: str | None = None,
) -> str:
    wt = worktree_block or (
        '    worktree_state:\n'
        '      status: "CLEAN"\n'
        '      staged: []\n'
        '      unstaged: []\n'
        '      untracked: []\n'
        '      preexisting_wip_preserved: "NOT_APPLICABLE"\n'
    )
    auth = auth_block or (
        '  authorization:\n'
        '    status: "NOT_REQUIRED"\n'
        '    required_for_next_action: false\n'
        '    operator_declaration_ref: null\n'
        '    authorized_operations: []\n'
        '    gated_operations: []\n'
        '    scope: []\n'
        '    prohibited: []\n'
    )
    ledger = ledger_block if ledger_block is not None else (
        '  ledger:\n'
        '    entries_count: 0\n'
        '    compacted_segments: []\n'
        '    entries: []\n'
    )
    target = ""
    if include_target:
        target = (
            '  target:\n'
            '    repository: "owner/repo"\n'
            '    branch: "feat/x"\n'
            '    base_sha: "0000000000000000000000000000000000000001"\n'
            '    head_sha: "0000000000000000000000000000000000000002"\n'
            '    diff_scope: ["a.py"]\n'
            '    worktree_state:\n'
            '      status: "CLEAN"\n'
            '      staged: []\n'
            '      unstaged: []\n'
            '      untracked: []\n'
            '      preexisting_wip_preserved: "NOT_APPLICABLE"\n'
            '    blind_first_pass:\n'
            '      required: true\n'
            '      stage: "INITIAL_BLIND"\n'
            '      rationale_withheld_until_verdict: true\n'
        )
    nested = ""
    if nested_end:
        nested = (
            '    end:\n'
            f'      status: "{end_status}"\n'
            f'      complete: {"true" if end_complete else "false"}\n'
        )
    end_section = ""
    if not omit_end and not outer_end and not nested_end:
        end_section = (
            '  end:\n'
            f'    status: "{end_status}"\n'
            f'    complete: {"true" if end_complete else "false"}\n'
        )
    outer_end_section = ""
    if outer_end:
        outer_end_section = (
            'end:\n'
            f'  status: "{end_status}"\n'
            f'  complete: {"true" if end_complete else "false"}\n'
        )
    return (
        f'{root}:\n'
        f'  stream_id: "{stream_id}"\n'
        f'  serial: "{serial}"\n'
        '  protocol: "BILATERAL 4.0.1"\n'
        f'  profile: "{profile}"\n'
        '  mode: "AUTO"\n'
        f'  role: "{role}"\n'
        '  direction: "GIVER -> TAKER"\n'
        '  sender: "CHATGPT"\n'
        '  recipient: "GEMINI"\n'
        '  in_response_to: null\n'
        '  status: "AUDIT_COMPLETE"\n'
        '  writer_ownership:\n'
        '    current_writer: "NONE"\n'
        '    transfer_requested: false\n'
        '    previous_writer_stopped: true\n'
        '  repository:\n'
        '    name: "owner/repo"\n'
        '    branch: "feat/x"\n'
        '    base_sha: "0000000000000000000000000000000000000001"\n'
        '    head_sha: "0000000000000000000000000000000000000002"\n'
        '    head_changed: false\n'
        '    head_change_reason: null\n'
        '    upstream: "origin/feat/x"\n'
        '    ahead_behind: "0/0"\n'
        f'{wt}'
        f'{nested}'
        f'{target}'
        f'{auth}'
        '  findings: []\n'
        '  rulings: []\n'
        f'{ledger}'
        f'{end_section}'
        f'{extra_after_end}'
        f'{outer_end_section}'
    )


class TestEnvelopeBoundary(unittest.TestCase):
    def test_valid_all_four_roots(self) -> None:
        cases = [
            ("bilateral_handoff", "GIVER", False),
            ("bilateral_return", "TAKER", False),
            ("bilateral_audit", "REEVALUATOR", True),
            ("bilateral_adjudication", "CONSOLIDATOR", False),
        ]
        for root, role, need_target in cases:
            res = ve.validate_envelope(_make_envelope(root, role, include_target=need_target))
            self.assertTrue(res.valid, f"{root}: {res.to_dict()}")
            self.assertEqual(res.envelope_root, root)
            self.assertFalse(res.cycle_closed)

    def test_reject_end_at_outer_mapping(self) -> None:
        res = ve.validate_envelope(_make_envelope(outer_end=True))
        self.assertFalse(res.valid)
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_end_nested_inside_field(self) -> None:
        res = ve.validate_envelope(_make_envelope(nested_end=True))
        self.assertFalse(res.valid)
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_sibling_after_end(self) -> None:
        res = ve.validate_envelope(_make_envelope(extra_after_end='  trailing: "oops"\n'))
        self.assertFalse(res.valid)
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_missing_end(self) -> None:
        res = ve.validate_envelope(_make_envelope(omit_end=True))
        self.assertFalse(res.valid)
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_duplicate_end(self) -> None:
        raw = _make_envelope(extra_after_end='  end:\n    status: "IN_PROGRESS"\n    complete: true\n')
        res = ve.validate_envelope(raw)
        self.assertFalse(res.valid)
        self.assertIn("DUPLICATE_END_KEY", res.error_codes)

    def test_reject_ambiguous_roots(self) -> None:
        raw = _make_envelope("bilateral_handoff", "GIVER") + _make_envelope("bilateral_return", "TAKER")
        res = ve.validate_envelope(raw)
        self.assertFalse(res.valid)
        self.assertIn("AMBIGUOUS_ENVELOPE_ROOT", res.error_codes)


class TestTerminationDiagnostics(unittest.TestCase):
    def test_missing_end_key_distinct(self) -> None:
        res = ve.validate_envelope(_make_envelope(omit_end=True))
        self.assertIn("MISSING_END_KEY", res.error_codes)
        self.assertNotIn("TRUNCATED", res.error_codes)
        self.assertNotIn("MALFORMED_YAML", res.error_codes)

    def test_malformed_yaml_tabs(self) -> None:
        res = ve.validate_envelope("bilateral_handoff:\n\tstream_id: \"abc\"\n")
        self.assertFalse(res.valid)
        self.assertIn("MALFORMED_YAML", res.error_codes)

    def test_truncated_dangling_key(self) -> None:
        res = ve.validate_envelope('bilateral_handoff:\n  stream_id: "bilat-test"\n  end:\n')
        self.assertFalse(res.valid)
        self.assertIn("TRUNCATED", res.error_codes)

    def test_truncated_unclosed_fence(self) -> None:
        res = ve.validate_envelope('```yaml\nbilateral_handoff:\n  stream_id: "bilat-test"\n')
        self.assertFalse(res.valid)
        self.assertIn("TRUNCATED", res.error_codes)

    def test_unsupported_syntax_fails_closed(self) -> None:
        res = ve.validate_envelope("bilateral_handoff:\n  alias: *anchor\n")
        self.assertFalse(res.valid)
        self.assertIn("UNSUPPORTED_YAML_SYNTAX", res.error_codes)


class TestProtocolAndContextual(unittest.TestCase):
    def test_stream_id_validation(self) -> None:
        bad = ve.validate_envelope(_make_envelope(stream_id="BAD ID!"))
        self.assertFalse(bad.valid)
        self.assertIn("INVALID_STREAM_ID", bad.error_codes)

    def test_closed_restricted_to_consolidator(self) -> None:
        bad = ve.validate_envelope(_make_envelope("bilateral_return", "TAKER", end_status="CLOSED"))
        self.assertFalse(bad.valid)
        self.assertIn("INVALID_CLOSURE_ROLE", bad.error_codes)

        good = ve.validate_envelope(_make_envelope("bilateral_adjudication", "CONSOLIDATOR", end_status="CLOSED"))
        self.assertTrue(good.valid, good.to_dict())
        self.assertTrue(good.cycle_closed)

    def test_complete_true_is_not_cycle_closed(self) -> None:
        res = ve.validate_envelope(_make_envelope(end_status="IN_PROGRESS", end_complete=True))
        self.assertTrue(res.valid)
        self.assertFalse(res.cycle_closed)

    def test_serial_monotonicity_and_rollover_within_stream(self) -> None:
        prev = _make_envelope(serial="BILAT-20261224-099")
        curr_ok = _make_envelope(serial="BILAT-20261225-100")
        res_ok = ve.validate_envelope(curr_ok, previous_text=prev)
        self.assertTrue(res_ok.valid, res_ok.to_dict())

        curr_bad = _make_envelope(serial="BILAT-20261225-001")
        res_bad = ve.validate_envelope(curr_bad, previous_text=prev)
        self.assertFalse(res_bad.valid)
        self.assertIn("SERIAL_NOT_MONOTONIC", res_bad.error_codes)

    def test_distinct_streams_are_independent(self) -> None:
        prev = _make_envelope(stream_id="stream-alpha", serial="BILAT-20261224-200")
        curr = _make_envelope(stream_id="stream-beta", serial="BILAT-20261224-001")
        res = ve.validate_envelope(curr, previous_text=prev)
        self.assertTrue(res.valid, res.to_dict())

    def test_undeclared_serial_gap(self) -> None:
        prev = _make_envelope(serial="BILAT-20261224-010")
        curr = _make_envelope(serial="BILAT-20261224-012")
        res = ve.validate_envelope(curr, previous_text=prev)
        self.assertFalse(res.valid)
        self.assertIn("UNDECLARED_SERIAL_GAP", res.error_codes)

    def test_authorization_operator_requires_ref(self) -> None:
        auth = (
            '  authorization:\n'
            '    status: "OPERATOR_AUTHORIZED"\n'
            '    required_for_next_action: false\n'
            '    operator_declaration_ref: null\n'
            '    authorized_operations: []\n'
            '    gated_operations: []\n'
            '    scope: []\n'
            '    prohibited: []\n'
        )
        res = ve.validate_envelope(_make_envelope(auth_block=auth))
        self.assertFalse(res.valid)
        self.assertIn("MISSING_OPERATOR_DECLARATION_REF", res.error_codes)
        self.assertFalse(res.epistemic_limits["operator_identity_authenticated"])

    def test_legacy_2x_read_only_compatibility(self) -> None:
        legacy = (
            'bilateral_handoff:\n'
            '  serial: "BILAT-20261223-101"\n'
            '  protocol: "BILATERAL 2.5.1"\n'
            '  sender: "CHATGPT"\n'
            '  recipient: "GEMINI"\n'
        )
        res = ve.validate_envelope(legacy)
        self.assertTrue(res.valid, res.to_dict())
        self.assertTrue(res.legacy_read_only)
        self.assertIn("stream_id", res.skipped_checks)
        self.assertIn("end_terminator", res.skipped_checks)

    def test_canonical_digest_helper(self) -> None:
        digest = ve.compute_canonical_segment_digest([{"b": 2, "a": 1}])
        self.assertEqual(len(digest), 64)
        self.assertEqual(digest, ve.compute_canonical_segment_digest([{"a": 1, "b": 2}]))


class TestRepositoryExamples(unittest.TestCase):
    def test_both_401_examples_pass(self) -> None:
        for name in ("chatgpt-to-gemini-handoff.md", "gemini-to-chatgpt-return.md"):
            text = (EXAMPLES_DIR / name).read_text(encoding="utf-8")
            res = ve.validate_envelope(text)
            self.assertTrue(res.valid, f"{name}: {res.to_dict()}")


if __name__ == "__main__":
    unittest.main()
