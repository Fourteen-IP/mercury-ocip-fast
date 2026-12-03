## This Dockerfile sets up a MkDocs environment to serve documentation for the project.
FROM python:3.12 AS builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
COPY . /app
WORKDIR /app
RUN uv sync --frozen --only-group=docs
ENV PATH=/app/.venv/bin:$PATH
RUN mkdocs build -f mkdocs.yml -d /site

FROM nginx:alpine

USER 65532:65532

COPY --from=builder /site /usr/share/nginx/html
COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 8080
