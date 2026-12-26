from pathlib import Path

import yaml

from hub_tools.pull_images import COMMAND, WAITS, pull_with_retries

REPO_ROOT = Path(__file__).parents[4]


class Registry:
    """Fails a number of times, then works; remembers how long the caller waited in between."""

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0
        self.waits: list[float] = []

    def pull(self) -> bool:
        self.calls += 1
        return self.calls > self.failures

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)


def test_a_registry_that_works_is_asked_once() -> None:
    registry = Registry(failures=0)

    assert pull_with_retries(registry.pull, registry.sleep)
    assert registry.calls == 1
    assert registry.waits == []


def test_a_registry_that_is_away_for_a_moment_is_asked_again() -> None:
    registry = Registry(failures=2)

    assert pull_with_retries(registry.pull, registry.sleep)
    assert registry.calls == 3
    assert registry.waits == list(WAITS[:2])


def test_a_registry_that_stays_away_fails_after_the_last_wait() -> None:
    registry = Registry(failures=99)

    assert not pull_with_retries(registry.pull, registry.sleep)
    assert registry.calls == len(WAITS) + 1
    assert registry.waits == list(WAITS)


def test_every_wait_is_longer_than_the_one_before() -> None:
    assert list(WAITS) == sorted(set(WAITS))


def test_every_compose_file_with_an_outside_image_is_pulled() -> None:
    compose_files = {
        str(path.relative_to(REPO_ROOT))
        for path in (REPO_ROOT / "deploy/compose").glob("*.yaml")
        if path.name != "staging.yaml"  # never started in CI
        and any(
            not service.get("image", "personal-hub-").startswith("personal-hub-")
            for service in yaml.safe_load(path.read_text(encoding="utf-8"))
            .get("services", {})
            .values()
        )
    }

    assert compose_files <= set(COMMAND)
    assert "--ignore-buildable" in COMMAND  # our own images are built, no registry has them


def test_every_service_with_our_own_image_says_how_to_build_it() -> None:
    # Without `build`, `--ignore-buildable` asks Docker Hub for an image that only exists here.
    files = [part for part in COMMAND if part.endswith(".yaml")]
    missing = [
        name
        for file in files
        for name, service in yaml.safe_load((REPO_ROOT / file).read_text(encoding="utf-8"))[
            "services"
        ].items()
        if service.get("image", "").startswith("personal-hub-") and "build" not in service
    ]

    assert files
    assert missing == []
