"""Database connection settings read from the environment."""

from pydantic import Field, NonNegativeInt, PositiveFloat, PositiveInt, SecretStr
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
        pool_timeout_seconds: How long to wait to borrow a connection from a full pool.
        statement_timeout_ms: Longest a single query may run before Postgres cancels it.
    """

    # JAVA≈: @ConfigurationProperties("hub.db") kèm @Validated: thiếu biến là fail lúc khởi tạo.
    # WATCH: pydantic in `input_value=` (gồm cả bí mật đã đọc được) khi thiếu hoặc sai một biến.
    model_config = SettingsConfigDict(env_prefix="HUB_DB_", frozen=True, hide_input_in_errors=True)

    host: str
    port: int = Field(default=5432, ge=1, le=65535)
    name: str
    user: str
    # WATCH: SecretStr che mật khẩu trong repr/log; chỉ get_secret_value() ở nơi thật sự cần.
    password: SecretStr
    # WATCH: SQLAlchemy hiểu pool_size=0 và max_overflow=-1 là "không giới hạn".
    pool_size: PositiveInt = 5
    max_overflow: NonNegativeInt = 2
    connect_timeout_seconds: PositiveFloat = 5.0
    pool_timeout_seconds: PositiveFloat = 5.0
    statement_timeout_ms: PositiveInt = 5000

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
