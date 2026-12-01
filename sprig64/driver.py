"""Publish complete artifacts and link generated objects with Apple's ld."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .arm64 import BRANCH26
from .errors import Fault
from .macho import object_bytes


@contextmanager
def output_lock(destination):
    # Lock the stable parent directory. Atomic rename changes the destination inode.
    parent = Path(destination).resolve().parent
    parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(parent, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def atomic_write(destination, data):
    dest = Path(destination).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".sprig-") as tmp:
        product = Path(tmp) / "output"
        product.write_bytes(data)
        if dest.exists():
            product.chmod(dest.stat().st_mode & 0o777)
        os.replace(product, dest)


def apple_tool(args):
    try:
        result = subprocess.run(["xcrun", "--sdk", "macosx", *args], capture_output=True, text=True, errors="replace")
    except FileNotFoundError:
        raise Fault("apple_tools", "linking requires xcrun and Apple's macOS Command Line Tools") from None
    if result.returncode:
        raise Fault("link" if args[0] == "ld" else "apple_tools",
                    result.stderr.strip() or f"xcrun exited {result.returncode}")
    return result.stdout.strip()


def link(units, destination):
    definitions = {}
    for path, module in units:
        for name, sym in module.symbols.items():
            if sym.section == "extern":
                continue
            if name in definitions:
                other_path, other = definitions[name]
                raise sym.record.fault("duplicate_symbol", f"{name} also defined in {other_path} at record {other.record.id}", 0).at(file=path)
            definitions[name] = (path, sym)
    if "main" not in definitions:
        raise Fault("entry", "executable requires an exported function named main")
    main_file, main = definitions["main"]
    if main.section != "text":
        raise main.record.fault("entry", "main must be a function", 0).at(file=main_file)
    for path, module in units:
        for rel in module.relocs:
            if rel.kind == BRANCH26 and rel.symbol in definitions and definitions[rel.symbol][1].section != "text":
                raise rel.record.fault("symbol_kind", f"{rel.symbol} resolves to data in another module", 0).at(file=path)

    sdk = apple_tool(["--show-sdk-path"])
    sdk_version = apple_tool(["--show-sdk-version"])
    dest = Path(destination).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".sprig-link-") as tmp:
        objects = []
        for i, (path, module) in enumerate(units):
            obj = Path(tmp) / f"unit{i}.o"
            try:
                obj.write_bytes(object_bytes(module))
            except Fault as error:
                raise error.at(file=path)
            objects.append(str(obj))
        product = Path(tmp) / "program"
        try:
            apple_tool(["ld", "-arch", "arm64", "-platform_version", "macos", "11.0", sdk_version,
                        "-syslibroot", sdk, "-e", "_main", "-o", str(product), *objects, "-lSystem"])
        except Fault as error:
            # ld64 names unresolved C symbols in its diagnostic. Locate the first use.
            message = error.detail["message"]
            missing = set(re.findall(r'"_([A-Za-z_][A-Za-z0-9_]*)", referenced from:', message))
            for path, module in units:
                for rel in module.relocs:
                    if rel.symbol in missing:
                        raise rel.record.fault("unresolved_import", message, 0).at(file=path) from None
            raise
        os.replace(product, dest)
