# Deployment preparation: build/benchmark before public use.
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# CPU wheels avoid unnecessary CUDA runtime in Docling hosting.
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --uid 10001 researchlens && mkdir -p /models/huggingface && chown -R researchlens:researchlens /models
COPY --chown=researchlens:researchlens src ./src
USER researchlens

FROM runtime AS worker
ENV HF_HOME=/models/huggingface
# Public downloads during image build; no application credentials supplied.
RUN python -m src.cloud.provision_models
ENV APP_ENV=production HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PARSER_MODEL_CACHE=/models/huggingface PARSER_STAGING_ROOT=/tmp/researchlens-parser
CMD ["python", "-m", "src.cloud.worker"]

FROM worker AS isolation-tests
ENV APP_ENV=development
COPY --chown=researchlens:researchlens tests ./tests
COPY --chown=researchlens:researchlens benchmarks/semantic_verification/dataset.json ./benchmarks/semantic_verification/dataset.json
# Test fixtures only; never deploy this target as the application.
CMD ["python", "-B", "-m", "unittest", "tests.test_parser_isolation_runtime", "tests.test_phase2.TestParserBoundaries"]

FROM runtime AS api
ENV APP_ENV=production
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/api/health',timeout=3)" || exit 1
CMD ["sh", "-c", "exec python -m uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log --timeout-graceful-shutdown 130"]
