"""Compile native domain values to a bounded, data-only expression protocol.

Unlike modifiers, Python and/or return operands here (lists), not booleans.
Only the declared string membership test on a context key reads request context.
No arbitrary calls, attributes, subscripts, or executable client code are admitted.
"""
import ast
import math


def compile_relation_domain(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    dependencies = set()
    count = 0

    def visit(node, depth=0):
        nonlocal count
        count += 1
        if count > 512 or depth > 32:
            raise ValueError('expression_limit')
        def child(value):
            return visit(value, depth + 1)
        if isinstance(node, ast.Constant):
            value = node.value
            if value is None or isinstance(value, (str, bool)):
                return {'kind': 'literal', 'value': value}
            if isinstance(value, (int, float)) and math.isfinite(value) and abs(value) <= 9007199254740991:
                return {'kind': 'literal', 'value': value}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return {'kind': 'not', 'items': [child(node.operand)]}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
            value = node.operand.value
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and abs(value) <= 9007199254740991:
                return {'kind': 'literal', 'value': -value if isinstance(node.op, ast.USub) else value}
        if isinstance(node, ast.Name) and not node.id.startswith('_'):
            dependencies.add(node.id)
            return {'kind': 'field', 'name': node.id}
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'parent' and not node.attr.startswith('_'):
            name = 'parent.' + node.attr
            dependencies.add(name)
            return {'kind': 'field', 'name': name}
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.In):
            lookup = node.left
            options = node.comparators[0]
            if (isinstance(lookup, ast.Call) and isinstance(lookup.func, ast.Attribute)
                    and isinstance(lookup.func.value, ast.Name) and lookup.func.value.id == 'context'
                    and lookup.func.attr == 'get' and len(lookup.args) == 1 and not lookup.keywords
                    and isinstance(lookup.args[0], ast.Constant) and isinstance(lookup.args[0].value, str)
                    and isinstance(options, (ast.List, ast.Tuple))
                    and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in options.elts)):
                key = lookup.args[0].value
                if key in {'__proto__', 'prototype', 'constructor'}:
                    raise ValueError('unsupported_context_key')
                return {'kind': 'context_string_in', 'key': key, 'items': [child(item) for item in options.elts]}
        if isinstance(node, ast.Dict):
            if any(not isinstance(key, ast.Constant) or not isinstance(key.value, str)
                   or key.value in {"__proto__", "prototype", "constructor"} for key in node.keys):
                raise ValueError('unsupported_mapping_key')
            return {'kind': 'mapping', 'entries': [{'key': key.value, 'value': child(value)}
                    for key, value in zip(node.keys, node.values)]}
        if isinstance(node, (ast.List, ast.Tuple)):
            return {'kind': 'tuple' if isinstance(node, ast.Tuple) else 'sequence', 'items': [child(item) for item in node.elts]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return {'kind': 'concat', 'items': [child(node.left), child(node.right)]}
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            return {'kind': 'and' if isinstance(node.op, ast.And) else 'or', 'items': [child(item) for item in node.values]}
        raise ValueError('unsupported_expression')

    try:
        tree = visit(ast.parse(raw.strip(), mode='eval').body)
    except (SyntaxError, ValueError, RecursionError):
        return {'version': 1, 'raw': raw, 'kind': 'unsupported'}
    return {'version': 1, 'raw': raw, 'dependencies': sorted(dependencies), 'tree': tree}


def compile_native_context(raw, namespace):
    """Bind request constants, leaving record operands for the native row scope."""
    class BindRequest(ast.NodeTransformer):
        def visit_Name(self, node):
            if node.id in {"uid", "active_model", "active_id", "active_ids"}:
                return ast.copy_location(ast.parse(repr(namespace.get(node.id)), mode="eval").body, node)
            return node

        def visit_Compare(self, node):
            node = self.generic_visit(node)
            if len(node.ops) != 1 or not isinstance(node.ops[0], ast.In):
                return node
            values = node.comparators[0]
            if (isinstance(node.left, ast.Constant)
                    and isinstance(values, (ast.List, ast.Tuple)) and len(values.elts) <= 512
                    and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in values.elts)):
                return ast.copy_location(
                    ast.Constant(node.left.value in [item.value for item in values.elts]), node,
                )
            return node

        def visit_Call(self, node):
            if (isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "context" and node.func.attr == "get"
                    and len(node.args) in (1, 2) and not node.keywords):
                try:
                    args = [ast.literal_eval(arg) for arg in node.args]
                    value = (namespace.get("context") or {}).get(*args)
                    return ast.copy_location(ast.parse(repr(value), mode="eval").body, node)
                except (ValueError, TypeError, SyntaxError):
                    pass
            return node
    try:
        source = ast.unparse(BindRequest().visit(ast.parse(raw, mode="eval")))
    except (ValueError, TypeError, SyntaxError, RecursionError):
        return {"version": 1, "raw": raw, "kind": "unsupported"}
    expression = compile_relation_domain(source)
    expression["raw"] = raw
    return expression
