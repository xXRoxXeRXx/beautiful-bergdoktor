# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install Python dependencies
COPY web/requirements.txt ./web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt

# Copy all application files
COPY models.py .
COPY checker.py .
COPY notifications.py .
COPY database.py .
COPY notifyDoctolibDoctorsAppointment.py .
COPY entrypoint.py .
COPY web/ ./web/

# Local time for notifications, logs and the meaning of "today" (override with -e TZ=...)
ENV TZ=Europe/Berlin

# Create data directory
RUN mkdir -p /data

# Create a non-root user for security
RUN useradd --create-home --shell /bin/bash app \
    && chown -R app:app /app /data

USER app

# Single entrypoint for both bot loop and web interface
CMD ["python", "entrypoint.py"]