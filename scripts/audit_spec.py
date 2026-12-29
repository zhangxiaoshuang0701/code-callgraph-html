#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit the v2 explanation contract in a callgraph spec.

Usage: python audit_spec.py spec.json

Schema v2 requires, for every function:
  * params: detailed {name,type,default,meaning,notes} cards;
  * variables: a complete {name,scope,type,meaning} glossary;
  * non_node_functions: dictionary entries + inline explanations for all
    mentioned helpers/APIs that are not nodes in functions[].

Python specs also get an AST name-coverage check. Legacy specs without
schema_version 2 are reported as legacy and skipped rather than rewritten.
"""
import ast
import builtins
import json
import re
import sys
from pathlib import Path


TOKEN_RE = re.compile(r"\[\[fn:([^\]]+)\]\]")
VAR_TOKEN_RE = re.compile(r"\[\[var:([^\]]+)\]\]")
BUILTINS = set(dir(builtins))


def walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from walk_strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in ("source", "pseudocode"):
                yield from walk_strings(item)


def required_fields(obj, fields, where, errors):
    for field in fields:
        value = obj.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where}: missing non-empty {field!r}")


def contains_function_name(text, needle):
    tail = r"(?!\w)" if needle and (needle[-1].isalnum() or needle[-1] == "_") else ""
    return re.search(r"(?<![\w.])" + re.escape(needle) + tail, text) is not None


def parameter_names(args):
    names = [a.arg for a in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)]
    if args.vararg:
        names.append(args.vararg.arg)
    if args.kwarg:
        names.append(args.kwarg.arg)
    return set(names)


class FunctionNames(ast.NodeVisitor):
    """Collect names in one function, without entering nested function bodies."""

    def __init__(self, root):
        self.root = root
        self.assigned = set(parameter_names(root.args))
        self.loaded = set()

    def visit_FunctionDef(self, node):
        if node is self.root:
            for deco in node.decorator_list:
                self.visit(deco)
            for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d]:
                self.visit(default)
            for statement in node.body:
                self.visit(statement)
        else:
            # The nested function's name is local here; its body has its own scope.
            self.assigned.add(node.name)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        return

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.assigned.add(node.id)
        elif isinstance(node.ctx, ast.Load):
            self.loaded.add(node.id)


def check_python_variables(spec, spec_dir, errors, skipped):
    source = Path(spec["source_file"])
    if not source.is_absolute():
        source = spec_dir / source
    if source.suffix.lower() != ".py" or not source.is_file():
        skipped.append("AST variable coverage: only Python source files are checked")
        return
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    groups = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            groups.setdefault(node.name, []).append(node)
    node_ids = {f["id"] for f in spec["functions"]}
    for fn in spec["functions"]:
        candidates = groups.get(fn["name"], [])
        if len(candidates) != 1:
            skipped.append(f"AST coverage for {fn['id']}: expected one Python def, got {len(candidates)}")
            continue
        visitor = FunctionNames(candidates[0])
        visitor.visit(candidates[0])
        residual = {
            name for name in visitor.loaded
            if name not in visitor.assigned and name not in BUILTINS and name not in node_ids
        }
        required = visitor.assigned | residual
        documented = {v.get("name") for v in fn.get("variables", []) if isinstance(v, dict)}
        missing = sorted(required - documented)
        if missing:
            errors.append(f"{fn['id']}: variables glossary misses source names: {', '.join(missing)}")


def main():
    if len(sys.argv) < 2:
        print("usage: audit_spec.py spec.json")
        return 2
    spec_path = Path(sys.argv[1])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("schema_version", 1) < 2:
        print("AUDIT LEGACY: schema_version < 2; detailed-input/variable/helper contract not enforced")
        return 0

    errors = []
    skipped = []
    functions = spec.get("functions", [])
    ids = {f.get("id") for f in functions}
    n_params = n_vars = n_var_refs = 0

    notes = spec.get("non_node_functions", [])
    notes_by_key = {}
    if not isinstance(notes, list) or not notes:
        errors.append("schema v2 requires non-empty non_node_functions dictionary")
        notes = []
    for i, note in enumerate(notes):
        where = f"non_node_functions[{i}]"
        if not isinstance(note, dict):
            errors.append(f"{where}: must be an object")
            continue
        required_fields(note, ("key", "label", "role"), where, errors)
        key = note.get("key")
        if key in notes_by_key:
            errors.append(f"duplicate non_node_functions key: {key}")
        if isinstance(key, str):
            notes_by_key[key] = note
        if len(str(note.get("role", "")).strip()) < 20:
            errors.append(f"{where}: role is too short; explain behavior, result and side effects")
        matches = note.get("match", [])
        if not isinstance(matches, list) or not all(isinstance(x, str) and x for x in matches):
            errors.append(f"{where}.match: must be an array of non-empty strings")

    all_function_text = "\n".join(walk_strings(functions))
    token_keys = {m.strip() for m in TOKEN_RE.findall(all_function_text)}
    for key in sorted(token_keys - set(notes_by_key)):
        errors.append(f"unknown [[fn:...]] key: {key}")
    for key, note in notes_by_key.items():
        needles = [key] + list(note.get("match") or [])
        if key not in token_keys and not any(
                contains_function_name(all_function_text, str(needle)) for needle in needles):
            errors.append(f"non_node_functions[{key}] is registered but never referenced")

    for fn in functions:
        fid = fn.get("id", "?")
        required_fields(fn, ("role", "io", "where"), f"{fid}", errors)
        params = fn.get("params")
        variables = fn.get("variables")
        if not isinstance(params, list):
            errors.append(f"{fid}: params must be an array of detailed objects")
            params = []
        if not isinstance(variables, list):
            errors.append(f"{fid}: variables must be an array")
            variables = []
        if "steps" not in fn or not fn["steps"]:
            errors.append(f"{fid}: implementation steps are required")

        for i, p in enumerate(params):
            n_params += 1
            where = f"{fid}.params[{i}]"
            if not isinstance(p, dict):
                errors.append(f"{where}: legacy array is not allowed in schema v2; use an object")
                continue
            required_fields(p, ("name", "type", "default", "meaning", "notes"), where, errors)
            if len(str(p.get("meaning", "")).strip()) < 10:
                errors.append(f"{where}.meaning: too short to explain the parameter")
            if len(str(p.get("notes", "")).strip()) < 6:
                errors.append(f"{where}.notes: state constraints, mutation, or explicit 'none'")

        seen = set()
        for i, v in enumerate(variables):
            n_vars += 1
            where = f"{fid}.variables[{i}]"
            if not isinstance(v, dict):
                errors.append(f"{where}: must be an object")
                continue
            required_fields(v, ("name", "scope", "type", "meaning"), where, errors)
            name = v.get("name")
            if name in seen:
                errors.append(f"{where}: duplicate variable name {name!r}")
            if isinstance(name, str):
                seen.add(name)
            if len(str(v.get("meaning", "")).strip()) < 8:
                errors.append(f"{where}.meaning: too short to explain what the variable represents")
        fn_text = "\n".join(walk_strings(fn))
        var_refs = {m.strip() for m in VAR_TOKEN_RE.findall(fn_text)}
        n_var_refs += len(VAR_TOKEN_RE.findall(fn_text))
        for name in sorted(var_refs - seen):
            errors.append(f"{fid}: unknown [[var:...]] reference: {name}")

    check_python_variables(spec, spec_path.parent, errors, skipped)

    if errors:
        print(f"AUDIT FAIL ({len(errors)} problems)")
        for error in errors:
            print(" -", error)
        return 1
    print(f"AUDIT OK functions={len(functions)} params={n_params} variables={n_vars} "
          f"non_node_functions={len(notes_by_key)} variable_references={n_var_refs}")
    for item in skipped:
        print("  SKIP", item)
    return 0


if __name__ == "__main__":
    sys.exit(main())
