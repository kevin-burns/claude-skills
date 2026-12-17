# claude-skills

![claude-skills banner](images/banner.webp)

Thirty-six [Agent Skills](https://agentskills.io) and nine subagents I build and maintain,
kept public so they can be versioned and shared. A skill is a directory with a `SKILL.md`;
some bundle scripts, evals or reference files. A **subagent** is a different thing: a separate
assistant, with its own tools and model, that the main session hands a self-contained job to
and gets a report back from. Those live under [`agents/`](./agents).

**You never call a skill by name.** It triggers automatically when what you ask matches a
skill's description — you describe the task, the model picks the skill. That is true in every
harness below, and it is why installing a skill is the whole of using it.

**New here? Start with [`clear-and-human`](./clear-and-human)** — it needs nothing installed,
and it is the one you will reach for most. [`readability`](./readability) pairs with it and
also installs nothing. If you would rather see a skill drive a real tool, try
[`markdown-converter`](./markdown-converter), which needs only `uv` and turns a PDF into
Markdown in one step.

The name says Claude because that is where they started and where the subagents run. **The
skills themselves are the open Agent Skills format** and load unchanged in Claude Code, Codex,
OpenCode and Kiro — this repo ships a plugin manifest for Claude Code and Codex.

All MIT (see [`LICENSE`](./LICENSE)). Skills wrapping an external tool carry a **Provenance**
note crediting the upstream project and its licence — MIT covers the skill content, not the
wrapped tools. [`CHANGELOG.md`](./CHANGELOG.md) records each addition: what it does, when to
reach for it, and what it deliberately won't do.

## Install

Three ways in. Pick by whether you want **all of them or one**, and **a snapshot or a live link**.

| | you get | updates |
|---|---|---|
| **Claude Code plugin** | all 36 skills + 9 subagents | `/plugin marketplace update`, deliberate |
| **Codex plugin** | all 36 skills | `codex plugin marketplace update`, deliberate |
| **Symlink** | whichever you pick | instant — it is a live link to this repo |

### Claude Code — the whole set

```bash
/plugin marketplace add kevin-burns/claude-skills
/plugin install claude-skills@kevin-burns
```

Skills arrive namespaced `claude-skills:<name>`.

### Codex — the whole set

```bash
codex plugin marketplace add https://github.com/kevin-burns/claude-skills
codex plugin add claude-skills@kevin-burns
```

Same namespacing. Subagents are the part that doesn't port: `agents/*.md` uses Claude Code's
frontmatter (`tools`, `model`), which Codex doesn't read. The skills travel, the fleet doesn't.

### Symlink — one at a time, live

```bash
ln -s "$(pwd)/clear-and-human" ~/.claude/skills/clear-and-human     # Claude Code, OpenCode
ln -s "$(pwd)/clear-and-human" ~/.agents/skills/clear-and-human     # Codex, OpenCode
ln -s "$(pwd)/clear-and-human" ~/.kiro/skills/clear-and-human       # Kiro
ln -s "$(pwd)/agents/fact-verifier.md" ~/.claude/agents/fact-verifier.md
```

Symlinking keeps this repo the single source of truth — edits here are picked up immediately.
Take this path if you're editing the skills as well as using them, or if you want two of them
rather than thirty-six.

[OpenCode](https://opencode.ai/docs/skills/) needs no separate step: it already scans
`~/.claude/skills/` and `~/.agents/skills/`, so a symlink made for either of the others is
picked up with no second install.

### Kiro — take the skills, leave the agents

[Kiro](https://kiro.dev/docs/skills/) reads the same Agent Skills format from
`~/.kiro/skills/` (global) and `.kiro/skills/` (per workspace), with the workspace copy
winning when both define a skill of the same name. Symlink whichever you want, as above, or
use **Agent Steering & Skills → + → Import a skill**, which takes a GitHub URL or a local
folder. Kiro also lets you invoke a skill explicitly by typing `/` and its name, which the
other harnesses here do not.

**Do not try to install [`agents/`](./agents) into Kiro.** Kiro has its own sub-agents and
its own directory for them, and it does not read Claude Code's `agents/*.md`: those declare
`tools` and `model` in frontmatter, while Kiro configures agents through its own settings
with different keys. Nothing here will work as a Kiro sub-agent, and the failure would be a
silent one — the files are simply ignored. The skills travel to Kiro; the fleet does not, the
same as with Codex.

Kiro's **Powers** are its plugin shape — a directory with a `plugin.json` manifest bundling
skills, MCP servers and steering files, installable from its marketplace or a GitHub URL.
This repo does **not** ship one: the manifest's required fields are not published, and a
manifest that is wrong fails silently rather than loudly. Symlink or import the skills
instead.

### Two things worth knowing before installing the plugin

- **It copies.** A plugin install is a snapshot in the harness's cache, not a live link.
  Editing this repo afterwards changes nothing until you update.
- **It costs context.** Every skill's description loads in every session so the model can
  decide when to reach for one — about **6.4k tokens always-on** for the full set, before any
  skill fires. `claude plugin details claude-skills` prints the per-skill breakdown. If you
  want two or three of these, symlink those instead.

## Standalone repos

Three of these skills also live in a repo of their own, published from here on every merge.
The reason is audience: someone looking for a Ghost publishing tool or a Terragrunt reference
is not going to find it inside one person's collection of thirty-six skills, and the competing
tools for both are standalone. Each mirror is a working plugin in its own right.

| skill | repo | who it is for |
|---|---|---|
| [ghost-publish](./ghost-publish) | [kevin-burns/ghost-publish](https://github.com/kevin-burns/ghost-publish) | Ghost users |
| [terragrunt-skill](./terragrunt-skill) | [kevin-burns/terragrunt-skill](https://github.com/kevin-burns/terragrunt-skill) | Terragrunt users |
| [transcribe-summarize](./transcribe-summarize) | [kevin-burns/transcribe-summarize](https://github.com/kevin-burns/transcribe-summarize) | anyone with recorded meetings who would rather not upload them |

```bash
claude plugin marketplace add kevin-burns/ghost-publish
claude plugin install ghost-publish@ghost-publish
```

The mirrors are **generated**. Edit the skill here; never edit a mirror directly, or the next
merge overwrites it.

## Skills

Grouped by what you would be trying to do. Every skill appears in exactly one group.

[Writing and editing](#writing-and-editing) · [Career and job search](#career-and-job-search) · [Publishing and documents](#publishing-and-documents) · [Images and diagrams](#images-and-diagrams) · [Cloud and infrastructure](#cloud-and-infrastructure) · [Engineering workflow](#engineering-workflow) · [Knowledge and capture](#knowledge-and-capture) · [Planning and decisions](#planning-and-decisions)

### Writing and editing

Prose for humans, and telling whether a draft reads like one wrote it.

| Skill | What it does | Wraps |
|---|---|---|
| [clear-and-human](./clear-and-human) | Construct, review, score, and rewrite prose so it reads human, not AI — with optional stdlib scripts that measure register, check a rewrite invented nothing, and check Simplified Technical English structure | — |
| [readability](./readability) | Find where a reader falls off a draft — weak paragraph junctions, back-references with no antecedent nearby, terms used before they are explained — then dispatch a **fresh-context second reader** for the contradictions no script can see. Reports locations, never a grade level: the formulas were validated on schoolchildren and Navy trainees, and Redish (2000) reports their validity for adult technical readers is unknown | — |
| [hook-and-human](./hook-and-human) | Write, punch up, and review persuasive marketing copy without fabricating. **The line against `clear-and-human`: persuasive intent.** Copy meant to convert — ads, hooks, growth posts, video titles — comes here; anything neutral and credibility-first goes there | — |

### Career and job search

The documents an application is made of, the feeds that find the roles, and rehearsing the interview they lead to.

| Skill | What it does | Wraps |
|---|---|---|
| [cv-and-human](./cv-and-human) | Tailor a CV — or a LinkedIn profile (job-seeker lens) — to pass automated HR/ATS screening and Recruiter search while staying truthful and human — keyword/JD matching, parseability, de-slop, optional red-team | — |
| [cv-cover-letter](./cv-cover-letter) | Draft a cover letter from a job posting and your own CV: every claim traces to something you actually said, arithmetic-derived claims are flagged rather than asserted, and it **stops when the evidence stops** instead of filling a word count. Triages the posting's stated hard requirements first, so it can tell you not to apply **before** you spend the hour. Works standalone; markedly better after `cv-evidence-base`, which holds the facts a CV compresses away | — |
| [cv-evidence-base](./cv-evidence-base) | Interrogate a CV to recover the evidence that never made it onto the page, and grade which roles you are genuinely credible for — including the ones you are not. Runs *before* `cv-and-human`, when there is no target role yet | — |
| [interview-panel](./interview-panel) | Rehearse a panel interview by roleplay. Two to four interviewers from six seats (Head of Cloud, Head of HR, Head of Engineering, Lead Engineer, a Principal peer running system-design scenarios, a Leadership-Principles bar raiser) ask one question at a time from 122 sourced questions and follow up on what you actually said. A fresh reviewer then debriefs the transcript against your evidence base, explaining what each seat was listening for rather than marking answers wrong | — |
| [python-drill](./python-drill) | A Python refresher and interview drill coach: predict-the-output quick-fires, coding tasks run against tests written before the problem is shown, and code-reading rounds (*would it run, what does it print, what would you change*) on scripts generated fresh each time, with spaced repetition on the topics you miss. Every answer is checked by **running the code**, and every miss is explained by tracing the deciding line with real values | — |
| [job-feeds](./job-feeds) | Aggregate nine sanctioned public job feeds from eight publishers (JSON APIs + RSS) into one deduplicated SQLite store, match them against your career lanes, and render a filterable self-contained HTML report — no scraping, no auth, no LinkedIn | [Arbeitnow](https://www.arbeitnow.com) / [Jobicy](https://jobicy.com) / [Remotive](https://remotive.com) / [Remote OK](https://remoteok.com) / [Working Nomads](https://www.workingnomads.com) / [4 Day Week](https://4dayweek.io) / [We Work Remotely](https://weworkremotely.com) / [Python.org Jobs](https://www.python.org/jobs/) |

### Publishing and documents

Getting finished material out of a file and into the place people read it.

| Skill | What it does | Wraps |
|---|---|---|
| [ghost-publish](./ghost-publish) | Publish, update, schedule and verify Ghost posts from a markdown file — strips front matter Ghost would render as prose, and diffs what Ghost holds against the source in *both* directions | [ghst](https://github.com/TryGhost/ghst) (TryGhost, MIT) |
| [markdown-converter](./markdown-converter) | Convert PDF/Office/HTML/media files to Markdown | [markitdown](https://github.com/microsoft/markitdown) (MS, MIT) |
| [report-builder](./report-builder) | Build self-contained single-page HTML reports/dashboards from data | [Jinja2](https://jinja.palletsprojects.com) / [Bootstrap 5](https://getbootstrap.com) / [Chart.js](https://www.chartjs.org) / [Plotly](https://plotly.com/javascript/) |

### Images and diagrams

Making a picture, and making it the right size and format for where it goes.

| Skill | What it does | Wraps |
|---|---|---|
| [nano-banana-pro-json](./nano-banana-pro-json) | Generate/edit images with Google's Nano Banana models (Nano Banana 3 by default, Pro on request) with structured JSON control + photographic style presets, plus recipes for logos (with a free raster→SVG trace), product/e-commerce shots, and infographics — each with honest boundaries | Google Gemini image API |
| [excalidraw-diagram](./excalidraw-diagram) | Generate Excalidraw diagrams that argue visually, with a render→view→fix loop (engine fetched once from a pinned, sha256-verified release, then offline) and optional cloud-icon (AWS/Azure/GCP) ingestion | [Excalidraw](https://github.com/excalidraw/excalidraw) (MIT; engine fetched at first render, fonts vendored); design forked from [coleam00](https://github.com/coleam00/excalidraw-diagram-skill); icon approach from [awesome-copilot](https://github.com/github/awesome-copilot) (MIT) |
| [iac-diagram](./iac-diagram) | Draw an editable draw.io architecture diagram of a Terraform/OpenTofu/Terragrunt codebase from the code: landing-zone bands, official cloud icons, real output-to-input links, unread parts faded. Azure, AWS and GCP | [tgreach](https://github.com/kevin-burns/tgreach) `graph --json`; [draw.io](https://www.drawio.com) CLI for routing and export |
| [convert-to-webp](./convert-to-webp) | Convert images to WebP for web projects | [libwebp](https://developers.google.com/speed/webp) `cwebp` / macOS `sips` |
| [social-image-prep](./social-image-prep) | Resize and format images for social platforms | `sips` / [ImageMagick](https://imagemagick.org) / [Pillow](https://python-pillow.org) |

### Cloud and infrastructure

Reference-grade answers about tools whose docs are large and change often, and a capacity
check for Postgres connections.

| Skill | What it does | Wraps |
|---|---|---|
| [terragrunt-skill](./terragrunt-skill) | Generate, validate, review, and debug Terragrunt 1.x configs (units, stacks, `autoinclude`, CAS, dependencies, AWS/Azure/GCP backends) — gates each feature by the Terragrunt version it landed in (through v1.2.0) and checks your installed build with `scripts/preflight.py`, incl. Azure backend gotchas and running only changed units at scale | nothing for the review itself; the bundled `scripts/validate.sh` drives `terragrunt` 1.x, plus `tflint` and `trivy` when present |
| [terraform-registry](./terraform-registry) | Provider-agnostic CLI to search/inspect the Terraform Registry via its JSON API (no scraping) | [Terraform Registry](https://registry.terraform.io) API |
| [tofu-registry](./tofu-registry) | Search the OpenTofu Registry and read module inputs/outputs or a resource's documented arguments (best-effort block placement, measured), or its exact schema with `--schema` | [OpenTofu Registry](https://registry.opentofu.org) docs API |
| [iac-diagram](./iac-diagram) | Draw the architecture of an existing Terraform/OpenTofu/Terragrunt codebase as an editable draw.io diagram, read from the code: Azure, AWS and GCP landing-zone bands grounded in each vendor's guidance. Also listed under Images and diagrams | [tgreach](https://github.com/kevin-burns/tgreach) `graph --json`; [draw.io](https://www.drawio.com) CLI |
| [azadvertizer](./azadvertizer) | Offline lookups over Azure Policy / Initiative / RBAC-Role metadata + cross-references, Entra roles, API permissions and resource-type API versions | [AzAdvertizer](https://www.azadvertizer.net) skill data file + index (JSON) |
| [pg-capacity](./pg-capacity) | Check whether Postgres has enough connections with Little's Law (L = λ × W), for queries and for the connections themselves. Works from config alone, from pool or pooler metrics, or from a read-only login. Every figure is labelled config, observed, derived or assumed | `pg_stat_database` and `pg_stat_activity` (PostgreSQL 14+), [psycopg](https://www.psycopg.org/) |

### Engineering workflow

Day-to-day development: reviewing, tracking, and looking things up.

| Skill | What it does | Wraps |
|---|---|---|
| [dev-fleet](./dev-fleet) | Orchestration playbook driving the agent fleet through build → verify → review → commit | — |
| [ux-audit](./ux-audit) | Heuristic usability + accessibility audit of rendered web pages (Nielsen + WCAG 2.2) | a browser driver — [agent-browser](https://github.com/kevin-burns/agent-browser) or `playwright-cli`; without one it degrades to a flagged static-HTML audit |
| [c7search](./c7search) | Fetch up-to-date library docs via the `c7search` CLI | [Context7](https://context7.com) API |
| [docs-lookup](./docs-lookup) | Check a Claude, Claude Code or Agent SDK fact against today's docs: ranked sections, whole-section grep, dated citations, loud 404s | the `llms.txt` indexes and `.md` pages of platform.claude.com and code.claude.com |
| [use-linearis](./use-linearis) | Drive Linear.app from the CLI — issues, milestones, blocked-by relations, release filtering — plus the Linear↔Ogham dogfooding loop | [linearis](https://github.com/linearis-oss/linearis) CLI |

### Knowledge and capture

Turning something you heard or found into something you can search later.

| Skill | What it does | Wraps |
|---|---|---|
| [source-snapshot](./source-snapshot) | Fetch external data once into pinned, provenance-stamped artifacts; resilient extractor fallback | [markitdown](https://github.com/microsoft/markitdown) / Defuddle / Readability |
| [trilium-capture](./trilium-capture) | File findings, clipped material and long-form documents into a self-hosted Trilium Notes instance — per project, one **closed** label vocabulary, documents revised in place so Trilium's own revision history replaces keeping `.bak` copies. Searches before writing; decides what does *not* belong there; never retrieves, and never touches a note it didn't write | [Trilium Notes](https://github.com/TriliumNext/Trilium) — its **built-in** MCP server |
| [transcribe-summarize](./transcribe-summarize) | Transcribe audio on-device (macOS/Windows/Linux), filter the segments Whisper invents over silence, and write it up as factual meeting notes + PDF; ffmpeg normalise/silence-trim beats model choice, and timestamps map back to the original recording. Groq/OpenAI/ElevenLabs are opt-in and disclosed before anything is sent | [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) / [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [ffmpeg](https://ffmpeg.org) |

### Planning and decisions

Structuring a decision that has more moving parts than fit in your head.

Four of these chain from a conversation to a build order, and each works alone:

1. **[frontier-rounds](./frontier-rounds)** talks the design through until nothing is left open.
2. **[spec-ready](./spec-ready)** checks that the plan really is settled *in your own words*, then
   writes the PRD and the spec.
3. **[spec-to-tickets](./spec-to-tickets)** turns the spec into vertical slices with MoSCoW
   priorities in one-week timeboxes. Every Must traces back to what you said the product is for,
   and every timebox keeps something to drop. That is DSDM's MoSCoW and timeboxing applied to
   agent-built software, where producing everything is easy and deciding what not to build now is
   the hard part.
4. **[adr-author](./adr-author)** records any decision worth keeping on its own.

Each slice is then planned just in time, when work on it starts. Throughout the chain, a script
checks what you said against what was written; the agent's word for it is never taken. On
2026-11-11, each skill was compared with the same model running without it. spec-ready passed
34/36 expectations against 20/36 without it, and spec-to-tickets 16/18 against 8/18, both graded by
fresh reviewers. Details are in each skill's `evals/README.md`.

| Skill | What it does | Wraps |
|---|---|---|
| [adr-author](./adr-author) | Write or amend an architecture decision record in the repo's own format that names exactly what it decides — the modules, functions or paths, and what must never happen — then **self-check it with no model**: hedged decisions, names missing from the code, figures nobody gave, broken supersede links. Uses only names you confirm, and supersedes a record when the code turned out to be right | — |
| [frontier-rounds](./frontier-rounds) | Interview you in breadth-first rounds until a design is settled — the whole frontier per round with a recommended answer on every question, rather than one question at a time. Produces decisions, not deliverables | — |
| [spec-ready](./spec-ready) | Check that a plan is **ready to spec** from your own words, not the agent's summary: a script reads your turns from the session transcript and an independent verifier must confirm each required item (goal, who it is for, non-goals, anti-goal, success check, verification, boundaries), quoting your words. What is missing comes back as one round of questions; then it writes the PRD (why) and the spec (how), every line citing your turn | — |
| [spec-to-tickets](./spec-to-tickets) | Turn a spec into a breakdown worth building from: rewrite any breakdown (or make a minimal one) into `tickets.md`, propose **MoSCoW** priorities from the PRD for you to confirm, then **check it with no model**: every slice vertical, a walking skeleton first, every Must traced to the PRD, a Could held back in every timebox (DSDM's 60% guidance), and no figure or name in an acceptance criterion that the PRD never gave unless it is marked `Proposed:`. Tickets go to beads, GitHub or Linear only when you ask | — |
| [travel-planning](./travel-planning) | Turn a trip into a paced day-by-day itinerary + a reconciled budget (Markdown); grounds cost estimates in typical/seasonal prices (labeled, sourced) — no booking, no live fares | — |
| [business-plan](./business-plan) | Build a realistic business plan (full plan + one-pager + investor summary) where every number is researched-and-cited, user-supplied, or computed from your assumptions — never invented; ends with an honest go/no-go/reshape verdict | — |

### Using these skills

Every skill directory has its own **`README.md`** — a plain-English guide to **what it does, how to use it well, and, just as importantly, what it does _not_ do.** Read that first; a skill's boundaries matter as much as its capabilities, and knowing what a skill deliberately refuses (invent a price, book a trip, predict a fare) is what keeps its output trustworthy.

Take the whole set or one directory (see [Install](#install)). This "what it does / what it doesn't do" README is the standard shape for every skill here — new skills ship one too (see [`CONTRIBUTING.md`](./CONTRIBUTING.md)).

### On Haiku, or with many skills installed

Claude picks a skill by reading its description in a listing that Claude Code caps at 1% of the
model's context window. When the listing is over that cap, every skill keeps its name but the
least-used ones lose their description, and Claude rarely chooses a skill it can only see by
name.

Haiku's smaller context window makes this bite. Measured with `claude plugin eval` on
2026-10-02, with only this plugin installed: Haiku showed descriptions for 16 of 41 listed
skills and fired the right skill in 2 of 8 routing cases, while Sonnet saw every description
and fired the right one in all 9. The descriptions here are already short; at Haiku's budget
they would have to be cut to a sentence each.

If you run Haiku, or have many other skills installed, raise the budget in your Claude Code
`settings.json` (default `0.01`):

```json
{
  "skillListingBudgetFraction": 0.02
}
```

`/doctor` shows how much context the listing uses and which skills contribute most. You can
also invoke any skill by name (`/clear-and-human`, or `/claude-skills:clear-and-human` when installed as the plugin), which works whatever the budget.
See [Skill descriptions are cut short](https://code.claude.com/docs/en/skills#skill-descriptions-are-cut-short).

## Agents

Subagents for software-development work, coordinated by the `dev-fleet` skill. Each is a `*.md` with frontmatter (`name`, `description`, `tools`, `model`) and a system-prompt body. Architecture and rationale: [`docs/agent-fleet-architecture.md`](./docs/agent-fleet-architecture.md).

| Agent | Role | Model |
|---|---|---|
| [azure-architect](./agents/azure-architect.md) | Enterprise-scale Azure / Cloud Adoption Framework design — governance, subscriptions, networking, IaC review | opus |
| [fact-verifier](./agents/fact-verifier.md) | Verify claims/code against authoritative sources — cite, refute, or return the lookup; never assert from memory | sonnet |
| [code-builder](./agents/code-builder.md) | Implement scoped changes TDD-style in an isolated worktree; commit on a branch, never push/merge/apply | sonnet |
| [coherence-checker](./agents/coherence-checker.md) | Structural fit of the implementation vs the plan/spec/verified facts — spec/plan traceability, inverse-pair round-trip (no normalization tricks), cross-impl parity, contract-docstring fidelity; read-only, gated on change complexity | sonnet |
| [code-reviewer](./agents/code-reviewer.md) | Advisory review for correctness, edge cases, contracts, security, tests — findings ranked by confidence (uncertain ones surfaced, not suppressed), not a gate | sonnet |
| [docs-reviewer](./agents/docs-reviewer.md) | Review docs (READMEs, ADRs, runbooks) for completeness, clarity, correctness, and audience fit | sonnet |
| [ux-auditor](./agents/ux-auditor.md) | Audit a rendered web page for usability/accessibility; renders via agent-browser/playwright-cli, fans out one per page (reads `ux-audit`) | sonnet |
| [commit-pr](./agents/commit-pr.md) | Write commit and PR/MR messages (reads `commit-style`) | haiku |
| [commit-style](./agents/commit-style.md) | Commit/PR style playbook used by `commit-pr` | — |

Several agents ship a deterministic behavioral eval under `agents/<name>/evals/` (run with `uv run python grade.py`).

`fact-verifier` and `cv-and-human`'s red-team Truth lens share one [portable verifier contract](./docs/verifier-contract.md) — never-assert-from-memory, cite/refute/return-the-lookup, read-only — with a per-domain *source profile*. Write a profile to get a verifier for a new domain without re-deriving the discipline.

## Requirements

- **adr-author** — **nothing to install** beyond the agent and git. `scripts/check_record.py` is standard library only (Python 3.12+), so `uv run` or `python3` both work; it uses no model and no network. Works without any ADR checker; one can enforce its records later if a team wants that.
- **azadvertizer** — `uv` (stdlib-only script via `uv run`); network only for the one-time `fetch`. Caches to `$XDG_CACHE_HOME/azadvertizer`; all queries run offline. Data © Julian Hayward / [AzAdvertizer](https://www.azadvertizer.net) — cache, don't hammer; not republished here.
- **business-plan** — `uv` for the stdlib financials helper (`scripts/financials.py`, no runtime deps, run via `uv run`). Uses web search, if available, to research and cite market/competitor facts; where research fails it falls back to labeled placeholders rather than inventing. Optional: `report-builder` for an HTML version. It never invents a market size, competitor price, or revenue figure — see its [README](./business-plan/README.md).
- **c7search** — the `c7search` binary (`go install github.com/kevin-burns/c7search@latest`). A `CONTEXT7_API_KEY` is optional.
- **clear-and-human** — **nothing** for the writing itself; the skill is prose all the way down. Two optional scripts add measurement: `scripts/register_report.py` reports where a draft sits on the person and stiffness axes (each feature printed with the paper behind it, no score and no verdict), and `scripts/fidelity_check.py` diffs a draft against its rewrite and flags any number, quote, URL or code span that appeared, vanished or changed — a number present only in the rewrite is the shape of a fabricated statistic — plus the ranking, scope, comparison and requirement words the rewrite dropped, which is how an edit deletes a claim while looking like it deleted only style. A third, `scripts/ste_check.py`, backs the opt-in STE mode: structural Simplified Technical English checks (semicolons, sentence length, phrasal verbs), no hedge flags and no ASD dictionary. All three are standard library only: `uv run` or `python3`.
- **convert-to-webp** — `cwebp` (`brew install webp`) or macOS `sips`. No install needed on macOS.
- **cv-and-human** — no tooling for the core CV workflow (review, tailoring, de-slop). The optional red-team's measured ATS lens uses `scripts/ats_adversarial_loop.py` — `uv`/Python 3 (its `selftest` runs without a model backend). The LinkedIn profile mode uses `scripts/li_profile_check.py` and needs `uv`/Python 3.
- **cv-cover-letter** — none to install. You supply the posting (any source, not just LinkedIn), the CV you are sending, and optionally `evidence-base.md` from `cv-evidence-base`. Uses `clear-and-human` for register where available, and web search to read a posting from a URL — otherwise paste the text. It never invents a metric and never diagnoses the employer; see its [README](./cv-cover-letter/README.md).
- **cv-evidence-base** — **nothing to install.** `pyproject.toml` declares `dependencies = []`; the only dev dependency is `pytest`, for this repo's own tests. You supply the CV and the material it was compressed from. Pairs with `cv-and-human` and `cv-cover-letter`, which read the evidence base it produces.
- **docs-lookup** — **nothing to install**: Python 3.11+ standard library (`uv run` or `python3`) and network access to `platform.claude.com` and `code.claude.com`. Dated copies go to `~/.cache/docs-lookup` unless `--cache-dir` or `DOCS_LOOKUP_CACHE` says otherwise.
- **dev-fleet** — no tooling; it's an orchestration playbook for the agents above.
- **iac-diagram** — [tgreach](https://github.com/kevin-burns/tgreach) v0.2.0+ (`brew install kevin-burns/tap/tgreach`) to read the code; the skill itself is Python 3.10+ standard library (`uv run` or `python3`). The [draw.io desktop app](https://www.drawio.com) only for edge routing and PNG/SVG/PDF export; the `.drawio` file needs nothing. No state, plan or cloud credentials.
- **excalidraw-diagram** — `uv` plus a one-time `uv run playwright install chromium`. Fonts are vendored under `references/vendor/`; the Excalidraw render engine is fetched once on first render from a pinned, sha256-verified GitHub Release (see `references/vendor/bundle.lock.json`), then cached and served locally — so the first render needs network, subsequent renders are offline. No Node needed at render time; Node + npm are needed only to re-vendor and republish a newer Excalidraw version via `references/scripts/vendor.sh`. Optional cloud/architecture icons (AWS/Azure/GCP/K8s) use user-supplied `.excalidrawlib` files ingested by stdlib scripts — no extra tooling; sets aren't bundled (own licenses).
- **frontier-rounds** — **nothing.** Prose all the way down. Two optional integrations, both degrading cleanly if absent: it reads the `nano` files from `software-design-rules` when a question turns on a design decision, and it can dispatch a sub-agent for read-only environment lookups.
- **ghost-publish** — the `ghst` CLI installed separately and already authenticating (`npm i -g @tryghost/ghst`, then `GHOST_URL` and `GHOST_STAFF_ACCESS_TOKEN` in the environment). The skill's own scripts are **standard library only**, Python 3.12+, and never call Ghost — they read files and compare them. `ghst` is beta and the behaviour here was verified against **0.16.6**; `scripts/preflight.py` warns on version drift and names what to re-verify, with `--strict` for CI.
- **hook-and-human** — **nothing to install.** No scripts at all — the skill is prose. It leans on `clear-and-human` for register where that skill is present, and degrades to its own judgement where it is not.
- **interview-panel** — **nothing to install** for the roleplay itself. `scripts/check_bank.py` validates the question banks and is standard library only (`python3`); its `--verify` mode fetches each cited source to find the quoted evidence, so that one needs network. You supply the interview brief, which stays outside the skill.
- **job-feeds** — **nothing.** Standard library only, so `python3` works as a runner alongside `uv`. Verified running on Python 3.9 as recently as 2026-08-13, though CI now tests 3.12 and 3.13 only, so treat older interpreters as working-but-unwatched. No API keys, no accounts, no authentication — every source is a public feed. macOS, Linux, or WSL.
- **markdown-converter** — `uv` (uses `uvx markitdown`, no install needed).
- **nano-banana-pro-json** — `uv` and a `GEMINI_API_KEY` environment variable. No key is bundled.
- **python-drill** — **nothing to install**: Python 3.10+, standard library only. Progress lives in `~/.local/share/python-drill/` (override with `PYTHON_DRILL_HOME`), outside the skill. Optional `uv` for pandas coding tasks and the three SQLAlchemy practice scripts. Ships no book content; the curriculum cites chapters as further reading.
- **pg-capacity** — `uv` (PEP 723 script; `uv run` installs psycopg for `measure`), Python 3.12+. `fanout` and `little` need no driver and no database. `measure` needs PostgreSQL 14+ and a login with only `pg_read_all_stats`; it refuses admin logins. Works the same on self-hosted Postgres, RDS, Aurora, Azure, AlloyDB and Cloud SQL.
- **readability** — **nothing to install** beyond a Python you already have. `scripts/cohesion_report.py` is standard library only (`argparse`, `json`, `re`, `sys`, `pathlib`), so `uv run` or `python3` both work. The second half of the skill dispatches a fresh-context sub-agent to read the draft, which needs no package either. Runs after `clear-and-human`, not before.
- **report-builder** — `uv` (the bundled `scripts/render.py` declares its deps via PEP 723 inline metadata; run with `uv run`). Bootstrap/Chart.js/Plotly load from CDN, or vendor them for offline reports.
- **social-image-prep** — `sips` (macOS), ImageMagick, or `uv` (for the Pillow fallback). Uses whichever is present.
- **source-snapshot** — Python 3 (stdlib only). Uses whichever extractor is present: `markitdown` (via `uv`, the reliable fallback for docs/tables), and optionally Defuddle for prose articles (it strips page chrome). The producer auto-resolves the Defuddle runner — an installed `defuddle` binary, else `pnpm dlx` / `bunx` / `npx defuddle` (the `defuddle` package; `defuddle-cli` is deprecated/merged into it) — never pinning `@latest`, so caches are reused. Install once with `pnpm add -g defuddle` to avoid per-run fetches, or set `SNAPSHOT_DEFUDDLE_CMD` for a custom path. Degrades gracefully when one is missing.
- **spec-ready** — **nothing to install**: Python 3.12+ standard library (`uv run` or `python3`). With the `claude` CLI on `PATH` it verifies each item with a headless Haiku call (no tools, no saved session; about 0.15 US cents per call when measured on 2026-11-11); without it, the agent dispatches a subagent. A local Ollama model can be added as a second opinion through two environment variables, and an opt-in hook can block spec writes until the gate passes.
- **spec-to-tickets** — **nothing to install**: Python 3.12+ standard library (`uv run` or `python3`), no model, no network. Installed beside spec-ready (as in this collection), it checks your overrides against your own words in the session transcript; without it they are recorded as attested.
- **terraform-registry** — Python 3.11+ (stdlib only). `search`/`inspect-module` need only network access; `refresh-schema` also needs the `terraform` CLI, and `inspect-resource` reads the schema it cached.
- **tofu-registry** — **nothing to install**: Python 3.11+ standard library (`uv run` or `python3`) and network access to `api.opentofu.org`. The `tofu` CLI is optional: only `inspect-resource --schema` uses it, to read the provider's exact schema.
- **terragrunt-skill** — works as static review with no tooling; the bundled `scripts/validate.sh` uses `terragrunt` (1.x), plus optional `tflint` and `trivy` if present. `scripts/detect_custom_resources.py` runs on Python 3.
- **transcribe-summarize** — `ffmpeg` and `ffprobe` on PATH (`brew install ffmpeg`, `winget install Gyan.FFmpeg`, `sudo apt install ffmpeg`). Everything else is standard library. Each backend brings its own dependency and only when you pick it, so installing the skill does not drag in every engine: `'mlx-whisper>=0.4.2'` (Apple Silicon, the default there), `'faster-whisper>=1.2'` (the default everywhere else), `'parakeet-mlx'` (opt-in). The network backends — Groq, OpenAI and ElevenLabs Scribe — need **no package at all** (stdlib HTTPS) and read their key from `GROQ_API_KEY` / `OPENAI_API_KEY` / `ELEVENLABS_API_KEY`, never from a flag. They are never selected automatically and state the provider, size, duration and cost before sending. Optional: a Chrome, Chromium or Edge binary for the notes PDF — without one you get the HTML and a plain message, not a failure.
- **travel-planning** — none to plan (pure instructions). Uses web search, if available, to ground cost estimates in typical/seasonal prices; degrades to a labeled estimate if a lookup fails. Optional: `report-builder` for an HTML version. It never books or reads live fares — see its [README](./travel-planning/README.md).
- **trilium-capture** — a reachable Trilium instance (**v0.93.0+**) with its built-in MCP server at `/mcp`, authenticated with an ETAPI token as `Authorization: Bearer <token>`. Nothing to install: the server ships inside Trilium and shares its tool definitions with Trilium's own LLM chat — do **not** add a third-party Trilium MCP server. No scripts, no Python: the skill is conventions over tools Trilium already exposes. Optional: a short-memory store (e.g. Ogham) for the recall half of the split — without one, everything goes to Trilium.
- **use-linearis** — the `linearis` CLI (`npm i -g linearis`, Node; ships `linear` and `linearis` binaries) and a Linear API token via `linear auth login`. The Ogham dogfooding loop additionally uses the [`ogham`](https://github.com/ogham-mcp/ogham-cli) CLI (a local Go binary; hybrid search via `ogham search`).
- **ux-audit / ux-auditor** — a browser driver to render pages: prefers `agent-browser`, falls back to `playwright-cli`; uses whichever is installed. Degrades to a static-HTML audit (clearly flagged) if neither is present.

## Contributing

Authoring or editing a skill? See [`CONTRIBUTING.md`](./CONTRIBUTING.md) — in particular the
**absolute-path + uv convention** for invoking a skill's bundled scripts, so they work from any
working directory rather than only this repo's root.
