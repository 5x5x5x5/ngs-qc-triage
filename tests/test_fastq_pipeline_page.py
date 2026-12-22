"""Static checks on the in-browser FASTQ pipeline page and its asset script.

These run without a browser or network. The browser run itself is exercised by
web/tests/pipeline.e2e.cjs (Node + Playwright).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "web" / "public" / "fastq-pipeline.html"
TRIAGE_PAGE = ROOT / "web" / "public" / "index.html"

_spec = importlib.util.spec_from_file_location(
    "fetch_wasm_assets", ROOT / "web" / "fetch_wasm_assets.py"
)
assets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(assets)


@pytest.fixture(scope="module")
def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def manifest() -> dict:
    return assets.load_manifest(PAGE)


def _expected_files(tool: dict) -> list[str]:
    programs = [tool["program"]] + ([tool["simd"]] if "simd" in tool else [])
    extensions = ["js", "wasm"] + (["data"] if tool.get("data") else [])
    return [f"{tool['tool']}/{tool['version']}/{p}.{ext}" for p in programs for ext in extensions]


def test_manifest_pins_every_file_each_tool_loads(manifest):
    for name, tool in manifest["tools"].items():
        for rel in _expected_files(tool):
            assert rel in manifest["files"], f"{name}: {rel} has no pinned hash"


def test_manifest_has_no_stray_or_malformed_pins(manifest):
    expected = {rel for tool in manifest["tools"].values() for rel in _expected_files(tool)}
    assert set(manifest["files"]) == expected
    for rel, pin in manifest["files"].items():
        assert re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]), rel
        assert isinstance(pin["bytes"], int) and pin["bytes"] > 0, rel


def test_every_tool_states_a_license_and_source(manifest):
    for name, tool in manifest["tools"].items():
        assert tool["license"], name
        assert tool["source"].startswith("https://"), name


def test_page_policy_allows_only_itself_and_the_engine_cdn(page_text, manifest):
    match = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page_text)
    assert match, "the page must ship a Content-Security-Policy"
    parts = [part.split() for part in match.group(1).split(";") if part.strip()]
    policy = {part[0]: part[1:] for part in parts}
    cdn_origin = re.match(r"https://[^/]+", manifest["cdn"]).group(0)
    assert policy["default-src"] == ["'none'"]
    assert policy["connect-src"] == ["'self'", cdn_origin]
    assert "'unsafe-eval'" not in policy["script-src"]
    assert not any(src.startswith("http") for src in policy["script-src"])


def test_page_loads_no_script_or_style_from_elsewhere(page_text):
    assert not re.search(r"<script[^>]+\bsrc=", page_text)
    assert not re.search(r'<link[^>]+rel="stylesheet"', page_text)


def test_handoff_vocabulary_matches_the_triage_page(page_text):
    def modules(text: str, name: str) -> list[str]:
        block = re.search(rf"const {name} = \[(.*?)\];", text, re.DOTALL)
        assert block, name
        return re.findall(r'"([^"]+)"', block.group(1))

    sent = modules(page_text, "FASTQC_MODULES")
    accepted = modules(TRIAGE_PAGE.read_text(encoding="utf-8"), "HANDOFF_MODULES")
    assert sent == accepted
    assert "Adapter Content" in sent and "Per sequence GC content" in sent


@pytest.mark.parametrize(("block", "length"), [("ref-phix", 5386), ("ref-sarscov2", 29829)])
def test_built_in_reference_sequences_are_intact(page_text, block, length):
    pattern = rf'<script type="text/plain" id="{block}">(.*?)</script>'
    match = re.search(pattern, page_text, re.DOTALL)
    sequence = re.sub(r"\s+", "", match.group(1))
    assert len(sequence) == length
    assert set(sequence) <= set("ACGT")


def test_is_current_checks_size_and_hash(tmp_path):
    target = tmp_path / "tool.wasm"
    target.write_bytes(b"engine bytes")
    pin = {"sha256": hashlib.sha256(b"engine bytes").hexdigest(), "bytes": 12}
    assert assets.is_current(target, pin)
    target.write_bytes(b"engine bytez")
    assert not assets.is_current(target, pin)
    assert not assets.is_current(tmp_path / "absent.wasm", pin)


def test_download_discards_a_file_that_does_not_match_its_pin(tmp_path):
    source = tmp_path / "upstream.wasm"
    source.write_bytes(b"rebuilt upstream")
    pin = {"sha256": hashlib.sha256(b"what the page pinned").hexdigest(), "bytes": 20}
    target = tmp_path / "vendor" / "tool" / "1.0" / "tool.wasm"
    with pytest.raises(ValueError, match="expected sha256"):
        assets.download(source.as_uri(), target, pin)
    assert not target.exists()
    assert list(target.parent.iterdir()) == []


def test_download_keeps_a_matching_file(tmp_path):
    source = tmp_path / "upstream.wasm"
    source.write_bytes(b"what the page pinned")
    pin = {"sha256": hashlib.sha256(b"what the page pinned").hexdigest(), "bytes": 20}
    target = tmp_path / "vendor" / "tool.wasm"
    assets.download(source.as_uri(), target, pin)
    assert target.read_bytes() == b"what the page pinned"


def test_manifest_paths_cannot_escape_the_destination(tmp_path):
    assert assets.safe_target(tmp_path, "fq/0.12.0/fq.wasm").is_relative_to(tmp_path.resolve())
    with pytest.raises(ValueError, match="escapes"):
        assets.safe_target(tmp_path, "../outside.wasm")


def test_check_mode_reports_an_empty_folder_without_downloading(tmp_path, capsys):
    assert assets.main(["--check", "--dest", str(tmp_path)]) == 1
    assert "missing or do not match" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_check_mode_passes_on_a_complete_folder(tmp_path, capsys):
    contents = {"base/1.0.0/base.js": b"glue", "base/1.0.0/base.wasm": b"\x00asm"}
    files = {
        rel: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        for rel, data in contents.items()
    }
    tools = {"base": {"tool": "base", "version": "1.0.0", "program": "base"}}
    stub = {"cdn": "https://example.invalid", "self_hosted": "vendor", "tools": tools}
    stub["files"] = files
    page = tmp_path / "page.html"
    page.write_text(
        f'<script type="application/json" id="engine-manifest">{json.dumps(stub)}</script>',
        encoding="utf-8",
    )
    for rel, data in contents.items():
        (tmp_path / "vendor" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "vendor" / rel).write_bytes(data)
    assert assets.main(["--check", "--page", str(page)]) == 0
    assert "match their pins" in capsys.readouterr().out
