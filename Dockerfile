FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MINIS3NS_HOST=0.0.0.0

WORKDIR /opt/minis3ns

COPY pyproject.toml README.md LICENSE ./
COPY minis3ns ./minis3ns

RUN pip install --no-cache-dir .

EXPOSE 4599 4600

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:4599/_minis3ns/health').status == 200 else 1)"

ENTRYPOINT ["minis3ns", "serve"]
