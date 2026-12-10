---
name: nano-banana-pro-json
description: >-
  Generate and edit raster images with Google's Nano Banana models (Nano Banana 3 by default, Nano Banana Pro on request): create an image, or change an existing one ("change the background", "replace X with Y"). Covers logos and brand marks, product and marketing shots, hero images, ad creative, packaging mockups and illustrated infographics, with style presets, aspect ratios and WebP output. The default skill for generating or editing an image.
license: MIT
---

# Nano Banana Pro JSON - Advanced Image Generation

Generate and edit images using Google's Nano Banana models (Gemini image API) with structured JSON control, style presets, and photorealistic enhancement. Everyday work runs on Nano Banana 3; switch to Nano Banana Pro with `--model pro` when the job needs it.

## Usage

Run the script using absolute path (do NOT cd to skill directory first):

```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py --prompt "description" --filename "output.png" [options]
```

**Important:** Always run from the user's current working directory so images save where the user is working.

**Do not read an image file before editing it.** Pass its path to `--input-image` and let the script send it. Reading it first spends the whole file through the context window and changes nothing about the result.

**If `uv` isn't found** (`uv: command not found` — non-interactive shells often drop `~/.local/bin` or the Homebrew bin from PATH), resolve it and call it explicitly rather than giving up. This script needs uv (third-party deps: `google-genai`, `pillow`), so plain `python3` is not a fallback here:

```bash
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
"$UV" run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py --prompt "..." --filename "..."
```

## Choosing the model

`--model` (`-m`) picks the model. **Use `pro` for infographics, diagrams and photorealistic images, and whenever the user asks for Pro. Use the default, `nb3`, for everything else.** Always pass `--aspect-ratio`: with none, `nb3` picks its own shape (it returned a portrait image for a prompt that `flash` rendered at 16:9). Pro costs about four times as much per 1K image.

| `--model` | Model ID | Use for | Price per image (paid tier) |
|---|---|---|---|
| `nb3` (default) | `gemini-nano-banana-3` | Everyday generation and editing: concepts, illustrations, quick edits, blog heroes, drafts of an infographic before the Pro final | $0.0336 at 1K, $0.0504 at 2K, $0.113 at 4K |
| `flash` | `gemini-nano-banana-2.1` | The default until 2026-12-09. Use it when the user asks for 2.1, or to compare | Same as `nb3` |
| `pro` | `gemini-3-pro-image` | Infographics and diagrams; photorealistic images; the user says "Pro" or "best quality"; final brand or logo assets; complex multi-step edits; many reference images | $0.134 at 1K or 2K, $0.24 at 4K |
| `lite` | `gemini-3.1-flash-lite-image` | Cheap, fast drafts and bulk variations. **1K only**; weak at multi-reference and multi-turn editing | $30 per 1M output image tokens (Google gives no per-image figure) |

Nano Banana 3 also offers transparent backgrounds, layer separation, hex-code recolouring and SVG output, and up to 8K. This script does not request any of those yet. It sends a prompt and gets one raster image back, at 1K, 2K or 4K. Do not tell the user that the script gives a transparent PNG or an SVG.

What a side-by-side test showed (one infographic and one photo per model, 1K, 2026-12-05):

- All three rendered every requested infographic label correctly. Pro gave the strongest layout but **added labels nobody asked for** ("Current state", "Desired state"). Read every word of a Pro infographic before using it.
- For the photo, Pro looked the most natural and Flash was close. Lite got the scene's geometry wrong: the cafe interior sat on the street side of the window, and a customer appeared both as a reflection and behind the glass. It also printed a **real newspaper's masthead** with gibberish body text, which breaks the no-brand-impersonation rule above. Do not use `lite` for final images that might contain signs, packaging or print.

A second test on 2026-12-09 compared `nb3` with `flash` (one infographic and one photo each, 1K). Both rendered every infographic label correctly; `flash` added a small icon nobody asked for. Both photos were realistic with the scene the right way round and no real masthead; `nb3` had the more convincing window reflections. Two images per model is a thin sample: `nb3` was at least as good, not clearly better. It became the default because it costs the same.

Prices are from Google's [Gemini API pricing page](https://ai.google.dev/gemini-api/docs/pricing), checked 2026-12-05 (Nano Banana 3 on 2026-12-09); check there before quoting a cost. A full model ID beginning `gemini-` also works, so a new model needs no code change. Set `NANO_BANANA_MODEL=pro` to change the default for a session; `--model` still wins. The script prints the model it used: report it with the result.

## Simple Mode

Works identically to the original nano-banana-pro skill:

```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py --prompt "A serene Japanese garden" --filename "2025-11-23-14-23-05-japanese-garden.png"
```

## Style Presets

Use `--style-preset NAME` to apply a curated camera/lighting/composition profile:

| Preset | Camera | Lighting | Look |
|--------|--------|----------|------|
| `photorealistic-studio` | Sony A7III, 85mm f/1.4 | Studio three-point, 5500K | Professional headshot, clean |
| `nostalgic-film` | Film 35mm f/2.8 | Direct flash, warm 3800K | 1990s aesthetic, grain |
| `cinematic` | Kodak Portra 400, 50mm f/1.8 | Golden hour side light, 3200K | Film grain, bokeh, emotional |
| `high-fashion` | DSLR 85mm f/2.0 | Dramatic flash, cool 5000K | Editorial, bold styling |
| `anime-hyperrealistic` | Portrait lens 85mm f/1.4 | Spotlight, cool 6500K | Anime-inspired, high contrast |

Example:
```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "portrait of a woman in a garden" \
  --filename "2025-11-23-14-23-05-studio-portrait.png" \
  --style-preset photorealistic-studio
```

## Logos & brand identity

Logos are a distinct mode — flat, iconic, scalable, the opposite of the photographic presets above.
When the user wants a **logo, brand mark, wordmark, or brand identity**, follow the brand-brief
recipe in [`references/logo-brand-identity.md`](references/logo-brand-identity.md): take a short
brief (name, industry, personality, colors, logo type, icon concept), construct a logo-appropriate
prompt (flat vector, minimal, strong silhouette, limited palette — explicitly *away from*
photorealism/3D/gradients), generate a batch of varied concepts at `--aspect-ratio 1:1 --resolution 2K`
(no photographic `--style-preset`, no `--photorealistic`), run the proof checklist (monochrome,
favicon-size, spelling, originality), iterate via `--input-image` one change at a time, then
**vectorize the winner to SVG for free** (vtracer/potrace — the step every paid logo tool charges for).

**Boundary:** the generator makes a **raster** concept (the recipe's Step 5 traces it to production
SVG locally). It does **not** do trademark clearance or confirm font licensing, and text can slip —
verify a wordmark's spelling.

## Product & marketing images

For **product shots, e-commerce catalog images, lifestyle scenes, and ad creative**, follow
[`references/product-marketing.md`](references/product-marketing.md). It's photographic (the presets
help), and adds the product-specific discipline: e-commerce specs (pure `#FFFFFF` bg, product fills
70-90%, per-platform aspect ratios), **identity-lock** when you pass a real product via
`--input-image` ("preserve exact appearance; do not reinterpret"), consistent shot **sets**
(lock lighting/angle, vary one element), and on-image text.

**Boundary:** for a **real** product it can subtly alter details — verify the render against reality,
and never render fabricated prices/claims/label text or brand-impersonation imagery.

## Infographics & explanatory diagrams

For **infographics, explainers, and process/comparison diagrams**, follow
[`references/infographics-diagrams.md`](references/infographics-diagrams.md): pick a layout matching
the content's shape (timeline / pyramid / hub-and-spoke / comparison / funnel / cross-section) and a
named style (corporate-flat, isometric, blueprint…), supply **every label and number verbatim in
quotes**, and proofread the output.

**Boundary:** it renders the *look* of an infographic, not trustworthy data — it garbles text and
**invents numbers**. Supply the facts and verify them; for real data viz use the `report-builder`
skill, not this.

## JSON Configuration

Use `--json-config` with a file path or inline JSON string:

```bash
# Inline JSON
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "mountain landscape" \
  --filename "output.png" \
  --json-config '{"style_parameters":{"camera":{"focal_length":"24mm","aperture":"f/8"}}}'

# File path
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "mountain landscape" \
  --filename "output.png" \
  --json-config config.json
```

### Full JSON Schema

```json
{
  "prompt": "optional - CLI --prompt always takes precedence",
  "consistency_id": "character name for consistency across generations",
  "style_parameters": {
    "camera": {
      "type": "DSLR",
      "model": "Sony A7III",
      "focal_length": "85mm",
      "aperture": "f/1.4",
      "shutter_speed": "1/200s",
      "iso": "100"
    },
    "lighting": {
      "type": "Studio",
      "setup": "Three-point lighting",
      "direction": "Front-angled key light",
      "color_temperature": "5500K"
    },
    "composition": {
      "framing": "Medium close-up",
      "perspective": "Eye-level",
      "depth_of_field": "Shallow"
    }
  },
  "output_settings": {
    "aspect_ratio": "16:9",
    "format": "png"
  }
}
```

All fields are optional. Only include what you want to control.

## Aspect Ratio

Use `--aspect-ratio` to set the output shape. The ratio goes to the API, which sets the real pixel size, and a short phrase is added to the prompt to guide composition.

Choices: `1:1`, `4:3`, `3:4`, `16:9`, `9:16`, `3:2`, `2:3`, `4:5`, `5:4`, `21:9`, and the banner and strip ratios `1:4`, `4:1`, `1:8`, `8:1`.

`pro` does not support `1:4`, `4:1`, `1:8` or `8:1`; the script refuses them before any API call, so switch to `flash` for a banner or strip. With no ratio, an edit keeps the input image's shape and a new image comes back in whatever shape the model picks: `lite` returned 1408×768, which is none of the ratios above (2026-12-10).

A numeric ratio written in the prompt text also works, although the script does not parse it. On 2026-12-10, `lite` (1:1, 16:9, 9:16, 4:5, 21:9) and `nb3` (16:9, 9:16, 21:9) returned the same pixel size from "…, 16:9 aspect ratio" in the prompt as from the flag, one run each at 1K. A ratio in words does not: "very tall vertical banner" came back 9:16, not 1:4. Still pass `--aspect-ratio`: it is the only route that sends the ratio to the API itself.

```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "cityscape at dusk" \
  --filename "output.png" \
  --aspect-ratio 16:9
```

Can also be set via JSON `output_settings.aspect_ratio`. CLI flag takes precedence.

## Photorealistic Enhancement

Use `--photorealistic` to auto-inject quality markers (8k, ultra-sharp, hyperrealistic, visible pores, natural skin texture, etc.):

```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "portrait of an elderly fisherman" \
  --filename "output.png" \
  --photorealistic
```

## Combining Options

All options can be combined. Precedence rules:

1. **Prompt:** CLI `--prompt` always wins over JSON `prompt` field
2. **Aspect ratio:** CLI `--aspect-ratio` wins over JSON `output_settings.aspect_ratio`
3. **Style:** Preset provides base defaults, JSON config overrides specific fields via deep merge
4. **Photorealistic:** Additive -- markers are appended regardless of other settings

Example combining everything:
```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "portrait of a woman on a rooftop at sunset" \
  --filename "2025-11-23-14-23-05-rooftop-portrait.png" \
  --style-preset cinematic \
  --json-config '{"style_parameters":{"camera":{"focal_length":"35mm"}},"consistency_id":"Elena"}' \
  --photorealistic \
  --aspect-ratio 16:9 \
  --resolution 4K
```

## Resolution

The `nb3`, `flash` and `pro` models support three resolutions (uppercase K required). `lite` supports 1K only: the script refuses 2K or 4K with `lite`, and caps an edit's auto-detected resolution at 1K.

- **1K** - ~1024px resolution (1376x768 at 16:9). Only on request
- **2K** (default) - ~2048px resolution (2752x1536 at 16:9). Blog heroes need this: Ghost serves up to 2000px wide
- **4K** - ~4096px resolution. Only on request; Ghost discards anything above 2000px wide

With no `--resolution`, a new image is 2K, an edit matches the input image's size, and `lite` is 1K.

Map user requests:
- No mention of resolution -> leave `--resolution` out (2K)
- "low resolution", "draft", "thumbnail", "1080", "1080p", "1K" -> `1K`
- "2K", "2048", "normal", "medium resolution" -> `2K`
- "high resolution", "high-res", "hi-res", "4K", "ultra", "print" -> `4K`

## API Key

Checked in order:
1. `--api-key` argument
2. `GEMINI_API_KEY` environment variable

## Filename Generation

Generate filenames with the pattern: `yyyy-mm-dd-hh-mm-ss-name.ext`

- Timestamp: Current date/time in `yyyy-mm-dd-hh-mm-ss` (24-hour format)
- Name: Descriptive lowercase text with hyphens
- Extension: `.png` (default), `.jpg`, or `.webp` based on JSON config `output_settings.format`

Examples:
- `2025-11-23-14-23-05-japanese-garden.png`
- `2025-11-23-15-30-12-sunset-mountains.jpg`

## Image Editing

When modifying an existing image:
1. Use `--input-image` with the path to the source image
2. `--prompt` contains editing instructions
3. All style/preset/photorealistic options work with editing too

```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "make it look like a cinematic film still" \
  --filename "2025-11-23-14-25-30-cinematic-edit.png" \
  --input-image "original-photo.jpg" \
  --style-preset cinematic
```

## Output Formats

Set via JSON config `output_settings.format`, filename extension, or `--webp` flag:

- **png** (default) - Lossless
- **jpg/jpeg** - JPEG (lossy, configurable quality)
- **webp** - WebP (lossy, configurable quality) - converted from Gemini's native PNG/JPEG output via PIL

**WebP notes:** The Gemini API does not natively export WebP. The script receives the image as PNG/JPEG from the API and converts it to WebP using PIL. This adds a negligible conversion step but produces smaller files with good quality.

### WebP convenience flag

Use `--webp` to force WebP output regardless of filename extension:

```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "sunset over ocean" \
  --filename "2025-11-23-14-23-05-sunset.png" \
  --webp
```

This saves as `2025-11-23-14-23-05-sunset.webp` (extension auto-corrected).

### Quality control

Use `--quality` (1-100, default 80) to control JPEG/WebP compression:

```bash
# High quality WebP
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "detailed macro photo" \
  --filename "output.webp" \
  --quality 95

# Smaller file size
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "web thumbnail" \
  --filename "output.webp" \
  --quality 60
```

Quality has no effect on PNG output (always lossless).

### Format precedence

1. `--webp` flag (highest)
2. JSON config `output_settings.format`
3. Filename extension
4. Default: PNG

## Examples

**Simple generation:**
```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "A cat wearing a tiny hat" \
  --filename "2025-11-23-14-23-05-cat-hat.png"
```

**Studio portrait with preset:**
```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "professional headshot of a young CEO" \
  --filename "2025-11-23-14-23-05-ceo-headshot.png" \
  --style-preset photorealistic-studio \
  --photorealistic \
  --resolution 4K
```

**Cinematic landscape with custom JSON:**
```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "misty mountain valley at dawn" \
  --filename "2025-11-23-14-23-05-mountain-dawn.png" \
  --json-config '{"style_parameters":{"camera":{"focal_length":"24mm","aperture":"f/11"},"lighting":{"setup":"Soft diffused dawn light","color_temperature":"4000K warm"}}}' \
  --aspect-ratio 16:9 \
  --resolution 4K
```

**Nostalgic film edit:**
```bash
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "add warm film grain and a slight vignette" \
  --filename "2025-11-23-14-23-05-nostalgic-edit.png" \
  --input-image "modern-photo.jpg" \
  --style-preset nostalgic-film
```

## Provenance

This skill calls **Google's Gemini image API** ("Nano Banana Pro" / Gemini 3 Pro Image) via the official `google-genai` SDK, and converts output formats with Pillow (PIL). It requires your own `GEMINI_API_KEY` — no key is bundled or stored in the skill. Not affiliated with or endorsed by Google; Google's API terms, pricing, and content policies apply.
