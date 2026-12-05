import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from generate_image import DEFAULT_MODEL, MODEL_ENV, MODELS, resolve_model


def test_default_is_the_everyday_model_not_pro():
    assert DEFAULT_MODEL == "flash"
    assert resolve_model(None, env={}) == ("flash", "gemini-nano-banana-2.1")


def test_pro_alias():
    assert resolve_model("pro", env={}) == ("pro", "gemini-3-pro-image")


def test_alias_is_case_insensitive():
    assert resolve_model("PRO", env={})[1] == MODELS["pro"]


def test_env_sets_the_default_and_flag_beats_env():
    env = {MODEL_ENV: "pro"}
    assert resolve_model(None, env=env)[1] == MODELS["pro"]
    assert resolve_model("lite", env=env)[1] == MODELS["lite"]


def test_full_gemini_id_passes_through():
    assert resolve_model("gemini-3.1-flash-image", env={}) == (None, "gemini-3.1-flash-image")


def test_unknown_model_is_rejected():
    with pytest.raises(ValueError):
        resolve_model("banana-max", env={})


def test_cli_rejects_unknown_model_before_any_api_call():
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "generate_image.py"),
         "-p", "x", "-f", "x.png", "-m", "banana-max", "-k", "dummy"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 2
    assert "Unknown model" in proc.stderr


def test_lite_rejects_2k_before_any_api_call():
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "generate_image.py"),
         "-p", "x", "-f", "x.png", "-m", "lite", "-r", "2K", "-k", "dummy"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 2
    assert "1K only" in proc.stderr
