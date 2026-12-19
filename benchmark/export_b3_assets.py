"""Generate publication-ready SVG comparison charts for Proposal Section B3 from benchmark CSVs."""

from __future__ import annotations

import argparse
import csv
import statistics
from pathlib import Path
from typing import Dict, List, Sequence, Tuple
from xml.etree import ElementTree as ET

INK = "#172e43"
MUTED = "#536864"
GRID = "#dce4ec"
BG = "#f8fafc"
V1_COLOR = "#64748b"
V2_COLOR = "#078477"
NMAX_COLOR = "#cbd5e1"

BAND_LABELS = (
    "Thấp nhất",
    "Thấp",
    "Trung bình",
    "Cao",
    "Cao nhất",
)


def load_benchmark_csv(csv_path: Path) -> List[Dict[str, str]]:
    """Read rows produced by `benchmark.run_benchmark --out-csv`."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _pair_rows(rows: Sequence[Dict[str, str]]) -> List[Tuple[str, Dict[str, str], Dict[str, str]]]:
    """Pair v1 and v2 rows in original manifest order."""
    order: List[str] = []
    by_file: Dict[str, Dict[str, Dict[str, str]]] = {}
    for row in rows:
        fname = row["file"]
        if fname not in by_file:
            order.append(fname)
            by_file[fname] = {}
        by_file[fname][row["solver"]] = row

    paired: List[Tuple[str, Dict[str, str], Dict[str, str]]] = []
    for fname in order:
        if "v1" in by_file[fname] and "v2" in by_file[fname]:
            paired.append((fname, by_file[fname]["v1"], by_file[fname]["v2"]))
    return paired


def _add_text(
    parent: ET.Element,
    x: float,
    y: float,
    text: str,
    *,
    size: int = 14,
    color: str = INK,
    anchor: str = "start",
    weight: str = "normal",
) -> None:
    ET.SubElement(
        parent,
        "text",
        {
            "x": f"{x:.1f}",
            "y": f"{y:.1f}",
            "font-size": str(size),
            "fill": color,
            "text-anchor": anchor,
            "font-weight": weight,
        },
    ).text = text


def render_band_comparison_svg(
    rows: Sequence[Dict[str, str]],
    *,
    title: str = "So sánh hiệu suất sử dụng vải: MVP v1 (BLF) vs MVP v2 (AI + NFP + SA)",
    subtitle: str = "Phân theo 5 nhóm độ phức tạp trên tập kiểm thử (Val)",
) -> str:
    """Render a grouped bar chart comparing v1 vs v2 mean utilization (%) across 5 complexity bands."""
    paired = _pair_rows(rows)
    if not paired:
        raise ValueError("Need paired v1 and v2 rows to render band comparison chart.")

    n_total = len(paired)
    n_bands = min(5, n_total)
    band_stats: List[Tuple[str, float, float, float, float]] = []
    for b in range(n_bands):
        lo = (b * n_total) // n_bands
        hi = ((b + 1) * n_total) // n_bands
        chunk = paired[lo:hi]
        u1 = statistics.mean(float(r1["utilization"]) * 100.0 for _, r1, _ in chunk)
        u2 = statistics.mean(float(r2["utilization"]) * 100.0 for _, _, r2 in chunk)
        n1 = statistics.mean(int(r1["n"]) for _, r1, _ in chunk)
        n2 = statistics.mean(int(r2["n"]) for _, _, r2 in chunk)
        label = BAND_LABELS[b] if n_bands == 5 else f"Nhóm {b + 1}"
        band_stats.append((label, u1, u2, n1, n2))

    width, height = 1040, 560
    left, right, top, bottom = 92, 980, 118, 455
    plot_w = right - left
    plot_h = bottom - top
    y_max = max(80.0, min(100.0, max(max(u1, u2) for _, u1, u2, _, _ in band_stats) + 12.0))
    y_max = float(int((y_max + 9) // 10) * 10)

    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": f"0 0 {width} {height}",
            "width": str(width),
            "height": str(height),
            "font-family": "DejaVu Sans, Arial, sans-serif",
        },
    )
    ET.SubElement(root, "rect", width=str(width), height=str(height), fill=BG)
    _add_text(root, 60, 46, title, size=22, weight="bold")
    _add_text(root, 60, 72, subtitle, size=14, color=MUTED)

    # Legend
    ET.SubElement(root, "rect", x="680", y="82", width="16", height="16", rx="3", fill=V1_COLOR)
    _add_text(root, 704, 95, "MVP v1 (BLF Baseline)", size=13, color=INK)
    ET.SubElement(root, "rect", x="855", y="82", width="16", height="16", rx="3", fill=V2_COLOR)
    _add_text(root, 879, 95, "MVP v2 (AI+NFP+SA)", size=13, color=INK, weight="bold")

    # Horizontal gridlines & Y-axis labels
    steps = 5
    for i in range(steps + 1):
        val = y_max * i / steps
        y = bottom - (val / y_max) * plot_h
        ET.SubElement(
            root,
            "line",
            x1=str(left),
            y1=f"{y:.1f}",
            x2=str(right),
            y2=f"{y:.1f}",
            stroke=GRID if i > 0 else INK,
            **{"stroke-width": "1.2" if i == 0 else "1"},
        )
        _add_text(root, left - 12, y + 5, f"{val:.0f}%", size=12, color=MUTED, anchor="end")

    # Grouped bars
    slot_w = plot_w / len(band_stats)
    bar_w = min(56.0, slot_w * 0.30)
    gap = 10.0

    for idx, (label, u1, u2, n1, n2) in enumerate(band_stats):
        cx = left + (idx + 0.5) * slot_w
        h1 = (u1 / y_max) * plot_h
        h2 = (u2 / y_max) * plot_h
        x1 = cx - bar_w - gap / 2.0
        x2 = cx + gap / 2.0

        ET.SubElement(
            root,
            "rect",
            x=f"{x1:.1f}",
            y=f"{bottom - h1:.1f}",
            width=f"{bar_w:.1f}",
            height=f"{h1:.1f}",
            rx="4",
            fill=V1_COLOR,
        )
        ET.SubElement(
            root,
            "rect",
            x=f"{x2:.1f}",
            y=f"{bottom - h2:.1f}",
            width=f"{bar_w:.1f}",
            height=f"{h2:.1f}",
            rx="4",
            fill=V2_COLOR,
        )

        _add_text(
            root, x1 + bar_w / 2.0, bottom - h1 - 8, f"{u1:.1f}%", size=12, color=MUTED, anchor="middle"
        )
        _add_text(
            root,
            x2 + bar_w / 2.0,
            bottom - h2 - 8,
            f"{u2:.1f}%",
            size=12,
            color=V2_COLOR,
            anchor="middle",
            weight="bold",
        )
        _add_text(root, cx, bottom + 24, label, size=13, color=INK, anchor="middle", weight="bold")
        _add_text(
            root,
            cx,
            bottom + 44,
            f"n̄: {n1:.1f} → {n2:.1f} bộ",
            size=12,
            color=MUTED,
            anchor="middle",
        )

    # Footer summary
    overall_u1 = statistics.mean(float(r1["utilization"]) * 100.0 for _, r1, _ in paired)
    overall_u2 = statistics.mean(float(r2["utilization"]) * 100.0 for _, _, r2 in paired)
    sum_n1 = sum(int(r1["n"]) for _, r1, _ in paired)
    sum_n2 = sum(int(r2["n"]) for _, _, r2 in paired)
    _add_text(
        root,
        60,
        height - 24,
        f"Tổng hợp ({n_total} file): Dùng vải TB {overall_u1:.2f}% → {overall_u2:.2f}% "
        f"({overall_u2 - overall_u1:+.2f} điểm %)  ·  Tổng số bộ: {sum_n1} → {sum_n2} ({sum_n2 - sum_n1:+d} bộ)",
        size=13,
        color=INK,
        weight="bold",
    )
    return ET.tostring(root, encoding="unicode")


def render_case_sets_svg(
    rows: Sequence[Dict[str, str]],
    *,
    title: str = "Đối chiếu số bộ hoàn chỉnh (n): MVP v1 vs MVP v2 vs Cận trên diện tích",
    subtitle: str = "15 bộ test phân tầng đại diện (Dev split)",
) -> str:
    """Render per-instance bar chart of n (v1 vs v2 vs n_max background bar)."""
    paired = _pair_rows(rows)
    if not paired:
        raise ValueError("Need paired v1 and v2 rows to render case comparison chart.")

    width, height = 1120, 560
    left, right, top, bottom = 78, 1070, 118, 455
    plot_w = right - left
    plot_h = bottom - top
    y_max = max(5, max(int(r2["n_max"]) for _, _, r2 in paired))
    y_max = int(((y_max + 4) // 5) * 5)

    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": f"0 0 {width} {height}",
            "width": str(width),
            "height": str(height),
            "font-family": "DejaVu Sans, Arial, sans-serif",
        },
    )
    ET.SubElement(root, "rect", width=str(width), height=str(height), fill=BG)
    _add_text(root, 55, 46, title, size=21, weight="bold")
    _add_text(root, 55, 72, subtitle, size=14, color=MUTED)

    ET.SubElement(root, "rect", x="580", y="82", width="16", height="16", rx="3", fill=NMAX_COLOR)
    _add_text(root, 604, 95, "Cận trên diện tích (n_max)", size=13, color=MUTED)
    ET.SubElement(root, "rect", x="780", y="82", width="16", height="16", rx="3", fill=V1_COLOR)
    _add_text(root, 804, 95, "MVP v1 (BLF)", size=13, color=INK)
    ET.SubElement(root, "rect", x="915", y="82", width="16", height="16", rx="3", fill=V2_COLOR)
    _add_text(root, 939, 95, "MVP v2 (AI+NFP+SA)", size=13, color=INK, weight="bold")

    steps = 5
    for i in range(steps + 1):
        val = y_max * i / steps
        y = bottom - (val / y_max) * plot_h
        ET.SubElement(
            root,
            "line",
            x1=str(left),
            y1=f"{y:.1f}",
            x2=str(right),
            y2=f"{y:.1f}",
            stroke=GRID if i > 0 else INK,
            **{"stroke-width": "1.2" if i == 0 else "1"},
        )
        _add_text(root, left - 10, y + 5, f"{val:.0f}", size=12, color=MUTED, anchor="end")

    slot_w = plot_w / len(paired)
    nmax_w = min(44.0, slot_w * 0.72)
    bar_w = nmax_w * 0.44

    for idx, (fname, r1, r2) in enumerate(paired):
        cx = left + (idx + 0.5) * slot_w
        n_max = int(r2["n_max"])
        n1 = int(r1["n"])
        n2 = int(r2["n"])

        h_max = (n_max / y_max) * plot_h
        h1 = (n1 / y_max) * plot_h
        h2 = (n2 / y_max) * plot_h

        ET.SubElement(
            root,
            "rect",
            x=f"{cx - nmax_w / 2.0:.1f}",
            y=f"{bottom - h_max:.1f}",
            width=f"{nmax_w:.1f}",
            height=f"{h_max:.1f}",
            rx="3",
            fill=NMAX_COLOR,
            **{"fill-opacity": "0.55"},
        )
        ET.SubElement(
            root,
            "rect",
            x=f"{cx - bar_w - 1.5:.1f}",
            y=f"{bottom - h1:.1f}",
            width=f"{bar_w:.1f}",
            height=f"{h1:.1f}",
            rx="2",
            fill=V1_COLOR,
        )
        ET.SubElement(
            root,
            "rect",
            x=f"{cx + 1.5:.1f}",
            y=f"{bottom - h2:.1f}",
            width=f"{bar_w:.1f}",
            height=f"{h2:.1f}",
            rx="2",
            fill=V2_COLOR,
        )
        _add_text(
            root,
            cx + 1.5 + bar_w / 2.0,
            bottom - h2 - 6,
            str(n2),
            size=11,
            color=V2_COLOR,
            anchor="middle",
            weight="bold",
        )
        short_id = Path(fname).stem.replace("set_", "")
        _add_text(root, cx, bottom + 22, short_id, size=11, color=INK, anchor="middle")
        _add_text(root, cx, bottom + 38, f"({n1}→{n2})", size=10, color=MUTED, anchor="middle")

    _add_text(
        root,
        55,
        height - 24,
        "Ghi chú: Thanh nền xám là cận trên diện tích n_max = ⌊(L × W) / A_bộ⌋ (chưa trừ khe cắt 1 mm và hình dạng mảnh).",
        size=12,
        color=MUTED,
    )
    return ET.tostring(root, encoding="unicode")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export B3 comparison SVG charts from CSVs.")
    parser.add_argument("--val-csv", type=Path, help="Paired v1/v2 CSV for Val split (100 files)")
    parser.add_argument("--dev-csv", type=Path, help="Paired v1/v2 CSV for Dev split (15 files)")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("outputs/b3_assets"),
        help="Destination directory for exported SVG charts",
    )
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    if args.val_csv is not None:
        val_rows = load_benchmark_csv(args.val_csv)
        svg_bands = render_band_comparison_svg(
            val_rows,
            subtitle=f"Phân theo 5 nhóm độ phức tạp trên tập Val ({len(_pair_rows(val_rows))} file)",
        )
        out_path = args.out_dir / "chart_val_v1_vs_v2_bands.svg"
        out_path.write_text(svg_bands, encoding="utf-8")
        print(f"Wrote {out_path}")

    if args.dev_csv is not None:
        dev_rows = load_benchmark_csv(args.dev_csv)
        svg_cases = render_case_sets_svg(
            dev_rows,
            subtitle=f"{len(_pair_rows(dev_rows))} bộ test phân tầng đại diện (Dev split)",
        )
        out_path = args.out_dir / "chart_dev_v1_vs_v2_sets.svg"
        out_path.write_text(svg_cases, encoding="utf-8")
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
