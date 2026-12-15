FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 CONVGUARD_DATA=/data
WORKDIR /app

COPY pyproject.toml README.md ./
COPY convguard ./convguard
RUN pip install --no-cache-dir .

# Persistent conversations and policy overrides live here.
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=2).status==200 else 1)"

# Point OLLAMA_HOST at a reachable Ollama (for example http://host.docker.internal:11434).
CMD ["python", "-m", "convguard", "serve", "--host", "0.0.0.0", "--port", "8000"]
