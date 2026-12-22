"""Guards the Claude Code harness files that every later session depends on."""

import json
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import pytest
import yaml

from hub_common.manifest import ServiceManifest

REPO_ROOT = Path(__file__).parents[4]

EXPECTED_AGENTS = {
    "explorer": ("haiku", {"Read", "Grep", "Glob"}),
    "verifier": ("haiku", {"Read", "Bash"}),
    "reviewer": ("opus", {"Read", "Grep", "Glob"}),
}
REQUIRED_DENY = {
    "Read(./.env)",
    "Read(./secrets/**)",
    "Bash(rm -rf *)",
    "Bash(git push *--force*)",
    "Bash(git push -f*)",
    "Bash(git push * -f*)",
    "Bash(git push * +*)",
}
# WSL can start Windows shells, which would run commands that no other Bash rule matches.
REQUIRED_ASK = {
    "Bash(powershell.exe *)",
    "Bash(pwsh.exe *)",
    "Bash(cmd.exe *)",
}


def load_frontmatter(path: Path) -> dict[str, Any]:
    _, frontmatter, _ = path.read_text(encoding="utf-8").split("---\n", maxsplit=2)
    parsed: dict[str, Any] = yaml.safe_load(frontmatter)
    return parsed


def load_settings() -> dict[str, Any]:
    settings: dict[str, Any] = json.loads(
        (REPO_ROOT / ".claude/settings.json").read_text(encoding="utf-8")
    )
    return settings


def decide(command: str) -> str:
    """Approximate Claude Code's order for a Bash command: deny, then ask, then allow."""
    permissions = load_settings()["permissions"]
    for outcome in ("deny", "ask", "allow"):
        for rule in permissions[outcome]:
            if not rule.startswith("Bash("):
                continue
            pattern = rule.removeprefix("Bash(").removesuffix(")")
            # A trailing " *" also matches the bare command.
            if fnmatchcase(command, pattern) or command == pattern.removesuffix(" *"):
                return outcome
    return "default"


def test_root_claude_md_stays_within_80_lines() -> None:
    assert len((REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()) <= 80


@pytest.mark.parametrize("name", EXPECTED_AGENTS)
def test_agent_has_expected_model_and_tools(name: str) -> None:
    model, tools = EXPECTED_AGENTS[name]
    frontmatter = load_frontmatter(REPO_ROOT / f".claude/agents/{name}.md")
    assert frontmatter["name"] == name
    assert frontmatter["model"] == model
    assert {tool.strip() for tool in frontmatter["tools"].split(",")} == tools


def test_settings_deny_dangerous_actions() -> None:
    permissions = load_settings()["permissions"]
    assert set(permissions["deny"]) >= REQUIRED_DENY
    assert set(permissions["ask"]) >= REQUIRED_ASK


# `ask` wins over `allow`, so this holds even when another allow rule also matches.
@pytest.mark.parametrize(
    "command",
    ["make db-reset", "make test db-reset", "make down db-reset", "make -C . db-reset"],
)
def test_settings_ask_before_any_make_command_that_resets_the_database(command: str) -> None:
    ask = load_settings()["permissions"]["ask"]
    patterns = [rule.removeprefix("Bash(").removesuffix(")") for rule in ask]
    assert any(fnmatchcase(command, pattern) for pattern in patterns)


def test_settings_do_not_allow_every_make_target() -> None:
    assert "Bash(make *)" not in load_settings()["permissions"]["allow"]


COMPOSE = "docker compose --env-file .env -f deploy/compose/compose.yaml"


@pytest.mark.parametrize(
    "command",
    [
        "git push origin p2-learning",
        "git push -u origin p2-learning",
        "gh pr create --base main --head p2-learning",
        "gh pr checks 6",
        "gh pr merge 6 --merge",
        "uv add --dev hypothesis",
        "npm install -w web react-markdown",
        f"{COMPOSE} --profile learning up -d --wait",
        f"{COMPOSE} exec postgres pg_isready",
        f"{COMPOSE} stop core",
    ],
)
def test_settings_allow_routine_project_commands(command: str) -> None:
    assert decide(command) == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push origin main",
        "git push origin p2-learning:main",
        "git push origin p2-learning --delete",
        "git push origin p2-learning :p1-old",
        "gh pr merge 6 --merge --admin",
        "gh pr merge 6 --merge --delete-branch",
        "npm install -g something",
        f"{COMPOSE} down -v",
        f"{COMPOSE} down --volumes",
        f"{COMPOSE} run -v /:/host core sh",
        f"{COMPOSE} config",
        f"{COMPOSE} -p other down",
    ],
)
def test_settings_ask_before_risky_variants(command: str) -> None:
    assert decide(command) == "ask"


def test_settings_still_deny_force_push_to_a_phase_branch() -> None:
    assert decide("git push origin p2-learning --force") == "deny"
    assert decide("git push origin +p2-learning") == "deny"


def test_settings_ask_before_editing_permissions_and_secrets() -> None:
    permissions = load_settings()["permissions"]

    assert "Edit(./**)" in permissions["allow"]
    assert "Edit(./secrets/**)" in permissions["deny"]
    assert set(permissions["ask"]) >= {
        "Edit(./.env)",
        "Edit(./.git/**)",
        "Edit(./.claude/settings*.json)",
        "Edit(./var/**)",
    }


def test_verifier_has_command_guard_hook() -> None:
    frontmatter = load_frontmatter(REPO_ROOT / ".claude/agents/verifier.md")

    [group] = frontmatter["hooks"]["PreToolUse"]
    assert group["matcher"] == "Bash"
    assert "hub_tools.hooks.verifier_guard" in group["hooks"][0]["command"]


def test_verifier_body_lists_the_commands_the_guard_allows() -> None:
    body = (REPO_ROOT / ".claude/agents/verifier.md").read_text(encoding="utf-8")

    assert "`make test-unit`" in body
    assert "`make web-check`" in body


def test_settings_run_after_edit_hook_on_python_edits() -> None:
    [group] = load_settings()["hooks"]["PostToolUse"]

    assert group["matcher"] == "Edit|Write|MultiEdit"
    assert "hub_tools.hooks.after_edit" in group["hooks"][0]["command"]


def test_settings_remind_to_update_progress_when_claude_stops() -> None:
    [group] = load_settings()["hooks"]["Stop"]

    assert "hub_tools.hooks.progress_reminder" in group["hooks"][0]["command"]


def test_settings_deny_reading_generated_secrets() -> None:
    deny = set(load_settings()["permissions"]["deny"])

    assert {"Read(./var/keys/**)", "Read(./var/certs/*.key)"} <= deny


SECRET_READ_COMMANDS = ("cat", "head", "tail", "less", "more", "grep", "strings", "xxd", "od")


def test_harness_denies_reading_exchange_secrets() -> None:
    deny = set(load_settings()["permissions"]["deny"])

    assert {"Read(./var/secrets/**)", "Edit(./var/secrets/**)", "Write(./var/secrets/**)"} <= deny
    assert {f"Bash({name} *var/secrets*)" for name in SECRET_READ_COMMANDS} <= deny
    # WATCH: một luật chặn mọi lệnh có `var/secrets` sẽ chặn luôn `test -f` kiểm file tồn tại.
    assert "Bash(*var/secrets*)" not in deny


def test_var_secrets_is_ignored_by_git() -> None:
    result = subprocess.run(
        ["git", "check-ignore", "-q", "var/secrets/bybit_api_key"],
        cwd=REPO_ROOT,
        check=False,
    )

    assert result.returncode == 0


SERVICES = sorted(p.parent for p in (REPO_ROOT / "services").glob("*/pyproject.toml"))
SKILLS = sorted((REPO_ROOT / ".claude/skills").glob("*/SKILL.md"))


@pytest.mark.parametrize("service", SERVICES, ids=lambda p: p.name)
def test_every_service_has_a_short_claude_md(service: Path) -> None:
    assert len((service / "CLAUDE.md").read_text(encoding="utf-8").splitlines()) <= 60


def test_expected_skills_exist() -> None:
    assert {p.parent.name for p in SKILLS} >= {
        "code-conventions",
        "phase-close",
        "new-service",
        "new-endpoint",
        "temporal-testing",
    }


def test_temporal_testing_skill_covers_the_three_kinds_of_test() -> None:
    text = (REPO_ROOT / ".claude/skills/temporal-testing/SKILL.md").read_text(encoding="utf-8")

    for topic in ("start_time_skipping", "replay_directory", "start_local", "workflow.patched"):
        assert topic in text


@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.parent.name)
def test_skill_frontmatter_matches_its_folder(skill: Path) -> None:
    meta = load_frontmatter(skill)
    assert meta["name"] == skill.parent.name
    assert meta["description"]


def test_web_manifest_follows_the_manifest_contract() -> None:
    # The web container serves this file as `GET /manifest` (ADR-006), so a typo here would
    # silently hide the "Tiến độ" menu item.
    raw = (REPO_ROOT / "web/manifest.json").read_text(encoding="utf-8")

    manifest = ServiceManifest.model_validate_json(raw)

    assert manifest.name == "progress"
    assert [item.path for item in manifest.menu] == ["/hub/progress"]
