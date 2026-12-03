#!/bin/sh
# Only the release copy may contain the operator-supplied bootstrap administrators.
set -eu
exec python3 - "$@" <<'PY'
import os
from pathlib import Path
import re
import sys
import tempfile

def fill(kit, root, key):
    kit = kit.resolve()
    if not kit.is_relative_to((root / "release").resolve()) or not re.fullmatch("[A-Z][A-Z0-9_]*", key):
        raise ValueError("укажите файл внутри release/ и имя переменной схемы")
    source = key
    raw = os.environ.get(key, "").strip()
    if not raw:
        source = ".env.dev.local"
        local = root / source
        for line in local.read_text().splitlines() if local.is_file() else ():
            match = re.fullmatch(r"(?:export\s+)?" + key + r"\s*=\s*(.*)", line.strip())
            if match:
                raw = match[1].strip()
    if raw[:1] in {'"', "'"} and raw[-1:] == raw[:1]:
        raw = raw[1:-1]
    admins = [item.strip() for item in raw.split(",")] if raw.strip() else []
    if any(not re.fullmatch(r"[^\s,@'\x22#=]+@[^\s,@'\x22#=]+", item) for item in admins):
        raise ValueError("проверьте формат списка администраторов")
    if admins:
        data = kit.read_bytes().decode()
        note = "# Администраторы взяты со стенда dev. Проверьте список перед запуском.\n"
        line = (note if source == ".env.dev.local" else "") + key + "=" + ",".join(admins)
        data, count = re.subn(r"(?m)^(?:" + re.escape(note) + r")?" + key + r"=[^\r\n]*$", lambda _: line, data)
        if count != 1:
            raise ValueError("в комплекте требуется одна строка переменной администраторов")
        with tempfile.NamedTemporaryFile(dir=kit.parent, delete=False) as temp:
            temp.write(data.encode())
        os.replace(temp.name, kit)
    print(f"admins: {len(admins)} from {source if admins else '—'}")

try:
    fill(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "ADMIN_EMAILS")
except (IndexError, ValueError, OSError):
    sys.exit("Не удалось заполнить администраторов в файле комплекта")
PY
