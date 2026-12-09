#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "google-genai>=1.0.0",
#     "pillow>=10.0.0",
# ]
# ///
"""
Generate images using Google's Nano Banana models (Gemini image API).
Default model is Nano Banana 3 ("nb3"); --model flash selects Nano Banana 2.1 and
--model pro selects Nano Banana Pro.

Supports simple prompts, JSON configuration, style presets, and photorealistic enhancement.

Usage:
    uv run generate_image.py --prompt "description" --filename "output.png"
    uv run generate_image.py --prompt "description" --filename "output.png" --model pro
    uv run generate_image.py --prompt "description" --filename "output.png" --style-preset cinematic
    uv run generate_image.py --prompt "description" --filename "output.png" --json-config config.json
    uv run generate_image.py --prompt "description" --filename "output.png" --photorealistic --aspect-ratio 16:9
"""

import argparse
import json
import os
import sys
from pathlib import Path

# --- Models ---
# Aliases for the Nano Banana family. Prices are Google's paid-tier per-image
# equivalents from https://ai.google.dev/gemini-api/docs/pricing (checked 2026-12-05).
MODELS = {
    "flash": "gemini-nano-banana-2.1",     # default until 2026-12-09: $0.0336 (1K), $0.0504 (2K), $0.113 (4K)
    "pro": "gemini-3-pro-image",           # studio quality, reasoning: $0.134 (1K/2K), $0.24 (4K)
    "lite": "gemini-3.1-flash-lite-image",  # fastest and cheapest; weak at multi-reference edits
    "nb3": "gemini-nano-banana-3",         # default since 2026-12-09; same per-image price as flash
}
DEFAULT_MODEL = "nb3"
# Resolutions a model refuses. Lite answers 2K and 4K with 400 INVALID_ARGUMENT
# ("Image size 2K is not supported for this model"), measured 2026-12-05.
ONLY_1K = {MODELS["lite"]}
MODEL_ENV = "NANO_BANANA_MODEL"
# 2K by default: Ghost serves blog images at up to 2000 px wide and 1K at 16:9 is only
# 1376 px. 1K and 4K are used only when asked for (decided 2026-12-09).
DEFAULT_RESOLUTION = "2K"


def resolve_resolution(requested, model_id, input_size=None):
    """Return the resolution to request.

    An explicit --resolution always wins. With none: Lite gets 1K (all it supports), an
    edit matches the input image's size, and a new image gets DEFAULT_RESOLUTION.
    """
    if requested:
        return requested
    if model_id in ONLY_1K:
        return "1K"
    if input_size:
        max_dim = max(input_size)
        if max_dim >= 3000:
            return "4K"
        if max_dim >= 1500:
            return "2K"
        return "1K"
    return DEFAULT_RESOLUTION


def resolve_model(choice=None, env=None):
    """Return (alias_or_none, model_id).

    Precedence: --model, then the NANO_BANANA_MODEL environment variable, then nb3.
    An alias maps to its ID; a full ID starting with "gemini-" passes through so a new
    model needs no code change. Anything else raises ValueError.
    """
    env = os.environ if env is None else env
    value = (choice or env.get(MODEL_ENV) or DEFAULT_MODEL).strip()
    key = value.lower()
    if key in MODELS:
        return key, MODELS[key]
    if key.startswith("gemini-"):
        return None, value
    raise ValueError(
        f"Unknown model {value!r}: use one of {', '.join(MODELS)} or a full gemini-* model ID"
    )


# --- Style Presets ---

STYLE_PRESETS = {
    "photorealistic-studio": {
        "camera": {
            "type": "DSLR",
            "model": "Sony A7III",
            "focal_length": "85mm",
            "aperture": "f/1.4",
            "shutter_speed": "1/200s",
            "iso": "100",
        },
        "lighting": {
            "type": "Studio",
            "setup": "Three-point lighting with key, fill, and rim lights",
            "direction": "Front-angled key light, soft fill",
            "color_temperature": "5500K neutral daylight",
        },
        "composition": {
            "framing": "Medium close-up",
            "perspective": "Eye-level",
            "depth_of_field": "Shallow, subject isolated from background",
        },
        "prompt_suffix": "professional studio photograph, clean background, crisp details",
    },
    "nostalgic-film": {
        "camera": {
            "type": "Film camera",
            "model": "35mm point-and-shoot",
            "focal_length": "35mm",
            "aperture": "f/2.8",
            "shutter_speed": "1/60s",
            "iso": "400",
        },
        "lighting": {
            "type": "Direct flash",
            "setup": "On-camera flash, harsh direct light",
            "direction": "Front-facing flash",
            "color_temperature": "Warm 3800K with flash highlight",
        },
        "composition": {
            "framing": "Casual snapshot framing",
            "perspective": "Slightly off-center, candid",
            "depth_of_field": "Medium, everything mostly in focus",
        },
        "prompt_suffix": "1990s film aesthetic, visible film grain, slight color shift, "
                         "nostalgic warm tones, authentic snapshot feel",
    },
    "cinematic": {
        "camera": {
            "type": "Film camera",
            "model": "Shot on Kodak Portra 400",
            "focal_length": "50mm",
            "aperture": "f/1.8",
            "shutter_speed": "1/125s",
            "iso": "400",
        },
        "lighting": {
            "type": "Natural light",
            "setup": "Golden hour side lighting",
            "direction": "Side-lit with warm ambient fill",
            "color_temperature": "3200K warm golden hour",
        },
        "composition": {
            "framing": "Wide cinematic framing",
            "perspective": "Slightly low angle",
            "depth_of_field": "Shallow with beautiful bokeh",
        },
        "prompt_suffix": "cinematic film still, film grain, rich color grading, emotional atmosphere, bokeh background",
    },
    "high-fashion": {
        "camera": {
            "type": "DSLR",
            "model": "Professional DSLR",
            "focal_length": "85mm",
            "aperture": "f/2.0",
            "shutter_speed": "1/250s",
            "iso": "200",
        },
        "lighting": {
            "type": "Dramatic studio flash",
            "setup": "Hard key light with dramatic shadows",
            "direction": "High angle key light, minimal fill",
            "color_temperature": "5000K cool studio lighting",
        },
        "composition": {
            "framing": "Full body or three-quarter",
            "perspective": "Slightly low angle for power",
            "depth_of_field": "Medium-shallow, subject sharp",
        },
        "prompt_suffix": "high-fashion editorial photograph, Vogue magazine style, "
                         "bold styling, dramatic contrast, professional retouching",
    },
    "anime-hyperrealistic": {
        "camera": {
            "type": "DSLR",
            "model": "Portrait lens DSLR",
            "focal_length": "85mm",
            "aperture": "f/1.4",
            "shutter_speed": "1/200s",
            "iso": "100",
        },
        "lighting": {
            "type": "Spotlight",
            "setup": "Single dramatic spotlight with ambient fill",
            "direction": "Top-down spotlight with cool ambient",
            "color_temperature": "Cool 6500K with color accents",
        },
        "composition": {
            "framing": "Portrait close-up",
            "perspective": "Slightly low angle",
            "depth_of_field": "Very shallow, dreamy background blur",
        },
        "prompt_suffix": "anime-inspired hyperrealistic portrait, large expressive eyes, high contrast, "
                         "vibrant colors, smooth skin, dramatic lighting",
    },
}

PHOTOREALISM_MARKERS = [
    "8k resolution",
    "ultra-sharp",
    "hyperrealistic",
    "visible skin pores",
    "natural skin texture",
    "subsurface scattering",
    "micro-details",
    "photorealistic",
    "RAW photo",
    "professional color grading",
]

ASPECT_RATIO_PROMPT = {
    "1:1": "square aspect ratio composition",
    "4:3": "4:3 aspect ratio, standard photo composition",
    "16:9": "wide 16:9 cinematic aspect ratio",
    "9:16": "tall 9:16 vertical portrait aspect ratio",
    "3:2": "3:2 classic 35mm film aspect ratio",
    "2:3": "2:3 tall portrait aspect ratio",
    "4:5": "4:5 portrait aspect ratio, ideal for social feed and e-commerce",
    "3:4": "3:4 portrait aspect ratio, product detail composition",
    "5:4": "5:4 near-square landscape aspect ratio",
    "21:9": "ultra-wide 21:9 panoramic aspect ratio",
    "1:4": "very tall 1:4 vertical banner aspect ratio",
    "4:1": "very wide 4:1 horizontal banner aspect ratio",
    "1:8": "extremely tall 1:8 vertical strip aspect ratio",
    "8:1": "extremely wide 8:1 horizontal strip aspect ratio",
}

# The ratio is sent to the API (ImageConfig.aspect_ratio), which sets the real pixel
# size; the phrase above is only extra composition guidance in the prompt.
# Pro refuses the four extreme ratios with 400 "Aspect ratio 1:8 is not supported for
# this model" (measured 2026-12-05); flash and lite accept them.
EXTREME_RATIOS = {"1:4", "4:1", "1:8", "8:1"}


def check_aspect_ratio(ratio, model_id):
    """Return an error message for a ratio this model cannot produce, else None."""
    if ratio is None:
        return None
    if ratio not in ASPECT_RATIO_PROMPT:
        return f"Unknown aspect ratio {ratio!r}: use one of {', '.join(ASPECT_RATIO_PROMPT)}"
    if ratio in EXTREME_RATIOS and model_id == MODELS["pro"]:
        return f"{model_id} does not support {ratio}; use --model flash or lite"
    return None

OUTPUT_FORMAT_MAP = {
    "png": ("PNG", ".png"),
    "jpg": ("JPEG", ".jpg"),
    "jpeg": ("JPEG", ".jpg"),
    "webp": ("WEBP", ".webp"),
}


def load_json_config(json_input: str) -> dict:
    """Parse JSON from inline string or file path."""
    json_input = json_input.strip()
    if json_input.startswith("{"):
        return json.loads(json_input)
    path = Path(json_input)
    if not path.exists():
        print(f"Error: JSON config file not found: {json_input}", file=sys.stderr)
        sys.exit(1)
    return json.loads(path.read_text())


def deep_merge(base: dict, override: dict) -> dict:
    """Deep merge override into base, returning new dict."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def merge_config(json_config: dict, preset_name: str | None) -> dict:
    """Merge preset defaults with user JSON overrides."""
    if preset_name and preset_name in STYLE_PRESETS:
        preset = STYLE_PRESETS[preset_name]
        base = {
            "style_parameters": {
                "camera": dict(preset["camera"]),
                "lighting": dict(preset["lighting"]),
                "composition": dict(preset["composition"]),
            },
            "prompt_suffix": preset["prompt_suffix"],
        }
    else:
        base = {}

    if json_config:
        return deep_merge(base, json_config)
    return base


def _format_camera(camera: dict) -> str:
    parts = []
    if camera.get("type"):
        parts.append(camera["type"])
    if camera.get("model"):
        parts.append(camera["model"])
    specs = []
    if camera.get("focal_length"):
        specs.append(camera["focal_length"])
    if camera.get("aperture"):
        specs.append(camera["aperture"])
    if camera.get("shutter_speed"):
        specs.append(camera["shutter_speed"])
    if camera.get("iso"):
        specs.append(f"ISO {camera['iso']}")
    if specs:
        parts.append(", ".join(specs))
    return f"Shot on {' '.join(parts)}" if parts else ""


def _format_lighting(lighting: dict) -> str:
    parts = []
    if lighting.get("setup"):
        parts.append(lighting["setup"])
    elif lighting.get("type"):
        parts.append(f"{lighting['type']} lighting")
    if lighting.get("direction"):
        parts.append(lighting["direction"])
    if lighting.get("color_temperature"):
        parts.append(lighting["color_temperature"])
    return ", ".join(parts)


def _format_composition(composition: dict) -> str:
    parts = []
    if composition.get("framing"):
        parts.append(composition["framing"])
    if composition.get("perspective"):
        parts.append(f"{composition['perspective']} perspective")
    if composition.get("depth_of_field"):
        parts.append(composition["depth_of_field"])
    return ", ".join(parts)


def build_enhanced_prompt(
    base_prompt: str,
    config: dict,
    aspect_ratio: str | None,
    photorealistic: bool,
) -> str:
    """Assemble final prompt from base prompt, config, aspect ratio, and photorealism flag."""
    segments = [base_prompt]

    style = config.get("style_parameters", {})

    # Camera
    camera = style.get("camera", {})
    if camera:
        camera_text = _format_camera(camera)
        if camera_text:
            segments.append(camera_text)

    # Lighting
    lighting = style.get("lighting", {})
    if lighting:
        lighting_text = _format_lighting(lighting)
        if lighting_text:
            segments.append(lighting_text)

    # Composition
    composition = style.get("composition", {})
    if composition:
        comp_text = _format_composition(composition)
        if comp_text:
            segments.append(comp_text)

    # Preset prompt suffix
    if config.get("prompt_suffix"):
        segments.append(config["prompt_suffix"])

    # Consistency ID
    consistency_id = config.get("consistency_id")
    if consistency_id:
        segments.insert(0, f"[Character: {consistency_id}]")

    # Aspect ratio
    if aspect_ratio and aspect_ratio in ASPECT_RATIO_PROMPT:
        segments.append(ASPECT_RATIO_PROMPT[aspect_ratio])

    # Photorealism markers
    if photorealistic:
        segments.append(", ".join(PHOTOREALISM_MARKERS))

    return ". ".join(segments)


def get_api_key(provided_key: str | None) -> str | None:
    """Get API key from argument first, then environment."""
    if provided_key:
        return provided_key
    return os.environ.get("GEMINI_API_KEY")


def determine_output_format(config: dict, filename: str, force_webp: bool = False) -> tuple[str, str]:
    """Determine PIL format and extension from config or filename.

    Returns (pil_format, extension) e.g. ("PNG", ".png").
    """
    # --webp flag takes highest precedence
    if force_webp:
        return ("WEBP", ".webp")

    # Check JSON config output_settings
    fmt = config.get("output_settings", {}).get("format", "").lower()
    if fmt and fmt in OUTPUT_FORMAT_MAP:
        return OUTPUT_FORMAT_MAP[fmt]

    # Fall back to filename extension
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext in OUTPUT_FORMAT_MAP:
        return OUTPUT_FORMAT_MAP[ext]

    # Default to PNG
    return ("PNG", ".png")


def main():
    parser = argparse.ArgumentParser(
        description="Generate images with the Nano Banana models (Gemini image API) with JSON control"
    )
    parser.add_argument(
        "--model", "-m",
        help=(
            "nb3 (default, Nano Banana 3), flash (Nano Banana 2.1), pro (Nano Banana Pro), "
            "lite (Nano Banana 2 Lite), "
            f"or a full gemini-* model ID. Default comes from {MODEL_ENV} if set"
        ),
    )
    parser.add_argument(
        "--prompt", "-p",
        required=True,
        help="Image description/prompt (always takes precedence over JSON config prompt)",
    )
    parser.add_argument(
        "--filename", "-f",
        required=True,
        help="Output filename (e.g., sunset-mountains.png)",
    )
    parser.add_argument(
        "--input-image", "-i",
        help="Optional input image path for editing/modification",
    )
    parser.add_argument(
        "--resolution", "-r",
        choices=["1K", "2K", "4K"],
        default=None,
        help=(
            "Output resolution: 1K, 2K or 4K. Default 2K for a new image; an edit "
            "matches the input image's size; lite is always 1K"
        ),
    )
    parser.add_argument(
        "--api-key", "-k",
        help="Gemini API key (overrides GEMINI_API_KEY env var)",
    )
    parser.add_argument(
        "--json-config", "-j",
        help='JSON config: file path or inline JSON string (detected by "{" prefix)',
    )
    parser.add_argument(
        "--style-preset", "-s",
        choices=list(STYLE_PRESETS.keys()),
        help="Style preset to apply",
    )
    parser.add_argument(
        "--aspect-ratio", "-a",
        choices=list(ASPECT_RATIO_PROMPT.keys()),
        help="Aspect ratio, sent to the API. 1:4, 4:1, 1:8 and 8:1 need --model flash or lite",
    )
    parser.add_argument(
        "--photorealistic",
        action="store_true",
        help="Inject photorealism quality markers into prompt",
    )
    parser.add_argument(
        "--webp",
        action="store_true",
        help="Save output as WebP (convenience flag, same as naming file .webp)",
    )
    parser.add_argument(
        "--quality",
        type=int,
        default=80,
        help="Output quality for JPEG/WebP (1-100, default 80)",
    )

    args = parser.parse_args()

    try:
        model_alias, model_id = resolve_model(args.model)
    except ValueError as e:
        parser.error(str(e))

    if model_id in ONLY_1K and args.resolution not in (None, "1K"):
        parser.error(f"{model_id} supports 1K only; use --model nb3 or pro for {args.resolution}")

    # Get API key
    api_key = get_api_key(args.api_key)
    if not api_key:
        print("Error: No API key provided.", file=sys.stderr)
        print("Please either:", file=sys.stderr)
        print("  1. Provide --api-key argument", file=sys.stderr)
        print("  2. Set GEMINI_API_KEY environment variable", file=sys.stderr)
        sys.exit(1)

    # Load and merge JSON config with preset
    json_config = {}
    if args.json_config:
        json_config = load_json_config(args.json_config)

    config = merge_config(json_config, args.style_preset)

    # Resolve aspect ratio: CLI > JSON config > None
    aspect_ratio = args.aspect_ratio
    if not aspect_ratio:
        aspect_ratio = config.get("output_settings", {}).get("aspect_ratio")
    ratio_error = check_aspect_ratio(aspect_ratio, model_id)
    if ratio_error:
        parser.error(ratio_error)
    if aspect_ratio is None and not args.input_image:
        # Measured 2026-12-09: with no ratio, nb3 returned a portrait 864x1152 image for a
        # prompt that 2.1 rendered at 16:9. Say so rather than let the shape surprise anyone.
        print("Note: no --aspect-ratio given; the model chooses the shape. Pass one (e.g. 16:9).")

    # Build enhanced prompt (CLI --prompt always wins over config prompt)
    base_prompt = args.prompt
    enhanced_prompt = build_enhanced_prompt(base_prompt, config, aspect_ratio, args.photorealistic)

    # Determine output format
    pil_format, format_ext = determine_output_format(config, args.filename, force_webp=args.webp)

    # Ensure filename has correct extension for chosen format
    output_path = Path(args.filename)
    if output_path.suffix.lower() != format_ext:
        output_path = output_path.with_suffix(format_ext)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Import only once every input check has passed, so bad input fails fast
    from google import genai
    from google.genai import types
    from PIL import Image as PILImage

    # Initialise client
    client = genai.Client(api_key=api_key)

    # Load input image if provided
    input_image = None
    output_resolution = resolve_resolution(args.resolution, model_id)
    if args.input_image:
        try:
            input_image = PILImage.open(args.input_image)
            print(f"Loaded input image: {args.input_image}")

            # Match the input's size unless --resolution was given
            if args.resolution is None:
                output_resolution = resolve_resolution(None, model_id, input_image.size)
                width, height = input_image.size
                print(f"Auto-detected resolution: {output_resolution} (from input {width}x{height})")
        except Exception as e:
            print(f"Error loading input image: {e}", file=sys.stderr)
            sys.exit(1)

    print(f"Model: {model_alias + ' -> ' if model_alias else ''}{model_id}")

    # Build contents (image first if editing, prompt only if generating)
    if input_image:
        contents = [input_image, enhanced_prompt]
        print(f"Editing image with resolution {output_resolution}...")
    else:
        contents = enhanced_prompt
        print(f"Generating image with resolution {output_resolution}...")

    if enhanced_prompt != base_prompt:
        print(f"Enhanced prompt: {enhanced_prompt[:200]}{'...' if len(enhanced_prompt) > 200 else ''}")

    try:
        response = client.models.generate_content(
            model=model_id,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=["TEXT", "IMAGE"],
                image_config=types.ImageConfig(
                    image_size=output_resolution,
                    aspect_ratio=aspect_ratio,
                ),
            ),
        )

        # Process response and save image
        image_saved = False
        for part in response.parts:
            if part.text is not None:
                print(f"Model response: {part.text}")
            elif part.inline_data is not None:
                from io import BytesIO

                image_data = part.inline_data.data
                if isinstance(image_data, str):
                    import base64
                    image_data = base64.b64decode(image_data)

                image = PILImage.open(BytesIO(image_data))

                # Flatten alpha to white background for formats that need RGB
                def to_rgb(img):
                    if img.mode == "RGBA":
                        bg = PILImage.new("RGB", img.size, (255, 255, 255))
                        bg.paste(img, mask=img.split()[3])
                        return bg
                    if img.mode != "RGB":
                        return img.convert("RGB")
                    return img

                quality = args.quality

                # Save in requested format
                if pil_format == "PNG":
                    to_rgb(image).save(str(output_path), "PNG")
                elif pil_format == "JPEG":
                    to_rgb(image).save(str(output_path), "JPEG", quality=quality)
                elif pil_format == "WEBP":
                    # Gemini API returns PNG/JPEG -- convert to WebP via PIL
                    print(f"Converting to WebP (quality={quality})...")
                    image.save(str(output_path), "WEBP", quality=quality, method=4)
                else:
                    to_rgb(image).save(str(output_path), pil_format)

                image_saved = True

        if image_saved:
            full_path = output_path.resolve()
            print(f"\nImage saved: {full_path}")
        else:
            print("Error: No image was generated in the response.", file=sys.stderr)
            sys.exit(1)

    except Exception as e:
        print(f"Error generating image: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
