# Minimal Graphical Abstract Example (Illustrative Synthetic Walkthrough Only)

> **Important**: All files in this directory are **synthetic illustrative examples** demonstrating the Skill's CLI interface and end-to-end pipeline. They are **NOT** formal test cases or prepared answers.

## Included Files
- `sample_paper_summary.md` — Synthetic research abstract describing a solid-state hydrogel coating (Problem, Method, Quantitative Results, Conditions & Caveats).
- `sample_results_data.csv` — Matching synthetic quantitative table (`group`, `fouling_reduction_pct`, `sd_pct`, `flux_lmh`).
- `sample_ga_spec.json` — Source-bound 4-stage Graphical Abstract spec (`Problem → Method → Core Results → Conclusion`) with embedded quantitative mini-bars, scale bar, and provenance.
- `sample_edit_ops.json` — Source-preserving SVG DOM edit operations (`update_text`, `update_scale_bar`, `sync_legend`).
- `sample_chart_spec.json` — Companion source-data-driven bar chart spec.

## Example CLI Commands

```bash
# 1. Validate spec against source CSV category bijection
python3 scripts/validate_ga.py \
  --spec examples/minimal_ga_example/sample_ga_spec.json \
  --source-data examples/minimal_ga_example/sample_results_data.csv \
  --category-col group

# 2. Render 9-layer editable Graphical Abstract SVG + provenance map
python3 scripts/render_ga.py \
  --spec examples/minimal_ga_example/sample_ga_spec.json \
  --out-svg /tmp/ga_demo/ga.svg \
  --out-provenance /tmp/ga_demo/provenance_map.json

# 3. Export PDF/PNG & run 13-point publication + grayscale audit
python3 scripts/export_and_audit.py \
  --svg /tmp/ga_demo/ga.svg \
  --preset elsevier_ga \
  --out-audit /tmp/ga_demo/export_audit.json

# 4. Source-preserving SVG edit
python3 scripts/edit_ga_svg.py \
  --input-svg /tmp/ga_demo/ga.svg \
  --ops examples/minimal_ga_example/sample_edit_ops.json \
  --out-svg /tmp/ga_demo/ga_edited.svg \
  --out-changelog /tmp/ga_demo/change_log.json
```
