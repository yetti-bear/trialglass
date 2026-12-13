"""One-command ISO 7064 Mod 11-2 checksum-validated ORCID stamper across TrialGlass citation & manuscript files.

Usage:
    python scripts/set_orcid.py 0000-0002-1825-0097
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
ORCID_RE = re.compile(r"^(\d{4})-(\d{4})-(\d{4})-(\d{3}[\dX])$")


def validate_orcid_checksum(orcid: str) -> bool:
    m = ORCID_RE.match(orcid.strip())
    if not m:
        return False
    digits = "".join(m.groups())
    total = 0
    for ch in digits[:-1]:
        total = (total + int(ch)) * 2
    remainder = total % 11
    result = (12 - remainder) % 11
    expected = "X" if result == 10 else str(result)
    return digits[-1] == expected


def stamp_orcid(orcid: str, root: pathlib.Path = REPO_ROOT) -> list[str]:
    orcid = orcid.strip()
    if not validate_orcid_checksum(orcid):
        raise ValueError(f"Invalid ORCID iD or ISO 7064 Mod 11-2 checksum: {orcid!r}")

    updated: list[str] = []

    # 1. CITATION.cff
    cff_path = root / "CITATION.cff"
    if cff_path.is_file():
        cff = cff_path.read_text(encoding="utf-8")
        orcid_url = f"https://orcid.org/{orcid}"
        if "orcid:" in cff:
            new_cff = re.sub(r'orcid:\s*"https://orcid\.org/[^"]+"', f'orcid: "{orcid_url}"', cff)
        else:
            new_cff = cff.replace(
                '    affiliation: "TrialGlass Research Initiative"',
                f'    affiliation: "TrialGlass Research Initiative"\n    orcid: "{orcid_url}"',
            )
        if new_cff != cff:
            cff_path.write_text(new_cff, encoding="utf-8")
            updated.append("CITATION.cff")

    # 2. .zenodo.json & trialglass/dataset_release/zenodo.json
    for rel in (".zenodo.json", "trialglass/dataset_release/zenodo.json"):
        zp = root / rel
        if zp.is_file():
            data = json.loads(zp.read_text(encoding="utf-8"))
            if data.get("creators"):
                data["creators"][0]["orcid"] = orcid
            zp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            updated.append(rel)

    # 3. JOSS paper.md
    joss_path = root / "trialglass" / "manuscript" / "joss" / "paper.md"
    if joss_path.is_file():
        jtxt = joss_path.read_text(encoding="utf-8")
        if "orcid:" in jtxt:
            nj = re.sub(r"orcid:\s*[0-9X-]+", f"orcid: {orcid}", jtxt)
        else:
            nj = jtxt.replace("  - name: Jordan R.D. Yettick", f"  - name: Jordan R.D. Yettick\n    orcid: {orcid}")
        if nj != jtxt:
            joss_path.write_text(nj, encoding="utf-8")
            updated.append("trialglass/manuscript/joss/paper.md")

    return updated


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python scripts/set_orcid.py <0000-0000-0000-0000>", file=sys.stderr)
        return 1
    files = stamp_orcid(sys.argv[1])
    print(f"Stamped verified ORCID {sys.argv[1]} across {len(files)} files: {', '.join(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
