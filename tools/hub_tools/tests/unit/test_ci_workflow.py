"""Guards the CI steps that no local command would notice losing."""

import re
from pathlib import Path
from typing import Any

import yaml

from hub_tools.release_manifest import IMAGES, REGISTRY

REPO_ROOT = Path(__file__).parents[4]
BUILD_ACTION = REPO_ROOT / ".github/actions/build-image/action.yml"
PINNED = re.compile(r"uses: [\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
PUBLISHING = {"images", "release"}
ONLY_MAIN = "github.event_name == 'push' && github.ref == 'refs/heads/main'"


def load_yaml(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return document


def ci() -> dict[str, Any]:
    return load_yaml(REPO_ROOT / ".github/workflows/ci.yml")


def script(job: dict[str, Any]) -> str:
    return "\n".join(step["run"] for step in job["steps"] if "run" in step)


def run_commands() -> list[str]:
    return [step["run"] for step in ci()["jobs"]["check"]["steps"] if "run" in step]


def make_recipe(target: str) -> str:
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    body = makefile.split(f"\n{target}:", 1)[1]
    return body.split("\n\n", 1)[0]


def test_ci_reprovisions_the_running_stack_before_smoke_testing_it() -> None:
    commands = run_commands()
    # `profile=web` keeps the landing running, so unrouted paths answer 404 instead of 502.
    up = 'make up profile="web learning engine trading"'

    assert "make db-provision" in commands
    assert commands.index(up) < commands.index("make db-provision")
    assert commands.index("make db-provision") < commands.index("make smoke")


def test_ci_pulls_the_images_before_it_starts_any_stack() -> None:
    commands = run_commands()
    pull = commands.index("make pull-images")

    # Compose reads .env, and this step writes it.
    assert commands.index("uv run python -m hub_tools.env_file") < pull
    assert pull < min(i for i, command in enumerate(commands) if command.startswith("make up "))
    assert "hub_tools.pull_images" in make_recipe("pull-images")


def test_ci_runs_the_engine_acceptance_without_telegram() -> None:
    commands = run_commands()
    up = next(command for command in commands if command.startswith("make up "))

    # The worker needs its client in core before a workflow asks for a token.
    assert commands.index("make seed-service-clients") < commands.index("make engine-smoke")
    assert commands.index(up) < commands.index("make engine-smoke")
    # No bot token in CI: the telegram profile must stay off.
    assert "telegram" not in up


def test_ci_starts_the_trading_api_without_the_worker() -> None:
    commands = run_commands()
    ups = [command for command in commands if command.startswith("make up ")]

    assert ups == ['make up profile="web learning engine trading"']
    assert not any("trading-worker" in command for command in commands)


def test_ci_seeds_the_trading_journal_before_the_browser_tests() -> None:
    commands = run_commands()

    assert commands.index("make e2e-up") < commands.index("make e2e-seed-trading")
    assert commands.index("make e2e-seed-trading") < commands.index("make e2e")


def test_the_e2e_stack_includes_the_trading_api() -> None:
    assert "--profile trading " in make_recipe("e2e-up")


def test_ci_proves_the_alert_chain_on_the_smoke_stack_after_the_browser_tests() -> None:
    commands = run_commands()

    order = [
        "make e2e",
        "make down",
        "make obs-up",
        "make obs-smoke",
        "make paper-smoke",
        "make obs-logs",
    ]
    assert [command for command in commands if command in order] == order


def test_ci_prints_the_smoke_logs_only_when_it_fails() -> None:
    steps = ci()["jobs"]["check"]["steps"]
    logs = next(step for step in steps if step.get("run") == "make obs-logs")

    assert logs["if"] == "failure()"


def test_only_the_smoke_stack_ever_starts_the_worker() -> None:
    # `obs-up` is the one way in: it refuses any exchange host but the fake one.
    commands = run_commands()

    assert not any("trading-worker" in command for command in commands)
    assert "hub_tools.obs_stack up" in make_recipe("obs-up")


def test_make_smoke_leaves_the_tests_of_the_smoke_stack_to_their_own_targets() -> None:
    for name in ("test_observability.py", "test_paper_round_trip.py"):
        assert f"--ignore=services/trading/tests/smoke/{name}" in make_recipe("smoke")


def test_paper_smoke_runs_behind_the_guard_of_the_smoke_stack() -> None:
    assert "hub_tools.obs_stack paper-smoke" in make_recipe("paper-smoke")


def test_only_the_publishing_jobs_may_write_packages() -> None:
    workflow = ci()

    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"].items()
    allowed = {name: job["permissions"] for name, job in jobs if "permissions" in job}
    assert allowed == {name: {"contents": "read", "packages": "write"} for name in PUBLISHING}


def test_images_are_published_only_from_main() -> None:
    jobs = ci()["jobs"]

    for name in PUBLISHING:
        assert jobs[name]["if"] == ONLY_MAIN
    assert jobs["images"]["needs"] == "check"
    publishers = {name for name, job in jobs.items() if "docker push" in script(job)}
    assert publishers == PUBLISHING
    assert "docker push" not in BUILD_ACTION.read_text(encoding="utf-8")


def test_pull_requests_build_without_pushing() -> None:
    jobs = ci()["jobs"]
    trial = jobs["images-trial"]

    assert trial["if"] == "github.event_name == 'pull_request'"
    assert trial["strategy"] == jobs["images"]["strategy"]
    assert "docker login" not in script(trial)


def test_images_are_scanned_before_anyone_logs_in_to_the_registry() -> None:
    steps = ci()["jobs"]["images"]["steps"]
    build = [step.get("uses") for step in steps].index("./.github/actions/build-image")
    login = next(i for i, step in enumerate(steps) if "docker login" in step.get("run", ""))
    scan = script(load_yaml(BUILD_ACTION)["runs"])

    assert build < login
    assert "--severity CRITICAL" in scan
    assert "--ignore-unfixed" in scan
    assert "--exit-code 1" in scan
    action = BUILD_ACTION.read_text(encoding="utf-8")
    assert re.search(r"aquasec/trivy:\S+@sha256:[0-9a-f]{64}", action)
    # The scanner gets a file, not the Docker socket: with the socket it could change the image.
    assert "docker.sock" not in scan


def test_every_action_is_pinned_to_a_commit() -> None:
    files = [*(REPO_ROOT / ".github").rglob("*.yml"), *(REPO_ROOT / ".github").rglob("*.yaml")]
    uses = [
        line.strip().removeprefix("- ")
        for path in files
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip().removeprefix("- ").startswith("uses:")
    ]

    assert uses
    assert [use for use in uses if not PINNED.match(use) and not use.startswith("uses: ./")] == []


def test_publishing_jobs_do_not_leave_the_token_in_the_checkout() -> None:
    jobs = ci()["jobs"]
    checkouts = [
        step
        for name in PUBLISHING
        for step in jobs[name]["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    ]

    assert len(checkouts) == len(PUBLISHING)
    assert all(step["with"]["persist-credentials"] is False for step in checkouts)


def test_main_runs_are_not_cancelled_by_the_next_push() -> None:
    assert ci()["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


def test_release_waits_for_every_image() -> None:
    jobs = ci()["jobs"]

    assert jobs["release"]["needs"] == "images"
    # One output per image; `release_manifest` refuses the release when one is empty.
    assert jobs["images"]["outputs"] == {
        name: f"${{{{ steps.push.outputs.{name} }}}}" for name in IMAGES
    }


def test_staging_pointer_moves_last() -> None:
    jobs = ci()["jobs"]
    movers = [name for name, job in jobs.items() if ":staging" in script(job)]
    last = jobs["release"]["steps"][-1]["run"]

    assert movers == ["release"]
    assert ":staging" in last
    assert all(":staging" not in step.get("run", "") for step in jobs["release"]["steps"][:-1])
    # An older run that is started again must not send staging back.
    assert "refs/heads/main" in last


def test_every_service_with_a_build_is_published() -> None:
    compose = load_yaml(REPO_ROOT / "deploy/compose/compose.yaml")
    built = {
        service["image"].removeprefix("personal-hub-").removesuffix(":dev"): {
            "dockerfile": service["build"]["dockerfile"],
            "service": service["build"].get("args", {}).get("SERVICE", ""),
            "data_dir": service["build"].get("args", {}).get("DATA_DIR", ""),
        }
        for service in compose["services"].values()
        if "build" in service
    }
    published = {
        entry["name"]: {
            "dockerfile": entry["dockerfile"],
            "service": entry.get("service", ""),
            "data_dir": entry.get("data_dir", ""),
        }
        for entry in ci()["jobs"]["images"]["strategy"]["matrix"]["image"]
    }

    assert published == built
    assert set(published) == set(IMAGES)


def test_the_workflow_and_the_manifest_name_the_same_registry() -> None:
    assert ci()["env"]["REGISTRY"] == REGISTRY


def test_a_failing_command_inside_a_pipe_fails_the_step() -> None:
    # GitHub adds `pipefail` only when the shell is named. Without it a network error while reading
    # the head of `main` looks like "main has moved on", and staging silently stays behind.
    assert ci()["defaults"] == {"run": {"shell": "bash"}}
