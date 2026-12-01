import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import unittest

from compiler import Compiler, SourceError
from native import CPU, TARGET


PROJECT = Path(__file__).resolve().parents[1]
NATIVE = platform.system() == "Darwin" and platform.machine() == "arm64" and shutil.which("swiftc")


class SimdTests(unittest.TestCase):
    def test_unsupported_widths(self):
        for form in ["(eval (vec Float 1))", "(eval (splat Float 6 1))", "(typealias V (vec Float 128))"]:
            with self.subTest(form=form), self.assertRaisesRegex(SourceError, "SIMD width"):
                Compiler().compile([("width.sg", form)])

    @unittest.skipUnless(NATIVE, "requires Apple Silicon macOS and swiftc")
    def test_all_vector_widths_and_broadcast(self):
        sources = []
        expected = []
        for width in (2, 3, 4, 8, 16, 32, 64):
            lanes = " ".join(str(i) for i in range(width))
            sources.append(f"(let v{width} (vec Float {width}) "
                           f"(+ (vec Float {lanes}) (splat Float {width} 0.5)))")
            sources.append(f"(for i (..< 0 {width}) (do (eval (call print (at v{width} i)))))")
            expected.extend(str(i + 0.5) for i in range(width))
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "widths.sg"
            source.write_text("\n".join(sources))
            run = subprocess.run([PROJECT / "sprig", "run", source], text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.splitlines(), expected)

    @unittest.skipUnless(NATIVE, "requires Apple Silicon macOS and swiftc")
    def test_dot4_uses_vector_multiply(self):
        dot = PROJECT / "examples/dot.sg"
        swift, _ = Compiler().compile([(str(dot), dot.read_text())])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "main.swift"
            asm = Path(tmp) / "dot.s"
            source.write_text(swift)
            # Expose the original function for inspection even if the example call is constant-folded.
            compile_result = subprocess.run(
                ["swiftc", "-O", "-S", "-enable-testing", "-target", TARGET, "-target-cpu", CPU,
                 "-module-cache-path", os.environ.get("SPRIG_MODULE_CACHE", str(Path(tmp) / "cache")),
                 source, "-o", asm], text=True, capture_output=True,
            )
            self.assertEqual(compile_result.returncode, 0, compile_result.stderr)
            code = asm.read_text()
        kernel = re.search(r"^_\S*4dot4\S*:\n(.*?^\s*ret\b)", code, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(kernel, "missing native dot4 function in assembly")
        self.assertRegex(kernel[1], r"\bfmul(?:\.4s\s+v\d+|\s+v\d+\.4s)\b")
