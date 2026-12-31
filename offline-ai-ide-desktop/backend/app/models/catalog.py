"""Curated catalog of suggested local Ollama models for downloading.

NOTE: These entries are download suggestions ONLY—never treated as installed.
Actual availability is always queried live from the local Ollama API.
"""

from __future__ import annotations

from typing import Any

SUGGESTED_MODELS: list[dict[str, Any]] = [
    # Qwen Coder family
    {
        "name": "qwen2.5-coder:1.5b",
        "category": "code",
        "family": "Qwen Coder",
        "parameters": "1.5B",
        "approx_size": "~1.0 GB",
        "description": "Fast, lightweight coding model well suited for 16 GB RAM CPU systems.",
        "recommended_for_cpu": True,
    },
    {
        "name": "qwen2.5-coder:3b",
        "category": "code",
        "family": "Qwen Coder",
        "parameters": "3B",
        "approx_size": "~1.9 GB",
        "description": "Balanced code generation & explanation model for local CPU inference.",
        "recommended_for_cpu": True,
    },
    {
        "name": "qwen2.5-coder:7b",
        "category": "code",
        "family": "Qwen Coder",
        "parameters": "7B",
        "approx_size": "~4.7 GB",
        "description": "Stronger coding accuracy; slower on integrated graphics / CPU-only hosts.",
        "recommended_for_cpu": False,
    },
    # Other code-oriented models
    {
        "name": "starcoder2:3b",
        "category": "code",
        "family": "StarCoder2",
        "parameters": "3B",
        "approx_size": "~1.7 GB",
        "description": "Compact code-focused model trained across 600+ programming languages.",
        "recommended_for_cpu": True,
    },
    {
        "name": "codellama:7b",
        "category": "code",
        "family": "Code Llama",
        "parameters": "7B",
        "approx_size": "~3.8 GB",
        "description": "Meta's classic code generation and fill-in-the-middle model.",
        "recommended_for_cpu": False,
    },
    {
        "name": "deepseek-coder:1.3b",
        "category": "code",
        "family": "DeepSeek Coder",
        "parameters": "1.3B",
        "approx_size": "~0.8 GB",
        "description": "Very fast compact code assistant suitable for low-memory hardware.",
        "recommended_for_cpu": True,
    },
    # General-purpose instruction models
    {
        "name": "llama3.2:1b",
        "category": "general",
        "family": "Llama 3.2",
        "parameters": "1B",
        "approx_size": "~1.3 GB",
        "description": "Ultra-fast general instruction model for quick local Q&A.",
        "recommended_for_cpu": True,
    },
    {
        "name": "llama3.2:3b",
        "category": "general",
        "family": "Llama 3.2",
        "parameters": "3B",
        "approx_size": "~2.0 GB",
        "description": "Capable general-purpose instruction model well balanced for 16 GB RAM.",
        "recommended_for_cpu": True,
    },
    {
        "name": "gemma2:2b",
        "category": "general",
        "family": "Gemma 2",
        "parameters": "2B",
        "approx_size": "~1.6 GB",
        "description": "Compact general reasoning and instruction-following model.",
        "recommended_for_cpu": True,
    },
    {
        "name": "phi3.5:3.8b",
        "category": "general",
        "family": "Phi 3.5",
        "parameters": "3.8B",
        "approx_size": "~2.2 GB",
        "description": "Strong compact reasoning and coding instruction model.",
        "recommended_for_cpu": True,
    },
    {
        "name": "mistral:7b",
        "category": "general",
        "family": "Mistral",
        "parameters": "7B",
        "approx_size": "~4.1 GB",
        "description": "Versatile 7B instruction model (higher memory & CPU requirements).",
        "recommended_for_cpu": False,
    },
]
