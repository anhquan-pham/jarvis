"""Real readings from this PC. Anything unavailable is reported as None."""
import shutil
import subprocess

import psutil

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: no console flash


def gpu() -> tuple[int | None, int | None]:
    """Return (load %, memory %) from nvidia-smi."""
    tool = shutil.which("nvidia-smi")
    if tool is None:
        return None, None
    try:
        out = subprocess.run(
            [tool, "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, check=True, creationflags=NO_WINDOW,
        ).stdout
        load, used, total = (float(x) for x in out.splitlines()[0].split(","))
        return round(load), round(used / total * 100)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, ZeroDivisionError):
        return None, None


def read() -> dict:
    load, memory = gpu()
    return {"cpu": round(psutil.cpu_percent(interval=0.2)),
            "ram": round(psutil.virtual_memory().percent),
            "gpu": load, "gpu_memory": memory}
