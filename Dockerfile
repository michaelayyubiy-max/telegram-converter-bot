FROM python:3.11-slim

# Install system dependencies (FFmpeg, OpenCV, Node.js for yt-dlp)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    nodejs \
    libgl1 \
    libglib2.0-0 \
    curl \
    fonts-dejavu-core \
    fonts-freefont-ttf \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY . .

# Create temp directory with write permissions for non-root containers
RUN mkdir -p /app/temp && chmod -R 777 /app/temp

# Run bot
CMD ["python", "bot.py"]
