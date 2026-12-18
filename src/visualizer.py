"""Render a cutting layout: python -m src.visualizer input.json output.json layout.svg"""

from __future__ import annotations

import argparse
import colorsys
import math
from pathlib import Path
from xml.etree import ElementTree as ET

from .checker import CheckResult, MIN_GAP_MM, check_solution, load_placements
from .io_parser import Placement, ProblemInstance, load_instance

COLORS = ("#078477", "#4062ba", "#d78921", "#8856b7", "#259bc1", "#648934",
          "#bc5987", "#285676", "#a16e47", "#579b80", "#776ec4", "#ac942b")
INK = "#172e43"
ALERT = "#c51d36"


def _set_color(index: int) -> str:
    if index < len(COLORS):
        return COLORS[index]
    # Spread additional sets around the hue wheel, reserving red for errors.
    hue = 0.08 + 0.8 * ((index * 0.618034) % 1)
    rgb = colorsys.hsv_to_rgb(hue, 0.72, 0.72)
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in rgb)


def render_svg(instance: ProblemInstance, placements: list[Placement],
               *, result: CheckResult | None = None) -> str:
    """Draw submitted coordinates, using the checker's exact gap decisions."""
    length, width = instance.length, instance.width
    if min(length, width) <= 0:
        raise ValueError("Sheet dimensions must be positive")
    specs = {piece.piece_id: piece for piece in instance.pieces}
    if result is None:
        result = check_solution(instance, placements)
    flagged = {index for pair in result.gap_pairs for index in pair}
    sets = sorted({p.set_id for p in placements})
    colors = {sid: _set_color(i) for i, sid in enumerate(sets)}

    scale = min(1320 / length, 900 / width)
    w, h = length * scale, width * scale
    left, top = (1440 - w) / 2, 96
    bottom = top + h
    legend_rows = math.ceil(len(sets) / 11)
    height = bottom + 64 + 34 * legend_rows
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      viewBox=f"0 0 1440 {height}", width="1440", height=str(height),
                      fill=INK, attrib={"font-family": "DejaVu Sans, sans-serif"})
    ET.SubElement(root, "title").text = f"Sơ đồ cắt vải {length} × {width} mm"
    ET.SubElement(root, "rect", width="1440", height=str(height), fill="#f3f6fa")

    def label(x, y, value, size=15, color=INK, anchor="start", weight="normal", role=None):
        attrs = {"font-size": str(size), "text-anchor": anchor, "font-weight": weight}
        if role:
            attrs["data-role"] = role
        ET.SubElement(root, "text", attrs, x=str(x), y=str(y), fill=color).text = str(value)

    label(60, 49, "Sơ đồ cắt vải", 28, weight="bold")
    label(310, 48, f"{length} × {width} mm   ·   {len(placements)} mảnh", 19)
    if result.valid:
        status = (
            f"Hợp lệ   ·   {result.num_sets} bộ   ·   "
            f"WA {result.waste_area:,.0f} mm²   ·   Dùng vải {result.utilization:.1%}"
        )
    else:
        status = f"{len(result.errors)} lỗi"
        if flagged:
            status += f"   ·   {len(result.gap_pairs)} cặp có khe < {MIN_GAP_MM:g} mm"
    label(1380, 48, status, 19, "#076659" if result.valid else ALERT, "end", "bold")

    sheet_viewbox = f"{left - 64} {top - 34} {w + 108} {h + 84}"
    sheet = ET.SubElement(
        root,
        "g",
        {
            "transform": f"translate({left} {top}) scale({scale})",
            "data-role": "sheet",
            "data-sheet-viewbox": sheet_viewbox,
        },
    )
    bounds = dict(x="0", y="0", width=str(length), height=str(width))
    ET.SubElement(sheet, "rect", **bounds, fill="white")
    for index, pl in enumerate(placements):
        spec = specs.get(pl.piece_id)
        if spec is None:
            raise ValueError(f"Unknown piece at index {index}: {pl.piece_id}")
        if spec.is_circle and pl.center is not None and pl.vertices is None:
            x, y = pl.center
            tag = "circle"
            attrs = dict(cx=str(x), cy=str(width - y), r=str(spec.radius))
            coords = [pl.center]
        elif not spec.is_circle and pl.vertices and pl.center is None:
            tag = "polygon"
            coords = pl.vertices
            attrs = dict(points=" ".join(f"{x},{width - y}" for x, y in coords))
        else:
            raise ValueError(f"Invalid geometry at index {index}")
        if not all(math.isfinite(x) and math.isfinite(y) for x, y in coords):
            raise ValueError(f"Non-finite coordinates at index {index}")
        bad = index in flagged
        color = ALERT if bad else colors[pl.set_id]
        attrs.update({"data-index": str(index), "data-set": str(pl.set_id),
                      "data-gap": str(bad).lower(), "fill-opacity": "0.78",
                      "stroke-width": str((2.5 if bad else 0.85) / scale),
                      "stroke-linejoin": "round"})
        shape = ET.SubElement(sheet, tag, attrs, fill=color, stroke=color)
        title = f"Bộ {pl.set_id} · {pl.piece_id} · #{index}"
        ET.SubElement(shape, "title").text = title + (" · Lỗi khe cắt" if bad else "")

    ET.SubElement(sheet, "rect", {"stroke-width": str(1.5 / scale)},
                  **bounds, fill="none", stroke=INK)
    intervals = 6 if w >= 600 else 1
    for i in range(intervals + 1):
        fraction = i / intervals
        label(left + fraction * w, bottom + 25, f"{length * fraction:g}", anchor="middle", role="axis")
    label(left - 10, top + 5, width, anchor="end", role="axis")
    label(left - 10, bottom, 0, anchor="end", role="axis")
    label(left, top - 13, "Y ↑", 14, role="axis")
    label(left + w, bottom + 49, "X →", 14, anchor="end", role="axis")
    for i, sid in enumerate(sets):
        x, y = 60 + 120 * (i % 11), bottom + 67 + 34 * (i // 11)
        ET.SubElement(root, "rect", x=str(x), y=str(y - 13), width="16", height="16",
                      rx="3", fill=colors[sid])
        label(x + 24, y, f"Bộ {sid}")
    return ET.tostring(root, encoding="unicode")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance", type=Path)
    parser.add_argument("solution", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    if args.svg.suffix.lower() != ".svg":
        parser.error("Output must be an SVG file")
    svg = render_svg(load_instance(args.instance), load_placements(args.solution))
    args.svg.parent.mkdir(parents=True, exist_ok=True)
    args.svg.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
