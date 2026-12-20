"""Composite inspector merging facts from independent providers without silent precedence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from image_encoder.core.quality_gate.contracts import MediaInspectionFact, MediaInspector
from image_encoder.core.quality_gate.providers.base import ProviderExecutionError

PROVIDER_ID = "composite_media_inspector"
PROVIDER_VERSION = "0.2.0"


class CompositeMediaInspector:
    """Merges facts from multiple ``MediaInspector`` providers conservatively.

    Invariants (Phase 4B.6):
    - Records per-property provenance (which provider/version produced each fact).
    - Records partial provider failures without discarding valid facts from other providers.
    - Never applies silent order-based precedence: if two providers report conflicting
      non-None values for the same property, that property is recorded in ``last_conflicts``
      and REMOVED from ``supported_properties`` so the Quality Gate returns ``unknown``
      (``review_required`` when required).
    """

    def __init__(self, inspectors: list[MediaInspector]) -> None:
        self._inspectors = list(inspectors)
        self.last_provenance: dict[str, str] = {}
        self.last_conflicts: dict[str, list[dict[str, Any]]] = {}
        self.last_errors: list[str] = []

    @property
    def name(self) -> str:
        return PROVIDER_ID

    @property
    def version(self) -> str:
        return PROVIDER_VERSION

    def close(self) -> None:
        """Close any managed persistent provider sessions (e.g. ExifTool -stay_open)."""
        for inspector in self._inspectors:
            close_fn = getattr(inspector, "close", None)
            if callable(close_fn):
                close_fn()

    def inspect(self, path: Path) -> MediaInspectionFact:
        observations: dict[str, list[tuple[str, Any]]] = {}
        contributors: list[str] = []
        errors: list[str] = []

        for inspector in self._inspectors:
            try:
                fact = inspector.inspect(path)
            except ProviderExecutionError as exc:
                errors.append(f"{inspector.name}: {exc}")
                continue
            if not fact.supported_properties:
                continue
            source_id = f"{fact.inspector_name}@{fact.inspector_version}"
            contributors.append(source_id)
            for prop in fact.supported_properties:
                val = getattr(fact, prop, None)
                if val is None:
                    continue
                observations.setdefault(prop, []).append((source_id, val))

        merged_props: set[str] = set()
        fields: dict[str, Any] = {}
        provenance: dict[str, str] = {}
        conflicts: dict[str, list[dict[str, Any]]] = {}

        for prop, entries in observations.items():
            distinct_vals = []
            for _src, val in entries:
                if val not in distinct_vals:
                    distinct_vals.append(val)
            if len(distinct_vals) == 1:
                fields[prop] = entries[0][1]
                merged_props.add(prop)
                provenance[prop] = ",".join(src for src, _v in entries)
            else:
                # Unresolved conflict -> omit from supported_properties (becomes 'unknown').
                conflicts[prop] = [{"provider": src, "value": val} for src, val in entries]

        self.last_provenance = provenance
        self.last_conflicts = conflicts
        self.last_errors = errors

        return MediaInspectionFact(
            inspector_name="+".join(contributors) if contributors else PROVIDER_ID,
            inspector_version=PROVIDER_VERSION,
            supported_properties=frozenset(merged_props),
            size_bytes=path.stat().st_size if path.is_file() else None,
            **fields,
        )
