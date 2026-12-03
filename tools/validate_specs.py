#!/usr/bin/env python3
"""Spec gate (V-OAS): validate every OpenAPI 3.1 file and the AsyncAPI catalog.

Checks
  1. openapi-spec-validator (OpenAPI 3.1 schema) per service file
  2. operationId uniqueness across the platform
  3. every local $ref resolves (OpenAPI + AsyncAPI)
  4. every event in the AsyncAPI catalog appears in docs/specs/03-event-architecture.md
Exit code != 0 on any failure.  Usage: python tools/validate_specs.py
"""
from __future__ import annotations

import pathlib
import sys

import yaml
from openapi_spec_validator import validate

ROOT = pathlib.Path(__file__).resolve().parents[1]
errors: list[str] = []


def walk_refs(node, root, fname):
    if isinstance(node, dict):
        r = node.get("$ref")
        if isinstance(r, str) and r.startswith("#/"):
            cur = root
            for part in r[2:].split("/"):
                if not isinstance(cur, dict) or part not in cur:
                    errors.append(f"{fname}: unresolved $ref {r}")
                    break
                cur = cur[part]
        for v in node.values():
            walk_refs(v, root, fname)
    elif isinstance(node, list):
        for v in node:
            walk_refs(v, root, fname)


op_ids: dict[str, str] = {}
files = sorted((ROOT / "docs/api/openapi").glob("*.yaml"))
for f in files:
    doc = yaml.safe_load(f.read_text())
    try:
        validate(doc)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{f.name}: {str(exc).splitlines()[0]}")
    walk_refs(doc, doc, f.name)
    for item in doc["paths"].values():
        for op in item.values():
            oid = op["operationId"]
            if oid in op_ids:
                errors.append(f"duplicate operationId {oid} in {f.name} and {op_ids[oid]}")
            op_ids[oid] = f.name

aa_path = ROOT / "docs/api/asyncapi/asyncapi.yaml"
aa = yaml.safe_load(aa_path.read_text())
if aa.get("asyncapi") != "3.0.0":
    errors.append("asyncapi.yaml: version must be 3.0.0")
walk_refs(aa, aa, "asyncapi.yaml")
spec_text = (ROOT / "docs/specs/03-event-architecture.md").read_text()
for m in aa["components"]["messages"].values():
    short = m["title"].removeprefix("insurasafe.")
    stem = short.rsplit(".", 2)[0]
    if short not in spec_text and stem not in spec_text:
        errors.append(f"event {short} missing from 03-event-architecture.md")

print(f"OpenAPI files: {len(files)}, operations: {len(op_ids)}, events: {len(aa['components']['messages'])}")
if errors:
    print("FAILED:\n  " + "\n  ".join(errors))
    sys.exit(1)
print("All specs valid ✔")
