"""Compare each rendered pixel with the corresponding supplied mood-board panel."""

import argparse
from pathlib import Path
import shutil

import numpy as np
from PIL import Image, ImageDraw


FULL_TABS = {
    "now_playing": "04_25",
    "playlists": "04_39",
    "sound": "03_24",
}
MINI_PANELS = {
    "mini_audio": (108, 372, 801, 746),
    "mini_video": (869, 332, 1572, 813),
}
FULLSCREEN_PANELS = {
    "fullscreen_visible": (34, 273, 876, 778),
    "fullscreen_hidden": (899, 273, 1741, 778),
}
OVERVIEW_PANELS = {
    "now_playing": (32, 96, 1680, 1016),
    "playlists": (1732, 96, 3388, 1016),
    "sound": (3436, 96, 5096, 1016),
}


def flatten(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    base = Image.new("RGBA", rgba.size, "#1a101b")
    return Image.alpha_composite(base, rgba).convert("RGB")


def compare(reference, render, path):
    target = flatten(reference).resize(render.size, Image.Resampling.LANCZOS)
    observed = flatten(render)
    delta = np.abs(np.asarray(target, dtype=np.int16) - np.asarray(observed, dtype=np.int16))
    peak = delta.max(axis=2)
    heatmap = Image.fromarray(np.minimum(peak * 3, 255).astype(np.uint8)).convert("RGB")
    width, height = render.size
    heatmap.save(path.with_name(path.stem + "-full-difference.png"))
    thumb_size = (min(566, width), round(height * min(566, width) / width))
    canvas = Image.new("RGB", (3 * thumb_size[0], thumb_size[1] + 24), "#1a101b")
    draw = ImageDraw.Draw(canvas)
    for index, (image, label) in enumerate(zip(
        (target, observed, heatmap), ("Mood board", "Aural Player", "RGB difference × 3")
    )):
        x = index * thumb_size[0]
        draw.text((x + 8, 6), label, fill="white")
        canvas.paste(image.resize(thumb_size, Image.Resampling.LANCZOS), (x, 24))
    canvas.save(path)
    return (
        f"{width} x {height} ({width * height:,} pixels) | "
        f"exact {(peak == 0).mean():.2%} | all channels within 16 {(peak <= 16).mean():.2%} | "
        f"mean absolute RGB error {delta.mean():.2f}/255"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boards", type=Path)
    parser.add_argument("renders", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    renders = {}
    for path in sorted(args.renders.glob("snapshot_*.png")):
        renders[path.stem.removeprefix("snapshot_")] = Image.open(path)
        shutil.copy2(path, args.output / path.name)

    def board(key):
        return Image.open(next(args.boards.glob(f"*{key} PM.png")))

    comparisons = [(name, board(key), name) for name, key in FULL_TABS.items()]
    mini = board("03_57")
    comparisons.extend((name, mini.crop(box), name) for name, box in MINI_PANELS.items())
    duplicate_mini = board("04_11")
    comparisons.extend((name + "_second_board", duplicate_mini.crop(box), name)
                       for name, box in MINI_PANELS.items())
    fullscreen = board("04_05")
    comparisons.extend((name, fullscreen.crop(box), name) for name, box in FULLSCREEN_PANELS.items())
    overview = board("04_21")
    comparisons.extend((f"overview_{name}", overview.crop(box), name)
                       for name, box in OVERVIEW_PANELS.items())

    total = sum(image.width * image.height for image in renders.values())
    lines = [
        "Aural Player V1.0 render audit",
        "",
        f"Eight native screenshots contain {total:,} pixels.",
        "Each reference is the complete full-size tab or the cropped app panel inside the composite mood board.",
        "Panel references are scaled to the render size. Transparent pixels are composited over dark plum.",
        "The comparison checks all three RGB channels of every pixel in the aligned images.",
        "Difference images show the maximum RGB-channel error per pixel, amplified threefold.",
        "",
    ]
    for name, reference, render in comparisons:
        lines.append(f"{name}: {compare(reference, renders[render], args.output / (name + '-comparison.png'))}")
    video = renders["now_playing_video"]
    video_pixels = np.asarray(flatten(video))
    video_rgb = tuple(round(float(channel), 2) for channel in video_pixels.mean(axis=(0, 1)))
    lines += [
        "",
        f"Now Playing video: {video.width} x {video.height} ({video.width * video.height:,} pixels).",
        f"Mean RGB across the entire render: {video_rgb}.",
        "The brief specifies the full-window video state in text. Its mood boards show video in mini and fullscreen",
        "states, so there is no like-for-like full-window video image for an RGB comparison.",
        "",
        "The comparable screenshots differ from the mood boards. Text rasterization, timeline widths, artwork",
        "framing, gradients, and visualizer shapes are visible in the difference images.",
    ]
    (args.output / "Render-audit.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
