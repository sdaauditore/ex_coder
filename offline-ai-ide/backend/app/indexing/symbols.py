"""Code symbol extraction using Tree-sitter with Python AST and regex fallbacks."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Any

# Detect Tree-sitter and installed grammars cleanly.
_TS_AVAILABLE = False
_TS_PARSERS: dict[str, Any] = {}

try:
    from tree_sitter import Language, Parser  # type: ignore[import-untyped]

    _TS_AVAILABLE = True

    def _register_grammar(lang_keys: tuple[str, ...], factory) -> None:
        try:
            lang = Language(factory())
            parser = Parser(lang)
            for key in lang_keys:
                _TS_PARSERS[key] = parser
        except Exception:
            pass

    try:
        import tree_sitter_python  # type: ignore[import-untyped]
        _register_grammar(("python",), tree_sitter_python.language)
    except Exception:
        pass

    try:
        import tree_sitter_javascript  # type: ignore[import-untyped]
        _register_grammar(("javascript",), tree_sitter_javascript.language)
    except Exception:
        pass

    try:
        import tree_sitter_typescript  # type: ignore[import-untyped]
        _register_grammar(("typescript",), tree_sitter_typescript.language_typescript)
        _register_grammar(("tsx",), tree_sitter_typescript.language_tsx)
    except Exception:
        pass
except Exception:
    _TS_AVAILABLE = False


@dataclass(frozen=True)
class ExtractedSymbol:
    name: str
    kind: str
    line: int
    end_line: int
    signature: str = ""
    parent_name: str | None = None
    parser: str = "regex"


def get_tree_sitter_status() -> dict[str, Any]:
    return {
        "available": _TS_AVAILABLE,
        "languages": sorted(_TS_PARSERS.keys()),
    }


def _first_line(node_bytes: bytes) -> str:
    text = node_bytes.decode("utf-8", errors="replace")
    return text.splitlines()[0].strip()[:180] if text else ""


def _extract_python_ts(parser: Any, raw: bytes) -> list[ExtractedSymbol]:
    tree = parser.parse(raw)
    symbols: list[ExtractedSymbol] = []

    def walk(node: Any, parent_class: str | None) -> None:
        if node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            name = raw[name_node.start_byte : name_node.end_byte].decode("utf-8", errors="replace") if name_node else ""
            if name:
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="class",
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=_first_line(raw[node.start_byte : node.end_byte]),
                        parent_name=parent_class,
                        parser="tree-sitter",
                    )
                )
            body = node.child_by_field_name("body")
            if body:
                for child in body.children:
                    walk(child, name or parent_class)
            return

        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            name = raw[name_node.start_byte : name_node.end_byte].decode("utf-8", errors="replace") if name_node else ""
            if name:
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="method" if parent_class else "function",
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=_first_line(raw[node.start_byte : node.end_byte]),
                        parent_name=parent_class,
                        parser="tree-sitter",
                    )
                )
            return

        for child in node.children:
            walk(child, parent_class)

    walk(tree.root_node, None)
    return symbols


def _extract_jsts_ts(parser: Any, raw: bytes) -> list[ExtractedSymbol]:
    tree = parser.parse(raw)
    symbols: list[ExtractedSymbol] = []

    def get_name(node: Any) -> str:
        n = node.child_by_field_name("name")
        if n is None:
            return ""
        return raw[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def walk(node: Any, parent_class: str | None) -> None:
        t = node.type
        if t in {"class_declaration", "abstract_class_declaration"}:
            name = get_name(node)
            if name:
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="class",
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=_first_line(raw[node.start_byte : node.end_byte]),
                        parser="tree-sitter",
                    )
                )
            body = node.child_by_field_name("body")
            if body:
                for child in body.children:
                    walk(child, name or parent_class)
            return

        if t in {"interface_declaration", "type_alias_declaration", "enum_declaration"}:
            name = get_name(node)
            kind = "interface" if t == "interface_declaration" else "enum" if t == "enum_declaration" else "type"
            if name:
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind=kind,
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=_first_line(raw[node.start_byte : node.end_byte]),
                        parser="tree-sitter",
                    )
                )
            return

        if t in {"function_declaration", "generator_function_declaration"}:
            name = get_name(node)
            if name:
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="function",
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=_first_line(raw[node.start_byte : node.end_byte]),
                        parser="tree-sitter",
                    )
                )
            return

        if t == "method_definition" and parent_class:
            name = get_name(node)
            if name:
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="method",
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=_first_line(raw[node.start_byte : node.end_byte]),
                        parent_name=parent_class,
                        parser="tree-sitter",
                    )
                )
            return

        if t == "variable_declarator":
            val = node.child_by_field_name("value")
            if val is not None and val.type in {"arrow_function", "function_expression"}:
                name = get_name(node)
                if name:
                    symbols.append(
                        ExtractedSymbol(
                            name=name,
                            kind="function",
                            line=node.start_point[0] + 1,
                            end_line=node.end_point[0] + 1,
                            signature=_first_line(raw[node.start_byte : node.end_byte]),
                            parser="tree-sitter",
                        )
                    )
                return

        for child in node.children:
            walk(child, parent_class)

    walk(tree.root_node, None)
    return symbols


def _extract_python_ast(text: str) -> list[ExtractedSymbol]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines()
    symbols: list[ExtractedSymbol] = []

    def visit(node: ast.AST, parent: str | None) -> None:
        if isinstance(node, ast.ClassDef):
            sig = lines[node.lineno - 1].strip() if 0 < node.lineno <= len(lines) else f"class {node.name}"
            symbols.append(
                ExtractedSymbol(
                    name=node.name,
                    kind="class",
                    line=node.lineno,
                    end_line=node.end_lineno or node.lineno,
                    signature=sig[:180],
                    parent_name=parent,
                    parser="python-ast",
                )
            )
            for child in node.body:
                visit(child, node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sig = lines[node.lineno - 1].strip() if 0 < node.lineno <= len(lines) else f"def {node.name}"
            symbols.append(
                ExtractedSymbol(
                    name=node.name,
                    kind="method" if parent else "function",
                    line=node.lineno,
                    end_line=node.end_lineno or node.lineno,
                    signature=sig[:180],
                    parent_name=parent,
                    parser="python-ast",
                )
            )

    for item in tree.body:
        visit(item, None)
    return symbols


_REGEX_RULES: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "rust": [
        ("function", re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)")),
        ("struct", re.compile(r"^\s*(?:pub\s+)?struct\s+([A-Za-z_][A-Za-z0-9_]*)")),
        ("enum", re.compile(r"^\s*(?:pub\s+)?enum\s+([A-Za-z_][A-Za-z0-9_]*)")),
        ("trait", re.compile(r"^\s*(?:pub\s+)?trait\s+([A-Za-z_][A-Za-z0-9_]*)")),
    ],
    "go": [
        ("function", re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)")),
        ("type", re.compile(r"^\s*type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface)")),
    ],
    "java": [
        ("class", re.compile(r"^\s*(?:public|private|protected)?\s*(?:abstract\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)")),
        ("interface", re.compile(r"^\s*(?:public\s+)?interface\s+([A-Za-z_][A-Za-z0-9_]*)")),
    ],
    "csharp": [
        ("class", re.compile(r"^\s*(?:public|private|internal)?\s*(?:sealed|abstract|partial)?\s*class\s+([A-Za-z_][A-Za-z0-9_]*)")),
        ("interface", re.compile(r"^\s*(?:public|internal)?\s*interface\s+([A-Za-z_][A-Za-z0-9_]*)")),
    ],
}


def extract_symbols(path: str, language: str, text: str) -> list[ExtractedSymbol]:
    """Extract classes, functions, methods, and types using the best available parser."""
    lower = path.lower()
    raw = text.encode("utf-8", errors="replace")

    if language == "python":
        if "python" in _TS_PARSERS:
            try:
                return _extract_python_ts(_TS_PARSERS["python"], raw)
            except Exception:
                pass
        return _extract_python_ast(text)

    if language == "typescript":
        key = "tsx" if lower.endswith(".tsx") else "typescript"
        if key in _TS_PARSERS:
            try:
                return _extract_jsts_ts(_TS_PARSERS[key], raw)
            except Exception:
                pass

    if language == "javascript" and "javascript" in _TS_PARSERS:
        try:
            return _extract_jsts_ts(_TS_PARSERS["javascript"], raw)
        except Exception:
            pass

    rules = _REGEX_RULES.get(language)
    if rules:
        symbols: list[ExtractedSymbol] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            for kind, pattern in rules:
                m = pattern.match(line)
                if m:
                    symbols.append(
                        ExtractedSymbol(
                            name=m.group(1),
                            kind=kind,
                            line=idx,
                            end_line=idx,
                            signature=line.strip()[:180],
                            parser="regex",
                        )
                    )
                    break
        return symbols

    return []
