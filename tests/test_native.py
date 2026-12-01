import json
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from sprig64.codec import line_bytes


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SPRIG = [sys.executable, str(ROOT / "sprig")]
NATIVE = sys.platform == "darwin" and platform.machine() == "arm64" and shutil.which("xcrun")


@unittest.skipUnless(NATIVE, "Apple Silicon macOS and its Command Line Tools required")
class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="sprig native ")
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.folder = Path(cls.tmp.name)
        cls.exe = cls.folder / "sumbytes"
        cls.obj = cls.folder / "sumbytes.o"
        src = cls.folder / "sumbytes.s64"
        for args in (["pack", EXAMPLES / "sumbytes.jsonl", "-o", src],
                     ["obj", src, "-o", cls.obj], ["build", src, "-o", cls.exe]):
            subprocess.run(SPRIG + args, check=True, capture_output=True)

    def test_host_executes_checksum(self):
        for text in ("", "ABC", "café", "雪🐈", "a" * 12345):
            child = subprocess.run([self.exe, text], capture_output=True)
            self.assertEqual((child.returncode, child.stdout, child.stderr),
                             (0, f"{sum(text.encode())}\n".encode(), b""))
        for args in ([], ["a", "b"]):
            child = subprocess.run([self.exe, *args], capture_output=True)
            self.assertEqual((child.returncode, child.stdout, child.stderr), (2, b"", b"usage: sumbytes TEXT\n"))

    def test_artifact_headers_relocations_dependencies_and_signature(self):
        for path, kind in ((self.obj, 1), (self.exe, 2)):
            self.assertEqual(struct.unpack_from("<4I", path.read_bytes()), (0xfeedfacf, 0x0100000c, 0, kind))
        relocs = subprocess.check_output(["xcrun", "otool", "-rv", self.obj], text=True)
        for term in ("BR26", "PAGE21", "PAGOF12", "_write", "_usage_text"):
            self.assertIn(term, relocs)
        libs = subprocess.check_output(["xcrun", "otool", "-L", self.exe], text=True).splitlines()[1:]
        self.assertEqual([line.split()[0] for line in libs], ["/usr/lib/libSystem.B.dylib"])
        subprocess.run(["codesign", "--verify", self.exe], check=True)

    def test_multimodule_neon(self):
        child = subprocess.run(SPRIG + ["run", EXAMPLES / "vector-main.jsonl", EXAMPLES / "dot4.jsonl"], capture_output=True)
        self.assertEqual((child.returncode, child.stderr), (42, b""))

    def test_separately_compiled_c_caller(self):
        obj = self.folder / "dot4.o"
        subprocess.run(SPRIG + ["obj", EXAMPLES / "dot4.jsonl", "-o", obj], check=True)
        c = self.folder / "caller.c"
        c.write_text("""#include <stdint.h>
extern uint64_t dot4(const uint32_t *, const uint32_t *);
int main(void) {
    uint32_t a[] = {UINT32_MAX, 3, 0, 7}, b[] = {2, 1, 100, 1};
    return dot4(a, b) == UINT64_C(4294967304) ? 0 : 1;
}
""")
        exe = self.folder / "caller"
        subprocess.run(["xcrun", "clang", "-arch", "arm64", c, obj, "-o", exe], check=True)
        subprocess.run([exe], check=True)

    def test_writable_globals_indirect_call_and_fp_vector(self):
        rows = [
            ["const", "padding", "00" * 8200],
            ["const", "values", "0000803f000000400000404000008040"],
            ["data", "out", "00" * 16], ["func", "main"], ["enter", 0], ["addr", 9, "values"],
            ["vld", 1, 9, 0], ["vfmul4s", 2, 1, 1], ["vfadd4s", 2, 2, 1], ["addr", 10, "out"],
            ["vst", 2, 10, 0], ["ld32", 0, 10, 12], ["addr", 11, "test"], ["blr", 11],
            ["leave"], ["ret"], ["end"], ["func", "test"], ["li", 1, 0x41a00000],
            ["cmp", 0, 1], ["bif", "ne", "bad"], ["li", 0, 0], ["ret"], ["label", "bad"],
            ["li", 0, 1], ["ret"], ["end"],
        ]
        child = subprocess.run(SPRIG + ["run", "-"], input=b"".join(line_bytes([i, *row]) for i, row in enumerate(rows, 1)),
                               capture_output=True)
        self.assertEqual((child.returncode, child.stderr), (0, b""))

    def test_run_forwards_arguments_and_status_after_edit(self):
        src = self.folder / "seeded.s64"
        subprocess.run(SPRIG + ["edit", EXAMPLES / "sumbytes.jsonl", EXAMPLES / "start-at-one.patch.jsonl", "-o", src], check=True)
        child = subprocess.run(SPRIG + ["run", src, "--", "-x"], capture_output=True, check=True)
        self.assertEqual(child.stdout, b"166\n")

    def test_link_errors_locate_import_and_leave_prior_executable_intact(self):
        before = self.exe.read_bytes()
        rows = [[1, "extern", "sprig_test_absent"], [2, "func", "main"], [3, "call", "sprig_test_absent"], [4, "ret"], [5, "end"]]
        child = subprocess.run(SPRIG + ["build", "-", "-o", self.exe], input=b"".join(map(line_bytes, rows)), capture_output=True)
        self.assertEqual(child.returncode, 1)
        error = json.loads(child.stderr)
        self.assertEqual((error["code"], error["record"], error["operand"]), ("unresolved_import", 3, 0))
        self.assertEqual(self.exe.read_bytes(), before)
