"""
Automated integrity, provenance, and third-party license verification for browser_runner/.

Tracks SIX distinct compliance dimensions per artifact (never collapsed into a single
overloaded `verified` boolean):
  1. integrity_status            — exact byte size & SHA-256 match on disk
  2. source_revision_status      — upstream source revision / commit traceability
  3. build_documented_status     — build process & patches documented
  4. reproducibility_status      — bit-for-bit vs functionally equivalent vs unverified
  5. corresponding_source_status — corresponding-source availability
  6. legal_review_status         — qualified legal review status

Default mode validates file integrity, manifest schema completeness, unmanifested files,
substantive license/notice markers, full-length SHA-256 digests in THIRD_PARTY_NOTICES.md,
and zero truncated hex placeholders, while printing warnings for any unresolved
provenance, source-delivery, or pending legal-review state.

Strict mode (`--strict-provenance`) exits non-zero whenever ANY required compliance
dimension remains unresolved, unverified, locally-only, or pending qualified legal review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

TRUNCATED_HEX_RE = re.compile(r"`[0-9A-Fa-f]{12,63}\.\.\.`")
SHA256_RE = re.compile(r"^[0-9A-Fa-f]{64}$")

ALLOWED_INTEGRITY = {"verified"}
ALLOWED_SOURCE_REVISION = {
    "verified_exact_commit",
    "verified_source_built_with_patches",
    "verified_npm_receipt",
    "unmodified_official_release",
    "project_source",
    "candidate_commit_unverified",
    "unresolved",
}
ALLOWED_BUILD_DOCUMENTED = {
    "documented",
    "upstream_release_artifact",
    "not_applicable_project_code",
    "undocumented",
}
ALLOWED_REPRODUCIBILITY = {
    "bit_for_bit_reproducible",
    "functionally_equivalent_not_bit_for_bit",
    "upstream_binary_not_rebuilt",
    "not_applicable_project_code",
    "partial_reproduction",
    "unable_to_reproduce",
    "unverified",
}
ALLOWED_CORRESPONDING_SOURCE = {
    "published_with_release",
    "prepared_external_archive_unpublished",
    "included_in_repo",
    "upstream_available",
    "not_required_permissive_or_project",
    "unresolved",
}
ALLOWED_LEGAL_REVIEW = {
    "completed_approved",
    "not_required_project_code",
    "pending_qualified_review",
}

STRICT_BLOCKING_SOURCE = {"candidate_commit_unverified", "unresolved"}
STRICT_BLOCKING_BUILD = {"undocumented"}
STRICT_BLOCKING_REPRO = {"partial_reproduction", "unable_to_reproduce", "unverified"}
STRICT_BLOCKING_CSOURCE = {"prepared_external_archive_unpublished", "unresolved"}
STRICT_BLOCKING_LEGAL = {"pending_qualified_review"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def verify_manifest(
    runner_dir: Path,
    *,
    strict_provenance: bool = False,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    manifest_path = runner_dir / "artifact_manifest.json"
    notices_path = runner_dir / "THIRD_PARTY_NOTICES.md"

    if not manifest_path.is_file():
        return [f"Missing manifest: {manifest_path}"], warnings
    if not notices_path.is_file():
        return [f"Missing notices file: {notices_path}"], warnings

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Invalid JSON in {manifest_path.name}: {exc}"], warnings

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        return ["Manifest 'artifacts' must be a non-empty list."], warnings

    managed_subdirs = manifest.get("managed_subdirs", ["assets", "compat", "workers"])
    runner_root = runner_dir.resolve()
    manifested_paths: set[str] = set()
    notices_text = notices_path.read_text(encoding="utf-8")
    notices_upper = notices_text.upper()

    for entry in artifacts:
        rel = entry.get("path")
        if not isinstance(rel, str) or not rel or "\\" in rel or rel.startswith("/"):
            errors.append(f"Invalid artifact path in manifest: {rel!r}")
            continue
        if rel in manifested_paths:
            errors.append(f"Duplicate artifact path in manifest: {rel}")
            continue
        manifested_paths.add(rel)

        # Forbid collapsing compliance into a single overloaded boolean
        if "verified" in entry:
            errors.append(f"Overloaded 'verified' field is forbidden for {rel}; use explicit status fields.")

        full_path = (runner_dir / rel).resolve()
        try:
            full_path.relative_to(runner_root)
        except ValueError:
            errors.append(f"Artifact path escapes runner directory: {rel}")
            continue

        if not full_path.is_file():
            errors.append(f"Missing artifact file: {rel}")
            continue

        expected_bytes = entry.get("bytes")
        actual_bytes = full_path.stat().st_size
        if not isinstance(expected_bytes, int) or actual_bytes != expected_bytes:
            errors.append(
                f"Byte size mismatch for {rel}: expected {expected_bytes}, got {actual_bytes}"
            )

        expected_sha = str(entry.get("sha256") or "").upper()
        if not SHA256_RE.match(expected_sha):
            errors.append(f"Invalid SHA-256 format in manifest for {rel}: {expected_sha!r}")
        else:
            actual_sha = sha256_file(full_path)
            if actual_sha != expected_sha:
                errors.append(
                    f"SHA-256 mismatch for {rel}: expected {expected_sha}, got {actual_sha}"
                )

        # Validate the 6 explicit compliance status dimensions
        checks = [
            ("integrity_status", ALLOWED_INTEGRITY, set()),
            ("source_revision_status", ALLOWED_SOURCE_REVISION, STRICT_BLOCKING_SOURCE),
            ("build_documented_status", ALLOWED_BUILD_DOCUMENTED, STRICT_BLOCKING_BUILD),
            ("reproducibility_status", ALLOWED_REPRODUCIBILITY, STRICT_BLOCKING_REPRO),
            ("corresponding_source_status", ALLOWED_CORRESPONDING_SOURCE, STRICT_BLOCKING_CSOURCE),
            ("legal_review_status", ALLOWED_LEGAL_REVIEW, STRICT_BLOCKING_LEGAL),
        ]
        for field, allowed, strict_blockers in checks:
            val = entry.get(field)
            if val not in allowed:
                errors.append(f"Invalid or missing {field} for {rel}: {val!r}")
            elif val in strict_blockers:
                msg = f"Unresolved gate {field}={val}: {rel}"
                if strict_provenance:
                    errors.append(msg)
                else:
                    warnings.append(msg)

        if not entry.get("source"):
            errors.append(f"Missing 'source' reference for {rel}")
        if not entry.get("license"):
            errors.append(f"Missing 'license' classification for {rel}")

        if entry.get("notice_required"):
            if rel not in notices_text:
                errors.append(f"THIRD_PARTY_NOTICES.md missing required path: {rel}")
            if expected_sha and expected_sha not in notices_upper:
                errors.append(f"THIRD_PARTY_NOTICES.md missing full SHA-256 for: {rel}")

    # Detect unmanifested files under managed subdirectories
    for subdir in managed_subdirs:
        base = runner_dir / subdir
        if not base.is_dir():
            errors.append(f"Missing managed subdirectory: {subdir}")
            continue
        for item in sorted(base.rglob("*")):
            if item.is_file():
                rel = item.relative_to(runner_dir).as_posix()
                if rel not in manifested_paths:
                    errors.append(f"Unmanifested file found under {subdir}/: {rel}")

    # Verify substantive markers inside retained license/notice files
    required_markers = manifest.get("required_license_markers", {})
    for rel, markers in required_markers.items():
        license_path = runner_dir / rel
        if not license_path.is_file():
            errors.append(f"Missing required license/notice file: {rel}")
            continue
        content = license_path.read_text(encoding="utf-8", errors="replace")
        min_len = 60 if "NOTICE" in Path(rel).name.upper() else 200
        if len(content.strip()) < min_len:
            errors.append(f"License/notice file appears unexpectedly short/stubbed: {rel}")
            continue
        for marker in markers:
            if marker not in content:
                errors.append(f"License/notice file {rel} missing expected marker: {marker!r}")

    # Verify required notice disclosures and no truncated SHA-256 digests
    for term in manifest.get("required_notice_terms", []):
        if term not in notices_text:
            errors.append(f"THIRD_PARTY_NOTICES.md missing required disclosure term: {term!r}")

    truncated_matches = TRUNCATED_HEX_RE.findall(notices_text)
    if truncated_matches:
        errors.append(
            f"THIRD_PARTY_NOTICES.md contains truncated hex digests: {', '.join(truncated_matches)}"
        )

    # Cross-check Clang upstream asset-receipts.json where present
    receipts_path = runner_dir / "assets" / "clang" / "asset-receipts.json"
    if receipts_path.is_file():
        receipts = json.loads(receipts_path.read_text(encoding="utf-8"))
        for key, meta in receipts.items():
            if key.startswith("objective-c/"):
                continue
            rel = f"assets/clang/{key}"
            file_path = runner_dir / rel
            if not file_path.is_file():
                errors.append(f"Clang receipt asset missing: {rel}")
                continue
            if file_path.stat().st_size != meta.get("bytes"):
                errors.append(f"Clang receipt byte mismatch: {rel}")
            if sha256_file(file_path).lower() != str(meta.get("sha256", "")).lower():
                errors.append(f"Clang receipt SHA-256 mismatch: {rel}")

    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify browser_runner artifact manifest and notices.")
    parser.add_argument(
        "--runner-dir",
        default=str(Path(__file__).resolve().parent.parent / "browser_runner"),
        help="Path to browser_runner directory.",
    )
    parser.add_argument(
        "--strict-provenance",
        action="store_true",
        help="Fail if any artifact has unresolved provenance, source delivery, or pending legal review.",
    )
    args = parser.parse_args(argv)

    runner_dir = Path(args.runner_dir)
    errors, warnings = verify_manifest(runner_dir, strict_provenance=args.strict_provenance)

    for warning in warnings:
        print(f"WARNING: {warning}")
    if errors:
        print(f"FAILED: {len(errors)} manifest/license verification error(s):")
        for error in errors:
            print(f"  - {error}")
        return 1

    print(
        f"PASSED: browser_runner manifest and THIRD_PARTY_NOTICES.md verified "
        f"({len(warnings)} open provenance/source/legal warning(s), strict_provenance={args.strict_provenance})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
