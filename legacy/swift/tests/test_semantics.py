"""Executable language semantics and native rejection tests through the public CLI."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "sprig"
NATIVE = platform.system() == "Darwin" and platform.machine() == "arm64" and shutil.which("swiftc")

SHELF = """
(protocol Shelf
  (associatedtype Item)
  (require-subscript (params (p _ index Int)) Item (access get set))
  (require-init (params (p items items (array Item)))))
(struct Basket (generic T) (conforms Shelf)
  (typealias Item T)
  (var items (array T))
  (init (params (p items items (array T))) (do (set (. self items) items)))
  (subscript (params (p _ i Int)) T (accessors
    (get (do (return (at items i))))
    (set value (do (set (at items i) value))))))
(enum Stop (conforms Error) (case done))
(fn bump (params (p _ source (opt Int))) Int (effects throws)
  (do (guard (bind value source) (do (throw (. Stop done))))
      (var answer Int 0)
      (label outer (for i (..< 0 value) (do
        (if (== i 2) (do (continue outer))
          (if (== i 4) (do (break outer)) (do (update += answer i)))))))
      (repeat (do (update += answer 1)) (< answer 5))
      (return answer)))
(var basket (of Basket Int) (call Basket (: items (array 0 2 4))))
(do-catch (do (defer (do (eval (call print "deferred"))))
              (set (at basket 1) (try (call bump 5)))
              (eval (call print (at basket 1)))
              (eval (try (call bump nil))))
          (catch (do (eval (call print error)))))
"""


@unittest.skipUnless(NATIVE, "requires Apple Silicon macOS and swiftc")
class SemanticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.env = os.environ.copy()
        cls.env.setdefault("SPRIG_MODULE_CACHE", str(Path(temp.name) / "cache"))

    def invoke(self, action, text):
        return subprocess.run(
            [str(CLI), action, "--json", "-"], input=text,
            text=True, capture_output=True, env=self.env,
        )

    def test_generic_protocol_subscript_control_flow_and_error(self):
        result = self.invoke("run", SHELF)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "5\ndeferred\ndone\n")

    def test_empty_return_ends_statement_before_following_call(self):
        source = """
(fn early (params) Void (do (return) (eval (call print "unreachable"))))
(eval (call early))
(eval (call print "finished"))
"""
        result = self.invoke("run", source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "finished\n")

    def test_native_rejections_have_source_locations(self):
        cases = [
            ("(let x Int 1)\n(set x 2)", 2, "assign"),
            ("(protocol R (require-var size Int))\n(struct Empty (conforms R))", 2, "conform"),
        ]
        for source, line, expected in cases:
            with self.subTest(source=source):
                result = self.invoke("check", source)
                self.assertNotEqual(result.returncode, 0)
                records = [json.loads(text) for text in result.stderr.splitlines()]
                failures = [r for r in records if r["severity"] == "error"]
                self.assertTrue(any(
                    r.get("file") == "-" and r.get("line") == line
                    and r.get("phase") == "native" and expected in r["message"]
                    for r in failures
                ), result.stderr)
