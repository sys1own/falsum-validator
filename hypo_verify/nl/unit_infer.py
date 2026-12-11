"""Q^7 dimensional inference for empirical coefficients whose prompt gives no unit (`unit == "unknown"`).

Every unknown coefficient `k` gets a 7-vector of rational SI exponents `u_k`. Each equation contributes linear
constraints over those vectors (all seven components share one coefficient matrix, so a single exact Gaussian
elimination over `Fraction` solves them together):

* multiplicative / power structure (`a*b`, `a/b`, `a^q` with a constant rational `q`, `sqrt`),
* additive homogeneity (`a + b`, `a - b`, `min`/`max`/`abs`, both sides of `lhs = rhs`),
* transcendental arguments are dimensionless (`exp`, `log`, `sin`, ..., a variable exponent's base and the exponent).

Only coefficients whose vector is *uniquely determined* are assigned, and each assignment is recorded as an
`InferredCoefficientUnit` ledger note plus an advisory. An under-determined or contradictory system leaves the unit
`unknown`, so the compiler still fails closed with `E_UNIT_UNKNOWN`. Claims are deliberately not used as constraints:
`E_CLAIM_UNIT_MISMATCH` stays fully fail-closed and inference can never be steered toward making a claim typecheck.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from hypo_verify.ir.expr_ast import Binary, Call, Cmp, Cond, Const, Expr, Rand, Sym, Unary, parse_expr
from hypo_verify.ir.units import UnitError, parse_unit
from hypo_verify.nl.contracts import IntentBlueprint, IntentEquation

_UNKNOWN = frozenset({"unknown", "?", "tbd"})
_COEFFICIENT_ROLES = frozenset({"parameter", "constant"})
_TRANSCENDENTAL = frozenset({"exp", "log", "ln", "log10", "log2", "sin", "cos", "tan", "tanh", "sinh", "cosh",
                             "asin", "acos", "atan", "erf", "erfc", "normal_cdf"})
_ADDITIVE_FUNCS = frozenset({"abs", "min", "max", "fmin", "fmax", "sign"})
_ODE_LHS = re.compile(r"^\s*d\(\s*([A-Za-z_]\w*)\s*\)\s*/\s*d([A-Za-z_]\w*)\s*$")
_BASES = ("kg", "m", "s", "A", "K", "mol", "cd")  # SI order used by `ir.units`: [M, L, T, I, Theta, N, J]
_Vec = tuple[Fraction, ...]
_ZERO: _Vec = (Fraction(0),) * 7


class _Skip(Exception):
    """The expression cannot be expressed as linear dimension constraints (unsupported node / opaque unit)."""


@dataclass(frozen=True)
class _Form:
    """dim = const + sum(coef[k] * u_k)."""

    const: _Vec
    coef: tuple[tuple[str, Fraction], ...]

    @staticmethod
    def known(v: _Vec) -> "_Form":
        return _Form(v, ())

    def scale(self, q: Fraction) -> "_Form":
        return _Form(tuple(c * q for c in self.const), tuple((k, c * q) for k, c in self.coef if c * q != 0))

    def plus(self, other: "_Form", sign: int = 1) -> "_Form":
        const = tuple(a + sign * b for a, b in zip(self.const, other.const))
        acc: dict[str, Fraction] = dict(self.coef)
        for k, c in other.coef:
            acc[k] = acc.get(k, Fraction(0)) + sign * c
        return _Form(const, tuple(sorted((k, c) for k, c in acc.items() if c != 0)))

    @property
    def is_zero_const(self) -> bool:
        return all(c == 0 for c in self.const)


@dataclass(frozen=True)
class UnitInference:
    blueprint: IntentBlueprint
    inferred: tuple[tuple[str, str], ...] = ()
    ledger_notes: tuple[str, ...] = ()
    advisories: tuple[str, ...] = ()


def format_unit(vec: _Vec) -> str:
    """Render a Q^7 exponent vector as a unit string `ir.units.parse_unit` reads back exactly ('1' if dimensionless)."""
    parts: list[str] = []
    for base, e in zip(_BASES, vec):
        if e == 0:
            continue
        if e == 1:
            parts.append(base)
        elif e.denominator == 1:
            parts.append(f"{base}^{e.numerator}")
        else:
            parts.append(f"{base}^({e.numerator}/{e.denominator})")
    return "*".join(parts) if parts else "1"


class _Collector:
    def __init__(self, known: dict[str, _Vec], unknown: frozenset[str]) -> None:
        self.known = known
        self.unknown = unknown
        self.constraints: list[tuple[_Form, str]] = []  # form == 0, with its origin label

    def _require_equal(self, a: _Form, b: _Form, origin: str) -> None:
        self.constraints.append((a.plus(b, -1), origin))

    def form(self, node: Expr, origin: str) -> _Form:
        if isinstance(node, Const) or isinstance(node, Rand):
            return _Form.known(_ZERO)
        if isinstance(node, Sym):
            if node.name in self.unknown:
                unit_vec = [Fraction(0)] * 7
                return _Form(tuple(unit_vec), ((node.name, Fraction(1)),))
            if node.name in self.known:
                return _Form.known(self.known[node.name])
            raise _Skip(node.name)
        if isinstance(node, Unary):
            return self.form(node.arg, origin)
        if isinstance(node, Cond):
            a, b = self.form(node.then_expr, origin), self.form(node.else_expr, origin)
            self._require_equal(a, b, origin)
            return a
        if isinstance(node, Binary):
            a, b = self.form(node.lhs, origin), self.form(node.rhs, origin)
            if node.op in ("add", "sub"):
                self._require_equal(a, b, origin)
                return a
            if node.op == "mul":
                return a.plus(b)
            if node.op == "div":
                return a.plus(b, -1)
            if node.op == "pow":
                q = _const_rational(node.rhs)
                if q is not None:
                    return a.scale(q)
                # Variable exponent: exponent and base must both be dimensionless (never invent a dimensional power).
                self.constraints.append((b, origin))
                self.constraints.append((a, origin))
                return _Form.known(_ZERO)
            raise _Skip(node.op)
        if isinstance(node, Call):
            fn = node.fn.lower()
            args = [self.form(a, origin) for a in node.args]
            if fn == "sqrt" and len(args) == 1:
                return args[0].scale(Fraction(1, 2))
            if fn in _TRANSCENDENTAL:
                for a in args:
                    self.constraints.append((a, origin))
                return _Form.known(_ZERO)
            if fn in _ADDITIVE_FUNCS and args:
                for other in args[1:]:
                    self._require_equal(args[0], other, origin)
                return _Form.known(_ZERO) if fn == "sign" else args[0]
            raise _Skip(fn)
        raise _Skip(type(node).__name__)

    def equation(self, e: IntentEquation, state_of: dict[str, str]) -> None:
        origin = f"equations:{e.id}"
        if e.form not in ("ode", "algebraic_explicit", "implicit_residual", "fixed_point_map"):
            return
        rhs = self.form(parse_expr(e.rhs), origin)
        lhs_text = e.lhs.strip()
        m = _ODE_LHS.match(lhs_text)
        if m:
            num, den = m.group(1), m.group(2)
            lhs = self.form(Sym(name=num), origin).plus(self.form(Sym(name=den), origin), -1)
        elif lhs_text in ("", "0"):
            return  # implicit residual: homogeneity inside `rhs` was already collected
        else:
            lhs = self.form(parse_expr(lhs_text), origin)
        self._require_equal(lhs, rhs, origin)


def _const_rational(node: Expr) -> Fraction | None:
    from hypo_verify.nl.expressions import eval_constant_expr

    return eval_constant_expr(node)


def _solve(constraints: list[tuple[_Form, str]], names: list[str]) -> tuple[dict[str, _Vec], list[str]]:
    """Exact RREF over Q. Returns (uniquely determined vectors, origins of contradictory constraints)."""
    index = {n: i for i, n in enumerate(names)}
    n = len(names)
    rows: list[tuple[list[Fraction], list[Fraction], str]] = []
    for form, origin in constraints:
        if not form.coef:
            continue  # no unknown involved: plain unit algebra downstream owns this check
        coef = [Fraction(0)] * n
        for k, c in form.coef:
            coef[index[k]] = c
        rows.append((coef, [-c for c in form.const], origin))
    pivots: list[int] = []
    r = 0
    for col in range(n):
        piv = next((i for i in range(r, len(rows)) if rows[i][0][col] != 0), None)
        if piv is None:
            continue
        rows[r], rows[piv] = rows[piv], rows[r]
        pc, pv, po = rows[r]
        inv = 1 / pc[col]
        rows[r] = ([x * inv for x in pc], [x * inv for x in pv], po)
        for i in range(len(rows)):
            if i != r and rows[i][0][col] != 0:
                f = rows[i][0][col]
                ci, vi, oi = rows[i]
                rows[i] = ([a - f * b for a, b in zip(ci, rows[r][0])], [a - f * b for a, b in zip(vi, rows[r][1])], oi)
        pivots.append(col)
        r += 1
    bad = [o for c, v, o in rows if all(x == 0 for x in c) and any(x != 0 for x in v)]
    if bad:
        return {}, sorted(set(bad))
    solved: dict[str, _Vec] = {}
    for ri, col in enumerate(pivots):
        c, v, _ = rows[ri]
        if all(c[j] == 0 for j in range(n) if j != col):
            solved[names[col]] = tuple(v)
    return solved, []


def infer_unknown_units(bp: IntentBlueprint) -> UnitInference:
    """Assign units to `unknown` empirical coefficients only when the equations determine them uniquely."""
    unknown = frozenset(
        s.name for s in bp.symbols if s.role in _COEFFICIENT_ROLES and s.unit.strip().lower() in _UNKNOWN
    )
    if not unknown:
        return UnitInference(bp)
    known: dict[str, _Vec] = {}
    for s in bp.symbols:
        if s.name in unknown:
            continue
        try:
            known[s.name] = tuple(parse_unit(s.unit).dim)  # type: ignore[assignment]
        except (UnitError, ValueError):
            continue  # opaque unit: any constraint touching this symbol is skipped
    names = sorted(unknown)
    collector = _Collector(known, unknown)
    for e in bp.equations:
        before = len(collector.constraints)
        try:
            collector.equation(e, {})
        except (_Skip, ValueError, KeyError):
            del collector.constraints[before:]  # all-or-nothing per equation
    solved, contradictions = _solve(collector.constraints, names)
    if contradictions:
        note = "dimensional_inference_contradiction:" + ",".join(contradictions)
        return UnitInference(
            bp,
            ledger_notes=(note,),
            advisories=(f"Dimensional inference found contradictory unit constraints in {', '.join(contradictions)}; "
                        f"coefficient units stay unknown (fail closed).",),
        )
    if not solved:
        return UnitInference(bp)
    inferred = tuple((k, format_unit(solved[k])) for k in names if k in solved)
    by_name = dict(inferred)
    symbols = [s.model_copy(update={"unit": by_name[s.name]}) if s.name in by_name else s for s in bp.symbols]
    notes = tuple(f"InferredCoefficientUnit:{k}={u}" for k, u in inferred)
    adv = tuple(
        f"InferredCoefficientUnit: {k} has no stated unit; the model equations determine it uniquely as [{u}]." for k, u in inferred
    )
    return UnitInference(bp.model_copy(update={"symbols": symbols}), inferred, notes, adv)
