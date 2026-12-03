"""Generate the read-only Figma collector or evaluate its saved JSON on the development machine."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys

ROLES = set("""background foreground card card-foreground popover popover-foreground muted muted-foreground
primary primary-foreground secondary secondary-foreground accent accent-foreground destructive destructive-foreground
border input ring primary-hover primary-active secondary-hover secondary-active accent-hover destructive-hover
destructive-active destructive-muted success success-muted warning warning-muted info info-muted border-strong
overlay shadow-sm shadow-md shadow-lg chart-1 chart-2 chart-3 chart-4 chart-5""".split())
LOOKS = set("default secondary outline ghost destructive destructive-outline link".split())
SIZES = set("sm md lg icon".split())
STATES = set("default hover pressed focus disabled loading".split())
INPUT = set("default hover focus error disabled readonly".split())
ISSUES = {
    "hexFill": "заливок без привязки", "hexStroke": "обводок без привязки",
    "primitiveFill": "заливок без Semantic", "primitiveStroke": "обводок без Semantic",
    "externalFill": "заливок неизвестной коллекции", "externalStroke": "обводок неизвестной коллекции",
    "unstyledText": "текстов без стиля", "defaultNames": "слоёв с именем по умолчанию",
    "nonAL": "рамок без автовёрстки", "effectNoStyle": "эффектов без стиля",
    "unstyledCanvasText": "текстов без стиля на холсте", "unboundSpace": "непривязанных отступов",
    "unboundRadius": "непривязанных радиусов", "hidden": "скрытых слоёв",
}
NOTES = {"unstyledCanvasText", "unboundSpace", "unboundRadius", "hidden"}
BINDINGS = {"primitiveFill","primitiveStroke","externalFill","externalStroke"}


def local_system(data, errors, notes):
    catalog = data["variables"]
    if not {"Primitives", "Semantic"} <= set(catalog["collections"]):
        errors.append("Нужны обе коллекции Primitives и Semantic")
    if "Semantic" in catalog["collections"]:
        if catalog["rawSemantic"]:
            errors.append("В Semantic есть цвета без прямой ссылки на примитив")
        missing = ROLES.difference(catalog["roles"])
        if missing:
            errors.append("Отсутствуют роли " + ", ".join(sorted(missing)))
    if catalog["visiblePrimitives"]:
        notes.append("Проверьте области применения примитивов цвета")
    if not all(any(name.startswith(prefix) for name in catalog["floats"]) for prefix in ("space/","radius/")):
        errors.append("Нужны числовые переменные space/* и radius/*")
    if not any(re.fullmatch(r"text-[\w-]+/(Regular|Medium|SemiBold)", name) for name in data["styles"]["text"]):
        errors.append("Нет текстовых стилей по шкале Tailwind")
    effects = data["styles"]["effects"]
    if "focus/ring" not in effects:
        errors.append("Нет стиля focus/ring для клавиатурного фокуса")
    if not {"shadow/sm","shadow/md","shadow/lg"} <= set(effects):
        notes.append("Проверьте три размера теней")
    if not data["pages"]["tokens"]:
        errors.append("Нет страницы 🎨 Tokens")
    if not data["pages"]["components"]:
        errors.append("Нет страницы 🧩 Компоненты")
    sets = {item["name"]: item for item in data["sets"]}
    if "Button" not in sets:
        errors.append("Нет набора Button")
    else:
        axes = sets["Button"]["axes"]
        if LOOKS.difference(axes.get("variant", [])) or SIZES.difference(axes.get("size", [])):
            errors.append("У Button должны быть семь вариантов и четыре размера")
        if STATES.difference(axes.get("state", [])):
            errors.append("У Button отсутствуют состояния " + ", ".join(sorted(STATES.difference(axes.get("state", [])))))
    if INPUT.difference(sets.get("Input", {}).get("axes", {}).get("state", [])):
        errors.append("Нужен набор Input со всеми шестью состояниями")
    for item in data["sets"]:
        states = item["axes"].get("state", [])
        if not item["described"]:
            notes.append(f"{item['name']} — добавьте описание, роль и ARIA")
        if "hover" in states and "focus" not in states:
            notes.append(f"{item['name']} — есть hover, отсутствует focus")
    for item in data["componentNotes"]:
        details = [f"{ISSUES.get(key, key)} — {n}" for key, n in item["issues"].items() if n]
        if details:
            notes.append(item["name"] + " — " + ", ".join(details))


def check(data, library=False, decisions=None):
    errors, notes = [], []
    if not isinstance(data, dict) or type(data.get("screenFrames")) is not int or data["screenFrames"] < 0:
        raise ValueError("Отсутствуют данные обхода слоёв")
    if decisions is not None:
        if not data.get("fileKey") or decisions["fileKey"] != data["fileKey"] or not isinstance(decisions["keep"], list):
            raise ValueError("Решения относятся к другому файлу")
    if not library:
        local_system(data, errors, notes)
        for item in data["contrast"]:
            kept = decisions and any(all(item.get(k) == decision[k] for k in ("mode", "fg", "bg", "colors", "target"))
                                     and decision.get("reason") for decision in decisions["keep"])
            result = notes if kept else errors
            label = "Сохранено по решению владельца. " if kept else ""
            result.append(label + f"Контраст {item['mode']}, {item['fg']} / {item['bg']} — "
                          f"{item['ratio']:.2f}:1 при требовании {item['target']}:1")
    if not data["pages"]["screens"] or not data["screenFrames"]:
        errors.append("Не найдена страница экранов")
    screen = data["screen"]
    for code, number in screen["issues"].items():
        if type(number) is not int or number < 0:
            raise ValueError("Некорректное число находок")
        if not number or (library and code in BINDINGS):
            continue
        line = f"На экранах {number} {ISSUES[code]}"
        screens = screen.get("affected", {}).get(code, [])
        if screens:
            line += " (" + ", ".join(screens) + ")"
        examples = screen["examples"].get(code, [])
        if examples:
            line += " — " + ", ".join(examples[:4])
        (notes if code in NOTES else errors).append(line)
    for level, messages in data["diagnostics"].items():
        for message, item in messages.items():
            if library and message != "Слой вне раздела":
                continue
            (errors if level == "errors" else notes).append(
                f"{message} ({item['count']}) — " + ", ".join(item["examples"]))
    return errors, notes


def evidence(paths):
    pieces = []
    for path in paths:
        obj = json.loads(path.read_text())
        if isinstance(obj, str):
            obj = json.loads(obj)
        if "part" not in obj:
            if len(paths) != 1:
                raise ValueError("Смешаны целый отчёт и отдельные части")
            return obj
        pieces.append(obj)
    pieces.sort(key=lambda p: p["part"])
    total = pieces[0]["total"]
    if not all(p["total"] == total and p["fingerprint"] == pieces[0]["fingerprint"] for p in pieces):
        raise ValueError("Между чтениями файл изменился. Повторите аудит")
    if len(pieces) != total or any(p["part"] != i for i, p in enumerate(pieces, 1)):
        raise ValueError(f"Для проверки нужны все части с 1 по {total}")
    payload = "".join(p["payload"] for p in pieces)
    fingerprint = 2166136261
    for (unit,) in struct.iter_unpack("<H", payload.encode("utf-16-le")):
        fingerprint = ((fingerprint ^ unit) * 16777619) & 0xffffffff
    if fingerprint != pieces[0]["fingerprint"]:
        raise ValueError("Контрольная сумма не совпала. Соберите части повторно")
    return json.loads(payload)


def page_id(value):
    if not re.fullmatch(r"\d+[:-]\d+", value):
        raise argparse.ArgumentTypeError("укажите nodeId страницы, например 50921:90")
    return value.replace("-", ":")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Проверка дизайн-системы Figma")
    modes = parser.add_subparsers(dest="mode", required=True)
    collect = modes.add_parser("js", help="вывести код проверки только на чтение")
    collect.add_argument("--screens", type=lambda s: [page_id(v.strip()) for v in s.split(",")])
    collect.add_argument("--components", type=page_id)
    collect.add_argument("--tokens", type=page_id)
    collect.add_argument("--part", type=int, default=1, help="номер части большого результата")
    collect.add_argument("--file-key", help="ключ проверяемого файла")
    inspect = modes.add_parser("check", help="проверить сохранённый результат")
    inspect.add_argument("file", type=Path, nargs="+")
    inspect.add_argument("--library", action="store_true")
    inspect.add_argument("--decisions", type=Path, help="согласованные исключения по контрасту для этого файла")
    args = parser.parse_args(argv)
    if args.mode == "js":
        selection = {k: getattr(args, k) for k in ("screens","components","tokens")}
        if args.part < 1:
            parser.error("номер части должен быть положительным")
        selection["part"] = args.part
        selection["fileKey"] = args.file_key
        print("const selection = " + json.dumps(selection) + ";")
        print(Path(__file__).with_name("inspect_figma.js").read_text())
        return 0
    try:
        data = evidence(args.file)
        decisions = json.loads(args.decisions.read_text()) if args.decisions else None
        errors, notes = check(data, args.library, decisions)
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        print(f"Не удалось прочитать результат проверки Figma: {exc}", file=sys.stderr)
        return 2
    for title, items in (("Ошибки", errors), ("Замечания", notes)):
        print(f"{title} ({len(items)})")
        for item in items:
            print("  • " + item)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
