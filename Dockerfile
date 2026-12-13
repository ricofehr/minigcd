FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MINIGCD_HOST=0.0.0.0

WORKDIR /opt/minigcd

COPY pyproject.toml README.md LICENSE ./
COPY minigcd ./minigcd

RUN pip install --no-cache-dir .

EXPOSE 4599 4600

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:4599/_minigcd/health').status == 200 else 1)"

ENTRYPOINT ["minigcd", "serve"]
