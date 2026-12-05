# Provenance — clear-and-human

Sources, citations and the reasoning behind what this skill measures. Kept out of
`SKILL.md` deliberately: none of it changes what the skill does at runtime, and it was
loaded on every invocation for nothing.

Measured before moving (`evals/ablation`, arm G, 2026-08-18): removing it changed nothing
the instrument could see. Between-arm agreement sat at or above the within-arm noise floor
on three of four cases, gaps -0.009 / +0.000 / -0.008 / +0.017. The one guardrail inside
this section — the paragraph on what is deliberately excluded and why — stayed in
`SKILL.md`, because it stops a future agent reaching for an AI-detector score or
burstiness, and that is a runtime behaviour rather than an attribution.

---

Merged and adapted (all MIT / public domain):
- `the-humanizer.md` — channel detection, scoring rubric, structured report (user-supplied from reddit).
- `blader/humanizer` (MIT) — soul/voice section and the self-audit loop.
- `softaworks/agent-toolkit/writing-clearly-and-concisely` (MIT; orig. @joshuadavidthomas) — Strunk layer.
- *The Elements of Style*, Strunk 1918 (public domain).
- `danyuchn/asd-ste100-skill` (MIT, © 2026 Dustin Yuchen Teng) — STE mode: the split between
  structural rules (applied) and lexical rules (advisory without the dictionary), the
  Strict / flavoured strengths, protecting modal hedges, and several of `ste_check.py`'s
  patterns. The rule text in `references/ste-mode.md` is rewritten, not copied, and
  `ste_check.py` is a new ~200-line script, not their 3,700-line linter.
- ASD-STE100 Simplified Technical English, Issue 9 (2025), is © ASD and a registered trademark.
  It is free to request from asd-ste100.org but not free to redistribute, and ASD states it
  grants no individual permissions. Nothing from the standard's text or its approved-word
  dictionary is reproduced here, and this skill is not endorsed by or affiliated with ASD or
  the STEMG.

The two scripts under `scripts/` measure rather than judge — they print a rate and the source
behind it, never a score or a threshold to write toward. Their features come from the
authorship and register literature, not from AI-detection tooling:

- Biber, D. (1988), *Variation Across Speech and Writing*, Cambridge University Press — the
  involved/informational dimension, from which contractions (.90), second person (.86),
  negation (.78), demonstratives (.76), first person (.74), word length (−.58) and
  type/token ratio (−.54) are taken.
- Herbold, Hautli-Janisz, Heuer, Kikteva & Trautsch (2023), *Scientific Reports* 13:18617 —
  nominalisation, counted by suffix rather than parsed, as they did.
- Pavlick & Tetreault (2016), *TACL* 4, 61–74 — contraction expansion measured as a discrete
  formalising edit.
- Bradner, S. (1997), "Key words for use in RFCs to Indicate Requirement Levels", BCP 14,
  RFC 2119 — the requirement group of `fidelity_check.py`'s claim-word list (must, shall,
  should, may, required, recommended, optional). Borrowed as a word list only: RFC 8174
  (Leiba, B., 2017) confines the defined meanings to the uppercase forms, and the script
  matches case-insensitively over ordinary prose. The other three groups — ranking, scope
  and relation — are assembled by judgement and say so in the source.

Two later studies test Biber's framework on LLM output directly, and both bear on this
skill's design:

- Milička, J., Marklová, A., & Cvrček, V. (2025), "Benchmark of stylistic variation in
  LLM-generated texts", arXiv:2509.10179 — Biber's multidimensional analysis over
  **AI-Brown**, a corpus built to parallel BE-21 contemporary British English, across many
  models including Claude and Gemini, replicated in Czech. LLMs shift on **Dimension 1**,
  toward the informational pole, and the shift varies a lot by model. Independent
  confirmation, on general prose rather than academic abstracts, that Dimension 1 is where
  the difference sits — which is what the stiffness axis is built on.
- Dawkins, H., Fraser, K. C., & Kiritchenko, S. (2025), "When Detection Fails", arXiv:2506.09975
  — the same Biber features over 505,159 social-media posts, finding systematic differences
  but **different ones**, because genre changes which features move. That is the argument
  for per-channel rules, with evidence.

Reinhart, A. (maintained), *LLM writing styles*, <https://www.refsmmat.com/notebooks/llm-style.html>
— an annotated bibliography kept by an author of the PNAS study on the same question,
spanning fiction, social media, student writing and code. Useful as a maintained secondary
source; check it before commissioning new research.

Deliberately excluded, and it matters that they are: any AI-detector score (Liang et al.,
*Patterns* 4(7):100779, measured a 61.22% false-positive rate against non-native English
writers across seven detectors), burstiness (no grounding found; GPTZero dropped it in
autumn 2023), and readability indices (validated on schoolchildren and Navy trainees, not on
whether prose sounds like a person). This skill is not a detector and not a grammar checker.
- `ognjengt/founder-skills` (MIT) — the shared-context-file pattern (`FOUNDER_CONTEXT.md`), adopted here as `WRITING_CONTEXT.md`.
- `petergyang/no-ai-slop` (MIT) — checked against this skill on 2026-09-02: 21 of its 23 named patterns were already covered. Two were not, and are now in `ai-patterns.md`: **colon reveals** and **fake-profound kickers**. Its `eval.md` is a numbered pass/fail list the model answers after editing, and that form is the basis of `references/self-check.md` — the one place its design beat ours, because a numbered list is harder to narrate past than a prose audit. Its **portability test** is adopted as core rule 4. **Its em-dash rule is deliberately not carried over**: a flat prohibition, where `ai-patterns.md` holds an author-relative rule measured against a real corpus. It ships no code at all, so every judgement in it is the model asserting.

**The non-native-writer boundary in core rule 3, and `--against`.** Measured 2026-08-15 on offbeat-music.com: 12 pieces, 12,425 words of authorial prose (quoted speech split out), 2019–2024, by a confirmed non-native English writer. Her contraction rate is a median of **2.9 per 1000 words**, band 0.0–5.6, with one published piece at exactly **0.0** — so Layer 3's "restore contractions the draft expanded" had nothing to restore and moved her away from herself, with nothing in the report saying so. Constructions a native-idiom pass would "fix", all hers and all published: *"Calgary-born, Vancouver located musician"*, *"her voice … but need in no way hide"*, *"It is your livingroom dolling up as a venue"*.

**n=1 author.** That is strong enough to change how the skill behaves and not strong enough to state as a norm about non-native writers in general. Median 2.9 is not a target, and nothing in the skill treats it as one.

The finding also exposes an asymmetry worth naming: the Liang et al. citation above guards the **detection** question, and until 2026-09-03 nothing guarded the **rewrite** question. A skill can refuse to score someone as AI and still edit them toward a register that is not theirs.
