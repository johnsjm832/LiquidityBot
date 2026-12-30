FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY archive_worker.py journal.py migration.py validation_feed.py benchmark25.py trial24.py challengers.py telemetry.py live_bars.py timing.py flex.py paper.html paper.py crypto_screen.py crypto_history.py btc_stream.py service.py forward.py monitor.py dashboard.html adaptive_results.json adaptive.py core_data.py engine.py experiment.py lab.py strategies.py sessions.py simulate.py signals.py replay.py audit.py ./
COPY test_journal.py test_benchmark25.py test_challengers.py test_telemetry.py test_timing.py test_flex.py test_paper.py test_btc_stream.py test_forward.py test_adaptive.py test_engine.py test_service.py ./
RUN python -B -m unittest test_journal test_benchmark25 test_challengers test_telemetry test_timing test_flex test_paper test_btc_stream test_forward test_engine test_service test_adaptive && rm test_journal.py test_benchmark25.py test_challengers.py test_telemetry.py test_timing.py test_flex.py test_paper.py test_btc_stream.py test_forward.py test_engine.py test_service.py test_adaptive.py
CMD ["python", "-B", "-u", "service.py"]
