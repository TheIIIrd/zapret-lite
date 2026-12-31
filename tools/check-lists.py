"""Validate the five Flowseal inputs before updating their manifest."""

import ipaddress
from pathlib import Path
import re
import sys


def check(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path}: expected a regular file")
    entries = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        line = line.removesuffix("\r")
        if not line or line.startswith("#"):
            continue
        if path.name.startswith("ipset-"):
            try:
                network = ipaddress.ip_network(line)
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid IP network") from exc
            if network.prefixlen == 0:
                raise ValueError(f"{path}:{number}: default route")
        elif not re.fullmatch(r"\^?[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)+", line):
            raise ValueError(f"{path}:{number}: unexpected hostname")
        entries += 1
    if not entries:
        raise ValueError(f"{path}: empty list")
    if path.name == "ipset-all.full.txt" and entries == 1 and "203.0.113.113/32" in path.read_text():
        raise ValueError(f"{path}: placeholder instead of full list")


if __name__ == "__main__":
    for name in ("ipset-all.full", "ipset-exclude", "list-general", "list-google", "list-exclude"):
        check(Path(sys.argv[1]) / (name + ".txt"))
