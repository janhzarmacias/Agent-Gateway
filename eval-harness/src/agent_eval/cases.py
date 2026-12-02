"""Load and validate evaluation suites (YAML)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .graders import GRADERS, REQUIRED_FIELDS
from .models import Case


class SuiteError(ValueError):
    """The suite file is invalid."""


@dataclass
class Suite:
    name: str
    version: int
    cases: list[Case]
    hash: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


def _validate_check(case_id: str, spec: Any) -> dict[str, Any]:
    if not isinstance(spec, dict) or "type" not in spec:
        raise SuiteError(f"case '{case_id}': every check needs a 'type'")
    kind = spec["type"]
    if kind not in GRADERS:
        raise SuiteError(f"case '{case_id}': unknown check type '{kind}' (known: {sorted(GRADERS)})")
    for required in REQUIRED_FIELDS[kind]:
        if required not in spec:
            raise SuiteError(f"case '{case_id}': check '{kind}' needs '{required}'")
    return spec


def load_suite(path: str | Path) -> Suite:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    if not isinstance(raw, dict) or "cases" not in raw:
        raise SuiteError("suite must be a mapping with a 'cases' list")

    cases: list[Case] = []
    seen: set[str] = set()
    for item in raw["cases"]:
        cid = item.get("id")
        if not cid:
            raise SuiteError("every case needs an 'id'")
        if cid in seen:
            raise SuiteError(f"duplicate case id '{cid}'")
        seen.add(cid)
        if "input" not in item:
            raise SuiteError(f"case '{cid}' needs an 'input'")
        checks = [_validate_check(cid, c) for c in item.get("checks", [])]
        if not checks:
            raise SuiteError(f"case '{cid}' needs at least one check")
        cases.append(
            Case(
                id=cid,
                input=item["input"],
                checks=checks,
                tags=list(item.get("tags", [])),
                critical=bool(item.get("critical", False)),
            )
        )

    canonical = json.dumps(
        [{"id": c.id, "input": c.input, "checks": c.checks, "tags": c.tags, "critical": c.critical} for c in cases],
        sort_keys=True,
        default=str,
    )
    return Suite(
        name=str(raw.get("name", Path(path).stem)),
        version=int(raw.get("version", 1)),
        cases=cases,
        hash=hashlib.sha256(canonical.encode()).hexdigest()[:16],
        meta={k: v for k, v in raw.items() if k not in {"cases"}},
    )
