"""
Shared Models for SiteScribe API

Defines the canonical data structures used across the application for progress
tracking, status updates, and workflow management.
"""

from enum import Enum
from typing import Dict, Optional, Any
from pydantic import BaseModel, Field


class WorkflowPhase(str, Enum):
    """
    Workflow phases representing distinct stages of processing.
    
    The workflow progresses through these phases in order:
    INITIALIZING -> SCRAPING -> EMBEDDING -> COMPLETE
    
    ERROR can occur at any point and terminates the workflow.
    """
    INITIALIZING = "initializing"
    SCRAPING = "scraping"
    EMBEDDING = "embedding"  # Renamed from "ingestion" for clarity
    COMPLETE = "complete"
    ERROR = "error"


class WorkflowStatus(str, Enum):
    """
    Status of the current workflow phase or overall workflow.
    """
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ProgressUpdate(BaseModel):
    """
    Progress update sent from backend to frontend via SSE.
    
    This is the canonical structure for all progress updates. The frontend
    should use this exact structure for type safety.
    """
    dataset_id: str = Field(..., description="ID of the dataset being processed")
    phase: WorkflowPhase = Field(..., description="Current workflow phase")
    status: WorkflowStatus = Field(..., description="Status of the current phase")
    progress: float = Field(
        ..., 
        ge=0, 
        le=100, 
        description="Overall progress percentage (0-100)"
    )
    message: str = Field(..., description="Human-readable status message")
    
    # Optional website-specific fields
    website_index: Optional[int] = Field(
        None, 
        description="Index of the website being processed (for multi-website datasets)"
    )
    website_url: Optional[str] = Field(
        None,
        description="URL of the website being processed"
    )
    website_progress: Optional[float] = Field(
        None, 
        ge=0, 
        le=100, 
        description="Progress for this specific website (0-100)"
    )
    website_status: Optional[WorkflowStatus] = Field(
        None,
        description="Status of this specific website"
    )
    
    # Additional details
    details: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
        description="Additional details about the progress"
    )
    
    class Config:
        use_enum_values = True  # Serialize enums as their values


class WebsiteConfig(BaseModel):
    """Configuration for a website to be scraped."""
    url: str = Field(..., description="URL to scrape")
    depth: int = Field(default=1, ge=0, description="Maximum crawl depth")


class CreateDatasetRequest(BaseModel):
    """Request body for creating a new dataset."""
    name: str = Field(..., description="Name of the dataset")
    websites: list[WebsiteConfig] = Field(..., description="List of websites to scrape")
    user_id: Optional[str] = Field(None, description="User ID (ignored, taken from header)")


class AddWebsiteRequest(BaseModel):
    """Request body for adding a website to an existing dataset."""
    url: str = Field(..., description="URL to add")
    depth: int = Field(default=1, ge=0, description="Crawl depth (0 for single page)")


class DatasetResponse(BaseModel):
    """Response model for dataset endpoints."""
    id: str
    name: str
    status: str  # 'pending', 'processing', 'completed', 'failed'
    progress: float
    websites: list[Dict[str, Any]]
    createdAt: str
    error: Optional[str] = None
    user_id: Optional[str] = None

