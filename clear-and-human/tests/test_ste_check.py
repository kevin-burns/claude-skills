import json
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from ste_check import check, mask_non_prose

SCRIPT = SCRIPTS_DIR / "ste_check.py"


def rules(text, kind="description"):
    return [f["rule"] for f in check(text, kind)["findings"]]


# --- hard structural rules ---------------------------------------------------------------

def test_semicolon_in_prose_is_found():
    assert rules("Stop the service; then restart it.") == ["semicolon"]


def test_semicolon_in_code_is_not_prose():
    assert rules("Run `a; b` now.\n\n```\nx; y; z\n```\n") == []


def test_phrasal_verb_found():
    assert "phrasal-verb" in rules("Spin up a new node.")


def test_backup_noun_is_not_a_phrasal_verb():
    assert rules("Restore the backup.") == []


def test_marketing_adjective_found():
    assert "marketing-adjective" in rules("A robust pipeline.")


def test_noun_for_verb_found():
    assert "noun-for-verb" in rules("Perform an analysis of the log.")


def test_sentence_cap_depends_on_kind():
    sentence = " ".join(["word"] * 22) + "."
    assert "sentence-length" in rules(sentence, "procedure")
    assert "sentence-length" not in rules(sentence, "description")


def test_abbreviation_does_not_end_a_sentence():
    # "e.g." must not split this into two short sentences and hide its length.
    text = "Use a value, e.g. " + " ".join(["word"] * 24) + "."
    assert "sentence-length" in rules(text)


def test_hard_wrapped_sentence_is_one_sentence():
    text = " ".join(["word"] * 12) + "\n" + " ".join(["word"] * 12) + "\n" + " ".join(["word"] * 6) + ".\n"
    found = [f for f in check(text)["findings"] if f["rule"] == "sentence-length"]
    assert len(found) == 1
    assert found[0]["line"] == 1


def test_list_items_are_not_joined():
    text = "".join(f"- {' '.join(['word'] * 10)}\n" for _ in range(4))
    assert rules(text, "procedure") == []


def test_bold_pseudo_heading_is_not_joined_to_next_sentence():
    text = "**The apply fails with a 403 reading the secret**\n" + " ".join(["word"] * 15) + ".\n"
    assert rules(text, "procedure") == []


def test_un_adjective_is_not_passive():
    assert rules("The tunnel is unaffected.") == []


# --- hedges are content, never findings --------------------------------------------------

def test_modal_perfect_hedge_is_not_a_compound_tense():
    assert rules("The request may have failed.") == []
    assert rules("The request might not have failed.") == []


def test_plain_present_perfect_is_advisory():
    result = check("We have received the report.")
    assert [(f["rule"], f["severity"]) for f in result["findings"]] == [("compound-tense", "advisory")]


# --- advisory heuristics -----------------------------------------------------------------

def test_passive_is_advisory():
    found = check("The file was deleted.")["findings"]
    assert [(f["rule"], f["severity"]) for f in found] == [("passive-voice", "advisory")]


def test_synonym_rotation_is_advisory_and_counts_each_verb():
    found = [f for f in check("Check the port. Verify the port. Check the log.")["findings"]
             if f["rule"] == "synonym-rotation"]
    assert len(found) == 1
    assert found[0]["severity"] == "advisory"
    assert found[0]["text"] == "check ×2, verify ×1"


# --- line numbers and masking ------------------------------------------------------------

def test_masking_keeps_line_numbers():
    text = "```\ncode\n```\nIntro.\n\nStop it; now.\n"
    assert mask_non_prose(text).count("\n") == text.count("\n")
    assert check(text)["findings"][0]["line"] == 6


def test_front_matter_and_urls_are_ignored():
    text = "---\ntitle: a; b\n---\nSee https://example.com/a;b for detail.\n"
    assert rules(text) == []


# --- CLI ---------------------------------------------------------------------------------

def run_cli(*args, stdin=""):
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin,
                          capture_output=True, text=True, check=False)


def test_cli_exit_zero_even_with_findings_and_prints_digest():
    proc = run_cli(stdin="Stop it; now.")
    assert proc.returncode == 0
    assert "HARD" in proc.stdout
    assert "measured: stdin sha256:" in proc.stdout


def test_cli_json_shape():
    proc = run_cli("--json", "--kind", "procedure", stdin="Spin up the node.")
    data = json.loads(proc.stdout)
    assert data["kind"] == "procedure"
    assert data["sentence_cap"] == 20
    assert data["hard"] == 1
    assert data["counts"] == {"phrasal-verb": 1}


def test_cli_unreadable_file_is_usage_error(tmp_path):
    proc = run_cli(str(tmp_path / "missing.md"))
    assert proc.returncode == 2
