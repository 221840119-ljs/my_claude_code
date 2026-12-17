"""Project-local paths for data managed by this application."""
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
APP_DATA_DIR = PROJECT_ROOT / ".my-claude-code"
