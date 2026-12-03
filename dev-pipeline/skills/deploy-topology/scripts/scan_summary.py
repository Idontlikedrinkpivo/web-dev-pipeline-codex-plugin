"""Render the operator's offline summary from the scanner manifest and reports."""
from collections import Counter
import json
from pathlib import Path
import sys

LEVELS = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
LANGUAGE = {"npm": "Node.js", "node-pkg": "Node.js", "python-pkg": "Python", "pip": "Python",
            "gobinary": "Go", "gomod": "Go", "jar": "Java"}

def packages(count):
    if 11 <= count % 100 <= 14:
        return "пакетов"
    return {1: "пакет", 2: "пакета", 3: "пакета", 4: "пакета"}.get(count % 10, "пакетов")

def render(folder, manifest, version):
    records = {r["image"]: r for r in manifest["records"]}
    images = manifest["expected"]
    width = max(map(len, images), default=0)
    body, files, languages = [], [], set()
    for image in images:
        record = records.get(image, {})
        try:
            if record.get("exit_code") != 0:
                raise ValueError
            filename = record["report"]
            if Path(filename).name != filename:
                raise ValueError
            report = json.loads((folder / filename).read_text())
            if report["ArtifactName"] != image:
                raise ValueError
            os_info = report.get("Metadata", {}).get("OS", {})
            details = [" ".join(filter(None, [os_info.get("Family"), os_info.get("Name")]))]
            counts, inventory, secrets = Counter(), Counter(), 0
            for target in report["Results"]:
                for finding in target.get("Vulnerabilities") or ():
                    counts[finding["Severity"]] += 1
                secrets += len(target.get("Secrets") or ())
                kind = "ОС" if target.get("Class") == "os-pkgs" else LANGUAGE.get(target.get("Type"))
                if kind and "Packages" in target:
                    inventory[kind] += len(target["Packages"] or ())
            languages.update(set(inventory) - {"ОС"})
            details.extend(f"{n} {packages(n)} {k}" for k, n in inventory.items())
            description = ", ".join(filter(None, details))
            body.append(image.ljust(width) + (f" ({description})" if description else ""))
            levels = [f"{key} {counts[key]}" for key in LEVELS]
            if counts["UNKNOWN"]:
                levels.append(f"без уровня {counts['UNKNOWN']}")
            body.append(f"  уязвимостей: {sum(counts.values())} ({', '.join(levels)}); секретов: {secrets}")
            files.append(filename)
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            body.append(f"{image} — проверка остановлена, полного отчёта нет")
    checked = " и ".join(["пакеты ОС", *sorted(languages)])
    return "\n".join([f"Проверка образов комплекта {version} — {manifest['scan_date']}",
        f"Сканер: Trivy {manifest.get('trivy_version', 'неизвестна')}, база уязвимостей от "
        f"{manifest.get('db_date', 'неизвестна')}; проверки: уязвимости ({checked}) и секреты.", "",
        *body, "", f"Полные отчёты: {', '.join(files) or 'нет'}.", ""])

def write(folder, manifest, version):
    (folder / "summary.txt").write_text(render(folder, manifest, version), encoding="utf-8")

if __name__ == "__main__":
    path, version = Path(sys.argv[1]), sys.argv[2]
    write(path, json.loads((path / "trivy-manifest.json").read_text()), version)
