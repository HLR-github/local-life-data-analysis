"""Execute every notebook in place with the project virtual environment's kernel."""
from __future__ import annotations

import os
import sys
import time
import warnings
from pathlib import Path

# Keep every Jupyter runtime/config/cache artifact inside the workspace. Some
# Windows sandboxes deny creating C:\Users\<name>\.ipython even though the
# project itself is writable.
ROOT = Path(__file__).resolve().parents[1]
JUPYTER_CACHE = ROOT / ".cache" / "jupyter"
for sub in ("runtime", "data", "config", "ipython"):
    (JUPYTER_CACHE / sub).mkdir(parents=True, exist_ok=True)
os.environ["JUPYTER_RUNTIME_DIR"] = str(JUPYTER_CACHE / "runtime")
os.environ["JUPYTER_DATA_DIR"] = str(JUPYTER_CACHE / "data")
os.environ["JUPYTER_CONFIG_DIR"] = str(JUPYTER_CACHE / "config")
os.environ["IPYTHONDIR"] = str(JUPYTER_CACHE / "ipython")
os.environ["JUPYTER_PATH"] = str(JUPYTER_CACHE / "data")
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
# On Windows the default secure-write helper calls SetFileSecurity on the
# kernel connection file; confined workspaces can reject that ACL change.
# The runtime files already live in this project's writable .cache directory.
os.environ["JUPYTER_ALLOW_INSECURE_WRITES"] = "true"
warnings.filterwarnings("ignore", message="Insecure writes have been enabled.*")

import nbformat
from nbclient import NotebookClient


def main() -> None:
    paths = sorted((ROOT / "notebooks").glob("*.ipynb"))
    if not paths:
        raise SystemExit("No notebooks found. Run scripts/make_notebooks.py first.")
    for path in paths:
        started = time.perf_counter()
        nb = nbformat.read(path, as_version=4)
        client = NotebookClient(
            nb,
            timeout=180,
            kernel_name="python3",
            resources={"metadata": {"path": str(path.parent)}},
        )
        try:
            client.execute()
        except Exception as exc:  # make the failing notebook/cell easy to locate
            print(f"FAILED {path.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            raise
        nbformat.write(nb, path)
        print(f"executed {path.name}: {len(nb.cells)} cells in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
