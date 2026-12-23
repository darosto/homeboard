FROM python:3.12-slim

WORKDIR /srv/homeboard

# Abhängigkeiten cached bauen
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev --no-install-project

COPY app ./app

ENV HOMEBOARD_DATABASE_URL="sqlite:////data/homeboard.db" \
    PATH="/srv/homeboard/.venv/bin:$PATH"

VOLUME /data
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
