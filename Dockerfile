FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
WORKDIR /app
COPY ontology_project/requirements.txt ontology_project/requirements.txt
COPY search_service/requirements.txt search_service/requirements.txt
RUN pip install --no-cache-dir -r search_service/requirements.txt \
    && useradd --create-home --uid 10001 app \
    && mkdir /data && chown app:app /data
COPY --chown=app:app . /app
USER app
EXPOSE 8080
CMD ["python", "run.py", "--bind", "0.0.0.0", "--data", "/data", "--model-cache", "/models"]
