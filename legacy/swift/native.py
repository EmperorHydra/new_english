"""Invoke the Apple toolchain with an explicit target and map diagnostics to Sprig."""
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

TARGET = "arm64-apple-macosx12.0"
CPU = "apple-m1"
NATIVE_MESSAGE = re.compile(r"^(.+?):(\d+):(\d+): (error|warning|note|remark): (.*)$")


def module_cache():
    if "SPRIG_MODULE_CACHE" in os.environ:
        return os.environ["SPRIG_MODULE_CACHE"]
    path = Path(tempfile.gettempdir()) / f"sprig64-modules-{os.getuid()}"
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("set SPRIG_MODULE_CACHE to a private writable directory")
    return str(path)


def diagnostics(output, generated, locations):
    messages = []
    for line in output.splitlines():
        match = NATIVE_MESSAGE.match(line)
        if match:
            file, row, col, severity, message = match.groups()
            loc = locations.lookup(int(row), int(col)) if Path(file) == generated else None
            record = dict(phase="native", severity=severity, message=message)
            if loc:
                record.update(vars(loc))
            else:
                record.update(file=file, line=int(row), column=int(col))
            messages.append(record)
        elif re.match(r"^(?:\S+: )?(error|warning):", line):
            severity = "error" if "error:" in line else "warning"
            messages.append(dict(phase="native", severity=severity, message=line))
    return messages


def native(args, swift, locations, report, runtime_args, attribute_entry):
    compiler = shutil.which("swiftc")
    if not compiler:
        raise ValueError("swiftc is required for this command. Install Apple's Command Line Tools.")
    output = getattr(args, "output", None)
    dest = Path(output).absolute() if output else None
    if dest:
        if any(dest.resolve() == Path(src).resolve() for src in args.files):
            raise ValueError("choose an output path distinct from the input files")
        dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sprig-", dir=dest.parent if dest else None) as tmp:
        directory = Path(tmp)
        source = directory / "main.swift"
        source.write_text(swift, encoding="utf-8")
        flags = [compiler, "-target", TARGET, "-target-cpu", CPU, "-module-cache-path",
                 module_cache()]
        for include in args.include:
            flags += ["-I", str(Path(include).resolve())]
        for path in args.library_path:
            libdir = str(Path(path).resolve())
            flags += ["-L", libdir, "-Xlinker", "-rpath", "-Xlinker", libdir]
        for name in args.link:
            flags += ["-l" + name]
        library = args.command == "lib"
        product = directory / (f"lib{args.module}.dylib" if library else "program")
        if args.command == "check":
            flags += ["-typecheck"]
        elif args.command == "asm":
            flags += ["-emit-assembly", "-O", "-whole-module-optimization", "-o", str(product)]
        else:
            flags += ["-Onone", "-g"] if args.debug else ["-O", "-whole-module-optimization"]
            flags += ["-o", str(product)]
        if not library and attribute_entry:
            flags += ["-parse-as-library"]
        if library:
            module = directory / (args.module + ".swiftmodule")
            flags += ["-parse-as-library", "-emit-library", "-module-name", args.module,
                      "-emit-module", "-emit-module-path", str(module),
                      "-Xlinker", "-install_name", "-Xlinker", "@rpath/" + product.name]
        process = subprocess.run(flags + [str(source)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, errors="replace")
        records = diagnostics(process.stdout, source, locations)
        if process.returncode and not any(r["severity"] == "error" for r in records):
            records.append(dict(phase="native", severity="error", message=process.stdout.strip()
                                or f"swiftc exited with status {process.returncode}"))
        for record in records:
            report(record)
        if process.returncode:
            return 1
        if args.command == "asm":
            print(product.read_text(encoding="utf-8"), end="")
            return 0
        if args.command == "run":
            child = subprocess.run([str(product), *runtime_args])
            return child.returncode if child.returncode >= 0 else 128 - child.returncode
        if library:
            dest.mkdir(parents=True, exist_ok=True)
            for extension in (".swiftdoc", ".swiftsourceinfo", ".swiftmodule"):
                part = module.with_suffix(extension)
                if part.exists():
                    os.replace(part, dest / part.name)
            os.replace(product, dest / product.name)
        elif args.command == "build":
            os.replace(product, dest)
        return 0
