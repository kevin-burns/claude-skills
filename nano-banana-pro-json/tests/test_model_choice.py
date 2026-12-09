import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from generate_image import DEFAULT_MODEL, MODEL_ENV, MODELS, resolve_model, resolve_resolution


def test_default_is_the_everyday_model_not_pro():
    # Nano Banana 3 became the default 2026-12-09: same per-image price as 2.1.
    assert DEFAULT_MODEL == "nb3"
    assert resolve_model(None, env={}) == ("nb3", "gemini-nano-banana-3")


def test_flash_still_selects_nano_banana_2_1():
    assert resolve_model("flash", env={}) == ("flash", "gemini-nano-banana-2.1")


def test_pro_alias():
    assert resolve_model("pro", env={}) == ("pro", "gemini-3-pro-image")


def test_nb3_alias():
    # ID as listed by the Gemini API models endpoint, 2026-12-09.
    assert resolve_model("nb3", env={}) == ("nb3", "gemini-nano-banana-3")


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


# --- aspect ratio --------------------------------------------------------------------

from generate_image import ASPECT_RATIO_PROMPT, check_aspect_ratio


def test_no_ratio_is_fine():
    assert check_aspect_ratio(None, MODELS["pro"]) is None


def test_pro_refuses_extreme_ratios_and_flash_does_not():
    for ratio in ("1:4", "4:1", "1:8", "8:1"):
        assert "does not support" in check_aspect_ratio(ratio, MODELS["pro"])
        assert check_aspect_ratio(ratio, MODELS["flash"]) is None
        assert check_aspect_ratio(ratio, MODELS["lite"]) is None


def test_pro_accepts_its_documented_ratios():
    pro_ratios = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
    assert all(check_aspect_ratio(r, MODELS["pro"]) is None for r in pro_ratios)
    assert len(ASPECT_RATIO_PROMPT) == 14


def test_unknown_ratio_from_json_config_is_rejected_before_any_api_call():
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "generate_image.py"),
         "-p", "x", "-f", "x.png", "-k", "dummy",
         "-j", '{"output_settings": {"aspect_ratio": "7:3"}}'],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 2
    assert "Unknown aspect ratio" in proc.stderr


# Resolution: 2K by default (blog heroes need >= 2000 px wide; 1K at 16:9 is 1376 px).
# 1K and 4K only when asked. An edit with no -r still matches the input image's size.
def test_generation_defaults_to_2k():
    assert resolve_resolution(None, MODELS["nb3"]) == "2K"


def test_explicit_resolution_wins():
    assert resolve_resolution("1K", MODELS["nb3"]) == "1K"
    assert resolve_resolution("4K", MODELS["nb3"]) == "4K"


def test_lite_without_a_flag_gets_1k_not_an_error():
    assert resolve_resolution(None, MODELS["lite"]) == "1K"


def test_edit_without_a_flag_matches_the_input_size():
    assert resolve_resolution(None, MODELS["nb3"], input_size=(800, 600)) == "1K"
    assert resolve_resolution(None, MODELS["nb3"], input_size=(2752, 1536)) == "2K"
    assert resolve_resolution(None, MODELS["nb3"], input_size=(4000, 2000)) == "4K"


def test_edit_with_an_explicit_1k_is_not_auto_detected():
    # The old code treated "1K" as "not set", so -r 1K on a large input gave 2K or 4K.
    assert resolve_resolution("1K", MODELS["nb3"], input_size=(4000, 2000)) == "1K"
