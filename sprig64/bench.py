"""Paired, warm-cache file load measurements, plus separately measured author text."""
from pathlib import Path
import json
import platform
import statistics
import subprocess
import tempfile
from time import perf_counter_ns

from .codec import decode, jsonl, pack
from .editor import edit
from .errors import Fault


def count_tokens(texts, args):
    if args.tiktoken:
        try:
            import tiktoken
        except ImportError:
            raise Fault("tokenizer", "--tiktoken requires the optional Python tiktoken package") from None
        encoder = tiktoken.get_encoding("o200k_base")
        return "tiktoken", {k: len(encoder.encode_ordinary(v)) for k, v in texts.items()}
    if args.vscode_tokenizer:
        script = Path(__file__).with_name("count_tokens.cjs")
        run = subprocess.run(["node", str(script), args.vscode_tokenizer], input=json.dumps(texts),
                             capture_output=True, text=True)
        if run.returncode:
            raise Fault("tokenizer", run.stderr.strip())
        return "VS Code Copilot tokenizer", json.loads(run.stdout)
    return None, {}


def measure(records, args):
    if args.samples < 3 or args.batch < 1:
        raise Fault("option", "use at least three samples and a positive batch size")
    formats = {"binary": pack(records), "numeric_jsonl": jsonl(records, True), "named_jsonl": jsonl(records)}
    results = {}
    with tempfile.TemporaryDirectory(prefix="sprig-bench-") as tmp:
        paths = {}
        times = {name: [] for name in formats}
        for name, data in formats.items():
            path = Path(tmp) / (name + (".s64" if name == "binary" else ".jsonl"))
            path.write_bytes(data)
            paths[name] = path
            for _ in range(3):
                if decode(path.read_bytes(), path) != records:
                    raise Fault("benchmark", f"round-trip mismatch for {name}")
        names = list(formats)
        for sample in range(args.samples):
            first = sample % len(names)
            for name in names[first:] + names[:first]:
                path = paths[name]
                start = perf_counter_ns()
                for _ in range(args.batch):
                    decode(path.read_bytes(), path)
                times[name].append((perf_counter_ns() - start) / (1000 * args.batch))
        for name, samples in times.items():
            deciles = statistics.quantiles(samples, n=10, method="inclusive")
            results[name] = {"bytes": len(formats[name]), "median_us": round(statistics.median(samples), 2),
                             "p10_us": round(deciles[0], 2), "p90_us": round(deciles[8], 2)}

    texts = {name: formats[name].decode() for name in ("named_jsonl", "numeric_jsonl")}
    if args.patch:
        patch = Path(args.patch).read_bytes()
        edit(formats["binary"], "benchmark.s64", patch, args.patch)
        texts["edit_jsonl"] = patch.decode()
    contexts = {}
    for i, path in enumerate(args.context):
        try:
            contexts[f"context_{i}"] = Path(path).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            raise Fault("tokenizer", "model context must be UTF-8 text", file=path) from None
    counter, counts = count_tokens({**texts, **contexts}, args)
    return {
        "records": len(records), "platform": platform.system() + " " + platform.machine(),
        "os_version": platform.mac_ver()[0], "python": platform.python_version(),
        "load": {"scope": "warm open/read/decode + operand and ID validation",
                 "samples": args.samples, "loads_per_sample": args.batch, "formats": results},
        "authoring": {"scope": "serialized author text, including final newlines",
                      "counter": counter, "encoding": "o200k_base" if counter else None,
                      "tokens": {k: counts[k] for k in texts if k in counts},
                      "utf8_bytes": {k: len(v.encode()) for k, v in texts.items()},
                      "input_context": [{"file": path, "tokens": counts.get(f"context_{i}"),
                                         "utf8_bytes": len(contexts[f"context_{i}"].encode())}
                                        for i, path in enumerate(args.context)]},
    }
