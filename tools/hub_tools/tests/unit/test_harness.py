"""Guards the Claude Code harness files that every later session depends on."""

import json
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import pytest
import yaml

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
    "Bash(git push *)",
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


def test_settings_deny_reading_generated_secrets() -> None:
    deny = set(load_settings()["permissions"]["deny"])

    assert {"Read(./var/keys/**)", "Read(./var/certs/*.key)"} <= deny
