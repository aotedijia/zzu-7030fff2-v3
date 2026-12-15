#!/usr/bin/env python3
"""Deterministic validator for Graphical Abstract intermediate specs (ga_spec.json).

Checks:
  - Structural integrity (fatal errors): non-empty nodes, unique panel/node/edge IDs,
    zero dangling edges, valid embedded bar targets & numeric values.
  - Narrative & scientific integrity (non-blocking warnings unless --strict):
    4-element Problem->Method->Results->Conclusion coverage (for four_stage),
    source_ref traceability, legend presence, on-figure label conciseness, overcrowding guard.
  - Optional --source-data + --category-col: 1-to-1 bijection check between source data
    categories and legend / embedded bar labels.
"""

from __future__ import annotations

import argparse
import csv
import math
import hashlib
from collections import Counter
from render_ga import sanitize_id, OKABE_ITO
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


VALID_RELATIONS: Set[str] = {
    "causal", "activates", "leads_to", "transforms", "converts",
    "phosphorylates", "translocates", "transcribes", "binds",
    "inhibits", "suppresses", "feedback_positive", "feedback_negative",
    "energy", "signal", "indirect", "compares", "unconfirmed",
}


def has_source_ref(item: Dict[str, Any]) -> bool:
    ref = item.get("source_ref")
    if isinstance(ref, str):
        return bool(ref.strip())
    if isinstance(ref, dict):
        return any(bool(str(v).strip()) for v in ref.values() if v is not None)
    if isinstance(ref, list):
        return len(ref) > 0
    return False


def load_source_table(data_path: Path, category_col: str, value_col: str = "") -> Tuple[Optional[List[str]], Dict[str, float]]:
    if not data_path.exists():
        return None, {}
    suf = data_path.suffix.lower()
    cats: List[str] = []
    vals: Dict[str, float] = {}
    rows: List[Dict[str, Any]] = []
    if suf in {".csv", ".tsv"}:
        delim = "\t" if suf == ".tsv" else ","
        with data_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter=delim)
            if not reader.fieldnames or category_col not in reader.fieldnames:
                return None, {}
            rows = list(reader)
    elif suf == ".json":
        obj = json.loads(data_path.read_text(encoding="utf-8-sig"))
        raw_rows = obj if isinstance(obj, list) else obj.get("rows", obj.get("data", []))
        if isinstance(raw_rows, list):
            rows = [r for r in raw_rows if isinstance(r, dict)]
    else:
        return None, {}

    for row in rows:
        cat = str(row.get(category_col) or "").strip()
        if cat:
            if cat not in cats:
                cats.append(cat)
            if value_col and value_col in row and row.get(value_col) not in (None, ""):
                try:
                    vals[cat] = float(row[value_col])
                except (ValueError, TypeError):
                    pass
    return (cats if cats else None), vals


def validate_ga(
    spec: Dict[str, Any],
    source_data_path: Optional[Path] = None,
    category_col: str = "",
    value_col: str = "",
    error_col: str = "",
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not str(spec.get("title") or "").strip():
        warnings.append("Missing top-level 'title'; add a concise headline for the Graphical Abstract.")

    panels = spec.get("panels") or spec.get("stages") or spec.get("compartments") or []
    nodes = spec.get("nodes") or spec.get("entities") or []
    edges = spec.get("edges") or spec.get("relations") or []
    bars = spec.get("embedded_bars") or []
    legend = spec.get("legend") or []
    uncertainties = spec.get("uncertainties") or []

    uncertain_ids: Set[str] = {
        str(u.get("element_id")) for u in uncertainties if isinstance(u, dict) and u.get("element_id")
    }

    if not isinstance(nodes, list) or (len(nodes) == 0 and len(bars) == 0):
        errors.append("Spec must define at least one node in 'nodes' (or data items in 'embedded_bars').")

    # 1. Panels / Stages / Compartments
    panel_ids: Set[str] = set()
    panel_roles: Set[str] = set()
    for p in panels:
        pid = str(p.get("id") or "").strip()
        if not pid:
            errors.append("Panel/stage missing required 'id'.")
            continue
        if pid in panel_ids:
            errors.append(f"Duplicate panel id: '{pid}'.")
        panel_ids.add(pid)
        role = str(p.get("role") or "default").strip().lower()
        panel_roles.add(role)

    layout_mode = str((spec.get("layout") or {}).get("mode") or "four_stage").strip().lower()
    if layout_mode == "four_stage":
        expected = {"problem", "method", "results", "conclusion"}
        present = {r if r != "mechanism" else "method" for r in panel_roles}
        missing_roles = sorted(expected - present)
        if missing_roles:
            warnings.append(
                f"four_stage layout is missing narrative roles {missing_roles}; ensure Problem->Method->Results->Conclusion coverage or switch layout.mode."
            )

    # 2. Nodes / Entities
    node_ids: Set[str] = set()
    sourced_nodes = 0
    long_labels: List[str] = []
    for n in nodes:
        nid = str(n.get("id") or "").strip()
        if not nid:
            errors.append("Node missing required 'id'.")
            continue
        if nid in node_ids:
            errors.append(f"Duplicate node id: '{nid}'.")
        node_ids.add(nid)

        lbl = str(n.get("label") or "").strip()
        if not lbl:
            errors.append(f"Node '{nid}' missing non-empty 'label'.")
        elif len(lbl) > 48:
            long_labels.append(nid)

        pref = n.get("panel") or n.get("stage") or n.get("compartment")
        if pref and panel_ids and pref not in panel_ids:
            errors.append(f"Node '{nid}' references unknown panel '{pref}'.")

        if has_source_ref(n):
            sourced_nodes += 1
        elif nid not in uncertain_ids:
            warnings.append(f"Node '{nid}' ('{lbl}') lacks source_ref and is not logged in uncertainties.")

    if long_labels:
        warnings.append(
            f"Verbose on-figure labels (>48 chars) on nodes {long_labels}; move explanatory prose to 'annotations' (caption-only)."
        )

    # 3. Edges / Relations
    edge_ids: Set[str] = set()
    all_endpoints = node_ids | panel_ids
    sourced_edges = 0
    for idx, e in enumerate(edges):
        eid = str(e.get("id") or f"e{idx + 1}")
        if eid in edge_ids:
            errors.append(f"Duplicate edge id: '{eid}'.")
        edge_ids.add(eid)

        src, tgt = e.get("source"), e.get("target")
        if src not in all_endpoints:
            errors.append(f"Dangling edge '{eid}': unknown source '{src}'.")
        if tgt not in all_endpoints:
            errors.append(f"Dangling edge '{eid}': unknown target '{tgt}'.")

        rt = str(e.get("relation_type") or e.get("flow_type") or "causal").strip().lower()
        if rt not in VALID_RELATIONS:
            warnings.append(f"Edge '{eid}' uses non-standard relation_type '{rt}'. Standard: {sorted(VALID_RELATIONS)}.")
        if rt == "unconfirmed" and eid not in uncertain_ids:
            warnings.append(f"Unconfirmed edge '{eid}' should be documented in 'uncertainties'.")

        if has_source_ref(e):
            sourced_edges += 1
        elif eid not in uncertain_ids:
            warnings.append(f"Edge '{eid}' ({src}->{tgt}) lacks source_ref and is not logged in uncertainties.")

    # 4. Embedded Quantitative Bars
    sourced_bars = 0
    bar_labels: List[str] = []
    for bidx, bg in enumerate(bars):
        bid = str(bg.get("id") or f"bar_group_{bidx + 1}")
        pref = bg.get("panel")
        if pref and panel_ids and pref not in panel_ids:
            errors.append(f"Embedded bar group '{bid}' references unknown panel '{pref}'.")
        items = bg.get("items") or []
        if not items:
            errors.append(f"Embedded bar group '{bid}' has empty 'items'.")
        for it in items:
            ilbl = str(it.get("label") or "").strip()
            if ilbl:
                bar_labels.append(ilbl)
            val = it.get("value")
            if not ilbl:
                errors.append(f"Bar group {bid} contains an empty category.")
            if not isinstance(val, (int, float)) or isinstance(val,bool) or not math.isfinite(val):
                errors.append(f"Embedded bar '{ilbl}' in '{bid}' has non-numeric value={val!r}.")
            err = it.get("error",0)
            if not isinstance(err,(int,float)) or not math.isfinite(err) or err<0:
                errors.append(f"Invalid uncertainty on {ilbl}.")
            cap=bg.get("max_value")
            if isinstance(cap,(int,float)) and isinstance(val,(int,float)) and isinstance(err,(int,float)):
                if cap<=0 or cap+1e-9<abs(val)+err:
                    errors.append(f"Bar scale clips {ilbl} or its error interval.")
        if has_source_ref(bg):
            sourced_bars += 1
        elif bid not in uncertain_ids:
            warnings.append(f"Embedded bar group '{bid}' lacks source_ref.")

    # 5. Legend, Overcrowding & Optional Source-Data Bijection
    if not legend and (len(edges) > 0 or len(bars) > 0):
        warnings.append("No legend entries defined; include a legend explaining arrows, colors, or series.")

    edge_density = round(len(edges) / max(1, len(nodes)), 2)
    overcrowded = len(nodes) > 22 or edge_density > 2.2
    if overcrowded:
        warnings.append(
            f"Overcrowding risk: {len(nodes)} nodes and {len(edges)} edges (density={edge_density}). Trim secondary details into caption annotations."
        )

    data_sync: Optional[Dict[str, Any]] = None
    if spec.get("scale_bar") and not has_source_ref(spec["scale_bar"]):
        warnings.append("Scale bar lacks source_ref. Confirm calibration and image region.")
    if (value_col or error_col or category_col) and not (source_data_path and category_col):
        errors.append("Source checks need --source-data and --category-col together.")
    if source_data_path and not category_col:
        errors.append("Supply the category column for the source table.")
    if source_data_path and category_col:
        cats, src_vals = load_source_table(source_data_path, category_col, value_col=value_col)
        if cats is None:
            errors.append(f"Could not read category column '{category_col}' from '{source_data_path}'.")
        else:
            data_legend=[it for it in legend if isinstance(it,dict)
                         and (it.get("kind","").lower() in {"series","category","bar"} or it.get("data_category"))]
            if not data_legend:
                data_legend=[it for it in legend if isinstance(it,dict) and it.get("kind")=="node"]
            def key(it):
                return str(it.get("data_category") or it.get("label") or "").strip()
            legend_by_name={key(it):it for it in data_legend}
            leg_cats=[key(it) for it in data_legend]
            if len(leg_cats)!=len(set(leg_cats)):
                errors.append("Duplicate data legend categories.")
            missing=[k for k in cats if k not in (leg_cats or bar_labels)]
            extra=[k for k in (leg_cats or bar_labels) if k not in cats]
            if missing:
                errors.append(f"Source data categories missing from Graphical Abstract legend/bars: {missing}")
            if extra:
                errors.append(f"Graphical Abstract legend/bars contain categories absent from source data: {extra}")
            table_path=source_data_path
            if table_path.suffix.lower()==".json":
                obj=json.loads(table_path.read_text(encoding="utf-8-sig"))
                rows=obj if isinstance(obj,list) else obj.get("rows",obj.get("data",[]))
            else:
                with table_path.open(encoding="utf-8-sig",newline="") as f:
                    rows=list(csv.DictReader(f,delimiter="\t" if table_path.suffix.lower()==".tsv" else ","))
            refs={}
            for n,r in enumerate(rows,1):
                k=str(r.get(category_col,"")).strip()
                if not k or k=="None":
                    errors.append(f"Missing category at record {n}.")
                refs.setdefault(k,[]).append(n)
            if (error_col or value_col) and not bars:
                errors.append("Numeric check requested without embedded bars.")
            if error_col or value_col:
                for col in filter(None,(value_col,error_col)):
                    if not any(col in r for r in rows):
                        errors.append(f"Missing numeric source column {col!r}.")
                if any(len(ids)>1 for ids in refs.values()):
                    errors.append("Ambiguous repeated categories. Supply a documented summary table.")
            svg_to_data, data_to_svg, value_mismatches = {},{},[]
            for gi,bg in enumerate(bars,1):
                items=bg.get("items",[])
                bid=bg.get("id") or f"bars_{gi}"
                if Counter(map(key,items))!=Counter(cats):
                    errors.append(f"{bid}: expected one bar per source category. Check missing, extra or duplicate bars.")
                for index,item in enumerate(items):
                    label=key(item)
                    if label not in refs:
                        continue
                    ids=refs[label]
                    sid=f"data-{sanitize_id(bid)}-bar-{index+1}"
                    if sid in svg_to_data:
                        errors.append(f"Duplicate SVG ID {sid}.")
                    svg_to_data[sid]={"category":label,"rows":ids,"value_col":value_col,"error_col":error_col}
                    for n in ids:
                        data_to_svg.setdefault(str(n),[]).append(sid)
                    lg=legend_by_name.get(label)
                    if lg:
                        declared=lg.get("color") or lg.get("fill")
                        actual=item.get("color") or ("#D55E00" if isinstance(item.get("value"),(int,float)) and item["value"]<0 else OKABE_ITO[index%len(OKABE_ITO)])
                        if declared and actual.lower()!=declared.lower():
                            errors.append(f"Legend and bar colors differ for {label!r}.")
                        elif not declared:
                            warnings.append(f"Confirm inferred legend color for {label!r}.")
                    for field,col in (("value",value_col),("error",error_col)):
                        if not col or len(ids)!=1:
                            continue
                        try:
                            expected=float(rows[ids[0]-1][col])
                            actual_value=float(item[field])
                            if not math.isfinite(expected) or not math.isfinite(actual_value):
                                raise ValueError()
                        except (ValueError,KeyError,TypeError):
                            errors.append(f"Missing or invalid {col} or {field} for {label}.")
                            continue
                        if not math.isclose(expected,actual_value,rel_tol=1e-12,abs_tol=0):
                            errors.append(f"Numeric value mismatch for {label!r}: {field} is {actual_value}, source {col!r} is {expected}.")
                            value_mismatches.append({"category":label,"field":field,"source_value":expected,"figure_value":actual_value})
            data_sync=dict(source_file=table_path.name,source_sha256=hashlib.sha256(table_path.read_bytes()).hexdigest(),
                           source_categories=cats,figure_categories=leg_cats or bar_labels,missing_in_figure=missing,
                           extra_in_figure=extra,value_col_checked=value_col or None,error_col_checked=error_col or None,
                           value_mismatches=value_mismatches,svg_to_data=svg_to_data,data_to_svg=data_to_svg)

    node_cov = round(sourced_nodes / len(nodes), 4) if nodes else 1.0
    edge_cov = round(sourced_edges / len(edges), 4) if edges else 1.0
    status = "FAIL" if errors else ("PASS_WITH_WARNINGS" if warnings else "PASS")

    return {
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "review_required": [w for w in warnings if "source_ref" in w or "inferred legend" in w],
        "metrics": {
            "layout_mode": layout_mode,
            "panel_count": len(panels),
            "panel_roles": sorted(panel_roles),
            "node_count": len(nodes),
            "edge_count": len(edges),
            "embedded_bar_groups": len(bars),
            "edge_density": edge_density,
            "overcrowded": overcrowded,
            "node_source_coverage": node_cov,
            "edge_source_coverage": edge_cov,
            "has_scale_bar": bool(spec.get("scale_bar")),
        },
        "data_legend_sync": data_sync,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Graphical Abstract ga_spec.json.")
    parser.add_argument("--spec", required=True, help="Path to ga_spec.json")
    parser.add_argument("--source-data", default="", help="Optional CSV/TSV/JSON source data for category/value verification")
    parser.add_argument("--category-col", default="", help="Category column name in --source-data")
    parser.add_argument("--value-col", default="", help="Optional numeric column in --source-data to verify embedded_bars values")
    parser.add_argument("--error-col", default="",help="Source column for supplied uncertainty magnitudes")
    parser.add_argument("--out", default="", help="Optional validation JSON output path")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on warnings too")
    args = parser.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
    report = validate_ga(
        spec,
        source_data_path=Path(args.source_data) if args.source_data else None,
        category_col=args.category_col,
        value_col=args.value_col, error_col=args.error_col,
    )
    if args.out:
        p = Path(args.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] == "FAIL":
        return 1
    if args.strict and report["status"] == "PASS_WITH_WARNINGS":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
