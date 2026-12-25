#!/usr/bin/env python3
"""Standard-library validator for BILATERAL AUTO 4.0.1 envelopes.

Schema authority (SSOT): docs/skills/bilateral-auto/references/output-contract.md

Validation levels (aligned with output-contract.md §8):
- Level 1 — Structural: YAML subset syntax, envelope root, `end` terminator,
  required fields per role/profile, field types, UNKNOWN SHA constraints, and
  duplicate-key detection.
- Level 2 — Pairwise: matching stream_id, in_response_to continuity, monotonic
  serial NNN within stream_id, allowed role transitions, explicit writer
  transfer, WIP deltas across staged/unstaged/untracked, head_change_reason
  when HEAD changes, and strict finding identity (claim OR severity mismatch).
- Level 3 — Historical Chain / Ledger: immutable IDs, valid finding status
  transitions, CRITICAL BLOCKER/MATERIAL implemented_by != verified_by,
  compaction boundaries preserving OPEN findings, and canonical SHA-256 digest
  verification when canonical segment input is provided (otherwise
  DIGEST_UNVERIFIED).
- Level 4 — External Factual Verification: OUT OF SCOPE for this validator.

Constrained YAML subset (fails closed on unsupported syntax):
- Supports space-indented mappings and lists, flow lists, empty flow maps ({}),
  quoted strings, booleans, null/~, integers, plain scalars (including internal
  apostrophes), inline/line # comments, and | / > block scalars.
- Rejects tabs in indentation, YAML anchors/aliases (& / *), tags (!!),
  document markers (--- / ...) inside the envelope, non-empty flow maps,
  unclosed quotes/brackets, inconsistent indentation, and duplicate keys.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ENVELOPE_ROOT_TO_ROLE: dict[str, str] = {
    "bilateral_handoff": "GIVER",
    "bilateral_return": "TAKER",
    "bilateral_audit": "REEVALUATOR",
    "bilateral_adjudication": "CONSOLIDATOR",
}
VALID_PROFILES = frozenset({"LIGHT", "STANDARD", "CRITICAL"})
VALID_MODES = frozenset({"AUTO", "EXPLICIT"})
VALID_END_STATUSES = frozenset(
    {"IN_PROGRESS", "AWAITING_OPERATOR", "RECOVERY_REQUIRED", "CLOSED"}
)
VALID_WORKTREE_STATUSES = frozenset({"CLEAN", "DIRTY", "NOT_CHECKED"})
VALID_AUTH_STATUSES = frozenset(
    {"OPERATOR_AUTHORIZED", "NOT_AUTHORIZED", "NOT_REQUIRED"}
)
VALID_SEVERITIES = frozenset({"BLOCKER", "MATERIAL", "MINOR", "NIT"})
VALID_CLASSIFICATIONS = frozenset(
    {
        "CONFIRMED_DEFECT",
        "MATERIAL_RISK",
        "MISSING_EVIDENCE",
        "IMPROVEMENT",
        "STYLE",
    }
)
VALID_FINDING_STATUSES = frozenset(
    {"OPEN", "RESOLVED", "ACCEPTED_RESIDUAL", "DEFERRED", "REJECTED"}
)
VALID_RULING_AUTHORITIES = frozenset(
    {
        "OPERATOR_AUTHORIZED",
        "TECHNICAL_ADJUDICATION",
        "PROPOSAL",
        "RECOMMENDATION",
    }
)
VALID_RULING_DECISIONS = frozenset(
    {
        "APPROVED",
        "CONDITIONALLY_APPROVED",
        "REJECTED",
        "DEFERRED",
        "NEEDS_OPERATOR",
    }
)
VALID_BLIND_STAGES = frozenset({"INITIAL_BLIND", "POST_DISCLOSURE", "NOT_APPLICABLE"})
ALLOWED_ROLE_TRANSITIONS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GIVER", "TAKER"),
        ("TAKER", "REEVALUATOR"),
        ("REEVALUATOR", "CONSOLIDATOR"),
        ("CONSOLIDATOR", "GIVER"),
    }
)
LEDGER_EVENT_REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "finding_opened": ("ref_id", "severity", "claim"),
    "finding_status_changed": ("ref_id", "from_status", "to_status"),
    "finding_reclassified": ("ref_id", "from_severity", "to_severity"),
    "finding_linked": ("ref_id", "linked_from"),
    "ruling_recorded": ("ref_id", "authority", "decision"),
    "writer_transferred": ("from_writer", "to_writer", "previous_writer_stopped"),
    "head_updated": ("from_head_sha", "to_head_sha"),
    "serial_gap_declared": ("expected_serial", "actual_serial"),
}

STREAM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
SERIAL_RE = re.compile(r"^BILAT-(\d{8})-(\d{3,})$")
FINDING_ID_RE = re.compile(r"^AUD-\d{3,}$")
RULING_ID_RE = re.compile(r"^DEC-\d{3,}$")
FINDING_LIFECYCLE_EVENTS = frozenset(
    {
        "finding_opened",
        "finding_status_changed",
        "finding_reclassified",
        "finding_linked",
    }
)
LEGACY_DOC_SNIPPET_MARKER = "read-only historical record"
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:(.*)$")
CANONICAL_FORMAT = "json-utf8-sortkeys-compact-v1"
LEGACY_PROTOCOLS = frozenset({"BILATERAL 2.5.0", "BILATERAL 2.5.1"})


@dataclass(frozen=True)
class Diagnostic:
    code: str
    level: int
    severity: str
    message: str
    location: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "level": self.level,
            "severity": self.severity,
            "message": self.message,
            "location": self.location,
        }


@dataclass
class ValidationResult:
    valid: bool
    protocol: str | None = None
    envelope_root: str | None = None
    legacy_read_only: bool = False
    cycle_closed: bool = False
    diagnostics: list[Diagnostic] = field(default_factory=list)
    skipped_checks: list[str] = field(default_factory=list)
    epistemic_limits: dict[str, Any] = field(
        default_factory=lambda: {
            "level_4_external_verification": "NOT_PERFORMED",
            "operator_identity_authenticated": False,
            "cognitive_blindness_proven": False,
        }
    )

    def add(
        self,
        code: str,
        level: int,
        message: str,
        *,
        severity: str = "ERROR",
        location: str | None = None,
    ) -> None:
        self.diagnostics.append(
            Diagnostic(
                code=code,
                level=level,
                severity=severity,
                message=message,
                location=location,
            )
        )
        if severity == "ERROR":
            self.valid = False

    @property
    def error_codes(self) -> list[str]:
        return [d.code for d in self.diagnostics if d.severity == "ERROR"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "protocol": self.protocol,
            "envelope_root": self.envelope_root,
            "legacy_read_only": self.legacy_read_only,
            "cycle_closed": self.cycle_closed,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "skipped_checks": list(self.skipped_checks),
            "epistemic_limits": dict(self.epistemic_limits),
        }


class OrderedMapping:
    """Mapping preserving raw source key order and recording duplicates."""

    def __init__(self) -> None:
        self.items_list: list[tuple[str, Any, int]] = []
        self.duplicates: list[tuple[str, int]] = []
        self._data: dict[str, Any] = {}

    def set(self, key: str, value: Any, line_no: int) -> None:
        if key in self._data:
            self.duplicates.append((key, line_no))
        self.items_list.append((key, value, line_no))
        self._data[key] = value

    def keys_in_order(self) -> list[str]:
        return [k for k, _, _ in self.items_list]

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def __contains__(self, key: object) -> bool:
        return key in self._data

    def __getitem__(self, key: str) -> Any:
        return self._data[key]


class ParseFailure(Exception):
    def __init__(self, code: str, message: str, line_no: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.line_no = line_no


def _is_quote_open_boundary(line: str, idx: int) -> bool:
    """Return True if a quote at `idx` can start a quoted scalar token."""
    if idx == 0:
        return True
    return line[idx - 1] in " \t:,[{"


def _strip_comment(line: str) -> str:
    """Strip YAML comments (` #`) outside properly opened quoted scalars."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            if in_single or _is_quote_open_boundary(line, idx):
                in_single = not in_single
        elif ch == '"' and not in_single:
            if in_double or _is_quote_open_boundary(line, idx):
                in_double = not in_double
        elif ch == "#" and not in_single and not in_double and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx].rstrip()
    return line.rstrip()


def _parse_flow_list(raw: str, line_no: int) -> list[Any]:
    if not raw.endswith("]"):
        raise ParseFailure("TRUNCATED", "Unclosed flow list bracket.", line_no)
    inner = raw[1:-1].strip()
    if not inner:
        return []
    parts: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for idx, ch in enumerate(inner):
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double and (in_single or _is_quote_open_boundary(inner, idx)):
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single and (in_double or _is_quote_open_boundary(inner, idx)):
            in_double = not in_double
            buf.append(ch)
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
                buf.append(ch)
            elif ch in "]}":
                depth -= 1
                buf.append(ch)
            elif ch == "," and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
    if in_single or in_double or depth != 0:
        raise ParseFailure("MALFORMED_YAML", "Malformed flow list syntax.", line_no)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return [_parse_scalar(p, line_no) for p in parts]


def _parse_scalar(raw: str, line_no: int) -> Any:
    val = raw.strip()
    if val == "":
        return None
    if val[0] in "&*!" or val.startswith("!!"):
        raise ParseFailure("UNSUPPORTED_YAML_SYNTAX", f"Unsupported YAML token: {val}", line_no)
    if val.startswith("["):
        return _parse_flow_list(val, line_no)
    if val == "{}":
        return OrderedMapping()
    if val.startswith("{"):
        raise ParseFailure(
            "UNSUPPORTED_YAML_SYNTAX",
            "Non-empty flow mappings are not supported.",
            line_no,
        )
    if val.startswith('"'):
        if len(val) < 2 or not val.endswith('"'):
            raise ParseFailure("TRUNCATED", "Unterminated double-quoted string.", line_no)
        try:
            return json.loads(val)
        except json.JSONDecodeError as exc:
            raise ParseFailure("MALFORMED_YAML", f"Invalid double-quoted string: {exc}", line_no) from exc
    if val.startswith("'"):
        if len(val) < 2 or not val.endswith("'"):
            raise ParseFailure("TRUNCATED", "Unterminated single-quoted string.", line_no)
        return val[1:-1].replace("''", "'")
    lower = val.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower in {"null", "~"}:
        return None
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    return val


def _extract_yaml_block(text: str) -> str:
    if "```yaml" not in text:
        return text
    lines = text.splitlines()
    blocks: list[str] = []
    outside_lines: list[str] = []
    start: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if start is None and stripped == "```yaml":
            start = idx + 1
        elif start is not None and stripped == "```":
            blocks.append("\n".join(lines[start:idx]))
            start = None
        elif start is None:
            outside_lines.append(line)
    if start is not None:
        raise ParseFailure("TRUNCATED", "Unclosed ```yaml fenced code block.")
    if not blocks:
        return text
    for ln in outside_lines:
        if any(re.match(rf"^{root}\s*:", ln) for root in ENVELOPE_ROOT_TO_ROLE):
            raise ParseFailure(
                "AMBIGUOUS_ENVELOPE_BLOCKS",
                "Found un-fenced envelope root outside the fenced YAML block.",
            )
    if len(blocks) == 1:
        return blocks[0]
    candidate_blocks: list[str] = []
    for block in blocks:
        is_envelope_like = any(
            re.match(rf"^{root}\s*:", ln)
            for ln in block.splitlines()
            for root in ENVELOPE_ROOT_TO_ROLE
        )
        if not is_envelope_like:
            continue
        is_legacy_doc = (
            LEGACY_DOC_SNIPPET_MARKER in block.lower()
            and ('protocol: "BILATERAL 2.5.1"' in block or 'protocol: "BILATERAL 2.5.0"' in block)
        )
        if not is_legacy_doc:
            candidate_blocks.append(block)
    if len(candidate_blocks) > 1:
        raise ParseFailure(
            "AMBIGUOUS_ENVELOPE_BLOCKS",
            f"Found {len(candidate_blocks)} fenced YAML envelope blocks; exactly one is allowed.",
        )
    return candidate_blocks[0] if candidate_blocks else blocks[0]


def parse_yaml_subset(raw_text: str) -> OrderedMapping:
    yaml_text = _extract_yaml_block(raw_text)
    raw_lines = yaml_text.splitlines()
    tokens: list[tuple[int, int, str]] = []
    for line_no, raw_line in enumerate(raw_lines, 1):
        leading = raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]
        if "\t" in leading:
            raise ParseFailure("MALFORMED_YAML", "Tabs are forbidden in YAML indentation.", line_no)
        stripped = _strip_comment(raw_line)
        if not stripped.strip():
            continue
        if stripped.strip() in {"---", "..."}:
            raise ParseFailure(
                "UNSUPPORTED_YAML_SYNTAX",
                f"Document marker '{stripped.strip()}' is not supported inside envelope.",
                line_no,
            )
        indent = len(stripped) - len(stripped.lstrip(" "))
        tokens.append((line_no, indent, stripped.lstrip(" ")))

    if not tokens:
        raise ParseFailure("TRUNCATED", "Empty envelope input.")

    pos = 0

    def parse_block_scalar(key_indent: int, start_line: int) -> str:
        nonlocal pos
        collected: list[str] = []
        while pos < len(tokens) and tokens[pos][1] > key_indent:
            collected.append(tokens[pos][2])
            pos += 1
        if not collected:
            raise ParseFailure("TRUNCATED", "Missing block scalar content.", start_line)
        return "\n".join(collected)

    def parse_node(expected_indent: int) -> Any:
        nonlocal pos
        if pos >= len(tokens):
            raise ParseFailure("TRUNCATED", "Unexpected end of input.")
        line_no, indent, content = tokens[pos]
        if indent != expected_indent:
            msg = f"Unexpected indentation {indent} (expected {expected_indent})."
            raise ParseFailure("MALFORMED_YAML", msg, line_no)
        if content == "-" or content.startswith("- "):
            return parse_list(expected_indent)
        return parse_mapping(expected_indent)

    def parse_list(expected_indent: int) -> list[Any]:
        nonlocal pos
        items: list[Any] = []
        while pos < len(tokens):
            line_no, indent, content = tokens[pos]
            if indent < expected_indent:
                break
            if indent > expected_indent:
                raise ParseFailure("MALFORMED_YAML", "Unexpected list indentation.", line_no)
            if not (content == "-" or content.startswith("- ")):
                break
            rest = content[1:].strip() if content.startswith("- ") else ""
            pos += 1
            if rest == "":
                if pos >= len(tokens) or tokens[pos][1] <= expected_indent:
                    raise ParseFailure("TRUNCATED", "Dangling list marker '-' at end of input.", line_no)
                items.append(parse_node(tokens[pos][1]))
                continue
            m = KEY_RE.match(rest)
            if m and not rest.startswith(('"', "'")):
                item_map = OrderedMapping()
                key, val_raw = m.group(1), m.group(2).strip()
                item_indent = expected_indent + 2
                if val_raw == "":
                    if pos >= len(tokens) or tokens[pos][1] <= item_indent:
                        raise ParseFailure("TRUNCATED", f"Dangling key '{key}:' inside list item.", line_no)
                    item_map.set(key, parse_node(tokens[pos][1]), line_no)
                elif val_raw in {"|", ">", "|-", ">-"}:
                    item_map.set(key, parse_block_scalar(item_indent, line_no), line_no)
                else:
                    item_map.set(key, _parse_scalar(val_raw, line_no), line_no)
                while pos < len(tokens) and tokens[pos][1] > expected_indent:
                    next_line, next_indent, next_content = tokens[pos]
                    if next_indent != item_indent:
                        msg = "Inconsistent indentation inside list mapping."
                        raise ParseFailure("MALFORMED_YAML", msg, next_line)
                    nm = KEY_RE.match(next_content)
                    if not nm:
                        msg = f"Expected mapping entry, got: {next_content}"
                        raise ParseFailure("MALFORMED_YAML", msg, next_line)
                    nkey, nval_raw = nm.group(1), nm.group(2).strip()
                    pos += 1
                    if nval_raw == "":
                        if pos >= len(tokens) or tokens[pos][1] <= item_indent:
                            msg = f"Dangling key '{nkey}:' at end of input."
                            raise ParseFailure("TRUNCATED", msg, next_line)
                        item_map.set(nkey, parse_node(tokens[pos][1]), next_line)
                    elif nval_raw in {"|", ">", "|-", ">-"}:
                        item_map.set(nkey, parse_block_scalar(item_indent, next_line), next_line)
                    else:
                        item_map.set(nkey, _parse_scalar(nval_raw, next_line), next_line)
                items.append(item_map)
            else:
                items.append(_parse_scalar(rest, line_no))
        return items

    def parse_mapping(expected_indent: int) -> OrderedMapping:
        nonlocal pos
        mapping = OrderedMapping()
        while pos < len(tokens):
            line_no, indent, content = tokens[pos]
            if indent < expected_indent:
                break
            if indent > expected_indent:
                raise ParseFailure("MALFORMED_YAML", "Unexpected mapping indentation.", line_no)
            if content == "-" or content.startswith("- "):
                break
            m = KEY_RE.match(content)
            if not m:
                raise ParseFailure("MALFORMED_YAML", f"Expected 'key: value', got: {content}", line_no)
            key, val_raw = m.group(1), m.group(2).strip()
            pos += 1
            if val_raw == "":
                if pos >= len(tokens) or tokens[pos][1] <= expected_indent:
                    msg = f"Dangling key '{key}:' without value or nested block."
                    raise ParseFailure("TRUNCATED", msg, line_no)
                mapping.set(key, parse_node(tokens[pos][1]), line_no)
            elif val_raw in {"|", ">", "|-", ">-"}:
                mapping.set(key, parse_block_scalar(expected_indent, line_no), line_no)
            else:
                mapping.set(key, _parse_scalar(val_raw, line_no), line_no)
        return mapping

    root = parse_node(tokens[0][1])
    if not isinstance(root, OrderedMapping):
        raise ParseFailure("MALFORMED_YAML", "Outer YAML document must be a mapping.", tokens[0][0])
    if pos < len(tokens):
        raise ParseFailure(
            "MALFORMED_YAML",
            "Unexpected trailing content after YAML document.",
            tokens[pos][0],
        )
    return root


def _has_nested_end(obj: Any) -> bool:
    if isinstance(obj, OrderedMapping):
        for k, v, _ in obj.items_list:
            if k == "end" or _has_nested_end(v):
                return True
    elif isinstance(obj, list):
        return any(_has_nested_end(item) for item in obj)
    return False


def _collect_duplicates(obj: Any, path: str, result: ValidationResult) -> None:
    if isinstance(obj, OrderedMapping):
        for dup_key, line_no in obj.duplicates:
            if path == "" and dup_key in ENVELOPE_ROOT_TO_ROLE:
                result.add(
                    "DUPLICATE_ENVELOPE_ROOT",
                    1,
                    f"Duplicate envelope root key '{dup_key}'.",
                    location=f"L{line_no}",
                )
            elif dup_key == "end" and path in ENVELOPE_ROOT_TO_ROLE:
                result.add(
                    "DUPLICATE_END_KEY",
                    1,
                    "Duplicate 'end' key inside envelope root mapping.",
                    location=f"L{line_no}",
                )
            else:
                result.add(
                    "DUPLICATE_KEY",
                    1,
                    f"Duplicate key '{dup_key}' under '{path or '<root>'}'.",
                    location=f"L{line_no}",
                )
        for k, v, _ in obj.items_list:
            child_path = f"{path}.{k}" if path else k
            _collect_duplicates(v, child_path, result)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _collect_duplicates(item, f"{path}[{idx}]", result)


def compute_canonical_segment_digest(entries: list[dict[str, Any]]) -> str:
    payload = json.dumps(
        entries, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _parse_serial(serial: Any) -> tuple[str, int] | None:
    if not isinstance(serial, str):
        return None
    m = SERIAL_RE.fullmatch(serial)
    return (m.group(1), int(m.group(2))) if m else None


def _validate_worktree_state(ws: Any, result: ValidationResult, location: str) -> None:
    if not isinstance(ws, OrderedMapping):
        result.add("INVALID_WORKTREE_STATE", 1, f"{location} must be a typed mapping.", location=location)
        return
    status = ws.get("status")
    if status not in VALID_WORKTREE_STATUSES:
        msg = f"{location}.status '{status}' not in {sorted(VALID_WORKTREE_STATUSES)}."
        result.add("INVALID_WORKTREE_STATE", 1, msg, location=location)
    for key in ("staged", "unstaged", "untracked"):
        if key not in ws or not isinstance(ws.get(key), list):
            result.add("INVALID_WORKTREE_STATE", 1, f"{location}.{key} must be a list.", location=location)
    preserved = ws.get("preexisting_wip_preserved")
    if preserved not in (True, False, "NOT_APPLICABLE"):
        msg = f"{location}.preexisting_wip_preserved must be bool or 'NOT_APPLICABLE'."
        result.add("INVALID_WORKTREE_STATE", 1, msg, location=location)


def _validate_authorization(auth: Any, result: ValidationResult) -> None:
    if not isinstance(auth, OrderedMapping):
        result.add("INVALID_AUTHORIZATION", 1, "authorization must be a mapping.", location="authorization")
        return
    status = auth.get("status")
    if status not in VALID_AUTH_STATUSES:
        result.add(
            "INVALID_AUTHORIZATION",
            1,
            f"authorization.status '{status}' is invalid.",
            location="authorization.status",
        )
    if not isinstance(auth.get("required_for_next_action"), bool):
        result.add(
            "INVALID_AUTHORIZATION",
            1,
            "authorization.required_for_next_action must be boolean.",
            location="authorization.required_for_next_action",
        )
    for key in ("authorized_operations", "gated_operations", "scope", "prohibited"):
        if key not in auth or not isinstance(auth.get(key), list):
            result.add(
                "INVALID_AUTHORIZATION",
                1,
                f"authorization.{key} must be a list.",
                location=f"authorization.{key}",
            )
    if status == "OPERATOR_AUTHORIZED":
        ref = auth.get("operator_declaration_ref")
        if not isinstance(ref, str) or not ref.strip():
            result.add(
                "MISSING_OPERATOR_DECLARATION_REF",
                1,
                "OPERATOR_AUTHORIZED requires non-empty operator_declaration_ref.",
                location="authorization.operator_declaration_ref",
            )
        if not isinstance(auth.get("authorized_operations"), list) or not auth.get("authorized_operations"):
            result.add(
                "INVALID_AUTHORIZATION",
                1,
                "OPERATOR_AUTHORIZED requires non-empty authorized_operations.",
                location="authorization.authorized_operations",
            )
        if not isinstance(auth.get("scope"), list) or not auth.get("scope"):
            result.add(
                "INVALID_AUTHORIZATION",
                1,
                "OPERATOR_AUTHORIZED requires non-empty scope.",
                location="authorization.scope",
            )


def _validate_findings(findings: Any, profile: Any, result: ValidationResult) -> dict[str, OrderedMapping]:
    if not isinstance(findings, list):
        result.add("INVALID_FINDINGS", 1, "findings must be a list.", location="findings")
        return {}
    by_id: dict[str, OrderedMapping] = {}
    for idx, item in enumerate(findings):
        loc = f"findings[{idx}]"
        if not isinstance(item, OrderedMapping):
            result.add("INVALID_FINDINGS", 1, f"{loc} must be a mapping.", location=loc)
            continue
        fid = item.get("id")
        if not isinstance(fid, str) or not FINDING_ID_RE.fullmatch(fid):
            result.add(
                "INVALID_FINDING_ID",
                1,
                f"{loc}.id '{fid}' must match {FINDING_ID_RE.pattern}.",
                location=loc,
            )
        elif fid in by_id:
            result.add("DUPLICATE_FINDING_ID", 3, f"Duplicate finding id '{fid}'.", location=loc)
        else:
            by_id[fid] = item
        for nullable_key in ("linked_from", "implemented_by", "verified_by"):
            if nullable_key not in item:
                result.add(
                    "INVALID_FINDINGS",
                    1,
                    f"{loc}.{nullable_key} must be present (string or null).",
                    location=loc,
                )
            elif item.get(nullable_key) is not None and not isinstance(item.get(nullable_key), str):
                result.add(
                    "INVALID_FINDINGS",
                    1,
                    f"{loc}.{nullable_key} must be string or null.",
                    location=loc,
                )
            elif (
                nullable_key == "linked_from"
                and isinstance(item.get(nullable_key), str)
                and not FINDING_ID_RE.fullmatch(item.get(nullable_key))
            ):
                result.add(
                    "INVALID_FINDING_LINK",
                    1,
                    f"{loc}.linked_from '{item.get(nullable_key)}' must match {FINDING_ID_RE.pattern}.",
                    location=loc,
                )
        sev = item.get("severity")
        if sev not in VALID_SEVERITIES:
            result.add("INVALID_FINDINGS", 1, f"{loc}.severity invalid.", location=loc)
        if item.get("classification") not in VALID_CLASSIFICATIONS:
            result.add("INVALID_FINDINGS", 1, f"{loc}.classification invalid.", location=loc)
        fstatus = item.get("status")
        if fstatus not in VALID_FINDING_STATUSES:
            result.add("INVALID_FINDINGS", 1, f"{loc}.status invalid.", location=loc)
        for req_str in ("claim", "evidence", "impact", "authored_by"):
            if not isinstance(item.get(req_str), str) or not item.get(req_str).strip():
                result.add(
                    "INVALID_FINDINGS",
                    1,
                    f"{loc}.{req_str} must be a non-empty string.",
                    location=loc,
                )
        if (
            profile == "CRITICAL"
            and sev in {"BLOCKER", "MATERIAL"}
            and fstatus in {"RESOLVED", "ACCEPTED_RESIDUAL", "REJECTED"}
        ):
            impl_by = item.get("implemented_by")
            ver_by = item.get("verified_by")
            if isinstance(impl_by, str) and impl_by and impl_by == ver_by:
                result.add(
                    "SELF_VERIFICATION_FORBIDDEN",
                    3,
                    f"{loc} ({fid}) requires implemented_by != verified_by for {sev} in CRITICAL.",
                    location=loc,
                )
    return by_id


def _validate_rulings(rulings: Any, result: ValidationResult) -> set[str]:
    if not isinstance(rulings, list):
        result.add("INVALID_RULINGS", 1, "rulings must be a list.", location="rulings")
        return set()
    seen_ids: set[str] = set()
    for idx, item in enumerate(rulings):
        loc = f"rulings[{idx}]"
        if not isinstance(item, OrderedMapping):
            result.add("INVALID_RULINGS", 1, f"{loc} must be a mapping.", location=loc)
            continue
        rid = item.get("id")
        if not isinstance(rid, str) or not RULING_ID_RE.fullmatch(rid):
            result.add(
                "INVALID_RULING_ID",
                1,
                f"{loc}.id '{rid}' must match {RULING_ID_RE.pattern}.",
                location=loc,
            )
        elif rid in seen_ids:
            result.add("DUPLICATE_RULING_ID", 3, f"Duplicate ruling id '{rid}'.", location=loc)
        else:
            seen_ids.add(rid)
        if item.get("authority") not in VALID_RULING_AUTHORITIES:
            result.add("INVALID_RULINGS", 1, f"{loc}.authority invalid.", location=loc)
        if item.get("decision") not in VALID_RULING_DECISIONS:
            result.add("INVALID_RULINGS", 1, f"{loc}.decision invalid.", location=loc)
        for req_str in ("subject", "rationale"):
            if not isinstance(item.get(req_str), str) or not item.get(req_str).strip():
                result.add(
                    "INVALID_RULINGS",
                    1,
                    f"{loc}.{req_str} must be a non-empty string.",
                    location=loc,
                )
        linked = item.get("linked_findings")
        if not isinstance(linked, list):
            result.add("INVALID_RULINGS", 1, f"{loc}.linked_findings must be a list.", location=loc)
        else:
            for ref in linked:
                if not isinstance(ref, str) or not FINDING_ID_RE.fullmatch(ref):
                    result.add(
                        "INVALID_RULING_LINK",
                        1,
                        f"{loc}.linked_findings entry '{ref}' must match {FINDING_ID_RE.pattern}.",
                        location=loc,
                    )
    return seen_ids


def _validate_ledger(
    ledger: Any,
    profile: Any,
    findings_by_id: dict[str, OrderedMapping],
    ruling_ids: set[str],
    result: ValidationResult,
    canonical_segments_data: dict[str, list[dict[str, Any]]] | None = None,
) -> list[OrderedMapping]:
    if ledger is None:
        if profile in {"STANDARD", "CRITICAL"}:
            result.add(
                "MISSING_REQUIRED_FIELD",
                1,
                f"ledger is mandatory for profile '{profile}'.",
                location="ledger",
            )
        return []
    if not isinstance(ledger, OrderedMapping):
        result.add("INVALID_LEDGER", 1, "ledger must be a mapping.", location="ledger")
        return []
    entries_count = ledger.get("entries_count")
    if not isinstance(entries_count, int) or isinstance(entries_count, bool) or entries_count < 0:
        result.add(
            "INVALID_LEDGER",
            1,
            "ledger.entries_count must be a non-negative integer.",
            location="ledger.entries_count",
        )
    segments = ledger.get("compacted_segments")
    if not isinstance(segments, list):
        result.add(
            "INVALID_LEDGER",
            1,
            "ledger.compacted_segments must be a list.",
            location="ledger.compacted_segments",
        )
        segments = []
    entries = ledger.get("entries")
    if not isinstance(entries, list):
        result.add("INVALID_LEDGER", 1, "ledger.entries must be a list.", location="ledger.entries")
        entries = []

    compacted_total = 0
    compacted_finding_refs: set[str] = set()
    compacted_ruling_refs: set[str] = set()
    finding_severity_chain: dict[str, str] = {}
    all_segments_verified = True
    for idx, seg in enumerate(segments):
        loc = f"ledger.compacted_segments[{idx}]"
        if not isinstance(seg, OrderedMapping):
            result.add("INVALID_LEDGER", 1, f"{loc} must be a mapping.", location=loc)
            continue
        seg_id = seg.get("segment_id")
        if not isinstance(seg_id, str) or not seg_id.strip():
            result.add("INVALID_LEDGER", 1, f"{loc}.segment_id must be a non-empty string.", location=loc)
        for bkey in ("first_entry_id", "last_entry_id"):
            if not isinstance(seg.get(bkey), str) or not seg.get(bkey).strip():
                result.add("INVALID_LEDGER", 1, f"{loc}.{bkey} must be a non-empty string.", location=loc)
        cnt = seg.get("entry_count")
        if not isinstance(cnt, int) or isinstance(cnt, bool) or cnt < 1:
            result.add("INVALID_LEDGER", 1, f"{loc}.entry_count must be positive int.", location=loc)
        else:
            compacted_total += cnt
        if seg.get("canonical_format") != CANONICAL_FORMAT:
            result.add(
                "INVALID_LEDGER",
                1,
                f"{loc}.canonical_format must be '{CANONICAL_FORMAT}'.",
                location=loc,
            )
        digest = seg.get("digest_sha256")
        if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            result.add(
                "INVALID_LEDGER",
                1,
                f"{loc}.digest_sha256 must be 64 lowercase hex chars.",
                location=loc,
            )
        elif (
            canonical_segments_data is not None
            and isinstance(seg_id, str)
            and seg_id in canonical_segments_data
        ):
            seg_entries = canonical_segments_data[seg_id]
            if isinstance(cnt, int) and not isinstance(cnt, bool) and len(seg_entries) != cnt:
                result.add(
                    "SEGMENT_BOUNDARY_MISMATCH",
                    3,
                    f"{loc} entry_count={cnt} does not match canonical input length {len(seg_entries)}.",
                    location=loc,
                )
            if seg_entries:
                first_id = seg_entries[0].get("entry_id")
                last_id = seg_entries[-1].get("entry_id")
                if first_id != seg.get("first_entry_id") or last_id != seg.get("last_entry_id"):
                    result.add(
                        "SEGMENT_BOUNDARY_MISMATCH",
                        3,
                        f"{loc} first/last entry_id do not match canonical segment boundaries.",
                        location=loc,
                    )
            for se in seg_entries:
                se_ref = se.get("ref_id")
                if se.get("event_type") in FINDING_LIFECYCLE_EVENTS and isinstance(se_ref, str):
                    compacted_finding_refs.add(se_ref)
                    if se.get("event_type") == "finding_opened" and se.get("severity") in VALID_SEVERITIES:
                        finding_severity_chain[se_ref] = se["severity"]
                    elif se.get("event_type") == "finding_reclassified":
                        fsev = se.get("from_severity")
                        tsev = se.get("to_severity")
                        if fsev not in VALID_SEVERITIES or tsev not in VALID_SEVERITIES or fsev == tsev:
                            result.add(
                                "INVALID_LEDGER",
                                3,
                                f"{loc} invalid compacted reclassification '{fsev}' -> '{tsev}'.",
                                location=loc,
                            )
                        elif se_ref not in finding_severity_chain:
                            if all_segments_verified:
                                result.add(
                                    "MISSING_PRIOR_SEVERITY",
                                    3,
                                    f"{loc} reclassifies '{se_ref}' without prior severity.",
                                    location=loc,
                                )
                            else:
                                result.add(
                                    "SEVERITY_HISTORY_UNVERIFIED",
                                    3,
                                    f"{loc} prior severity for '{se_ref}' unverified.",
                                    severity="INFO",
                                    location=loc,
                                )
                        elif finding_severity_chain[se_ref] != fsev:
                            result.add(
                                "INVALID_FINDING_RECLASSIFICATION",
                                3,
                                f"{loc} from_severity '{fsev}' conflicts with prior severity "
                                f"'{finding_severity_chain[se_ref]}' for '{se_ref}'.",
                                location=loc,
                            )
                        else:
                            finding_severity_chain[se_ref] = tsev
                elif se.get("event_type") == "ruling_recorded" and isinstance(se_ref, str):
                    compacted_ruling_refs.add(se_ref)
                if (
                    se.get("event_type") in FINDING_LIFECYCLE_EVENTS
                    and isinstance(se_ref, str)
                    and se_ref in findings_by_id
                    and findings_by_id[se_ref].get("status") == "OPEN"
                ):
                    result.add(
                        "NONTERMINAL_ENTRY_COMPACTED",
                        3,
                        f"{loc} contains lifecycle entry for non-terminal OPEN finding '{se_ref}'.",
                        location=loc,
                    )
            computed = compute_canonical_segment_digest(seg_entries)
            if computed != digest:
                result.add(
                    "DIGEST_MISMATCH",
                    3,
                    f"{loc}.digest_sha256 mismatch (expected {computed}, got {digest}).",
                    location=loc,
                )
            else:
                result.add(
                    "DIGEST_VERIFIED",
                    3,
                    f"{loc}.digest_sha256 verified against canonical segment input.",
                    severity="INFO",
                    location=loc,
                )
        else:
            all_segments_verified = False
            result.add(
                "DIGEST_UNVERIFIED",
                3,
                f"{loc}.digest_sha256 is structurally valid but unverified without canonical input.",
                severity="INFO",
                location=loc,
            )
            result.add(
                "COMPACTION_UNVERIFIED",
                3,
                f"{loc} compaction integrity cannot be fully verified without canonical segment input.",
                severity="INFO",
                location=loc,
            )

    valid_entries: list[OrderedMapping] = []
    active_opened_refs: set[str] = set()
    active_linked_refs: set[str] = set()
    active_history_finding_refs: set[str] = set()
    active_ruling_refs: set[str] = set()
    seen_entry_ids: set[str] = set()
    finding_status_chain: dict[str, str] = {}
    history_complete = (not segments) or all_segments_verified
    prev_seq = 0
    for idx, entry in enumerate(entries):
        loc = f"ledger.entries[{idx}]"
        if not isinstance(entry, OrderedMapping):
            result.add("INVALID_LEDGER", 1, f"{loc} must be a mapping.", location=loc)
            continue
        valid_entries.append(entry)
        for req in ("entry_id", "seq", "event_type", "actor", "serial", "reason"):
            if req not in entry:
                result.add("INVALID_LEDGER", 1, f"{loc}.{req} is required.", location=loc)
        eid = entry.get("entry_id")
        if isinstance(eid, str) and eid:
            if eid in seen_entry_ids:
                result.add(
                    "DUPLICATE_LEDGER_ENTRY_ID",
                    3,
                    f"{loc}.entry_id '{eid}' is duplicated.",
                    location=loc,
                )
            else:
                seen_entry_ids.add(eid)
        seq = entry.get("seq")
        if isinstance(seq, int) and not isinstance(seq, bool):
            if seq <= prev_seq:
                result.add(
                    "LEDGER_SEQ_NOT_MONOTONIC",
                    3,
                    f"{loc}.seq ({seq}) must be strictly greater than previous ({prev_seq}).",
                    location=loc,
                )
            prev_seq = seq
        ev_type = entry.get("event_type")
        if ev_type not in LEDGER_EVENT_REQUIRED_FIELDS:
            result.add(
                "INVALID_LEDGER",
                1,
                f"{loc}.event_type '{ev_type}' is unknown.",
                location=loc,
            )
        else:
            for rf in LEDGER_EVENT_REQUIRED_FIELDS[ev_type]:
                if rf not in entry:
                    result.add(
                        "INVALID_LEDGER",
                        1,
                        f"{loc}.{rf} is required for event_type '{ev_type}'.",
                        location=loc,
                    )
        ref_id = entry.get("ref_id")
        if ev_type in FINDING_LIFECYCLE_EVENTS:
            if not isinstance(ref_id, str) or not FINDING_ID_RE.fullmatch(ref_id):
                result.add(
                    "INVALID_LEDGER_REF",
                    3,
                    f"{loc}.ref_id '{ref_id}' must match {FINDING_ID_RE.pattern}.",
                    location=loc,
                )
            else:
                if ev_type == "finding_opened":
                    active_opened_refs.add(ref_id)
                    active_history_finding_refs.add(ref_id)
                    finding_status_chain[ref_id] = "OPEN"
                    if entry.get("severity") not in VALID_SEVERITIES:
                        result.add("INVALID_LEDGER", 1, f"{loc}.severity invalid.", location=loc)
                    else:
                        finding_severity_chain[ref_id] = entry.get("severity")
                    if not isinstance(entry.get("claim"), str) or not entry.get("claim").strip():
                        result.add("INVALID_LEDGER", 1, f"{loc}.claim must be non-empty str.", location=loc)
                elif ev_type == "finding_linked":
                    active_linked_refs.add(ref_id)
                    lf = entry.get("linked_from")
                    if not isinstance(lf, str) or not FINDING_ID_RE.fullmatch(lf):
                        result.add(
                            "INVALID_LEDGER_REF",
                            3,
                            f"{loc}.linked_from '{lf}' must match {FINDING_ID_RE.pattern}.",
                            location=loc,
                        )
                elif ev_type == "finding_reclassified":
                    active_history_finding_refs.add(ref_id)
                    fsev = entry.get("from_severity")
                    tsev = entry.get("to_severity")
                    if fsev not in VALID_SEVERITIES or tsev not in VALID_SEVERITIES or fsev == tsev:
                        result.add(
                            "INVALID_LEDGER",
                            3,
                            f"{loc} invalid reclassification '{fsev}' -> '{tsev}'.",
                            location=loc,
                        )
                    elif ref_id not in finding_severity_chain:
                        if history_complete:
                            result.add(
                                "MISSING_PRIOR_SEVERITY",
                                3,
                                f"{loc} reclassifies '{ref_id}' without a preceding known severity.",
                                location=loc,
                            )
                        else:
                            result.add(
                                "SEVERITY_HISTORY_UNVERIFIED",
                                3,
                                f"{loc} prior severity for '{ref_id}' unverified without canonical input.",
                                severity="INFO",
                                location=loc,
                            )
                    elif finding_severity_chain[ref_id] != fsev:
                        result.add(
                            "INVALID_FINDING_RECLASSIFICATION",
                            3,
                            f"{loc} from_severity '{fsev}' conflicts with prior severity "
                            f"'{finding_severity_chain[ref_id]}' for '{ref_id}'.",
                            location=loc,
                        )
                    else:
                        finding_severity_chain[ref_id] = tsev
                elif ev_type == "finding_status_changed":
                    active_history_finding_refs.add(ref_id)
        elif ev_type == "ruling_recorded":
            r_id_ok = isinstance(ref_id, str) and bool(RULING_ID_RE.fullmatch(ref_id))
            r_auth_ok = entry.get("authority") in VALID_RULING_AUTHORITIES
            r_dec_ok = entry.get("decision") in VALID_RULING_DECISIONS
            if not r_id_ok:
                result.add(
                    "INVALID_LEDGER_REF",
                    3,
                    f"{loc}.ref_id '{ref_id}' must match {RULING_ID_RE.pattern}.",
                    location=loc,
                )
            if not r_auth_ok:
                result.add("INVALID_LEDGER", 1, f"{loc}.authority invalid.", location=loc)
            if not r_dec_ok:
                result.add("INVALID_LEDGER", 1, f"{loc}.decision invalid.", location=loc)
            if r_id_ok and r_auth_ok and r_dec_ok and isinstance(ref_id, str):
                active_ruling_refs.add(ref_id)
        if ev_type == "finding_status_changed":
            fs = entry.get("from_status")
            ts = entry.get("to_status")
            if fs not in VALID_FINDING_STATUSES or ts not in VALID_FINDING_STATUSES:
                result.add(
                    "INVALID_FINDING_TRANSITION",
                    3,
                    f"{loc} has invalid finding status transition '{fs}' -> '{ts}'.",
                    location=loc,
                )
            elif fs == ts:
                result.add(
                    "INVALID_FINDING_TRANSITION",
                    3,
                    f"{loc} has no-op finding status transition '{fs}' -> '{ts}'.",
                    location=loc,
                )
            elif isinstance(ref_id, str) and ref_id in finding_status_chain:
                if finding_status_chain[ref_id] != fs:
                    result.add(
                        "INVALID_FINDING_TRANSITION",
                        3,
                        f"{loc} from_status '{fs}' conflicts with prior state "
                        f"'{finding_status_chain[ref_id]}' for '{ref_id}'.",
                        location=loc,
                    )
                finding_status_chain[ref_id] = ts
            elif isinstance(ref_id, str):
                finding_status_chain[ref_id] = ts

    for fid, chain_status in finding_status_chain.items():
        if fid in findings_by_id and findings_by_id[fid].get("status") != chain_status:
            result.add(
                "FINDING_STATUS_MISMATCH",
                3,
                f"Finding '{fid}' current status '{findings_by_id[fid].get('status')}' "
                f"conflicts with ledger state '{chain_status}'.",
                location="findings",
            )

    for fid, chain_severity in finding_severity_chain.items():
        if fid in findings_by_id and findings_by_id[fid].get("severity") != chain_severity:
            result.add(
                "FINDING_SEVERITY_MISMATCH",
                3,
                f"Finding '{fid}' current severity '{findings_by_id[fid].get('severity')}' "
                f"conflicts with ledger severity '{chain_severity}'.",
                location="findings",
            )

    known_finding_ids = set(findings_by_id.keys()) | active_history_finding_refs | compacted_finding_refs
    known_ruling_ids = set(ruling_ids) | active_ruling_refs | compacted_ruling_refs
    for idx, entry in enumerate(valid_entries):
        loc = f"ledger.entries[{idx}]"
        ev_type = entry.get("event_type")
        if ev_type == "finding_linked":
            for lkey in ("ref_id", "linked_from"):
                lval = entry.get(lkey)
                if isinstance(lval, str) and FINDING_ID_RE.fullmatch(lval) and lval not in known_finding_ids:
                    if history_complete:
                        result.add(
                            "DANGLING_LEDGER_REF",
                            3,
                            f"{loc}.{lkey} '{lval}' does not match any known current or historical finding.",
                            location=loc,
                        )
                    else:
                        result.add(
                            "HISTORICAL_REF_UNVERIFIED",
                            3,
                            f"{loc}.{lkey} '{lval}' cannot be verified without canonical segment input.",
                            severity="INFO",
                            location=loc,
                        )
        elif ev_type == "ruling_recorded":
            rval = entry.get("ref_id")
            if isinstance(rval, str) and RULING_ID_RE.fullmatch(rval) and rval not in known_ruling_ids:
                if history_complete:
                    result.add(
                        "DANGLING_LEDGER_REF",
                        3,
                        f"{loc}.ref_id '{rval}' does not match any known current or historical ruling.",
                        location=loc,
                    )
                else:
                    result.add(
                        "HISTORICAL_REF_UNVERIFIED",
                        3,
                        f"{loc}.ref_id '{rval}' cannot be verified without canonical segment input.",
                        severity="INFO",
                        location=loc,
                    )

    for fid, fobj in findings_by_id.items():
        if fobj.get("status") == "OPEN":
            if fid not in active_opened_refs:
                result.add(
                    "OPEN_FINDING_COMPACTED",
                    3,
                    f"OPEN finding '{fid}' must retain finding_opened in active ledger.entries.",
                    location="ledger.entries",
                )
            if fobj.get("linked_from") is not None and fid not in active_linked_refs:
                result.add(
                    "OPEN_FINDING_COMPACTED",
                    3,
                    f"Linked OPEN finding '{fid}' must retain finding_linked in active ledger.entries.",
                    location="ledger.entries",
                )

    if isinstance(entries_count, int) and not isinstance(entries_count, bool):
        expected_total = len(entries) + compacted_total
        if entries_count != expected_total:
            result.add(
                "INVALID_LEDGER",
                3,
                f"ledger.entries_count ({entries_count}) must equal active entries ({len(entries)}) "
                f"plus compacted segments ({compacted_total}).",
                location="ledger.entries_count",
            )
    return valid_entries


def _extract_envelope(raw_text: str, result: ValidationResult) -> tuple[str, OrderedMapping] | None:
    try:
        outer = parse_yaml_subset(raw_text)
    except ParseFailure as exc:
        result.add(exc.code, 1, str(exc), location=f"L{exc.line_no}" if exc.line_no else None)
        return None

    _collect_duplicates(outer, "", result)
    outer_roots = [k for k in outer.keys_in_order() if k in ENVELOPE_ROOT_TO_ROLE]
    if not outer_roots:
        result.add(
            "MISSING_ENVELOPE_ROOT",
            1,
            f"Expected one envelope root in {sorted(ENVELOPE_ROOT_TO_ROLE)}.",
        )
        return None
    if len(set(outer_roots)) > 1:
        result.add(
            "AMBIGUOUS_ENVELOPE_ROOT",
            1,
            f"Multiple distinct envelope roots found: {outer_roots}.",
        )
        return None
    root_key = outer_roots[0]
    env = outer.get(root_key)
    if not isinstance(env, OrderedMapping):
        result.add("MALFORMED_YAML", 1, f"Envelope root '{root_key}' must be a mapping.")
        return None
    result.envelope_root = root_key
    result.protocol = env.get("protocol") if isinstance(env.get("protocol"), str) else None
    if "end" in outer:
        result.add(
            "MISSING_END_KEY",
            1,
            "'end' must be inside the envelope root mapping, not on the outer YAML mapping.",
        )
    return root_key, env


def _validate_pairwise(
    prev_env: OrderedMapping,
    curr_env: OrderedMapping,
    curr_findings: dict[str, OrderedMapping],
    curr_ledger_entries: list[OrderedMapping],
    parsed_serial: tuple[str, int] | None,
    result: ValidationResult,
) -> None:
    prev_stream = prev_env.get("stream_id")
    curr_stream = curr_env.get("stream_id")
    if prev_stream != curr_stream:
        return  # Independent streams maintain independent serial sequences.

    prev_serial_raw = prev_env.get("serial")
    if curr_env.get("in_response_to") != prev_serial_raw:
        result.add(
            "IN_RESPONSE_TO_MISMATCH",
            2,
            f"Expected in_response_to='{prev_serial_raw}', got '{curr_env.get('in_response_to')}'.",
            location="in_response_to",
        )

    prev_parsed = _parse_serial(prev_serial_raw)
    if prev_parsed is not None and parsed_serial is not None:
        prev_date, prev_nnn = prev_parsed
        curr_date, curr_nnn = parsed_serial
        if curr_date < prev_date:
            result.add(
                "DATE_REGRESSION_WARNING",
                2,
                f"Emission date {curr_date} precedes previous {prev_date}.",
                severity="WARNING",
                location="serial",
            )
        if curr_nnn <= prev_nnn:
            result.add(
                "SERIAL_NOT_MONOTONIC",
                2,
                f"Serial NNN {curr_nnn} must be > {prev_nnn} in '{curr_stream}' (AWAITING_OPERATOR).",
                location="serial",
            )
        elif curr_nnn > prev_nnn + 1:
            gap_events = [e for e in curr_ledger_entries if e.get("event_type") == "serial_gap_declared"]
            if not gap_events:
                result.add(
                    "UNDECLARED_SERIAL_GAP",
                    2,
                    f"Serial jumped from {prev_nnn} to {curr_nnn} without serial_gap_declared event.",
                    location="ledger.entries",
                )
            else:
                expected_serial_str = f"BILAT-{curr_date}-{prev_nnn + 1:03d}"
                curr_serial_raw = curr_env.get("serial")
                if len(gap_events) > 1:
                    result.add(
                        "INVALID_SERIAL_GAP_DECLARATION",
                        2,
                        f"Expected exactly 1 serial_gap_declared event for gap, found {len(gap_events)}.",
                        location="ledger.entries",
                    )
                for ge in gap_events:
                    if (
                        ge.get("expected_serial") != expected_serial_str
                        or ge.get("actual_serial") != curr_serial_raw
                    ):
                        result.add(
                            "INVALID_SERIAL_GAP_DECLARATION",
                            2,
                            f"serial_gap_declared mismatch: expected '{expected_serial_str}' -> "
                            f"'{curr_serial_raw}', got '{ge.get('expected_serial')}' -> "
                            f"'{ge.get('actual_serial')}'.",
                            location="ledger.entries",
                        )

    prev_role = prev_env.get("role")
    curr_role = curr_env.get("role")
    curr_end = curr_env.get("end")
    curr_end_status = curr_end.get("status") if isinstance(curr_end, OrderedMapping) else None
    if curr_end_status not in {"AWAITING_OPERATOR", "RECOVERY_REQUIRED"} and (
        isinstance(prev_role, str) and isinstance(curr_role, str)
    ):
        allowed = (prev_role, curr_role) in ALLOWED_ROLE_TRANSITIONS
        light_waived = (
            (prev_role, curr_role) == ("TAKER", "CONSOLIDATOR")
            and curr_env.get("profile") == "LIGHT"
        )
        if not allowed and not light_waived:
            result.add(
                "INVALID_ROLE_TRANSITION",
                2,
                f"Role transition '{prev_role}' -> '{curr_role}' is not allowed.",
                location="role",
            )

    prev_wo = prev_env.get("writer_ownership")
    curr_wo = curr_env.get("writer_ownership")
    if (
        isinstance(prev_wo, OrderedMapping)
        and isinstance(curr_wo, OrderedMapping)
        and prev_wo.get("current_writer") != curr_wo.get("current_writer")
    ):
        prev_writer = prev_wo.get("current_writer")
        curr_writer = curr_wo.get("current_writer")
        if (
            curr_wo.get("transfer_requested") is not True
            or curr_wo.get("previous_writer_stopped") is not True
        ):
            result.add(
                "INVALID_WRITER_TRANSFER",
                2,
                "Writer change requires transfer_requested=true and previous_writer_stopped=true.",
                location="writer_ownership",
            )
        wt_events = [e for e in curr_ledger_entries if e.get("event_type") == "writer_transferred"]
        curr_serial = curr_env.get("serial")
        curr_sender = curr_env.get("sender")
        valid_actors = {a for a in (curr_sender, prev_writer, curr_writer) if isinstance(a, str) and a}
        if not wt_events:
            result.add(
                "MISSING_WRITER_TRANSFER_EVENT",
                2,
                "Writer ownership change requires a matching writer_transferred ledger event.",
                location="ledger.entries",
            )
        elif not any(
            e.get("from_writer") == prev_writer
            and e.get("to_writer") == curr_writer
            and e.get("previous_writer_stopped") is True
            and e.get("serial") == curr_serial
            and e.get("actor") in valid_actors
            for e in wt_events
        ):
            result.add(
                "WRITER_TRANSFER_MISMATCH",
                2,
                f"writer_transferred event must match '{prev_writer}' -> '{curr_writer}', "
                f"previous_writer_stopped=true, serial='{curr_serial}', and valid actor.",
                location="ledger.entries",
            )

    prev_repo = prev_env.get("repository")
    curr_repo = curr_env.get("repository")
    head_moved = False
    if isinstance(prev_repo, OrderedMapping) and isinstance(curr_repo, OrderedMapping):
        prev_head = prev_repo.get("head_sha")
        curr_head = curr_repo.get("head_sha")
        if prev_head != curr_head and prev_head != "UNKNOWN" and curr_head != "UNKNOWN":
            head_moved = True
        if head_moved or curr_repo.get("head_changed") is True:
            reason = curr_repo.get("head_change_reason")
            if not isinstance(reason, str) or not reason.strip():
                result.add(
                    "MISSING_HEAD_CHANGE_REASON",
                    2,
                    "repository.head_change_reason is required when HEAD changed.",
                    location="repository.head_change_reason",
                )

        prev_ws = prev_repo.get("worktree_state")
        curr_ws = curr_repo.get("worktree_state")
        if (
            isinstance(prev_ws, OrderedMapping)
            and isinstance(curr_ws, OrderedMapping)
            and prev_ws.get("status") != "NOT_CHECKED"
            and curr_ws.get("status") != "NOT_CHECKED"
        ):
            curr_auth = curr_env.get("authorization")
            auth_scope = (
                set(curr_auth.get("scope", []))
                if isinstance(curr_auth, OrderedMapping)
                and isinstance(curr_auth.get("scope"), list)
                else set()
            )
            auth_ops = (
                set(curr_auth.get("authorized_operations", []))
                if isinstance(curr_auth, OrderedMapping)
                and isinstance(curr_auth.get("authorized_operations"), list)
                else set()
            )
            stage_authorized = any(op in auth_ops for op in ("git_add", "stage"))
            edit_authorized = any(
                op in auth_ops
                for op in ("edit_allowed_paths", "edit_files", "write_files", "edit_validator_and_tests")
            )
            commit_authorized = "commit" in auth_ops or "git_commit" in auth_ops
            prev_sets = {
                name: set(prev_ws.get(name, [])) for name in ("staged", "unstaged", "untracked")
            }
            curr_sets = {
                name: set(curr_ws.get(name, [])) for name in ("staged", "unstaged", "untracked")
            }
            all_prev = prev_sets["staged"] | prev_sets["unstaged"] | prev_sets["untracked"]
            all_curr = curr_sets["staged"] | curr_sets["unstaged"] | curr_sets["untracked"]
            for set_name in ("staged", "unstaged", "untracked"):
                for path in sorted(prev_sets[set_name] - curr_sets[set_name]):
                    if set_name == "staged" and head_moved and commit_authorized and path in auth_scope:
                        continue
                    if (
                        set_name in {"unstaged", "untracked"}
                        and path in curr_sets["staged"]
                        and stage_authorized
                        and path in auth_scope
                    ):
                        continue
                    if path in all_curr:
                        result.add(
                            "WIP_PATH_MOVED",
                            2,
                            f"Undeclared move of '{path}' out of worktree_state.{set_name}.",
                            location=f"repository.worktree_state.{set_name}",
                        )
                    else:
                        result.add(
                            "WIP_PATH_LOST",
                            2,
                            f"Preexisting path '{path}' disappeared from worktree_state.{set_name}.",
                            location=f"repository.worktree_state.{set_name}",
                        )
                for path in sorted(curr_sets[set_name] - prev_sets[set_name]):
                    if path in all_prev:
                        continue
                    op_ok = stage_authorized if set_name == "staged" else edit_authorized
                    if not (op_ok and path in auth_scope):
                        result.add(
                            "WIP_PATH_ADDED",
                            2,
                            f"Unexpected path '{path}' added to worktree_state.{set_name}.",
                            location=f"repository.worktree_state.{set_name}",
                        )

    prev_findings = prev_env.get("findings")
    if isinstance(prev_findings, list):
        reclassified_pairs = {
            (e.get("ref_id"), e.get("from_severity"), e.get("to_severity"))
            for e in curr_ledger_entries
            if e.get("event_type") == "finding_reclassified"
        }
        for pf in prev_findings:
            if not isinstance(pf, OrderedMapping):
                continue
            fid = pf.get("id")
            if isinstance(fid, str) and fid in curr_findings:
                cf = curr_findings[fid]
                if pf.get("claim") != cf.get("claim"):
                    result.add(
                        "FINDING_CLAIM_MUTATED",
                        2,
                        f"Finding '{fid}' claim changed; create a new ID with linked_from.",
                        location="findings",
                    )
                if pf.get("severity") != cf.get("severity"):
                    pair = (fid, pf.get("severity"), cf.get("severity"))
                    if pair not in reclassified_pairs:
                        result.add(
                            "FINDING_SEVERITY_MUTATED",
                            2,
                            f"Finding '{fid}' severity changed without finding_reclassified event.",
                            location="findings",
                        )


def validate_envelope(
    raw_text: str,
    *,
    previous_text: str | None = None,
    canonical_segments_data: dict[str, list[dict[str, Any]]] | None = None,
) -> ValidationResult:
    result = ValidationResult(valid=True)
    extracted = _extract_envelope(raw_text, result)
    if extracted is None:
        return result
    root_key, env = extracted

    if result.protocol in LEGACY_PROTOCOLS:
        result.legacy_read_only = True
        result.skipped_checks = [
            "stream_id",
            "profile",
            "writer_ownership",
            "typed_worktree_state",
            "ledger",
            "end_terminator",
            "authorization.operator_declaration_ref",
        ]
        for req in ("serial", "protocol", "sender", "recipient"):
            if req not in env:
                result.add(
                    "MISSING_REQUIRED_FIELD",
                    1,
                    f"Legacy 2.x envelope missing '{req}'.",
                    location=req,
                )
        return result

    if result.protocol != "BILATERAL 4.0.1":
        result.add(
            "INVALID_PROTOCOL_VERSION",
            1,
            f"Expected 'BILATERAL 4.0.1' (or legacy 2.5.0/2.5.1), got '{result.protocol}'.",
            location="protocol",
        )

    env_keys = env.keys_in_order()
    if "end" not in env:
        if _has_nested_end(env):
            msg = "'end' is nested inside another field instead of being a direct key of the envelope."
        else:
            msg = "Envelope root mapping is missing mandatory 'end' key."
        result.add("MISSING_END_KEY", 1, msg)
    elif env_keys[-1] != "end":
        result.add("MISSING_END_KEY", 1, f"Sibling key '{env_keys[-1]}' follows 'end' inside '{root_key}'.")
    else:
        end_obj = env.get("end")
        if not isinstance(end_obj, OrderedMapping):
            result.add("INVALID_END", 1, "end must be a mapping with status and complete.", location="end")
        else:
            end_status = end_obj.get("status")
            end_complete = end_obj.get("complete")
            if end_status not in VALID_END_STATUSES:
                msg = f"end.status '{end_status}' not in {sorted(VALID_END_STATUSES)}."
                result.add("INVALID_END_STATUS", 1, msg, location="end.status")
            if not isinstance(end_complete, bool):
                result.add(
                    "INVALID_END_COMPLETE",
                    1,
                    "end.complete must be boolean.",
                    location="end.complete",
                )
            if end_status == "CLOSED":
                result.cycle_closed = True
                if env.get("role") != "CONSOLIDATOR":
                    msg = f"end.status='CLOSED' is permitted only for CONSOLIDATOR, got '{env.get('role')}'."
                    result.add("INVALID_CLOSURE_ROLE", 2, msg, location="end.status")

    for req in (
        "stream_id",
        "serial",
        "protocol",
        "profile",
        "mode",
        "role",
        "direction",
        "sender",
        "recipient",
        "in_response_to",
        "status",
        "writer_ownership",
        "repository",
        "authorization",
        "findings",
        "rulings",
        "end",
    ):
        if req not in env:
            result.add("MISSING_REQUIRED_FIELD", 1, f"Missing required field '{req}'.", location=req)

    stream_id = env.get("stream_id")
    if not isinstance(stream_id, str) or not STREAM_ID_RE.fullmatch(stream_id):
        msg = f"stream_id '{stream_id}' must match {STREAM_ID_RE.pattern}."
        result.add("INVALID_STREAM_ID", 1, msg, location="stream_id")

    parsed_serial = _parse_serial(env.get("serial"))
    if parsed_serial is None:
        msg = f"serial '{env.get('serial')}' must match {SERIAL_RE.pattern}."
        result.add("INVALID_SERIAL", 1, msg, location="serial")

    profile = env.get("profile")
    if profile not in VALID_PROFILES:
        result.add("INVALID_PROFILE", 1, f"profile '{profile}' invalid.", location="profile")

    if env.get("mode") not in VALID_MODES:
        result.add("INVALID_MODE", 1, f"mode '{env.get('mode')}' invalid.", location="mode")

    expected_role = ENVELOPE_ROOT_TO_ROLE[root_key]
    if env.get("role") != expected_role:
        msg = f"Envelope root '{root_key}' requires role '{expected_role}', got '{env.get('role')}'."
        result.add("ROLE_ROOT_MISMATCH", 1, msg, location="role")

    wo = env.get("writer_ownership")
    if not isinstance(wo, OrderedMapping):
        result.add(
            "INVALID_WRITER_OWNERSHIP",
            1,
            "writer_ownership must be a mapping.",
            location="writer_ownership",
        )
    else:
        if not isinstance(wo.get("transfer_requested"), bool):
            result.add(
                "INVALID_WRITER_OWNERSHIP",
                1,
                "writer_ownership.transfer_requested must be boolean.",
                location="writer_ownership.transfer_requested",
            )
        if wo.get("previous_writer_stopped") not in (True, False, "NOT_APPLICABLE"):
            result.add(
                "INVALID_WRITER_OWNERSHIP",
                1,
                "writer_ownership.previous_writer_stopped must be bool or 'NOT_APPLICABLE'.",
                location="writer_ownership.previous_writer_stopped",
            )

    repo = env.get("repository")
    if not isinstance(repo, OrderedMapping):
        result.add("INVALID_REPOSITORY", 1, "repository must be a mapping.", location="repository")
    else:
        for req_str in ("name", "branch", "upstream", "ahead_behind"):
            if not isinstance(repo.get(req_str), str) or not repo.get(req_str).strip():
                result.add(
                    "INVALID_REPOSITORY",
                    1,
                    f"repository.{req_str} must be a non-empty string.",
                    location=f"repository.{req_str}",
                )
        if not isinstance(repo.get("head_changed"), bool):
            result.add(
                "INVALID_REPOSITORY",
                1,
                "repository.head_changed must be boolean.",
                location="repository.head_changed",
            )
        _validate_worktree_state(repo.get("worktree_state"), result, "repository.worktree_state")
        for sha_key in ("base_sha", "head_sha"):
            sha_val = repo.get(sha_key)
            if sha_val != "UNKNOWN" and (not isinstance(sha_val, str) or not SHA40_RE.fullmatch(sha_val)):
                msg = f"repository.{sha_key} must be 40 lowercase hex chars or 'UNKNOWN'."
                result.add("INVALID_SHA", 1, msg, location=f"repository.{sha_key}")
            if result.cycle_closed and profile in {"STANDARD", "CRITICAL"} and sha_val == "UNKNOWN":
                msg = f"repository.{sha_key} cannot be UNKNOWN when closing '{profile}'."
                result.add("UNKNOWN_SHA_FORBIDDEN", 1, msg, location=f"repository.{sha_key}")
            if (
                env.get("role") == "TAKER"
                and isinstance(env.get("commits"), list)
                and bool(env.get("commits"))
                and sha_val == "UNKNOWN"
            ):
                msg = f"repository.{sha_key} cannot be UNKNOWN when reporting verified commits."
                result.add("UNKNOWN_SHA_FORBIDDEN", 1, msg, location=f"repository.{sha_key}")

    if env.get("role") == "REEVALUATOR" and profile in {"STANDARD", "CRITICAL"}:
        target = env.get("target")
        if not isinstance(target, OrderedMapping):
            result.add(
                "MISSING_TARGET",
                1,
                "target is mandatory for REEVALUATOR in STANDARD/CRITICAL.",
                location="target",
            )
        else:
            for req_str in ("repository", "branch"):
                if not isinstance(target.get(req_str), str) or not target.get(req_str).strip():
                    result.add(
                        "INVALID_TARGET",
                        1,
                        f"target.{req_str} must be a non-empty string.",
                        location=f"target.{req_str}",
                    )
            if not isinstance(target.get("diff_scope"), list):
                result.add(
                    "INVALID_TARGET",
                    1,
                    "target.diff_scope must be a list.",
                    location="target.diff_scope",
                )
            _validate_worktree_state(target.get("worktree_state"), result, "target.worktree_state")
            if env.get("status") == "AUDIT_COMPLETE":
                for sha_key in ("base_sha", "head_sha"):
                    sha_val = target.get(sha_key)
                    if not isinstance(sha_val, str) or not SHA40_RE.fullmatch(sha_val):
                        msg = f"target.{sha_key} must be 40 lowercase hex chars on AUDIT_COMPLETE."
                        result.add("UNKNOWN_SHA_FORBIDDEN", 1, msg, location=f"target.{sha_key}")
            bfp = target.get("blind_first_pass")
            if not isinstance(bfp, OrderedMapping):
                result.add(
                    "INVALID_BLIND_FIRST_PASS",
                    1,
                    "target.blind_first_pass must be a mapping.",
                    location="target.blind_first_pass",
                )
            else:
                if not isinstance(bfp.get("required"), bool):
                    result.add(
                        "INVALID_BLIND_FIRST_PASS",
                        1,
                        "target.blind_first_pass.required must be boolean.",
                        location="target.blind_first_pass.required",
                    )
                if not isinstance(bfp.get("rationale_withheld_until_verdict"), bool):
                    result.add(
                        "INVALID_BLIND_FIRST_PASS",
                        1,
                        "target.blind_first_pass.rationale_withheld_until_verdict must be boolean.",
                        location="target.blind_first_pass.rationale_withheld_until_verdict",
                    )
                if bfp.get("stage") not in VALID_BLIND_STAGES:
                    result.add(
                        "INVALID_BLIND_FIRST_PASS",
                        1,
                        "target.blind_first_pass.stage invalid.",
                        location="target.blind_first_pass.stage",
                    )
                if profile == "CRITICAL" and bfp.get("required") is not True:
                    result.add(
                        "INVALID_BLIND_FIRST_PASS",
                        1,
                        "target.blind_first_pass.required must be true in CRITICAL.",
                        location="target.blind_first_pass.required",
                    )

    _validate_authorization(env.get("authorization"), result)
    findings_by_id = _validate_findings(env.get("findings"), profile, result)
    ruling_ids = _validate_rulings(env.get("rulings"), result)
    ledger_entries = _validate_ledger(
        env.get("ledger"), profile, findings_by_id, ruling_ids, result, canonical_segments_data
    )

    if previous_text is not None:
        prev_res = ValidationResult(valid=True)
        prev_ext = _extract_envelope(previous_text, prev_res)
        if prev_ext is not None:
            _, prev_env = prev_ext
            _validate_pairwise(prev_env, env, findings_by_id, ledger_entries, parsed_serial, result)

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate BILATERAL AUTO 4.0.1 YAML envelopes (stdlib only)."
    )
    parser.add_argument("--input", required=True, help="Path to Markdown or YAML envelope file.")
    parser.add_argument("--previous", help="Optional path to previous envelope for Level 2 pairwise checks.")
    parser.add_argument(
        "--canonical-segments",
        help="Optional JSON mapping segment_id -> canonical entry list for Level 3 digest checks.",
    )
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)

    raw = Path(args.input).read_text(encoding="utf-8")
    prev = Path(args.previous).read_text(encoding="utf-8") if args.previous else None
    seg_data = (
        json.loads(Path(args.canonical_segments).read_text(encoding="utf-8"))
        if args.canonical_segments
        else None
    )
    res = validate_envelope(raw, previous_text=prev, canonical_segments_data=seg_data)

    if args.format == "json":
        print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
    else:
        state = "PASS" if res.valid else "FAIL"
        print(
            f"{state} (protocol={res.protocol}, root={res.envelope_root}, "
            f"legacy_read_only={res.legacy_read_only})"
        )
        for d in res.diagnostics:
            loc = f" [{d.location}]" if d.location else ""
            print(f"  - [{d.severity}] L{d.level} {d.code}{loc}: {d.message}")
        if res.skipped_checks:
            print(f"  skipped_checks: {', '.join(res.skipped_checks)}")
    return 0 if res.valid else 1


if __name__ == "__main__":
    sys.exit(main())
