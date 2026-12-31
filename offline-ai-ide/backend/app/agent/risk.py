"""Risk classification for destructive, elevated-privilege, and obfuscated operations."""

from __future__ import annotations

import re
from typing import Literal

RiskLevel = Literal["low", "medium", "high"]

_ELEVATED_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(^|[;&|\s])sudo(\s|$)", re.IGNORECASE), "Elevated privilege command detected (sudo)."),
    (re.compile(r"(^|[;&|\s])su\s+", re.IGNORECASE), "Elevated privilege command detected (su)."),
    (re.compile(r"(^|[;&|\s])runas(\s|$)", re.IGNORECASE), "Elevated privilege command detected (runas)."),
    (re.compile(r"-verb\s+runas", re.IGNORECASE), "Elevated privilege UAC prompt detected (-Verb RunAs)."),
    (re.compile(r"(^|[;&|\s])(icacls|takeown|chmod|chown)(\s|$)", re.IGNORECASE), "Permission/ownership modification detected."),
    (re.compile(r"(^|[;&|\s])reg\s+(add|delete|import)\b", re.IGNORECASE), "Windows Registry modification detected."),
    (re.compile(r"(^|[;&|\s])(netsh|sc\s+(create|delete|config|stop)|diskpart|bcdedit|vssadmin)\b", re.IGNORECASE), "System-level administrative command detected."),
    (re.compile(r"(^|[;&|\s])(net\s+(user|localgroup)|schtasks\s+/create|crontab\s+-r|setx)\b", re.IGNORECASE), "Account/scheduler/persistent environment modification detected."),
    (re.compile(r"(^|[;&|\s])(winget|choco|msiexec|apt-get|apt|dnf|yum|pacman)\s+(install|uninstall|remove|upgrade)\b", re.IGNORECASE), "System package manager operation detected."),
]

_DESTRUCTIVE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r|\brm\s+-rf\b|\brm\s+--recursive\b", re.IGNORECASE), "Destructive recursive delete command detected (rm -rf)."),
    (re.compile(r"\bremove-item\b.*-recurse", re.IGNORECASE), "Destructive recursive delete command detected (Remove-Item -Recurse)."),
    (re.compile(r"\b(rmdir|rd)\s+/s\b|\bdel\s+(/[a-z]+\s+)*/s\b", re.IGNORECASE), "Destructive recursive Windows delete detected."),
    (re.compile(r"\bgit\s+reset\s+--hard\b", re.IGNORECASE), "Destructive git reset (--hard) detected."),
    (re.compile(r"\bgit\s+push\s+(-f|--force|--force-with-lease)\b", re.IGNORECASE), "Destructive git force push detected."),
    (re.compile(r"\bgit\s+clean\s+-[a-z]*f", re.IGNORECASE), "Destructive git clean detected."),
    (re.compile(r"\bgit\s+branch\s+-D\b", re.IGNORECASE), "Force branch deletion (git branch -D) detected."),
    (re.compile(r"\bgit\s+(checkout\s+--\s+\.|restore\s+\.)\b", re.IGNORECASE), "Bulk discard of working tree changes detected."),
    (re.compile(r"\b(format\s+[a-z]:|mkfs\b|dd\s+if=|shred\b|cipher\s+/w)\b", re.IGNORECASE), "Destructive disk formatting/wipe command detected."),
    (re.compile(r"\b(drop\s+table|drop\s+database|truncate\s+table)\b", re.IGNORECASE), "Destructive database operation detected."),
    (re.compile(r"\b(shutdown|restart-computer|stop-computer|reboot|poweroff|halt)\b", re.IGNORECASE), "System shutdown/restart command detected."),
    (re.compile(r">\s*(?:[a-z]:\\windows|/etc/|/usr/|/bin/|/boot/)", re.IGNORECASE), "Write redirection targeting system directory detected."),
]

_INJECTION_OBFUSCATION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-(?:enc|encodedcommand)\s+[A-Za-z0-9+/=]{12,}", re.IGNORECASE), "Obfuscated PowerShell encoded command detected."),
    (re.compile(r"\b(curl|wget|iwr|invoke-webrequest)\b.*\|\s*(bash|sh|pwsh|powershell|iex|invoke-expression)\b", re.IGNORECASE), "Remote download-and-execute pipeline detected."),
    (re.compile(r"\b(invoke-expression|iex)\s*\(", re.IGNORECASE), "Dynamic shell evaluation (Invoke-Expression/iex) detected."),
    (re.compile(r"\bcertutil\b.*-urlcache", re.IGNORECASE), "Suspicious certutil download command detected."),
]

_PYTHON_HIGH_RISK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bshutil\.rmtree\s*\("), "Recursive directory deletion in Python (shutil.rmtree)."),
    (re.compile(r"\b(os\.system|os\.popen|subprocess\.(?:run|Popen|call|check_output|check_call))\s*\("), "Subprocess/shell invocation from Python code."),
    (re.compile(r"\b(winreg|ctypes\.windll)\b"), "Low-level OS/Registry access from Python code."),
    (re.compile(r"\b(?:urllib\.request|requests|httpx|socket\.create_connection)\b"), "Network access detected inside Python snippet."),
    (re.compile(r"\bos\.(?:remove|unlink|rmdir)\s*\("), "Direct file deletion from Python code."),
]


def classify_command_risk(command: str) -> tuple[RiskLevel, bool, str | None]:
    """Return ``(risk_level, always_confirm, reason)`` for a terminal command."""
    cmd = command.strip()
    if not cmd:
        return "medium", False, None

    for pattern, reason in _INJECTION_OBFUSCATION_PATTERNS:
        if pattern.search(cmd):
            return "high", True, reason

    for pattern, reason in _ELEVATED_PATTERNS:
        if pattern.search(cmd):
            return "high", True, reason

    for pattern, reason in _DESTRUCTIVE_PATTERNS:
        if pattern.search(cmd):
            return "high", True, reason

    return "medium", False, None


def classify_python_risk(code: str) -> tuple[RiskLevel, bool, str | None]:
    """Return ``(risk_level, always_confirm, reason)`` for inline Python execution."""
    src = code.strip()
    if not src:
        return "medium", False, None

    for pattern, reason in _PYTHON_HIGH_RISK_PATTERNS:
        if pattern.search(src):
            return "high", True, reason

    return "medium", False, None
