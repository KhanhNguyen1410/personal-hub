# Build context is the repository root: the uv workspace and uv.lock live there.
FROM ghcr.io/astral-sh/uv:0.13.15 AS uv

FROM python:3.15.3-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
# LEARN: cài dependency trước, chép mã sau, để sửa code không làm mất cache của layer dependency.
COPY pyproject.toml uv.lock ./
COPY libs/hub_common/pyproject.toml libs/hub_common/pyproject.toml
COPY tools/hub_tools/pyproject.toml tools/hub_tools/pyproject.toml
COPY services/core/pyproject.toml services/core/pyproject.toml
COPY services/learning/pyproject.toml services/learning/pyproject.toml
RUN uv sync --locked --no-dev --package hub-learning --no-install-workspace
COPY libs/hub_common libs/hub_common
COPY services/learning services/learning
# WATCH: --no-editable chép package vào .venv; bản editable trỏ về /app/libs, không có ở stage sau.
RUN uv sync --locked --no-dev --no-editable --package hub-learning

FROM python:3.15.3-slim-trixie
RUN useradd --system --uid 10001 --create-home app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
# The migration job runs `alembic -c services/learning/alembic.ini` from /app.
COPY services/learning/alembic.ini services/learning/alembic.ini
COPY services/learning/migrations services/learning/migrations
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
# WATCH: tạo thư mục và chown TRƯỚC `USER app`. Named volume chỉ kế thừa chủ sở hữu từ image ở lần
# tạo đầu tiên; volume đã tạo bởi root thì phải xoá đi tạo lại.
RUN mkdir -p /data/documents && chown app:app /data/documents
USER app
EXPOSE 8000
CMD ["uvicorn", "learning.bootstrap:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
