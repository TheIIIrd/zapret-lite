#!/usr/bin/env python3
"""
Конвертер стратегий flowseal (.bat для winws2) в фрагменты конфигов
апстримного zapret2 (формат NFQWS2_OPT / NFQWS2_PORTS_*).

Запускается в CI, в рантайме не участвует.

Использование:
    import-strategies.py <каталог_релиза_flowseal> <каталог_вывода>
                         [--options-file nfqws-options.txt]

Коды возврата: 0 - все стратегии сконвертированы, 1 - есть ошибки.
"""

import argparse
import os
import re
import sys
import unicodedata

# ---------------------------------------------------------------- константы

# Куда конфиг будет ссылаться на нашем целевом хосте. Пути подставляются
# как shell-переменные: их определяет общий config, а не фрагмент стратегии.
FAKE_DIR_VAR = "$ZAPRET_FAKE_DIR"
# Списки живут в двух каталогах. Вендорные заменяются целиком при каждой
# синхронизации, локальные принадлежат пользователю и не трогаются никогда.
LISTS_DIR_VAR = "$ZAPRET_LISTS_DIR"
LOCAL_LISTS_DIR_VAR = "$ZAPRET_LOCAL_LISTS_DIR"

FILE_OPTS_LISTS = {
    "hostlist",
    "hostlist-exclude",
    "hostlist-auto",
    "ipset",
    "ipset-exclude",
}

# Пользовательские списки. В релизе flowseal их нет: service.bat создаёт их
# при первом запуске. Мы обязаны создать их при установке, иначе nfqws2
# не найдёт файл.
USER_LISTS = {
    "list-general-user.txt",
    "list-exclude-user.txt",
    "ipset-exclude-user.txt",
}

# Файлы, которые установщик материализует в локальном каталоге.
# ipset-all.txt переключаемый (loaded/none/any), поэтому он изменяемое
# состояние, а не вендорные данные.
LOCAL_LISTS = USER_LISTS | {"ipset-all.txt"}

# Опции, при которых nfqws2 ПИШЕТ в указанный файл. Каталог поколения
# неизменяем, и запись туда сломала бы его манифест: doctor начал бы
# сообщать о повреждении на исправной системе. Сейчас таких опций в
# стратегиях нет, но появиться они могут.
WRITING_OPTS = {
    "hostlist-auto",
    "hostlist-auto-debuglog",
    "debug",
}

# Опции, задающие include-хостлист профиля. Если все они окажутся пустыми,
# nfqws2 снимает фильтрацию по хостам целиком (hostlist.c, HostlistCheck:
# "all include lists are empty means check passes"), и профиль начинает
# применяться ко всем доменам подряд.
INCLUDE_LIST_OPTS = {"hostlist", "hostlist-domains"}


class Problem(Exception):
    pass


# ---------------------------------------------------------------- утилиты

def slugify(name: str) -> str:
    """'general (FAKE TLS AUTO ALT2)' -> 'general-fake-tls-auto-alt2'"""
    s = unicodedata.normalize("NFKD", name).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def unescape_cmd(s: str) -> str:
    """Снять экранирование cmd после склейки строк."""
    return re.sub(r"\^(.)", r"\1", s)


def split_args(line: str):
    """Разбивает командную строку на аргументы, уважая кавычки."""
    out, cur, in_q = [], [], False
    for ch in line:
        if ch == '"':
            in_q = not in_q
        elif ch.isspace() and not in_q:
            if cur:
                out.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur))
    if in_q:
        raise Problem("незакрытые кавычки")
    return out


# ---------------------------------------------------------------- разбор .bat

WINWS_RE = re.compile(r'winws2\.exe"?\s*(.*)$', re.IGNORECASE)


def extract_command(path: str) -> str:
    """Достаёт из .bat командную строку winws, склеивая переносы по '^'."""
    with open(path, encoding="utf-8-sig", errors="strict") as f:
        raw = f.read().replace("\r\n", "\n").replace("\r", "\n")

    lines = raw.split("\n")
    start = None
    for i, line in enumerate(lines):
        if "winws2.exe" in line.lower() and line.lstrip().lower().startswith("start"):
            start = i
            break
    if start is None:
        raise Problem("не найдена строка запуска winws2.exe")

    parts = []
    i = start
    while True:
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.endswith("^"):
            parts.append(line[:-1].strip())
            i += 1
            if i >= len(lines):
                raise Problem("файл обрывается на продолжении строки")
        else:
            parts.append(line.strip())
            break

    cmd = " ".join(p for p in parts if p)
    m = WINWS_RE.search(cmd)
    if not m:
        raise Problem("не удалось выделить аргументы winws2.exe")
    return unescape_cmd(m.group(1))


def artifact_basename(value: str) -> str:
    """Имя файла из значения опции.

    В .bat переменные раскрываются как '%LISTS%list-general.txt' - разделителя
    после '%LISTS%' нет, поэтому обычный basename вернёт всю строку целиком.
    """
    value = re.sub(r"^--[a-z0-9-]+=", "", value)
    value = re.sub(r"^%(BIN|LISTS)%", "", value)
    return re.split(r"[\\/]", value)[-1]


def rewrite_paths(value: str) -> str:
    value = value.replace("%BIN%", FAKE_DIR_VAR + "/")
    if "%LISTS%" in value:
        base = artifact_basename(value)
        target = LOCAL_LISTS_DIR_VAR if base in LOCAL_LISTS else LISTS_DIR_VAR
        value = value.replace("%LISTS%", target + "/")
    return value


def rewrite_vars(value: str) -> str:
    value = value.replace("%GameFilterTCP%", "$GAME_FILTER_TCP")
    value = value.replace("%GameFilterUDP%", "$GAME_FILTER_UDP")
    return value


def parse_ports(spec):
    ports = set()
    for token in spec.split(","):
        if token in ("$GAME_FILTER_TCP", "$GAME_FILTER_UDP"):
            ports.add(token)
            continue
        if not re.fullmatch(r"[0-9]{1,5}(-[0-9]{1,5})?", token):
            raise Problem(f"не разобран порт {token!r}")
        bounds = token.split("-")
        low, high = int(bounds[0]), int(bounds[-1])
        if not 1 <= low <= high <= 65535:
            raise Problem(f"недопустимый диапазон {token!r}")
        ports.update(range(low, high + 1))
    return ports


def blob_options(release_dir):
    # Parse only the literal table. Never run Lua from a downloaded archive.
    with open(os.path.join(release_dir, "lua", "blobs.lua"), encoding="utf-8-sig") as src:
        table = re.search(r"local blobs\s*=\s*\{([^}]*)\}", src.read())
    if not table:
        raise Problem("не найдена таблица blobs")
    entries = {}
    for line in table[1].strip().splitlines():
        match = re.fullmatch(r'\s*(\w+)\s*=\s*"([\w.-]+\.bin)",?\s*', line, re.ASCII)
        if not match or match[1] in entries:
            raise Problem(f"неизвестная запись blobs: {line}")
        key, filename = match.groups()
        if not os.path.isfile(os.path.join(release_dir, "bin", filename)):
            raise Problem(f"отсутствующий файл: {filename}")
        entries[key] = filename
    if not entries:
        raise Problem("пустая таблица blobs")
    return [f"--blob={key}:@{FAKE_DIR_VAR}/{file}" for key, file in entries.items()]


def lua_options(value, release_dir):
    if value == "zero256=string.rep(string.char(0),256)":
        return ["--blob=zero256:0x" + "00" * 256]
    if value == "@%LUA%blobs.lua":
        return blob_options(release_dir)
    if value in ("@%LUA%zapret-lib.lua", "@%LUA%zapret-antidpi.lua"):
        return []  # Already loaded by the upstream Linux init script.
    if value == "@%LUA%quic-upgrade.lua":
        if not os.path.isfile(os.path.join(release_dir, "lua", "quic-upgrade.lua")):
            raise Problem("отсутствующий файл: quic-upgrade.lua")
        return ["--lua-init=@$ZAPRET_LUA_DIR/quic-upgrade.lua"]
    raise Problem(f"непроверенный Lua: {value!r}")


def convert(bat_path, release_dir, valid_options):
    warnings = []
    wf = {}
    profile_args = []
    for arg in split_args(extract_command(bat_path)):
        if arg in ("%YoutubeWSOptions%", "%YoutubeWSProfile%"):
            continue  # Optional Windows mode disabled.
        if not re.fullmatch(r"[a-zA-Z0-9_.:,=+%@~ ()!-]+", arg):
            raise Problem(f"недопустимый аргумент: {arg!r}")
        match = re.fullmatch(r"--wf-(tcp|udp)-out=(.+)", arg)
        if match:
            proto, ports = match.groups()
            if proto in wf:
                raise Problem("повторный фильтр портов")
            if "%GameFilter" in ports and f"%GameFilter{proto.upper()}%" not in ports:
                raise Problem("неверный протокол игрового фильтра")
            parse_ports(rewrite_vars(ports))
            wf[proto] = ports
        else:
            profile_args.append(arg)
    if not wf:
        raise Problem("нет --wf-tcp-out или --wf-udp-out")
    lists_dir = os.path.join(release_dir, "lists")

    # --- разбор профилей и проверка каждого аргумента
    profiles, current = [], []
    include_lists, includes = [], []
    local_lists_seen = set()
    for arg in profile_args:
        if arg == "--new":
            profiles.append(current)
            include_lists.append(includes)
            current, includes = [], []
            continue
        if not arg.startswith("--"):
            raise Problem(f"аргумент без '--': {arg!r}")

        name, _, value = arg[2:].partition("=")
        if name in WRITING_OPTS:
            raise Problem(f"--{name} заставляет nfqws2 писать в файл")
        if name not in valid_options or not value:
            raise Problem(f"неизвестная опция nfqws2: --{name}")
        if name == "lua-init":
            current.extend(lua_options(value, release_dir))
            continue
        if name == "name":
            arg = "--name=" + slugify(value)
        elif name == "blob":
            match = re.fullmatch(r"(\w+):@%BIN%([\w.-]+)", value)
            if match:
                if not os.path.isfile(os.path.join(release_dir, "bin", match[2])):
                    raise Problem(f"отсутствующий файл: {match[2]}")
            elif not re.fullmatch(r"\w+:0x(?:[a-fA-F0-9]{2})+", value):
                raise Problem("недопустимый blob")
        elif name in FILE_OPTS_LISTS:
            if not re.fullmatch(r"%LISTS%[\w.-]+", value):
                raise Problem("неверный путь списка")
            base = artifact_basename(value)
            if base in LOCAL_LISTS:
                local_lists_seen.add(base)
            elif not os.path.isfile(os.path.join(lists_dir, base)):
                raise Problem(f"отсутствующий файл: {base}")
        elif not re.fullmatch(r"[a-zA-Z0-9_.:,=+~!-]+", rewrite_vars(value).replace(
                "$GAME_FILTER_TCP", "12").replace("$GAME_FILTER_UDP", "12")):
            raise Problem(f"неизвестное значение: {arg!r}")

        if name in INCLUDE_LIST_OPTS:
            includes.append(artifact_basename(value))

        current.append(rewrite_vars(rewrite_paths(arg)))
    profiles.append(current)
    include_lists.append(includes)

    if not any(profiles) or not any(a.startswith(("--filter-tcp=", "--filter-udp=")) for profile in profiles for a in profile):
        raise Problem("не найдено ни одного профиля")

    # dry-run does not execute Lua, so verify references before packaging.
    args = [arg for profile in profiles for arg in profile]
    blobs = {"fake_default_tls"}
    templates = set()
    functions = {"fake", "fakedsplit", "hostfakesplit", "multidisorder",
                 "multisplit", "send", "syndata", "udplen"}
    for arg in args:
        key, _, value = arg.partition("=")
        if key == "--blob":
            blobs.add(value.partition(":")[0])
        elif key == "--template":
            templates.add(value)
        elif key == "--import" and value not in templates:
            raise Problem(f"неизвестный шаблон: {value}")
        elif arg == "--lua-init=@$ZAPRET_LUA_DIR/quic-upgrade.lua":
            functions.add("quic_upgrade")
        elif key == "--lua-desync":
            function = value.partition(":")[0]
            if function not in functions:
                raise Problem(f"неизвестная функция Lua: {function}")
            for ref in re.findall(r":(?:blob|seqovl_pattern|pattern)=([^:]+)", value):
                if ref not in blobs:
                    raise Problem(f"неизвестный blob: {ref}")

    for idx, inc in enumerate(include_lists, 1):
        if inc and all(name in USER_LISTS for name in inc):
            warnings.append(
                f"профиль {idx}: все include-хостлисты пользовательские; "
                f"если пользователь их опустошит, профиль применится ко всем доменам"
            )

    # --- порты профилей должны быть подмножеством портов firewall
    for proto in ("tcp", "udp"):
        allowed = parse_ports(rewrite_vars(wf[proto])) if proto in wf else set()
        for idx, prof in enumerate(profiles, 1):
            for arg in prof:
                m = re.match(rf"^--filter-{proto}=(.*)$", arg)
                if not m:
                    continue
                missing = parse_ports(m.group(1)) - allowed
                if missing:
                    raise Problem(
                        f"профиль {idx}: порты {sorted(missing, key=str)} есть в "
                        f"--filter-{proto}, но не заворачиваются "
                        f"(--wf-{proto}={wf.get(proto)})"
                    )

    # --- сборка фрагмента в формате апстримного zapret
    name = slugify(os.path.basename(bat_path)[:-4])
    lines = [
        f"# {name}",
        "# Сгенерировано import-strategies.py. Не редактировать вручную:",
        "# правки будут потеряны при следующей синхронизации с flowseal.",
        f"# Источник: {os.path.basename(bat_path)}",
        "",
        "NFQWS2_ENABLE=1",
    ]
    for proto in ("tcp", "udp"):
        if proto in wf:
            lines.append(
                f"NFQWS2_PORTS_{proto.upper()}=\"{rewrite_vars(wf[proto])}\""
            )
    lines.append("")
    lines.append('NFQWS2_OPT="')
    body = [" ".join(p) for p in profiles if p]
    for i, prof in enumerate(body):
        lines.append(prof + (" --new" if i < len(body) - 1 else ""))
    lines.append('"')
    lines.append("")

    return "\n".join(lines), warnings, len(body), sorted(local_lists_seen)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("release_dir")
    ap.add_argument("out_dir")
    ap.add_argument(
        "--options-file",
        default=os.path.join(os.path.dirname(__file__), "nfqws-options.txt"),
    )
    args = ap.parse_args()

    with open(args.options_file) as f:
        valid_options = {l.strip() for l in f if l.strip()}

    bats = sorted(
        p
        for p in os.listdir(args.release_dir)
        if p.endswith(".bat") and p != "service.bat"
    )
    if not bats:
        print("в каталоге релиза нет .bat", file=sys.stderr)
        return 1

    os.makedirs(args.out_dir, exist_ok=True)
    ok, failed = 0, []

    seen = set()
    for bat in bats:
        slug = slugify(bat[:-4])
        if not re.fullmatch(r"[a-zA-Z0-9_ ().-]+", bat) or not slug or slug in seen:
            raise Problem(f"недопустимое или повторное имя: {bat!r}")
        seen.add(slug)
        path = os.path.join(args.release_dir, bat)
        try:
            text, warnings, nprof, _ulists = convert(path, args.release_dir, valid_options)
        except Problem as e:
            failed.append((bat, str(e)))
            print(f"[ - ] {bat}: {e}")
            continue
        except Exception as e:  # noqa: BLE001
            failed.append((bat, f"{type(e).__name__}: {e}"))
            print(f"[ - ] {bat}: {type(e).__name__}: {e}")
            continue

        out = os.path.join(args.out_dir, slugify(bat[:-4]) + ".conf")
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        ok += 1
        note = f" ({nprof} проф.)"
        print(f"[ + ] {bat} -> {os.path.basename(out)}{note}")
        for w in warnings:
            print(f"      предупреждение: {w}")

    print(f"\nИтог: {ok} из {len(bats)} стратегий сконвертировано.")
    if failed:
        print("Не удалось:")
        for bat, err in failed:
            print(f"  {bat}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
