"""Render docs/demo.gif from a real run of ``pruebalo demo``.

Usage:  uv run --with pillow python scripts/demo_gif.py

The command really runs (git worktrees, pytest on both revisions); its output
is replayed line by line in an animated terminal. Nothing in the GIF is typed
by hand.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COMMAND = "uvx pruebalo demo"

WIDTH, HEIGHT = 1000, 490
MARGIN, LINE, SIZE = 22, 22, 16
BG, TEXT, PROMPT, GREY = (24, 26, 33), (230, 232, 238), (126, 211, 133), (128, 134, 150)
GREEN, AMBER, RED, CYAN = (126, 211, 133), (240, 196, 90), (240, 113, 120), (110, 200, 220)
FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
]


def font() -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, SIZE)
    return ImageFont.load_default()


def run() -> list[str]:
    env = {k: v for k, v in os.environ.items() if k != "COLUMNS"}
    proc = subprocess.run(
        [sys.executable, "-m", "pruebalo", "demo"], capture_output=True, text=True, env=env
    )
    if proc.returncode:
        raise SystemExit(proc.stderr)
    # stderr carries the two intro lines, stdout the results: show them in that order.
    return (proc.stderr + proc.stdout).rstrip("\n").splitlines()


def colour(line: str) -> tuple:
    if line.startswith("PROVEN"):
        return GREEN
    if line.startswith("BEFORE"):
        return AMBER
    if line.startswith("DROPPED"):
        return GREY
    if line.startswith("        "):
        if re.match(r"\s+(assert|E )", line):
            return RED
        return GREY
    if re.match(r"\d+ proven", line):
        return TEXT
    return GREY if line else TEXT


def frame(screen: list[tuple[str, tuple]], fnt, cursor: bool) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    d = ImageDraw.Draw(img)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse((MARGIN + i * 22, 12, MARGIN + i * 22 + 12, 24), fill=c)
    visible = screen[-((HEIGHT - 50) // LINE) :]
    y = 44
    for text, col in visible:
        if text.startswith("$ "):
            d.text((MARGIN, y), "$", font=fnt, fill=PROMPT)
            d.text((MARGIN + 20, y), text[2:], font=fnt, fill=TEXT)
        elif text[:7].strip() in ("PROVEN", "BEFORE", "DROPPED"):
            label, rest, tag = text[:8], text[8:], ""
            if rest.endswith("[new code]"):
                rest, tag = rest[: -len("[new code]")], "[new code]"
            d.text((MARGIN, y), label, font=fnt, fill=col)
            x = MARGIN + fnt.getlength(label)
            d.text((x, y), rest, font=fnt, fill=GREY if col == GREY else TEXT)
            d.text((x + fnt.getlength(rest), y), tag, font=fnt, fill=CYAN)
        else:
            d.text((MARGIN, y), text, font=fnt, fill=col)
        y += LINE
    if cursor and visible:
        last = visible[-1][0]
        x = MARGIN + (fnt.getlength(last[2:]) + 20 if last.startswith("$ ") else 0)
        d.rectangle((x + 2, y - LINE + 3, x + 10, y - 3), fill=GREY)
    return img


def main() -> None:
    fnt = font()
    output = run()
    frames: list[Image.Image] = []
    times: list[int] = []
    screen: list[tuple[str, tuple]] = []

    def add(cursor: bool, ms: int) -> None:
        frames.append(frame(screen, fnt, cursor))
        times.append(ms)

    screen.append(("$ ", TEXT))
    add(True, 600)
    for i in range(2, len(COMMAND) + 1, 2):
        screen[-1] = ("$ " + COMMAND[:i], TEXT)
        add(True, 55)
    screen[-1] = ("$ " + COMMAND, TEXT)
    add(True, 400)
    for line in output:
        screen.append((line, colour(line)))
        new_block = line[:1].strip() != ""
        add(False, 650 if new_block else 120)
    add(False, 4500)

    target = Path(__file__).resolve().parent.parent / "docs" / "demo.gif"
    target.parent.mkdir(exist_ok=True)
    quantized = [f.quantize(colors=32, method=Image.Quantize.MEDIANCUT) for f in frames]
    quantized[0].save(
        target, save_all=True, append_images=quantized[1:], duration=times, loop=0, optimize=True
    )
    print(f"{target} ({target.stat().st_size // 1024} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main()
