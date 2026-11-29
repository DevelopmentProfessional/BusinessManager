import sys
from pathlib import Path

STAFF_API_ROOT = Path(__file__).resolve().parents[1]
if str(STAFF_API_ROOT) not in sys.path:
    sys.path.insert(0, str(STAFF_API_ROOT))
