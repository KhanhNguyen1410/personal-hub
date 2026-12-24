"""The list of image digests a release is made of."""

import json
from pathlib import Path

import pytest

from hub_tools.release_manifest import IMAGES, ReleaseError, build_manifest, main

SHA = "0123456789abcdef0123456789abcdef01234567"
DIGEST = "sha256:" + "a" * 64


def digests(**changes: str) -> dict[str, str]:
    return dict.fromkeys(IMAGES, DIGEST) | changes


def test_manifest_names_the_commit() -> None:
    assert build_manifest(SHA, digests())["commit"] == SHA


def test_every_image_is_named_by_digest() -> None:
    images = build_manifest(SHA, digests())["images"]

    assert set(images) == set(IMAGES)
    assert images["core"] == f"ghcr.io/khanhnguyen1410/personal-hub-core@{DIGEST}"


def test_missing_image_is_refused() -> None:
    incomplete = digests()
    del incomplete["web"]

    with pytest.raises(ReleaseError, match="web"):
        build_manifest(SHA, incomplete)


def test_unknown_image_is_refused() -> None:
    with pytest.raises(ReleaseError, match="surprise"):
        build_manifest(SHA, digests(surprise=DIGEST))


@pytest.mark.parametrize("bad", ["", "latest", "sha256:abc", DIGEST.upper(), f"{DIGEST}\n"])
def test_tag_instead_of_digest_is_refused(bad: str) -> None:
    with pytest.raises(ReleaseError, match="core"):
        build_manifest(SHA, digests(core=bad))


@pytest.mark.parametrize("bad", ["main", SHA[:7], f"{SHA}\n"])
def test_short_or_symbolic_commit_is_refused(bad: str) -> None:
    with pytest.raises(ReleaseError, match="commit"):
        build_manifest(bad, digests())


def test_command_writes_the_manifest(tmp_path: Path) -> None:
    target = tmp_path / "manifest.json"

    assert main([SHA, str(target)], {"DIGESTS": json.dumps(digests())}) == 0

    assert json.loads(target.read_text(encoding="utf-8")) == build_manifest(SHA, digests())


@pytest.mark.parametrize("env", [{}, {"DIGESTS": "not json"}, {"DIGESTS": "[]"}])
def test_command_writes_nothing_when_the_digests_are_unusable(
    tmp_path: Path, env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "manifest.json"

    assert main([SHA, str(target)], env) == 1

    assert not target.exists()
    assert "release manifest:" in capsys.readouterr().err
