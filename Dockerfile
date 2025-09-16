# Multi-stage Dockerfile for Resume Optimizer FastAPI application
FROM python:3.11-slim AS base

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app

# Install system dependencies
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        wget \
        ca-certificates \
        git \
        && apt-get clean \
        && rm -rf /var/lib/apt/lists/*


# Set work directory
WORKDIR /app

# Install Python dependencies
COPY pyproject.toml uv.lock ./
RUN pip install uv && uv sync --frozen --no-dev

# Install the package in development mode
RUN uv run pip install -e .

# Install uvicorn globally
RUN pip install uvicorn[standard]

# Copy source code
COPY src/ ./src/


# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \
    CMD wget --spider -q http://localhost:8000/health || exit 1

# Run the application with single worker to avoid permission issues
CMD ["python", "-m", "uvicorn", "src.resume_optimiser.api:app", "--host", "0.0.0.0", "--port", "8000"]