FROM python:3.12-slim-bookworm
WORKDIR /app
COPY gateway.py dashboard.py throughput.py dashboard.html /app/
USER 65534:65534
EXPOSE 8000
CMD ["python", "-u", "/app/gateway.py"]
