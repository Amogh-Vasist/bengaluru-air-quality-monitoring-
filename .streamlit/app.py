"""Compatibility entry point for Streamlit deployments configured to .streamlit/app.py.

The actual dashboard remains in the repository-root app.py. Refresh the
repository-local data module before executing the dashboard so Streamlit
reruns cannot retain an older imported module after a deployment update.
"""
from pathlib import Path
import importlib
import runpy
import sys

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
repository_root = str(REPOSITORY_ROOT)

# Prefer this checkout and discard any previously cached copy of the module.
sys.path.insert(0, repository_root)
importlib.invalidate_caches()
sys.modules.pop("cpcb_excel_data", None)
sys.modules.pop("bengaluru_roads", None)

runpy.run_path(str(REPOSITORY_ROOT / "app.py"), run_name="__main__")
