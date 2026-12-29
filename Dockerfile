# Same Python version as the GitHub Actions workflows.
FROM python:3.11-slim

# Logs appear at once instead of being buffered; no .pyc files in the image.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dependencies first: this slow layer is rebuilt only when requirements.txt changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Code last: it changes most often. .dockerignore keeps .env, .git and data out.
COPY . .

# Run as an ordinary user. It can write to the data folders, not change the code.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p data output site \
    && chown app:app /app data output site
USER app

# `docker run research-roundup <command>` = `python main.py <command>`
ENTRYPOINT ["python", "main.py"]
CMD ["--help"]
