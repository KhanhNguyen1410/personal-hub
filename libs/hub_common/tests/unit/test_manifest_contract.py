"""The JSON Schema in `contracts/` is generated from the model; they must not drift apart."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from hub_common.manifest import MenuItem, ServiceManifest

SCHEMA_FILE = Path(__file__).parents[4] / "contracts" / "manifest.v1.schema.json"
REGENERATE = "uv run python -m hub_common.manifest > contracts/manifest.v1.schema.json"


def test_contract_file_matches_model() -> None:
    committed = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))

    assert committed == ServiceManifest.model_json_schema(), f"regenerate with: {REGENERATE}"


def test_menu_paths_must_live_under_hub() -> None:
    with pytest.raises(ValidationError):
        MenuItem(label="x", path="/admin")


def test_manifest_parses_a_minimal_document() -> None:
    manifest = ServiceManifest.model_validate_json(
        '{"name": "demo", "version": "1", "menu": [{"label": "Demo", "path": "/hub/demo"}]}'
    )

    assert manifest.menu[0].path == "/hub/demo"
