import unittest
from unittest.mock import patch

from ir import MAX_DEPTH, Fault, canonical, parse
from structural import from_data, replace, to_data


class TreeTests(unittest.TestCase):
    def test_json_round_trip_and_source_positions(self):
        source = '(x "a b" () "☀")\n("x" 3)'
        data = [["x", {"s": "a b"}, [], {"s": "☀"}], [{"s": "x"}, "3"]]
        self.assertEqual(to_data(parse(source)), data)
        self.assertEqual(to_data(from_data(data)), data)
        self.assertEqual(from_data(data), parse(canonical(parse(source))))
        self.assertEqual(from_data([]), [])

    def test_invalid_json_trees(self):
        for data in [
            "foo", None, [""], ["a b"], ["("], [";"], ['"x"'], ["\ud800"],
            [[] , {"s": "\udfff"}], [{"s": False}], [{"s": "x", "t": "x"}],
            [3], [True], [{}],
        ]:
            with self.subTest(data=data), self.assertRaises(Fault):
                from_data(data)

    def test_nesting_and_node_limits(self):
        item = "end"
        for _ in range(MAX_DEPTH):
            item = [item]
        self.assertEqual(to_data(from_data([item])), [item])
        with self.assertRaises(Fault):
            from_data([[item]])
        with patch("structural.MAX_NODES", 3):
            self.assertEqual(to_data(from_data([["x", "y"]])), [["x", "y"]])
            with self.assertRaises(Fault):
                from_data([["x", "y", "z"]])
            with self.assertRaises(Fault):
                to_data(parse("(x y z)"))

    def test_replace_root_head_and_operand(self):
        original = parse("(head (add 1 2))\n(next)")
        changed = replace(original, "0.1.2", "(sub 5 2)")
        self.assertEqual(canonical(changed), "(head (add 1 (sub 5 2)))\n(next)\n")
        self.assertIs(original[1], changed[1])
        self.assertIs(original[0].children[0], changed[0].children[0])
        renamed = replace(changed, "0.1.0", "sum")
        self.assertEqual(canonical(renamed), "(head (sum 1 (sub 5 2)))\n(next)\n")
        self.assertEqual(canonical(replace(original, "1", '""')), '(head (add 1 2))\n""\n')
        self.assertEqual(canonical(original), "(head (add 1 2))\n(next)\n")

    def test_rejected_paths_and_replacements(self):
        roots = parse("(head)")
        for path in ["", ".", "1", "-1", "00", "0.٠", "0.1", "0.0.0", "9" * 5000]:
            with self.subTest(path=path), self.assertRaises(Fault) as err:
                replace(roots, path, "x")
            self.assertIsNone(err.exception.node)
        for source in ["one two", "; no form"]:
            with self.subTest(source=source), self.assertRaises(Fault):
                replace(roots, "0", source)
        nested = "(" * MAX_DEPTH + "x" + ")" * MAX_DEPTH
        with self.assertRaises(Fault):
            replace(roots, "0.0", nested)
        with patch("structural.MAX_NODES", 2), self.assertRaises(Fault):
            replace(roots, "0.0", "(child)")
