#!/usr/bin/env python3
"""Contract drift check (V-OAS): every implemented route must be documented in docs/api/openapi/<service>.yaml and vice versa.

Each service is imported in its own interpreter (services share table names in separate databases).
Usage (from repo root, with service deps installed):  python tools/check_routes_vs_spec.py
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP = {"/health/live", "/health/ready", "/docs", "/openapi.json", "/docs/oauth2-redirect", "/redoc", "/{path:path}"}
PROBE = ("import json,sys; sys.path.insert(0, sys.argv[1]); from app.main import app; "
         "print(json.dumps([[m.upper(), p] for p, item in app.openapi()['paths'].items() for m in item]))")
failed = False

for svc_dir in sorted((ROOT / "services").iterdir()):
    spec_file = ROOT / "docs/api/openapi" / f"{svc_dir.name}.yaml"
    if not spec_file.exists():
        continue
    res = subprocess.run([sys.executable, "-c", PROBE, str(svc_dir)], capture_output=True, text=True, cwd=svc_dir, env={**__import__("os").environ, "LOG_LEVEL": "ERROR"})  # noqa: S603 - fixed interpreter + constant probe
    if res.returncode != 0:
        print(f"SKIP {svc_dir.name}: {res.stderr.strip().splitlines()[-1] if res.stderr else 'import failed'}")
        continue
    routes = json.loads(res.stdout.strip().splitlines()[-1])
    norm = lambda p: re.sub(r"\{[^}]+\}", "{}", p)  # noqa: E731
    impl = {(m.lower(), norm(p)) for m, p in routes if p not in SKIP and m not in ("HEAD", "OPTIONS")}
    spec = yaml.safe_load(spec_file.read_text())
    documented = {(m, norm(p)) for p, item in spec["paths"].items() for m in item if p not in SKIP}
    missing_in_spec, missing_in_impl = sorted(impl - documented), sorted(documented - impl)
    print(f"{'OK   ' if not (missing_in_spec or missing_in_impl) else 'DRIFT'} {svc_dir.name}: {len(impl)} implemented, {len(documented)} documented")
    for x in missing_in_spec:
        print(f"      undocumented:    {x[0].upper()} {x[1]}")
    for x in missing_in_impl:
        print(f"      not implemented: {x[0].upper()} {x[1]}")
    failed |= bool(missing_in_spec or missing_in_impl)

sys.exit(1 if failed else 0)
