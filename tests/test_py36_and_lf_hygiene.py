"""Verify 100% Unix LF line endings (safe for Windows->Linux scp) and Python 3.6.9 AST compatibility."""

import ast
import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


class TestPy36AndLFHygiene(unittest.TestCase):
    def test_zero_crlf_bytes_in_repository(self):
        offenders = []
        for dirpath, dirnames, filenames in os.walk(REPO_ROOT):
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", ".venv", "dist")]
            for fname in filenames:
                if fname.endswith(".pyc"):
                    continue
                full = os.path.join(dirpath, fname)
                with open(full, "rb") as fh:
                    raw = fh.read()
                if b"\r" in raw:
                    offenders.append(os.path.relpath(full, REPO_ROOT))
        self.assertEqual(offenders, [], "Files contain Windows CR/CRLF bytes: {}".format(offenders))

    def test_python_36_ast_and_stdlib_compatibility(self):
        py_files = [os.path.join(REPO_ROOT, "armath-repo-guard"), os.path.join(REPO_ROOT, "scripts", "build.py")]
        for dirpath, dirnames, filenames in os.walk(os.path.join(REPO_ROOT, "src")):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fname in filenames:
                if fname.endswith(".py"):
                    py_files.append(os.path.join(dirpath, fname))

        errors = []
        for path in py_files:
            with open(path, "r", encoding="utf-8") as fh:
                src = fh.read()
            tree = ast.parse(src, filename=path)
            rel = os.path.relpath(path, REPO_ROOT)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    if node.module == "__future__" and any(a.name == "annotations" for a in node.names):
                        errors.append("{}: __future__.annotations requires Python 3.7+".format(rel))
                    if node.module == "dataclasses":
                        errors.append("{}: dataclasses requires Python 3.7+".format(rel))
                elif isinstance(node, ast.Import):
                    if any(a.name == "dataclasses" for a in node.names):
                        errors.append("{}: dataclasses requires Python 3.7+".format(rel))
                elif isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg in ("capture_output", "dirs_exist_ok"):
                            errors.append("{}: kwarg '{}' requires Python 3.7+/3.8+".format(rel, kw.arg))
                elif hasattr(ast, "NamedExpr") and isinstance(node, ast.NamedExpr):
                    errors.append("{}: walrus ':=' requires Python 3.8+".format(rel))
                elif hasattr(ast, "Match") and isinstance(node, ast.Match):
                    errors.append("{}: match/case requires Python 3.10+".format(rel))
        self.assertEqual(errors, [], "Python 3.6 compatibility violations:\n" + "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
