"""Safe evaluator for Corn Feed pack formulas.

Pack formulas are tiny JavaScript expressions (the same strings the browser previews run and the
After Effects edition turns into expressions), for example ``"[0, c.distance*a*dir]"`` or
``"a > 0.98 ? 0 : 1"``. This module parses that subset into a closure tree; nothing is ever passed
to ``eval``. Supported: numbers, strings, arrays, identifiers, member access (``c.x``,
``Math.sin``), calls, unary ``- + !``, ``* / %``, ``+ -``, comparisons, ``== != === !==``,
``&& ||`` and the ternary ``?:``.
"""

import math
import re

__all__ = ["FormulaError", "compile_formula", "evaluate", "noise"]


class FormulaError(ValueError):
    pass


_TOKEN = re.compile(
    r"\s*(?:(?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"
    r"|(?P<str>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    r"|(?P<id>[A-Za-z_$][A-Za-z0-9_$]*)"
    r"|(?P<op>===|!==|==|!=|<=|>=|&&|\|\||[-+*/%()\[\],.?:!<>]))"
)

MAX_FORMULA = 4000
MAX_DEPTH = 64


def _tokens(src):
    if len(src) > MAX_FORMULA:
        raise FormulaError("formula is too long")
    out, pos = [], 0
    src = src.rstrip()
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m or m.end() == pos:
            raise FormulaError("unexpected character at %d in %r" % (pos, src))
        pos = m.end()
        kind = m.lastgroup
        text = m.group(kind)
        if kind == "num":
            out.append(("num", float(text)))
        elif kind == "str":
            out.append(("str", bytes(text[1:-1], "utf-8").decode("unicode_escape")))
        else:
            out.append((kind, text))
    out.append(("end", None))
    return out


# ---------------------------------------------------------------- runtime helpers

def _truthy(v):
    if isinstance(v, list):
        return True
    if isinstance(v, str):
        return v != ""
    return bool(v) and not (isinstance(v, float) and math.isnan(v))


def _num(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, list):
        raise FormulaError("an array is used where a number is expected")
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("nan")


def _arith(op, x, y):
    if op == "+" and (isinstance(x, str) or isinstance(y, str)):
        return str(x) + str(y)
    if isinstance(x, list) or isinstance(y, list):
        # AE expressions allow vector math; keep it for + - * / with scalars or equal-length vectors
        xs = x if isinstance(x, list) else None
        ys = y if isinstance(y, list) else None
        n = len(xs) if xs is not None else len(ys)
        res = []
        for i in range(n):
            a = xs[i] if xs is not None else x
            b = ys[i] if ys is not None and i < len(ys) else (y if ys is None else 0.0)
            res.append(_arith(op, a, b))
        return res
    a, b = _num(x), _num(y)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        if b == 0:
            return math.copysign(float("inf"), a) if a else float("nan")
        return a / b
    if op == "%":
        if b == 0:
            return float("nan")
        return math.fmod(a, b)
    raise FormulaError(op)


def _cmp(op, x, y):
    if op in ("==", "==="):
        return x == y if not (isinstance(x, (int, float)) and isinstance(y, (int, float))) else _num(x) == _num(y)
    if op in ("!=", "!=="):
        return not _cmp("==", x, y)
    a, b = _num(x), _num(y)
    return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def _fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def _hash(i):
    i = (i * 0x27D4EB2D) & 0xFFFFFFFF
    i ^= i >> 15
    i = (i * 0x85EBCA6B) & 0xFFFFFFFF
    i ^= i >> 13
    return (i & 0xFFFF) / 32767.5 - 1.0


def noise(x):
    """Smooth deterministic 1-D gradient noise in about [-1, 1] (stands in for AE's noise())."""
    x = _num(x)
    i = math.floor(x)
    f = x - i
    g0 = _hash(int(i) & 0xFFFFFFF)
    g1 = _hash((int(i) + 1) & 0xFFFFFFF)
    v = (g0 * f) * (1 - _fade(f)) + (g1 * (f - 1)) * _fade(f)
    return max(-1.0, min(1.0, v * 2.0))


def _clamp(v, lo, hi):
    return max(_num(lo), min(_num(hi), _num(v)))


def _linear(t, a, b, c=None, d=None):
    if c is None:
        t0, t1, v0, v1 = 0.0, 1.0, a, b
    else:
        t0, t1, v0, v1 = _num(a), _num(b), c, d
    t = _num(t)
    if t1 == t0:
        p = 1.0 if t >= t1 else 0.0
    else:
        p = min(1.0, max(0.0, (t - t0) / (t1 - t0)))
    return _arith("+", v0, _arith("*", _arith("-", v1, v0), p))


def _math_round(x):
    return math.floor(_num(x) + 0.5)


MATH = {
    "PI": math.pi, "E": math.e, "LN2": math.log(2), "LN10": math.log(10), "SQRT2": math.sqrt(2),
    "sin": lambda x: math.sin(_num(x)), "cos": lambda x: math.cos(_num(x)), "tan": lambda x: math.tan(_num(x)),
    "asin": lambda x: math.asin(max(-1.0, min(1.0, _num(x)))), "acos": lambda x: math.acos(max(-1.0, min(1.0, _num(x)))),
    "atan": lambda x: math.atan(_num(x)), "atan2": lambda y, x: math.atan2(_num(y), _num(x)),
    "pow": lambda x, y: _safe_pow(_num(x), _num(y)), "exp": lambda x: math.exp(min(700.0, _num(x))),
    "log": lambda x: math.log(_num(x)) if _num(x) > 0 else float("-inf"), "sqrt": lambda x: math.sqrt(_num(x)) if _num(x) >= 0 else float("nan"),
    "abs": lambda x: abs(_num(x)), "floor": lambda x: math.floor(_num(x)), "ceil": lambda x: math.ceil(_num(x)),
    "round": _math_round, "sign": lambda x: (_num(x) > 0) - (_num(x) < 0), "trunc": lambda x: math.trunc(_num(x)),
    "min": lambda *a: min(_num(v) for v in a) if a else float("inf"), "max": lambda *a: max(_num(v) for v in a) if a else float("-inf"),
    "hypot": lambda *a: math.hypot(*[_num(v) for v in a]),
}


def _safe_pow(x, y):
    try:
        r = math.pow(x, y)
    except (OverflowError, ValueError):
        return float("nan")
    return r


GLOBALS = {
    "Math": MATH,
    "nz": noise, "noise": noise,
    "clamp": _clamp, "linear": _linear,
    "true": True, "false": False, "null": None, "undefined": None,
    "degreesToRadians": lambda d: _num(d) * math.pi / 180, "radiansToDegrees": lambda r: _num(r) * 180 / math.pi,
}


# ---------------------------------------------------------------- parser (Pratt)

_BIN = {
    "||": 1, "&&": 2,
    "==": 3, "!=": 3, "===": 3, "!==": 3,
    "<": 4, ">": 4, "<=": 4, ">=": 4,
    "+": 5, "-": 5,
    "*": 6, "/": 6, "%": 6,
}


class _Parser:
    def __init__(self, src):
        self.toks = _tokens(src)
        self.i = 0
        self.src = src

    def peek(self):
        return self.toks[self.i]

    def take(self, value=None):
        t = self.toks[self.i]
        if value is not None and t[1] != value:
            raise FormulaError("expected %r in %r" % (value, self.src))
        self.i += 1
        return t

    def parse(self):
        node = self.expr(0)
        if self.peek()[0] != "end":
            raise FormulaError("unexpected %r in %r" % (self.peek()[1], self.src))
        return node

    def expr(self, min_bp):
        self.depth = getattr(self, "depth", 0) + 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("formula is nested too deeply")
        try:
            return self._expr(min_bp)
        finally:
            self.depth -= 1

    def _expr(self, min_bp):
        left = self.unary()
        while True:
            kind, val = self.peek()
            if kind == "op" and val == "?" and min_bp == 0:
                self.take()
                a = self.expr(0)
                self.take(":")
                b = self.expr(0)
                cond = left
                left = (lambda c, x, y: lambda env: x(env) if _truthy(c(env)) else y(env))(cond, a, b)
                continue
            if kind != "op" or val not in _BIN:
                return left
            bp = _BIN[val]
            if bp <= min_bp:
                return left
            self.take()
            right = self.expr(bp)
            left = self.binary(val, left, right)

    @staticmethod
    def binary(op, l, r):
        if op == "&&":
            return lambda env: (lambda x: r(env) if _truthy(x) else x)(l(env))
        if op == "||":
            return lambda env: (lambda x: x if _truthy(x) else r(env))(l(env))
        if op in ("<", ">", "<=", ">=", "==", "!=", "===", "!=="):
            return lambda env: _cmp(op, l(env), r(env))
        return lambda env: _arith(op, l(env), r(env))

    def unary(self):
        kind, val = self.peek()
        if kind == "op" and val in ("-", "+", "!"):
            self.take()
            self.depth = getattr(self, "depth", 0) + 1
            if self.depth > MAX_DEPTH:
                raise FormulaError("formula is nested too deeply")
            x = self.unary()
            self.depth -= 1
            if val == "-":
                return lambda env: _arith("*", x(env), -1.0)
            if val == "+":
                return lambda env: _num(x(env))
            return lambda env: not _truthy(x(env))
        return self.postfix(self.primary())

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return lambda env, v=val: v
        if kind == "str":
            return lambda env, v=val: v
        if kind == "id":
            name = val
            return lambda env: _lookup(env, name)
        if kind == "op" and val == "(":
            node = self.expr(0)
            self.take(")")
            return node
        if kind == "op" and val == "[":
            items = []
            if self.peek()[1] != "]":
                while True:
                    items.append(self.expr(0))
                    if self.peek()[1] == ",":
                        self.take()
                        continue
                    break
            self.take("]")
            return lambda env: [f(env) for f in items]
        raise FormulaError("unexpected %r in %r" % (val, self.src))

    def postfix(self, node):
        while True:
            kind, val = self.peek()
            if kind == "op" and val == ".":
                self.take()
                k, name = self.take()
                if k != "id":
                    raise FormulaError("expected a name after '.' in %r" % self.src)
                node = (lambda n, key: lambda env: _member(n(env), key))(node, name)
            elif kind == "op" and val == "[":
                self.take()
                idx = self.expr(0)
                self.take("]")
                node = (lambda n, ix: lambda env: _index(n(env), ix(env)))(node, idx)
            elif kind == "op" and val == "(":
                self.take()
                args = []
                if self.peek()[1] != ")":
                    while True:
                        args.append(self.expr(0))
                        if self.peek()[1] == ",":
                            self.take()
                            continue
                        break
                self.take(")")
                node = (lambda fn, a: lambda env: _call(fn(env), [x(env) for x in a]))(node, args)
            else:
                return node


def _lookup(env, name):
    if name in env:
        return env[name]
    if name in GLOBALS:
        return GLOBALS[name]
    raise FormulaError("unknown name %r" % name)


def _member(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        return None
    if isinstance(obj, list) and key == "length":
        return float(len(obj))
    if isinstance(obj, str) and key == "length":
        return float(len(obj))
    raise FormulaError("no property %r" % key)


def _index(obj, ix):
    if isinstance(obj, list):
        i = int(_num(ix))
        return obj[i] if 0 <= i < len(obj) else None
    if isinstance(obj, dict):
        return obj.get(str(ix) if not isinstance(ix, float) else str(int(ix)))
    raise FormulaError("cannot index this value")


def _call(fn, args):
    if not callable(fn):
        raise FormulaError("not a function")
    return fn(*args)


_cache = {}


def compile_formula(src):
    """Compile a formula string into ``f(env) -> value``. Results are cached per string."""
    src = str(src)
    f = _cache.get(src)
    if f is None:
        f = _Parser(src).parse()
        if len(_cache) > 4096:
            _cache.clear()
        _cache[src] = f
    return f


def evaluate(src, env):
    return compile_formula(src)(env)
