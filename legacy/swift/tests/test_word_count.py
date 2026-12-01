import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
NATIVE = platform.system() == "Darwin" and platform.machine() == "arm64" and shutil.which("swiftc")


@unittest.skipUnless(NATIVE, "requires Apple Silicon macOS and swiftc")
class WordCountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        cls.work = Path(workspace.name)
        cls.program = cls.work / "word-count"
        env = os.environ.copy()
        env.setdefault("SPRIG_MODULE_CACHE", str(cls.work / "cache"))
        completed = subprocess.run(
            [PROJECT / "sprig", "build", PROJECT / "examples/word-count.sg", "-o", cls.program],
            capture_output=True, text=True, env=env,
        )
        if completed.returncode:
            raise AssertionError(completed.stderr)

    def run_program(self, *args):
        return subprocess.run([self.program, *args], capture_output=True, text=True)

    def test_counts_case_insensitive_words_in_sorted_order(self):
        document = self.work / "example with spaces.txt"
        document.write_text("Pear! Fig pear.\nFIG\tapple, CAFÉ; café.", encoding="utf-8")
        result = self.run_program(document)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "apple\t1\ncafé\t2\nfig\t2\npear\t2\n")
        self.assertEqual(result.stderr, "")

    def test_empty_file(self):
        document = self.work / "empty"
        document.touch()
        result = self.run_program(document)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_missing_argument(self):
        result = self.run_program()
        self.assertEqual(result.returncode, 64)
        self.assertEqual(result.stdout, "")
        self.assertIn("usage: word-count FILE", result.stderr)

    def test_bad_inputs(self):
        malformed = self.work / "invalid-utf8"
        malformed.write_bytes(b"\xff")
        for path in [self.work / "no-such-file", self.work, malformed]:
            with self.subTest(path=path):
                result = self.run_program(path)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"word-count: {path}: ", result.stderr)
