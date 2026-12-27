FROM python:3.13-slim
WORKDIR /app
COPY crypto_screen.py crypto_screen_results.json flex.py ./
COPY research_lab/__init__.py research_lab/compare.py research_lab/test_compare.py research_lab/check.sh ./research_lab/
USER 65532:65532
CMD ["sh", "research_lab/check.sh"]
