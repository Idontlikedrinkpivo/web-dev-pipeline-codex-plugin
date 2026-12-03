#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check the container files and the release folder against deploy-topology → Before you finish — what code can
decide, so the stage closes on facts.

    python3 deploy_check.py [<project dir>] [--version <v>]

  compose     test and dev files exist. The test stand proves hardening and readiness.
  images      each built stage has a non-root numeric USER and an isolated build context.
  env         the project's own env:check compares all three public artifacts with the runtime schema.
  release     release/<version>/ (the given version, else the newest) holds a .tar, DEPLOY.md, prod.env.example and
              one openapi.yaml; every file name DEPLOY.md cites in backticks is in that folder.

Exit 0 — clean; 1 — a line per problem. Run at deploy-topology's close (Before you finish). A parser of the compose
shape this skill writes, not of all YAML: an unusual layout it cannot read is reported, never passed silently.
Standard library only.
"""
from __future__ import annotations

import json
import re
import subprocess
import fnmatch
import importlib.util
import sys
from pathlib import Path

def services(text: str) -> dict[str, str]:
    """service name -> its block, from the top-level `services:` map (two-space indent, as this skill writes)."""
    m = re.search(r"^services:\s*\n(.*?)(?=^\S|\Z)", text, re.M | re.S)
    if not m:
        return {}
    out, name, buf = {}, None, []
    for line in m.group(1).splitlines():
        head = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", line)
        if head:
            if name:
                out[name] = "\n".join(buf)
            name, buf = head.group(1), []
        elif name:
            buf.append(line)
    if name:
        out[name] = "\n".join(buf)
    return out


def key_block(block: str, key: str) -> str:
    """The value of `key:` in a service block — inline, or the lines indented under it."""
    m = re.search(rf"^    {key}:(.*)$", block, re.M)
    if not m:
        return ""
    lines = [m.group(1)]
    for line in block[m.end():].splitlines()[1:]:
        if line.startswith("      ") or not line.strip() or line.strip().startswith("#"):
            lines.append(line)
        else:
            break
    return "\n".join(lines)


def check_compose(root: Path, out: list) -> list[tuple[str, str, str]]:
    builds = []
    if (root / "docker-compose.prod.yml").is_file():
        out.append("docker-compose.prod.yml: устаревший стенд — проверьте переход через upgrade-code")
    for env in ("dev", "test"):
        f = root / f"docker-compose.{env}.yml"
        if not f.exists():
            out.append(f"{f.name}: нет файла — нужны два стенда: test и dev")
            continue
        svc = services(f.read_text(encoding="utf-8", errors="replace"))
        if not svc:
            out.append(f"{f.name}: не нашёл блок services — проверьте вручную")
            continue
        for name, block in svc.items():
            build = key_block(block, "build")
            if build:
                ctx = re.search(r"context:\s*([^\s#]+)", build)
                dockerfile = re.search(r"dockerfile:\s*([^\s#]+)", build)
                target = re.search(r"target:\s*([^\s#]+)", build)
                inline = build.split("\n")[0].strip()
                context = ctx.group(1) if ctx else (inline or ".")
                builds.append((context, dockerfile.group(1) if dockerfile else "Dockerfile",
                               target.group(1) if target else ""))
            if env == "test" and build:
                if not re.search(r"^\s*true\s*$", key_block(block, "read_only"), re.M) and "true" not in key_block(block, "read_only"):
                    out.append(f"{f.name}: сервис {name} — нет read_only: true")
                if "/tmp" not in key_block(block, "tmpfs"):
                    out.append(f"{f.name}: сервис {name} — /tmp не смонтирован как tmpfs")
                if "ALL" not in key_block(block, "cap_drop"):
                    out.append(f"{f.name}: сервис {name} — нет cap_drop: [ALL]")
                if "no-new-privileges" not in key_block(block, "security_opt"):
                    out.append(f"{f.name}: сервис {name} — нет security_opt no-new-privileges")
            if env == "test" and name == "backend" and "/health/ready" not in key_block(block, "healthcheck"):
                out.append(f"{f.name}: у backend нет healthcheck на /health/ready")
    return builds


def check_images(root: Path, builds: list, out: list) -> None:
    seen, seen_ctx = set(), set()
    for context, dockerfile, target in builds:
        ctx = (root / context).resolve()
        df = (ctx / dockerfile).resolve()
        if (df, target) in seen:
            continue
        seen.add((df, target))
        rel = df.relative_to(root.resolve()) if df.is_relative_to(root.resolve()) else df
        if not df.exists():
            out.append(f"{rel}: Dockerfile, который собирает compose, не найден")
            continue
        if not (ctx / ".dockerignore").exists() and ctx not in seen_ctx:
            seen_ctx.add(ctx)
            out.append(f"{ctx.relative_to(root.resolve()) if ctx != root.resolve() else '.'}: нет .dockerignore в "
                       "контексте сборки")
        if (ctx / ".dockerignore").exists():
            rules = [line.strip() for line in (ctx / ".dockerignore").read_text().splitlines()
                     if line.strip() and not line.lstrip().startswith("#")]
            for sample in (".env", ".env.example", "nested/.env.prod", "Dockerfile", "docker-compose.test.yml",
                           ".git/config", "tests/example.py", "src/unit.test.ts", "secret.pem", "secret.key"):
                excluded = False
                for rule in rules:
                    negated = rule.startswith("!")
                    pattern = rule.lstrip("!").strip("/")
                    variants = [pattern, pattern + "/**"]
                    if pattern.startswith("**/"): variants += [v[3:] for v in variants]
                    if any(fnmatch.fnmatchcase(sample, v) for v in variants): excluded = not negated
                if not excluded: out.append(f"{ctx}: .dockerignore permits {sample}")
        stages = re.split(r"(?im)^FROM\s+", df.read_text(encoding="utf-8", errors="replace"))[1:]
        chosen = None
        for st in stages:
            name = re.match(r"\S+(?:\s+AS\s+(\S+))?", st, re.I)
            if target and name and name.group(1) and name.group(1).lower() == target.lower():
                chosen = st
        chosen = chosen or (stages[-1] if stages else "")
        chosen = re.sub(r"\\\n\s*", " ", chosen)
        for variable in ("APP_VERSION", "CI_COMMIT_SHORT_SHA"):
            if not re.search(rf"(?im)^ENV\s+[^\n]*\b{variable}=", chosen):
                out.append(f"{rel}: missing runtime ENV {variable}")
        users = re.findall(r"(?im)^USER\s+(\S+)", chosen)
        user = users[-1].split(":")[0] if users else ""
        label = f"{rel}{' → ' + target if target else ''}"
        if not user:
            out.append(f"{label}: в стадии нет USER — контейнер запустится от root")
        elif not user.isdigit():
            out.append(f"{label}: USER {user} — нужен числовой uid, чтобы рантайм проверил «не root»")
        elif user == "0":
            out.append(f"{label}: USER 0 — это root")


def check_env(root: Path, out: list) -> None:
    """Use the same read-only entry point as the project's build and CI."""
    try:
        for package in (root / "backend/package.json", root / "package.json"):
            if not package.is_file():
                continue
            manifest = json.loads(package.read_text(encoding="utf-8"))
            scripts = manifest.get("scripts", {}) if isinstance(manifest, dict) else None
            if not isinstance(scripts, dict):
                raise ValueError(f"{package}: invalid npm manifest")
            if scripts.get("env:check"):
                command, cwd = ["npm", "run", "env:check"], package.parent
                break
        else:
            if not (root / "scripts/env_doc.py").is_file():
                out.append("env:check: нет команды проекта или scripts/env_doc.py")
                return
            interpreter = root / ".venv/bin/python"
            command = [str(interpreter) if interpreter.is_file() else sys.executable, "scripts/env_doc.py", "--check"]
            cwd = root
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    except (OSError, ValueError) as exc:
        out.append(f"env:check: {exc}")
        return
    if result.returncode:
        detail = (result.stdout + result.stderr).strip()
        out.append(f"env:check (exit {result.returncode}): {detail}")


def check_builder(root, out):
    scripts = root / "scripts"
    build = scripts / "build-images.sh"
    lines = build.read_text().splitlines() if build.is_file() else []
    active = "\n".join(line for line in lines if not line.lstrip().startswith("#")).strip()
    if not re.search(r"(?m)^\s*(?:exec\s+)?python3\s+[\"']?[^\s]*trivy_images\.py[\"']?\s+--out\b", active):
        out.append("scripts/build-images.sh: нужен вызов сканера после сборки")
    for helper in ("trivy_images.py", "trivy_reports.py", "scan_summary.py"):
        if not (scripts / helper).is_file():
            out.append(f"scripts/{helper}: не установлен для автономной сборки")
    if "SKIP_SCAN" not in active or not re.search(r"(?i)скан[^\n]*пропущ|пропущ[^\n]*скан", active):
        out.append("scripts/build-images.sh: пропуск SKIP_SCAN=1 должен выводить предупреждение")
    return active


def check_kit_env(source, kit, build, out):
    if not source.is_file() or not kit.is_file():
        out.append("Нет исходного или поставляемого prod.env.example")
        return
    base = source.read_bytes().decode()
    actual = kit.read_bytes().decode()
    # Only the configured bootstrap list may differ from the public schema render.
    admin = re.search(r"(?m)^([A-Z_]*(?:ADMIN[A-Z_]*EMAIL|EMAIL[A-Z_]*ADMIN)[A-Z_]*)=", base)
    if admin:
        key = admin[1]
        if "fill-kit-env.sh" not in build or not (source.parents[1] / "scripts/fill-kit-env.sh").is_file():
            out.append("Сборка должна запускать scripts/fill-kit-env.sh для списка администраторов")
        expected = re.search(rf"(?m)^{key}=.*$", base)[0]
        note = "# Администраторы взяты со стенда dev. Проверьте список перед запуском.\n"
        actual = re.sub(rf"(?m)^(?:{re.escape(note)})?{key}=[^\n]*$", lambda _: expected, actual)
    if actual != base:
        out.append("prod.env.example: расхождение с результатом env:doc")
    check_descriptions(source, base, out)


def check_descriptions(path, text, out):
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"([A-Z][A-Z0-9_]*)=", line)
        if not match:
            continue
        name = match[1]
        comment = lines[index - 1][2:] if index and lines[index - 1].startswith("# ") else ""
        if not comment or comment.startswith("====="):
            out.append(f"{path.name}: у {name} нет описания")
            continue
        purpose = re.sub(r"^(?:\[(?:required|secret)\] )+", "", comment)
        if purpose[:1].islower():
            out.append(f"{path.name}: описание {name} должно начинаться с заглавной")
        if path.name == 'prod.env.example' and name in {"BACKEND_SERVICE", "BACKEND_PROTOCOL", "SECURE_MODE"} and "[required]" not in comment:
            out.append(f"prod.env.example: у {name} нет [required]")
        if name == "BACKEND_SERVICE" and ".svc.cluster.local:" not in purpose:
            out.append("prod.env.example: укажите полное имя сервиса Kubernetes с портом")


def check_deploy_doc(text, version, frontend, out):
    for term in ("build/", "scan/", "### Состав комплекта и проверки образов", "trivy image",
                 "## Что изменилось для развёртывания", "scan/summary.txt"):
        if term not in text:
            out.append(f"DEPLOY.md: отсутствует «{term}»")
    if not re.search(rf"(?m)^### С \S+ на {re.escape(version)}\s*$", text):
        out.append("DEPLOY.md: укажите переход с предыдущей версии на текущую")
    if frontend and not (".svc.cluster.local:" in text and re.search(r"8080[^\n]*/health/ready|/health/ready[^\n]*8080", text)):
        out.append("DEPLOY.md: укажите адрес BACKEND_SERVICE и проверку /health/ready через frontend:8080")


def check_release(root: Path, version: str | None, out: list) -> None:
    build = check_builder(root, out)
    rel = root / "release"
    if not rel.is_dir():
        out.append("release/: нет папки релиза — её собирает scripts/build-images.sh")
        return
    vs = sorted((p.name for p in rel.iterdir() if p.is_dir() and re.fullmatch(r"\d+(\.\d+)*", p.name)),
                key=lambda v: [int(x) for x in v.split(".")])
    v = version or (vs[-1] if vs else None)
    folder = rel / v if v else None
    if not folder or not folder.is_dir():
        out.append(f"release/{v or '<версия>'}: нет папки")
        return
    names = {p.name for p in folder.iterdir()}
    if not any(n.endswith(".tar") for n in names):
        out.append(f"release/{v}: нет архива образов .tar")
    for need in ("DEPLOY.md", "openapi.yaml"):
        if need not in names:
            out.append(f"release/{v}: нет {need}")
    kit_env = folder / "prod.env.example"
    source_env = root / "deploy/prod.env.example"
    check_kit_env(source_env, kit_env, build, out)
    dockerfiles = list((folder / "build").glob("*/Dockerfile"))
    if not dockerfiles or any(not df.with_name(".dockerignore").is_file() for df in dockerfiles):
        out.append(f"release/{v}/build: Dockerfiles and matching .dockerignore required")
    manifest = folder / "scan/trivy-manifest.json"
    try:
        module_spec = importlib.util.spec_from_file_location("image_scan", Path(__file__).with_name("trivy_images.py"))
        module = importlib.util.module_from_spec(module_spec); module_spec.loader.exec_module(module)
        data = module.evidence.read_object(manifest)
        expected = {f"trivy-{df.parent.name}.json" for df in dockerfiles}
        if expected != {record["report"] for record in data["records"]}:
            out.append(f"release/{v}/scan: состав отчётов расходится с образами в build/")
        if manifest.with_name("summary.txt").read_text() != module.summary.render(manifest.parent, data, v):
            out.append(f"release/{v}/scan/summary.txt: итог расходится с отчётами")
        risk = manifest.with_name("accepted-risks.json")
        if module.gate(manifest, risk if risk.is_file() else None):
            out.append(f"release/{v}/scan: blocked security findings")
    except (OSError, ValueError, KeyError, TypeError):
        out.append(f"release/{v}/scan: incomplete scan evidence")
    deploy = folder / "DEPLOY.md"
    if deploy.exists():
        check_deploy_doc(deploy.read_text(), v, (folder / 'build/frontend').is_dir(), out)
        cited = set(re.findall(r"`([\w.-]+\.(?:yml|yaml|tar|sh|example|json))`", deploy.read_text(encoding="utf-8")))
        for n in sorted(cited - names):
            if not (root / n).exists() or n.startswith(("docker-compose.", ".env")):
                out.append(f"release/{v}/DEPLOY.md: называет `{n}`, а в папке релиза его нет")


def main() -> None:
    args = sys.argv[1:]
    root = Path(next((a for a in args if not a.startswith("--") and Path(a).is_dir()), ".")).resolve()
    version = args[args.index("--version") + 1] if "--version" in args else None
    out: list[str] = []
    builds = check_compose(root, out)
    check_images(root, builds, out)
    preflight_spec = importlib.util.spec_from_file_location("image_preflight", Path(__file__).with_name("image_preflight.py"))
    preflight = importlib.util.module_from_spec(preflight_spec)
    preflight_spec.loader.exec_module(preflight)
    for context, filename, _ in builds:
        dockerfile = root / context / filename
        if dockerfile.is_file() and re.search(r"127\.0\.0\.11|(?im:^\s*ENV\s+[^\n]*(?:BACKEND_SERVICE|NGINX_LOCAL_RESOLVERS)=\S+)", dockerfile.read_text()):
            out.append(f"{dockerfile}: образ фиксирует адрес среды развёртывания")
    for config in root.glob("**/nginx/**/*.conf*"):
        if any(part in {"node_modules", ".git", "release"} for part in config.parts): continue
        text = config.read_text(errors="replace")
        out.extend(f'{config}: {error}' for error in preflight.nginx_problems(config.name, text))
        if any(value in text for value in ("$http_authorization", "$http_cookie", "$request_uri")) and "log_format" in text:
            out.append(f"{config}: credential/query data in log format")
    check_release(root, version, out)
    local_example = root / '.env.example'
    if local_example.is_file():
        check_descriptions(local_example, local_example.read_text(), out)
    check_env(root, out)
    for line in out:
        print("✗", line)
    print(f"deploy_check: сборок {len(set(builds))}, проблем {len(out)}")
    sys.exit(1 if out else 0)


if __name__ == "__main__":
    main()
