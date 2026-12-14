FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy
WORKDIR /srv/app
RUN pip install --no-cache-dir uv==0.12.3
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --python /usr/local/bin/python
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
RUN useradd --system --uid 10001 --no-create-home appuser
RUN mkdir -p /srv/data/imports && chown -R appuser /srv/data
USER appuser
EXPOSE 8000
CMD ["/srv/app/.venv/bin/python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
