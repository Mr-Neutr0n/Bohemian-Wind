# Bohemian Wind browser pilot: the site check from a boundary, as a small web service.
# Build from the repository root:   docker build -f deploy/azure/Dockerfile -t bohemian-wind-pilot .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg HOME=/home/pilot PORT=8080
RUN useradd --create-home --home-dir /home/pilot --uid 10001 pilot
WORKDIR /srv
# only what the site check needs: no wake models, no Word reports, no atlas reader
RUN pip install --no-cache-dir "numpy>=1.26" "pandas>=2.2" "matplotlib>=3.8" "scipy>=1.11"
COPY pyproject.toml README.md LICENSE ./
COPY bohemian_wind ./bohemian_wind
RUN pip install --no-cache-dir --no-deps .
USER pilot
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --retries=3 CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8080'), timeout=4)"
CMD ["python", "-m", "bohemian_wind", "pilot", "--host", "0.0.0.0"]
