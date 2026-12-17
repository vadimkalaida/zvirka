import sys
from pathlib import Path

# --import-mode=importlib doesn't add this folder to sys.path: the shared update_fixtures
# helper is imported by name.
sys.path.insert(0, str(Path(__file__).parent))
