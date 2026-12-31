"""Validate the five Flowseal inputs before updating their manifest."""

import ipaddress
import re
import sys
from pathlib import Path

PLACEHOLDER = ipaddress.ip_network("203.0.113.113/32")


def check(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path}: expected a regular file")
    has_entries = False
    only_placeholder = path.name == "ipset-all.full.txt"
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if not line or line.startswith("#"):
            continue
        if path.name.startswith("ipset-"):
            try:
                network = ipaddress.ip_network(line)
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid IP network") from exc
            if only_placeholder and network != PLACEHOLDER:
                only_placeholder = False
            if network.prefixlen == 0:
                raise ValueError(f"{path}:{number}: default route")
        elif not re.fullmatch(r"\^?[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)+", line):
            raise ValueError(f"{path}:{number}: unexpected hostname")
        has_entries = True
    if not has_entries:
        raise ValueError(f"{path}: empty list")
    if only_placeholder:
        raise ValueError(f"{path}: placeholder instead of full list")


if __name__ == "__main__":
    for name in ("ipset-all.full", "ipset-exclude", "list-general", "list-google", "list-exclude"):
        check(Path(sys.argv[1]) / (name + ".txt"))
