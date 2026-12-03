"""Merge the per-service OpenAPI specs into one public API description for APIM import.

  python tools/merge_openapi.py            -> docs/api/openapi/public-api.yaml

Only routes the api-gateway actually exposes are kept (prefix table parsed from services/api-gateway/app/main.py);
internal routes (/internal/*, /health/*, /metrics) are dropped. Component names that collide between
services are namespaced as <Service><Name> and every $ref is rewritten.
"""
from __future__ import annotations

import copy
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC_DIR = ROOT / "docs" / "api" / "openapi"
OUT = SPEC_DIR / "public-api.yaml"
INTERNAL = re.compile(r"^/(internal|health|metrics)(/|$)")


def gateway_prefixes() -> list[str]:
    src = (ROOT / "services" / "api-gateway" / "app" / "main.py").read_text()
    return sorted(set(re.findall(r'\(\s*"(/[^"]*)"\s*,\s*S\.[A-Z_]+_URL\s*\)', src)), key=len, reverse=True)


def exposed(path: str, prefixes: list[str]) -> bool:
    return not INTERNAL.match(path) and any(path == p or path.startswith(p.rstrip("/") + "/") for p in prefixes)


def rewrite_refs(node, mapping: dict[str, str]):
    if isinstance(node, dict):
        return {k: (mapping.get(v, v) if k == "$ref" and isinstance(v, str) else rewrite_refs(v, mapping)) for k, v in node.items()}
    if isinstance(node, list):
        return [rewrite_refs(v, mapping) for v in node]
    return node


def to_oas30(node):
    """Down-convert the few OpenAPI 3.1 constructs we use so APIM (3.0 importer) accepts the document."""
    if isinstance(node, dict):
        out = {k: to_oas30(v) for k, v in node.items()}
        t = out.get("type")
        if isinstance(t, list):
            types = [x for x in t if x != "null"]
            out["type"] = types[0] if len(types) == 1 else "string"
            if "null" in t:
                out["nullable"] = True
        for key in ("oneOf", "anyOf"):
            alts = out.get(key)
            if isinstance(alts, list) and {"type": "null"} in alts:
                rest = [a for a in alts if a != {"type": "null"}]
                del out[key]
                if len(rest) == 1:
                    out.update({"allOf": rest} if "$ref" in rest[0] else rest[0])
                else:
                    out[key] = rest
                out["nullable"] = True
        for ex, bound in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
            if isinstance(out.get(ex), (int, float)) and not isinstance(out.get(ex), bool):
                out[bound] = out.pop(ex)
                out[ex] = True
        if "contentMediaType" in out:
            out.pop("contentMediaType")
            out["format"] = "binary"
        out.pop("$schema", None)
        if "const" in out:
            out["enum"] = [out.pop("const")]
        if "examples" in out and isinstance(out["examples"], list) and "type" in out:
            out["example"] = out.pop("examples")[0]
        return out
    if isinstance(node, list):
        return [to_oas30(v) for v in node]
    return node


def camel(svc: str) -> str:
    return "".join(p.capitalize() for p in svc.replace("-service", "").split("-"))


def main() -> int:
    prefixes = gateway_prefixes()
    if not prefixes:
        print("could not parse gateway route table", file=sys.stderr)
        return 1
    merged = {"openapi": "3.0.3",
              "info": {"title": "InsuraSafe Public API", "version": "1.0.0",
                       "description": "Merged from per-service specs; served by the api-gateway behind Azure API Management."},
              "servers": [{"url": "https://api.insurasafe.example"}],
              "security": [{"bearerAuth": []}],
              "paths": {}, "components": {"schemas": {}, "securitySchemes": {
                  "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}}, "tags": []}
    seen_tags: set[str] = set()
    owners: dict[str, str] = {}
    for f in sorted(SPEC_DIR.glob("*-service.yaml")):
        svc = f.stem
        spec = yaml.safe_load(f.read_text())
        comps = spec.get("components", {})
        mapping: dict[str, str] = {}
        for kind, items in comps.items():
            if kind == "securitySchemes":
                continue
            for name, body in (items or {}).items():
                target = merged["components"].setdefault(kind, {})
                new = name
                if name in target and target[name] != body:
                    new = f"{camel(svc)}{name}"
                mapping[f"#/components/{kind}/{name}"] = f"#/components/{kind}/{new}"
        for kind, items in comps.items():
            if kind == "securitySchemes":
                continue
            for name, body in (items or {}).items():
                new = mapping[f"#/components/{kind}/{name}"].rsplit("/", 1)[1]
                merged["components"][kind][new] = rewrite_refs(copy.deepcopy(body), mapping)
        for path, ops in (spec.get("paths") or {}).items():
            if not exposed(path, prefixes):
                continue
            if path in merged["paths"]:
                print(f"warning: {path} defined by {owners[path]} and {svc}; keeping {owners[path]}", file=sys.stderr)
                continue
            owners[path] = svc
            ops = rewrite_refs(copy.deepcopy(ops), mapping)
            for op in ops.values():
                if isinstance(op, dict) and "operationId" in op:
                    op["operationId"] = f"{camel(svc)}_{op['operationId']}"
            merged["paths"][path] = ops
        for t in spec.get("tags", []) or []:
            if t.get("name") not in seen_tags:
                seen_tags.add(t["name"])
                merged["tags"].append(t)
    merged = to_oas30(merged)
    OUT.write_text(yaml.safe_dump(merged, sort_keys=False, width=120))
    print(f"wrote {OUT.relative_to(ROOT)}: {len(merged['paths'])} paths, "
          f"{sum(len(v) for v in merged['components'].values())} components")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
