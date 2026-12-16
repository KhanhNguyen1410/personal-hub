"""Database connection settings read from the environment."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class DatabaseSettings(BaseSettings):
    """Connection and pool settings of one service, from `HUB_DB_*` variables.

    Attributes:
        host: Postgres host name.
        port: Postgres port.
        name: Database name.
        user: Role of the service.
        password: Password of that role.
        pool_size: Connections the pool keeps open.
        max_overflow: Extra connections allowed during a burst.
        connect_timeout_seconds: How long to wait for a new connection.
    """

    # JAVA≈: @ConfigurationProperties("hub.db") kèm @Validated: thiếu biến là fail lúc khởi tạo.
    model_config = SettingsConfigDict(env_prefix="HUB_DB_", frozen=True)

    host: str
    port: int = 5432
    name: str
    user: str
    # WATCH: SecretStr che mật khẩu trong repr/log; chỉ get_secret_value() ở nơi thật sự cần.
    password: SecretStr
    pool_size: int = 5
    max_overflow: int = 2
    connect_timeout_seconds: float = 5.0

    @property
    def url(self) -> URL:
        """SQLAlchemy URL for the asyncpg driver."""
        # LEARN: URL.create tự escape '@', '/', ':' trong mật khẩu; ghép chuỗi thì URL bị vỡ.
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )
