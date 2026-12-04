#!/usr/bin/env python3
"""NovaMark — batch image/video watermarking from a simple CLI."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

try:
    from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps, ImageSequence
except ImportError:
    print("NovaMark needs Pillow. Reinstall with the one-line installer or run: python -m pip install Pillow", file=sys.stderr)
    raise SystemExit(2)

VERSION = "0.1.0"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".apng"}
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mpeg", ".mpg"}
POSITIONS = (
    "top-left", "top-center", "top-right",
    "center-left", "center", "center-right",
    "bottom-left", "bottom-center", "bottom-right",
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="novamark",
        description="Add clean, configurable text or logo watermarks to images and videos.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("input", nargs="?", help="Input image/video or a folder of media")
    parser.add_argument("-o", "--output", help="Output file or output folder")
    parser.add_argument("--text", help="Text watermark; supports {date}, {time}, {year}, and {filename}")
    parser.add_argument("--logo", help="Transparent PNG/WebP or other image to use as a logo watermark")
    parser.add_argument("--position", choices=POSITIONS, default="bottom-right", help="Watermark anchor")
    parser.add_argument("--margin", type=int, default=28, help="Distance from the selected edge, in pixels")
    parser.add_argument("--offset-x", type=int, default=0, help="Extra horizontal offset in pixels")
    parser.add_argument("--offset-y", type=int, default=0, help="Extra vertical offset in pixels")
    parser.add_argument("--opacity", type=int, default=72, help="Watermark opacity from 0 to 100")
    parser.add_argument("--scale", type=float, default=18.0, help="Maximum watermark width as percent of media width")
    parser.add_argument("--rotate", type=float, default=0.0, help="Rotate watermark in degrees")
    parser.add_argument("--color", default="#FFFFFF", help="Text color (name or #RRGGBB)")
    parser.add_argument("--font", help="Path to a .ttf/.otf font")
    parser.add_argument("--stroke-color", default="#111827", help="Text outline color")
    parser.add_argument("--stroke-width", type=int, default=1, help="Text outline width in pixels")
    parser.add_argument("--shadow", action="store_true", help="Add a soft dark text shadow")
    parser.add_argument("--box-color", help="Optional rounded background behind the watermark")
    parser.add_argument("--box-opacity", type=int, default=42, help="Background opacity from 0 to 100")
    parser.add_argument("--padding", type=int, default=12, help="Padding around text/logo and optional background")
    parser.add_argument("--tile", action="store_true", help="Repeat the watermark across the whole image/video")
    parser.add_argument("--tile-gap", type=int, default=120, help="Horizontal/vertical gap between tiled marks")
    parser.add_argument("--recursive", action="store_true", help="Include subfolders when input is a directory")
    parser.add_argument("--include-video", action="store_true", help="Also process videos when input is a folder (requires FFmpeg)")
    parser.add_argument("--quality", type=int, default=92, help="Image output quality from 1 to 100")
    parser.add_argument("--video-crf", type=int, default=20, help="FFmpeg H.264 quality: lower is higher quality (0–51)")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing an existing output file")
    parser.add_argument("--quiet", action="store_true", help="Only print errors")
    parser.add_argument("--version", action="version", version=f"NovaMark {VERSION}")
    args = parser.parse_args(argv)

    if not args.input:
        parser.print_help()
        raise SystemExit(0)
    if not args.text and not args.logo:
        parser.error("provide at least one watermark source: --text and/or --logo")
    if not 0 <= args.opacity <= 100:
        parser.error("--opacity must be between 0 and 100")
    if not 0 <= args.box_opacity <= 100:
        parser.error("--box-opacity must be between 0 and 100")
    if not 1 <= args.quality <= 100:
        parser.error("--quality must be between 1 and 100")
    if not 0 <= args.video_crf <= 51:
        parser.error("--video-crf must be between 0 and 51")
    if args.scale <= 0 or args.scale > 100:
        parser.error("--scale must be greater than 0 and no more than 100")
    if min(args.margin, args.padding, args.tile_gap, args.stroke_width) < 0:
        parser.error("margin, padding, tile gap, and stroke width cannot be negative")
    return args


def rgba_color(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    try:
        rgb = ImageColor.getrgb(value)
    except ValueError as exc:
        raise ValueError(f"invalid color {value!r}; use a color name or #RRGGBB") from exc
    if len(rgb) == 4:
        return (rgb[0], rgb[1], rgb[2], int(rgb[3] * alpha / 255))
    return (rgb[0], rgb[1], rgb[2], alpha)


def get_font(font_path: str | None, size: int) -> ImageFont.ImageFont:
    if font_path:
        path = Path(font_path).expanduser()
        if not path.is_file():
            raise ValueError(f"font file not found: {path}")
        return ImageFont.truetype(str(path), size=size)
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except OSError:
        return ImageFont.load_default()


def expand_text(template: str, filename: str) -> str:
    now = datetime.now().astimezone()
    values = {
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "year": now.strftime("%Y"),
        "filename": filename,
    }
    try:
        return template.format_map(values)
    except (KeyError, ValueError) as exc:
        raise ValueError(f"unsupported placeholder in --text: {exc}") from exc


def wrap_lines(draw: ImageDraw.ImageDraw, value: str, font: ImageFont.ImageFont, max_width: int, stroke: int) -> list[str]:
    lines: list[str] = []
    for paragraph in value.splitlines() or [value]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            trial = current + " " + word
            box = draw.textbbox((0, 0), trial, font=font, stroke_width=stroke)
            if box[2] - box[0] <= max_width:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def build_mark(media_size: tuple[int, int], args: argparse.Namespace, filename: str) -> Image.Image:
    media_w, _ = media_size
    max_mark_width = max(24, int(media_w * args.scale / 100))
    padding = args.padding
    pieces: list[Image.Image] = []

    if args.logo:
        logo_path = Path(args.logo).expanduser()
        if not logo_path.is_file():
            raise ValueError(f"logo file not found: {logo_path}")
        with Image.open(logo_path) as src:
            logo = src.convert("RGBA")
        if logo.width > max_mark_width:
            ratio = max_mark_width / logo.width
            logo = logo.resize((max_mark_width, max(1, int(logo.height * ratio))), Image.Resampling.LANCZOS)
        pieces.append(logo)

    if args.text:
        text = expand_text(args.text, filename)
        probe = Image.new("RGBA", (max_mark_width, 64), (0, 0, 0, 0))
        probe_draw = ImageDraw.Draw(probe)
        font_size = max(10, int(max_mark_width / 7))
        font = get_font(args.font, font_size)
        lines = wrap_lines(probe_draw, text, font, max(1, max_mark_width - 2 * padding), args.stroke_width)
        while font_size > 8:
            max_line_width = max((probe_draw.textbbox((0, 0), line or " ", font=font, stroke_width=args.stroke_width)[2] for line in lines), default=0)
            if max_line_width <= max(1, max_mark_width - 2 * padding):
                break
            font_size -= 1
            font = get_font(args.font, font_size)
            lines = wrap_lines(probe_draw, text, font, max(1, max_mark_width - 2 * padding), args.stroke_width)
        boxes = [probe_draw.textbbox((0, 0), line or " ", font=font, stroke_width=args.stroke_width) for line in lines]
        line_heights = [max(1, b[3] - b[1]) for b in boxes]
        spacing = max(2, font_size // 5)
        text_w = max((b[2] - b[0] for b in boxes), default=1)
        text_h = sum(line_heights) + spacing * max(0, len(lines) - 1)
        text_layer = Image.new("RGBA", (max(1, text_w + 2 * padding), max(1, text_h + 2 * padding)), (0, 0, 0, 0))
        draw = ImageDraw.Draw(text_layer)
        y = padding
        fill = rgba_color(args.color)
        stroke_fill = rgba_color(args.stroke_color)
        for line, box, line_h in zip(lines, boxes, line_heights):
            x = padding - box[0]
            if args.shadow:
                draw.text((x + 2, y + 2 - box[1]), line, font=font, fill=(0, 0, 0, 120), stroke_width=0)
            draw.text((x, y - box[1]), line, font=font, fill=fill, stroke_width=args.stroke_width, stroke_fill=stroke_fill)
            y += line_h + spacing
        pieces.append(text_layer)

    gap = max(0, padding // 2)
    content_w = max(piece.width for piece in pieces)
    content_h = sum(piece.height for piece in pieces) + gap * (len(pieces) - 1)
    mark = Image.new("RGBA", (content_w + 2 * padding, content_h + 2 * padding), (0, 0, 0, 0))
    y = padding
    for piece in pieces:
        x = (mark.width - piece.width) // 2
        mark.alpha_composite(piece, (x, y))
        y += piece.height + gap

    if args.box_color:
        box = Image.new("RGBA", mark.size, (0, 0, 0, 0))
        box_draw = ImageDraw.Draw(box)
        box_draw.rounded_rectangle(
            (0, 0, mark.width - 1, mark.height - 1),
            radius=max(4, padding),
            fill=rgba_color(args.box_color, round(args.box_opacity * 255 / 100)),
        )
        box.alpha_composite(mark)
        mark = box

    if args.rotate % 360:
        mark = mark.rotate(args.rotate, resample=Image.Resampling.BICUBIC, expand=True)

    if args.opacity < 100:
        alpha = mark.getchannel("A").point(lambda value: round(value * args.opacity / 100))
        mark.putalpha(alpha)
    return mark


def anchored_position(mark_size: tuple[int, int], media_size: tuple[int, int], args: argparse.Namespace) -> tuple[int, int]:
    mark_w, mark_h = mark_size
    media_w, media_h = media_size
    margin = args.margin
    if "left" in args.position:
        x = margin
    elif "right" in args.position:
        x = media_w - mark_w - margin
    else:
        x = (media_w - mark_w) // 2
    if args.position.startswith("top-"):
        y = margin
    elif args.position.startswith("bottom-"):
        y = media_h - mark_h - margin
    else:
        y = (media_h - mark_h) // 2
    return x + args.offset_x, y + args.offset_y


def apply_mark(image: Image.Image, mark: Image.Image, args: argparse.Namespace) -> Image.Image:
    base = image.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    if args.tile:
        step_x = max(1, mark.width + args.tile_gap)
        step_y = max(1, mark.height + args.tile_gap)
        start_y = -mark.height
        row = 0
        y = start_y
        while y < base.height:
            start_x = -mark.width if row % 2 else 0
            x = start_x
            while x < base.width:
                overlay.alpha_composite(mark, (x, y))
                x += step_x
            y += step_y
            row += 1
    else:
        overlay.alpha_composite(mark, anchored_position(mark.size, base.size, args))
    return Image.alpha_composite(base, overlay)


def output_for_file(source: Path, output_arg: str | None, root: Path | None, overwrite: bool) -> Path:
    if root is not None:
        output_root = Path(output_arg).expanduser() if output_arg else root.parent / f"{root.name}-watermarked"
        destination = output_root / source.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
    elif output_arg:
        candidate = Path(output_arg).expanduser()
        if candidate.exists() and candidate.is_dir():
            destination = candidate / f"{source.stem}-watermarked{source.suffix}"
        elif candidate.suffix:
            destination = candidate
            destination.parent.mkdir(parents=True, exist_ok=True)
        else:
            candidate.mkdir(parents=True, exist_ok=True)
            destination = candidate / f"{source.stem}-watermarked{source.suffix}"
    else:
        destination = source.with_name(f"{source.stem}-watermarked{source.suffix}")

    if destination.resolve() == source.resolve() and not overwrite:
        raise ValueError("refusing to overwrite the source; pass --overwrite only when intentional")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {destination} (use --overwrite to replace it)")
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination


def save_image_file(source: Path, destination: Path, args: argparse.Namespace) -> None:
    with Image.open(source) as opened:
        original_format = (opened.format or source.suffix.lstrip(".")).upper()
        exif = opened.info.get("exif")
        if exif:
            try:
                exif_data = Image.Exif()
                exif_data.load(exif)
                if 274 in exif_data:
                    del exif_data[274]
                exif = exif_data.tobytes()
            except Exception:
                exif = None
        icc_profile = opened.info.get("icc_profile")
        is_animated = bool(getattr(opened, "is_animated", False)) and getattr(opened, "n_frames", 1) > 1
        frames: list[Image.Image] = []
        durations: list[int] = []
        mark_cache: Image.Image | None = None
        iterator: Iterable[Image.Image] = ImageSequence.Iterator(opened) if is_animated else [opened.copy()]
        for frame in iterator:
            oriented = ImageOps.exif_transpose(frame.copy()).convert("RGBA")
            if mark_cache is None:
                mark_cache = build_mark(oriented.size, args, source.name)
            frames.append(apply_mark(oriented, mark_cache, args))
            durations.append(int(frame.info.get("duration", opened.info.get("duration", 100))))

        save_kwargs: dict[str, object] = {}
        if exif and original_format not in {"GIF", "BMP"}:
            save_kwargs["exif"] = exif
        if icc_profile:
            save_kwargs["icc_profile"] = icc_profile
        suffix = destination.suffix.lower()

        if is_animated and suffix in {".gif", ".webp", ".png", ".apng"}:
            if suffix == ".gif":
                frames_to_save = [f.convert("RGBA").quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE) for f in frames]
                save_kwargs.update(save_all=True, append_images=frames_to_save[1:], duration=durations, loop=opened.info.get("loop", 0), disposal=2, optimize=False)
            elif suffix == ".webp":
                save_kwargs.update(save_all=True, append_images=frames[1:], duration=durations, loop=opened.info.get("loop", 0), lossless=False, quality=args.quality, method=5)
            else:
                save_kwargs.update(save_all=True, append_images=frames[1:], duration=durations, loop=opened.info.get("loop", 0))
            frames_to_save[0].save(destination, **save_kwargs) if suffix == ".gif" else frames[0].save(destination, **save_kwargs)
            return

        result = frames[0]
        if suffix in {".jpg", ".jpeg", ".bmp"}:
            background = Image.new("RGB", result.size, "white")
            background.paste(result, mask=result.getchannel("A"))
            result = background
        if suffix in {".jpg", ".jpeg", ".webp"}:
            save_kwargs.update(quality=args.quality, optimize=True)
        elif suffix == ".png":
            save_kwargs.update(optimize=True)
        result.save(destination, **save_kwargs)


def probe_video(path: Path) -> tuple[int, int]:
    if not shutil.which("ffprobe"):
        raise RuntimeError("video support needs FFmpeg (ffmpeg and ffprobe) installed and available on PATH")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", str(path)],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"could not inspect video: {result.stderr.strip()}")
    try:
        width, height = (int(part) for part in result.stdout.strip().split("x", 1))
        return width, height
    except (ValueError, TypeError) as exc:
        raise RuntimeError("ffprobe did not return valid video dimensions") from exc


def save_video_file(source: Path, destination: Path, args: argparse.Namespace) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("video support needs FFmpeg installed; install ffmpeg and retry")
    dimensions = probe_video(source)
    mark = build_mark(dimensions, args, source.name)
    overlay = Image.new("RGBA", dimensions, (0, 0, 0, 0))
    if args.tile:
        step_x = max(1, mark.width + args.tile_gap)
        step_y = max(1, mark.height + args.tile_gap)
        y = -mark.height
        row = 0
        while y < dimensions[1]:
            x = -mark.width if row % 2 else 0
            while x < dimensions[0]:
                overlay.alpha_composite(mark, (x, y))
                x += step_x
            y += step_y
            row += 1
    else:
        overlay.alpha_composite(mark, anchored_position(mark.size, dimensions, args))

    with tempfile.TemporaryDirectory(prefix="novamark-") as temp_dir:
        overlay_path = Path(temp_dir) / "overlay.png"
        overlay.save(overlay_path)
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(source), "-i", str(overlay_path),
            "-filter_complex", "[0:v][1:v]overlay=0:0:format=auto[v]",
            "-map", "[v]", "-map", "0:a?", "-c:v", "libx264",
            "-preset", "medium", "-crf", str(args.video_crf),
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(destination),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg failed: {result.stderr.strip() or 'unknown error'}")


def collect_inputs(source: Path, args: argparse.Namespace) -> tuple[list[Path], Path | None]:
    if not source.exists():
        raise FileNotFoundError(f"input not found: {source}")
    if source.is_file():
        return [source], None
    if not source.is_dir():
        raise ValueError(f"input is not a regular file or directory: {source}")
    allowed = IMAGE_EXTENSIONS | (VIDEO_EXTENSIONS if args.include_video else set())
    iterator = source.rglob("*") if args.recursive else source.iterdir()
    files = sorted(p for p in iterator if p.is_file() and p.suffix.lower() in allowed)
    if args.output:
        output_dir = Path(args.output).expanduser()
        if output_dir.exists() and output_dir.is_dir():
            files = [p for p in files if output_dir.resolve() not in p.resolve().parents]
    return files, source


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    source = Path(args.input).expanduser().resolve()
    try:
        files, root = collect_inputs(source, args)
        if not files:
            print("No supported media files found.", file=sys.stderr)
            return 1
        succeeded = 0
        failed = 0
        for item in files:
            try:
                destination = output_for_file(item, args.output, root, args.overwrite)
                suffix = item.suffix.lower()
                if suffix in IMAGE_EXTENSIONS:
                    save_image_file(item, destination, args)
                elif suffix in VIDEO_EXTENSIONS:
                    save_video_file(item, destination, args)
                else:
                    raise ValueError(f"unsupported media type: {suffix}")
                succeeded += 1
                if not args.quiet:
                    print(f"✓ {item} -> {destination}")
            except Exception as exc:
                failed += 1
                print(f"✗ {item}: {exc}", file=sys.stderr)
        if not args.quiet or failed:
            print(f"NovaMark finished: {succeeded} succeeded, {failed} failed.")
        return 0 if failed == 0 else 1
    except Exception as exc:
        print(f"NovaMark: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
