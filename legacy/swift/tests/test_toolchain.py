"""End-to-end contracts for agent edits and native artifacts."""
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "sprig"
NATIVE = platform.system() == "Darwin" and platform.machine() == "arm64" and shutil.which("swiftc")


@unittest.skipUnless(NATIVE, "requires Apple Silicon macOS and swiftc")
class ToolchainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def cli(self, *args, source=None, success=True):
        result = subprocess.run([CLI, *args], input=source, capture_output=True, text=True, cwd=self.work)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def source(self, name, text):
        (self.work / name).write_text(text)

    def test_edit_using_native_diagnostic(self):
        self.source("prog.sg", '(eval (call print (+ 1 missing)))')
        error = json.loads(self.cli("check", "--json", "prog.sg", success=False).stderr.splitlines()[0])
        self.assertEqual((error["phase"], error["file"], error["line"], error["path"]),
                         ("native", "prog.sg", 1, "0.1.2.2"))
        fixed = self.cli("replace", "prog.sg", error["path"], "41").stdout
        data = self.cli("ast", "-", source=fixed).stdout
        canonical = self.cli("from-ast", "-", source=data).stdout
        self.assertEqual(fixed, canonical)
        self.assertEqual(self.cli("run", "-", source=canonical).stdout, "42\n")

    def test_multi_file_library_and_native_client(self):
        self.source("lib.sg", "(fn twice (params (p _ x Int)) Int (mods public) (do (return (+ x x))))")
        self.source("import.sg", "(import Twice)")
        self.source("client.sg", "(eval (call print (call twice 21)))")
        self.cli("lib", "lib.sg", "--module", "Twice", "-o", "pkg")
        self.cli("build", "import.sg", "client.sg", "-Ipkg", "-Lpkg", "-lTwice", "-o", "client")
        program = self.work / "client"
        run = subprocess.run([program], capture_output=True, text=True, check=True)
        self.assertEqual(run.stdout, "42\n")
        self.assertIn("arm64", subprocess.check_output(["file", program], text=True))
        self.cli("build", "import.sg", "client.sg", "-o", "client", success=False)
        self.assertEqual(subprocess.check_output([program], text=True), "42\n")

    def test_concurrency_and_explicit_main(self):
        self.assertEqual(self.cli("run", ROOT / "examples/actors.sg").stdout, "42\n")
        src = '(struct Program (attrs MainActor main) (fn main (params) Void (mods static) (do (eval (call print "ok")))))'
        self.assertEqual(self.cli("run", "-", source=src).stdout, "ok\n")

    def test_keyword_identifiers_and_source_paths(self):
        src = "(fn f (params) Void (do (eval return)))"
        self.assertIn("cannot find", self.cli("check", "-", source=src, success=False).stderr)
        src = '(eval (call print (. "hello" bogus)))'
        message = self.cli("check", "--json", "-", source=src, success=False).stderr.splitlines()[0]
        self.assertEqual(json.loads(message)["path"], "0.1.2.2")
        self.assertEqual(self.cli("run", "-", source="(let return Int 42) (eval (call print return))").stdout, "42\n")

    def test_postfix_range_and_chain_grouping(self):
        src = """
(let key _ (keypath String count))
(let actual Int (. (keypath String count) hashValue))
(let negative (of PartialRangeFrom Int) (from -4))
(let maybe (opt String) "a")
(let nested _ (call (. (group (?. maybe count)) map)
  (lambda ((x Int)) Int (do (return (+ x 1))))))
(eval (call print (== actual (. key hashValue)) (. negative lowerBound) (?? nested 0)))
"""
        self.assertEqual(self.cli("run", "-", source=src).stdout, "true -4 2\n")

    def test_semantic_example_and_vocabulary(self):
        self.assertEqual(self.cli("run", ROOT / "examples/evaluator.sg").stdout, "[6, 7, 42]\n")
        self.assertIn("splat", json.loads(self.cli("spec", "expr").stdout))
