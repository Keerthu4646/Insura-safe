#!/usr/bin/env python3
"""Render the Helm charts into plain Kubernetes manifests (kubernetes/manifests/<env>/) and validate them.

Uses `helm template` when available, otherwise the bundled dependency-free renderer (tools/helmlite, Go stdlib only).
Values precedence (lowest -> highest): chart values.yaml, values/<env>.yaml, values/<service>.yaml, then ${PLACEHOLDER}
substitution from the environment (defaults below are illustrative; the pipeline injects Terraform outputs).

Usage: python tools/render_manifests.py [--env dev] [--validate]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
HELM = ROOT / "kubernetes/helm"
SERVICES = sorted(p.stem for p in (HELM / "values").glob("*-service.yaml")) + ["api-gateway"]
DEFAULTS = {"AZURE_TENANT_ID": "00000000-0000-0000-0000-000000000000", "IMAGE_TAG": "2.0.0", "ACR": "acrinsurasafedev.azurecr.io",
            "PUBLIC_API_BASE_URL": "https://api.insurasafe.example"}


def merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def subst(text: str, env: str) -> str:
    def rep(m: re.Match[str]) -> str:
        key = m.group(1)
        if key.endswith("_CLIENT_ID"):
            return os.environ.get(key, "11111111-1111-1111-1111-111111111111")
        return os.environ.get(key, DEFAULTS.get(key, m.group(0)))
    text = re.sub(r"\$\{([A-Z0-9_]+)\}", rep, text)
    if env != "dev":
        text = text.replace("-dev.", f"-{env}.").replace("insurasafedev", f"insurasafe{env}").replace("APP_ENV: dev", f"APP_ENV: {env}")
    return text


# Dev tooling only: commands and paths below are fixed by this script, never user input.
TOOLS_BIN = pathlib.Path(os.environ.get("INSURASAFE_TOOLS_BIN", str(pathlib.Path.home() / ".local" / "bin")))


def render(chart: pathlib.Path, values: dict, release: str) -> str:
    with tempfile.TemporaryDirectory() as td:
        if shutil.which("helm"):
            vf = pathlib.Path(td) / "v.yaml"
            vf.write_text(yaml.safe_dump(values))
            return subprocess.run(["helm", "template", release, str(chart), "-f", str(vf), "-n", "insurasafe"], check=True, capture_output=True, text=True).stdout  # noqa: S603,S607
        vf = pathlib.Path(td) / "v.json"
        vf.write_text(json.dumps(values))
        binary = shutil.which("helmlite") or str(TOOLS_BIN / "helmlite")
        if not pathlib.Path(binary).exists():
            subprocess.run(["go", "build", "-o", binary, "."], cwd=ROOT / "tools/helmlite", check=True, env={**os.environ, "GOFLAGS": "-mod=mod", "GOPROXY": "off"})  # noqa: S603,S607
        return subprocess.run([binary, str(chart), str(vf), release], check=True, capture_output=True, text=True).stdout  # noqa: S603,S607


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="all")
    ap.add_argument("--validate", action="store_true")
    a = ap.parse_args()
    envs = ["dev", "prod"] if a.env == "all" else [a.env]
    chart_defaults = yaml.safe_load((HELM / "insurasafe-service/values.yaml").read_text())
    for env in envs:
        out_dir = ROOT / "kubernetes/manifests" / env
        out_dir.mkdir(parents=True, exist_ok=True)
        env_vals = yaml.safe_load(subst((HELM / "values" / f"{env}.yaml").read_text(), env))
        for svc in SERVICES:
            svc_vals = yaml.safe_load(subst((HELM / "values" / f"{svc}.yaml").read_text(), env))
            vals = merge(merge(chart_defaults, env_vals), svc_vals)
            (out_dir / f"{svc}.yaml").write_text(f"# Rendered from kubernetes/helm/insurasafe-service ({env}). Do not edit; edit the chart/values.\n"
                                                 + render(HELM / "insurasafe-service", vals, svc))
        fe = yaml.safe_load((HELM / "insurasafe-frontend/values.yaml").read_text())
        fe["image"]["tag"] = DEFAULTS["IMAGE_TAG"]
        if env == "prod":
            fe["replicas"] = 3
        (out_dir / "frontend.yaml").write_text(f"# Rendered from kubernetes/helm/insurasafe-frontend ({env}).\n" + render(HELM / "insurasafe-frontend", fe, "frontend"))
        print(f"rendered {len(SERVICES) + 1} releases -> {out_dir.relative_to(ROOT)}")
    if a.validate:
        kc = shutil.which("kubeconform") or str(TOOLS_BIN / "kubeconform")
        files = [str(p) for p in (ROOT / "kubernetes/manifests").rglob("*.yaml")]
        r = subprocess.run([kc, "-strict", "-summary", "-ignore-missing-schemas", "-kubernetes-version", "1.30.0", *files], capture_output=True, text=True)  # noqa: S603,S607
        print(r.stdout.strip() or r.stderr.strip())
        sys.exit(r.returncode)


if __name__ == "__main__":
    main()
