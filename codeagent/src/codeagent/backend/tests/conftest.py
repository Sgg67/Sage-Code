"""Puts backend/ on sys.path so this suite's bare imports (`from database.database
import ...`, `from routers.auth import ...`, `from utils import *`, etc.) resolve
the same way they do when main_endpoints.py itself is run with backend/ as the
uvicorn app_dir (see backend/main.py's run_api()) -- these modules were never
written as a codeagent.backend.tests package with relative/absolute imports.
"""

import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).parents[1]
_TESTS_DIR = Path(__file__).parent

for path in (_BACKEND_DIR, _TESTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
