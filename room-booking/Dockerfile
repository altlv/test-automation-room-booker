# Room Booking demo. Fixture data lives in /data (mount a volume to keep it).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data HOST=0.0.0.0 PORT=8765 ALLOWED_HOSTS=localhost,127.0.0.1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 app && mkdir /data && chown app /data
COPY booking ./booking
COPY static ./static
COPY run.py seed.json ./
USER app
EXPOSE 8765
VOLUME ["/data"]
# Reset only when there is no database yet; later starts keep the data.
CMD ["sh", "-c", "[ -f /data/booking.db ] || python run.py --reset --profile demo; exec python run.py"]
