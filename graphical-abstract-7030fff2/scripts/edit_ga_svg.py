#!/usr/bin/env python3
"""Source-preserving SVG DOM editor for Graphical Abstracts & scientific figures.

Preserves untouched XML layers, IDs, and external namespaces (xlink, inkscape, sodipodi,
rdf, cc, dc) while applying atomic edits and generating a verifiable change_log.json.

Supported operations:
  update_text (auto-resolves <target_id>-label in layer-edge-labels),
  replace_text, update_style, update_attr, add_node, add_edge, flip_edge_polarity,
  add_annotation, update_scale_bar, sync_legend, translate_element, remove_element,
  update_viewbox.
"""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


SVG_NS = "http://www.w3.org/2000/svg"
KNOWN_NAMESPACES = {
    "": SVG_NS,
    "xlink": "http://www.w3.org/1999/xlink",
    "inkscape": "http://www.inkscape.org/namespaces/inkscape",
    "sodipodi": "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd",
    "dc": "http://purl.org/dc/elements/1.1/",
    "cc": "http://creativecommons.org/ns#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
}
for _pfx, _uri in KNOWN_NAMESPACES.items():
    ET.register_namespace(_pfx, _uri)


def _q(tag: str) -> str:
    return f"{{{SVG_NS}}}{tag}"


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _find_by_id(root: ET.Element, target_id: str) -> Optional[ET.Element]:
    for elem in root.iter():
        if elem.attrib.get("id") == target_id:
            return elem
    return None


def _find_parent(root: ET.Element, child: ET.Element) -> Optional[ET.Element]:
    for elem in root.iter():
        if child in list(elem):
            return elem
    return None


def _get_text(elem: ET.Element) -> str:
    tspans = [c for c in elem if _local(c.tag) == "tspan"]
    if tspans:
        return "\n".join((t.text or "") for t in tspans)
    return "".join(elem.itertext())


def _set_text(elem: ET.Element, new_text: str) -> None:
    tspans = [c for c in elem if _local(c.tag) == "tspan"]
    lines = new_text.split("\n")
    if tspans and len(lines) == 1 and len(tspans) == 1:
        tspans[0].text = lines[0]
        return
    if tspans:
        x_val = tspans[0].attrib.get("x") or elem.attrib.get("x", "0")
        for c in list(elem):
            if _local(c.tag) == "tspan":
                elem.remove(c)
        elem.text = None
        for i, ln in enumerate(lines):
            ts = ET.SubElement(elem, _q("tspan"), {"x": x_val, "dy": "0" if i == 0 else "14"})
            ts.text = ln
    else:
        elem.text = new_text


def _ensure_layer(root: ET.Element, layer_id: str) -> ET.Element:
    found = _find_by_id(root, layer_id)
    if found is not None:
        return found
    return ET.SubElement(root, _q("g"), {"id": layer_id, "data-layer": layer_id.replace("layer-", "")})


def replace_endpoint(group, relation, stroke):
    """Update only an explicit local marker and path, leaving shared external defs alone."""
    from render_ga import load_presets, render_explicit_marker
    import math
    style = load_presets().get("relation_styles",{}).get(relation)
    if not style or style.get("marker_end") not in ("circle","arrow","open_arrow","tbar"):
        raise ValueError("No supported marker preset for "+relation)
    color = str(stroke or style["stroke"])
    kind = style["marker_end"]
    old = next((e for e in group if e.get("id","").endswith("-marker-end")), None)
    path = next((e for e in group if _local(e.tag)=="path"),None)
    if old is None or path is None or old.get("transform") or path.get("transform"):
        raise ValueError("No local path and explicit marker. Inspect external SVG before editing.")
    d = path.get("d","")
    if not re.fullmatch(r"[MLQC0-9+.,\s-]+",d):
        raise ValueError("Unsupported path for endpoint conversion")
    coords = list(re.finditer(r"[-+]?\d*\.?\d+",d))
    if len(coords)<4:
        raise ValueError("Incomplete path")
    x0,y0,x1,y1 = [float(t.group()) for t in coords[-4:]]
    dx,dy = x1-x0,y1-y0
    mag = math.hypot(dx,dy)
    if not mag:
        raise ValueError("Cannot infer edge direction")
    ux,uy = dx/mag,dy/mag
    if _local(old.tag)=="line":
        x = (float(old.attrib["x1"])+float(old.attrib["x2"]))/2
        y = (float(old.attrib["y1"])+float(old.attrib["y2"]))/2
    elif _local(old.tag)=="circle":
        x,y = float(old.attrib["cx"])+3.5*ux,float(old.attrib["cy"])+3.5*uy
    elif _local(old.tag)=="polygon":
        x,y = map(float,re.split(r"[,\s]+",old.attrib["points"].strip())[:2])
    else:
        raise ValueError("Unsupported marker geometry")
    margin = {"circle":0,"arrow":8,"open_arrow":8,"tbar":2.5}[kind]
    end_x,end_y = x-ux*margin,y-uy*margin
    if (end_x-x0)*ux+(end_y-y0)*uy<=0:
        raise ValueError("Not enough space for this marker")
    marker = ET.fromstring(render_explicit_marker(kind,x,y,ux,uy,color,old.get("id")))
    marker.tag = _q(marker.tag)
    marker.tail = old.tail
    for key,value in old.attrib.items():
        if key.startswith(("aria-","data-")):
            marker.set(key,value)
    group[list(group).index(old)] = marker
    path.set("d",d[:coords[-2].start()]+f"{end_x:.1f} {end_y:.1f}")
    path.set("stroke",color)
    path.set("stroke-width",str(style.get("width",2)))
    if style.get("dasharray","none")=="none":
        path.attrib.pop("stroke-dasharray",None)
    else:
        path.set("stroke-dasharray",style["dasharray"])
    group.set("data-relation-type",relation)
    return {"relation_type":relation,"stroke":color,"marker":kind,"path":path.get("d")}


def apply_edits(root: ET.Element, ops: List[Dict[str, Any]]) -> Dict[str, Any]:
    initial_ids: Set[str] = {e.attrib["id"] for e in root.iter() if e.attrib.get("id")}
    modified_ids: Set[str] = set()
    added_ids: Set[str] = set()
    removed_ids: Set[str] = set()
    records: List[Dict[str, Any]] = []

    for idx, op in enumerate(ops):
        action = str(op.get("op") or op.get("action") or "").strip().lower()
        rec: Dict[str, Any] = {"index": idx, "op": action, "status": "applied", "reason": op.get("reason", "")}

        if action == "update_text":
            tid = str(op.get("target_id") or "")
            target = _find_by_id(root, tid)
            if target is not None and _local(target.tag) != "text":
                inner = next((e for e in target.iter() if _local(e.tag) == "text"), None)
                target = inner if inner is not None else _find_by_id(root, f"{tid}-label")
            if target is None:
                target = _find_by_id(root, f"{tid}-label")
            if target is None or _local(target.tag) != "text":
                rec["status"] = "failed"
                rec["error"] = f"Text target '{tid}' not found."
            else:
                rec["target_id"] = target.attrib.get("id", tid)
                rec["before"] = _get_text(target)
                _set_text(target, str(op["new_text"]))
                rec["after"] = _get_text(target)
                if rec["target_id"]:
                    modified_ids.add(rec["target_id"])

        elif action == "replace_text":
            pat, repl = str(op.get("find", "")), str(op.get("replace", ""))
            use_regex = bool(op.get("regex", False))
            hits = []
            for elem in root.iter():
                if _local(elem.tag) == "text":
                    cur = _get_text(elem)
                    nxt = re.sub(pat, repl, cur) if use_regex else cur.replace(pat, repl)
                    if nxt != cur:
                        _set_text(elem, nxt)
                        hits.append({"id": elem.attrib.get("id"), "before": cur, "after": nxt})
                        if elem.attrib.get("id"):
                            modified_ids.add(elem.attrib["id"])
            if not hits:
                rec["status"] = "failed"
                rec["error"] = f"No <text> matched find={pat!r}."
            else:
                rec["before"] = [h["before"] for h in hits]
                rec["after"] = [h["after"] for h in hits]
                rec["matched_count"] = len(hits)

        elif action == "update_style":
            target = _find_by_id(root, str(op.get("target_id") or ""))
            if target is None:
                rec["status"] = "failed"
                rec["error"] = f"Element '{op.get('target_id')}' not found."
            else:
                updates = op.get("style") or {}
                if "style" in target.attrib:
                    smap = {p.split(":", 1)[0].strip(): p.split(":", 1)[1].strip() for p in target.attrib["style"].split(";") if ":" in p}
                    rec["before"] = {k: smap.get(k) for k in updates}
                    smap.update({k: str(v) for k, v in updates.items()})
                    target.attrib["style"] = "; ".join(f"{k}: {v}" for k, v in smap.items())
                else:
                    rec["before"] = {k: target.attrib.get(k) for k in updates}
                    for k, v in updates.items():
                        target.attrib[k] = str(v)
                rec["target_id"] = op["target_id"]
                rec["after"] = updates
                modified_ids.add(op["target_id"])

        elif action == "update_attr":
            target = _find_by_id(root, str(op.get("target_id") or ""))
            if target is None:
                rec["status"] = "failed"
                rec["error"] = f"Element '{op.get('target_id')}' not found."
            else:
                attrs = op.get("attrs") or {}
                rec["target_id"] = op["target_id"]
                rec["before"] = {k: target.attrib.get(k) for k in attrs}
                for k, v in attrs.items():
                    if v is None:
                        target.attrib.pop(k, None)
                    else:
                        target.attrib[k] = str(v)
                rec["after"] = {k: target.attrib.get(k) for k in attrs}
                modified_ids.add(op["target_id"])

        elif action == "add_node":
            layer = _ensure_layer(root, op.get("layer_id", "layer-nodes"))
            nid = op.get("id") or f"node-added-{idx + 1}"
            x, y = float(op.get("x", 60)), float(op.get("y", 60))
            w, h = float(op.get("width", 148)), float(op.get("height", 48))
            g = ET.SubElement(layer, _q("g"), {"id": nid, "data-entity-id": nid, "data-source-ref": json.dumps(op.get("source_ref"), ensure_ascii=False) if op.get("source_ref") else ""})
            ET.SubElement(g, _q("rect"), {"x": str(x), "y": str(y), "width": str(w), "height": str(h), "rx": "8", "ry": "8", "fill": str(op.get("fill", "#E0F2FE")), "stroke": str(op.get("stroke", "#0072B2")), "stroke-width": "1.6"})
            t = ET.SubElement(g, _q("text"), {"id": f"{nid}-label", "x": str(round(x + w / 2.0, 1)), "y": str(round(y + h / 2.0 + 4.0, 1)), "text-anchor": "middle", "font-family": "Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', sans-serif", "font-size": str(op.get("font_size", 11.4)), "font-weight": "700", "fill": "#0F172A"})
            t.text = str(op.get("label", nid))
            rec["target_id"] = nid
            rec["before"] = None
            rec["after"] = {"id": nid, "label": t.text, "x": x, "y": y}
            added_ids.add(nid)

        elif action == "add_edge":
            layer = _ensure_layer(root, op.get("layer_id", "layer-edges"))
            eid = op.get("id") or f"edge-added-{idx + 1}"
            x1, y1, x2, y2 = float(op.get("x1", 50)), float(op.get("y1", 50)), float(op.get("x2", 180)), float(op.get("y2", 50))
            rt = str(op.get("relation_type") or op.get("flow_type") or "causal").lower()
            is_neg = rt in {"inhibits", "suppresses", "feedback_negative"}
            col = str(op.get("stroke", "#D55E00" if is_neg else "#0072B2"))
            g = ET.SubElement(layer, _q("g"), {"id": eid, "data-relation-type": rt, "data-source-ref": json.dumps(op.get("source_ref"), ensure_ascii=False) if op.get("source_ref") else ""})
            dx, dy = x2 - x1, y2 - y1
            mag = (dx * dx + dy * dy) ** 0.5 or 1.0
            ux, uy, px, py = dx / mag, dy / mag, -dy / mag, dx / mag
            ET.SubElement(g, _q("path"), {"id": f"{eid}-path", "d": f"M {x1} {y1} L {round(x2 - ux * (2.5 if is_neg else 8.0), 1)} {round(y2 - uy * (2.5 if is_neg else 8.0), 1)}", "fill": "none", "stroke": col, "stroke-width": str(op.get("stroke_width", 2.0))})
            if is_neg:
                ET.SubElement(g, _q("line"), {"id": f"{eid}-marker-end", "x1": str(round(x2 + px * 7.2, 1)), "y1": str(round(y2 + py * 7.2, 1)), "x2": str(round(x2 - px * 7.2, 1)), "y2": str(round(y2 - py * 7.2, 1)), "stroke": col, "stroke-width": "2.6", "stroke-linecap": "round"})
            else:
                bx, by = x2 - ux * 10.0, y2 - uy * 10.0
                ET.SubElement(g, _q("polygon"), {"id": f"{eid}-marker-end", "points": f"{x2},{y2} {round(bx + px * 4.4, 1)},{round(by + py * 4.4, 1)} {round(bx - px * 4.4, 1)},{round(by - py * 4.4, 1)}", "fill": col})
            rec["target_id"] = eid
            rec["before"] = None
            rec["after"] = {"id": eid, "relation_type": rt}
            added_ids.add(eid)

        elif action in {"flip_edge_polarity"}:
            target = _find_by_id(root,str(op.get("target_id") or ""))
            rec["target_id"] = op.get("target_id")
            relation = str(op.get("new_relation_type") or op.get("new_flow_type") or ("inhibits" if action=="flip_edge_polarity" else "material")).lower()
            if target is None:
                rec.update(status="failed",error="Edge not found")
            else:
                path_el = next((e for e in target if _local(e.tag)=="path"),None)
                rec["before"] = {"relation_type":target.get("data-relation-type"), "path":path_el.get("d") if path_el is not None else None,
                                 "stroke":path_el.get("stroke") if path_el is not None else None}
                try:
                    rec["after"] = replace_endpoint(target,relation,op.get("stroke"))
                    modified_ids.add(target.get("id"))
                except (KeyError,ValueError,ET.ParseError) as exc:
                    rec.update(status="failed",error=str(exc))

        elif action == "update_scale_bar":
            lbl_el = _find_by_id(root, "scale-bar-label")
            if lbl_el is None:
                rec["status"] = "failed"
                rec["error"] = "scale-bar-label not found."
            else:
                rec["target_id"] = "scale-bar-label"
                rec["before"] = _get_text(lbl_el)
                _set_text(lbl_el, str(op["new_label"]))
                rec["after"] = _get_text(lbl_el)
                modified_ids.add("scale-bar-label")

        elif action == "add_annotation":
            layer = _ensure_layer(root, op.get("layer_id", "layer-annotations"))
            aid = op.get("id") or f"ann-added-{idx + 1}"
            el = ET.SubElement(
                layer,
                _q("text"),
                {
                    "id": aid,
                    "x": str(op.get("x", 34)),
                    "y": str(op.get("y", 24)),
                    "font-family": "Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', sans-serif",
                    "font-size": str(op.get("font_size", 9.5)),
                    "fill": str(op.get("fill", "#334155")),
                    "data-source-ref": json.dumps(op.get("source_ref"), ensure_ascii=False) if op.get("source_ref") else "",
                },
            )
            el.text = str(op.get("text", ""))
            rec["target_id"] = aid
            rec["before"] = None
            rec["after"] = {"id": aid, "text": el.text}
            added_ids.add(aid)

        elif action == "sync_legend":
            layer = _find_by_id(root, op.get("layer_id", "layer-legend"))
            if layer is None:
                rec["status"] = "failed"
                rec["error"] = "layer-legend not found."
            else:
                before_l, after_l = [], []
                for iu in op.get("items") or []:
                    node = _find_by_id(layer, iu["target_id"]) if iu.get("target_id") else None
                    if node is None and iu.get("match_label"):
                        for g in list(layer):
                            te = next((e for e in g.iter() if _local(e.tag) == "text"), None)
                            if te is not None and _get_text(te) == iu["match_label"]:
                                node = g
                                break
                    if node is not None:
                        te = next((e for e in node.iter() if _local(e.tag) == "text"), None)
                        sw = next((e for e in node.iter() if _local(e.tag) in {"rect", "line", "circle"}), None)
                        before_l.append({"id": node.attrib.get("id"), "label": _get_text(te) if te is not None else None})
                        if te is not None and "new_label" in iu:
                            _set_text(te, str(iu["new_label"]))
                        if sw is not None:
                            if "fill" in iu:
                                sw.attrib["fill"] = str(iu["fill"])
                            if "stroke" in iu:
                                sw.attrib["stroke"] = str(iu["stroke"])
                        after_l.append({"id": node.attrib.get("id"), "label": _get_text(te) if te is not None else None})
                        if node.attrib.get("id"):
                            modified_ids.add(node.attrib["id"])
                rec["before"], rec["after"] = before_l, after_l

        elif action == "translate_element":
            target = _find_by_id(root, str(op.get("target_id") or ""))
            if target is None:
                rec["status"] = "failed"
                rec["error"] = f"Element '{op.get('target_id')}' not found."
            else:
                before = target.attrib.get("transform", "")
                new_t = f"{before} translate({float(op.get('dx', 0))},{float(op.get('dy', 0))})".strip()
                target.attrib["transform"] = new_t
                rec["target_id"] = op["target_id"]
                rec["before"], rec["after"] = before, new_t
                modified_ids.add(op["target_id"])

        elif action == "remove_element":
            target = _find_by_id(root, str(op.get("target_id") or ""))
            parent = _find_parent(root, target) if target is not None else None
            if target is None or parent is None:
                rec["status"] = "failed"
                rec["error"] = f"Cannot remove '{op.get('target_id')}'."
            else:
                rec["target_id"] = op["target_id"]
                rec["before"] = ET.tostring(target, encoding="unicode")[:400]
                rec["after"] = None
                parent.remove(target)
                removed_ids.add(op["target_id"])

        elif action == "update_viewbox":
            rec["target_id"] = "svg-root"
            rec["before"] = {k: root.attrib.get(k) for k in ("viewBox", "width", "height")}
            for k in ("viewBox", "width", "height"):
                if op.get(k):
                    root.attrib[k] = str(op[k])
            rec["after"] = {k: root.attrib.get(k) for k in ("viewBox", "width", "height")}
        else:
            rec["status"] = "failed"
            rec["error"] = f"Unsupported op '{action}'."

        records.append(rec)

    final_ids = {e.attrib["id"] for e in root.iter() if e.attrib.get("id")}
    preserved = sorted((initial_ids & final_ids) - modified_ids)
    return {
        "schema_version": "1.0.0",
        "source_preserving": True,
        "summary": {
            "total_operations": len(ops),
            "applied": sum(1 for r in records if r["status"] == "applied"),
            "failed": sum(1 for r in records if r["status"] == "failed"),
            "preserved_id_count": len(preserved),
            "modified_id_count": len(modified_ids),
            "added_id_count": len(added_ids),
            "removed_id_count": len(removed_ids),
        },
        "modified_ids": sorted(modified_ids),
        "added_ids": sorted(added_ids),
        "removed_ids": sorted(removed_ids),
        "operations": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply source-preserving edits to a Graphical Abstract SVG.")
    parser.add_argument("--input-svg", required=True)
    parser.add_argument("--ops", required=True)
    parser.add_argument("--out-svg", required=True)
    parser.add_argument("--out-changelog", required=True)
    args = parser.parse_args()

    tree = ET.parse(args.input_svg)
    root = tree.getroot()
    raw_ops = json.loads(Path(args.ops).read_text(encoding="utf-8-sig"))
    ops = raw_ops["operations"] if isinstance(raw_ops, dict) and "operations" in raw_ops else raw_ops
    changelog = apply_edits(root, ops)
    changelog["input_svg"] = args.input_svg
    changelog["output_svg"] = args.out_svg

    Path(args.out_svg).parent.mkdir(parents=True, exist_ok=True)
    tree.write(args.out_svg, encoding="utf-8", xml_declaration=True)
    Path(args.out_changelog).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_changelog).write_text(json.dumps(changelog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(changelog["summary"], ensure_ascii=False, indent=2))
    return 0 if changelog["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
