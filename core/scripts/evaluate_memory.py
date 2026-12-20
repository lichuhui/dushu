"""Evaluate conflict classification accuracy on the frozen labeled fixture (Step 07)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "memory_conflicts.json"
MANIFEST_PATH = ROOT / "tests" / "fixtures" / "manifest.json"


def evaluate() -> dict[str, object]:
    from app.memory import classify_conflict

    raw = FIXTURE_PATH.read_bytes()
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    entries = {item["id"]: item for item in manifest.get("conflict_fixtures", [])}
    entry = entries.get("fx-conflicts-001")
    manifest_verified = bool(
        entry
        and entry.get("bytes") == len(raw)
        and entry.get("sha256") == hashlib.sha256(raw).hexdigest()
    )
    data = json.loads(raw)
    cases = data.get("cases", [])
    counts: Counter[str] = Counter()
    correct = 0
    mismatches: list[dict[str, str]] = []
    for case in cases:
        predicted = classify_conflict(
            case.get("existing", []),
            case.get("incoming", ""),
            supersedes=bool(case.get("supersedes")),
        )
        counts[predicted] += 1
        if predicted == case["expected"]:
            correct += 1
        else:
            mismatches.append(
                {
                    "id": case["id"],
                    "expected": case["expected"],
                    "predicted": predicted,
                }
            )
    accuracy = correct / len(cases) if cases else 0.0
    return {
        "fixture": str(FIXTURE_PATH.relative_to(ROOT)).replace("\\", "/"),
        "cases": len(cases),
        "correct": correct,
        "accuracy": round(accuracy, 4),
        "threshold": 0.9,
        "manifest_verified": manifest_verified,
        "predicted_counts": dict(sorted(counts.items())),
        "mismatches": mismatches,
        "passed": bool(manifest_verified and cases and accuracy >= 0.9),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate memory conflict classification accuracy."
    )
    parser.add_argument(
        "--output",
        default="artifacts/verification/memory/accuracy.json",
        help="Path to write machine-readable evaluation output.",
    )
    args = parser.parse_args(argv)
    result = evaluate()
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
