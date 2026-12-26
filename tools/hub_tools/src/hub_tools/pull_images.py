"""`make pull-images`: get the images of the stacks from their registries, and try again on failure.

CI runs it before it starts a stack. `docker compose up` pulls too, but gives up at the first
error, and one `502` of Docker Hub then costs a run of 45 minutes.
"""

import subprocess
import sys
import time
from collections.abc import Callable
from typing import Final

COMMAND: Final = (
    *("docker", "compose", "--env-file", ".env"),
    *("-f", "deploy/compose/compose.yaml", "-f", "deploy/compose/observability.yaml"),
    *("--profile", "*"),
    *("pull", "--ignore-buildable", "--policy", "missing"),
)
# LEARN: chờ lâu dần (backoff): registry đang quá tải mà gọi dồn dập thì chỉ làm nó tệ hơn.
WAITS: Final = (15.0, 30.0, 60.0)
ATTEMPT_SECONDS: Final = 120  # a pull that hangs counts as a failed one


def pull_with_retries(pull: Callable[[], bool], sleep: Callable[[float], None]) -> bool:
    """Whether a pull worked, after one try and one more for every entry of `WAITS`."""
    for wait in WAITS:
        if pull():
            return True
        sys.stderr.write(f"pull failed, trying again in {wait:.0f} s\n")
        sleep(wait)
    return pull()


def _pull() -> bool:
    # What an earlier try got stays on the machine: `--policy missing` only asks for the rest.
    try:
        done = subprocess.run(COMMAND, check=False, timeout=ATTEMPT_SECONDS)  # fixed argv
    except subprocess.TimeoutExpired:
        sys.stderr.write(f"no answer within {ATTEMPT_SECONDS} s\n")
        return False
    return done.returncode == 0


def main() -> int:
    return 0 if pull_with_retries(_pull, time.sleep) else 1


if __name__ == "__main__":
    sys.exit(main())
