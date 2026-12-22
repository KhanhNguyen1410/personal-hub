"""`python -m telegram_bot`: the web app and long polling in one process."""

import uvicorn

PORT = 8000

if __name__ == "__main__":
    # All interfaces of the container; nothing publishes the port outside the Compose network.
    uvicorn.run("telegram_bot.bootstrap:create_app", factory=True, host="0.0.0.0", port=PORT)
