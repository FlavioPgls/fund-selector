"""Make the ``src`` layout importable when the app runs via ``streamlit run app.py``.

Streamlit puts the folder of the main script on ``sys.path``; this module adds
``src/`` so that pages can ``import fundselector`` without installing the package.
"""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
