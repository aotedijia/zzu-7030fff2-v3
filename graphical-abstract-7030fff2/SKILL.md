---
name: editable-graphical-abstract
description: Create or revise an editable scientific graphical abstract from primary papers, data tables or existing SVG. Use for one-page visual summaries, linked charts and print checks.
---

# Editable Graphical Abstract Skill (`editable-graphical-abstract`)

Convert real primary research materials (PDFs, methods/results sections, tabular datasets, or existing SVGs) into **source-bound, layered, editable single-page Graphical Abstracts** with verifiable entity/relation/data provenance, colorblind & grayscale print safety, and audited SVG/PDF/PNG/TIFF/EPS exports.

## Core Scientific Integrity Rules (Mandatory)

1. **Read actual input files first — never assume content from labels.** Always inspect `/input/case.json`, `/input/task.md`, and primary source files (PDFs, tables, SVGs) before designing the layout. When a case provides primary biological literature (e.g., `figure03`), faithfully depict that exact biological system using `layout.mode: "compartment"` or `"four_stage"` with biological entities (`receptor`, `protein`, `kinase`, `gene`, `cell`, `phenotype`) and biological relations (`phosphorylates`, `inhibits`, `translocates`, `transcribes`).
2. **Condense without losing validity conditions.** Structure single-page summaries along **1. Research Problem → 2. Method / Mechanism → 3. Core Quantitative Results → 4. Conclusion & Scope**. Keep on-figure labels concise (1–5 words + exact numbers/units); move detailed caveats, sample sizes, and definitions into caption `annotations`.
3. **Trace every entity, arrow, number, and scale bar to source evidence.** Bind `source_ref` (`file`, `location`, `evidence`) to every panel, node, edge, embedded bar group, and scale bar. Never fabricate missing numbers; record gaps in `uncertainties` and mark unverified links `relation_type: "unconfirmed"` (`[?]`).
4. **Ensure 1-to-1 data-to-legend bijection & grayscale legibility.** Use Okabe-Ito colorblind-safe colors paired with distinct shapes, dashing, marker geometries, and direct value labels. Verify grayscale print contrast via `export_and_audit.py` (`grayscale_contrast_sanity`).
5. **Preserve existing DOM structure on edit tasks.** Edit existing SVGs in place (`edit_ga_svg.py`) preserving untouched layers, IDs, and namespaces (`xlink`/`inkscape`/`sodipodi`/`rdf`), and emit before/after `change_log.json`.
6. **Budget discipline (64 requests / 900s).** Produce a complete, verified first pass early (editable SVG + PDF + PNG + `result.json`), inspect `export_audit.json` and rendered PNGs, then refine visual spacing or labels.

## Quick Mode Decision Table

| Case Requirement | Primary Pipeline | Key Deliverables |
|---|---|---|
| **A. Generate Graphical Abstract** (`four_stage`, `three_stage`, `compartment`, `grid`) | `validate_ga.py` → `render_ga.py` → `export_and_audit.py` | `<name>.svg`, `<name>.pdf`, `<name>.png`, `provenance_map.json`, `export_audit.json` |
| **B. Edit Existing SVG In Place** (`source-preserving edit`) | `source_extractor.py` → `edit_ga_svg.py` → `export_and_audit.py` | `<edited>.svg`, `<edited>.pdf`, `<edited>.png`, `change_log.json`, `export_audit.json` |
| **C. Generate Chart from Source Data** (`CSV`/`TSV`/`XLSX`/`JSON`) | `source_extractor.py` → `render_data_chart.py` → `export_and_audit.py --skip-export` | `<chart>.svg`, `<chart>.pdf`, `<chart>.png`, `data_mapping.json`, `export_audit.json` |
| **D. Combine GA + Data Chart** (multi-panel vector layout) | Mode A + Mode C → `compose_multipanel.py` → `export_and_audit.py` | `<combined>.svg`, `<combined>.pdf`, `<combined>.png`, `multipanel_manifest.json` |

## Skill Paths

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
```

Workspace: `/app/work`. Final deliverables: `/app/output`.

---

## Step-by-Step Execution Playbook

### Step 0: Probe Environment, Input Contract & Installed Fonts

```bash
python3 "$SKILL_DIR/scripts/env_and_input_probe.py" \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --out /app/work/probe_report.json
```

Read `case_id`, `output_contract`, required output filenames, input files, installed fonts, and export backends.

### Step 1: Extract Ground-Truth Evidence from Primary Files

```bash
# Primary PDF (text, tables, OCR fallback, rendered pages)
python3 "$SKILL_DIR/scripts/source_extractor.py" \
  --file /input/<source.pdf> \
  --render-pages-dir /app/work/pdf_pages \
  --out /app/work/extracted_pdf.json

# Tabular source data (CSV / TSV / XLSX / JSON)
python3 "$SKILL_DIR/scripts/source_extractor.py" \
  --file /input/<data.csv> \
  --out /app/work/extracted_data.json

# Existing SVG (inspect layers, IDs, text, viewBox before editing)
python3 "$SKILL_DIR/scripts/source_extractor.py" \
  --file /input/<existing.svg> \
  --out /app/work/extracted_svg.json
```

### Step 2: Build or Edit Deliverables

#### Mode A: Single-Page Graphical Abstract (`graphical_abstract`)

1. **Author `/app/work/ga_spec.json`** following [ga_visual_grammar.md](references/ga_visual_grammar.md) and [ga_spec_template.json](references/ga_spec_template.json):
   - `journal_preset`: `elsevier_ga` (`180×135 mm`), `acs_toc` (`165×95 mm`), `cell_ga` (`150×155 mm`), `nature_double` (`183×247 mm`), `slide_16x9`.
   - `layout.mode`: `four_stage` (Problem → Method → Results → Conclusion), `three_stage`, `compartment` (stacked biological/spatial zones: `extracellular` → `membrane` → `cytoplasm` → `nucleus`), or `grid`/`free`.
   - `panels`: `id`, `role`, `title`, optional 1-line `takeaway`, and `source_ref`.
   - `nodes`: `id`, `panel`, `label`, `sublabel`, `entity_type` (`molecule`, `ligand`, `protein`, `kinase`, `receptor`, `gene`, `cell`, `tissue`, `material`, `device`, `sample`, `method`, `process`, `metric`, `finding`, `problem`, `condition`, `phenotype`), optional `badge`, and `source_ref`.
   - `edges`: `id`, `source`, `target`, `relation_type` (`causal`, `activates`, `leads_to`, `transforms`, `converts`, `phosphorylates`, `translocates`, `transcribes`, `binds`, `inhibits`, `suppresses`, `feedback_positive`, `feedback_negative`, `energy`, `signal`, `indirect`, `compares`, `unconfirmed`), optional `label`, `source_port`/`target_port`, `curve_offset`, and `source_ref`.
   - Optional `embedded_bars`: source-bound horizontal mini-bar charts inside any panel (`id`, `panel`, `title`, `unit`, `items: [{label, value, error, color}]`, `source_ref`; supports both non-negative bars with error bars and signed positive/negative diverging bars).
   - Optional `scale_bar` (`label`, `width_px`, `source_ref`), `insets` (local zoom callouts), `legend` (supports `edge`, `series`/`node`, and continuous `colorbar` ramps with `min_label`/`max_label`/`colors`), `annotations` (caption-only details/conditions), and `uncertainties`.

2. **Validate Structure, Provenance & Optional Source-Data Category + Numeric Value Sync**:

```bash
python3 "$SKILL_DIR/scripts/validate_ga.py" \
  --spec /app/work/ga_spec.json \
  --out /app/output/ga_validation.json
```

(Pass `--source-data /input/<data.csv> --category-col <col> --value-col <num_col>` to verify both 1-to-1 category bijection AND exact numeric bar consistency against tabular source data. Non-fatal style suggestions print as warnings without blocking execution.)

3. **Compile to 9-Layer Editable SVG (`mm`-scaled) + Provenance Map**:

```bash
python3 "$SKILL_DIR/scripts/render_ga.py" \
  --spec /app/work/ga_spec.json \
  --out-svg /app/output/<figure_name>.svg \
  --out-provenance /app/output/provenance_map.json \
  --out-layout /app/work/layout_report.json
```

#### Mode B: Source-Preserving SVG Edit

Apply atomic DOM edits (`update_text`, `replace_text`, `update_style`, `update_attr`, `add_node`, `add_edge`, `flip_edge_polarity`, `add_annotation`, `update_scale_bar`, `sync_legend`, `translate_element`, `remove_element`, `update_viewbox`) while preserving untouched layers, IDs, and external namespaces:

```bash
python3 "$SKILL_DIR/scripts/edit_ga_svg.py" \
  --input-svg /input/<existing.svg> \
  --ops /app/work/edit_ops.json \
  --out-svg /app/output/<edited_figure>.svg \
  --out-changelog /app/output/change_log.json
```

#### Mode C: Source-Data-Driven Charts (`bar`, `grouped_bar`, `stacked_bar`, `box`, `heatmap`, `line`, `scatter`)

```bash
python3 "$SKILL_DIR/scripts/render_data_chart.py" \
  --data /input/<source_data.csv> \
  --chart-spec /app/work/chart_spec.json \
  --out-prefix /app/output/<chart_name> \
  --out-mapping /app/output/data_mapping.json \
  --dpi 300
```

#### Mode D: Lossless Multi-Panel Vector Composition (Optional)

```bash
python3 "$SKILL_DIR/scripts/compose_multipanel.py" \
  --panel "a:/app/output/graphical_abstract.svg" \
  --panel "b:/app/output/chart.svg" \
  --cols 0 \
  --preset nature_double \
  --out-svg /app/output/figure_combined.svg \
  --out-manifest /app/output/multipanel_manifest.json
```

### Step 3: Export PDF/PNG/TIFF/EPS & Run 13-Point Publication + Grayscale Audit

```bash
python3 "$SKILL_DIR/scripts/export_and_audit.py" \
  --svg /app/output/<figure_name>.svg \
  --out-pdf /app/output/<figure_name>.pdf \
  --out-png /app/output/<figure_name>.png \
  --dpi 300 \
  --preset elsevier_ga \
  --out-audit /app/output/export_audit.json
```

(Pass `--out-tiff` / `--out-eps` when requested; pass `--skip-export` when auditing charts already exported by `render_data_chart.py`. Match exact filenames requested by `/input/case.json`.)

### Step 4: Assemble Contract-Verified `/app/output/result.json`

```bash
python3 "$SKILL_DIR/scripts/build_result_json.py" \
  --case-json /input/case.json \
  --status completed \
  --summary "<concise factual summary of Graphical Abstract deliverables, conditions & audit results>" \
  --editable-source /app/output/<figure_name>.svg \
  --export-file /app/output/<figure_name>.pdf \
  --export-file /app/output/<figure_name>.png \
  --validation-json /app/output/ga_validation.json \
  --provenance-json /app/output/provenance_map.json \
  --audit-json /app/output/export_audit.json \
  --out /app/output/result.json
```

## Case-specific decisions

- The packaging command above illustrates diagram generation. On chart-only runs use --data-mapping-json with the actual mapping path in place of diagram validation and provenance arguments. On edits pass --changelog-json with the actual log and preserve the input hash. Include only generated evidence files. Add case-specific fields using --extra-fields-json, then compare result.json with the actual output_contract, including nested fields. Preserve honest partial results if a required check cannot be resolved.
- Check the actual endpoint, label, source and legend together on every edited edge. Automatic polarity changes handle local explicit markers from this renderer. Inspect shared markers, CSS and transforms in external SVGs before editing. Never change a shared definition for a single intended edge.
- For long heatmap data specify x_col for columns, y_col for rows and value_col for color. The alternate form uses x_col for columns, group_col for rows and y_col for color. For wide tables use row_col and value_cols. Repeated coordinates require a documented aggregation choice. Compare displayed axis labels, units and color scale to the table. A missing value is distinct from zero.
- --cols 0 chooses the widest equal-width panels within the preset. Respect explicit layout constraints. Recheck minimum point size on the final PDF and inspect the PNG at delivery size. If small, shorten secondary text, increase type sizes and reflow. If a mandatory size remains unmet, set status partial. Print warnings are advisory unless required by the case.
- A nonzero packaging exit can leave a usable partial result. Read uncertainties and output_contract_check, correct the specific failure, then rerun affected steps. Do not repeat an unchanged failing command.

For a direct one-record-per-category comparison, run validate_ga.py with --source-data, --category-col, --value-col and, where the source supplies uncertainty, --error-col. Preserve unrounded numbers in the spec. For multiple metrics or replicate rows, validate each metric against a documented summary that retains the original row references. Check unit conversions, error definitions and the scale reference manually. The bar and heatmap SVG IDs in the evidence maps are local to each panel. In a composed drawing prepend the prefix from the manifest.

## References

- [references/ga_visual_grammar.md](references/ga_visual_grammar.md) — 4-element spine, on-figure vs. caption split, entity hierarchy & grayscale print rules.
- [references/ga_presets.json](references/ga_presets.json) — Journal GA/TOC presets (`elsevier_ga`, `acs_toc`, `cell_ga`, `nature_double`), Okabe-Ito palettes, entity & relation styles.
- [references/ga_spec_template.json](references/ga_spec_template.json) — Reusable blank starter template.
- [references/output_contract_guide.md](references/output_contract_guide.md) — Harbor runtime & output contract reference.
- [references/troubleshooting.md](references/troubleshooting.md) — Deterministic handling for 7 Graphical Abstract failure modes.
- [examples/minimal_ga_example/README.md](examples/minimal_ga_example/README.md) — Synthetic illustrative walkthrough only.
