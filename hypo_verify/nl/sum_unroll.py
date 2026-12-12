"""Unroll ``sum_{i=a}^{b} (body)`` with literal bounds into explicit terms (`nl`, layer 2).

An expression is one closed-form scalar formula, so an indexed sum cannot be parsed. A SHORT sum with integer-literal bounds is
exactly the explicit sum of its terms, which the grammar can express, so it is rewritten before compilation. Rules (all fail closed
with `SumUnrollError`; nothing is guessed):

* the body MUST be parenthesised (`sum_{i=1}^{16} (term)`): where an unparenthesised body ends is ambiguous in print, and a wrong
  guess would silently change the formula;
* bounds are integers, declared integer constants, or integer arithmetic over those and the enclosing indices; the range must be
  non-empty and at most `MAX_TERMS` terms (`MAX_TOTAL_TERMS` after nesting);
* the index is replaced only as a whole identifier, so `x_i` is never touched (an indexed symbol stays an unresolved reference);
* a random call inside the body is unrolled to one call PER TERM; `draw_streams` then gives every copy its own stream, so the
  terms are independent draws, which is what a sum over independent trials means. A symbol that names a random variable is shared
  by the terms (one draw), exactly as it would be in the written formula without an index.

Arithmetic on bounds is evaluated with a tiny integer walker over `ast` nodes: no `eval`, no `exec`.
"""
from __future__ import annotations

import ast
import re
from typing import Mapping

MAX_TERMS = 64
MAX_TOTAL_TERMS = 512

_HEAD = re.compile(r"(?<![A-Za-z0-9_])\\?sum_?\{\s*([A-Za-z][A-Za-z0-9]*)\s*=\s*([^{}^]+?)\s*\}\s*\^\s*(\{[^{}]+\}|[A-Za-z0-9_+\-]+)")


class SumUnrollError(ValueError):
    """The sum cannot be unrolled soundly; the message is user-facing."""


def _int_value(text: str, env: Mapping[str, int]) -> int:
    try:
        tree = ast.parse(text.strip().strip("{}").strip(), mode="eval")
    except SyntaxError as exc:
        raise SumUnrollError(f"sum bound {text!r} is not integer arithmetic") from exc

    def walk(n: ast.AST) -> int:
        if isinstance(n, ast.Constant) and isinstance(n.value, int) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in env:
            return env[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = walk(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult)):
            a, b = walk(n.left), walk(n.right)
            return a + b if isinstance(n.op, ast.Add) else a - b if isinstance(n.op, ast.Sub) else a * b
        raise SumUnrollError(f"sum bound {text!r} must be an integer literal, a declared integer constant, or integer arithmetic over them")

    return walk(tree.body)


def _group(text: str, start: int) -> tuple[str, int]:
    """The parenthesised group opening at ``start`` (after optional spaces): ``(inner, index after the closing paren)``."""
    i = start
    while i < len(text) and text[i] == " ":
        i += 1
    if i >= len(text) or text[i] != "(":
        raise SumUnrollError("the body of a sum must be parenthesised: write sum_{i=1}^{n} (term)")
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
    raise SumUnrollError("unbalanced parentheses in the body of a sum")


def has_indexed_sum(text: str) -> bool:
    return _HEAD.search(text or "") is not None or re.search(r"(?<![A-Za-z0-9_])\\?sum_?\{", text or "") is not None


def unroll_sums(text: str, constants: Mapping[str, int] | None = None) -> tuple[str, int]:
    """Return ``(text without indexed sums, number of terms generated)``; ``text`` is returned unchanged when it has none."""
    env = dict(constants or {})
    total = 0

    def expand(t: str, depth: int) -> str:
        nonlocal total
        if depth > 6:
            raise SumUnrollError("sums are nested too deeply")
        m = _HEAD.search(t)
        if m is None:
            if re.search(r"(?<![A-Za-z0-9_])\\?sum_?\{", t):
                raise SumUnrollError("unreadable sum: write sum_{i=a}^{b} (term) with integer bounds")
            return t
        idx, lo_text, hi_text = m.group(1), m.group(2), m.group(3)
        lo, hi = _int_value(lo_text, env), _int_value(hi_text, env)
        if hi < lo:
            raise SumUnrollError(f"sum over {idx} from {lo} to {hi} is empty")
        if hi - lo + 1 > MAX_TERMS:
            raise SumUnrollError(f"sum over {idx} has {hi - lo + 1} terms (limit {MAX_TERMS})")
        body, end = _group(t, m.end())
        terms = []
        for k in range(lo, hi + 1):
            total += 1
            if total > MAX_TOTAL_TERMS:
                raise SumUnrollError(f"nested sums expand to more than {MAX_TOTAL_TERMS} terms")
            terms.append("(" + expand_with(body, idx, k, depth + 1) + ")")
        return t[:m.start()] + "(" + " + ".join(terms) + ")" + expand(t[end:], depth)

    def expand_with(body: str, idx: str, value: int, depth: int) -> str:
        sub = re.sub(rf"(?<![A-Za-z0-9_.\\]){re.escape(idx)}(?![A-Za-z0-9_])", f"({value})", body)
        return expand(sub, depth)

    return expand(text, 0), total
