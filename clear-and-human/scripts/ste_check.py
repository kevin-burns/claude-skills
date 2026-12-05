#!/usr/bin/env python3
"""Check a draft against the STRUCTURAL rules of Simplified Technical English (STE).

STE mode in clear-and-human is opt-in, for text where a misreading has a cost: runbooks,
procedures, error messages, tool descriptions, instructions another agent will parse. This
script finds the rule breaks you can point at -- a semicolon, a 31-word sentence, "spin up".
It does not judge whether the text is good, and it prints no score.

WHAT IT DOES NOT CHECK, AND WHY.

  * The approved-word dictionary. ASD-STE100 (Issue 9, 2025) is free to obtain from ASD but
    not free to redistribute: reproduction needs ASD's written authority, and ASD states it
    issues no individual permissions. So no list of approved or unapproved words is in this
    repository. The lexical rules are guidance in references/ste-mode.md, not checks here.
  * Hedges and modality. "may have failed" is a claim about confidence, and confidence is
    content. A checker that pressures hedges out would rewrite claims. "may/might/could ...
    have <participle>" is deliberately NOT reported as a compound tense.
  * Noun clusters. Counting stacked nouns needs part-of-speech tagging; a regex version
    flags constantly and teaches the reader to ignore the report.

Findings are HARD (a structural rule with a mechanical test) or ADVISORY (a heuristic with
known false positives: passive voice and compound tenses). Either way the exit code is 0 --
the report informs the rewrite, it does not gate it. Exit 2 is a usage error.

Approach and several rule patterns adapted from danyuchn/asd-ste100-skill (MIT, (c) 2026
Dustin Yuchen Teng). See references/provenance.md.

Usage:
    ste_check.py FILE                    # descriptive text, 25-word sentence cap
    ste_check.py --kind procedure FILE   # instructions, 20-word cap
    cat FILE | ste_check.py --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SENTENCE_CAP = {"procedure": 20, "description": 25}

PARTICIPLES = (
    "given|taken|made|done|found|seen|known|shown|written|built|sent|set|run|read|kept|held|"
    "left|put|begun|become|come|gone|got|gotten|lost|paid|said|told|thought|brought|bought|"
    "chosen|broken|spoken|frozen|hidden|driven|fallen|drawn|grown|thrown|understood|stuck|led"
)

# (rule, severity, pattern, advice). Patterns run over prose with code, URLs, tables and
# front matter blanked out, so a semicolon in a shell command is never a finding.
RULES: list[tuple[str, str, re.Pattern[str], str]] = [
    ("semicolon", "hard", re.compile(r";"),
     "STE does not permit the semicolon. Write two sentences."),
    ("phrasal-verb", "hard",
     re.compile(r"\b(?:spin(?:s|ning)? up|spun up|reach(?:es|ed|ing)? out|div(?:e|es|ed|ing) into|"
                r"dove into|kick(?:s|ed|ing)? off|circl(?:e|es|ed|ing) back|touch(?:es|ed|ing)? base|"
                r"set(?:s|ting)? up|carr(?:y|ies|ied|ying) out|find(?:s|ing)? out|found out|"
                r"figur(?:e|es|ed|ing) out|look(?:s|ed|ing)? into|turn(?:s|ed|ing)? off|turn(?:s|ed|ing)? on|"
                r"go(?:es|ing)? over|went over|back(?:s|ed|ing)? up|roll(?:s|ed|ing)? back|"
                r"roll(?:s|ed|ing)? out)\b", re.I),
     "Phrasal verb: its meaning is not the sum of its parts. Use one verb (start, contact, do, "
     "examine, stop). A noun such as 'a backup' or 'the setup' is fine."),
    ("marketing-adjective", "hard",
     re.compile(r"\b(?:seamless(?:ly)?|robust(?:ly)?|cutting-edge|effortless(?:ly)?|blazing[- ]fast|"
                r"world-class|state-of-the-art|game-chang(?:ing|er)|powerful|best-in-class)\b", re.I),
     "A claim of quality, not a fact. Delete it, or give the measurement that earns it."),
    ("noun-for-verb", "hard",
     re.compile(r"\b(?:perform(?:s|ed|ing)?|conduct(?:s|ed|ing)?|make(?:s)?|made|making|"
                r"carr(?:y|ies|ied|ying) out|provid(?:e|es|ed|ing))\s+(?:a|an|the)\s+"
                r"\w+(?:tion|sion|ment|ance|ence|ysis)\b", re.I),
     "An action written as a noun. Use the verb ('analyse the log', not 'perform an analysis')."),
    ("passive-voice", "advisory",
     # (?!un): "is unaffected", "was unchanged" are adjectives, not passives.
     re.compile(r"\b(?:is|are|was|were|be|been|being)\s+(?!un)(?:\w+ed|" + PARTICIPLES + r")\b"
                r"(?!\s+(?:to|for|by)\s+\w+ing)", re.I),
     "Possible passive. In an instruction, name who acts. In a description it is permitted when "
     "the actor is unknown or does not matter."),
    ("compound-tense", "advisory",
     re.compile(r"(?<!\bmay )(?<!\bmight )(?<!\bcould )(?<!\bshould )(?<!\bwould )(?<!\bmust )"
                r"(?<!\bmay not )(?<!\bmight not )(?<!\bcould not )"
                r"\b(?:has|have|had)\s+(?:been\s+)?(?:\w+ed|" + PARTICIPLES + r")\b", re.I),
     "Compound tense. Use simple past or present, unless current relevance is the point "
     "('the job has completed and its output is ready'). Then keep it."),
]

# One word, one meaning: verbs commonly rotated for one action. Reported when a document
# uses two or more members of a group. ADVISORY, because "correct" is also an adjective and
# "show" a noun, and only the writer knows whether two verbs name one action. Only
# near-interchangeable verbs belong here -- error/fault/failure are different concepts.
SYNONYM_GROUPS = [
    ("check", "verify", "confirm", "validate"),
    ("delete", "remove", "erase"),
    ("start", "launch", "begin", "initiate"),
    ("stop", "halt", "terminate"),
    ("show", "display"),
    ("use", "utilise", "utilize", "employ"),
    ("fix", "repair", "correct"),
]

SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|\n|$)")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
# A newline inside a paragraph is wrapping, not a sentence end. Without this, a 40-word
# sentence hard-wrapped at 95 columns reads as three short ones and is never reported.
# A line can continue the previous one only if it does not open a block of its own.
CONTINUES = re.compile(r"[ \t]*(?![-*+][ \t]|\d{1,9}[.)][ \t]|#|>|\|)\S")
# ...and the previous line must not be a block that ends at its newline: a heading, or a
# line that is bold and nothing else ("**The apply fails with a 403**"), which runbooks use
# as a heading. Found in the first smoke test: such a line was glued to the next sentence.
STANDS_ALONE = re.compile(r"^\s*(?:#.*|\*\*[^*]+\*\*:?|__[^_]+__:?|)\s*$")


def join_soft_wraps(prose: str) -> str:
    """Replace each wrapping newline with a space. Same length, so offsets do not move."""
    lines = prose.split("\n")
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        if i == len(lines) - 1:
            break
        wraps = not STANDS_ALONE.match(line) and CONTINUES.match(lines[i + 1])
        out.append(" " if wraps else "\n")
    return "".join(out)


ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|etc|vs|cf|approx|Fig|No)\.", re.I)


def measured_digest(text: str) -> str:
    """SHA-256 prefix of the exact bytes measured; same format as the sibling scripts."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _blank(match: re.Match[str]) -> str:
    """Replace a span with spaces but keep its newlines, so line numbers survive."""
    return re.sub(r"[^\n]", " ", match.group(0))


def mask_non_prose(text: str) -> str:
    """Blank out code, tables, URLs and front matter without moving any line."""
    text = re.sub(r"\A---\n.*?\n---\n", _blank, text, flags=re.S)
    text = re.sub(r"^(```|~~~).*?^\1[^\n]*$", _blank, text, flags=re.S | re.M)
    text = re.sub(r"`[^`\n]+`", _blank, text)
    text = re.sub(r"^\s*\|.*\|\s*$", _blank, text, flags=re.M)
    text = re.sub(r"^[ \t]{4,}\S.*$", _blank, text, flags=re.M)
    text = re.sub(r"\]\([^)]*\)", _blank, text)
    text = re.sub(r"https?://\S+", _blank, text)
    # Keep abbreviation dots from ending a sentence: "e.g." -> "e g ".
    return ABBREVIATION.sub(lambda m: m.group(0).replace(".", " "), text)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _excerpt(text: str, start: int, end: int, width: int = 70) -> str:
    snippet = " ".join(text[start:end].split())
    return snippet if len(snippet) <= width else snippet[: width - 1] + "…"


def check(text: str, kind: str = "description") -> dict:
    prose = mask_non_prose(text)
    cap = SENTENCE_CAP[kind]
    findings: list[dict] = []

    for rule, severity, pattern, advice in RULES:
        for m in pattern.finditer(prose):
            findings.append({
                "rule": rule, "severity": severity, "line": _line_of(prose, m.start()),
                "text": _excerpt(text, m.start(), m.end()), "advice": advice,
            })

    for m in SENTENCE.finditer(join_soft_wraps(prose)):
        words = WORD.findall(m.group(0))
        if len(words) > cap:
            findings.append({
                "rule": "sentence-length", "severity": "hard",
                "line": _line_of(prose, m.start()),
                "text": _excerpt(text, m.start(), m.end()),
                "advice": f"{len(words)} words; the {kind} cap is {cap}. One idea per sentence.",
            })

    lowered = prose.lower()
    for group in SYNONYM_GROUPS:
        used = {}
        for verb in group:
            hits = re.findall(rf"\b{verb}(?:s|d|ed|ing|es)?\b", lowered)
            if hits:
                used[verb] = len(hits)
        if len(used) >= 2:
            first = min(re.search(rf"\b{v}", lowered).start() for v in used)
            findings.append({
                "rule": "synonym-rotation", "severity": "advisory", "line": _line_of(prose, first),
                "text": ", ".join(f"{v} ×{n}" for v, n in used.items()),
                "advice": "One word, one meaning: if these name the same action, pick one. If they "
                          "are different actions, ignore this.",
            })

    findings.sort(key=lambda f: (f["line"], f["rule"]))
    counts: dict[str, int] = {}
    for f in findings:
        counts[f["rule"]] = counts.get(f["rule"], 0) + 1
    return {
        "kind": kind,
        "sentence_cap": cap,
        "hard": sum(1 for f in findings if f["severity"] == "hard"),
        "advisory": sum(1 for f in findings if f["severity"] == "advisory"),
        "counts": counts,
        "findings": findings,
        "sha256": measured_digest(text),
    }


def format_report(result: dict, label: str) -> str:
    lines = [
        f"STE STRUCTURAL CHECK ({result['kind']}, sentence cap {result['sentence_cap']} words)",
        f"hard findings: {result['hard']}   advisory: {result['advisory']}",
        "Not checked: the approved-word dictionary (not redistributable), hedges (content), "
        "noun clusters.",
        "",
    ]
    if not result["findings"]:
        lines.append("No structural findings. The lexical rules still need a read: see references/ste-mode.md.")
    for f in result["findings"]:
        tag = "HARD" if f["severity"] == "hard" else "advisory"
        lines.append(f"L{f['line']:<4} {tag:<8} {f['rule']:<20} {f['text']}")
        lines.append(f"      {f['advice']}")
    lines += ["", f"measured: {label} sha256:{result['sha256']}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("file", nargs="?", help="file to check (default: stdin)")
    parser.add_argument("--kind", choices=sorted(SENTENCE_CAP), default="description",
                        help="procedure: 20-word sentences; description: 25 (default)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)

    if args.file:
        try:
            text = Path(args.file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"ste_check: cannot read {args.file}: {exc}", file=sys.stderr)
            return 2
        label = args.file
    else:
        text, label = sys.stdin.read(), "stdin"

    result = check(text, args.kind)
    print(json.dumps(result, indent=2) if args.json else format_report(result, label))
    return 0


if __name__ == "__main__":
    sys.exit(main())
