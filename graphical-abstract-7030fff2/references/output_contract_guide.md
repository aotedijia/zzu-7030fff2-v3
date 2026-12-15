# Output Contract & Harbor Verification Guide

## Runtime Paths
- Skill installation: `/skills/weekly-skill` (`$SKILL_DIR`)
- Inputs: `/input/case.json`, `/input/task.md`, plus real primary files (PDFs, CSV/TSV/XLSX/JSON, existing SVGs).
- Scratch workspace: `/app/work`
- Final deliverables: `/app/output`

## Mandatory Deliverables
1. **Editable Vector Source**: Layered SVG 1.1 (`/app/output/<name>.svg`) with real `<text>`/`<tspan>`, named `<g id="layer-...">` layers, `data-source-ref` attributes, `<metadata id="scientific-provenance">`, and physical `mm` dimensions.
2. **Rendered Exports**: Real PDF + 300 DPI PNG (plus LZW TIFF / EPS if requested), audited by `export_and_audit.py` (`export_audit.json`, including `grayscale_contrast_sanity`).
3. **Traceability & Edit Records**:
   - `provenance_map.json` (for generated Graphical Abstracts)
   - `change_log.json` (for source-preserving SVG edits)
   - `data_mapping.json` (for source-data-driven charts)
4. **Structured `/app/output/result.json`**: Built via `build_result_json.py`, containing exact `case_id`, every key requested in `/input/case.json`'s `output_contract`, honest `status` (`completed` / `partial` / `failed`), verified SHA256 artifact records, `sources`, `uncertainties`, and `audit_summary`.

## Integrity Non-Negotiables
- Read actual source files first; never infer biological or experimental content from the topic label alone (especially on `figure03` primary biological cases).
- Never fabricate missing numbers, sample sizes, or software outputs. Log missing fields in `uncertainties` and mark unverified links `relation_type: "unconfirmed"` (`[?]`).
- If any artifact is missing or an export fails, `build_result_json.py` automatically downgrades `status` to `partial` and documents exact limits.
