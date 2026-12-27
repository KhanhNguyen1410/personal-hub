"""The verdict of the CI job `check`: did every job it waits for pass?

The ruleset on `main` requires that one job, so it alone decides whether a merge is possible. CI
runs this file with the Python of the runner, so it uses the standard library only.
"""

import json
import os
import sys
from collections.abc import Mapping
from typing import Any, Final

SUCCESS: Final = "success"


def _paper_not_wanted(jobs: Mapping[str, Any]) -> bool:
    """Whether `changes` said, itself and in so many words, that `paper` has nothing to test."""
    changes = jobs.get("changes", {})
    return bool(changes.get("result") == SUCCESS and changes["outputs"].get("paper") == "false")


def problems(jobs: Mapping[str, Any]) -> list[str]:
    """One line per job that stands in the way of a merge.

    Args:
        jobs: The `needs` context of GitHub Actions: a result and the outputs of every job.
    """
    if not jobs:
        return ["no job was given"]
    excused = {"paper"} if _paper_not_wanted(jobs) else set()
    return [
        f"{name}: {job['result']}"
        for name, job in jobs.items()
        if job["result"] != SUCCESS and not (name in excused and job["result"] == "skipped")
    ]


def main() -> int:
    found = problems(json.loads(os.environ["NEEDS"]))
    for problem in found:
        sys.stderr.write(f"{problem}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
