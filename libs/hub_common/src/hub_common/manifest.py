"""The contract every service publishes at `GET /manifest` so the Hub can build its menu.

The JSON Schema in `contracts/manifest.v1.schema.json` is generated from these models:
`uv run python -m hub_common.manifest > contracts/manifest.v1.schema.json`.
"""

import json

from pydantic import BaseModel, ConfigDict, Field

HUB_PATH_PATTERN = r"^/hub/"


class MenuItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str = Field(min_length=1, max_length=64)
    # WATCH: chỉ cho đường dẫn trong /hub/, để một service không thể gắn link ra ngoài vào menu.
    path: str = Field(pattern=HUB_PATH_PATTERN, max_length=256)


class ServiceManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    menu: list[MenuItem] = Field(max_length=32)


def main() -> None:
    print(json.dumps(ServiceManifest.model_json_schema(), indent=2, sort_keys=True))  # noqa: T201


if __name__ == "__main__":
    main()
