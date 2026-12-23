FROM python:3.13-slim
WORKDIR /app
COPY service.py adaptive_results.json ./
USER 65532:65532
CMD ["python", "-I", "-B", "-u", "service.py"]
