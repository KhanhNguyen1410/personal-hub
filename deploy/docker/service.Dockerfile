# One image recipe for every Python service (P3 Task 1, rule of three).
# Build context is the repository root: the uv workspace and uv.lock live there.
#   SERVICE   directory under services/ (core, learning, telegram_bot)
#   DATA_DIR  optional directory the app user must own, for a named volume (learning: uploads)
# The command comes from Compose: this image has no CMD.
FROM ghcr.io/astral-sh/uv:0.13.15 AS uv

FROM python:3.15.3-slim-trixie AS build
ARG SERVICE
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
# LEARN: cài dependency trước, chép mã sau, để sửa code không làm mất cache của layer dependency.
# WATCH: lockfile liệt kê mọi thành viên workspace, thiếu pyproject.toml nào thì `uv sync --locked`
# báo lệch. `--parents` giữ nguyên đường dẫn, nên service mới không phải sửa file này.
COPY pyproject.toml uv.lock ./
COPY --parents libs/*/pyproject.toml tools/*/pyproject.toml services/*/pyproject.toml ./
# LEARN: uv chuẩn hoá tên package (PEP 503), nên `hub-telegram_bot` khớp `hub-telegram-bot`.
RUN test -n "${SERVICE}" && uv sync --locked --no-dev --package "hub-${SERVICE}" --no-install-workspace
COPY libs/hub_common libs/hub_common
COPY services/${SERVICE} services/${SERVICE}
# WATCH: --no-editable chép package vào .venv; bản editable trỏ về /app/libs, không có ở stage sau.
RUN uv sync --locked --no-dev --no-editable --package "hub-${SERVICE}"
# Migration jobs run `alembic -c services/<svc>/alembic.ini` from /app; a service without a
# database (telegram_bot) has neither file, so stage only what exists.
RUN mkdir -p "/runtime/services/${SERVICE}" \
    && for item in alembic.ini migrations; do \
         if [ -e "services/${SERVICE}/${item}" ]; then \
           cp -r "services/${SERVICE}/${item}" "/runtime/services/${SERVICE}/"; \
         fi; \
       done

FROM python:3.15.3-slim-trixie
ARG DATA_DIR=""
RUN useradd --system --uid 10001 --create-home app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY --from=build /runtime/ /app/
# WATCH: tạo thư mục và chown TRƯỚC `USER app`. Named volume chỉ kế thừa chủ sở hữu từ image ở lần
# tạo đầu tiên; volume đã tạo bởi root thì phải xoá đi tạo lại.
RUN if [ -n "${DATA_DIR}" ]; then mkdir -p "${DATA_DIR}" && chown app:app "${DATA_DIR}"; fi
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
