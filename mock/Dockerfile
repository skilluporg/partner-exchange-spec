FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY mock/requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY mock ./mock
COPY examples ./examples
COPY openapi ./openapi
RUN useradd --system mock
USER mock
EXPOSE 8000
CMD ["uvicorn", "mock.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
