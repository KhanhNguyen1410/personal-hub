"""Where the kill-switch workflow gets started. Task 8 replaces this with a Temporal client."""

import uuid

from trading.domain.errors import KillSwitchNotStarted


class UnavailableKillSwitchStarter:
    """Until `KillSwitchWorkflow` exists (Task 8), starting always fails honestly.

    The API has already written `halted`, so trading is blocked; the caller gets 503 and calls
    again once the workflow can run.
    """

    async def start(self, halt_id: uuid.UUID) -> str:
        message = f"kill-switch workflow {halt_id} cannot start: it arrives with Task 8"
        raise KillSwitchNotStarted(message)
