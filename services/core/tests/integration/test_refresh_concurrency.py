"""Two requests with the same refresh token: exactly one may win."""

import asyncio
import re

import pytest
from core_api import PASSWORD, Api

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("attempt", range(5))
async def test_concurrent_refresh_with_same_token_has_exactly_one_winner(
    api: Api, attempt: int
) -> None:
    await api.add_user()
    response = await api.client.post(
        "/v1/auth/login", json={"username": "khanh", "password": PASSWORD}
    )
    match = re.match(r"hub_refresh=([^;]*)", response.headers["set-cookie"])
    assert match
    headers = {"Cookie": f"hub_refresh={match.group(1)}"}

    results = await asyncio.gather(
        api.client.post("/v1/auth/refresh", headers=headers),
        api.client.post("/v1/auth/refresh", headers=headers),
    )

    assert sorted(r.status_code for r in results) == [200, 401], attempt
