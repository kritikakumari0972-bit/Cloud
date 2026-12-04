# NovaMark

NovaMark is a small, locally-run watermarking CLI for images and videos. It is designed for quick use from a terminal, supports batch folders, and does not upload media anywhere.

## One-line install

```bash
curl -fsSL https://raw.githubusercontent.com/kritikakumari0972-bit/Cloud/novamark-cli/novamark/install.sh | bash
```

Requires Python 3.10+. The installer creates an isolated environment under `~/.local/share/novamark` and installs the `novamark` command into `~/.local/bin`. It does not require root access. On Debian/Ubuntu, `python3-venv` may need to be installed first.

## Quick examples

```bash
# Text watermark on one image
novamark photo.jpg --text "© {year} Your Name"

# Add a transparent logo, lower opacity, and move it to the top-left
novamark photo.png --logo brand.png --position top-left --opacity 55 --scale 16

# Batch process a folder and its subfolders into another folder
novamark ./photos --text "© Your Name" --recursive --output ./watermarked

# Repeating diagonal pattern
novamark photo.jpg --text "PREVIEW" --tile --rotate -28 --opacity 22 --tile-gap 150

# Text plus logo, background chip, and custom font
novamark photo.jpg --logo brand.png --text "example.com" --box-color "#111827" --box-opacity 55 --font ./Inter-SemiBold.ttf

# Video (requires ffmpeg and ffprobe)
novamark clip.mp4 --text "© Your Name" --position bottom-right --video-crf 20

# Check the CLI options
novamark --help
```

## Features

- Text watermark, transparent logo watermark, or logo + text together.
- Nine anchor positions, custom margins, x/y offsets, size, opacity, and rotation.
- Repeated/tiled marks for preview or ownership overlays.
- Text color, font file, outline, optional shadow, and rounded background.
- Text placeholders: `{date}`, `{time}`, `{year}`, and `{filename}`.
- Batch folders; optional recursive scanning; preserves folder structure in the output directory.
- PNG, JPEG, WebP, BMP, TIFF, GIF, and APNG input support through Pillow. Animated GIF/WebP/APNG inputs are processed frame-by-frame when output is saved in the matching animation-capable format.
- Video support through FFmpeg/ffprobe, with audio retained and H.264 output.
- Keeps original files unchanged by default, refuses accidental output overwrites, and runs fully offline after installation.

## Important behavior

- Watermarking is destructive to the output pixels; keep originals and use a separate output directory.
- Image metadata such as EXIF/ICC profiles is retained where the output format supports it. Orientation is normalized before rendering.
- Video processing re-encodes video to H.264 and audio to AAC; it is not a lossless stream-copy operation.
- When a folder is supplied, only supported file extensions are processed. Use `--include-video` to include videos in folder runs.
- `--overwrite` is explicit and should only be used when replacing an existing output is intended.

## Uninstall

```bash
rm -f "$HOME/.local/bin/novamark"
rm -rf "$HOME/.local/share/novamark"
```

## Troubleshooting

- `novamark: command not found`: open a new terminal or run `export PATH="$HOME/.local/bin:$PATH"`.
- Missing `python3-venv`: install your OS's venv package (for Debian/Ubuntu: `sudo apt install python3-venv`).
- Video support unavailable: install FFmpeg so both `ffmpeg` and `ffprobe` are on `PATH`.
- On Windows, run through WSL or use Python directly; the one-line installer targets Linux, macOS, and Termux-like environments.
