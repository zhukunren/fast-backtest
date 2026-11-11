"""Finite typed grammars, unranking and conservative structural normalization.

Search rules are author supplied. Acyclic references bound this particular
search without imposing a framework limit on indicator count or tree depth.
Numeric operands are never reordered: floating point/NaN semantics matter.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math


def expression_key(value):
    """Canonical encoding of already validated, plain expression JSON."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


ROOT_TYPES = {"buy": "bool", "sell": "bool", "score": "number"}


def normalize(node):
    if "op" not in node:
        return dict(node)
    name = node["op"]
    args = [normalize(arg) for arg in node["args"]]
    if name in {"all", "any"}:
        flattened = []
        for arg in args:
            if arg.get("op") == name:
                flattened.extend(arg["args"])
            else:
                flattened.append(arg)
        identity = name == "all"
        if any(arg == {"constant": not identity} for arg in flattened):
            return {"constant": not identity}
        unique = {expression_key(arg): arg for arg in flattened if arg != {"constant": identity}}
        for arg in tuple(unique.values()):
            if expression_key({"op": "not", "args": [arg]}) in unique:
                return {"constant": not identity}
        opposite = "any" if name == "all" else "all"
        for key, arg in tuple(unique.items()):
            if arg.get("op") == opposite and any(expression_key(child) in unique for child in arg["args"]):
                del unique[key]
        args = [unique[key] for key in sorted(unique)]
        if not args:
            return {"constant": identity}
        if len(args) == 1:
            return args[0]
    if name == "not":
        if args[0].get("op") == "not":
            return args[0]["args"][0]
        if "constant" in args[0]:
            return {"constant": not args[0]["constant"]}
    if name in {"greater", "less"} and args[0] == args[1]:
        return {"constant": False}
    if name in {"less", "less_equal"}:
        name = "greater" if name == "less" else "greater_equal"
        args.reverse()
    result = {"op": name, "args": args}
    if node.get("params"):
        result["params"] = copy.deepcopy(node["params"])
    return result


def parameter_names(value):
    found = set()
    if isinstance(value, dict):
        if set(value) == {"param"}:
            found.add(value["param"])
        elif "op" in value:
            found.update(parameter_names(value["args"]))
            for item in value.get("params", {}).values():
                if isinstance(item, dict):
                    found.update(parameter_names(item))
        else:
            for role in ROOT_TYPES:
                if role in value:
                    found.update(parameter_names(value[role]))
    elif isinstance(value, list):
        for item in value:
            found.update(parameter_names(item))
    return found


def structural_shape(logic, parameter_specs, operator_aliases=None):
    """Count logic families independently of parameter values or bindings.

    Numeric literals are parameter-like too: writing a window or threshold as
    a literal cannot inflate the structure target. Boolean constants represent
    active/inactive logic after normalization. Operator methods belong in op
    choices, not in scalar option values. This is not semantic equivalence.
    """

    operator_aliases = operator_aliases or {}

    def visit(value):
        if isinstance(value, dict):
            if set(value) == {"param"}:
                return {"numeric_value": True}
            if set(value) == {"constant"} and type(value["constant"]) is not bool:
                return {"numeric_value": True}
            result = {
                key: (
                    {name: {"option_value": True} for name in sorted(value[key])}
                    if key == "params"
                    else visit(value[key])
                )
                for key in sorted(value)
            }
            if "op" in value:
                result["op"] = operator_aliases.get(value["op"], value["op"])
            if value.get("op") in {"all", "any", "add", "multiply", "equal"}:
                # Reorder the abstract shape only, never executable numerics.
                result["args"] = sorted(result["args"], key=expression_key)
            return result
        if isinstance(value, list):
            return [visit(item) for item in value]
        return value

    return visit(logic)


class ExpressionSpace:
    def __init__(self, search, *, operators, fields, parameter_specs, feature_scope, operator_aliases=None):
        if not isinstance(search, dict) or set(search) != {*ROOT_TYPES, "rules"}:
            raise ValueError("search must contain buy, sell, score and rules")
        self.search = copy.deepcopy(search)
        self.rules = self.search["rules"]
        if not isinstance(self.rules, dict):
            raise ValueError("search.rules must be an object of nonempty production lists")
        self.operators = operators
        self.operator_aliases = operator_aliases or {}
        self.fields = set(fields) - {"stock_code", "trade_date"}
        self.parameter_specs = parameter_specs
        self.feature_scope = feature_scope
        self._rules = {}
        self._nodes = {}
        self._sizes = {}
        self._building = True
        self.required_fields = set()
        for name in sorted(self.rules, key=str.casefold):
            self._rule(name, ())
        self.root_capacities = []
        for role, kind in ROOT_TYPES.items():
            actual, capacity = self._node(self.search[role], ())
            if actual != kind:
                raise ValueError(f"{role} expression must return {kind}, got {actual}")
            self.root_capacities.append(capacity)
        self.capacity = math.prod(self.root_capacities)
        self._building = False

    def _rule(self, name, stack):
        if name in stack:
            raise ValueError(f"cyclic expression rule: {' -> '.join((*stack, name))}")
        if name in self._rules:
            return self._rules[name]
        alternatives = self.rules.get(name)
        if not isinstance(alternatives, list) or not alternatives:
            raise ValueError(f"missing or empty expression rule: {name}")
        results = [self._node(node, (*stack, name)) for node in alternatives]
        kinds = {kind for kind, _count in results}
        if len(kinds) != 1:
            raise ValueError(f"rule {name} mixes incompatible output types")
        result = (results[0][0], sum(count for _kind, count in results))
        self._rules[name] = result
        return result

    def _parameter(self, name):
        if name not in self.parameter_specs:
            raise ValueError(f"undeclared expression parameter: {name}")
        return self.parameter_specs[name]

    def _node(self, node, stack):
        if not isinstance(node, dict):
            raise ValueError("expressions must be structured objects")
        key = expression_key(node)
        if key in self._nodes:
            if self._building:
                self._sizes[id(node)] = self._nodes[key][1]
            return self._nodes[key]
        if set(node) == {"ref"}:
            result = self._rule(node["ref"], stack)
        elif set(node) == {"field"}:
            if node["field"] not in self.fields:
                raise ValueError(f"expression field must be declared in required_fields: {node['field']}")
            self.required_fields.add(node["field"])
            result = ("number", 1)
        elif set(node) == {"param"}:
            spec = self._parameter(node["param"])
            if spec["type"] not in {"int", "float"}:
                raise ValueError("expression value parameters must be int/float; use operator params for choices")
            result = ("number", 1)
        elif set(node) == {"constant"}:
            value = node["constant"]
            if type(value) not in {bool, int, float}:
                raise ValueError("expression constants must be finite numbers or booleans")
            result = ("bool" if type(value) is bool else "number", 1)
        elif "op" in node and not set(node) - {"op", "args", "params"}:
            operator = self.operators.get(node["op"])
            if operator is None:
                raise ValueError(f"unknown expression operator: {node['op']}")
            if operator.scope == "date" and self.feature_scope != "cross_section":
                raise ValueError("date operators require feature_scope=cross_section and complete date samples")
            args = node.get("args")
            if not isinstance(args, list) or (operator.variadic and not args):
                raise ValueError("operator args must be a list (nonempty for variadic operators)")
            expected = operator.input_types * len(args) if operator.variadic else operator.input_types
            actual = [self._node(arg, stack) for arg in args]
            if tuple(kind for kind, _count in actual) != expected:
                raise ValueError(f"operator {node['op']} has incompatible arguments; expected {expected}")
            params = node.get("params", {})
            if not isinstance(params, dict) or set(params) != set(operator.parameter_names):
                raise ValueError(f"operator {node['op']} params must be {operator.parameter_names}")
            for value in params.values():
                if isinstance(value, dict) and set(value) == {"param"}:
                    self._parameter(value["param"])
                elif isinstance(value, (dict, list)) or value is None:
                    raise ValueError("operator parameters must be scalars or declared parameter references")
            result = (operator.output_type, math.prod(count for _kind, count in actual))
        else:
            raise ValueError(f"unknown expression shape: {node}")
        if self._building:
            self._nodes[key] = result
            self._sizes[id(node)] = result[1]
        return result

    def _expand(self, node, index):
        if "ref" in node:
            for alternative in self.rules[node["ref"]]:
                size = self._size(alternative)
                if index < size:
                    return self._expand(alternative, index)
                index -= size
            raise IndexError("expression rule index out of range")
        if "op" not in node:
            return dict(node)
        args = []
        for arg in reversed(node["args"]):
            index, offset = divmod(index, self._size(arg))
            args.append(self._expand(arg, offset))
        result = {"op": node["op"], "args": list(reversed(args))}
        if node.get("params"):
            result["params"] = copy.deepcopy(node["params"])
        return result

    def _size(self, node):
        # Only fixed grammar nodes reach unranking; equal productions may
        # have been validated through a different object with the same key.
        key = id(node)
        if key not in self._sizes:
            self._sizes[key] = self._nodes[expression_key(node)][1]
        return self._sizes[key]

    def unrank(self, index):
        if not 0 <= index < self.capacity:
            raise IndexError("expression space exhausted")
        roots = {}
        for role, capacity in reversed(list(zip(ROOT_TYPES, self.root_capacities, strict=True))):
            index, offset = divmod(index, capacity)
            roots[role] = normalize(self._expand(self.search[role], offset))
        return {role: roots[role] for role in ROOT_TYPES}

    def validate_logic(self, logic):
        if not isinstance(logic, dict) or set(logic) != set(ROOT_TYPES):
            raise ValueError("logic must contain buy/sell/score")
        for role, kind in ROOT_TYPES.items():
            if self._node(logic[role], ())[0] != kind:
                raise ValueError(f"invalid {role} expression type")
            if normalize(logic[role]) != logic[role]:
                raise ValueError("candidate logic must be normalized")
            if _has_reference(logic[role]):
                raise ValueError("candidate logic must be fully expanded")

    def logic_id(self, logic):
        shape = {
            "schema": "strategy-structure-v2",
            "shape": structural_shape(logic, self.parameter_specs, self.operator_aliases),
        }
        return hashlib.sha256(expression_key(shape).encode("utf-8")).hexdigest()


def _has_reference(value):
    if isinstance(value, dict):
        return set(value) == {"ref"} or any(_has_reference(item) for item in value.get("args", []))
    return isinstance(value, list) and any(_has_reference(item) for item in value)
