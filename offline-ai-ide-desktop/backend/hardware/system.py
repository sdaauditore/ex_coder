"""Real operating system metadata detection."""

from __future__ import annotations

import os
import platform
from typing import Any

from hardware.cpu import _run_ps_json


def detect_system() -> dict[str, Any]:
    """Return actual operating system caption, version, build, and architecture."""
    os_name = platform.system()
    caption = platform.platform()
    version = platform.version()
    build = None
    architecture = platform.machine()
    hostname = platform.node()

    if os.name == "nt":
        cim = _run_ps_json(
            "Get-CimInstance Win32_OperatingSystem | "
            "Select-Object Caption,Version,BuildNumber,OSArchitecture | "
            "ConvertTo-Json -Compress"
        )
        if isinstance(cim, dict):
            caption = str(cim.get("Caption") or caption).strip()
            version = str(cim.get("Version") or version).strip()
            build = str(cim.get("BuildNumber") or "").strip() or None
            architecture = str(cim.get("OSArchitecture") or architecture).strip()

    return {
        "os_family": os_name,
        "caption": caption,
        "version": version,
        "build": build,
        "architecture": architecture,
        "hostname": hostname,
        "python_version": platform.python_version(),
    }
