"""Regressions for repeat release, portable scan evidence and operator hand-over."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_image_acceptance import module, SKILLS, upgrade

DEPLOY = SKILLS / "deploy-topology"
CHECK = module("kit_checker", DEPLOY / "scripts/deploy_check.py")
CLOSE = SKILLS / "pipeline/scripts/close_iteration.py"

class ReleaseKit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        self.kit = self.root / "release/1.0.0"
        self.kit.mkdir(parents=True)
        self.build = self.scripts / "build-images.sh"
        self.build.write_text("#!/bin/sh\n")
        self.plan = self.root / "documentation/plans/1.0.0"
        self.plan.mkdir(parents=True)

    def test_close_checks_the_current_release_only(self):
        def ok():
            res = subprocess.run([sys.executable, CLOSE, self.root, "--version", "1.0.0"], capture_output=True, text=True)
            self.assertIn("0 релиз", res.stdout, res.stderr)
            return "✅ 0 релиз" in res.stdout
        old = self.kit.with_name("0.9.0")
        (old / "scan").mkdir(parents=True)
        (old / "web.tar").write_bytes(b"x")
        (old / "scan/trivy-frontend.json").write_text("{}")
        self.assertFalse(ok())
        (self.kit / "web.tar").write_bytes(b"x")
        (self.kit / "scan").mkdir()
        (self.kit / "scan/trivy-manifest.json").write_text("{}")
        self.assertFalse(ok())
        report = self.kit / "scan/trivy-backend.json"
        report.write_text('{"Results":[]}')
        self.assertTrue(ok())
        report.unlink()
        (self.plan / "summary.md").write_text("| Релиз | комплект | не собирался — не нужен | ответ |")
        self.assertTrue(ok())

    def test_builder_and_project_local_scan(self):
        errors = []
        CHECK.check_builder(self.root, errors)
        self.assertTrue(any("сканера" in e for e in errors))
        self.build.write_text('test "${SKIP_SCAN:-0}" = 1 && echo "скан пропущен" && exit 0\n'
                              'exec python3 scripts/trivy_images.py --out release/1.0.0/scan "$@"\n')
        for file in ("scan_summary.py", "trivy_images.py"):
            shutil.copy(DEPLOY / "scripts" / file, self.scripts)
        shutil.copy(SKILLS / "security-audit/scripts/trivy_reports.py", self.scripts)
        errors.clear()
        CHECK.check_builder(self.root, errors)
        self.assertEqual(errors, [])
        fake = self.scripts / "docker"
        fake.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["image","inspect"]:
    print('[{"Id":"sha256:abcd"}]')
elif "version" in args:
    print('{"Version":"1.2","VulnerabilityDB":{"UpdatedAt":"2026-11-01T01:02:03Z"}}')
elif os.environ.get("BREAK") and args[-1].startswith("kit-frontend"):
    sys.exit(7)
else:
    assert "--list-all-pkgs" in args and "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL" in args
    print(json.dumps({"ArtifactName":args[-1],"ArtifactType":"container_image","ArtifactID":"sha256:abcd",
        "SchemaVersion":2,"Metadata":{"OS":{"Family":"alpine","Name":"3"}},
        "Results":[{"Target":"os","Class":"os-pkgs","Packages":[{"Name":"demo"}],
        "Vulnerabilities":[{"Severity":os.getenv("LEVEL","HIGH"),"VulnerabilityID":"TEST-1","PkgName":"pkg"}]}]}))
""")
        fake.chmod(0o700)
        env = dict(os.environ, PATH=str(self.scripts) + os.pathsep + os.environ["PATH"])
        def build(**options):
            return subprocess.run(["sh", self.build, "kit-backend:v1", "kit-frontend:v1"],
                                  cwd=self.root, env=env | options, text=True, capture_output=True)
        self.assertIn("скан пропущен", build(SKIP_SCAN="1").stdout)
        for options, code in (({}, 0), ({"LEVEL":"CRITICAL"}, 2), ({"BREAK":"1"}, 1)):
            with self.subTest(options=options):
                run = build(**options)
                self.assertEqual(run.returncode, code, run.stderr)
                folder = self.kit / "scan"
                summary = (folder / "summary.txt").read_text()
                self.assertIn("Проверка образов комплекта 1.0.0", summary)
                self.assertIn("1 пакет ОС", summary)
                self.assertIn("2026-11-01 01:02 UTC", summary)
                if code == 1:
                    self.assertIn("kit-frontend:v1 — проверка остановлена", summary)
                else:
                    self.assertIn("trivy-backend.json, trivy-frontend.json", summary)
                    self.assertIn(("CRITICAL 1" if code == 2 else "HIGH 1"), summary)
                shutil.rmtree(folder)

    def test_bootstrap_admins_only_in_kit(self):
        (self.root / "deploy").mkdir()
        source = self.root / "deploy/prod.env.example"
        source.write_text("# Администраторы\nADMIN_EMAILS=\n# Порт\nPORT=8000\n")
        kit = self.kit / source.name
        local = self.root / ".env.dev.local"
        helper = self.scripts / "fill-kit-env.sh"
        shutil.copy(DEPLOY / "assets/fill-kit-env.sh", helper)
        self.build.write_text("sh scripts/fill-kit-env.sh")
        for direct, fallback, count, origin in (("one@test.invalid","two@test.invalid",1,"ADMIN_EMAILS"),
                                               ("","a@test.invalid, b@test.invalid",2,".env.dev.local"),("","",0,"—")):
            kit.write_bytes(source.read_bytes())
            local.write_text(f'ADMIN_EMAILS="{fallback}"\n')
            result = subprocess.run(["sh", helper, kit, self.root], env=dict(os.environ, ADMIN_EMAILS=direct),
                                    text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.strip(), f"admins: {count} from {origin}")
            self.assertNotIn("@", result.stderr)
            if count:
                self.assertIn((direct or fallback.replace(" ", "")), kit.read_text())
            self.assertEqual("стенда dev" in kit.read_text(), origin == ".env.dev.local")
            errors = []
            CHECK.check_kit_env(source, kit, self.build.read_text(), errors)
            self.assertEqual(errors, [])
        kit.write_text(source.read_text().replace("8000", "9000"))
        CHECK.check_kit_env(source, kit, self.build.read_text(), errors)
        self.assertTrue(errors)
        self.assertNotIn("@", source.read_text())

    def test_operator_docs_schema_and_secret_hook(self):
        reference = (DEPLOY / "references/deploy-doc.md").read_text().split("````markdown")[1].split("````")[0]
        errors = []
        CHECK.check_deploy_doc(reference.replace("<версия>", "1.0.0"), "1.0.0", True, errors)
        self.assertEqual(errors, [])
        CHECK.check_deploy_doc("старое описание", "1.0.0", True, errors)
        self.assertGreaterEqual(len(errors), 6)
        for name in ("typescript","python"):
            template = (DEPLOY / f"references/env-doc-{name}.md").read_text()
            for key in ("BACKEND_SERVICE","BACKEND_PROTOCOL","SECURE_MODE",".svc.cluster.local:","[required]"):
                self.assertIn(key, template)
        hook = SKILLS.parent / "hooks/secret_scan.py"
        fake = "sk_live_" + "a" * 24
        result = subprocess.check_output([sys.executable, hook], input=json.dumps({"prompt": fake}), text=True)
        self.assertIn("config schema", result)
        self.assertIn(".env.<stand>.local", result)
        self.assertNotIn(fake, result)

    def test_upgrade_rows_only_on_affected_projects(self):
        changes = {r["id"]: r for r in json.loads(upgrade.CHANGES.read_text())}
        for key in ("build-scans-images","scan-summary"):
            row = changes[key]
            self.assertTrue(upgrade.holds(self.root, row["applies"]))
            self.assertTrue(upgrade.holds(self.root, row["behind"]))
        self.assertFalse(upgrade.holds(self.root, changes["kit-admins"]["applies"]))
        cfg = self.root / "frontend/nginx/templates"
        cfg.mkdir(parents=True)
        row = changes["frontend-network-from-env"]
        for name in ("upstream", "default"):
            (cfg / f"{name}.conf.template").write_text("old")
        self.assertTrue(upgrade.holds(self.root,row["behind"]))
        for f in cfg.iterdir():
            shutil.copy(DEPLOY / "assets/nginx/templates" / f.name, f)
        self.assertFalse(upgrade.holds(self.root,row["behind"]))
        self.assertIn("env-schema", changes["schema-env-two-stands"]["aliases"])
