#!/bin/bash

# Resume Optimizer Docker Run Script
echo "🚀 Starting Resume Optimizer..."

# Build the Docker image
echo "📦 Building Docker image..."
docker build -t resume-optimizer .

# Run the container
echo "🏃 Running container on port 8000..."
docker run -p 8000:8000 resume-optimizer
