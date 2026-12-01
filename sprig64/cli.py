import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .arm64 import RELOC_NAMES, WORD, assemble
from .codec import as_row, decode, is_binary, json_lines, jsonl, line_bytes, pack, unpack
from .driver import atomic_write, link, output_lock
from .editor import edit
from .errors import Fault
from .isa import describe
from .macho import object_bytes


def parser():
    p = argparse.ArgumentParser(description="Sprig64 native ARM64 record toolchain")
    commands = p.add_subparsers(dest="command", required=True)
    s = commands.add_parser("spec", help="query the machine-readable instruction registry")
    s.add_argument("query", nargs="?", help="operation name, numeric opcode or group")
    s.add_argument("--index", action="store_true", help="list only opcode IDs and names grouped by purpose")
    for name, help_ in (
        ("pack", "validate records and write canonical binary source"), ("unpack", "export normalized JSON Lines"),
        ("inspect", "read a record and its neighbors"), ("check", "validate and resolve a module"),
        ("listing", "show native words and relocations per record"), ("obj", "emit a relocatable Mach-O object"),
        ("edit", "apply an atomic JSON Lines patch"), ("bench", "measure size, load latency and authoring payloads"),
    ):
        s = commands.add_parser(name, help=help_)
        s.add_argument("file", help="input path, or - for stdin")
        if name in ("pack", "obj", "unpack", "edit"):
            s.add_argument("-o", "--output", required=name in ("pack", "obj"),
                           help="output path (- for stdout). edit defaults to the input, unpack to stdout")
        if name == "unpack":
            s.add_argument("--numeric", action="store_true", help="print numeric opcodes and register/condition indices")
        if name in ("inspect", "listing"):
            s.add_argument("--id", type=int, required=name == "inspect", help="stable record ID")
            s.add_argument("--context", type=int, default=0, help="number of neighbors on each side")
        if name == "edit":
            s.add_argument("patch", help="patch JSON Lines file, or - for stdin")
            s.add_argument("--expect", help="require this input SHA-256 before publishing the transaction")
        if name == "bench":
            s.add_argument("--samples", type=int, default=31)
            s.add_argument("--batch", type=int, default=25, help="warm loads per sample")
            s.add_argument("--patch", help="also count the text of this valid edit transaction")
            s.add_argument("--context", action="append", default=[], metavar="FILE",
                           help="count an optional model input or tool response separately (repeatable)")
            group = s.add_mutually_exclusive_group()
            group.add_argument("--tiktoken", action="store_true", help="count o200k_base tokens with Python tiktoken")
            group.add_argument("--vscode-tokenizer", metavar="DIR", help="use the local Copilot dist tokenizer with Node")
    for name in ("build", "run"):
        s = commands.add_parser(name, help="link source modules" if name == "build" else "link and execute on Apple Silicon")
        s.add_argument("files", nargs="+", help="one or more source modules")
        if name == "build":
            s.add_argument("-o", "--output", required=True)
    return p


def read(path):
    if path == "-":
        return sys.stdin.buffer.read()
    try:
        return Path(path).read_bytes()
    except OSError as error:
        raise Fault("io", str(error), file=path) from None


def distinguish(output, inputs):
    if output == "-":
        return
    for src in inputs:
        if src != "-" and Path(output).resolve() == Path(src).resolve():
            raise Fault("output", "choose an output distinct from the input", file=src)


def publish(output, data):
    if output == "-":
        sys.stdout.buffer.write(data)
    else:
        with output_lock(output):
            atomic_write(output, data)


def window(rows, rid, context, get_id):
    if context < 0:
        raise Fault("option", "context must be nonnegative")
    if rid is None:
        return rows
    for i, row in enumerate(rows):
        if get_id(row) == rid:
            return rows[max(0, i - context):i + context + 1]
    raise Fault("missing_record", f"record {rid} does not exist", record=rid)


def transaction(args):
    dst = args.output or args.file
    if args.file == args.patch == "-":
        raise Fault("input", "only one of source and patch may use stdin")
    distinguish(dst, [args.patch])
    with output_lock(dst) if dst != "-" else nullcontext():
        source = read(args.file)
        if args.expect and hashlib.sha256(source).hexdigest() != args.expect:
            raise Fault("revision", "source digest differs from --expect", file=args.file)
        records = edit(source, args.file, read(args.patch), args.patch)
        binary = is_binary(source, args.file)
        if dst.lower().endswith((".s64", ".jsonl")):
            binary = dst.lower().endswith(".s64")
        result = pack(records) if binary else jsonl(records)
        if dst == "-":
            sys.stdout.buffer.write(result)
        else:
            atomic_write(dst, result)


def listing(records, module):
    relocations = {}
    for rel in module.relocs:
        relocations.setdefault(rel.record.id, []).append(
            {"offset": rel.offset, "type": RELOC_NAMES[rel.kind], "symbol": rel.symbol})
    for rec in records:
        row = {"record": rec.id, "op": rec.op.name}
        if rec.id in module.spans:
            section, offset, size = module.spans[rec.id]
            row.update(section=section, offset=offset, bytes=size)
            if section == "text":
                words = module.sections[section][offset:offset + size]
                row["words"] = [f"{w:08x}" for w, in WORD.iter_unpack(words)]
        if rec.id in relocations:
            row["relocations"] = relocations[rec.id]
        sys.stdout.buffer.write(line_bytes(row))


def module_for(path):
    try:
        return assemble(decode(read(path), path))
    except Fault as error:
        raise error.at(file=path)


def execute(args, runtime_args):
    cmd = args.command
    if cmd == "spec":
        print(json.dumps(describe(args.query, args.index), separators=(",", ":")))
        return 0
    if cmd in ("build", "run"):
        if args.files.count("-") > 1:
            raise Fault("input", "stdin can supply one module")
        units = [(path, module_for(path)) for path in args.files]
        if cmd == "build":
            if args.output == "-":
                raise Fault("output", "build requires an executable file path")
            distinguish(args.output, args.files)
            with output_lock(args.output):
                link(units, args.output)
            return 0
        with tempfile.TemporaryDirectory(prefix="sprig-run-") as tmp:
            exe = Path(tmp) / "program"
            link(units, exe)
            status = subprocess.run([str(exe), *runtime_args]).returncode
            return status if status >= 0 else 128 - status
    if cmd == "edit":
        transaction(args)
        return 0
    data = read(args.file)
    if cmd == "inspect":
        if is_binary(data, args.file):
            rows = [as_row(r) for r in unpack(data)]
        else:
            rows = [row for _, row in json_lines(data)]
        selected = window(rows, args.id, args.context, lambda r: r[0] if isinstance(r, list) and r else None)
        for row in selected:
            sys.stdout.buffer.write(line_bytes(row))
        return 0
    records = decode(data, args.file)
    if cmd == "unpack":
        dst = args.output or "-"
        distinguish(dst, [args.file])
        publish(dst, jsonl(records, args.numeric))
        return 0
    module = assemble(records)
    if cmd == "check":
        print(json.dumps({"ok": True, "records": len(records), "text_bytes": len(module.sections["text"]),
                          "sha256": hashlib.sha256(data).hexdigest()}))
    elif cmd in ("obj", "pack"):
        distinguish(args.output, [args.file])
        publish(args.output, pack(records) if cmd == "pack" else object_bytes(module))
    elif cmd == "listing":
        listing(window(records, args.id, args.context, lambda r: r.id), module)
    elif cmd == "bench":
        from .bench import measure
        print(json.dumps(measure(records, args), indent=2))
    return 0


def main(argv):
    runtime_args = []
    if argv[:1] == ["run"] and "--" in argv:
        i = argv.index("--")
        argv, runtime_args = argv[:i], argv[i + 1:]
    args = parser().parse_args(argv)
    try:
        return execute(args, runtime_args)
    except BrokenPipeError:
        return 1
    except Fault as error:
        error.at(file=getattr(args, "file", None))
        print(json.dumps(error.detail), file=sys.stderr)
    except OSError as error:
        print(json.dumps({"code": "io", "message": str(error), "file": error.filename}), file=sys.stderr)
    return 1
