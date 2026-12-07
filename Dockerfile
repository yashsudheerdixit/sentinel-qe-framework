FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY sut ./sut
COPY ai_qe ./ai_qe
COPY perf ./perf
COPY specs ./specs
COPY pyproject.toml .

ENV CHAOS_MODE=none
EXPOSE 8000

CMD ["uvicorn", "sut.app:app", "--host", "0.0.0.0", "--port", "8000"]
