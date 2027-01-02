"""One provisioned machine for every test of `make vm-check`."""

import pytest

from hub_tools import vm
from hub_tools.testing.server import Server, provision
from hub_tools.vm import Machine


@pytest.fixture(scope="session")
def server() -> Server:
    machine = Machine(directory=vm.default_directory())
    if machine.running_pid() is None:
        pytest.fail("no machine is running: `make vm-up` first (docs/runbooks/vm.md)")
    return provision(machine)
