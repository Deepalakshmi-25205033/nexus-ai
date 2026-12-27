import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Tests never call the real Gemini API; load_dotenv will not override these.
os.environ["GEMINI_API_KEY"] = ""

from nexus.config import load_settings  # noqa: E402
from nexus.db import EvidenceRepository  # noqa: E402
from nexus.models import AbnormalSignal  # noqa: E402
from nexus.seed import seed_database  # noqa: E402


@pytest.fixture()
def db_path(tmp_path):
    return seed_database(tmp_path / "nexus_test.db")


@pytest.fixture()
def settings(db_path):
    return load_settings(db_path)


@pytest.fixture()
def presets(db_path):
    with EvidenceRepository(db_path) as repo:
        return {row["signal_id"]: row for row in repo.list_demo_signals()}


def to_signal(row, label=None):
    return AbnormalSignal(
        asset_id=row["asset_id"],
        metric=row["metric"],
        observed_value=row["observed_value"],
        unit=row["unit"],
        timestamp=row["ts"],
        baseline_value=row["baseline_value"],
        description=row["description"],
        source="preset",
        signal_id=label if label is not None else row["signal_id"],
    )
