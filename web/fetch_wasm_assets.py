#!/usr/bin/env python3
"""Download the WebAssembly tool builds that web/public/fastq-pipeline.html runs.

The page pins every engine file by SHA-256 in its "engine-manifest" block. By default it downloads
those files from the biowasm CDN. Once this script has filled web/public/vendor/biowasm/, the page
serves the files itself and makes no request to any other site.

    python web/fetch_wasm_assets.py            # download and verify
    python web/fetch_wasm_assets.py --check    # verify what is already there, download nothing

Only the standard library is used. A file whose hash does not match the pin is never left in place.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent
DEFAULT_PAGE = WEB_DIR / "public" / "fastq-pipeline.html"
MANIFEST_RE = re.compile(
    r'<script type="application/json" id="engine-manifest">(.*?)</script>', re.DOTALL
)


def load_manifest(page: Path) -> dict:
    """Return the engine manifest embedded in the pipeline page."""
    match = MANIFEST_RE.search(page.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"No engine-manifest block found in {page}")
    manifest = json.loads(match.group(1))
    for key in ("cdn", "self_hosted", "tools", "files"):
        if key not in manifest:
            raise ValueError(f"engine-manifest in {page} has no '{key}' entry")
    return manifest


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_current(path: Path, pin: dict) -> bool:
    """True when the file exists with the pinned size and hash."""
    if not path.is_file() or path.stat().st_size != pin["bytes"]:
        return False
    return sha256_of(path) == pin["sha256"]


def safe_target(dest: Path, rel: str) -> Path:
    """Resolve a manifest path under dest, refusing anything that would land outside it."""
    target = (dest / rel).resolve()
    if dest.resolve() not in target.parents:
        raise ValueError(f"Manifest path escapes the destination folder: {rel}")
    return target


def download(url: str, target: Path, pin: dict) -> None:
    """Fetch url to target, keeping it only if it matches the pin."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "fetch-wasm-assets"})
    with urllib.request.urlopen(request, timeout=120) as response:
        partial.write_bytes(response.read())
    got = sha256_of(partial)
    if got != pin["sha256"] or partial.stat().st_size != pin["bytes"]:
        partial.unlink()
        raise ValueError(
            f"{url}: expected sha256 {pin['sha256']} ({pin['bytes']} bytes), got {got}. "
            "The pinned build has changed upstream; review the page's pins before using it."
        )
    partial.replace(target)


def licenses_text(manifest: dict) -> str:
    lines = [
        "# Third-party WebAssembly builds in this folder",
        "",
        "Compiled and published by the biowasm project (https://biowasm.com, MIT). Each tool",
        "keeps its own license. Trim Galore and the FastQC-Rust library inside it are GPL-3.0:",
        "if you publish this folder you are distributing those binaries, so keep this file and",
        "the source links with them.",
        "",
        "| Tool | Version | License | Source |",
        "|---|---|---|---|",
    ]
    for name, tool in manifest["tools"].items():
        lines.append(f"| {name} | {tool['version']} | {tool['license']} | {tool['source']} |")
    lines += [
        "",
        f"Downloaded from {manifest['cdn']} and verified against the SHA-256 pins in",
        "fastq-pipeline.html.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--page", type=Path, default=DEFAULT_PAGE, help="pipeline page holding the manifest"
    )
    parser.add_argument(
        "--dest", type=Path, default=None, help="folder to fill (default: next to the page)"
    )
    parser.add_argument(
        "--check", action="store_true", help="verify existing files only; download nothing"
    )
    args = parser.parse_args(argv)

    manifest = load_manifest(args.page)
    dest = args.dest or args.page.parent / manifest["self_hosted"]
    missing: list[str] = []
    fetched = 0
    for rel, pin in sorted(manifest["files"].items()):
        target = safe_target(dest, rel)
        if is_current(target, pin):
            continue
        if args.check:
            missing.append(rel)
            continue
        print(f"fetching {rel} ({pin['bytes']:,} bytes)")
        download(f"{manifest['cdn']}/{rel}", target, pin)
        fetched += 1

    if args.check:
        if missing:
            total = len(manifest["files"])
            print(f"{len(missing)} of {total} engine files are missing or do not match:")
            for rel in missing:
                print(f"  {rel}")
            return 1
        print(f"All {len(manifest['files'])} engine files in {dest} match their pins.")
        return 0

    # The page looks for manifest.json to decide that this folder is complete, so write it last.
    (dest / "LICENSES.md").write_text(licenses_text(manifest), encoding="utf-8")
    (dest / "manifest.json").write_text(
        json.dumps({"files": manifest["files"]}, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    total = sum(pin["bytes"] for pin in manifest["files"].values())
    count = len(manifest["files"])
    print(f"{count} engine files verified in {dest} ({total / 1e6:.1f} MB, {fetched} downloaded).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
