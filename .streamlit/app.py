"""Compatibility entry point for Streamlit deployments configured to .streamlit/app.py.

The actual dashboard remains in the repository-root app.py.
"""
from pathlib import Path
import runpy
import sys

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPOSITORY_ROOT))

runpy.run_path(str(REPOSITORY_ROOT / "app.py"), run_name="__main__")
