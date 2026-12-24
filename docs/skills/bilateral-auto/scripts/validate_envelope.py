#!/usr/bin/env python3
"""Standard-library validator for BILATERAL AUTO 4.0.1 envelopes.

Schema authority (SSOT): docs/skills/bilateral-auto/references/output-contract.md

Constrained YAML subset (fails closed on unsupported syntax):
- Supports space-indented mappings and lists, flow lists ([] / ["a", "b"]),
  empty flow maps ({}), quoted strings, booleans, null/~, integers,
  unquoted scalars, inline/line # comments, and | / > block scalars.
- Rejects tabs in indentation, YAML anchors/aliases (& / *), tags (!!),
  multi-document markers inside the envelope, unclosed quotes/brackets,
  inconsistent indentation, and duplicate keys.
- Preserves raw source key order so lexical `end` checks cannot be masked
  by dict deduplication.

Epistemic boundary:
- Implements Levels 1 (lexical), 2 (structural), and 3 (contextual/pairwise).
- Level 4 external factual verification, human operator authentication, and
  cognitive blind-first-pass isolation are explicitly OUT OF SCOPE.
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
VALID_ROLES = frozenset({"GIVER", "TAKER", "REEVALUATOR", "CONSOLIDATOR"})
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
            Diagnostic(code=code, level=level, severity=severity, message=message, location=location)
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


def _strip_comment(line: str) -> str:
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
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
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
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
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
            "UNSUPPORTED_YAML_SYNTAX", "Non-empty flow mappings are not supported.", line_no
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
    start: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if start is None and stripped == "```yaml":
            start = idx + 1
        elif start is not None and stripped == "```":
            return "\n".join(lines[start:idx])
    raise ParseFailure("TRUNCATED", "Unclosed ```yaml fenced code block.")


def parse_yaml_subset(raw_text: str) -> OrderedMapping:
    yaml_text = _extract_yaml_block(raw_text)
    raw_lines = yaml_text.splitlines()
    tokens: list[tuple[int, int, str]] = []  # (line_no, indent, content)
    for line_no, raw_line in enumerate(raw_lines, 1):
        if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]:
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

    def parse_block_scalar(parent_indent: int, start_line: int) -> str:
        nonlocal pos
        collected: list[str] = []
        while pos < len(tokens) and tokens[pos][1] > parent_indent:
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
            raise ParseFailure("MALFORMED_YAML", f"Unexpected indentation {indent} (expected {expected_indent}).", line_no)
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
                    if pos >= len(tokens) or tokens[pos][1] <= expected_indent:
                        raise ParseFailure("TRUNCATED", f"Dangling key '{key}:' inside list item.", line_no)
                    item_map.set(key, parse_node(tokens[pos][1]), line_no)
                elif val_raw in {"|", ">", "|-", ">-"}:
                    item_map.set(key, parse_block_scalar(expected_indent, line_no), line_no)
                else:
                    item_map.set(key, _parse_scalar(val_raw, line_no), line_no)
                while pos < len(tokens) and tokens[pos][1] > expected_indent:
                    next_line, next_indent, next_content = tokens[pos]
                    if next_indent != item_indent:
                        raise ParseFailure("MALFORMED_YAML", "Inconsistent indentation inside list mapping.", next_line)
                    nm = KEY_RE.match(next_content)
                    if not nm:
                        raise ParseFailure("MALFORMED_YAML", f"Expected mapping entry, got: {next_content}", next_line)
                    nkey, nval_raw = nm.group(1), nm.group(2).strip()
                    pos += 1
                    if nval_raw == "":
                        if pos >= len(tokens) or tokens[pos][1] <= item_indent:
                            raise ParseFailure("TRUNCATED", f"Dangling key '{nkey}:' at end of input.", next_line)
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
                    raise ParseFailure("TRUNCATED", f"Dangling key '{key}:' without value or nested block.", line_no)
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
        raise ParseFailure("MALFORMED_YAML", "Unexpected trailing content after YAML document.", tokens[pos][0])
    return root


def _has_nested_end(obj: Any) -> bool:
    if isinstance(obj, OrderedMapping):
        for k, v, _ in obj.items_list:
            if k == "end":
                return True
            if _has_nested_end(v):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _has_nested_end(item):
                return True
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
    payload = json.dumps(entries, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _parse_serial(serial: Any) -> tuple[str, int] | None:
    if not isinstance(serial, str):
        return None
    m = SERIAL_RE.fullmatch(serial)
    if not m:
        return None
    return m.group(1), int(m.group(2))


def _validate_worktree_state(ws: Any, result: ValidationResult, location: str) -> None:
    if not isinstance(ws, OrderedMapping):
        result.add("INVALID_WORKTREE_STATE", 2, f"{location} must be a typed mapping.", location=location)
        return
    status = ws.get("status")
    if status not in VALID_WORKTREE_STATUSES:
        result.add("INVALID_WORKTREE_STATE", 2, f"{location}.status '{status}' not in {sorted(VALID_WORKTREE_STATUSES)}.", location=location)
    for key in ("staged", "unstaged", "untracked"):
        if key not in ws or not isinstance(ws.get(key), list):
            result.add("INVALID_WORKTREE_STATE", 2, f"{location}.{key} must be a list.", location=location)
    preserved = ws.get("preexisting_wip_preserved")
    if preserved not in (True, False, "NOT_APPLICABLE"):
        result.add("INVALID_WORKTREE_STATE", 2, f"{location}.preexisting_wip_preserved must be bool or 'NOT_APPLICABLE'.", location=location)


def _validate_authorization(auth: Any, result: ValidationResult) -> None:
    if not isinstance(auth, OrderedMapping):
        result.add("INVALID_AUTHORIZATION", 2, "authorization must be a mapping.", location="authorization")
        return
    status = auth.get("status")
    if status not in VALID_AUTH_STATUSES:
        result.add("INVALID_AUTHORIZATION", 2, f"authorization.status '{status}' is invalid.", location="authorization.status")
    if not isinstance(auth.get("required_for_next_action"), bool):
        result.add("INVALID_AUTHORIZATION", 2, "authorization.required_for_next_action must be boolean.", location="authorization.required_for_next_action")
    for key in ("authorized_operations", "gated_operations", "scope", "prohibited"):
        if key not in auth or not isinstance(auth.get(key), list):
            result.add("INVALID_AUTHORIZATION", 2, f"authorization.{key} must be a list.", location=f"authorization.{key}")
    if status == "OPERATOR_AUTHORIZED":
        ref = auth.get("operator_declaration_ref")
        if not isinstance(ref, str) or not ref.strip():
            result.add("MISSING_OPERATOR_DECLARATION_REF", 2, "OPERATOR_AUTHORIZED requires non-empty operator_declaration_ref.", location="authorization.operator_declaration_ref")
        if not isinstance(auth.get("authorized_operations"), list) or not auth.get("authorized_operations"):
            result.add("INVALID_AUTHORIZATION", 2, "OPERATOR_AUTHORIZED requires non-empty authorized_operations.", location="authorization.authorized_operations")
        if not isinstance(auth.get("scope"), list) or not auth.get("scope"):
            result.add("INVALID_AUTHORIZATION", 2, "OPERATOR_AUTHORIZED requires non-empty scope.", location="authorization.scope")


def _validate_findings(findings: Any, result: ValidationResult) -> None:
    if not isinstance(findings, list):
        result.add("INVALID_FINDINGS", 2, "findings must be a list.", location="findings")
        return
    seen_ids: set[str] = set()
    for idx, item in enumerate(findings):
        loc = f"findings[{idx}]"
        if not isinstance(item, OrderedMapping):
            result.add("INVALID_FINDINGS", 2, f"{loc} must be a mapping.", location=loc)
            continue
        fid = item.get("id")
        if not isinstance(fid, str) or not fid.strip():
            result.add("INVALID_FINDINGS", 2, f"{loc}.id must be a non-empty string.", location=loc)
        elif fid in seen_ids:
            result.add("DUPLICATE_FINDING_ID", 3, f"Duplicate finding id '{fid}' in findings list.", location=loc)
        else:
            seen_ids.add(fid)
        if item.get("severity") not in VALID_SEVERITIES:
            result.add("INVALID_FINDINGS", 2, f"{loc}.severity invalid.", location=loc)
        if item.get("classification") not in VALID_CLASSIFICATIONS:
            result.add("INVALID_FINDINGS", 2, f"{loc}.classification invalid.", location=loc)
        if item.get("status") not in VALID_FINDING_STATUSES:
            result.add("INVALID_FINDINGS", 2, f"{loc}.status invalid.", location=loc)
        for req_str in ("claim", "evidence", "impact", "authored_by"):
            if not isinstance(item.get(req_str), str) or not item.get(req_str).strip():
                result.add("INVALID_FINDINGS", 2, f"{loc}.{req_str} must be a non-empty string.", location=loc)


def _validate_rulings(rulings: Any, result: ValidationResult) -> None:
    if not isinstance(rulings, list):
        result.add("INVALID_RULINGS", 2, "rulings must be a list.", location="rulings")
        return
    seen_ids: set[str] = set()
    for idx, item in enumerate(rulings):
        loc = f"rulings[{idx}]"
        if not isinstance(item, OrderedMapping):
            result.add("INVALID_RULINGS", 2, f"{loc} must be a mapping.", location=loc)
            continue
        rid = item.get("id")
        if not isinstance(rid, str) or not rid.strip():
            result.add("INVALID_RULINGS", 2, f"{loc}.id must be a non-empty string.", location=loc)
        elif rid in seen_ids:
            result.add("DUPLICATE_RULING_ID", 3, f"Duplicate ruling id '{rid}' in rulings list.", location=loc)
        else:
            seen_ids.add(rid)
        if item.get("authority") not in VALID_RULING_AUTHORITIES:
            result.add("INVALID_RULINGS", 2, f"{loc}.authority invalid.", location=loc)
        if item.get("decision") not in VALID_RULING_DECISIONS:
            result.add("INVALID_RULINGS", 2, f"{loc}.decision invalid.", location=loc)
        if not isinstance(item.get("linked_findings"), list):
            result.add("INVALID_RULINGS", 2, f"{loc}.linked_findings must be a list.", location=loc)


def _validate_ledger(ledger: Any, profile: Any, result: ValidationResult) -> None:
    if ledger is None:
        if profile in {"STANDARD", "CRITICAL"}:
            result.add("MISSING_REQUIRED_FIELD", 2, f"ledger is mandatory for profile '{profile}'.", location="ledger")
        return
    if not isinstance(ledger, OrderedMapping):
        result.add("INVALID_LEDGER", 2, "ledger must be a mapping.", location="ledger")
        return
    entries_count = ledger.get("entries_count")
    if not isinstance(entries_count, int) or isinstance(entries_count, bool) or entries_count < 0:
        result.add("INVALID_LEDGER", 2, "ledger.entries_count must be a non-negative integer.", location="ledger.entries_count")
    segments = ledger.get("compacted_segments")
    if not isinstance(segments, list):
        result.add("INVALID_LEDGER", 2, "ledger.compacted_segments must be a list.", location="ledger.compacted_segments")
        segments = []
    entries = ledger.get("entries")
    if not isinstance(entries, list):
        result.add("INVALID_LEDGER", 2, "ledger.entries must be a list.", location="ledger.entries")
        entries = []

    compacted_total = 0
    for idx, seg in enumerate(segments):
        loc = f"ledger.compacted_segments[{idx}]"
        if not isinstance(seg, OrderedMapping):
            result.add("INVALID_LEDGER", 2, f"{loc} must be a mapping.", location=loc)
            continue
        cnt = seg.get("entry_count")
        if not isinstance(cnt, int) or isinstance(cnt, bool) or cnt < 1:
            result.add("INVALID_LEDGER", 2, f"{loc}.entry_count must be a positive integer.", location=loc)
        else:
            compacted_total += cnt
        if seg.get("canonical_format") != CANONICAL_FORMAT:
            result.add("INVALID_LEDGER", 2, f"{loc}.canonical_format must be '{CANONICAL_FORMAT}'.", location=loc)
        digest = seg.get("digest_sha256")
        if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            result.add("INVALID_LEDGER", 2, f"{loc}.digest_sha256 must be 64 lowercase hex chars.", location=loc)
        else:
            result.add(
                "DIGEST_UNVERIFIED",
                3,
                f"{loc}.digest_sha256 is structurally valid but cryptographically unverified without canonical segment input.",
                severity="INFO",
                location=loc,
            )

    prev_seq = 0
    for idx, entry in enumerate(entries):
        loc = f"ledger.entries[{idx}]"
        if not isinstance(entry, OrderedMapping):
            result.add("INVALID_LEDGER", 2, f"{loc} must be a mapping.", location=loc)
            continue
        for req in ("entry_id", "seq", "event_type", "actor", "serial", "reason"):
            if req not in entry:
                result.add("INVALID_LEDGER", 2, f"{loc}.{req} is required.", location=loc)
        seq = entry.get("seq")
        if isinstance(seq, int) and not isinstance(seq, bool):
            if seq <= prev_seq:
                result.add("LEDGER_SEQ_NOT_MONOTONIC", 3, f"{loc}.seq ({seq}) must be strictly greater than previous ({prev_seq}).", location=loc)
            prev_seq = seq
        ev_type = entry.get("event_type")
        if ev_type not in LEDGER_EVENT_REQUIRED_FIELDS:
            result.add("INVALID_LEDGER", 2, f"{loc}.event_type '{ev_type}' is unknown.", location=loc)
        else:
            for rf in LEDGER_EVENT_REQUIRED_FIELDS[ev_type]:
                if rf not in entry:
                    result.add("INVALID_LEDGER", 2, f"{loc}.{rf} is required for event_type '{ev_type}'.", location=loc)

    if isinstance(entries_count, int) and not isinstance(entries_count, bool):
        if entries_count < len(entries) + compacted_total:
            result.add("INVALID_LEDGER", 3, "ledger.entries_count is smaller than active entries plus compacted segment counts.", location="ledger.entries_count")


def _extract_envelope(raw_text: str, result: ValidationResult) -> tuple[str, OrderedMapping] | None:
    try:
        outer = parse_yaml_subset(raw_text)
    except ParseFailure as exc:
        result.add(exc.code, 1, str(exc), location=f"L{exc.line_no}" if exc.line_no else None)
        return None

    _collect_duplicates(outer, "", result)
    outer_roots = [k for k in outer.keys_in_order() if k in ENVELOPE_ROOT_TO_ROLE]
    if not outer_roots:
        result.add("MISSING_ENVELOPE_ROOT", 1, f"Expected one envelope root in {sorted(ENVELOPE_ROOT_TO_ROLE)}.")
        return None
    if len(set(outer_roots)) > 1:
        result.add("AMBIGUOUS_ENVELOPE_ROOT", 1, f"Multiple distinct envelope roots found: {outer_roots}.")
        return None
    root_key = outer_roots[0]
    env = outer.get(root_key)
    if not isinstance(env, OrderedMapping):
        result.add("MALFORMED_YAML", 1, f"Envelope root '{root_key}' must be a mapping.")
        return None
    result.envelope_root = root_key
    result.protocol = env.get("protocol") if isinstance(env.get("protocol"), str) else None
    if "end" in outer:
        result.add("MISSING_END_KEY", 1, "'end' must be inside the envelope root mapping, not on the outer YAML mapping.")
    return root_key, env


def validate_envelope(raw_text: str, *, previous_text: str | None = None) -> ValidationResult:
    result = ValidationResult(valid=True)
    extracted = _extract_envelope(raw_text, result)
    if extracted is None:
        return result
    root_key, env = extracted

    # Legacy 2.x read-only compatibility (DEC-006)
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
                result.add("MISSING_REQUIRED_FIELD", 2, f"Legacy 2.x envelope missing '{req}'.", location=req)
        return result

    if result.protocol != "BILATERAL 4.0.1":
        result.add("INVALID_PROTOCOL_VERSION", 2, f"Expected 'BILATERAL 4.0.1' (or legacy 2.5.0/2.5.1), got '{result.protocol}'.", location="protocol")

    # Level 1: end terminator inside envelope root mapping (U2-AUD-001, DEC-009)
    env_keys = env.keys_in_order()
    if "end" not in env:
        if _has_nested_end(env):
            result.add("MISSING_END_KEY", 1, "'end' is nested inside another field instead of being a direct key of the envelope root mapping.")
        else:
            result.add("MISSING_END_KEY", 1, "Envelope root mapping is missing mandatory 'end' key.")
    elif env_keys[-1] != "end":
        result.add("MISSING_END_KEY", 1, f"Sibling key '{env_keys[-1]}' follows 'end' inside '{root_key}'.")
    else:
        end_obj = env.get("end")
        if not isinstance(end_obj, OrderedMapping):
            result.add("INVALID_END", 2, "end must be a mapping with status and complete.", location="end")
        else:
            end_status = end_obj.get("status")
            end_complete = end_obj.get("complete")
            if end_status not in VALID_END_STATUSES:
                result.add("INVALID_END_STATUS", 2, f"end.status '{end_status}' not in {sorted(VALID_END_STATUSES)}.", location="end.status")
            if not isinstance(end_complete, bool):
                result.add("INVALID_END_COMPLETE", 2, "end.complete must be a boolean.", location="end.complete")
            if end_status == "CLOSED":
                result.cycle_closed = True
                if env.get("role") != "CONSOLIDATOR":
                    result.add("INVALID_CLOSURE_ROLE", 3, f"end.status='CLOSED' is permitted only for CONSOLIDATOR, got '{env.get('role')}'.", location="end.status")

    # Level 2: required fields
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
            result.add("MISSING_REQUIRED_FIELD", 2, f"Missing required field '{req}'.", location=req)

    stream_id = env.get("stream_id")
    if not isinstance(stream_id, str) or not STREAM_ID_RE.fullmatch(stream_id):
        result.add("INVALID_STREAM_ID", 2, f"stream_id '{stream_id}' must match {STREAM_ID_RE.pattern}.", location="stream_id")

    parsed_serial = _parse_serial(env.get("serial"))
    if parsed_serial is None:
        result.add("INVALID_SERIAL", 2, f"serial '{env.get('serial')}' must match {SERIAL_RE.pattern}.", location="serial")

    profile = env.get("profile")
    if profile not in VALID_PROFILES:
        result.add("INVALID_PROFILE", 2, f"profile '{profile}' not in {sorted(VALID_PROFILES)}.", location="profile")

    if env.get("mode") not in VALID_MODES:
        result.add("INVALID_MODE", 2, f"mode '{env.get('mode')}' not in {sorted(VALID_MODES)}.", location="mode")

    expected_role = ENVELOPE_ROOT_TO_ROLE[root_key]
    if env.get("role") != expected_role:
        result.add("ROLE_ROOT_MISMATCH", 2, f"Envelope root '{root_key}' requires role '{expected_role}', got '{env.get('role')}'.", location="role")

    wo = env.get("writer_ownership")
    if not isinstance(wo, OrderedMapping):
        result.add("INVALID_WRITER_OWNERSHIP", 2, "writer_ownership must be a mapping.", location="writer_ownership")
    else:
        if not isinstance(wo.get("transfer_requested"), bool):
            result.add("INVALID_WRITER_OWNERSHIP", 2, "writer_ownership.transfer_requested must be boolean.", location="writer_ownership.transfer_requested")
        if wo.get("previous_writer_stopped") not in (True, False, "NOT_APPLICABLE"):
            result.add("INVALID_WRITER_OWNERSHIP", 2, "writer_ownership.previous_writer_stopped must be bool or 'NOT_APPLICABLE'.", location="writer_ownership.previous_writer_stopped")

    repo = env.get("repository")
    if not isinstance(repo, OrderedMapping):
        result.add("INVALID_REPOSITORY", 2, "repository must be a mapping.", location="repository")
    else:
        _validate_worktree_state(repo.get("worktree_state"), result, "repository.worktree_state")
        for sha_key in ("base_sha", "head_sha"):
            sha_val = repo.get(sha_key)
            if sha_val != "UNKNOWN" and (not isinstance(sha_val, str) or not SHA40_RE.fullmatch(sha_val)):
                result.add("INVALID_SHA", 2, f"repository.{sha_key} must be 40 lowercase hex chars or 'UNKNOWN'.", location=f"repository.{sha_key}")
            if result.cycle_closed and profile in {"STANDARD", "CRITICAL"} and sha_val == "UNKNOWN":
                result.add("UNKNOWN_SHA_FORBIDDEN", 2, f"repository.{sha_key} cannot be UNKNOWN when closing '{profile}'.", location=f"repository.{sha_key}")

    if env.get("role") == "REEVALUATOR" and profile in {"STANDARD", "CRITICAL"}:
        target = env.get("target")
        if not isinstance(target, OrderedMapping):
            result.add("MISSING_TARGET", 2, "target is mandatory for REEVALUATOR in STANDARD/CRITICAL.", location="target")
        else:
            _validate_worktree_state(target.get("worktree_state"), result, "target.worktree_state")
            if env.get("status") == "AUDIT_COMPLETE":
                for sha_key in ("base_sha", "head_sha"):
                    sha_val = target.get(sha_key)
                    if not isinstance(sha_val, str) or not SHA40_RE.fullmatch(sha_val):
                        result.add("UNKNOWN_SHA_FORBIDDEN", 2, f"target.{sha_key} must be 40 lowercase hex chars on AUDIT_COMPLETE.", location=f"target.{sha_key}")
            bfp = target.get("blind_first_pass")
            if not isinstance(bfp, OrderedMapping):
                result.add("INVALID_BLIND_FIRST_PASS", 2, "target.blind_first_pass must be a mapping.", location="target.blind_first_pass")
            elif bfp.get("stage") not in VALID_BLIND_STAGES:
                result.add("INVALID_BLIND_FIRST_PASS", 2, "target.blind_first_pass.stage invalid.", location="target.blind_first_pass.stage")

    _validate_authorization(env.get("authorization"), result)
    _validate_findings(env.get("findings"), result)
    _validate_rulings(env.get("rulings"), result)
    _validate_ledger(env.get("ledger"), profile, result)

    # Level 3: pairwise comparison against previous envelope
    if previous_text is not None and parsed_serial is not None and isinstance(stream_id, str):
        prev_res = ValidationResult(valid=True)
        prev_ext = _extract_envelope(previous_text, prev_res)
        if prev_ext is not None:
            _, prev_env = prev_ext
            prev_stream = prev_env.get("stream_id")
            prev_parsed = _parse_serial(prev_env.get("serial"))
            if prev_stream == stream_id and prev_parsed is not None:
                prev_date, prev_nnn = prev_parsed
                curr_date, curr_nnn = parsed_serial
                if curr_date < prev_date:
                    result.add("DATE_REGRESSION_WARNING", 3, f"Emission date {curr_date} precedes previous {prev_date}.", severity="WARNING", location="serial")
                if curr_nnn <= prev_nnn:
                    result.add(
                        "SERIAL_NOT_MONOTONIC",
                        3,
                        f"Serial NNN {curr_nnn} must be strictly greater than previous {prev_nnn} within stream '{stream_id}' (emit AWAITING_OPERATOR).",
                        location="serial",
                    )
                elif curr_nnn > prev_nnn + 1:
                    ledger = env.get("ledger")
                    entries = ledger.get("entries") if isinstance(ledger, OrderedMapping) else []
                    has_gap_event = isinstance(entries, list) and any(
                        isinstance(e, OrderedMapping) and e.get("event_type") == "serial_gap_declared"
                        for e in entries
                    )
                    if not has_gap_event:
                        result.add(
                            "UNDECLARED_SERIAL_GAP",
                            3,
                            f"Serial jumped from {prev_nnn} to {curr_nnn} without serial_gap_declared ledger event.",
                            location="ledger.entries",
                        )

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate BILATERAL AUTO 4.0.1 YAML envelopes (stdlib only).")
    parser.add_argument("--input", required=True, help="Path to Markdown or YAML envelope file.")
    parser.add_argument("--previous", help="Optional path to previous envelope for Level 3 pairwise checks.")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)

    raw = Path(args.input).read_text(encoding="utf-8")
    prev = Path(args.previous).read_text(encoding="utf-8") if args.previous else None
    res = validate_envelope(raw, previous_text=prev)

    if args.format == "json":
        print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
    else:
        state = "PASS" if res.valid else "FAIL"
        print(f"{state} (protocol={res.protocol}, root={res.envelope_root}, legacy_read_only={res.legacy_read_only})")
        for d in res.diagnostics:
            loc = f" [{d.location}]" if d.location else ""
            print(f"  - [{d.severity}] L{d.level} {d.code}{loc}: {d.message}")
        if res.skipped_checks:
            print(f"  skipped_checks: {', '.join(res.skipped_checks)}")
    return 0 if res.valid else 1


if __name__ == "__main__":
    sys.exit(main())
