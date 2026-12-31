"""Safe file encoding detection, decoding, and encoding preservation."""

from __future__ import annotations

import codecs


class BinaryFileError(ValueError):
    """Raised when attempting to open or edit a binary file as text."""


SUPPORTED_ENCODINGS = ("utf-8", "utf-8-sig", "utf-16-le", "utf-16-be", "latin-1")


def is_likely_binary(raw: bytes) -> bool:
    """Detect likely binary payloads using BOM checks and NUL-byte scanning."""
    if not raw:
        return False
    # UTF-16 / UTF-32 BOMs legitimately contain NUL bytes.
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE, codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return False
    sample = raw[:8192]
    return b"\x00" in sample


def decode_file_bytes(raw: bytes) -> tuple[str, str]:
    """Decode raw file bytes into ``(text, encoding_name)``.

    Prefers BOM-aware UTF encodings, then strict UTF-8, and falls back to Latin-1.
    Rejects likely binary files with ``BinaryFileError``.
    """
    if is_likely_binary(raw):
        raise BinaryFileError("File appears to be binary and cannot be opened in the text editor.")

    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    if raw.startswith(codecs.BOM_UTF16_LE):
        return raw.decode("utf-16"), "utf-16-le"
    if raw.startswith(codecs.BOM_UTF16_BE):
        return raw.decode("utf-16"), "utf-16-be"

    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def encode_file_text(text: str, encoding: str = "utf-8") -> bytes:
    """Encode text back to bytes using the chosen safe text encoding."""
    enc = encoding.lower().strip() or "utf-8"
    if enc == "utf-8-sig":
        return text.encode("utf-8-sig")
    if enc == "utf-16-le":
        return codecs.BOM_UTF16_LE + text.encode("utf-16-le")
    if enc == "utf-16-be":
        return codecs.BOM_UTF16_BE + text.encode("utf-16-be")
    if enc == "latin-1":
        return text.encode("latin-1", errors="replace")
    return text.encode("utf-8")
