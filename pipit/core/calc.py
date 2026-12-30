"""Sums and units typed in the address bar: `12*3.5`, `15% of 240`, `5 km in miles`."""

import ast
import math
import operator
import re

_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
              ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCTIONS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
              "log": math.log10, "ln": math.log, "abs": abs, "round": round}
_NAMES = {"pi": math.pi, "e": math.e}

# Everything in metres, grams, litres, metres a second, square metres, bytes and seconds
_UNITS = {}
for _kind, _table in {
        "length": {"mm": .001, "cm": .01, "m metre metres meter meters": 1,
                   "km kilometre kilometres kilometer kilometers": 1000, "inch inches in": .0254,
                   "ft foot feet": .3048, "yd yard yards": .9144, "mi mile miles": 1609.344},
        "weight": {"mg": .001, "g gram grams": 1, "kg kilo kilos kilogram kilograms": 1000,
                   "t tonne tonnes": 1e6, "oz ounce ounces": 28.349523125,
                   "lb lbs pound pounds": 453.59237, "tola tolas": 11.6638038},
        "volume": {"ml": .001, "l litre litres liter liters": 1, "gallon gallons gal": 3.785411784,
                   "cup cups": .2365882365, "pint pints": .473176473},
        "speed": {"m/s": 1, "km/h kmh kph": 1 / 3.6, "mph": .44704, "knots knot": .514444},
        "area": {"m2 sqm": 1, "km2": 1e6, "ha hectare hectares": 1e4, "acre acres": 4046.8564224,
                 "ft2 sqft": .09290304},
        "data": {"byte bytes": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 2 ** 10,
                 "mib": 2 ** 20, "gib": 2 ** 30, "tib": 2 ** 40},
        "time": {"s sec second seconds": 1, "min minute minutes": 60, "h hour hours": 3600,
                 "day days": 86400, "week weeks": 604800, "year years": 31557600}}.items():
    for _names, _size in _table.items():
        for _name in _names.split():
            _UNITS[_name] = _kind, _size
_DEGREES = {"c": "c", "°c": "c", "celsius": "c", "f": "f", "°f": "f", "fahrenheit": "f",
            "k": "k", "kelvin": "k"}
_CONVERSION = re.compile(r"^(.+?)\s*([a-z°][a-z°/]*2?)\s+(?:in|to|as)\s+([a-z°][a-z°/]*2?)$")


def evaluate(text):
    """The answer as a text, or an empty one if this is not a sum."""
    text = " ".join(text.lower().replace("×", "*").replace("÷", "/").replace("−", "-").split())
    if text.startswith("="):
        text = text[1:].strip()
    if len(text) > 200 or not re.search(r"\d|pi", text):
        return ""
    try:
        return _convert(text) or _sum(text)
    except (ValueError, TypeError, ZeroDivisionError, OverflowError, SyntaxError, MemoryError,
            RecursionError):
        return ""


def _convert(text):
    match = _CONVERSION.match(text)
    if not match:
        return ""
    amount, source, target = match.groups()
    value = _number(amount)
    if source in _DEGREES and target in _DEGREES:
        kelvin = {"c": value + 273.15, "f": (value + 459.67) * 5 / 9, "k": value}[_DEGREES[source]]
        result = {"c": kelvin - 273.15, "f": kelvin * 9 / 5 - 459.67,
                  "k": kelvin}[_DEGREES[target]]
        return f"{_write(result, 2)} °{target.strip('°')[0].upper()}".replace("°K", "K")
    if source not in _UNITS or target not in _UNITS or _UNITS[source][0] != _UNITS[target][0]:
        return ""
    return f"{_write(value * _UNITS[source][1] / _UNITS[target][1])} {target}"


def _sum(text):
    if re.fullmatch(r"[\d\s.,]+|\d+([-/])\d+(\1\d+)+|\d{3,}-\d{3,}", text):
        return ""  # Only a number, a date or a telephone number
    if not re.search(r"[-+*/^%(]", text):
        return ""
    return _write(_number(text))


def _number(text):
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(\d(?:[\d.]*))\s*%\s*of\s+", r"(\1/100)*", text)
    # 200 + 10% adds a tenth of 200, as on a pocket calculator.
    text = re.sub(r"^(.+?)\s*([-+])\s*([\d.]+)%$", r"(\1)*(1\2\3/100)", text)
    text = re.sub(r"([\d.]+)%(?!\s*[\d(])", r"(\1/100)", text)
    return _value(ast.parse(text.replace("^", "**"), mode="eval").body)


def _value(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id in _NAMES:
        return _NAMES[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_value(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _value(node.left), _value(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 200 or abs(left) > 1e6):
            raise ValueError("Too large")
        return _OPERATORS[type(node.op)](left, right)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCTIONS and len(node.args) == 1 and not node.keywords):
        return _FUNCTIONS[node.func.id](_value(node.args[0]))
    raise ValueError("Not a sum")


def _write(value, places=6):
    if isinstance(value, complex) or value != value or abs(value) == math.inf:
        raise ValueError("No result")
    if isinstance(value, int) and abs(value) < 1e15:
        return f"{value:,}"
    if value and not 1e-6 <= abs(value) < 1e15:
        return f"{value:.6g}"
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
