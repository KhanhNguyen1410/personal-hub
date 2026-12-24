"""The staging secrets file with the real `sops` and throwaway `age` keys."""

import json
import os
import subprocess
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

from core.adapters.keys.keyring import load_keyring
from hub_tools import age_key, encrypted_secrets, staging_secrets
from hub_tools.age_key import create_key
from hub_tools.sops import SOPS_IMAGE, SecretsError
from hub_tools.staging_secrets import GENERATED, SIGNING_KEYS, main

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
TIMEOUT_SECONDS: Final = 60


@dataclass(frozen=True, slots=True, kw_only=True)
class Workspace:
    """A copy of the repository's `.sops.yaml` with both recipients filled in."""

    config: Path
    target: Path
    khanh: Path
    vps: Path

    def run(self, *args: str) -> int:
        return main(["--config", str(self.config), "--target", str(self.target), *args])

    def decrypt(self, identity: Path) -> dict[str, Any]:
        """What the server does at deploy time: JSON on stdout, nothing on disk."""
        document: dict[str, Any] = json.loads(
            _sops_decrypt(self.target, identity, "--output-type", "json")
        )
        return document

    def fill_recipients(self, khanh: str, vps: str) -> None:
        text = (ROOT / ".sops.yaml").read_text(encoding="utf-8")
        for name, key in (("&khanh", khanh), ("&staging_vps", vps)):
            assert f'{name} ""' in text or f'{name} "age1' in text
            text = "\n".join(
                f"{line.split(name, maxsplit=1)[0]}{name} {key}" if f"{name} " in line else line
                for line in text.splitlines()
            )
        self.config.write_text(text + "\n", encoding="utf-8")


def _sops_decrypt(target: Path, identity: Path, *options: str) -> str:
    command = [
        *("docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}"),
        *("-v", f"{target.parent}:/secrets:ro", "-v", f"{identity}:/age.txt:ro"),
        *("-e", "SOPS_AGE_KEY_FILE=/age.txt", SOPS_IMAGE),
        *("decrypt", *options, f"/secrets/{target.name}"),
    ]
    result = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
    )
    return result.stdout


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    space = Workspace(
        config=tmp_path / ".sops.yaml",
        target=tmp_path / "deploy" / "secrets" / "staging.enc.yaml",
        khanh=tmp_path / "keys" / "khanh.txt",
        vps=tmp_path / "keys" / "vps.txt",
    )
    space.fill_recipients(create_key(space.khanh), create_key(space.vps))
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(space.khanh))
    return space


def test_file_is_encrypted_for_both_recipients(workspace: Workspace) -> None:
    assert workspace.run() == 0

    by_khanh, by_vps = workspace.decrypt(workspace.khanh), workspace.decrypt(workspace.vps)

    assert by_khanh == by_vps
    assert set(by_vps["env"]) == set(GENERATED)
    assert encrypted_secrets.main([str(workspace.target)]) == 0


def test_the_first_run_needs_no_private_key(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(tmp_path / "absent"))

    assert workspace.run() == 0


def test_second_run_keeps_existing_values(workspace: Workspace) -> None:
    workspace.run()
    before = workspace.target.read_bytes()

    assert workspace.run() == 0

    assert workspace.target.read_bytes() == before


def test_a_new_name_is_added_without_touching_the_others(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as earlier:
        earlier.setattr(staging_secrets, "GENERATED", GENERATED[:-1])
        workspace.run()
    before = workspace.decrypt(workspace.khanh)

    assert workspace.run() == 0

    after = workspace.decrypt(workspace.vps)
    assert after["env"].pop(GENERATED[-1])
    assert after == before


def test_only_names_are_printed(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    workspace.run()
    workspace.run("--rotate", GENERATED[0], SIGNING_KEYS)

    printed = "".join(capsys.readouterr())
    document = workspace.decrypt(workspace.khanh)
    values = [*document["env"].values(), *document[SIGNING_KEYS].values()]
    assert all(name in printed for name in GENERATED)
    assert not any(line in printed for value in values for line in value.splitlines())


def test_rotating_one_secret_leaves_the_others_alone(workspace: Workspace) -> None:
    workspace.run()
    before = workspace.decrypt(workspace.khanh)

    assert workspace.run("--rotate", GENERATED[0]) == 0

    after = workspace.decrypt(workspace.vps)
    assert after["env"].pop(GENERATED[0]) != before["env"].pop(GENERATED[0])
    assert after == before


def test_rotating_the_signing_key_keeps_the_previous_one(workspace: Workspace) -> None:
    workspace.run()
    [first] = workspace.decrypt(workspace.khanh)[SIGNING_KEYS]

    workspace.run("--rotate", SIGNING_KEYS)
    second = max(workspace.decrypt(workspace.khanh)[SIGNING_KEYS])
    workspace.run("--rotate", SIGNING_KEYS)

    kids = sorted(workspace.decrypt(workspace.khanh)[SIGNING_KEYS])
    assert len(kids) == 2
    assert kids[0] == second
    assert first < second < kids[1]


def test_core_accepts_the_signing_keys_of_the_file(workspace: Workspace, tmp_path: Path) -> None:
    workspace.run()
    keys_dir = tmp_path / "core-keys"
    keys_dir.mkdir()
    for kid, pem in workspace.decrypt(workspace.vps)[SIGNING_KEYS].items():
        path = keys_dir / f"{kid}.pem"
        path.write_text(pem, encoding="utf-8")
        path.chmod(0o400)

    keyring = load_keyring(keys_dir, strict_permissions=True)

    assert list(keyring.private_keys) == [keyring.signing_kid]


def test_a_typed_secret_is_stored_without_being_shown(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace.run()
    typed = 'to"ken:with $odd \\ characters'
    monkeypatch.setattr(staging_secrets, "getpass", lambda _: typed)

    assert workspace.run("--enter", "HUB_ALERT_BOT_TOKEN") == 0

    assert workspace.decrypt(workspace.vps)["env"]["HUB_ALERT_BOT_TOKEN"] == typed
    assert typed not in "".join(capsys.readouterr())


def test_a_changed_recipient_must_be_applied_on_purpose(
    workspace: Workspace, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace.run()
    before = workspace.decrypt(workspace.khanh)
    new_vps = tmp_path / "keys" / "new-vps.txt"
    khanh_public = yaml.safe_load(workspace.config.read_text("utf-8"))["recipients"]["khanh"]
    workspace.fill_recipients(khanh_public, create_key(new_vps))

    refused = workspace.run()

    assert refused == 1
    assert "make staging-recipients" in capsys.readouterr().err
    assert workspace.run("--update-recipients") == 0
    assert workspace.decrypt(new_vps) == before
    with pytest.raises(subprocess.CalledProcessError):
        workspace.decrypt(workspace.vps)


def test_changing_the_file_without_the_private_key_says_so(
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace.run()
    before = workspace.target.read_bytes()
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(tmp_path / "absent"))

    assert workspace.run("--rotate", GENERATED[0]) == 1

    assert "private age key" in capsys.readouterr().err
    assert workspace.target.read_bytes() == before


def test_an_age_key_is_private_and_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "age" / "keys.txt"
    create_key(path)
    before = path.read_bytes()

    with pytest.raises(SecretsError, match="already exists"):
        create_key(path)

    assert path.read_bytes() == before
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_the_age_key_command_shows_only_the_public_half(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "age" / "keys.txt"
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(path))

    first, second = age_key.main(), age_key.main()

    printed = "".join(capsys.readouterr())
    private = path.read_text(encoding="utf-8").splitlines()[-1]
    assert (first, second) == (0, 1)
    assert "\nage1" in printed
    assert private not in printed


# --- the commands of the runbook that replace the key of the server --------------------------

# The Python image is only a Debian with a shell here; the programs are the ones of the server.
SERVER_IMAGE: Final = (
    "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
KEY_CHANGE: Final = r"""
set -eu
sudo() { "$@"; }
facts() {
  stat -c '%a %U' /etc/hub/age.key; age-keygen -y /etc/hub/age.key | wc -l; ls -A /etc/hub
}
release() {  # <name> <public key>
  mkdir -p "/var/lib/hub/releases/$1/deploy/secrets"
  echo '{"env": {"HUB_A": "clear"}}' | sops --config /dev/null encrypt --age "$2" \
    --input-type json --output-type yaml --filename-override x.yaml \
    > "/var/lib/hub/releases/$1/deploy/secrets/staging.enc.yaml"
}
opens() {
  SOPS_AGE_KEY_FILE=/etc/hub/age.key \
    sops decrypt "/var/lib/hub/releases/$1/deploy/secrets/staging.enc.yaml" > /dev/null
}
mkdir -p /etc/hub
age-keygen -o /etc/hub/age.key 2> /dev/null
chmod 0400 /etc/hub/age.key
old=$(age-keygen -y /etc/hub/age.key)
release previous "$old"

sh /add.sh > /tmp/added 2>&1
echo "== added"; facts
new=$(age-keygen -y /etc/hub/age.key | tail -n 1)
grep -q "$new" /tmp/added
if grep -q SECRET /tmp/added; then echo "a private key was shown"; exit 1; fi
release current "$new"
opens previous && opens current

if sh /drop.sh 2> /dev/null; then echo "dropped a key that is needed"; exit 1; fi
echo "== refused"; facts

release previous "$new"
sh /drop.sh
echo "== dropped"; facts
opens previous && opens current
[ "$(age-keygen -y /etc/hub/age.key)" = "$new" ]
"""


def _command_of_the_runbook(name: str) -> str:
    text = (ROOT / "docs" / "runbooks" / "rotate-secrets.md").read_text(encoding="utf-8")
    block = text.split(f"<!-- {name} -->", 1)[1].split("```bash\n", 1)[1].split("```", 1)[0]
    return 'sudo() { "$@"; }\n' + textwrap.dedent(block)


def test_the_key_of_the_server_changes_without_losing_the_release_before(tmp_path: Path) -> None:
    programs = ((SOPS_IMAGE, "/usr/local/bin/sops"), (age_key.build_image(), "/age-keygen"))
    for image, inside in programs:
        container = _docker("create", image).strip()
        try:
            _docker("cp", f"{container}:{inside}", str(tmp_path))
        finally:
            _docker("rm", container)
    for name in ("add", "drop"):
        (tmp_path / f"{name}.sh").write_text(_command_of_the_runbook(f"{name}-key"))
    mounts = {
        **{name: f"/usr/local/bin/{name}" for name in ("sops", "age-keygen")},
        **{f"{name}.sh": f"/{name}.sh" for name in ("add", "drop")},
    }
    volumes = [
        part for name, inside in mounts.items() for part in ("-v", f"{tmp_path}/{name}:{inside}:ro")
    ]

    shown = _docker(
        "run", "--rm", "--network", "none", *volumes, SERVER_IMAGE, "sh", "-c", KEY_CHANGE
    )

    both, one = "400 root\n2\nage.key\n", "400 root\n1\nage.key\n"
    assert shown == f"== added\n{both}== refused\n{both}== dropped\n{one}"


def _docker(*args: str) -> str:
    done = subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout
