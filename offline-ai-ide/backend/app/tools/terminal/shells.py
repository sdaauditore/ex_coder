"""Cross-platform shell detection for PowerShell, CMD, and Bash."""

from __future__ import annotations

import os
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

ShellType = Literal["powershell", "cmd", "bash"]


@dataclass(frozen=True)
class ShellInfo:
    id: ShellType
    label: str
    executable: str | None
    available: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _find_powershell() -> str | None:
    pwsh = shutil.which("pwsh")
    if pwsh:
        return pwsh
    win_ps = shutil.which("powershell")
    if win_ps:
        return win_ps
    if os.name == "nt":
        candidates = [
            Path(r"C:\Program Files\PowerShell\7\pwsh.exe"),
            Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
        ]
        for path in candidates:
            if path.is_file():
                return str(path)
    return None


def _find_cmd() -> str | None:
    if os.name != "nt":
        return None
    found = shutil.which("cmd")
    if found:
        return found
    default = Path(r"C:\Windows\System32\cmd.exe")
    return str(default) if default.is_file() else None


def _find_bash() -> str | None:
    found = shutil.which("bash")
    if found:
        return found
    if os.name == "nt":
        candidates = [
            Path(r"C:\Program Files\Git\bin\bash.exe"),
            Path(r"C:\Program Files\Git\usr\bin\bash.exe"),
            Path(r"C:\Program Files (x86)\Git\bin\bash.exe"),
        ]
        for path in candidates:
            if path.is_file():
                return str(path)
    else:
        for path in (Path("/bin/bash"), Path("/usr/bin/bash")):
            if path.is_file():
                return str(path)
    return None


def detect_shells() -> list[ShellInfo]:
    """Return available shell descriptors for this host."""
    ps_exe = _find_powershell()
    cmd_exe = _find_cmd()
    bash_exe = _find_bash()

    ps_label = (
        "PowerShell 7"
        if ps_exe and Path(ps_exe).name.lower().startswith("pwsh")
        else "Windows PowerShell"
    )

    return [
        ShellInfo(id="powershell", label=ps_label, executable=ps_exe, available=ps_exe is not None),
        ShellInfo(id="cmd", label="Windows CMD", executable=cmd_exe, available=cmd_exe is not None),
        ShellInfo(id="bash", label="Bash", executable=bash_exe, available=bash_exe is not None),
    ]


def get_shell_executable(shell: ShellType) -> ShellInfo:
    """Look up a specific shell and raise if unavailable on this host."""
    for info in detect_shells():
        if info.id == shell:
            if not info.available or not info.executable:
                raise FileNotFoundError(f"Shell '{shell}' is not installed or not found on this system.")
            return info
    raise ValueError(f"Unsupported shell type: '{shell}'.")


def get_default_shell() -> ShellType:
    """Pick the best default shell for the current operating system."""
    shells = {s.id: s for s in detect_shells()}
    if os.name == "nt":
        if shells["powershell"].available:
            return "powershell"
        if shells["cmd"].available:
            return "cmd"
        return "bash"
    if shells["bash"].available:
        return "bash"
    return "powershell"
