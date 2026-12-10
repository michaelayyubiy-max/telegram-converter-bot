FROM python:3.11-slim

# Install system dependencies (FFmpeg, OpenCV dependencies)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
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

# Create temp directory with write permissions for non-root containers (e.g. HF Spaces)
RUN mkdir -p /app/temp && chmod -R 777 /app/temp

ENV PORT=7860
EXPOSE 7860

# Run bot
CMD ["python", "bot.py"]
