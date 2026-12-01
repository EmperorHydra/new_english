from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sprig64.codec import line_bytes


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "sumbytes.jsonl"
PATCH = ROOT / "examples" / "start-at-one.patch.jsonl"


def cli(*args, data=b"", status=0):
    run = subprocess.run([sys.executable, str(ROOT / "sprig"), *map(str, args)],
                         input=data, capture_output=True)
    if run.returncode != status:
        raise AssertionError((args, run.returncode, run.stdout, run.stderr))
    return run


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sprig editor ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "file.s64"
        cli("pack", SOURCE, "-o", self.source)

    def test_pack_numeric_unpack_and_inspection(self):
        numeric = cli("unpack", self.source, "--numeric").stdout
        self.assertEqual(cli("pack", "-", "-o", "-", data=numeric).stdout, self.source.read_bytes())
        self.assertEqual(cli("unpack", self.source).stdout, SOURCE.read_bytes())
        self.assertEqual(self.source.read_bytes(), SOURCE.with_suffix(".s64").read_bytes())
        self.assertEqual(cli("obj", SOURCE, "-o", "-").stdout, cli("obj", self.source, "-o", "-").stdout)
        context = cli("inspect", self.source, "--id", 32, "--context", 1).stdout
        self.assertEqual([json.loads(line)[0] for line in context.splitlines()], [31, 32, 33])
        info = json.loads(cli("check", self.source).stdout)
        self.assertEqual(info["sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        info = json.loads(cli("listing", self.source, "--id", 22).stdout)
        self.assertEqual(info["words"], ["90000001", "91000021"])
        self.assertEqual([r["type"] for r in info["relocations"]], ["PAGE21", "PAGEOFF12"])

    def test_atomic_transaction_and_stale_revision(self):
        original = self.source.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        changes = [["before", 32, [101, "nop"]], ["after", 32, [102, "nop"]], ["delete", 101],
                   ["replace", 32, "li", 0, 1]]
        cli("edit", self.source, "-", "--expect", digest, data=b"".join(map(line_bytes, changes)))
        changed = self.source.read_bytes()
        self.assertNotEqual(changed, original)
        rows = [json.loads(row) for row in cli("inspect", self.source, "--id", 32, "--context", 1).stdout.splitlines()]
        self.assertEqual(rows, [[31, "mov", "x1", "x0"], [32, "li", "x0", 1], [102, "nop"]])
        bad = cli("edit", self.source, PATCH, "--expect", digest, status=1)
        self.assertEqual(json.loads(bad.stderr)["code"], "revision")
        bad = cli("edit", self.source, "-", data=b'["delete",33]\n["replace",32,"li",0,7]\n', status=1)
        self.assertEqual(json.loads(bad.stderr)["record"], 38)
        self.assertEqual(self.source.read_bytes(), changed)

    def test_operand_repair_without_loading_a_valid_program_first(self):
        broken = self.folder / "broken.jsonl"
        broken.write_bytes(b'[1,"func","main"]\n[2,"li","v9",42]\n[3,"ret"]\n[4,"end"]\n')
        error = json.loads(cli("check", broken, status=1).stderr)
        self.assertEqual((error["file"], error["record"], error["operand"], error["line"]),
                         (str(broken), 2, 0, 2))
        self.assertEqual(json.loads(cli("inspect", broken, "--id", 2).stdout), [2, "li", "v9", 42])
        cli("edit", broken, "-", "-o", self.source, data=b'["replace",2,"li","x0",42]\n')
        self.assertEqual(json.loads(cli("inspect", self.source, "--id", 2).stdout), [2, "li", "x0", 42])

    def test_concurrent_in_place_edits_preserve_both_updates(self):
        patches = [line_bytes(["after", anchor, [rid, "nop"]]) for anchor, rid in ((11, 91), (51, 92))]
        with ThreadPoolExecutor(max_workers=2) as workers:
            list(workers.map(lambda p: cli("edit", self.source, "-", data=p), patches))
        for rid in (91, 92):
            self.assertEqual(json.loads(cli("inspect", self.source, "--id", rid).stdout), [rid, "nop"])

    def test_failed_patch_identifies_patch_line_and_preserves_file(self):
        initial = self.source.read_bytes()
        for patch, code, rid in (
            (b'["replace",32,"li",0,4]\n["replace",34,"ld8",0,1,-1]\n', "operand", 34),
            (b'["after",32,[33,"nop"]]\n', "duplicate_id", 33),
            (b'["delete",999]\n', "missing_record", 999),
        ):
            with self.subTest(patch=patch):
                detail = json.loads(cli("edit", self.source, "-", data=patch, status=1).stderr)
                self.assertEqual((detail["code"], detail["record"], detail["file"]), (code, rid, "-"))
                self.assertEqual(self.source.read_bytes(), initial)

    def test_benchmark_measures_both_sources(self):
        result = json.loads(cli("bench", self.source, "--samples", 3, "--batch", 1, "--patch", PATCH).stdout)
        formats = result["load"]["formats"]
        self.assertEqual(formats["binary"]["bytes"], self.source.stat().st_size)
        self.assertEqual(formats["named_jsonl"]["bytes"], SOURCE.stat().st_size)
        self.assertGreater(formats["numeric_jsonl"]["median_us"], 0)
        self.assertEqual(result["authoring"]["utf8_bytes"]["edit_jsonl"], PATCH.stat().st_size)

    def test_output_protection(self):
        original = self.source.read_bytes()
        self.assertEqual(json.loads(cli("obj", self.source, "-o", self.source, status=1).stderr)["code"], "output")
        self.assertEqual(self.source.read_bytes(), original)
