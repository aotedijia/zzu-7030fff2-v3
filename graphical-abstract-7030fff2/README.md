# Editable Graphical Abstract Skill (`editable-graphical-abstract`)

An Agent-callable Skill for generating, source-preservingly editing, composing, and auditing **source-bound single-page scientific Graphical Abstracts** (`Problem → Method → Core Results → Conclusion` and spatial/biological compartment layouts) from primary research materials.

## Failure-Mode → Deterministic Guard Matrix

| Common Baseline Agent Failure | Deterministic Guard in This Skill | Verifiable Evidence Artifact |
|---|---|---|
| Unstructured infographic missing Problem/Method/Results/Conclusion spine or losing scope conditions | Explicit 4-stage narrative panels w/ reading chevrons, takeaway banners & caption-level validity annotations (`validate_ga.py`, `render_ga.py`) | `ga_validation.json`, `provenance_map.json` |
| Hallucinated numbers, mismatched legend colors, or entity/hierarchy confusion (incl. bio `figure03`) | Source-bound IR (`source_ref`), `--source-data` 1-to-1 category bijection check, typed scientific glyphs (`receptor`, `gene`, `cell`, `material`, `device`, `metric`) & `compartment` mode | `ga_validation.json`, `data_mapping.json` |
| Colorblind-hostile palette or illegible B&W grayscale print | Okabe-Ito grayscale-safe palette + redundant shape/dash/value encoding + ITU-R BT.601 `grayscale_contrast_sanity` check | `export_audit.json` (`grayscale_contrast_sanity`) |
| Flat PNG screenshot, garbled CJK fonts, or wrong journal GA physical dimensions | 9-layer editable SVG 1.1 (`mm`-scaled to `elsevier_ga` / `acs_toc` / `cell_ga` / `nature_double`), `fc-list` CJK discovery, 6-backend `PDF`/`PNG`/`TIFF`/`EPS` audit | `export_audit.json` (`within_journal_bounds`, `editable_text_present`) |
| Destructive redraw on edits or broken external namespaces | Namespace-preserving `edit_ga_svg.py` (`update_text`, `replace_text`, `flip_edge_polarity`, `add_node`, `add_edge`, `update_scale_bar`, `sync_legend`) | `change_log.json` (`preserved_id_count`) |

## Script & Resource Inventory (Version, Path, Source, Dependencies, Usage Conditions)

| Path | Version | Source | Runtime Dependencies | Usage Condition |
|---|---|---|---|---|
| `SKILL.md` | 1.0.0 | Original (this Skill) | None | Agent entry point, mode decision matrix & execution playbook |
| `scripts/env_and_input_probe.py` | 1.1.0 | Original | Python 3.9+ stdlib | Step 0: inspect `/input/case.json`, `task.md`, fonts & backends |
| `scripts/source_extractor.py` | 1.1.0 | Original | stdlib + optional `pymupdf`/`pdfplumber`/`pdftotext`/`tesseract` | Step 1: faithful PDF/OCR, CSV/TSV/XLSX/JSON & SVG extraction |
| `scripts/validate_ga.py` | 1.1.0 | Original | Python 3.9+ stdlib | Validate 4-element narrative, zero dangling edges, provenance, overcrowding & `--source-data` category + `--value-col` numeric consistency |
| `scripts/render_ga.py` | 1.1.0 | Original | Python 3.9+ stdlib | Compile `ga_spec.json` → 10-layer `mm`-scaled GA SVG (`four_stage`/`three_stage`/`compartment`/`grid`) w/ signed & unsigned mini-bars, colorbars & scale bars |
| `scripts/edit_ga_svg.py` | 1.0.0 | Original | Python 3.9+ stdlib | Namespace-preserving DOM editor (`update_text` w/ edge-label fallback, `flip_edge_polarity`, `add_node`, `add_edge`, `update_scale_bar`, `sync_legend`) |
| `scripts/render_data_chart.py` | 1.1.0 | Original | `matplotlib`, `numpy`, optional `pandas`/`openpyxl` | Source-bound charts (`bar`/`grouped_bar`/`stacked_bar`/`box`/`heatmap`/`line`/`scatter`) |
| `scripts/compose_multipanel.py` | 1.1.0 | Original | Python 3.9+ stdlib | Lossless multi-panel vector SVG composer w/ ID prefixing & panel-label deduplication |
| `scripts/export_and_audit.py` | 1.2.0 | Original | `Pillow`, `numpy`, `pymupdf` + auto-detected CLI (`rsvg-convert`/`inkscape`/`chromium`/`gs`) | Multi-format export (`PDF`/`PNG`/`TIFF`/`EPS`) + 13-point audit incl. `grayscale_contrast_sanity` |
| `scripts/build_result_json.py` | 1.1.0 | Original | Python 3.9+ stdlib | Verify artifacts (SHA256) & assemble contract-safe `result.json` |
| `references/ga_presets.json` | 1.0.0 | Original | None | Journal GA/TOC dimensions (`elsevier_ga`, `acs_toc`, `cell_ga`, `nature_double`), Okabe-Ito palettes, entity & relation presets |
| `references/ga_visual_grammar.md` | 1.0.0 | Original | None | 4-element spine, panel-vs-caption split, entity hierarchy & grayscale rules |
| `references/ga_spec_template.json` | 1.0.0 | Original | None | Reusable blank starter template for `ga_spec.json` |
| `references/output_contract_guide.md` | 1.0.0 | Original | None | Harbor runtime & output contract reference |
| `references/troubleshooting.md` | 1.0.0 | Original | None | Deterministic remediation for 7 Graphical Abstract exception modes |
| `examples/minimal_ga_example/*` | 1.0.0 | Original (synthetic only) | Same as above | Illustrative walkthrough only (NOT formal test outputs) |
| `tests/run_self_test.py` | 1.0.0 | Original | `matplotlib`, `numpy`, `Pillow`, `pymupdf` | Automated verification suite (runs in temporary directory) |

## Installation & Font Setup (Outside Preconfigured Harbor Containers)

```bash
pip install matplotlib numpy pillow pymupdf pdfplumber pandas openpyxl
sudo apt-get update && sudo apt-get install -y \
  librsvg2-bin poppler-utils ghostscript tesseract-ocr \
  fonts-liberation fonts-dejavu fonts-noto-cjk
```

## Quick Verification

```bash
python3 tests/run_self_test.py
```

See [examples/minimal_ga_example/README.md](examples/minimal_ga_example/README.md) for a minimal synthetic walkthrough.

## Scope & Limitations

- **In scope**: Single-page scientific Graphical Abstracts (Problem → Method → Core Results → Conclusion & biological/spatial compartment hierarchies), embedded source-bound quantitative mini-bars, source-preserving SVG editing, companion data charts, multi-panel vector composition, and grayscale/publication export auditing.
- **Out of scope**: Full manuscript prose writing, statistical hypothesis testing, and experimental protocol design.

## Local revision 1.2.1

The SKILL.md section on case-specific decisions documents the additional arguments and output checks. The new scripts/vector_heatmap.py helper draws individually addressable cells, verifies discrete legend labels where applicable, and uses the same Matplotlib dependency as render_data_chart.py. It is original code included in this directory. Chart records count from one after the header. Retain separate source tables, validation reports and mappings with the outputs. The rendered PDF is the reference for font size. Automatic fitting maximizes panel width within the preset and does not guarantee legibility.

Run python tests/run_self_test.py and python tests/regression.py with the listed Python dependencies. These synthetic checks exercise chart bindings, missing categories, marker changes, error handling and print scale. Audit warnings describe remaining issues and must be reviewed against each work order. Do not infer official benchmark results from these tests.

## Reproducing a public-data check

For an independent check, use the [Michelson optical experiment report](https://www.gutenberg.org/ebooks/11753), the section on the optical method and the 100 consecutive sets of observations from June 5 through July 2. Use the air speed column in its original order. Verify that the arithmetic mean rounds to the report's uncorrected mean. Distinguish this from the temperature-adjusted value and the vacuum estimate.

A heatmap check can use five consecutive blocks of 20 records, with position in the block on the horizontal axis. These blocks serve only to organize the display. Check every mapping entry against its own source row and confirm that the axis and color bar labels match the encoded fields. Inspect the editable drawing, edit a label and compare the untouched edges. Read the exported PDF at publication scale. This is local quality assurance with public historical data, independent of the official cases.
