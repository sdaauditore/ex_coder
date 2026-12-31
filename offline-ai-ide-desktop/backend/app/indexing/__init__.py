"""Offline project indexing and persistent SQLite memory package."""

from app.indexing.detector import detect_frameworks, detect_language, is_config_file, is_dependency_file
from app.indexing.indexer import ProjectIndexer
from app.indexing.memory import MEMORY_CATEGORIES, ProjectMemoryStore
from app.indexing.search import detect_ripgrep, search_code_fast
from app.indexing.symbols import ExtractedSymbol, extract_symbols, get_tree_sitter_status

__all__ = [
    "ExtractedSymbol",
    "MEMORY_CATEGORIES",
    "ProjectIndexer",
    "ProjectMemoryStore",
    "detect_frameworks",
    "detect_language",
    "detect_ripgrep",
    "extract_symbols",
    "get_tree_sitter_status",
    "is_config_file",
    "is_dependency_file",
    "search_code_fast",
]
