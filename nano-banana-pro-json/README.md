# Nano Banana Pro JSON

> Part of [claude-skills](../README.md).

Advanced image generation skill for Claude Code using Google's Nano Banana models (Gemini image API). It defaults to Nano Banana 3 for everyday work; `--model pro` switches to Nano Banana Pro. Extends the original `nano-banana-pro` skill with structured JSON configuration, style presets, a logo/brand-identity recipe, photorealistic enhancement, and WebP output.

## Requirements

- Python 3.10+
- [UV](https://docs.astral.sh/uv/) package manager
- `GEMINI_API_KEY` environment variable (or pass via `--api-key`)

Dependencies (`google-genai`, `pillow`) are auto-installed by UV via inline script metadata.

## Quick Start

```bash
# Simple prompt (backward compatible with original skill)
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "A cat on a windowsill" --filename "cat.png"

# With a style preset
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "portrait of a musician" --filename "portrait.webp" \
  --style-preset cinematic --webp

# With JSON config
uv run ~/.claude/skills/nano-banana-pro-json/scripts/generate_image.py \
  --prompt "mountain landscape" --filename "landscape.webp" \
  --json-config '{"style_parameters":{"camera":{"focal_length":"24mm"}}}' --webp
```

## Models

| `--model` | Model ID | Price per image (paid tier) |
|---|---|---|
| `nb3` (default) | `gemini-nano-banana-3` | $0.0336 at 1K, $0.0504 at 2K, $0.113 at 4K (8K exists at $0.3402; the script does not request it) |
| `flash` | `gemini-nano-banana-2.1` | $0.0336 at 1K, $0.0504 at 2K, $0.113 at 4K |
| `pro` | `gemini-3-pro-image` | $0.134 at 1K or 2K, $0.24 at 4K |
| `lite` | `gemini-3.1-flash-lite-image` | $30 per 1M output image tokens; 1K only |

Prices from Google's [Gemini API pricing page](https://ai.google.dev/gemini-api/docs/pricing), checked 2026-12-05; Nano Banana 3 prices checked 2026-12-09. Until 2026-12-05 the script always used Pro, and until 2026-12-09 it defaulted to Nano Banana 2.1 (`--model flash`); use `--model pro` or `NANO_BANANA_MODEL=pro` to keep that behaviour.

## CLI Reference

| Flag | Short | Description |
|------|-------|-------------|
| `--prompt` | `-p` | Image description (required) |
| `--filename` | `-f` | Output filename (required) |
| `--input-image` | `-i` | Source image for editing mode |
| `--model` | `-m` | `nb3` (default, Nano Banana 3), `flash` (Nano Banana 2.1), `pro` (Nano Banana Pro), `lite` (Nano Banana 2 Lite, 1K only), or a full `gemini-*` ID. `NANO_BANANA_MODEL` sets the default |
| `--resolution` | `-r` | `1K`, `2K` (default for a new image), or `4K`. An edit with no `-r` matches the input image's size; `lite` is always 1K |
| `--api-key` | `-k` | Gemini API key |
| `--json-config` | `-j` | JSON file path or inline `{...}` string |
| `--style-preset` | `-s` | Named style preset |
| `--aspect-ratio` | `-a` | `1:1`, `4:3`, `3:4`, `16:9`, `9:16`, `3:2`, `2:3`, `4:5`, `5:4`, `21:9`, `1:4`, `4:1`, `1:8`, `8:1`. Sent to the API; `pro` does not support the last four |
| `--photorealistic` | | Inject quality markers (8k, ultra-sharp, etc.) |
| `--webp` | | Force WebP output |
| `--quality` | | JPEG/WebP quality 1-100 (default 80) |

## Style Presets

| Preset | Camera | Lighting | Look |
|--------|--------|----------|------|
| `photorealistic-studio` | Sony A7III, 85mm f/1.4 | Studio three-point, 5500K | Professional headshot |
| `nostalgic-film` | Film 35mm f/2.8 | Direct flash, warm 3800K | 1990s snapshot aesthetic |
| `cinematic` | Kodak Portra 400, 50mm f/1.8 | Golden hour, 3200K | Film grain, bokeh |
| `high-fashion` | DSLR 85mm f/2.0 | Dramatic flash, cool 5000K | Editorial, bold |
| `anime-hyperrealistic` | Portrait 85mm f/1.4 | Spotlight, cool 6500K | Anime-inspired |

## Logos & brand identity

A dedicated mode for **logos and brand marks** — flat, iconic, scalable, the opposite of the
photographic presets. Follow the brand-brief recipe in
[`references/logo-brand-identity.md`](references/logo-brand-identity.md): take a short brief (name,
industry, personality, colors, logo type, icon concept), build a logo-appropriate prompt (flat
vector, minimal, strong silhouette — steered *away* from photorealism/3D/gradients), generate 3-4
concepts at `--aspect-ratio 1:1 --resolution 2K` (no photographic preset), then run the monochrome
and scalability tests and iterate via `--input-image`.

The generator makes a **raster** concept; the recipe's final step **traces the winner to production
SVG locally and for free** (vtracer/potrace) — the exact step Looka/Tailor Brands/Brandmark charge
for. **What it does NOT do:** trademark clearance or font-license checks (run those yourself before
shipping), and text in generated marks can be imperfect — verify any wordmark's spelling.

## Product & marketing images

Product shots, e-commerce catalog images, lifestyle scenes, and ad creative — recipe in
[`references/product-marketing.md`](references/product-marketing.md). Covers e-commerce specs (pure
`#FFFFFF` background, product fills 70-90%, per-platform aspect ratios), **identity-lock** for a real
product passed via `--input-image`, consistent shot **sets**, and on-image text.

**What it does NOT do:** for a real product it can subtly alter details — verify against reality; and
never render fabricated prices/claims/label text or brand-impersonation imagery.

## Infographics & explanatory diagrams

Process flows, comparisons, concept explainers — recipe in
[`references/infographics-diagrams.md`](references/infographics-diagrams.md). Pick a layout matching
the content's shape and a named style; supply every label/number verbatim.

**What it does NOT do:** it renders the *look* of an infographic, not trustworthy data — it garbles
text and **invents numbers**. Supply the facts and verify; for real data viz use `report-builder`.

## JSON Configuration

All fields are optional. Provide only what you want to control.

```json
{
  "consistency_id": "character name",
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
    "format": "webp"
  }
}
```

When combined with a `--style-preset`, the preset provides defaults and JSON overrides specific fields via deep merge.

## How It Works

The JSON configuration and style presets are **prompt-engineering layers**, not native API features. The structured config is serialized into natural-language prompt text before being sent to the Gemini API. For example, camera settings become `"Shot on DSLR Sony A7III 85mm, f/1.4, ISO 100"` appended to your prompt.

The exceptions are the model, resolution and aspect ratio, which are real API parameters. An aspect ratio set in the JSON config is sent to the API too.

WebP output is also a conversion layer -- the Gemini API returns PNG/JPEG, and PIL converts to WebP with configurable quality.

## Precedence Rules

1. **Prompt:** `--prompt` CLI always wins over JSON `prompt` field
2. **Format:** `--webp` > JSON `output_settings.format` > filename extension > PNG
3. **Aspect ratio:** `--aspect-ratio` CLI > JSON `output_settings.aspect_ratio`
4. **Style:** Preset defaults + JSON overrides (deep merge)
5. **Photorealistic:** Additive, appended regardless of other settings

## File Structure

```
nano-banana-pro-json/
  README.md          # This file
  SKILL.md           # Claude Code skill definition
  references/
    logo-brand-identity.md    # Logo/brand-identity brief + prompting recipe
    product-marketing.md      # Product shots / e-commerce / lifestyle / ad creative
    infographics-diagrams.md  # Infographics + explanatory diagrams
  scripts/
    generate_image.py  # Main script
  tests/
    test_model_choice.py  # Model aliases, the Lite 1K guard and per-model aspect ratios (no API calls)
```

## Relationship to nano-banana-pro

This skill is a **superset** of the original `nano-banana-pro`. Simple prompt-only usage produces identical results. The original skill remains available separately for basic generation without the additional options.
