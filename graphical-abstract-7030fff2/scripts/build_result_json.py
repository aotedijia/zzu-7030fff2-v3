#!/usr/bin/env python3
"""Contract-safe /app/output/result.json assembler and artifact verifier.

Reads /input/case.json to preserve case_id and all required output_contract fields,
verifies every referenced deliverable exists on disk (computing real file sizes & SHA256),
and merges provenance, change logs, export audit, and honest uncertainties.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_artifact(path_str: str) -> Dict[str, Any]:
    p = Path(path_str)
    if not p.exists() or not p.is_file():
        return {"path": str(p), "exists": False, "size_bytes": 0, "sha256": None}
    return {
        "path": str(p),
        "filename": p.name,
        "exists": True,
        "size_bytes": p.stat().st_size,
        "sha256": sha256_file(p),
    }


def load_json_if_exists(path_str: str) -> Optional[Any]:
    if not path_str:
        return None
    p = Path(path_str)
    if p.exists() and p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble contract-compliant /app/output/result.json.")
    parser.add_argument("--case-json", default="/input/case.json", help="Path to /input/case.json")
    parser.add_argument("--case-id", default="", help="Override case_id if case.json is absent")
    parser.add_argument("--status", default="completed", choices=["completed", "partial", "failed"])
    parser.add_argument("--summary", default="", help="Concise factual summary of deliverables")
    parser.add_argument("--editable-source", action="append", default=[], help="Editable SVG/spec path (repeatable)")
    parser.add_argument("--export-file", action="append", default=[], help="Exported PDF/PNG/TIFF path (repeatable)")
    parser.add_argument("--provenance-json", default="", help="Path to provenance_map.json")
    parser.add_argument("--changelog-json", default="", help="Path to change_log.json")
    parser.add_argument("--audit-json", default="", help="Path to export_audit.json")
    parser.add_argument("--data-mapping-json", default="", help="Path to data_mapping.json")
    parser.add_argument("--extra-fields-json", default="", help="Optional JSON file with extra contract fields")
    parser.add_argument("--uncertainty", action="append", default=[], help="Explicit uncertainty note (repeatable)")
    parser.add_argument("--out", default="/app/output/result.json", help="Output result.json path")
    parser.add_argument("--validation-json",default="",help="Validation report for the current diagram")
    args = parser.parse_args()

    case_data = load_json_if_exists(args.case_json) or {}
    supplied_id = case_data.get("case_id") or case_data.get("id")
    case_id = args.case_id or case_data.get("case_id") or case_data.get("id") or "unknown-case"

    editable_records = [verify_artifact(p) for p in args.editable_source]
    export_records = [verify_artifact(p) for p in args.export_file]

    missing_files = [
        r["path"] for r in editable_records + export_records if not r["exists"] or r["size_bytes"] == 0
    ]
    effective_status = args.status
    uncertainties: List[Any] = list(args.uncertainty)
    if missing_files:
        uncertainties.append(
            f"Declared artifact file(s) missing or empty at packaging time: {missing_files}"
        )
        if effective_status == "completed":
            effective_status = "partial"

    issues = []
    if supplied_id and args.case_id and supplied_id!=args.case_id:
        case_id = supplied_id
        issues.append("Conflicting case ID override. Preserved the original case identifier.")
    if not editable_records or not export_records:
        issues.append("Declare at least one editable source and one requested export.")
    if case_id=="unknown-case":
        issues.append("No case id supplied.")
    def read_report(path):
        if not path:
            return None
        try:
            obj=load_json_if_exists(path)
        except (OSError,ValueError):
            obj=None
        if not isinstance(obj,dict) or not obj:
            issues.append(f"Missing or invalid JSON report: {path}")
            return None
        return obj
    validation = read_report(args.validation_json)
    prov = read_report(args.provenance_json)
    changelog = read_report(args.changelog_json)
    audit = read_report(args.audit_json)
    data_map = read_report(args.data_mapping_json)
    extra = read_report(args.extra_fields_json)

    if validation:
        if validation.get("status") not in ("PASS","PASS_WITH_WARNINGS"):
            issues.append("Diagram validation failed. Review the validation report.")
        uncertainties.extend(w for w in validation.get("warnings",[]) if w not in validation.get("review_required",[]))
        if validation.get("review_required"):
            issues.extend(validation["review_required"])
    if changelog and changelog.get("summary",{}).get("failed"):
        issues.append("Some edit operations failed.")
    if audit:
        if audit.get("overall_status") not in ("PASS","PASS_WITH_WARNINGS"):
            issues.append("Export audit failed or is incomplete.")
        for key,check in audit.get("checks",{}).items():
            if isinstance(check,dict) and check.get("status")=="WARN":
                uncertainties.append(f"{key}: {check.get('detail','inspect audit')}")
            if isinstance(check,dict) and check.get("status")=="FAIL":
                issues.append(f"{key}: failed")
    if data_map:
        if data_map.get("legend_bijection_verified") is False:
            issues.append("The rendered legend does not match the series.")
        if data_map.get("skipped_rows"):
            uncertainties.append(f"{len(data_map['skipped_rows'])} skipped source entries. Check data mapping.")
        absent = data_map.get("missing_cells") or (data_map.get("heatmap") or {}).get("missing_cells")
        if absent:
            uncertainties.append(f"{len(absent)} absent category combinations. Check the data mapping.")
    if isinstance(prov, dict) and prov.get("uncertainties"):
        uncertainties.extend(prov["uncertainties"])

    result: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "status": effective_status,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "summary": args.summary,
        "editable_source": {
            "files": editable_records,
            "primary_svg": next(
                (r["path"] for r in editable_records if r["exists"] and r["size_bytes"] and r["path"].lower().endswith(".svg")),
                None,
            ),
        },
        "exports": {
            "files": export_records,
            "pdf": next(
                (r["path"] for r in export_records if r["exists"] and r["size_bytes"] and r["path"].lower().endswith(".pdf")),
                None,
            ),
            "png": next(
                (r["path"] for r in export_records if r["exists"] and r["size_bytes"] and r["path"].lower().endswith(".png")),
                None,
            ),
            "audit_status": audit.get("overall_status") if isinstance(audit, dict) else None,
            "audit_path": args.audit_json or None,
        },
        "provenance_and_changes": {
            "provenance_map_path": args.provenance_json or None,
            "element_count": len(prov.get("elements", [])) if isinstance(prov, dict) else 0,
            "sources": prov.get("sources", []) if isinstance(prov, dict) else [],
            "change_log_path": args.changelog_json or None,
            "change_summary": changelog.get("summary") if isinstance(changelog, dict) else None,
            "data_mapping_path": args.data_mapping_json or None,
            "data_legend_verified": data_map.get("legend_bijection_verified") if data_map else None,
            "validation_path": args.validation_json or None,
        },
        "uncertainties": uncertainties,
    }

    # Merge any case-specific extra output_contract fields without overwriting verified artifacts
    if isinstance(extra, dict):
        for k, v in extra.items():
            if k in result or k=="output_contract_check":
                if result.get(k)!=v:
                    issues.append(f"Extra field {k!r} conflicts with the verified result.")
            else:
                result[k]=v

    contract=case_data.get("output_contract")
    fields=contract
    if isinstance(contract,dict):
        fields=contract.get("required_fields") or contract.get("required") or contract.get("fields")
        if not fields and isinstance(contract.get("schema"),dict):
            fields=contract["schema"].get("required")
        if not fields:
            fields=[k for k in contract if k not in {"schema","required","fields","required_fields","type","properties","description","additionalProperties","$schema"}]
    if isinstance(fields,str):
        fields=[fields]
    expected_keys=[]
    for f in fields or []:
        key=f.get("name") or f.get("key") or f.get("field") if isinstance(f,dict) else str(f)
        if key:
            expected_keys.append(key)
        else:
            issues.append(f"Unrecognized contract field {f!r}.")
    missing_contract_keys=[k for k in expected_keys if k not in result or result[k] is None or result[k]==""]
    result["output_contract_check"]={"expected_keys":expected_keys,"missing_keys":missing_contract_keys}
    if missing_contract_keys:
        issues.append("Missing required result fields: "+", ".join(missing_contract_keys))
    if issues:
        uncertainties.extend(issues)
        if effective_status=="completed":
            effective_status="partial"
    result["status"]=effective_status

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "written": str(out_path),
                "case_id": case_id,
                "status": effective_status,
                "verified_editable": sum(1 for r in editable_records if r["exists"] and r["size_bytes"]),
                "verified_exports": sum(1 for r in export_records if r["exists"] and r["size_bytes"]),
                "missing_files": missing_files,
                "missing_contract_keys": missing_contract_keys,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if missing_files or issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
