"""Symbols.py
LadyBug build system

Resolve linked labels and supported integer assembly equates for native tests.

Ownership: Assembly symbol lookup and required-symbol diagnostics.
Dependencies: Python AST and normalized linked symbols; no compiler or emulator.
"""

import ast
import operator
import re


class Symbols(dict):
    """Linked symbols plus supported compiler equates, with diagnostics on missing access."""

    _OPERATIONS = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.LShift: operator.lshift,
        ast.RShift: operator.rshift,
        ast.BitOr: operator.or_,
        ast.BitAnd: operator.and_,
    }

    def __init__(self, linked, listing=""):
        super().__init__(linked)
        self._unresolved = dict(re.findall(r"^(\w+)\s*=\s*(.+)$", listing, re.M))
        pending = {name: expression for name, expression in self._unresolved.items() if name not in self}
        remaining = {}
        while pending:
            remaining = {}
            for name, expression in pending.items():
                try:
                    expression = expression.split(";", 1)[0].strip()
                    expression = re.sub(r"\$([0-9a-fA-F]+)", r"0x\1", expression)
                    self[name] = self._evaluate(ast.parse(expression, mode="eval").body)
                except (KeyError, ValueError, SyntaxError, TypeError):
                    remaining[name] = expression
            if len(remaining) == len(pending):
                break
            pending = remaining
        self._unresolved = remaining if pending else {}

    def __missing__(self, name):
        expression = self._unresolved.get(name)
        if expression is not None:
            raise KeyError(f"Unresolved assembly symbol {name!r}: {expression}")
        raise KeyError(f"Unknown linked symbol: {name!r}")

    def _evaluate(self, node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.Name):
            return self[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in self._OPERATIONS:
            return self._OPERATIONS[type(node.op)](self._evaluate(node.left), self._evaluate(node.right))
        raise ValueError("Unsupported assembly equate")
