FROM python:3.12-slim

RUN pip install --no-cache-dir uv

WORKDIR /pipelines

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project

COPY . .
RUN uv sync --frozen

CMD ["uv", "run", "python", "-m", "rss.pipeline"]
