"""Run with: python3 -m unittest discover lsp-assist/tests"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from client import ToolError
from deletion import removal
from edits import edited, split_lines
from reading import outline
from symbols import extent, matching, one, symbols_in

FUNCTION, CLASS, OBJECT, VARIABLE = 12, 5, 19, 13


def item(name, kind, first, last, end=99, children=(), start=0):
    where = {"start": {"line": first, "character": start}, "end": {"line": last, "character": end}}
    return {"name": name, "kind": kind, "range": where, "selectionRange": where, "children": list(children)}


class Client:
    def __init__(self, text, items):
        self.text, self.items = text, items

    def open(self, path):
        return self.text

    def call(self, method, params):
        return self.items


def symbols(*items):
    return symbols_in(Client("", items), Path("/a"))


class FindingTest(unittest.TestCase):
    def test_a_bare_name_means_the_top_level_symbol(self):
        found = symbols(item("A", CLASS, 0, 5, children=[item("run", 6, 1, 2)]), item("run", FUNCTION, 7, 8))
        self.assertEqual([s.names for s in matching(found, "run")], [("run",)])
        self.assertEqual([s.names for s in matching(found, "A.run")], [("A", "run")])

    def test_a_rust_impl_is_named_after_its_type(self):
        found = symbols(item("Job", 23, 0, 1), item("impl<T> fmt::Display for Job<T>", OBJECT, 3, 9,
                                                    children=[item("fmt", FUNCTION, 4, 8)]))
        self.assertEqual(len(matching(found, "Job.fmt")), 1)
        self.assertEqual(len(matching(found, "Job")), 2)

    def test_a_change_needs_one_symbol(self):
        client = Client("", [item("f", FUNCTION, 0, 1), item("f", FUNCTION, 3, 4)])
        with self.assertRaises(ToolError):
            one(client, Path("/a"), "f")
        self.assertEqual(one(client, Path("/a"), "f", 4).name_line, 3)

    def test_an_outline_leaves_out_local_names(self):
        found = symbols(item("f", FUNCTION, 0, 2, children=[item("x", VARIABLE, 1, 1)]))
        self.assertEqual(outline(["def f():\n", "  x = 1\n", "  return x\n"], found), ["      1-3  def f():"])


class RemovalTest(unittest.TestCase):
    def remove(self, text, *place, **more):
        symbol, = symbols(item("f", FUNCTION, *place, **more))
        lines = split_lines(text)
        return edited(text, [removal(lines, symbol, *extent(lines, symbol))])

    def test_comments_and_annotations_go_too(self):
        self.assertEqual(self.remove("a\n\n// x\n@B\nf\n\nz\n", 4, 4, 1), "a\n\nz\n")

    def test_a_shebang_stays(self):
        self.assertEqual(self.remove("#!/bin/x\nf\nz\n", 1, 1, 1), "#!/bin/x\nz\n")

    def test_no_blank_lines_are_left_at_the_end(self):
        self.assertEqual(self.remove("a\n\nf\n", 2, 2, 1), "a\n")
        self.assertEqual(self.remove("a\n\nf", 2, 2, 1), "a\n")

    def test_other_code_on_the_line_is_refused(self):
        with self.assertRaises(ToolError):
            self.remove("const f = 1, b = 2\n", 0, 0, 11, start=6)


if __name__ == "__main__":
    unittest.main()
