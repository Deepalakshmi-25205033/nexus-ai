
"""One-command setup and launch for NEXUS AI."""

import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"

os.chdir(ROOT)

if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10 or newer is required.")

print("[1/4] Creating virtual environment...")

if not ENV.exists():
    venv.EnvBuilder(with_pip=True).create(ENV)

python = ENV / (
    "Scripts/python.exe" if os.name == "nt" else "bin/python"
)

print("[2/4] Installing dependencies...")

subprocess.check_call([
    str(python), "-m", "pip", "install",
    "-r", str(ROOT / "requirements.txt")
])

print("[3/4] Preparing synthetic database...")

print("Database initialization is handled by the application.")

print("[4/4] Starting NEXUS AI...")
print("Open http://localhost:8501")

subprocess.check_call([
    str(python), "-m", "streamlit", "run", "app.py"
])
