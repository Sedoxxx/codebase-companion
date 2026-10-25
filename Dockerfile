FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY companion ./companion
COPY data ./data

# OPENAI_API_KEY is passed at run time (docker run --env-file .env ...), never baked in.
ENTRYPOINT ["python", "-m", "companion"]
CMD ["--help"]
