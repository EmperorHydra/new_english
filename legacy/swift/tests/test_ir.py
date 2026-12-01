import unittest
from dataclasses import FrozenInstanceError

from ir import MAX_DEPTH, Fault, canonical, parse


class ReaderTests(unittest.TestCase):
    def test_comments_nesting_and_positions(self):
        roots = parse('; hello\r\n  (add 3 ; comment\r (sub 2 1))\n()')
        expr, empty = roots
        self.assertEqual((expr.tag, expr.line, expr.column), ("list", 2, 3))
        head, number, nested = expr.children
        self.assertEqual((head.value, head.column), ("add", 4))
        self.assertEqual(number.value, "3")
        self.assertEqual((nested.line, nested.column), (3, 2))
        self.assertEqual(empty.children, ())
        with self.assertRaises(FrozenInstanceError):
            head.value = "sub"

    def test_canonical_json_strings_roundtrip(self):
        source = r'(log "a;() b\t\n\"" "\uD83D\uDE00") ; comment' + '\n(foo)'
        expected = r'(log "a;() b\t\n\"" "\ud83d\ude00")' + "\n(foo)\n"
        self.assertEqual(parse(source)[0].children[2].value, "😀")
        self.assertEqual(canonical(parse(source)), expected)
        self.assertEqual(canonical(parse(expected)), expected)
        self.assertEqual(canonical(parse("; empty\n")), "")

    def test_bad_forms_report_position(self):
        for source, pos in [
            (" \n)", (2, 1)),
            ("(x\n (y", (2, 2)),
            (r'(x "\q")', (1, 5)),
            ('(x "line\nbreak")', (1, 9)),
            (r'(x "\uD800")', (1, 4)),
            (r'("\uDC00")', (1, 2)),
        ]:
            with self.subTest(source=source), self.assertRaises(Fault) as err:
                parse(source)
            node = err.exception.node
            self.assertEqual((node.line, node.column), pos)
            self.assertTrue(err.exception.message)

    def test_depth_limit_accepts_boundary(self):
        valid = "(" * MAX_DEPTH + ")" * MAX_DEPTH
        self.assertEqual(canonical(parse(valid)), valid + "\n")
        with self.assertRaises(Fault) as err:
            parse("(" + valid)
        self.assertEqual(err.exception.node.column, MAX_DEPTH + 1)
