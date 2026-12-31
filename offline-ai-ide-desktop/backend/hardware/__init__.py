"""Real host hardware detection package for Offline AI IDE."""

from hardware.cpu import detect_cpu
from hardware.detector import HardwareDetector, analyze_compatibility
from hardware.gpu import detect_gpus
from hardware.memory import detect_memory
from hardware.storage import detect_storage
from hardware.system import detect_system

__all__ = [
    "HardwareDetector",
    "analyze_compatibility",
    "detect_cpu",
    "detect_gpus",
    "detect_memory",
    "detect_storage",
    "detect_system",
]
