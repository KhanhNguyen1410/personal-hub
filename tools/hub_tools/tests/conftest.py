"""Fixtures for every test of hub_tools."""

import os
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _umask_is_put_back() -> Iterator[None]:
    # WATCH: `main()` của hub_deploy và hub_backup đặt umask 077 cho cả tiến trình. Không trả
    # lại thì test chạy sau, kể cả của package khác, tạo file 0600 và đỏ hay xanh theo thứ tự.
    before = os.umask(0o022)
    os.umask(before)
    yield
    os.umask(before)
