# Deployment preparation: build/benchmark before public use.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# CPU wheels avoid unnecessary CUDA runtime in Docling hosting.
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --uid 10001 researchlens
COPY --chown=researchlens:researchlens src ./src
USER researchlens
EXPOSE 8000
CMD ["python","-m","uvicorn","src.api.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
