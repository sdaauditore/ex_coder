"""Local integrated terminal and process management package."""

from app.tools.terminal.manager import TerminalProcessManager, TerminalSession
from app.tools.terminal.shells import ShellInfo, ShellType, detect_shells, get_default_shell

__all__ = [
    "ShellInfo",
    "ShellType",
    "TerminalProcessManager",
    "TerminalSession",
    "detect_shells",
    "get_default_shell",
]
