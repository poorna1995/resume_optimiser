"""
FastAPI application for Resume Optimizer multiagent system
"""
import os
import uuid
import hashlib
import shutil
import asyncio
from typing import Optional, Dict, Any, List
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks, Depends
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn

from .crew import ResumeCrew
from .s3_utils import upload_file_to_s3, S3Manager
from .models import JobRequirements, ResumeOptimization, CompanyResearch

# Initialize FastAPI app
app = FastAPI(
    title="Resume Optimizer API",
    description="Multiagent CrewAI system for resume optimization",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global job tracking (in production, use Redis or database)
job_tracker: Dict[str, Dict[str, Any]] = {}

# Pydantic models for API
class JobRequest(BaseModel):
    job_url: str = Field(..., description="URL of the job posting")
    company_name: Optional[str] = Field(None, description="Name of the company")
    resume_url: Optional[str] = Field(None, description="URL to resume file (if not uploading)")

class JobResponse(BaseModel):
    job_id: str = Field(..., description="Unique job identifier")
    status: str = Field(..., description="Job status: pending, processing, completed, failed")
    message: str = Field(..., description="Status message")

class JobStatus(BaseModel):
    job_id: str
    status: str
    progress: Optional[int] = Field(None, description="Progress percentage (0-100)")
    result_urls: Optional[Dict[str, str]] = Field(None, description="URLs to result files")
    error_message: Optional[str] = Field(None, description="Error message if failed")
    created_at: datetime
    completed_at: Optional[datetime] = None

class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    version: str

def get_project_root() -> str:
    """Get the project root directory"""
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))

def save_uploaded_file(uploaded_file: UploadFile) -> str:
    """Save uploaded resume and return the file path"""
    try:
        project_root = get_project_root()
        knowledge_root = os.path.join(project_root, 'knowledge')
        os.makedirs(knowledge_root, exist_ok=True)

        # Read file content
        file_content = uploaded_file.file.read()
        
        # Compute hash for deterministic folder naming
        sha256 = hashlib.sha256(file_content).hexdigest()[:12]
        
        # Create per-resume folder
        per_resume_dir = os.path.join(knowledge_root, sha256)
        if os.path.isdir(per_resume_dir):
            shutil.rmtree(per_resume_dir)
        os.makedirs(per_resume_dir, exist_ok=True)

        # Save file
        file_extension = os.path.splitext(uploaded_file.filename)[1]
        safe_name = f"resume{file_extension or '.pdf'}"
        file_path = os.path.join(per_resume_dir, safe_name)

        with open(file_path, "wb") as f:
            f.write(file_content)

        return file_path
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving file: {str(e)}")

async def process_resume_optimization(job_id: str, job_url: str, company_name: Optional[str], resume_path: Optional[str]):
    """Background task to process resume optimization"""
    try:
        # Update job status
        job_tracker[job_id]["status"] = "processing"
        job_tracker[job_id]["progress"] = 10

        project_root = get_project_root()
        base_output_dir = os.path.join(project_root, 'output')
        os.makedirs(base_output_dir, exist_ok=True)

        # Change to project root for proper path resolution
        original_cwd = os.getcwd()
        os.chdir(project_root)

        try:
            # Initialize crew
            crew_instance = ResumeCrew()
            crew_instance.setup(job_url, company_name, resume_path)
            
            job_tracker[job_id]["progress"] = 30

            # Run the crew
            result = crew_instance.crew().kickoff(inputs={
                "job_url": job_url,
                "company_name": company_name or ""
            })

            job_tracker[job_id]["progress"] = 70

            # Process results
            sub_output_dir = os.path.join(project_root, crew_instance.output_subdir or 'output')
            result_urls = {}

            # Upload results to S3 if configured
            s3_bucket = os.getenv("S3_BUCKET_NAME")
            if s3_bucket:
                s3_prefix_base = os.getenv("S3_PREFIX", "resume-optimiser/outputs")
                per_resume_folder = os.path.basename(sub_output_dir.rstrip('/'))
                s3_prefix = f"{s3_prefix_base.rstrip('/')}/{per_resume_folder}"

                output_files = [
                    'optimized_resume.md',
                    'final_report.md',
                    'job_analysis.json',
                    'resume_optimization.json',
                    'company_research.json'
                ]

                for filename in output_files:
                    file_path = os.path.join(sub_output_dir, filename)
                    if os.path.exists(file_path):
                        try:
                            guessed_type = "text/markdown" if filename.endswith(".md") else (
                                "application/json" if filename.endswith(".json") else "text/plain"
                            )
                            url = upload_file_to_s3(
                                local_path=file_path,
                                bucket=s3_bucket,
                                key_prefix=s3_prefix,
                                content_type=guessed_type,
                            )
                            result_urls[filename] = url
                        except Exception as e:
                            print(f"S3 upload failed for {filename}: {e}")

            # Update job status
            job_tracker[job_id]["status"] = "completed"
            job_tracker[job_id]["progress"] = 100
            job_tracker[job_id]["result_urls"] = result_urls
            job_tracker[job_id]["completed_at"] = datetime.utcnow()

        finally:
            os.chdir(original_cwd)

    except Exception as e:
        job_tracker[job_id]["status"] = "failed"
        job_tracker[job_id]["error_message"] = str(e)
        job_tracker[job_id]["completed_at"] = datetime.utcnow()





@app.get("/", response_model=HealthResponse)
async def root():
    """Root endpoint with health check"""
    return HealthResponse(
        status="healthy",
        timestamp=datetime.utcnow(),
        version="1.0.0"
    )

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    return HealthResponse(
        status="healthy",
        timestamp=datetime.utcnow(),
        version="1.0.0"
    )

@app.post("/optimize", response_model=JobResponse)
async def optimize_resume(
    background_tasks: BackgroundTasks,
    job_url: str,
    company_name: Optional[str] = None,
    resume_file: Optional[UploadFile] = File(None)
):
    """
    Start resume optimization process
    
    Args:
        job_url: URL of the job posting
        company_name: Optional company name
        resume_file: Optional resume file upload
    
    Returns:
        Job ID for tracking the optimization process
    """
    try:
        # Generate unique job ID
        job_id = str(uuid.uuid4())
        
        # Save uploaded file if provided
        resume_path = None
        if resume_file:
            resume_path = save_uploaded_file(resume_file)
        
        # Initialize job tracking
        job_tracker[job_id] = {
            "status": "pending",
            "progress": 0,
            "job_url": job_url,
            "company_name": company_name,
            "resume_path": resume_path,
            "created_at": datetime.utcnow(),
            "result_urls": None,
            "error_message": None,
            "completed_at": None
        }
        
        # Start background processing
        background_tasks.add_task(
            process_resume_optimization,
            job_id,
            job_url,
            company_name,
            resume_path
        )
        
        return JobResponse(
            job_id=job_id,
            status="pending",
            message="Job submitted successfully"
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/job/{job_id}", response_model=JobStatus)
async def get_job_status(job_id: str):
    """Get the status of a specific job"""
    if job_id not in job_tracker:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job_data = job_tracker[job_id]
    return JobStatus(
        job_id=job_id,
        status=job_data["status"],
        progress=job_data.get("progress"),
        result_urls=job_data.get("result_urls"),
        error_message=job_data.get("error_message"),
        created_at=job_data["created_at"],
        completed_at=job_data.get("completed_at")
    )

@app.get("/jobs", response_model=List[JobStatus])
async def list_jobs():
    """List all jobs"""
    jobs = []
    for job_id, job_data in job_tracker.items():
        jobs.append(JobStatus(
            job_id=job_id,
            status=job_data["status"],
            progress=job_data.get("progress"),
            result_urls=job_data.get("result_urls"),
            error_message=job_data.get("error_message"),
            created_at=job_data["created_at"],
            completed_at=job_data.get("completed_at")
        ))
    
    return sorted(jobs, key=lambda x: x.created_at, reverse=True)

@app.delete("/job/{job_id}")
async def delete_job(job_id: str):
    """Delete a specific job"""
    if job_id not in job_tracker:
        raise HTTPException(status_code=404, detail="Job not found")
    
    del job_tracker[job_id]
    return {"message": "Job deleted successfully"}

@app.get("/job/{job_id}/download/{filename}")
async def download_result_file(job_id: str, filename: str):
    """Download a specific result file"""
    if job_id not in job_tracker:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job_data = job_tracker[job_id]
    if job_data["status"] != "completed":
        raise HTTPException(status_code=400, detail="Job not completed yet")
    
    # Check if file exists locally
    project_root = get_project_root()
    crew_instance = ResumeCrew()
    crew_instance.setup(
        job_data["job_url"],
        job_data["company_name"],
        job_data["resume_path"]
    )
    
    sub_output_dir = os.path.join(project_root, crew_instance.output_subdir or 'output')
    file_path = os.path.join(sub_output_dir, filename)
    
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    
    return FileResponse(
        path=file_path,
        filename=filename,
        media_type='application/octet-stream'
    )

@app.get("/metrics")
async def get_metrics():
    """Get basic metrics about the service"""
    total_jobs = len(job_tracker)
    completed_jobs = sum(1 for job in job_tracker.values() if job["status"] == "completed")
    failed_jobs = sum(1 for job in job_tracker.values() if job["status"] == "failed")
    processing_jobs = sum(1 for job in job_tracker.values() if job["status"] == "processing")
    
    return {
        "total_jobs": total_jobs,
        "completed_jobs": completed_jobs,
        "failed_jobs": failed_jobs,
        "processing_jobs": processing_jobs,
        "success_rate": (completed_jobs / total_jobs * 100) if total_jobs > 0 else 0
    }

if __name__ == "__main__":
    uvicorn.run(
        "fastapi_app:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
