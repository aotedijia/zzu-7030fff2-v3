#!/usr/bin/env python3
"""End-to-end automated verification suite for editable-graphical-abstract Skill.

Verifies:
  1. Harbor package constraints (<=50 UTF-8 text files, <=500KB/file, <=2MB total, no symlinks, valid YAML frontmatter).
  2. Mode A1: 4-stage Graphical Abstract (Problem->Method->Results->Conclusion) w/ embedded mini-bars,
     scale bar, --source-data category bijection, PDF/PNG/LZW TIFF export & 13-point audit incl. grayscale_contrast_sanity.
  3. Mode A2: Biological spatial compartment Graphical Abstract (figure03 readiness: extracellular->membrane->cytoplasm->nucleus).
  4. Mode B: Source-preserving SVG edit (edge-label fallback update_text, update_scale_bar, sync_legend,
     add_node, add_edge, flip_edge_polarity) + external Inkscape namespace preservation check.
  5. Mode C: Source-data-driven companion chart (SVG + PDF + 300 DPI PNG).
  6. Mode D: Lossless multi-panel vector composition (GA + chart) + journal-width audit.
  7. Contract-safe result.json + exception guards (dangling edge, source-data category mismatch, overcrowding warning).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
EXAMPLE = SKILL_ROOT / "examples" / "minimal_ga_example"


def run_py(script: str, args: list[str], expect_ok: bool = True) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"Failed ({proc.returncode}): {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    if not expect_ok and proc.returncode == 0:
        raise AssertionError(f"Expected non-zero exit for: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}")
    return proc


def test_package_constraints() -> None:
    files = [p for p in SKILL_ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".git" not in p.parts]
    assert len(files) <= 50, f"Too many files: {len(files)}"
    total = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink found: {f}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {f}"
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024, f"Total > 2MB: {total}"
    sm = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert sm.startswith("---\n") and "name:" in sm[:500] and "description:" in sm[:500]
    print(f"[PASS] Package constraints ({len(files)} UTF-8 text files, {total / 1024:.1f} KB total)")


def check_export(report):
    # Preserve every existing check, except that small type must be reported in physical points.
    pdf = report["checks"]["pdf_vector_sanity"]
    assert pdf["minimum_font_pt"] > 0
    small = pdf["below_preset"] > 0
    for key, check in report["checks"].items():
        expected = "WARN" if key=="font_compliance" and small else "PASS"
        assert check["status"] == expected, (key, check, expected)
    assert report["overall_status"] == ("PASS_WITH_WARNINGS" if small else "PASS")
    print(f"[PDF] {pdf['minimum_font_pt']} pt minimum, {pdf['below_preset']} spans below preset.")
    return True


def test_end_to_end() -> None:
    with tempfile.TemporaryDirectory() as td:
        work, out, inp = Path(td) / "work", Path(td) / "output", Path(td) / "input"
        work.mkdir()
        out.mkdir()
        inp.mkdir()

        case_json = inp / "case.json"
        case_json.write_text(
            json.dumps(
                {
                    "case_id": "SELFTEST-GA-001",
                    "output_contract": ["case_id", "status", "editable_source", "exports", "provenance_and_changes", "uncertainties"],
                }
            ),
            encoding="utf-8",
        )

        # Probe & source extraction
        run_py("env_and_input_probe.py", ["--input-dir", str(inp), "--out", str(work / "probe.json")])
        run_py("source_extractor.py", ["--file", str(EXAMPLE / "sample_paper_summary.md"), "--out", str(work / "ext_md.json")])

        # Mode A1: Validate w/ source CSV category + numeric value verification -> Render -> Export -> 13-point Audit
        run_py(
            "validate_ga.py",
            [
                "--spec", str(EXAMPLE / "sample_ga_spec.json"),
                "--source-data", str(EXAMPLE / "sample_results_data.csv"),
                "--category-col", "group",
                "--value-col", "fouling_reduction_pct",
                "--strict",
                "--out", str(work / "val.json"),
            ],
        )
        svg_a = out / "graphical_abstract.svg"
        run_py(
            "render_ga.py",
            [
                "--spec", str(EXAMPLE / "sample_ga_spec.json"),
                "--out-svg", str(svg_a),
                "--out-provenance", str(out / "provenance_map.json"),
                "--out-layout", str(work / "layout.json"),
            ],
        )
        layout = json.loads((work / "layout.json").read_text(encoding="utf-8"))
        assert layout["overlap_free"] is True
        svg_txt = svg_a.read_text(encoding="utf-8")
        assert 'id="layer-data-visuals"' in svg_txt and 'id="scale-bar"' in svg_txt and 'id="stage-chevron-1"' in svg_txt

        run_py(
            "export_and_audit.py",
            [
                "--svg", str(svg_a),
                "--out-pdf", str(out / "graphical_abstract.pdf"),
                "--out-png", str(out / "graphical_abstract.png"),
                "--out-tiff", str(out / "graphical_abstract.tiff"),
                "--preset", "elsevier_ga",
                "--out-audit", str(out / "export_audit.json"),
            ],
        )
        audit = json.loads((out / "export_audit.json").read_text(encoding="utf-8"))
        assert check_export(audit), f"Audit failed: {audit}"
        assert audit["checks"]["pdf_vector_sanity"]["within_journal_bounds"] is True
        assert audit["checks"]["grayscale_contrast_sanity"]["status"] == "PASS"
        assert (out / "graphical_abstract.tiff").exists() and (out / "graphical_abstract.tiff").stat().st_size > 1000
        print(
            f"[PASS] Mode A1: 4-stage GA + embedded bars + scale bar ({audit['checks']['pdf_vector_sanity']['width_mm']}mm) "
            f"+ 13-point audit (grayscale_contrast=PASS)"
        )

        # Mode A2: Biological compartment GA (figure03 primary biological case readiness)
        bio_spec = {
            "title": "Primary Biological Signaling Summary (Compartment Mode Test)",
            "journal_preset": "nature_double",
            "layout": {"mode": "compartment"},
            "panels": [
                {"id": "ext", "role": "extracellular", "title": "Extracellular Space", "source_ref": "bio.pdf"},
                {"id": "mem", "role": "membrane", "title": "Plasma Membrane", "source_ref": "bio.pdf"},
                {"id": "cyt", "role": "cytoplasm", "title": "Cytoplasm", "source_ref": "bio.pdf"},
                {"id": "nuc", "role": "nucleus", "title": "Nucleus", "source_ref": "bio.pdf"},
            ],
            "nodes": [
                {"id": "lig", "panel": "ext", "label": "Growth Factor", "entity_type": "ligand", "source_ref": "bio.pdf"},
                {"id": "rec", "panel": "mem", "label": "RTK Receptor", "entity_type": "receptor", "source_ref": "bio.pdf"},
                {"id": "kin", "panel": "cyt", "label": "MAPK Cascade", "entity_type": "kinase", "badge": "+P", "source_ref": "bio.pdf"},
                {"id": "inh", "panel": "cyt", "label": "Phosphatase", "entity_type": "protein", "source_ref": "bio.pdf"},
                {"id": "gen", "panel": "nuc", "label": "Target Gene", "entity_type": "gene", "source_ref": "bio.pdf"},
            ],
            "edges": [
                {"id": "be1", "source": "lig", "target": "rec", "relation_type": "binds", "source_ref": "bio.pdf"},
                {"id": "be2", "source": "rec", "target": "kin", "relation_type": "phosphorylates", "label": "+P", "source_ref": "bio.pdf"},
                {"id": "be3", "source": "inh", "target": "kin", "relation_type": "inhibits", "label": "dephos.", "source_ref": "bio.pdf"},
                {"id": "be4", "source": "kin", "target": "gen", "relation_type": "transcribes", "source_ref": "bio.pdf"},
            ],
            "embedded_bars": [
                {
                    "id": "logfc_bars",
                    "panel": "nuc",
                    "title": "Transcriptional Shift (log2FC)",
                    "unit": "",
                    "items": [
                        {"label": "Gene A", "value": 2.4},
                        {"label": "Gene B", "value": -1.8},
                    ],
                    "source_ref": "bio.pdf",
                }
            ],
            "legend": [
                {"kind": "edge", "label": "Binding", "relation_type": "binds"},
                {"kind": "edge", "label": "Phosphorylation", "relation_type": "phosphorylates"},
                {"kind": "edge", "label": "Inhibition", "relation_type": "inhibits"},
                {"kind": "colorbar", "label": "Expression", "min_label": "-2", "max_label": "+2"},
            ],
        }
        bio_spec_p = work / "bio_ga.json"
        bio_spec_p.write_text(json.dumps(bio_spec), encoding="utf-8")
        run_py("validate_ga.py", ["--spec", str(bio_spec_p), "--strict"])
        bio_svg = work / "bio_ga.svg"
        run_py("render_ga.py", ["--spec", str(bio_spec_p), "--out-svg", str(bio_svg), "--out-layout", str(work / "bio_layout.json")])
        assert json.loads((work / "bio_layout.json").read_text(encoding="utf-8"))["overlap_free"] is True
        print("[PASS] Mode A2: Biological spatial compartment GA (extracellular->membrane->cytoplasm->nucleus)")

        # Mode B: Source-preserving edit (baseline + extended DOM ops + Inkscape namespace check)
        svg_b = out / "graphical_abstract_edited.svg"
        run_py(
            "edit_ga_svg.py",
            [
                "--input-svg", str(svg_a),
                "--ops", str(EXAMPLE / "sample_edit_ops.json"),
                "--out-svg", str(svg_b),
                "--out-changelog", str(out / "change_log.json"),
            ],
        )
        clog = json.loads((out / "change_log.json").read_text(encoding="utf-8"))
        assert clog["summary"]["applied"] == 3 and clog["summary"]["failed"] == 0
        b_txt = svg_b.read_text(encoding="utf-8")
        assert "steric repulsion" in b_txt and "5 µm (cryo-SEM)" in b_txt and "Biofouling Repulsion" in b_txt

        # Extended DOM ops: add_node, add_edge, flip_edge_polarity
        ext_ops = work / "ext_dom_ops.json"
        ext_ops.write_text(
            json.dumps(
                [
                    {"op": "add_node", "id": "node-ctrl", "label": "Control Arm", "x": 60, "y": 290, "width": 120, "height": 40},
                    {"op": "add_edge", "id": "edge-c1", "x1": 180, "y1": 310, "x2": 260, "y2": 310, "relation_type": "causal"},
                    {"op": "flip_edge_polarity", "target_id": "edge-e1", "new_relation_type": "inhibits"},
                ]
            ),
            encoding="utf-8",
        )
        svg_b2 = work / "ga_ext_edited.svg"
        run_py("edit_ga_svg.py", ["--input-svg", str(svg_a), "--ops", str(ext_ops), "--out-svg", str(svg_b2), "--out-changelog", str(work / "ext_dom_clog.json")])
        assert json.loads((work / "ext_dom_clog.json").read_text(encoding="utf-8"))["summary"]["applied"] == 3

        # External Inkscape namespace preservation check
        ink_in = work / "ink_in.svg"
        ink_in.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" width="120mm" height="80mm" viewBox="0 0 400 260">\n'
            '  <g id="layer1" inkscape:label="GA" inkscape:groupmode="layer"><text id="t1" x="20" y="40">Old</text></g>\n'
            '</svg>\n',
            encoding="utf-8",
        )
        ink_ops = work / "ink_ops.json"
        ink_ops.write_text(json.dumps([{"op": "update_text", "target_id": "t1", "new_text": "Updated"}]), encoding="utf-8")
        ink_out = work / "ink_out.svg"
        run_py("edit_ga_svg.py", ["--input-svg", str(ink_in), "--ops", str(ink_ops), "--out-svg", str(ink_out), "--out-changelog", str(work / "ink_clog.json")])
        ink_txt = ink_out.read_text(encoding="utf-8")
        assert "Updated" in ink_txt and "inkscape:label" in ink_txt and "ns0:" not in ink_txt
        print(f"[PASS] Mode B: Source-preserving GA edit + DOM ops + Inkscape namespace check (preserved {clog['summary']['preserved_id_count']} IDs)")

        # Mode C: Source-data-driven companion chart
        run_py(
            "render_data_chart.py",
            [
                "--data", str(EXAMPLE / "sample_results_data.csv"),
                "--chart-spec", str(EXAMPLE / "sample_chart_spec.json"),
                "--out-prefix", str(out / "flux_chart"),
                "--out-mapping", str(out / "data_mapping.json"),
            ],
        )
        print("[PASS] Mode C: Source-data-driven companion chart (editable SVG + PDF + 300 DPI PNG)")

        # Mode D: Multi-panel composition
        mp_svg = out / "combined_ga.svg"
        run_py(
            "compose_multipanel.py",
            ["--panel", f"a:{svg_a}", "--panel", f"b:{out / 'flux_chart.svg'}", "--cols", "2", "--preset", "nature_double", "--out-svg", str(mp_svg), "--out-manifest", str(out / "mp.json")],
        )
        run_py("export_and_audit.py", ["--svg", str(mp_svg), "--out-pdf", str(out / "combined_ga.pdf"), "--out-png", str(out / "combined_ga.png"), "--preset", "nature_double", "--out-audit", str(out / "mp_audit.json")])
        mp_aud = json.loads((out / "mp_audit.json").read_text(encoding="utf-8"))
        assert check_export(mp_aud) and mp_aud["checks"]["pdf_vector_sanity"]["within_journal_bounds"] is True
        print("[PASS] Mode D: Multi-panel lossless composition + journal-width & grayscale audit checked")

        # Result packaging
        run_py(
            "build_result_json.py",
            [
                "--case-json", str(case_json),
                "--status", "completed",
                "--summary", "Graphical Abstract self-test passed.",
                "--editable-source", str(svg_a),
                "--editable-source", str(svg_b),
                "--export-file", str(out / "graphical_abstract.pdf"),
                "--export-file", str(out / "graphical_abstract.png"),
                "--provenance-json", str(out / "provenance_map.json"),
                "--changelog-json", str(out / "change_log.json"),
                "--audit-json", str(out / "export_audit.json"),
                "--data-mapping-json", str(out / "data_mapping.json"),
                "--out", str(out / "result.json"),
            ],
        )
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed" and res["output_contract_check"]["missing_keys"] == []
        print("[PASS] Contract-safe result.json verification")

        # Exception guards
        base = json.loads((EXAMPLE / "sample_ga_spec.json").read_text(encoding="utf-8"))

        # (1) Dangling edge rejected
        d1 = json.loads(json.dumps(base))
        d1["edges"].append({"id": "bad_e", "source": "pvdf_base", "target": "ghost_node", "relation_type": "causal", "source_ref": "test"})
        p1 = work / "dangling.json"
        p1.write_text(json.dumps(d1), encoding="utf-8")
        proc = run_py("validate_ga.py", ["--spec", str(p1)], expect_ok=False)
        assert "Dangling edge" in proc.stdout

        # (2) Source-data category mismatch rejected
        d2 = json.loads(json.dumps(base))
        d2["legend"] = [it for it in d2["legend"] if it.get("label") != "PEG Brush"]
        p2 = work / "cat_bad.json"
        p2.write_text(json.dumps(d2), encoding="utf-8")
        proc = run_py("validate_ga.py", ["--spec", str(p2), "--source-data", str(EXAMPLE / "sample_results_data.csv"), "--category-col", "group"], expect_ok=False)
        assert "Source data categories missing" in proc.stdout

        # (3) Fabricated bar number rejected by --value-col check
        d2b = json.loads(json.dumps(base))
        d2b["embedded_bars"][0]["items"][2]["value"] = 99.5  # actual CSV is 91.8
        p2b = work / "val_bad.json"
        p2b.write_text(json.dumps(d2b), encoding="utf-8")
        proc = run_py(
            "validate_ga.py",
            ["--spec", str(p2b), "--source-data", str(EXAMPLE / "sample_results_data.csv"), "--category-col", "group", "--value-col", "fouling_reduction_pct"],
            expect_ok=False,
        )
        assert "Numeric value mismatch" in proc.stdout

        # (4) Soft warning (missing title) does NOT block default non-strict validation
        d3 = json.loads(json.dumps(base))
        d3["title"] = ""
        p3 = work / "soft_warn.json"
        p3.write_text(json.dumps(d3), encoding="utf-8")
        proc = run_py("validate_ga.py", ["--spec", str(p3)], expect_ok=True)
        assert "PASS_WITH_WARNINGS" in proc.stdout

        print("[PASS] GA exception guards (dangling edge, category mismatch, numeric value mismatch, non-blocking warnings)")


if __name__ == "__main__":
    test_package_constraints()
    test_end_to_end()
    print("\nALL GRAPHICAL ABSTRACT SELF-TESTS PASSED!")
