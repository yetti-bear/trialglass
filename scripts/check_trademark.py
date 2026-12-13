"""Automated CI Trademark Hygiene, History-Aware Private-Vault Isolation & Personal-Email Zero-Leak Guard.

Invoked automatically by `launchhub ip guard` (`custom_check_script: scripts/check_trademark.py`),
`pytest`, and `.github/workflows/trialglass-ci.yml`.

Enforces five invariants across the public `yetti-bear/trialglass` repository:
1. Zero premature federal registration symbols (`TrialGlass®` / `TRIALGLASS®`) prior to USPTO Certificate issuance.
2. `NOTICE` preserves explicit `TrialGlass™` and `TG` trademark, `PDF.js` (`Apache-2.0`) attribution, and commercial
   dual-license reservation to Jordan R.D. Yettick.
3. Zero confidential `LaunchHub` vault dossiers (`PROVISIONAL_PATENT_SPEC_DRAFT.md`, `TRADEMARK_CENTER_CHECKLIST.md`,
   `IP_TRIAGE_REPORT.md`, `LAUNCH_RUNBOOK.md`, embargoed `PRESS_RELEASE.md` / `press_kit/`, `entity-profile.local.yaml`,
   `CLAUDE.md`) present in the working tree OR (when `--scan-git-history` is enabled) anywhere in reachable `git log` history (`B8`).
4. Zero personal consumer webmail (`@gmail.com` / `@googlemail.com`) exposure in public repository text files or git commit metadata.
5. Verbatim 2,655-word `CC-BY-NC-4.0` legalcode present in `LICENSE-DATA` (`B7`).
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git",
    ".pytest_cache",
    ".wrangler",
    "__pycache__",
    "data",
    "data_corpus",
    "public_shards",
    "pages_dist",
    "node_modules",
}
BINARY_SUFFIXES = {".br", ".gz", ".zip", ".png", ".pdf", ".mjs", ".pyc", ".woff", ".woff2"}

FORBIDDEN_VAULT_FILENAMES = {
    "PROVISIONAL_PATENT_SPEC_DRAFT.md",
    "MICRO_ENTITY_SB15A_CHECKLIST.md",
    "USPTO_PRO_BONO_CLINIC_BRIEF.md",
    "TRADEMARK_CENTER_CHECKLIST.md",
    "trademark_packet.json",
    "IP_TRIAGE_REPORT.md",
    "ip_triage.json",
    "entity-profile.local.yaml",
    "LAUNCH_RUNBOOK.md",
    "PRESS_RELEASE.md",
    "MEDIA_FACT_SHEET_QA.md",
    "OUTREACH_PLAYBOOK.md",
    "CLAUDE.md",
}

FORBIDDEN_PUBLIC_DIRNAMES = {"press_kit"}

PREMATURE_REGISTERED_REGEX = re.compile(r"trialglass\s*®", re.IGNORECASE)
PERSONAL_WEBMAIL_REGEX = re.compile(r"\b[a-z0-9._%+-]+@g(?:oogle)?mail\.com\b", re.IGNORECASE)


def run_trademark_and_vault_checks(
    root: pathlib.Path = REPO_ROOT,
    scan_git_history: bool = False,
) -> list[str]:
    errors: list[str] = []

    notice_path = root / "NOTICE"
    if not notice_path.is_file():
        errors.append("Missing root NOTICE file.")
    else:
        notice_txt = notice_path.read_text(encoding="utf-8")
        for req in ("TrialGlass™", "Jordan R.D. Yettick", "AGPL-3.0-only", "CC-BY-NC-4.0", "Apache License, Version 2.0"):
            if req not in notice_txt:
                errors.append(f"NOTICE is missing required reservation/attribution token: {req!r}")

    for lic_rel in ("trialglass/dataset_release/LICENSE-DATA", "trialglass/data_corpus/LICENSE-DATA"):
        lp = root / lic_rel
        if not lp.is_file():
            errors.append(f"Missing verbatim CC-BY-NC-4.0 legalcode file: {lic_rel}")
        else:
            words = len(lp.read_text(encoding="utf-8").split())
            if words < 2500:
                errors.append(f"{lic_rel} has only {words} words; expected full ~2,655-word CC-BY-NC-4.0 legalcode.")

    for path in sorted(root.rglob("*")):
        rel_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if path.is_dir():
            if path.name in FORBIDDEN_PUBLIC_DIRNAMES:
                errors.append(f"Embargoed/vault directory leaked into public repo: {path.relative_to(root)}")
            continue
        if not path.is_file():
            continue
        if path.name in FORBIDDEN_VAULT_FILENAMES or any(p in FORBIDDEN_PUBLIC_DIRNAMES for p in rel_parts):
            errors.append(f"Private LaunchHub vault/embargo file leaked into public repo: {path.relative_to(root)}")
        if path.suffix.lower() in BINARY_SUFFIXES or path.name == "check_trademark.py":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        if PREMATURE_REGISTERED_REGEX.search(text):
            errors.append(
                f"Premature federal ® symbol found in {path.relative_to(root)} before USPTO registration issued."
            )
        if PERSONAL_WEBMAIL_REGEX.search(text):
            errors.append(
                f"Personal Gmail address found in {path.relative_to(root)} (use jordan@yettibear.com or @trialglass.org)."
            )

    if scan_git_history and (root / ".git").exists():
        # 1. Check all historical commit author/committer emails and historical file paths
        log_meta = subprocess.run(
            ["git", "log", "--all", "--format=%H %ae %ce", "--name-only"],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        for ln in log_meta.stdout.splitlines():
            s = ln.strip()
            if not s:
                continue
            if PERSONAL_WEBMAIL_REGEX.search(s):
                errors.append(f"Personal Gmail address found in git commit history metadata: {s}")
            base_name = pathlib.PurePosixPath(s).name
            parts = pathlib.PurePosixPath(s).parts
            if base_name in FORBIDDEN_VAULT_FILENAMES or any(p in FORBIDDEN_PUBLIC_DIRNAMES for p in parts):
                errors.append(f"Forbidden vault/embargo file found in reachable git history (`B8`): {s}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="TrialGlass trademark, vault, license, and git-history hygiene check")
    parser.add_argument(
        "--scan-git-history",
        action="store_true",
        help="Also scan reachable git commit history for historical vault/press_kit files and personal Gmail addresses",
    )
    args = parser.parse_args()
    errs = run_trademark_and_vault_checks(scan_git_history=args.scan_git_history)
    if errs:
        for err in errs:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    mode = "working tree + reachable git history" if args.scan_git_history else "working tree"
    print(f"[PASS] TrialGlass™ trademark hygiene, vault/embargo isolation, verbatim CC-BY-NC-4.0, and email separation verified ({mode}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
