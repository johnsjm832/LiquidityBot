FROM python:3.13-slim
WORKDIR /app
COPY service.py monitor.py dashboard.html adaptive_results.json adaptive.py core_data.py engine.py experiment.py lab.py strategies.py sessions.py simulate.py signals.py replay.py audit.py ./
CMD ["python", "-B", "-u", "service.py"]
