# Resume Optimizer

A multiagent CrewAI system for resume optimization that analyzes job postings and provides personalized resume improvement suggestions.

## End-to-end workflow (AWS-first: EKS + SQS + S3 + RDS-ready)

High-level:

- Users -> ALB/API Gateway -> FastAPI (`/optimize`).
- API either runs job locally (BackgroundTasks) or enqueues to SQS.
- Worker Deployment consumes SQS messages, runs `ResumeCrew`, writes artifacts, uploads to S3.
- Optional: Persist long-term metadata to RDS; session/context in ElastiCache.

### From user interaction to response

1. User submits job URL and resume via UI or API.
2. API saves resume to `knowledge/<hash>/resume.pdf` and creates a job id.
3. If `SQS_QUEUE_URL` is set, API enqueues job payload to SQS and returns `{job_id, status: queued}`.
4. Worker receives message, runs `ResumeCrew` sequential tasks:
   - Job analysis -> `output/<hash>/job_analysis.json`
   - Resume optimization -> `output/<hash>/resume_optimization.json`
   - Company research -> `output/<hash>/company_research.json`
   - Generate optimized resume -> `output/<hash>/optimized_resume.md`
   - Generate report -> `output/<hash>/final_report.md`
5. Worker uploads artifacts to S3 under `s3://$S3_BUCKET/$S3_PREFIX/<hash>/` and deletes the SQS message.
6. Client polls `/job/{job_id}` for status and retrieves result URLs when completed.

## Features

- **Job Analysis**: Extracts requirements from job postings
- **Resume Optimization**: Provides specific suggestions to improve resume content
- **Company Research**: Gathers insights about target companies
- **Match Scoring**: Calculates how well your resume matches job requirements
- **FastAPI Interface**: RESTful API for easy integration

## Quick Start

### Using Docker (Recommended)

1. **Build and run the container:**

   ```bash
   docker build -t resume-optimizer .
   docker run -p 8000:8000 resume-optimizer
   ```

2. **Access the API:**
   - API Documentation: http://localhost:8000/docs
   - Health Check: http://localhost:8000/health

### Using Docker Compose

```bash
docker-compose up --build
```

## API Endpoints

- `GET /` - Root endpoint with health status
- `GET /health` - Health check
- `POST /optimize` - Start resume optimization process
- `GET /job/{job_id}` - Get job status
- `GET /jobs` - List all jobs
- `DELETE /job/{job_id}` - Delete a job

## Project Structure

```
resume_optimiser/
├── src/
│   └── resume_optimiser/
│       ├── api.py          # FastAPI application
│       ├── crew.py         # CrewAI agents and tasks
│       ├── models.py       # Pydantic data models
│       ├── s3_utils.py     # AWS S3 utilities
│       └── tools/          # Custom tools
├── Dockerfile              # Container configuration
├── docker-compose.yml      # Multi-service setup
├── pyproject.toml          # Python dependencies
└── README.md              # This file
```

## Environment Variables

Set these environment variables for full functionality:

- `OPENAI_API_KEY` - OpenAI API key for LLM access
- `SERPER_API_KEY` - Serper API key for web search
- `AWS_ACCESS_KEY_ID` - AWS credentials
- `AWS_SECRET_ACCESS_KEY` - AWS credentials
- `AWS_REGION` - AWS region
- `S3_BUCKET_NAME` - S3 bucket for storing results
- `S3_PREFIX` - optional S3 prefix
- `S3_AUTO_CREATE_BUCKET` - optional, true/false
- `SQS_QUEUE_URL` - optional, enables async queue + worker path

## Usage Example

1. **Start the service:**

   ```bash
   docker run -p 8000:8000 resume-optimizer
   ```

2. **Submit a job:**

   ```bash
   curl -X POST "http://localhost:8000/optimize" \
        -H "Content-Type: application/json" \
        -d '{
          "job_url": "https://example.com/job-posting",
          "company_name": "Example Corp"
        }'
   ```

3. **Check job status:**
   ```bash
   curl "http://localhost:8000/job/{job_id}"
   ```

## Development

### Local Setup

1. Install dependencies:

   ```bash
   pip install uv
   uv sync
   ```

2. Run the application:
   ```bash
   python -m uvicorn resume_optimiser.api:app --reload
   ```

### Worker (SQS)

```
export SQS_QUEUE_URL=... # if using SQS
python -m resume_optimiser.worker
```

## Troubleshooting

### Common Issues

1. **Permission Errors**: The container runs as a non-root user. Ensure proper permissions are set.

2. **Missing Dependencies**: All dependencies are installed via `uv` in the Dockerfile.

3. **API Key Issues**: Make sure to set the required environment variables.

### Health Check

Visit http://localhost:8000/health to verify the service is running correctly.
