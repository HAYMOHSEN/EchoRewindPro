import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    """Every test gets its own data folder; nothing touches the real profile."""
    monkeypatch.setenv("ECHOREWIND_DATA", str(tmp_path / "data"))
    yield tmp_path / "data"


@pytest.fixture
def models_dir():
    d = Path(os.environ.get("ECHOREWIND_MODELS", ROOT / "models"))
    if not (d / "whisper-base" / "encoder.int8.onnx").exists():
        pytest.skip("speech models not present (run tools/fetch_models.py)")
    return d


@pytest.fixture
def speech_dir():
    d = ROOT / "tests" / "data"
    return d
