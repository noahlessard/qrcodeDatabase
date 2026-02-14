FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app.py .

# Create data directory for SQLite database
RUN mkdir -p /data

# Expose port
EXPOSE 5000

# Set environment variable for database location
ENV DATABASE_PATH=/data/qrcodes.db

# Run the application
CMD ["python", "app.py"]