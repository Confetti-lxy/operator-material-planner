#!/usr/bin/env python3
"""Validate local site assets and catalogue membership against PRTS."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from update_prts_data import prts_catalogues


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=ROOT / "data-audit-report.json")
    args = parser.parse_args()

    requirements = json.loads((DIST / "data/operator_material_requirements.json").read_text(encoding="utf-8"))["operators"]
    metadata_rows = json.loads((DIST / "data/operator_metadata.json").read_text(encoding="utf-8"))["operators"]
    recipes = json.loads((DIST / "data/material_recipes.json").read_text(encoding="utf-8"))["materials"]
    metadata = {row["name"]: row for row in metadata_rows}
    upstream_operators, upstream_materials = prts_catalogues()
    new_operators = sorted(set(upstream_operators) - set(requirements))
    removed_operators = sorted(set(requirements) - set(upstream_operators))
    new_materials = sorted(set(upstream_materials) - set(recipes))
    removed_materials = sorted(set(recipes) - set(upstream_materials))

    missing_metadata = sorted(set(requirements) - set(metadata))
    orphan_metadata = sorted(set(metadata) - set(requirements))
    missing_avatars = sorted(row["name"] for row in metadata_rows if not (DIST / f"assets/operators/{row['id']}.webp").is_file())

    referenced_materials = set()
    for operator in requirements.values():
        for stage in operator.get("elite_materials", {}).values():
            referenced_materials.update(item["name"] for item in stage)
        for ranks in operator.get("mastery_materials", {}).values():
            for stage in ranks.values():
                referenced_materials.update(item["name"] for item in stage)
        for module in operator.get("modules", {}).values():
            for key in ("stage_1", "stage_2", "stage_3"):
                referenced_materials.update(item["name"] for item in module.get(key, []))

    missing_recipes = sorted(referenced_materials - set(recipes))
    missing_material_images = sorted(
        name for name in referenced_materials
        if not (DIST / "assets/materials" / f"{name.replace('/', '／').replace(':', '：')}.png").is_file()
    )
    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "operator_count": len(requirements),
        "metadata_count": len(metadata_rows),
        "catalogue_source": "https://prts.wiki/api.php",
        "upstream_operator_count": len(upstream_operators),
        "upstream_material_count": len(upstream_materials),
        "new_operators": new_operators,
        "removed_operators": removed_operators,
        "new_materials": new_materials,
        "removed_materials": removed_materials,
        "missing_metadata": missing_metadata,
        "orphan_metadata": orphan_metadata,
        "missing_avatars": missing_avatars,
        "missing_recipes": missing_recipes,
        "missing_material_images": missing_material_images,
    }
    report["valid"] = not any(report[key] for key in (
        "new_operators", "removed_operators", "new_materials", "removed_materials",
        "missing_metadata", "orphan_metadata", "missing_avatars", "missing_recipes", "missing_material_images"
    ))
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
