#!/usr/bin/env python3
"""Source-data-driven scientific chart builder with strict legend-to-data bijection.

Reads actual CSV/TSV/XLSX/JSON source files (never fabricates numbers or error bars)
and produces:
  - Editable vector SVG (svg.fonttype = 'none', selectable <text>)
  - Editable vector PDF (pdf.fonttype = 42, embedded TrueType fonts)
  - High-DPI PNG preview (default 300 DPI)
  - data_mapping.json (exact series -> color/marker -> summary statistics & source provenance)
"""

from __future__ import annotations

import argparse
from vector_heatmap import draw_heatmap, check_legend
import csv
import hashlib
import math
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


OKABE_ITO = [
    "#0072B2",
    "#E69F00",
    "#009E73",
    "#D55E00",
    "#CC79A7",
    "#56B4E9",
    "#333333",
    "#882255",
]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]


def load_rows(data_path: Path, sheet: Optional[str] = None) -> Tuple[List[str], List[Dict[str, Any]]]:
    ext = data_path.suffix.lower()
    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        with data_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, delimiter=delim)
            return list(reader.fieldnames or []), [dict(r) for r in reader]
    if ext == ".json":
        raw = json.loads(data_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            cols: List[str] = []
            for r in raw:
                if isinstance(r, dict):
                    for k in r:
                        if k not in cols:
                            cols.append(k)
            return cols, raw
        raise ValueError("JSON source data must be a list of row objects.")
    if ext in {".xlsx", ".xls"}:
        import pandas as pd  # type: ignore

        df = pd.read_excel(str(data_path), sheet_name=sheet or 0)
        return [str(c) for c in df.columns], df.astype(object).where(df.notna(), None).to_dict(orient="records")
    raise ValueError(f"Unsupported data format: {ext}")


def to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in {"na", "nan", "null", "none"}:
        return None
    try:
        return float(s) if math.isfinite(float(s)) else None
    except ValueError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an editable, source-bound scientific data chart.")
    parser.add_argument("--data", required=True, help="Source CSV/TSV/XLSX/JSON path")
    parser.add_argument("--chart-spec", required=True, help="Chart specification JSON path")
    parser.add_argument("--out-prefix", required=True, help="Output file prefix (creates .svg, .pdf, .png)")
    parser.add_argument("--out-mapping", default="", help="Output data_mapping.json path")
    parser.add_argument("--dpi", type=int, default=300, help="PNG export DPI (default: 300)")
    args = parser.parse_args()

    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore
    import numpy as np  # type: ignore

    data_path = Path(args.data)
    spec = json.loads(Path(args.chart_spec).read_text(encoding="utf-8"))
    columns, rows = load_rows(data_path, sheet=spec.get("sheet"))

    # Verify required columns exist in actual data (accept common alias keys)
    heatmap_info = None
    chart_type = str(spec.get("chart_type", "grouped_bar")).lower()
    x_col = spec.get("x_col") or spec.get("x")
    y_col = spec.get("y_col") or spec.get("y")
    group_col = spec.get("group_col") or spec.get("group") or spec.get("hue")
    err_col = spec.get("err_col") or spec.get("yerr") or spec.get("error_col")
    if (not x_col or not y_col) and not (chart_type == "heatmap" and spec.get("row_col")):
        raise KeyError(f"chart_spec must specify x_col/x and y_col/y. Available data columns: {columns}")

    for req_col in [x_col, y_col] + ([group_col] if group_col else []) + ([err_col] if err_col else []):
        if req_col and req_col not in columns:
            raise KeyError(
                f"Column '{req_col}' not found in {data_path}. Available columns: {columns}"
            )

    # Configure editable vector output
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["ps.fonttype"] = 42
    plt.rcParams["axes.unicode_minus"] = False
    font_list = spec.get(
        "font_sans",
        ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans", "Noto Sans CJK SC", "Microsoft YaHei"],
    )
    plt.rcParams["font.sans-serif"] = font_list

    width_mm = float(spec.get("width_mm", 174.0))
    height_mm = float(spec.get("height_mm", 105.0))
    fig, ax = plt.subplots(figsize=(width_mm / 25.4, height_mm / 25.4), constrained_layout=True)

    # Preserve source order of categories
    x_cats: List[str] = []
    for r in rows:
        xv = str(r.get(x_col, "")).strip()
        if xv and xv not in x_cats:
            x_cats.append(xv)

    if group_col:
        g_cats: List[str] = []
        for r in rows:
            gv = str(r.get(group_col, "")).strip()
            if gv and gv not in g_cats:
                g_cats.append(gv)
    else:
        g_cats = [spec.get("series_label", y_col)]

    # Explicit color map or deterministic Okabe-Ito assignment
    color_overrides = spec.get("color_map", {}) or {}
    color_map = {
        g: color_overrides.get(g, OKABE_ITO[i % len(OKABE_ITO)]) for i, g in enumerate(g_cats)
    }
    marker_map = {g: MARKERS[i % len(MARKERS)] for i, g in enumerate(g_cats)}

    # Organize values by (group, x)
    row_map = defaultdict(list)
    svg_to_data, data_to_svg, skipped_rows = {}, {}, []
    def bind_element(key, indices, payload):
        source_rows = indices if isinstance(indices,list) else [indices]
        svg_to_data[key] = dict(source_file=data_path.name, row_indices=source_rows, **payload)
        for i in source_rows:
            data_to_svg.setdefault(str(i),[]).append(key)
        return key
    def bind_bars(container, group, gi, means):
        for j,(category, rect) in enumerate(zip(x_cats,container)):
            refs = row_map[group,category]
            if refs:
                rect.set_gid(bind_element(f"bar-g{gi+1}-x{j+1}",refs,
                    dict(group=group,x=category,y=means[j],value_col=y_col)))
    grouped_vals: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    grouped_errs: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))

    for ri, r in enumerate(rows,1):
        xv = str(r.get(x_col, "")).strip()
        yv = to_float(r.get(y_col))
        if chart_type == "heatmap":
            continue
        if not xv or yv is None:
            skipped_rows.append({"row_index":ri,"reason":"Missing category or non-numeric value"})
            continue
        gv = str(r.get(group_col, "")).strip() if group_col else g_cats[0]
        row_map[gv,xv].append(ri)
        grouped_vals[gv][xv].append(yv)
        if err_col:
            ev = to_float(r.get(err_col))
            if ev is not None:
                grouped_errs[gv][xv].append(ev)

    if not row_map and chart_type != "heatmap":
        raise ValueError("No finite source values.")
    series_summary: List[Dict[str, Any]] = []

    if chart_type in {"bar", "grouped_bar"}:
        x_idx = np.arange(len(x_cats))
        n_groups = max(1, len(g_cats))
        bar_w = min(0.75 / n_groups, 0.36)
        offsets = (np.arange(n_groups) - (n_groups - 1) / 2.0) * bar_w

        for gi, g in enumerate(g_cats):
            means = []
            errs = []
            has_err = False
            n_points = 0
            for x in x_cats:
                vals = grouped_vals[g].get(x, [])
                n_points += len(vals)
                if vals:
                    means.append(float(np.mean(vals)))
                    if err_col and grouped_errs[g].get(x):
                        errs.append(float(np.mean(grouped_errs[g][x])))
                        has_err = True
                    elif len(vals) > 1:
                        errs.append(float(np.std(vals, ddof=1)))
                        has_err = True
                    else:
                        errs.append(0.0)
                else:
                    means.append(np.nan)
                    errs.append(0.0)

            container = ax.bar(
                x_idx + offsets[gi],
                means,
                width=bar_w * 0.92,
                color=color_map[g],
                edgecolor="#1E293B",
                linewidth=0.6,
                yerr=errs if has_err else None,
                capsize=3 if has_err else 0,
                error_kw={"elinewidth": 0.9, "ecolor": "#1E293B"} if has_err else None,
                label=g,
            )
            bind_bars(container,g,gi,means)
            series_summary.append(
                {
                    "series": g,
                    "color": color_map[g],
                    "marker": "bar",
                    "n_observations": n_points,
                    "x_values": x_cats,
                    "y_means": [None if np.isnan(m) else round(m, 6) for m in means],
                    "y_errors": [round(e, 6) for e in errs] if has_err else None,
                    "error_definition": f"source column '{err_col}'" if err_col else ("sample SD" if has_err else "none"),
                }
            )
        ax.set_xticks(x_idx)
        ax.set_xticklabels(x_cats, fontsize=8.5)

    elif chart_type == "stacked_bar":
        x_idx = np.arange(len(x_cats))
        positive, negative = np.zeros(len(x_cats)), np.zeros(len(x_cats))
        for gi,g in enumerate(g_cats):
            groups = [grouped_vals[g].get(x,[]) for x in x_cats]
            means = [float(np.mean(vs)) if vs else None for vs in groups]
            values = np.array([v if v is not None else np.nan for v in means])
            base = np.where(values < 0, negative, positive)
            container = ax.bar(x_idx, values, bottom=base, width=.58, color=color_map[g],
                               edgecolor="#1E293B", linewidth=.6,label=g)
            bind_bars(container,g,gi,means)
            positive += np.where(values>0,values,0)
            negative += np.where(values<0,values,0)
            series_summary.append(dict(series=g,color=color_map[g],marker="stacked_bar",
                n_observations=sum(map(len,groups)),x_values=x_cats,y_means=means))
        ax.set_xticks(x_idx)
        ax.set_xticklabels(x_cats, fontsize=8.5)

    elif chart_type == "box":
        # Boxplot with real individual observations overlaid (zero fabricated statistics)
        rng = np.random.default_rng(42)
        box_data = []
        box_labels = []
        box_colors = []
        for x in x_cats:
            for g in g_cats:
                vals = grouped_vals[g].get(x, [])
                if vals:
                    box_data.append(vals)
                    box_labels.append(f"{x}\n{g}" if len(g_cats) > 1 else x)
                    box_colors.append(color_map[g])
                    series_summary.append({"series": f"{x} | {g}" if len(g_cats) > 1 else x, "color": color_map[g], "marker": "box", "n_observations": len(vals), "median": round(float(np.median(vals)), 6)})
        bp = ax.boxplot(box_data, patch_artist=True, widths=0.52, showfliers=False, medianprops={"color": "#0F172A", "linewidth": 1.6})
        for patch, col in zip(bp["boxes"], box_colors):
            patch.set_facecolor(col)
            patch.set_alpha(0.55)
            patch.set_edgecolor("#1E293B")
        for bi, vals in enumerate(box_data, start=1):
            jitter = rng.uniform(-0.14, 0.14, size=len(vals))
            ax.scatter(np.full(len(vals), bi) + jitter, vals, color="#0F172A", s=22, alpha=0.8, zorder=3)
        ax.set_xticks(range(1, len(box_labels) + 1))
        ax.set_xticklabels(box_labels, fontsize=8.0)

    elif chart_type == "heatmap":
        heatmap_info = draw_heatmap(fig,ax,rows,columns,spec,x_col,y_col,group_col,
                                    bind_element,skipped_rows,8.5,9.5)
        for label in heatmap_info["rows"]:
            by_column={r["col_label"]:r["value"] for r in svg_to_data.values() if r["row_label"]==label}
            series_summary.append(dict(series=label,values=[by_column.get(x) for x in heatmap_info["columns"]]))

    elif chart_type == "line":
        # Support numeric or categorical x
        x_nums = [to_float(x) for x in x_cats]
        is_numeric_x = all(v is not None for v in x_nums)
        x_coords = [float(v) for v in x_nums] if is_numeric_x else list(range(len(x_cats)))

        for g in g_cats:
            ys = []
            errs = []
            has_err = False
            n_points = 0
            for x in x_cats:
                vals = grouped_vals[g].get(x, [])
                n_points += len(vals)
                if vals:
                    ys.append(float(np.mean(vals)))
                    if err_col and grouped_errs[g].get(x):
                        errs.append(float(np.mean(grouped_errs[g][x])))
                        has_err = True
                    elif len(vals) > 1:
                        errs.append(float(np.std(vals, ddof=1)))
                        has_err = True
                    else:
                        errs.append(0.0)
                else:
                    ys.append(np.nan)
                    errs.append(0.0)
            if has_err:
                ax.errorbar(
                    x_coords,
                    ys,
                    yerr=errs,
                    color=color_map[g],
                    marker=marker_map[g],
                    linewidth=1.8,
                    markersize=5.5,
                    capsize=3,
                    label=g,
                )
            else:
                ax.plot(
                    x_coords,
                    ys,
                    color=color_map[g],
                    marker=marker_map[g],
                    linewidth=1.8,
                    markersize=5.5,
                    label=g,
                )
            series_summary.append(
                {
                    "series": g,
                    "color": color_map[g],
                    "marker": marker_map[g],
                    "n_observations": n_points,
                    "x_values": x_cats,
                    "y_means": [None if np.isnan(m) else round(m, 6) for m in ys],
                    "y_errors": [round(e, 6) for e in errs] if has_err else None,
                }
            )
        if not is_numeric_x:
            ax.set_xticks(x_coords)
            ax.set_xticklabels(x_cats, fontsize=8.5)

    elif chart_type == "scatter":
        for g in g_cats:
            xs, ys = [], []
            for r in rows:
                gv = str(r.get(group_col, "")).strip() if group_col else g_cats[0]
                if gv != g:
                    continue
                xv = to_float(r.get(x_col))
                yv = to_float(r.get(y_col))
                if xv is not None and yv is not None:
                    xs.append(xv)
                    ys.append(yv)
            ax.scatter(
                xs,
                ys,
                color=color_map[g],
                marker=marker_map[g],
                s=38,
                edgecolors="#1E293B",
                linewidths=0.5,
                alpha=0.88,
                label=g,
            )
            series_summary.append(
                {
                    "series": g,
                    "color": color_map[g],
                    "marker": marker_map[g],
                    "n_observations": len(xs),
                }
            )
    else:
        raise ValueError(f"Unsupported chart_type '{chart_type}'. Use bar, grouped_bar, stacked_bar, box, heatmap, line, or scatter.")

    # Publication styling
    if chart_type != "heatmap":
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_linewidth(0.9)
        ax.spines["bottom"].set_linewidth(0.9)
        ax.grid(axis="y", linestyle="--", linewidth=0.5, alpha=0.35, color="#94A3B8")
        ax.set_axisbelow(True)

    if chart_type != "heatmap":
        x_unit = f" ({spec['x_unit']})" if spec.get("x_unit") else ""
        y_unit = f" ({spec['y_unit']})" if spec.get("y_unit") else ""
        ax.set_xlabel(f"{spec.get('x_label', x_col)}{x_unit}", fontsize=9.5, fontweight="bold")
        ax.set_ylabel(f"{spec.get('y_label', y_col)}{y_unit}", fontsize=9.5, fontweight="bold")
    if spec.get("title"):
        ax.set_title(str(spec["title"]), fontsize=11.0, fontweight="bold", pad=10)
    if spec.get("panel_label"):
        ax.text(
            -0.12,
            1.06,
            str(spec["panel_label"]),
            transform=ax.transAxes,
            fontsize=13,
            fontweight="bold",
            va="top",
            ha="left",
        )
    if spec.get("y_lim"):
        ax.set_ylim(spec["y_lim"])

    if chart_type not in {"box", "heatmap"} and (len(g_cats) > 1 or spec.get("show_legend", True)):
        ax.legend(
            title=spec.get("legend_title", group_col or ""),
            frameon=True,
            facecolor="#FFFFFF",
            edgecolor="#CBD5E1",
            fontsize=8.5,
            title_fontsize=8.5,
            loc=spec.get("legend_loc", "best"),
        )

    prefix = Path(args.out_prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    svg_path = prefix.with_suffix(".svg")
    pdf_path = prefix.with_suffix(".pdf")
    png_path = prefix.with_suffix(".png")

    fig.savefig(str(svg_path), format="svg")
    fig.savefig(str(pdf_path), format="pdf")
    fig.savefig(str(png_path), format="png", dpi=args.dpi)
    legend_ok = check_legend(ax,g_cats) if chart_type not in {"box","heatmap"} else None
    plt.close(fig)
    import xml.etree.ElementTree as ET
    from collections import Counter
    ids = Counter(e.get("id") for e in ET.parse(svg_path).iter())
    bad_ids = [k for k in svg_to_data if ids[k] != 1]
    if bad_ids:
        raise ValueError(f"Ambiguous or absent mapped SVG IDs: {bad_ids[:8]}")

    missing_cells = [{"x":x,"group":g} for x in x_cats for g in g_cats if not row_map.get((g,x))] if chart_type in {"bar","grouped_bar","stacked_bar"} else []
    mapping = {
        "missing_cells":missing_cells,
        "schema_version": "1.0.0",
        "source_data": str(data_path),
        "row_count": len(rows),
        "chart_type": chart_type,
        "axes": {
            "x_col": x_col,
            "x_label": spec.get("x_label", x_col),
            "x_unit": spec.get("x_unit"),
            "y_col": y_col,
            "y_label": spec.get("y_label", y_col),
            "y_unit": spec.get("y_unit"),
        },
        "legend_bijection_verified": legend_ok,
        "source_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "svg_to_data": svg_to_data, "data_to_svg": data_to_svg, "skipped_rows": skipped_rows,
        "heatmap": heatmap_info, "mapped_element_count": len(svg_to_data),
        "series_count": len(series_summary),
        "series": series_summary,
        "outputs": {
            "svg": str(svg_path),
            "pdf": str(pdf_path),
            "png": str(png_path),
            "dpi": args.dpi,
        },
    }
    if args.out_mapping:
        mpath = Path(args.out_mapping)
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(mapping, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
