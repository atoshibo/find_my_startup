from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.api import runs, results, concepts, startups, manual_review
from backend.db.database import engine, init_db
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Global Startup Radar API",
    description="API for automated startup discovery and analysis",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(runs.router, prefix="/api/v1", tags=["runs"])
app.include_router(results.router, prefix="/api/v1", tags=["results"])
app.include_router(concepts.router, prefix="/api/v1", tags=["concepts"])
app.include_router(startups.router, prefix="/api/v1", tags=["startups"])
app.include_router(manual_review.router, prefix="/api/v1", tags=["manual_review"])


@app.on_event("startup")
async def startup_event():
    """Initialize database on startup"""
    init_db()
    logger.info("Database initialized")


@app.get("/")
async def root():
    return {
        "message": "Global Startup Radar API",
        "version": "1.0.0",
        "docs": "/docs"
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}

