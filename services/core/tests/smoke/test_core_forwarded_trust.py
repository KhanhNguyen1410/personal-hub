"""Only the gateway may set the client address `core` sees; a peer container cannot fake it."""

import json
import os
import subprocess

import pytest

pytestmark = pytest.mark.smoke

COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "deploy/compose/compose.yaml"]
HUB_ORIGIN = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"
LOGIN_URL = "http://core:8000/v1/auth/login"
ATTEMPTS = 4
COMMAND_TIMEOUT_SECONDS = 90
# Runs in a throwaway container on the Compose network, standing in for a future sibling service.
PROBE = """
import json, urllib.request as u, urllib.error as e
statuses = []
for i in range(%(attempts)d):
    request = u.Request(
        %(url)r,
        data=json.dumps({"username": "nobody", "password": "wrong"}).encode(),
        headers={
            "Content-Type": "application/json",
            "Origin": %(origin)r,
            "X-Forwarded-For": "203.0.113.%%d" %% i,
        },
    )
    try:
        statuses.append(u.urlopen(request, timeout=5).status)
    except e.HTTPError as err:
        statuses.append(err.code)
print(json.dumps(statuses))
"""


def test_peer_container_cannot_dodge_backoff_with_a_spoofed_forwarded_for() -> None:
    probe = PROBE % {"attempts": ATTEMPTS, "url": LOGIN_URL, "origin": HUB_ORIGIN}
    done = subprocess.run(  # fixed argv, no shell
        [*COMPOSE, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "core", "-c", probe],
        capture_output=True,
        text=True,
        check=True,
        timeout=COMMAND_TIMEOUT_SECONDS,
    )

    statuses = json.loads(done.stdout.strip().splitlines()[-1])

    # Spoofed addresses were honoured => each attempt looked like a new client and none hit 429.
    assert statuses[-1] == 429, statuses
