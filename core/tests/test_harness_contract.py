"""Step 01 contract tests: the harness itself must be checkable, not just runnable.

These tests guard the reproducibility promises made in plans/dushu-plan-01.md:
a private pinned CPython 3.12 environment, exactly pinned dependencies, a lockfile that
covers every direct dependency, and sanitized fixtures whose recorded hashes still match.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

CORE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = CORE_ROOT.parent
PYPROJECT_PATH = CORE_ROOT / "pyproject.toml"
LOCK_PATH = CORE_ROOT / "uv.lock"
FIXTURES_ROOT = PROJECT_ROOT / "tests" / "fixtures"
MANIFEST_PATH = FIXTURES_ROOT / "manifest.json"


def load_pyproject() -> dict:
    return tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def direct_dependencies() -> list[str]:
    return list(load_pyproject()["project"]["dependencies"]) + list(
        load_pyproject()["dependency-groups"]["dev"]
    )


def test_core_runs_on_private_python_312():
    """ENV-001: the shipped runtime is a complete CPython 3.12, never the system Python."""
    assert sys.version_info[:2] == (3, 12), (
        f"core must run on CPython 3.12, got {sys.version_info[:3]}. "
        "Use `uv --directory core run ...`, not the system interpreter."
    )
    assert load_pyproject()["project"]["requires-python"] == ">=3.12,<3.13"


def test_every_dependency_is_exactly_pinned():
    unpinned = [dep for dep in direct_dependencies() if "==" not in dep]
    assert unpinned == [], f"unpinned dependencies are not reproducible: {unpinned}"


def test_lockfile_covers_every_direct_dependency():
    assert LOCK_PATH.is_file(), "core/uv.lock is missing; run `uv --directory core lock`"
    lock = tomllib.loads(LOCK_PATH.read_text(encoding="utf-8"))
    assert lock.get("version") == 1 or "revision" in lock, "unexpected uv.lock format"

    locked = {normalize(package["name"]): package["version"] for package in lock.get("package", [])}
    assert locked, "uv.lock contains no packages"

    mismatches = []
    for dep in direct_dependencies():
        name, version = dep.split("==", 1)
        resolved = locked.get(normalize(name))
        if resolved is None:
            mismatches.append(f"{name}: missing from uv.lock")
        elif resolved != version:
            mismatches.append(f"{name}: pinned {version}, locked {resolved}")
    assert mismatches == [], f"lockfile does not match pyproject pins: {mismatches}"


def test_application_metadata_engine_is_available():
    """Design Decision 3: the metadata store is SQLAlchemy + Alembic migrations."""
    import alembic
    import sqlalchemy

    assert sqlalchemy.__version__.startswith("2.")
    assert alembic.__version__


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_fixture_manifest_declares_sanitized_miniature_corpus():
    manifest = _manifest()
    assert manifest["sanitized"] is True
    assert manifest["contains_real_personal_data"] is False
    assert manifest["contains_secrets"] is False
    assert manifest["documents"], "at least one sanitized fixture document is required"
    assert manifest["quality_baseline"]["present_documents"] == len(manifest["documents"])


def test_fixture_hashes_match_files_on_disk():
    mismatches = []
    for document in _manifest()["documents"]:
        path = PROJECT_ROOT / document["path"]
        if not path.is_file():
            mismatches.append(f"{document['path']}: missing")
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != document["sha256"]:
            mismatches.append(
                f"{document['path']}: sha256 {digest} != recorded {document['sha256']}"
            )
        if len(raw) != document["bytes"]:
            mismatches.append(
                f"{document['path']}: {len(raw)} bytes != recorded {document['bytes']}"
            )
    assert mismatches == [], f"fixture drift: {mismatches}"


def test_fixtures_contain_no_secrets():
    manifest = _manifest()
    patterns = [re.compile(p, re.IGNORECASE) for p in manifest["prohibited_patterns"]]
    leaks = []
    for document in manifest["documents"]:
        text = (PROJECT_ROOT / document["path"]).read_text(encoding="utf-8")
        for pattern in patterns:
            if pattern.search(text):
                leaks.append(f"{document['path']}: matches {pattern.pattern}")
    assert leaks == [], f"fixtures must not contain secrets or credentials: {leaks}"


def test_question_baseline_matches_prd_totals():
    """PRD 测试与验收: 300 questions with a fixed category split."""
    baseline = _manifest()["quality_baseline"]
    breakdown = baseline["question_breakdown"]
    assert sum(breakdown.values()) == baseline["target_questions"] == 300
    assert breakdown["unanswerable"] == 40
    assert baseline["target_documents"] == 100
    assert baseline["target_sessions"] == 50
