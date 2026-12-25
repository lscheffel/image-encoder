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
    in_response_to: str = "null",
    end_status: str = "IN_PROGRESS",
    end_complete: bool = True,
    extra_after_end: str = "",
    outer_end: bool = False,
    omit_end: bool = False,
    nested_end: bool = False,
    include_target: bool = False,
    blind_required: bool = True,
    profile: str = "STANDARD",
    current_writer: str = "NONE",
    transfer_requested: bool = False,
    previous_writer_stopped: bool = True,
    head_sha: str = "0000000000000000000000000000000000000002",
    head_changed: bool = False,
    head_change_reason: str = "null",
    findings_block: str = "  findings: []\n",
    rulings_block: str = "  rulings: []\n",
    ledger_block: str | None = None,
    auth_block: str | None = None,
    worktree_block: str | None = None,
) -> str:
    wt = worktree_block or (
        "    worktree_state:\n"
        '      status: "CLEAN"\n'
        "      staged: []\n"
        "      unstaged: []\n"
        "      untracked: []\n"
        '      preexisting_wip_preserved: "NOT_APPLICABLE"\n'
    )
    auth = auth_block or (
        "  authorization:\n"
        '    status: "NOT_REQUIRED"\n'
        "    required_for_next_action: false\n"
        "    operator_declaration_ref: null\n"
        "    authorized_operations: []\n"
        "    gated_operations: []\n"
        "    scope: []\n"
        "    prohibited: []\n"
    )
    ledger = (
        ledger_block
        if ledger_block is not None
        else ("  ledger:\n    entries_count: 0\n    compacted_segments: []\n    entries: []\n")
    )
    target = ""
    if include_target:
        target = (
            "  target:\n"
            '    repository: "owner/repo"\n'
            '    branch: "feat/x"\n'
            '    base_sha: "0000000000000000000000000000000000000001"\n'
            f'    head_sha: "{head_sha}"\n'
            '    diff_scope: ["a.py"]\n'
            "    worktree_state:\n"
            '      status: "CLEAN"\n'
            "      staged: []\n"
            "      unstaged: []\n"
            "      untracked: []\n"
            '      preexisting_wip_preserved: "NOT_APPLICABLE"\n'
            "    blind_first_pass:\n"
            f'      required: {"true" if blind_required else "false"}\n'
            '      stage: "INITIAL_BLIND"\n'
            "      rationale_withheld_until_verdict: true\n"
        )
    nested = ""
    if nested_end:
        nested = (
            "    end:\n"
            f'      status: "{end_status}"\n'
            f'      complete: {"true" if end_complete else "false"}\n'
        )
    end_section = ""
    if not omit_end and not outer_end and not nested_end:
        end_section = (
            "  end:\n"
            f'    status: "{end_status}"\n'
            f'    complete: {"true" if end_complete else "false"}\n'
        )
    outer_end_section = ""
    if outer_end:
        outer_end_section = (
            "end:\n"
            f'  status: "{end_status}"\n'
            f'  complete: {"true" if end_complete else "false"}\n'
        )
    return (
        f"{root}:\n"
        f'  stream_id: "{stream_id}"\n'
        f'  serial: "{serial}"\n'
        '  protocol: "BILATERAL 4.0.1"\n'
        f'  profile: "{profile}"\n'
        '  mode: "AUTO"\n'
        f'  role: "{role}"\n'
        '  direction: "GIVER -> TAKER"\n'
        '  sender: "CHATGPT"\n'
        '  recipient: "GEMINI"\n'
        f"  in_response_to: {in_response_to}\n"
        '  status: "AUDIT_COMPLETE"\n'
        "  writer_ownership:\n"
        f'    current_writer: "{current_writer}"\n'
        f'    transfer_requested: {"true" if transfer_requested else "false"}\n'
        f'    previous_writer_stopped: {"true" if previous_writer_stopped else "false"}\n'
        "  repository:\n"
        '    name: "owner/repo"\n'
        '    branch: "feat/x"\n'
        '    base_sha: "0000000000000000000000000000000000000001"\n'
        f'    head_sha: "{head_sha}"\n'
        f'    head_changed: {"true" if head_changed else "false"}\n'
        f"    head_change_reason: {head_change_reason}\n"
        '    upstream: "origin/feat/x"\n'
        '    ahead_behind: "0/0"\n'
        f"{wt}{nested}{target}{auth}{findings_block}{rulings_block}"
        f"{ledger}{end_section}{extra_after_end}{outer_end_section}"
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
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_end_nested_inside_field(self) -> None:
        res = ve.validate_envelope(_make_envelope(nested_end=True))
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_sibling_after_end(self) -> None:
        res = ve.validate_envelope(_make_envelope(extra_after_end='  trailing: "oops"\n'))
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_missing_end(self) -> None:
        res = ve.validate_envelope(_make_envelope(omit_end=True))
        self.assertIn("MISSING_END_KEY", res.error_codes)

    def test_reject_duplicate_end(self) -> None:
        raw = _make_envelope(extra_after_end='  end:\n    status: "IN_PROGRESS"\n    complete: true\n')
        res = ve.validate_envelope(raw)
        self.assertIn("DUPLICATE_END_KEY", res.error_codes)

    def test_reject_ambiguous_roots(self) -> None:
        raw = _make_envelope("bilateral_handoff", "GIVER") + _make_envelope("bilateral_return", "TAKER")
        res = ve.validate_envelope(raw)
        self.assertIn("AMBIGUOUS_ENVELOPE_ROOT", res.error_codes)


class TestParserAdversarial(unittest.TestCase):
    def test_plain_scalar_with_apostrophe_and_hash(self) -> None:
        parsed = ve.parse_yaml_subset(
            "bilateral_handoff:\n"
            "  note: don't fail on issue#123 # real comment\n"
            '  quoted: "keep # hash inside"\n'
        )
        env = parsed["bilateral_handoff"]
        self.assertEqual(env["note"], "don't fail on issue#123")
        self.assertEqual(env["quoted"], "keep # hash inside")

    def test_block_scalar_as_first_and_subsequent_list_mapping_field(self) -> None:
        parsed = ve.parse_yaml_subset(
            "findings:\n"
            "  - claim: |\n"
            "      line one\n"
            "      line two\n"
            '    severity: "MINOR"\n'
            "    evidence: >\n"
            "      ev line\n"
            '    status: "OPEN"\n'
        )
        item = parsed["findings"][0]
        self.assertEqual(item["claim"], "line one\nline two")
        self.assertEqual(item["severity"], "MINOR")
        self.assertEqual(item["evidence"], "ev line")
        self.assertEqual(item["status"], "OPEN")

    def test_malformed_yaml_tabs_reports_line(self) -> None:
        res = ve.validate_envelope('bilateral_handoff:\n\tstream_id: "abc"\n')
        self.assertIn("MALFORMED_YAML", res.error_codes)
        self.assertEqual(res.diagnostics[0].location, "L2")

    def test_truncated_dangling_key_and_unclosed_fence(self) -> None:
        r1 = ve.validate_envelope('bilateral_handoff:\n  stream_id: "bilat-test"\n  end:\n')
        self.assertIn("TRUNCATED", r1.error_codes)
        r2 = ve.validate_envelope('```yaml\nbilateral_handoff:\n  stream_id: "bilat-test"\n')
        self.assertIn("TRUNCATED", r2.error_codes)

    def test_unsupported_syntax_fails_closed(self) -> None:
        res = ve.validate_envelope("bilateral_handoff:\n  alias: *anchor\n")
        self.assertIn("UNSUPPORTED_YAML_SYNTAX", res.error_codes)


class TestPairwiseLevel2(unittest.TestCase):
    def test_in_response_to_and_role_transition_valid(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", serial="BILAT-20261224-099")
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261225-100",
            in_response_to='"BILAT-20261224-099"',
        )
        res = ve.validate_envelope(curr, previous_text=prev)
        self.assertTrue(res.valid, res.to_dict())

    def test_in_response_to_mismatch_rejected(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", serial="BILAT-20261224-101")
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-999"',
        )
        res = ve.validate_envelope(curr, previous_text=prev)
        self.assertIn("IN_RESPONSE_TO_MISMATCH", res.error_codes)

    def test_invalid_role_transition_and_light_exception(self) -> None:
        prev = _make_envelope("bilateral_return", "TAKER", serial="BILAT-20261224-101")
        bad = _make_envelope(
            "bilateral_adjudication",
            "CONSOLIDATOR",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            profile="STANDARD",
        )
        self.assertIn("INVALID_ROLE_TRANSITION", ve.validate_envelope(bad, previous_text=prev).error_codes)

        good_light = _make_envelope(
            "bilateral_adjudication",
            "CONSOLIDATOR",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            profile="LIGHT",
        )
        self.assertTrue(ve.validate_envelope(good_light, previous_text=prev).valid)

    def test_writer_transfer_and_head_change_reason(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", current_writer="CHATGPT")
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            current_writer="GEMINI",
            transfer_requested=False,
            previous_writer_stopped=False,
            head_sha="0000000000000000000000000000000000000009",
        )
        codes = ve.validate_envelope(curr, previous_text=prev).error_codes
        self.assertIn("INVALID_WRITER_TRANSFER", codes)
        self.assertIn("MISSING_HEAD_CHANGE_REASON", codes)

    def test_wip_path_lost_detected(self) -> None:
        prev_wt = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: []\n'
            '      unstaged: ["keep.py"]\n'
            "      untracked: []\n"
            "      preexisting_wip_preserved: true\n"
        )
        prev = _make_envelope("bilateral_handoff", "GIVER", worktree_block=prev_wt)
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
        )
        res = ve.validate_envelope(curr, previous_text=prev)
        self.assertIn("WIP_PATH_LOST", res.error_codes)

    def test_finding_claim_or_severity_mismatch(self) -> None:
        f_prev = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MINOR"\n'
            '      classification: "CONFIRMED_DEFECT"\n'
            '      claim: "Original claim"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        f_curr = f_prev.replace("MINOR", "BLOCKER").replace("Original claim", "Changed claim")
        prev = _make_envelope("bilateral_handoff", "GIVER", findings_block=f_prev)
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            findings_block=f_curr,
        )
        codes = ve.validate_envelope(curr, previous_text=prev).error_codes
        self.assertIn("FINDING_CLAIM_MUTATED", codes)
        self.assertIn("FINDING_SEVERITY_MUTATED", codes)

    def test_distinct_streams_and_closed_role(self) -> None:
        prev = _make_envelope(stream_id="stream-alpha", serial="BILAT-20261224-200")
        curr = _make_envelope(stream_id="stream-beta", serial="BILAT-20261224-001")
        self.assertTrue(ve.validate_envelope(curr, previous_text=prev).valid)

        bad_close = _make_envelope("bilateral_return", "TAKER", end_status="CLOSED")
        self.assertIn("INVALID_CLOSURE_ROLE", ve.validate_envelope(bad_close).error_codes)

        good_close = _make_envelope("bilateral_adjudication", "CONSOLIDATOR", end_status="CLOSED")
        res = ve.validate_envelope(good_close)
        self.assertTrue(res.valid)
        self.assertTrue(res.cycle_closed)


class TestHistoricalLevel3AndSchema(unittest.TestCase):
    def test_critical_self_verification_forbidden(self) -> None:
        f_block = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "BLOCKER"\n'
            '      classification: "CONFIRMED_DEFECT"\n'
            '      claim: "Critical bug"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "High"\n'
            '      status: "RESOLVED"\n'
            '      authored_by: "CHATGPT"\n'
            '      implemented_by: "GEMINI"\n'
            '      verified_by: "GEMINI"\n'
        )
        res = ve.validate_envelope(_make_envelope(profile="CRITICAL", findings_block=f_block))
        self.assertIn("SELF_VERIFICATION_FORBIDDEN", res.error_codes)

    def test_critical_blind_first_pass_required(self) -> None:
        env = _make_envelope(
            "bilateral_audit",
            "REEVALUATOR",
            profile="CRITICAL",
            include_target=True,
            blind_required=False,
        )
        self.assertIn("INVALID_BLIND_FIRST_PASS", ve.validate_envelope(env).error_codes)

    def test_open_finding_compacted_and_digest_verification(self) -> None:
        seg_entries = [{"entry_id": "LED-001", "seq": 1, "event_type": "ruling_recorded"}]
        digest = ve.compute_canonical_segment_digest(seg_entries)
        f_block = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MINOR"\n'
            '      classification: "IMPROVEMENT"\n'
            '      claim: "Open item"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        ledger = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments:\n"
            '      - segment_id: "SEG-001"\n'
            '        first_entry_id: "LED-001"\n'
            '        last_entry_id: "LED-001"\n'
            "        entry_count: 1\n"
            '        canonical_format: "json-utf8-sortkeys-compact-v1"\n'
            f'        digest_sha256: "{digest}"\n'
            "    entries: []\n"
        )
        env = _make_envelope(findings_block=f_block, ledger_block=ledger)
        r_unv = ve.validate_envelope(env)
        self.assertIn("OPEN_FINDING_COMPACTED", r_unv.error_codes)
        self.assertIn("DIGEST_UNVERIFIED", [d.code for d in r_unv.diagnostics])

        r_ver = ve.validate_envelope(env, canonical_segments_data={"SEG-001": seg_entries})
        self.assertIn("DIGEST_VERIFIED", [d.code for d in r_ver.diagnostics])

        r_bad = ve.validate_envelope(env, canonical_segments_data={"SEG-001": [{"tampered": True}]})
        self.assertIn("DIGEST_MISMATCH", r_bad.error_codes)

    def test_ruling_schema_and_linked_finding_id(self) -> None:
        bad_rulings = (
            "  rulings:\n"
            '    - id: "DEC-001"\n'
            '      authority: "TECHNICAL_ADJUDICATION"\n'
            '      subject: "Topic"\n'
            '      decision: "APPROVED"\n'
            '      rationale: "Basis"\n'
            '      linked_findings: ["NOT-AN-AUD"]\n'
        )
        res = ve.validate_envelope(_make_envelope(rulings_block=bad_rulings))
        self.assertIn("INVALID_RULING_LINK", res.error_codes)

    def test_legacy_2x_read_only_and_repo_examples(self) -> None:
        legacy = (
            "bilateral_handoff:\n"
            '  serial: "BILAT-20261223-101"\n'
            '  protocol: "BILATERAL 2.5.1"\n'
            '  sender: "CHATGPT"\n'
            '  recipient: "GEMINI"\n'
        )
        r_leg = ve.validate_envelope(legacy)
        self.assertTrue(r_leg.valid)
        self.assertTrue(r_leg.legacy_read_only)
        self.assertIn("stream_id", r_leg.skipped_checks)

        for name in ("chatgpt-to-gemini-handoff.md", "gemini-to-chatgpt-return.md"):
            text = (EXAMPLES_DIR / name).read_text(encoding="utf-8")
            res = ve.validate_envelope(text)
            self.assertTrue(res.valid, f"{name}: {res.to_dict()}")


class TestAudit078Regressions(unittest.TestCase):
    def test_wip_added_lost_and_moved_aud_078_001(self) -> None:
        wt_prev = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: ["s1.py"]\n'
            '      unstaged: ["u1.py"]\n'
            '      untracked: ["n1.py"]\n'
            "      preexisting_wip_preserved: true\n"
        )
        # Undeclared move n1.py -> staged + unexpected addition x.py in unstaged + lost s1.py
        wt_curr = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: ["n1.py"]\n'
            '      unstaged: ["u1.py", "x.py"]\n'
            "      untracked: []\n"
            "      preexisting_wip_preserved: false\n"
        )
        prev = _make_envelope("bilateral_handoff", "GIVER", worktree_block=wt_prev)
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            worktree_block=wt_curr,
        )
        codes = ve.validate_envelope(curr, previous_text=prev).error_codes
        self.assertIn("WIP_PATH_LOST", codes)
        self.assertIn("WIP_PATH_MOVED", codes)
        self.assertIn("WIP_PATH_ADDED", codes)

        # Authorized staging move n1.py -> staged is accepted when scoped & authorized
        auth_ok = (
            "  authorization:\n"
            '    status: "OPERATOR_AUTHORIZED"\n'
            "    required_for_next_action: false\n"
            '    operator_declaration_ref: "op-ref"\n'
            '    authorized_operations: ["git_add"]\n'
            "    gated_operations: []\n"
            '    scope: ["n1.py"]\n'
            "    prohibited: []\n"
        )
        wt_ok = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: ["s1.py", "n1.py"]\n'
            '      unstaged: ["u1.py"]\n'
            "      untracked: []\n"
            "      preexisting_wip_preserved: true\n"
        )
        curr_ok = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            worktree_block=wt_ok,
            auth_block=auth_ok,
        )
        res_ok = ve.validate_envelope(curr_ok, previous_text=prev)
        self.assertTrue(res_ok.valid, res_ok.to_dict())

    def test_serial_gap_reconciliation_aud_078_002(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", serial="BILAT-20261224-010")
        ledger_ok = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "serial_gap_declared"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261225-013"\n'
            '        reason: "Skipped 011-012"\n'
            '        expected_serial: "BILAT-20261225-011"\n'
            '        actual_serial: "BILAT-20261225-013"\n'
        )
        curr_ok = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261225-013",
            in_response_to='"BILAT-20261224-010"',
            ledger_block=ledger_ok,
        )
        self.assertTrue(ve.validate_envelope(curr_ok, previous_text=prev).valid)

        ledger_wrong = ledger_ok.replace("BILAT-20261225-011", "BILAT-20261225-099")
        curr_bad = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261225-013",
            in_response_to='"BILAT-20261224-010"',
            ledger_block=ledger_wrong,
        )
        self.assertIn(
            "INVALID_SERIAL_GAP_DECLARATION",
            ve.validate_envelope(curr_bad, previous_text=prev).error_codes,
        )

    def test_writer_transfer_ledger_reconciliation_aud_078_003(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", current_writer="CHATGPT")
        curr_missing = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            current_writer="GEMINI",
            transfer_requested=True,
            previous_writer_stopped=True,
        )
        self.assertIn(
            "MISSING_WRITER_TRANSFER_EVENT",
            ve.validate_envelope(curr_missing, previous_text=prev).error_codes,
        )

        ledger_ok = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "writer_transferred"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-102"\n'
            '        reason: "Accepted ownership"\n'
            '        from_writer: "CHATGPT"\n'
            '        to_writer: "GEMINI"\n'
            "        previous_writer_stopped: true\n"
        )
        curr_ok = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            current_writer="GEMINI",
            transfer_requested=True,
            previous_writer_stopped=True,
            ledger_block=ledger_ok,
        )
        self.assertTrue(ve.validate_envelope(curr_ok, previous_text=prev).valid)

        ledger_bad = ledger_ok.replace('to_writer: "GEMINI"', 'to_writer: "OTHER"')
        curr_bad = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            current_writer="GEMINI",
            transfer_requested=True,
            previous_writer_stopped=True,
            ledger_block=ledger_bad,
        )
        self.assertIn(
            "WRITER_TRANSFER_MISMATCH",
            ve.validate_envelope(curr_bad, previous_text=prev).error_codes,
        )

    def test_compaction_boundaries_and_status_chain_aud_078_004_005(self) -> None:
        seg_entries = [
            {"entry_id": "LED-001", "seq": 1, "event_type": "finding_opened", "ref_id": "AUD-001"}
        ]
        digest = ve.compute_canonical_segment_digest(seg_entries)
        f_open = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MINOR"\n'
            '      classification: "IMPROVEMENT"\n'
            '      claim: "Open finding"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        # Unrelated event with same ref_id must NOT satisfy OPEN preservation
        ledger_fake = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments:\n"
            '      - segment_id: "SEG-001"\n'
            '        first_entry_id: "LED-999"\n'
            '        last_entry_id: "LED-999"\n'
            "        entry_count: 2\n"
            '        canonical_format: "json-utf8-sortkeys-compact-v1"\n'
            f'        digest_sha256: "{digest}"\n'
            "    entries:\n"
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "ruling_recorded"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Unrelated"\n'
            '        ref_id: "AUD-001"\n'
            '        authority: "TECHNICAL_ADJUDICATION"\n'
            '        decision: "APPROVED"\n'
        )
        res = ve.validate_envelope(
            _make_envelope(findings_block=f_open, ledger_block=ledger_fake),
            canonical_segments_data={"SEG-001": seg_entries},
        )
        codes = res.error_codes
        self.assertIn("OPEN_FINDING_COMPACTED", codes)
        self.assertIn("SEGMENT_BOUNDARY_MISMATCH", codes)
        self.assertIn("NONTERMINAL_ENTRY_COMPACTED", codes)

        # Duplicate entry_id + inconsistent status chain
        ledger_chain = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "finding_opened"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Open"\n'
            '        ref_id: "AUD-001"\n'
            '        severity: "MINOR"\n'
            '        claim: "Open finding"\n'
            '      - entry_id: "LED-001"\n'
            "        seq: 2\n"
            '        event_type: "finding_status_changed"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Bad chain"\n'
            '        ref_id: "AUD-001"\n'
            '        from_status: "DEFERRED"\n'
            '        to_status: "RESOLVED"\n'
        )
        r_chain = ve.validate_envelope(_make_envelope(findings_block=f_open, ledger_block=ledger_chain))
        self.assertIn("DUPLICATE_LEDGER_ENTRY_ID", r_chain.error_codes)
        self.assertIn("INVALID_FINDING_TRANSITION", r_chain.error_codes)
        self.assertIn("FINDING_STATUS_MISMATCH", r_chain.error_codes)

    def test_id_formats_and_ambiguous_markdown_blocks_aud_078_006_007(self) -> None:
        bad_f = (
            "  findings:\n"
            '    - id: "NOT-AUD"\n'
            '      linked_from: "BAD-LINK"\n'
            '      severity: "MINOR"\n'
            '      classification: "IMPROVEMENT"\n'
            '      claim: "x"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        bad_r = (
            "  rulings:\n"
            '    - id: "NOT-DEC"\n'
            '      authority: "TECHNICAL_ADJUDICATION"\n'
            '      subject: "s"\n'
            '      decision: "APPROVED"\n'
            '      rationale: "r"\n'
            "      linked_findings: []\n"
        )
        codes = ve.validate_envelope(_make_envelope(findings_block=bad_f, rulings_block=bad_r)).error_codes
        self.assertIn("INVALID_FINDING_ID", codes)
        self.assertIn("INVALID_FINDING_LINK", codes)
        self.assertIn("INVALID_RULING_ID", codes)

        two_blocks = (
            "```yaml\n"
            + _make_envelope("bilateral_handoff", "GIVER")
            + "```\n\nProse\n\n```yaml\n"
            + _make_envelope("bilateral_return", "TAKER")
            + "```\n"
        )
        self.assertIn("AMBIGUOUS_ENVELOPE_BLOCKS", ve.validate_envelope(two_blocks).error_codes)


class TestAudit082Regressions(unittest.TestCase):
    def test_wip_scope_without_op_and_op_without_scope_aud_082_001(self) -> None:
        wt_prev = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: ["keep_staged.py"]\n'
            '      unstaged: []\n'
            '      untracked: ["n1.py"]\n'
            "      preexisting_wip_preserved: true\n"
        )
        prev = _make_envelope("bilateral_handoff", "GIVER", worktree_block=wt_prev)
        # scope has n1.py, but authorized_operations is empty -> WIP_PATH_MOVED
        auth_scope_only = (
            "  authorization:\n"
            '    status: "OPERATOR_AUTHORIZED"\n'
            "    required_for_next_action: false\n"
            '    operator_declaration_ref: "op-ref"\n'
            '    authorized_operations: ["read_only"]\n'
            "    gated_operations: []\n"
            '    scope: ["n1.py", "new.py"]\n'
            "    prohibited: []\n"
        )
        wt_curr = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: ["n1.py"]\n'
            '      unstaged: ["new.py"]\n'
            "      untracked: []\n"
            "      preexisting_wip_preserved: false\n"
        )
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            worktree_block=wt_curr,
            auth_block=auth_scope_only,
        )
        codes = ve.validate_envelope(curr, previous_text=prev).error_codes
        self.assertIn("WIP_PATH_LOST", codes)
        self.assertIn("WIP_PATH_MOVED", codes)
        self.assertIn("WIP_PATH_ADDED", codes)

    def test_serial_gap_exact_date_and_duplicate_aud_082_002(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", serial="BILAT-20261224-010")
        ledger_bad_date = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "serial_gap_declared"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261225-013"\n'
            '        reason: "Wrong date"\n'
            '        expected_serial: "BILAT-20261224-011"\n'
            '        actual_serial: "BILAT-20261225-013"\n'
        )
        curr_bad_date = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261225-013",
            in_response_to='"BILAT-20261224-010"',
            ledger_block=ledger_bad_date,
        )
        self.assertIn(
            "INVALID_SERIAL_GAP_DECLARATION",
            ve.validate_envelope(curr_bad_date, previous_text=prev).error_codes,
        )

        ledger_dup = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "serial_gap_declared"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261225-013"\n'
            '        reason: "Valid"\n'
            '        expected_serial: "BILAT-20261225-011"\n'
            '        actual_serial: "BILAT-20261225-013"\n'
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "serial_gap_declared"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261225-013"\n'
            '        reason: "Extra stale"\n'
            '        expected_serial: "BILAT-20261225-099"\n'
            '        actual_serial: "BILAT-20261225-013"\n'
        )
        curr_dup = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261225-013",
            in_response_to='"BILAT-20261224-010"',
            ledger_block=ledger_dup,
        )
        self.assertIn(
            "INVALID_SERIAL_GAP_DECLARATION",
            ve.validate_envelope(curr_dup, previous_text=prev).error_codes,
        )

    def test_writer_transfer_stale_serial_and_actor_aud_082_003(self) -> None:
        prev = _make_envelope("bilateral_handoff", "GIVER", current_writer="CHATGPT")
        ledger_stale = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "writer_transferred"\n'
            '        actor: "INTRUDER"\n'
            '        serial: "BILAT-20261224-099"\n'
            '        reason: "Stale"\n'
            '        from_writer: "CHATGPT"\n'
            '        to_writer: "GEMINI"\n'
            "        previous_writer_stopped: true\n"
        )
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            current_writer="GEMINI",
            transfer_requested=True,
            previous_writer_stopped=True,
            ledger_block=ledger_stale,
        )
        self.assertIn("WRITER_TRANSFER_MISMATCH", ve.validate_envelope(curr, previous_text=prev).error_codes)

    def test_open_finding_requires_finding_opened_and_exact_count_aud_082_004_005(self) -> None:
        f_open = (
            "  findings:\n"
            '    - id: "AUD-002"\n'
            '      linked_from: "AUD-001"\n'
            '      severity: "MINOR"\n'
            '      classification: "IMPROVEMENT"\n'
            '      claim: "Linked open"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        digest = ve.compute_canonical_segment_digest([{"entry_id": "LED-001", "seq": 1}])
        ledger = (
            "  ledger:\n"
            "    entries_count: 5\n"
            "    compacted_segments:\n"
            '      - segment_id: "SEG-001"\n'
            '        first_entry_id: "LED-001"\n'
            '        last_entry_id: "LED-001"\n'
            "        entry_count: 1\n"
            '        canonical_format: "json-utf8-sortkeys-compact-v1"\n'
            f'        digest_sha256: "{digest}"\n'
            "    entries:\n"
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "finding_linked"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Only link, missing opened"\n'
            '        ref_id: "AUD-002"\n'
            '        linked_from: "BAD"\n'
            '      - entry_id: "LED-003"\n'
            "        seq: 3\n"
            '        event_type: "ruling_recorded"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Bad DEC ref"\n'
            '        ref_id: "NOT-DEC"\n'
            '        authority: "TECHNICAL_ADJUDICATION"\n'
            '        decision: "APPROVED"\n'
        )
        res = ve.validate_envelope(_make_envelope(findings_block=f_open, ledger_block=ledger))
        self.assertIn("OPEN_FINDING_COMPACTED", res.error_codes)
        self.assertIn("INVALID_LEDGER_REF", res.error_codes)
        self.assertIn("INVALID_LEDGER", res.error_codes)
        self.assertIn("COMPACTION_UNVERIFIED", [d.code for d in res.diagnostics])

    def test_un_fenced_trailing_envelope_rejected_aud_082_006(self) -> None:
        md = (
            "Intro prose\n\n```yaml\n"
            + _make_envelope("bilateral_handoff", "GIVER")
            + "```\n\n"
            + _make_envelope("bilateral_return", "TAKER")
        )
        self.assertIn("AMBIGUOUS_ENVELOPE_BLOCKS", ve.validate_envelope(md).error_codes)


class TestAudit084Regressions(unittest.TestCase):
    def test_edit_does_not_authorize_staging_aud_084_001(self) -> None:
        wt_prev = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: []\n'
            '      unstaged: ["a.py"]\n'
            "      untracked: []\n"
            "      preexisting_wip_preserved: true\n"
        )
        wt_curr = (
            "    worktree_state:\n"
            '      status: "DIRTY"\n'
            '      staged: ["a.py"]\n'
            "      unstaged: []\n"
            "      untracked: []\n"
            "      preexisting_wip_preserved: true\n"
        )
        auth_edit_only = (
            "  authorization:\n"
            '    status: "OPERATOR_AUTHORIZED"\n'
            "    required_for_next_action: false\n"
            '    operator_declaration_ref: "op-ref"\n'
            '    authorized_operations: ["edit_files", "edit_allowed_paths"]\n'
            "    gated_operations: []\n"
            '    scope: ["a.py"]\n'
            "    prohibited: []\n"
        )
        prev = _make_envelope("bilateral_handoff", "GIVER", worktree_block=wt_prev)
        curr = _make_envelope(
            "bilateral_return",
            "TAKER",
            serial="BILAT-20261224-102",
            in_response_to='"BILAT-20261224-101"',
            worktree_block=wt_curr,
            auth_block=auth_edit_only,
        )
        self.assertIn("WIP_PATH_MOVED", ve.validate_envelope(curr, previous_text=prev).error_codes)

    def test_open_finding_requires_opened_without_segments_aud_084_002(self) -> None:
        f_open = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MINOR"\n'
            '      classification: "IMPROVEMENT"\n'
            '      claim: "Open"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        res = ve.validate_envelope(_make_envelope(findings_block=f_open))
        self.assertIn("OPEN_FINDING_COMPACTED", res.error_codes)

    def test_dangling_historical_refs_and_exact_count_aud_084_003_004(self) -> None:
        ledger = (
            "  ledger:\n"
            "    entries_count: 3\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "finding_linked"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Dangling"\n'
            '        ref_id: "AUD-002"\n'
            '        linked_from: "AUD-001"\n'
            '      - entry_id: "LED-003"\n'
            "        seq: 3\n"
            '        event_type: "ruling_recorded"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Dangling ruling"\n'
            '        ref_id: "DEC-099"\n'
            '        authority: "TECHNICAL_ADJUDICATION"\n'
            '        decision: "APPROVED"\n'
        )
        res = ve.validate_envelope(_make_envelope(ledger_block=ledger))
        self.assertIn("DANGLING_LEDGER_REF", res.error_codes)
        # max(seq)=3 must NOT override entries_count != len(entries)+compacted_total (2)
        self.assertIn("INVALID_LEDGER", res.error_codes)


class TestAudit086Regressions(unittest.TestCase):
    def test_reclassification_severity_chain_aud_086_001(self) -> None:
        f_mat = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MATERIAL"\n'
            '      classification: "CONFIRMED_DEFECT"\n'
            '      claim: "Severity tracked"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Medium"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        ledger_ok = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "finding_opened"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Open"\n'
            '        ref_id: "AUD-001"\n'
            '        severity: "MINOR"\n'
            '        claim: "Severity tracked"\n'
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "finding_reclassified"\n'
            '        actor: "CHATGPT"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Escalated"\n'
            '        ref_id: "AUD-001"\n'
            '        from_severity: "MINOR"\n'
            '        to_severity: "MATERIAL"\n'
        )
        r_ok = ve.validate_envelope(_make_envelope(findings_block=f_mat, ledger_block=ledger_ok))
        self.assertTrue(r_ok.valid)

        ledger_bad_from = ledger_ok.replace('from_severity: "MINOR"', 'from_severity: "NIT"')
        r_bad_from = ve.validate_envelope(_make_envelope(findings_block=f_mat, ledger_block=ledger_bad_from))
        self.assertIn("INVALID_FINDING_RECLASSIFICATION", r_bad_from.error_codes)

        f_wrong = f_mat.replace('severity: "MATERIAL"', 'severity: "BLOCKER"')
        r_mismatch = ve.validate_envelope(_make_envelope(findings_block=f_wrong, ledger_block=ledger_ok))
        self.assertIn("FINDING_SEVERITY_MISMATCH", r_mismatch.error_codes)

    def test_active_lifecycle_establishes_historical_finding_aud_086_002(self) -> None:
        f_new = (
            "  findings:\n"
            '    - id: "AUD-002"\n'
            '      linked_from: "AUD-001"\n'
            '      severity: "MINOR"\n'
            '      classification: "IMPROVEMENT"\n'
            '      claim: "Linked"\n'
            '      evidence: "a.py:2"\n'
            '      impact: "Low"\n'
            '      status: "OPEN"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        ledger = (
            "  ledger:\n"
            "    entries_count: 3\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "finding_status_changed"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Historical AUD-001 status"\n'
            '        ref_id: "AUD-001"\n'
            '        from_status: "OPEN"\n'
            '        to_status: "RESOLVED"\n'
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "finding_opened"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Open AUD-002"\n'
            '        ref_id: "AUD-002"\n'
            '        severity: "MINOR"\n'
            '        claim: "Linked"\n'
            '      - entry_id: "LED-003"\n'
            "        seq: 3\n"
            '        event_type: "finding_linked"\n'
            '        actor: "GEMINI"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Link to AUD-001"\n'
            '        ref_id: "AUD-002"\n'
            '        linked_from: "AUD-001"\n'
        )
        res = ve.validate_envelope(_make_envelope(findings_block=f_new, ledger_block=ledger))
        self.assertTrue(res.valid, res.to_dict())


class TestAudit088Regressions(unittest.TestCase):
    def test_reclassification_without_prior_severity_aud_088_002(self) -> None:
        f_mat = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MATERIAL"\n'
            '      classification: "CONFIRMED_DEFECT"\n'
            '      claim: "Severity tracked"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Medium"\n'
            '      status: "RESOLVED"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        ledger_no_open = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "finding_reclassified"\n'
            '        actor: "CHATGPT"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Missing opening"\n'
            '        ref_id: "AUD-001"\n'
            '        from_severity: "MINOR"\n'
            '        to_severity: "MATERIAL"\n'
        )
        res = ve.validate_envelope(_make_envelope(findings_block=f_mat, ledger_block=ledger_no_open))
        self.assertIn("MISSING_PRIOR_SEVERITY", res.error_codes)

        # With verified compacted prefix carrying finding_opened -> passes
        seg_entries = [
            {
                "entry_id": "LED-001",
                "seq": 1,
                "event_type": "finding_opened",
                "ref_id": "AUD-001",
                "severity": "MINOR",
            }
        ]
        digest = ve.compute_canonical_segment_digest(seg_entries)
        ledger_compacted = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments:\n"
            '      - segment_id: "SEG-001"\n'
            '        first_entry_id: "LED-001"\n'
            '        last_entry_id: "LED-001"\n'
            "        entry_count: 1\n"
            '        canonical_format: "json-utf8-sortkeys-compact-v1"\n'
            f'        digest_sha256: "{digest}"\n'
            "    entries:\n"
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "finding_reclassified"\n'
            '        actor: "CHATGPT"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Escalated"\n'
            '        ref_id: "AUD-001"\n'
            '        from_severity: "MINOR"\n'
            '        to_severity: "MATERIAL"\n'
        )
        r_ver = ve.validate_envelope(
            _make_envelope(findings_block=f_mat, ledger_block=ledger_compacted),
            canonical_segments_data={"SEG-001": seg_entries},
        )
        self.assertTrue(r_ver.valid, r_ver.to_dict())

        # Without canonical input -> explicit SEVERITY_HISTORY_UNVERIFIED INFO
        r_unv = ve.validate_envelope(_make_envelope(findings_block=f_mat, ledger_block=ledger_compacted))
        self.assertIn("SEVERITY_HISTORY_UNVERIFIED", [d.code for d in r_unv.diagnostics])

    def test_active_ruling_recorded_identity_aud_088_001(self) -> None:
        r_block = (
            "  rulings:\n"
            '    - id: "DEC-001"\n'
            '      authority: "TECHNICAL_ADJUDICATION"\n'
            '      subject: "Topic"\n'
            '      decision: "APPROVED"\n'
            '      rationale: "Basis"\n'
            "      linked_findings: []\n"
        )
        ledger = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "ruling_recorded"\n'
            '        actor: "CHATGPT"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Initial"\n'
            '        ref_id: "DEC-001"\n'
            '        authority: "TECHNICAL_ADJUDICATION"\n'
            '        decision: "APPROVED"\n'
            '      - entry_id: "LED-002"\n'
            "        seq: 2\n"
            '        event_type: "ruling_recorded"\n'
            '        actor: "CHATGPT"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Follow-up"\n'
            '        ref_id: "DEC-001"\n'
            '        authority: "TECHNICAL_ADJUDICATION"\n'
            '        decision: "APPROVED"\n'
        )
        r_ok = ve.validate_envelope(_make_envelope(rulings_block=r_block, ledger_block=ledger))
        self.assertTrue(r_ok.valid)


class TestAudit090Regressions(unittest.TestCase):
    def test_first_valid_ruling_recorded_establishes_identity_aud_090_001(self) -> None:
        ledger = (
            "  ledger:\n"
            "    entries_count: 1\n"
            "    compacted_segments: []\n"
            "    entries:\n"
            '      - entry_id: "LED-001"\n'
            "        seq: 1\n"
            '        event_type: "ruling_recorded"\n'
            '        actor: "CHATGPT"\n'
            '        serial: "BILAT-20261224-101"\n'
            '        reason: "Historical ruling recorded"\n'
            '        ref_id: "DEC-007"\n'
            '        authority: "TECHNICAL_ADJUDICATION"\n'
            '        decision: "APPROVED"\n'
        )
        res = ve.validate_envelope(_make_envelope(ledger_block=ledger))
        self.assertTrue(res.valid, res.to_dict())

        bad_auth = ledger.replace("TECHNICAL_ADJUDICATION", "INVALID_AUTH")
        r_bad = ve.validate_envelope(_make_envelope(ledger_block=bad_auth))
        self.assertFalse(r_bad.valid)
        self.assertIn("INVALID_LEDGER", r_bad.error_codes)

    def test_compacted_severity_chain_validated_aud_090_002(self) -> None:
        f_mat = (
            "  findings:\n"
            '    - id: "AUD-001"\n'
            "      linked_from: null\n"
            '      severity: "MATERIAL"\n'
            '      classification: "CONFIRMED_DEFECT"\n'
            '      claim: "Severity tracked"\n'
            '      evidence: "a.py:1"\n'
            '      impact: "Medium"\n'
            '      status: "RESOLVED"\n'
            '      authored_by: "GEMINI"\n'
            "      implemented_by: null\n"
            "      verified_by: null\n"
        )
        seg1_ok = [
            {
                "entry_id": "LED-001",
                "seq": 1,
                "event_type": "finding_opened",
                "ref_id": "AUD-001",
                "severity": "MINOR",
            },
            {
                "entry_id": "LED-002",
                "seq": 2,
                "event_type": "finding_reclassified",
                "ref_id": "AUD-001",
                "from_severity": "MINOR",
                "to_severity": "MATERIAL",
            },
        ]
        d_ok = ve.compute_canonical_segment_digest(seg1_ok)
        ledger_ok = (
            "  ledger:\n"
            "    entries_count: 2\n"
            "    compacted_segments:\n"
            '      - segment_id: "SEG-001"\n'
            '        first_entry_id: "LED-001"\n'
            '        last_entry_id: "LED-002"\n'
            "        entry_count: 2\n"
            '        canonical_format: "json-utf8-sortkeys-compact-v1"\n'
            f'        digest_sha256: "{d_ok}"\n'
            "    entries: []\n"
        )
        r_ok = ve.validate_envelope(
            _make_envelope(findings_block=f_mat, ledger_block=ledger_ok),
            canonical_segments_data={"SEG-001": seg1_ok},
        )
        self.assertTrue(r_ok.valid, r_ok.to_dict())

        # Contradictory from_severity inside compacted segment must fail even with valid digest
        seg1_bad = [
            seg1_ok[0],
            {
                "entry_id": "LED-002",
                "seq": 2,
                "event_type": "finding_reclassified",
                "ref_id": "AUD-001",
                "from_severity": "BLOCKER",
                "to_severity": "MATERIAL",
            },
        ]
        d_bad = ve.compute_canonical_segment_digest(seg1_bad)
        ledger_bad = ledger_ok.replace(d_ok, d_bad)
        r_bad = ve.validate_envelope(
            _make_envelope(findings_block=f_mat, ledger_block=ledger_bad),
            canonical_segments_data={"SEG-001": seg1_bad},
        )
        self.assertIn("INVALID_FINDING_RECLASSIFICATION", r_bad.error_codes)


if __name__ == "__main__":
    unittest.main()
