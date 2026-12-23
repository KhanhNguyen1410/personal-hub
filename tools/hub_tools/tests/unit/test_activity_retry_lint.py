"""Every activity call in a workflow names its retry policy (spec §5.1)."""

from pathlib import Path

from hub_tools.activity_retry_lint import find_calls_without_retry_policy

REPO_ROOT = Path(__file__).parents[4]


def _write_module(root: Path, source: str) -> Path:
    module = root / "services" / "demo" / "src" / "demo" / "adapters" / "temporal" / "workflows.py"
    module.parent.mkdir(parents=True)
    module.write_text(source, encoding="utf-8")
    return module


def test_execute_activity_without_retry_policy_is_reported(tmp_path: Path) -> None:
    module = _write_module(
        tmp_path,
        "async def run():\n    await workflow.execute_activity(step, start_to_close_timeout=T)\n",
    )

    assert find_calls_without_retry_policy(tmp_path) == [
        f"{module}:2: workflow.execute_activity without retry_policy="
    ]


def test_every_activity_call_variant_is_checked(tmp_path: Path) -> None:
    _write_module(
        tmp_path,
        "async def run():\n"
        "    workflow.start_activity(step)\n"
        "    await workflow.execute_local_activity(step)\n"
        "    await workflow.execute_activity_method(Steps.go)\n",
    )

    assert len(find_calls_without_retry_policy(tmp_path)) == 3


def test_call_with_retry_policy_passes(tmp_path: Path) -> None:
    _write_module(
        tmp_path,
        "async def run():\n    await workflow.execute_activity(step, retry_policy=NO_RETRY)\n",
    )

    assert find_calls_without_retry_policy(tmp_path) == []


def test_tests_are_not_scanned(tmp_path: Path) -> None:
    test_file = tmp_path / "services" / "demo" / "tests" / "test_flow.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("workflow.execute_activity(step)\n", encoding="utf-8")

    assert find_calls_without_retry_policy(tmp_path) == []


def test_repository_workflows_all_name_a_retry_policy() -> None:
    assert find_calls_without_retry_policy(REPO_ROOT) == []


def test_interceptor_passing_the_call_on_is_not_a_workflow_call(tmp_path: Path) -> None:
    _write_module(
        tmp_path,
        "class Inbound:\n"
        "    async def execute_activity(self, input):\n"
        "        return await super().execute_activity(input)\n",
    )

    assert find_calls_without_retry_policy(tmp_path) == []
