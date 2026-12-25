"""Runtime settings loaded from the environment."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    project_root: Path
    db_path: Path
    gemini_api_key: str
    gemini_model: str
    evidence_lookback_minutes: int = 90
    evidence_lookahead_minutes: int = 5
    change_lookback_minutes: int = 360


def load_settings(db_path=None):
    """Load settings. An empty Gemini key leaves the local evidence engine in charge."""
    load_dotenv(PROJECT_ROOT / ".env")
    configured = os.getenv("NEXUS_DB_PATH", "data/nexus_synthetic.db")
    if db_path is not None:
        resolved_db = Path(db_path)
    else:
        resolved_db = Path(configured)
    if not resolved_db.is_absolute():
        resolved_db = PROJECT_ROOT / resolved_db
    return Settings(
        project_root=PROJECT_ROOT,
        db_path=resolved_db,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
<<<<<<< HEAD
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
=======
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
>>>>>>> f54c8c4 (Update NEXUS AI UI and features)
    )
