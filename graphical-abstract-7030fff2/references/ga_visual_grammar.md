# Graphical Abstract Visual Grammar & Scientific Integrity Standard

This document defines the visual, structural, and data-encoding rules for single-page scientific **Graphical Abstracts**.

## 1. The 4-Element Narrative Spine (Left-to-Right or Top-to-Bottom)

A publication-grade Graphical Abstract guides peers along an unmistakable visual spine:

1. **Panel 1 — Research Problem (`role: "problem"`)**: What scientific bottleneck, disease state, or knowledge gap is addressed? Include boundary conditions (species, temperature, regime).
2. **Panel 2 — Method / Mechanism (`role: "method"` or `"mechanism"`)**: How does the intervention, material, device, or biological pathway work? Encode exact entity types, spatial compartments, and directional arrows/T-bars.
3. **Panel 3 — Core Quantitative Results (`role: "results"`)**: What measurable evidence supports the claim? Encode real numbers via **embedded mini-bars (`bars`), KPI callout cards (`entity_type: "metric"`), or composed source-data charts** with explicit units and error/sample tags.
4. **Panel 4 — Conclusion & Scope (`role: "conclusion"`)**: What is the takeaway and under what exact experimental conditions does it hold? Preserve scope caveats rather than over-generalizing.

*(When a primary biological paper requires spatial hierarchy, e.g. `figure03`, use `layout.mode: "compartment"` with nested `extracellular → membrane → cytoplasm → nucleus` zones, or `three_stage` for compact ACS/Elsevier TOC strips.)*

## 2. On-Figure vs. Caption-Only Extraction Rule

| Must Appear **On-Figure** | Belongs in **Caption / Annotations (`annotations`)** |
|---|---|
| Core scientific entities (concise 1–5 word labels) | Full methodological prose, buffer recipes, reagent vendors |
| Primary causal / spatial relationships & directionality | Complete statistical test descriptions (*p*-values, *n*, CI definitions) |
| Headline quantitative outcomes with exact units (`84.2%`, `3.4×`, `12 mW/cm²`) | Secondary control arms or full supplementary tables |
| Critical validity conditions (`350 °C`, `in vitro`, `WT mice`) & scale bars | Abbreviation expansions & unstated source caveats (`uncertainties`) |

## 3. Entity Hierarchy & Spatial Encoding

- **Never conflate distinct entity levels**: visually separate `molecule`/`ligand` (pill), `protein`/`method` (rounded rectangle), `kinase`/`material` (hexagon), `receptor` (Y-notched transmembrane glyph), `gene` (DNA promoter glyph), `cell` (ellipse), `tissue`/`device`/`finding` (double-bordered box), `sample` (cylinder), and `metric` (KPI highlight card).
- **Scale & Containment**: When physical scale matters, add a `scale_bar` (`{"label": "10 µm", "width_px": 70, "source_ref": ...}`). When intracellular or macro-to-micro hierarchy matters, assign each node to its enclosing `panel` / `compartment`.

## 4. Data Encoding, Colorblind Safety & Grayscale Print Readability

- **Palette**: Use the Okabe-Ito grayscale-safe palette (`#0072B2` blue, `#D55E00` vermilion, `#009E73` bluish-green, `#E69F00` orange, `#6D28D9` purple, `#334155` slate). Never rely on red-vs-green hue alone.
- **Redundant Encoding**: Pair color with **shape, dashing, marker geometry, and direct numeric value labels** so the figure remains unambiguous in grayscale print (`export_and_audit.py` runs `grayscale_contrast_sanity`).
- **1-to-1 Data-Legend Bijection**: Every color/series in embedded mini-bars or charts must match source data categories 1-to-1 (`validate_ga.py --source-data <csv> --category-col <col>`). Never invent values absent from source files.

## 5. Journal Physical Dimensions

| Preset | Width × Max Height | Typical Use |
|---|---|---|
| `elsevier_ga` | `180 × 135 mm` | Elsevier / Cell / general wide Graphical Abstract |
| `acs_toc` | `165 × 95 mm` (2× print of 82.5 × 44.5 mm) | ACS / RSC Table-of-Contents strip |
| `cell_ga` | `150 × 155 mm` (square) | Cell Press 1200 × 1200 px Graphical Abstract |
| `nature_double` | `183 × 247 mm` | Nature / Science full-width multi-panel figure |
| `slide_16x9` | `254 × 143 mm` | Grant / conference summary slide |
