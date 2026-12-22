"""Save the history of a finished workflow as JSON, for replay tests (`make temporal-history`).

Temporal's port is not published to the host, so the `temporal` CLI of the admin-tools image
(the `temporal-namespace` job) fetches it from inside the Compose network.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

COMPOSE: Final = [
    "docker",
    "compose",
    "--env-file",
    ".env",
    "-f",
    "deploy/compose/compose.yaml",
    "--profile",
    "engine",
]
NAMESPACE: Final = "hub"
FINISHED: Final = frozenset(
    {
        "EVENT_TYPE_WORKFLOW_EXECUTION_COMPLETED",
        "EVENT_TYPE_WORKFLOW_EXECUTION_FAILED",
        "EVENT_TYPE_WORKFLOW_EXECUTION_TIMED_OUT",
        "EVENT_TYPE_WORKFLOW_EXECUTION_TERMINATED",
        "EVENT_TYPE_WORKFLOW_EXECUTION_CANCELED",
    }
)
USAGE_ERROR: Final = 2
TIMEOUT_SECONDS: Final = 60

Runner = Callable[..., subprocess.CompletedProcess[str]]


class HistoryError(Exception):
    """The history could not be fetched, or the workflow has not finished."""


def history_command(workflow_id: str) -> list[str]:
    return [
        *COMPOSE,
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "temporal-namespace",
        "temporal",
        "--address",
        "temporal:7233",
        "workflow",
        "show",
        "--workflow-id",
        workflow_id,
        "--namespace",
        NAMESPACE,
        "--output",
        "json",
    ]


def save_history(workflow_id: str, out: Path, *, run: Runner = subprocess.run) -> int:
    """Write the history to `out`; return its number of events."""
    done = run(
        history_command(workflow_id),
        capture_output=True,
        text=True,
        check=False,
        timeout=TIMEOUT_SECONDS,
    )
    if done.returncode != 0:
        message = f"temporal workflow show failed: {done.stderr.strip()}"
        raise HistoryError(message)
    history: dict[str, Any] = json.loads(done.stdout)
    events = history.get("events", [])
    # WATCH: history của workflow đang chạy replay vẫn qua, nhưng không kiểm được nhánh cuối.
    if not events or events[-1].get("eventType") not in FINISHED:
        message = f"workflow {workflow_id} has not finished"
        raise HistoryError(message)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(history, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(events)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hub_tools.temporal_history")
    parser.add_argument("--wf", required=True, help="workflow id")
    parser.add_argument("--out", required=True, type=Path, help="JSON file to write")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return USAGE_ERROR
    try:
        count = save_history(args.wf, args.out)
    except HistoryError as err:
        print(f"error: {err}", file=sys.stderr)  # noqa: T201
        return 1
    print(f"{args.out}: {count} events")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
