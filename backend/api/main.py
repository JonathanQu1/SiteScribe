"""
Unified API Server for SiteScribe
Combines web scraping and ChromaDB ingestion with progress streaming

This module uses:
- ProgressManager: Centralized progress tracking and SSE streaming
- WorkflowPhase/WorkflowStatus: Standardized state enums
- ProgressUpdate: Canonical progress update schema
"""

import os
import sys
import asyncio
import uuid
import json
import logging
import shutil
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, BackgroundTasks, Header, Query, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, HttpUrl
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn
import httpx

# Load environment variables from .env file
load_dotenv()

# Add parent directories to path for imports
backend_dir = Path(__file__).parent.parent
sys.path.insert(0, str(backend_dir))

from UnifiedWorkflow.scrape_and_ingest import UnifiedWorkflow
from api.database import DatasetDB
from api.scrape_cache import find_cached_scrape, copy_cached_scrape, store_scrape_in_cache, cleanup_empty_directories
from api.progress_manager import ProgressManager
from api.models import (
    ProgressUpdate,
    WorkflowPhase,
    WorkflowStatus,
    WebsiteConfig,
    CreateDatasetRequest,
    AddWebsiteRequest,
    DatasetResponse,
)

# Import for RAG chat functionality
import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser, JsonOutputParser

# Import for Tavily web search fallback
try:
    from tavily import TavilyClient
    TAVILY_AVAILABLE = True
except ImportError:
    TAVILY_AVAILABLE = False
    logger.warning("tavily-python not installed. Tavily fallback will not be available.")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="SiteScribe API", version="1.0.0")

# Request logging middleware
class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Extract user ID from headers
        user_id = request.headers.get("X-User-Id", "N/A")
        
        # Extract client IP
        client_ip = request.client.host if request.client else "N/A"
        
        # Extract request path and method
        path = request.url.path
        method = request.method
        
        # Extract query parameters
        query_params = dict(request.query_params) if request.query_params else {}
        
        # Log request start
        logger.info(
            f"API Request: {method} {path} | "
            f"User ID: {user_id} | "
            f"IP: {client_ip} | "
            f"Query Params: {query_params if query_params else 'None'}"
        )
        
        # Process request
        start_time = datetime.now()
        response = await call_next(request)
        process_time = (datetime.now() - start_time).total_seconds()
        
        # Log response
        logger.info(
            f"API Response: {method} {path} | "
            f"Status: {response.status_code} | "
            f"User ID: {user_id} | "
            f"Process Time: {process_time:.3f}s"
        )
        
        return response

# Add request logging middleware
app.add_middleware(RequestLoggingMiddleware)

# CORS middleware
cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:3001").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Helper function to get ProductionData base directory
def get_production_data_dir() -> Path:
    """Get the ProductionData base directory."""
    return Path(__file__).parent.parent.parent / "ProductionData"

# Helper function to get ChromaDB path (shared across all datasets)
def get_chroma_db_path() -> str:
    """Get the shared ChromaDB path."""
    chroma_db_dir = get_production_data_dir() / "chroma_db"
    chroma_db_dir.mkdir(parents=True, exist_ok=True)
    return str(chroma_db_dir)

# Helper function to get scraping directory for a dataset
def get_scraping_dir(user_id: Optional[str], dataset_id: str) -> Path:
    """Get the scraping directory for a dataset."""
    if user_id:
        scraping_dir = get_production_data_dir() / "Scraping" / user_id / dataset_id
    else:
        scraping_dir = get_production_data_dir() / "Scraping" / dataset_id
    scraping_dir.mkdir(parents=True, exist_ok=True)
    return scraping_dir

def save_query_log(
    user_id: str,
    question: str,
    dataset_ids: List[str],
    retrieved_documents: List[Dict],
    filtered_documents: List[Dict],
    llm_prompt: Dict,
    llm_response: str,
    session_id: Optional[str] = None,
    tavily_used: bool = False,
    tavily_sources: Optional[List[Dict]] = None
):
    """
    Save a query log to a JSON file.
    
    Args:
        user_id: User ID
        question: The user's question
        dataset_ids: List of dataset IDs used
        retrieved_documents: Documents retrieved from vector DB (before filtering)
        filtered_documents: Documents after filtering
        llm_prompt: Full prompt sent to LLM (system + human messages)
        llm_response: Response from LLM
        session_id: Optional session ID
        tavily_used: Whether Tavily web search was used
        tavily_sources: List of Tavily sources if Tavily was used
    """
    try:
        # Create logs directory
        logs_dir = get_production_data_dir() / "query_logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        
        # Create log entry
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "user_id": user_id,
            "session_id": session_id,
            "question": question,
            "dataset_ids": dataset_ids,
            "retrieved_documents": retrieved_documents,
            "filtered_documents": filtered_documents,
            "llm_prompt": llm_prompt,
            "llm_response": llm_response,
            "tavily_used": tavily_used,
            "tavily_sources": tavily_sources or []
        }
        
        # Create filename with timestamp
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"query_log_{timestamp_str}.json"
        filepath = logs_dir / filename
        
        # Save to file
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(log_entry, f, indent=2, ensure_ascii=False)
        
        logger.info(f"Query log saved to {filepath}")
        
    except Exception as e:
        logger.error(f"Error saving query log: {e}", exc_info=True)

# Initialize database
production_data_dir = get_production_data_dir()
sqlite_db_dir = production_data_dir / "sqlite_db"
sqlite_db_dir.mkdir(parents=True, exist_ok=True)
db_path = os.getenv("DATABASE_PATH", str(sqlite_db_dir / "datasets.db"))
db = DatasetDB(db_path=db_path)

# In-memory storage for progress managers (handles SSE streaming)
# Maps dataset_id -> ProgressManager instance
progress_managers: Dict[str, ProgressManager] = {}

# Legacy alias for compatibility (returns the queue from the progress manager)
def get_progress_queue(dataset_id: str) -> Optional[asyncio.Queue]:
    """Get the progress queue for a dataset (for SSE streaming)."""
    manager = progress_managers.get(dataset_id)
    return manager.queue if manager else None

# Backwards compatibility alias
progress_streams = progress_managers  # type: ignore


# Authentication and Authorization dependencies
async def require_user_id(x_user_id: Optional[str] = Header(None, alias="X-User-Id")) -> str:
    """Dependency to require user ID on all authenticated endpoints."""
    if not x_user_id:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please provide X-User-Id header."
        )
    return x_user_id


def verify_dataset_ownership(dataset: Dict, user_id: str) -> None:
    """Verify that the user owns the dataset."""
    dataset_user_id = dataset.get("user_id")
    if not dataset_user_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied. This dataset does not belong to any user."
        )
    if dataset_user_id != user_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied. You do not have permission to access this dataset."
        )


# Models are imported from api.models
# WebsiteConfig, CreateDatasetRequest, DatasetResponse, ProgressUpdate, WorkflowPhase, WorkflowStatus


async def process_websites(
    dataset_id: str,
    dataset_name: str,
    websites: List[Tuple[int, WebsiteConfig]],
    user_id: Optional[str] = None,
    is_new_dataset: bool = True
):
    """
    Process one or more websites for scraping and embedding.
    
    This is the unified processing function that handles both new datasets
    and adding websites to existing datasets. It uses ProgressManager for
    centralized progress tracking and SSE streaming.
    
    Args:
        dataset_id: Dataset ID
        dataset_name: Dataset name (for logging)
        websites: List of (website_index, WebsiteConfig) tuples
        user_id: User ID for directory structure
        is_new_dataset: If True, update overall dataset status
    """
    manager = progress_managers.get(dataset_id)
    if not manager:
        logger.error(f"No progress manager found for dataset {dataset_id}")
        return
    
    try:
        # Update status to processing
        if is_new_dataset:
            db.update_dataset(dataset_id, status="processing", progress=0.0)
        
        # Send initial progress update
        await manager.send_update(ProgressUpdate(
            dataset_id=dataset_id,
            phase=WorkflowPhase.INITIALIZING,
            status=WorkflowStatus.PROCESSING,
            progress=0.0,
            message="Starting workflow..."
        ))
        
        # Get API keys from environment
        google_api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        spider_api_key = os.getenv("SPIDER_API_KEY")
        
        # Determine base directory for this dataset
        base_dir = get_scraping_dir(user_id, dataset_id)
        
        total_websites = len(websites)
        completed_count = 0
        
        # Process each website
        for i, (idx, website) in enumerate(websites):
            progress_start = (i / total_websites) * 100
            progress_end = ((i + 1) / total_websites) * 100
            
            # Signal website start
            await manager.signal_website_start(idx, website.url, total_websites)
            
            try:
                # Process this website
                await _process_single_website_internal(
                    dataset_id=dataset_id,
                    website=website,
                    website_index=idx,
                    progress_manager=manager,
                    progress_start=progress_start,
                    progress_end=progress_end,
                    base_dir=base_dir,
                    google_api_key=google_api_key,
                    spider_api_key=spider_api_key
                )
                
                # Signal website complete
                await manager.signal_website_complete(idx, website.url, total_websites)
                completed_count += 1
                
            except Exception as e:
                error_msg = str(e)
                logger.error(f"Error processing website {website.url}: {error_msg}", exc_info=True)
                await manager.signal_website_error(idx, website.url, error_msg)
        
        # All websites processed - signal completion
        await manager.signal_completion(total_websites, completed_count)
        
    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        logger.error(error_msg, exc_info=True)
        await manager.signal_error(error_msg)


async def _process_single_website_internal(
    dataset_id: str,
    website: WebsiteConfig,
    website_index: int,
    progress_manager: ProgressManager,
    progress_start: float,
    progress_end: float,
    base_dir: Path,
    google_api_key: Optional[str],
    spider_api_key: Optional[str]
):
    """
    Internal function to process a single website.
    
    This handles the actual scraping/embedding workflow for one website,
    including cache handling and progress tracking.
    """
    # Determine output directory for this website
    website_output_dir = base_dir / f"website_{website_index}"
    
    # Determine ChromaDB path and collection name
    db_path = get_chroma_db_path()
    collection_name = f"dataset_{dataset_id}_website_{website_index}"
    
    # Check cache first
    cached_path = find_cached_scrape(website.url, website.depth, base_dir)
    used_cache = False
    
    if cached_path:
        logger.info(f"Using cached scrape for {website.url} (depth {website.depth})")
        
        if copy_cached_scrape(cached_path, website_output_dir):
            used_cache = True
            
            # Save URLs from cached link_results.txt to database
            link_results_path = website_output_dir / "data-source" / "link_results.txt"
            if link_results_path.exists():
                try:
                    with open(link_results_path, 'r', encoding='utf-8') as f:
                        urls = [line.strip() for line in f if line.strip()]
                    if urls:
                        db.add_urls_to_website(dataset_id, website_index, urls)
                        logger.info(f"Saved {len(urls)} URL(s) from cache to database for website {website_index}")
                except Exception as e:
                    logger.warning(f"Error saving cached URLs to database: {e}")
        else:
            logger.warning(f"Failed to copy cached scrape, will scrape fresh")
            used_cache = False
    
    # Create progress callback using ProgressManager
    callback = progress_manager.create_workflow_callback(
        website_index=website_index,
        website_url=website.url,
        progress_start=progress_start,
        progress_end=progress_end,
        use_cache=used_cache
    )
    
    # Create and run workflow
    if not used_cache:
        # Full workflow: scrape then embed
        workflow = UnifiedWorkflow(
            root_url=website.url,
            max_depth=website.depth,
            output_dir=str(website_output_dir),
            db_path=db_path,
            collection_name=collection_name,
            google_api_key=google_api_key,
            spider_api_key=spider_api_key,
            progress_callback=callback,
            verify_ssl=True,
            max_concurrent=50
        )
        
        await workflow.run()
        
        # Store in cache after successful scrape
        store_scrape_in_cache(website_output_dir, website.url, website.depth, base_dir)
        cleanup_empty_directories(website_output_dir, base_dir)
    else:
        # Cache hit: only run embedding phase
        workflow = UnifiedWorkflow(
            root_url=website.url,
            max_depth=website.depth,
            output_dir=str(website_output_dir),
            db_path=db_path,
            collection_name=collection_name,
            google_api_key=google_api_key,
            spider_api_key=spider_api_key,
            progress_callback=callback,
            verify_ssl=True,
            max_concurrent=50
        )
        
        # Initialize scraper paths (needed for embedding phase to find markdown files)
        from Scraper.web_scraper_optimized import WebScraperOptimized
        workflow.scraper = WebScraperOptimized(
            root_url=website.url,
            max_depth=website.depth,
            verify_ssl=True,
            spider_api_key=spider_api_key,
            save_markdown=True,
            scrape_directory=False,
            download_files=False,
            max_concurrent=50
        )
        workflow.scraper.markdown_dir = str(website_output_dir / "data-source" / "markdown_content")
        workflow.scraper.raw_html_dir = str(website_output_dir / "data-source" / "raw_html")
        
        # Fetch favicon if it doesn't exist
        await workflow._fetch_favicon()
        
        # Run only embedding phase (skip scraping)
        await workflow._embedding_phase()
    
    # Save URLs from link_results.txt to database (if not already done via cache)
    if not used_cache:
        link_results_path = website_output_dir / "data-source" / "link_results.txt"
        if link_results_path.exists():
            try:
                with open(link_results_path, 'r', encoding='utf-8') as f:
                    urls = [line.strip() for line in f if line.strip()]
                if urls:
                    added_count = db.add_urls_to_website(dataset_id, website_index, urls)
                    logger.info(f"Saved {added_count} URL(s) to database for website {website_index}")
            except Exception as e:
                logger.warning(f"Error saving URLs to database: {e}")
        else:
            # If link_results.txt doesn't exist, at least save the root URL
            db.add_urls_to_website(dataset_id, website_index, [website.url])


# Legacy wrapper for backward compatibility
async def run_scraping_and_ingestion(
    dataset_id: str, 
    dataset_name: str, 
    websites: List[WebsiteConfig], 
    user_id: Optional[str] = None
):
    """
    Legacy wrapper for process_websites.
    
    Converts the flat list of WebsiteConfig to the new format expected
    by process_websites: List[Tuple[int, WebsiteConfig]].
    """
    # Convert to new format: List of (index, config) tuples
    indexed_websites = [(idx, website) for idx, website in enumerate(websites)]
    
    await process_websites(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        websites=indexed_websites,
        user_id=user_id,
        is_new_dataset=True
    )


@app.get("/")
async def root():
    return {"message": "SiteScribe API", "version": "1.0.0"}


@app.post("/api/datasets", response_model=DatasetResponse)
async def create_dataset(
    request: CreateDatasetRequest,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(require_user_id)
):
    """Create a new dataset and start scraping/ingestion process."""
    # Check if a dataset with this name already exists for the user
    if db.dataset_exists_by_name(request.name, user_id):
        raise HTTPException(
            status_code=409,
            detail=f"A dataset with the name '{request.name}' already exists. Please choose a different name."
        )
    
    dataset_id = str(uuid.uuid4())
    # Use user_id from header (required), ignore any user_id in request body for security
    
    # Prepare websites data
    websites = [
        {
            "url": w.url,
            "depth": w.depth,
            "status": "pending",
            "progress": 0.0
        }
        for w in request.websites
    ]
    
    # Create dataset in database
    dataset = db.create_dataset(
        dataset_id=dataset_id,
        name=request.name,
        websites=websites,
        user_id=user_id,
        status="pending",
        progress=0.0
    )
    
    # Create progress manager for SSE streaming
    progress_managers[dataset_id] = ProgressManager(dataset_id, db)
    
    # Start background task
    background_tasks.add_task(run_scraping_and_ingestion, dataset_id, request.name, request.websites, user_id)
    
    return DatasetResponse(**dataset)


@app.get("/api/datasets", response_model=List[DatasetResponse])
async def list_datasets(user_id: str = Depends(require_user_id)):
    """List all datasets for the current user."""
    datasets_list = db.get_datasets(user_id=user_id)
    return [DatasetResponse(**d) for d in datasets_list]


@app.get("/api/datasets/{dataset_id}", response_model=DatasetResponse)
async def get_dataset(dataset_id: str, user_id: str = Depends(require_user_id)):
    """Get a specific dataset by ID."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    return DatasetResponse(**dataset)


@app.get("/api/datasets/{dataset_id}/progress")
async def stream_progress(
    dataset_id: str,
    user_id: Optional[str] = Query(None),
    x_user_id: Optional[str] = Header(None, alias="X-User-Id")
):
    """Stream progress updates via Server-Sent Events (SSE).
    Note: EventSource doesn't support custom headers, so user_id can be passed as query param.
    """
    # Get user_id from header (preferred) or query param (for EventSource compatibility)
    authenticated_user_id = x_user_id or user_id
    
    if not authenticated_user_id:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please provide X-User-Id header or user_id query parameter."
        )
    
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, authenticated_user_id)
    
    # Create progress manager if it doesn't exist (for resuming progress streams)
    if dataset_id not in progress_managers:
        progress_managers[dataset_id] = ProgressManager(dataset_id, db)
    
    manager = progress_managers[dataset_id]
    queue = manager.queue
    
    async def event_generator():
        try:
            last_update_time = None
            # Check if there are already queued updates (client connected after processing started)
            initial_queue_size = queue.qsize()
            catching_up = initial_queue_size > 0
            updates_sent = 0
            
            if catching_up:
                # If there are many queued updates, space them out more
                # This prevents flooding when client connects after processing has queued many updates
                logger.info(f"SSE stream starting with {initial_queue_size} queued updates - will space them out")
            
            while True:
                try:
                    # Wait for progress update with timeout
                    try:
                        update = await asyncio.wait_for(queue.get(), timeout=1.0)
                    except asyncio.TimeoutError:
                        # Send heartbeat comment (SSE standard way to keep connection alive)
                        yield ": heartbeat\n\n"
                        continue
                    
                    # None signals completion
                    if update is None:
                        timestamp = datetime.now().isoformat()
                        completion_data = json.dumps(None)
                        logger.info(
                            f"[SSE SEND] Dataset: {dataset_id} | "
                            f"Timestamp: {timestamp} | "
                            f"Type: completion | "
                            f"Data: {completion_data}"
                        )
                        yield f"data: {completion_data}\n\n"
                        break
                    
                    # Determine delay based on whether we're catching up or receiving real-time updates
                    current_time = asyncio.get_event_loop().time()
                    remaining_in_queue = queue.qsize()
                    
                    if catching_up:
                        # When catching up on queued updates, use moderate delays to simulate real-time
                        # Check if we still have queued items to catch up on
                        if remaining_in_queue > 0 or updates_sent < initial_queue_size:
                            # Still catching up - use moderate delay to space out updates
                            # 100ms delay ensures updates appear incremental but not too slow
                            min_delay = 0.1  # 100ms delay for catch-up updates (reduced from 250ms)
                        else:
                            # Caught up on initial queue, switch to real-time mode
                            catching_up = False
                            min_delay = 0.01  # 10ms for real-time updates (reduced from 50ms)
                    else:
                        # Real-time updates: use very short delay for frequent updates
                        # If queue builds up again (e.g., client lag), switch back to catch-up mode
                        if remaining_in_queue > 5:
                            catching_up = True
                            initial_queue_size = remaining_in_queue + 1  # +1 for current update
                            updates_sent = 0
                            min_delay = 0.1
                        elif remaining_in_queue > 0:
                            # Small queue - use minimal delay for fast updates
                            min_delay = 0.01  # 10ms when queue is small
                        else:
                            # No queue - send immediately (no delay needed)
                            min_delay = 0.0  # No delay when queue is empty
                    
                    # Apply delay if needed
                    if last_update_time is not None:
                        time_since_last = current_time - last_update_time
                        if time_since_last < min_delay:
                            await asyncio.sleep(min_delay - time_since_last)
                    
                    last_update_time = asyncio.get_event_loop().time()
                    updates_sent += 1
                    
                    # Send progress update - ensure it's valid JSON
                    try:
                        # Use model_dump() for Pydantic v2, fallback to dict() for v1, or use as-is if not a model
                        if hasattr(update, 'model_dump'):
                            update_dict = update.model_dump()
                        elif hasattr(update, 'dict'):
                            update_dict = update.dict()
                        else:
                            update_dict = update
                        json_data = json.dumps(update_dict)
                        
                        # Log exactly what we're sending to the frontend
                        timestamp = datetime.now().isoformat()
                        logger.info(
                            f"[SSE SEND] Dataset: {dataset_id} | "
                            f"Timestamp: {timestamp} | "
                            f"Mode: {'catch-up' if catching_up else 'real-time'} | "
                            f"Queue size: {remaining_in_queue} | "
                            f"Updates sent: {updates_sent} | "
                            f"Delay used: {min_delay*1000:.0f}ms | "
                            f"Data: {json_data}"
                        )
                        
                        yield f"data: {json_data}\n\n"
                    except Exception as json_error:
                        # If JSON serialization fails, send error event
                        error_data = json.dumps({'error': f'Failed to serialize update: {str(json_error)}'})
                        timestamp = datetime.now().isoformat()
                        logger.error(
                            f"[SSE SEND] Dataset: {dataset_id} | "
                            f"Timestamp: {timestamp} | "
                            f"Type: error (serialization) | "
                            f"Data: {error_data}"
                        )
                        yield f"event: error\ndata: {error_data}\n\n"
                        continue
                    
                except Exception as e:
                    error_data = json.dumps({'error': str(e)})
                    timestamp = datetime.now().isoformat()
                    logger.error(
                        f"[SSE SEND] Dataset: {dataset_id} | "
                        f"Timestamp: {timestamp} | "
                        f"Type: error (exception) | "
                        f"Data: {error_data}"
                    )
                    yield f"event: error\ndata: {error_data}\n\n"
                    break
        except GeneratorExit:
            # Client disconnected, clean up
            timestamp = datetime.now().isoformat()
            logger.info(
                f"[SSE SEND] Dataset: {dataset_id} | "
                f"Timestamp: {timestamp} | "
                f"Type: client_disconnected"
            )
            pass
        except Exception as e:
            # Final error handling
            timestamp = datetime.now().isoformat()
            try:
                error_data = json.dumps({'error': str(e)})
                logger.error(
                    f"[SSE SEND] Dataset: {dataset_id} | "
                    f"Timestamp: {timestamp} | "
                    f"Type: error (final) | "
                    f"Data: {error_data}"
                )
                yield f"event: error\ndata: {error_data}\n\n"
            except:
                logger.error(
                    f"[SSE SEND] Dataset: {dataset_id} | "
                    f"Timestamp: {timestamp} | "
                    f"Type: error (final, failed to serialize)"
                )
                pass
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@app.get("/api/datasets/{dataset_id}/status", response_model=DatasetResponse)
async def get_dataset_status(dataset_id: str, user_id: str = Depends(require_user_id)):
    """Get current status of a dataset."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    return DatasetResponse(**dataset)


@app.get("/api/datasets/{dataset_id}/link-results")
async def get_link_results(dataset_id: str, website_index: int = 0, user_id: str = Depends(require_user_id)):
    """Get link_results.txt file for a dataset's website."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    # Determine base directory for this dataset (use verified user_id)
    dataset_user_id = dataset.get("user_id")
    base_dir = get_scraping_dir(dataset_user_id, dataset_id)
    
    # Find link_results.txt in website_{index} directory
    website_dir = base_dir / f"website_{website_index}"
    
    if not website_dir.exists():
        raise HTTPException(status_code=404, detail=f"Website directory for index {website_index} not found")
    
    # Search for link_results.txt in subdirectories
    link_results_files = list(website_dir.rglob("link_results.txt"))
    
    if not link_results_files:
        raise HTTPException(status_code=404, detail="link_results.txt not found")
    
    # Return the first found file (or we could return all and let frontend choose)
    link_results_path = link_results_files[0]
    
    if not link_results_path.exists():
        raise HTTPException(status_code=404, detail="link_results.txt file not found")
    
    return FileResponse(
        path=str(link_results_path),
        media_type="text/plain",
        filename="link_results.txt"
    )


@app.get("/api/datasets/{dataset_id}/link-results-json")
async def get_link_results_json(dataset_id: str, website_index: int = 0, user_id: str = Depends(require_user_id)):
    """Get URLs for a website from the database.
    Returns empty array if no URLs found yet (e.g., still processing).
    """
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    # Check if website_index is valid
    if website_index >= len(dataset["websites"]):
        # Return empty array if website index is out of range
        return {"urls": []}
    
    # Get URLs from database
    try:
        urls = db.get_website_urls(dataset_id, website_index)
        return {"urls": urls}
    except Exception as e:
        logger.warning(f"Error getting URLs from database: {e}")
        return {"urls": []}


@app.get("/api/datasets/{dataset_id}/favicon")
async def get_dataset_favicon(
    dataset_id: str,
    website_index: int = Query(0, description="Index of the website in the dataset"),
    user_id: str = Depends(require_user_id)
):
    """Get the favicon for a dataset's website."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    # Check if website_index is valid
    if website_index >= len(dataset["websites"]):
        raise HTTPException(status_code=404, detail=f"Website index {website_index} not found")
    
    # Determine base directory for this dataset
    dataset_user_id = dataset.get("user_id")
    base_dir = get_scraping_dir(dataset_user_id, dataset_id)
    
    # Find favicon in website directory
    website_dir = base_dir / f"website_{website_index}"
    data_source_dir = website_dir / "data-source"
    
    # Try multiple favicon formats
    favicon_paths = [
        data_source_dir / "favicon.png",
        data_source_dir / "favicon.ico",
        data_source_dir / "favicon.jpg",
        data_source_dir / "favicon.jpeg",
    ]
    
    favicon_path = None
    for path in favicon_paths:
        if path.exists():
            favicon_path = path
            break
    
    # If not found, search for any favicon file
    if not favicon_path and data_source_dir.exists():
        favicon_files = list(data_source_dir.glob("favicon.*"))
        if favicon_files:
            favicon_path = favicon_files[0]
    
    if not favicon_path or not favicon_path.exists():
        raise HTTPException(status_code=404, detail="Favicon not found")
    
    # Determine media type based on file extension
    ext = favicon_path.suffix.lower()
    media_types = {
        '.png': 'image/png',
        '.ico': 'image/x-icon',
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.svg': 'image/svg+xml',
        '.gif': 'image/gif',
    }
    media_type = media_types.get(ext, 'image/png')
    
    return FileResponse(
        path=str(favicon_path),
        media_type=media_type,
        filename=favicon_path.name
    )


def remove_urls_from_link_results(base_dir: Path, website_index: int, urls_to_remove: List[str]) -> int:
    """
    Remove URLs from link_results.txt file.
    
    Args:
        base_dir: Base directory for the dataset
        website_index: Index of the website
        urls_to_remove: List of URLs to remove
        
    Returns:
        Number of URLs removed from the file
    """
    website_dir = base_dir / f"website_{website_index}"
    
    if not website_dir.exists():
        logger.warning(f"Website directory {website_dir} does not exist")
        return 0
    
    # Find link_results.txt in subdirectories
    link_results_files = list(website_dir.rglob("link_results.txt"))
    
    if not link_results_files:
        logger.warning(f"link_results.txt not found in {website_dir}")
        return 0
    
    link_results_path = link_results_files[0]
    
    if not link_results_path.exists():
        logger.warning(f"link_results.txt file does not exist at {link_results_path}")
        return 0
    
    try:
        # Read all URLs
        with open(link_results_path, 'r', encoding='utf-8') as f:
            urls = [line.strip() for line in f if line.strip()]
        
        # Remove URLs (case-insensitive comparison, normalize)
        original_count = len(urls)
        urls_to_remove_set = {url.strip().lower() for url in urls_to_remove}
        urls = [url for url in urls if url.strip().lower() not in urls_to_remove_set]
        removed_count = original_count - len(urls)
        
        # Write back the updated URLs
        with open(link_results_path, 'w', encoding='utf-8') as f:
            for url in urls:
                f.write(f"{url}\n")
        
        logger.info(f"Removed {removed_count} URL(s) from {link_results_path}")
        return removed_count
        
    except Exception as e:
        logger.error(f"Error updating link_results.txt: {e}")
        raise


@app.delete("/api/datasets/{dataset_id}/pages")
async def delete_page(
    dataset_id: str,
    website_index: int = Query(0),
    url: str = Query(..., description="The exact URL of the page to delete"),
    user_id: str = Depends(require_user_id)
):
    """Delete a specific page from the vector database and link_results.txt."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    try:
        # Determine base directory for this dataset
        dataset_user_id = dataset.get("user_id")
        base_dir = get_scraping_dir(dataset_user_id, dataset_id)
        
        # Determine ChromaDB path and collection name
        db_path = get_chroma_db_path()
        collection_name = f"dataset_{dataset_id}_website_{website_index}"
        
        # Initialize ChromaDB ingester
        from DatabaseIngestion.ingest_to_chromadb import ChromaDBIngester
        
        google_api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not google_api_key:
            raise HTTPException(status_code=500, detail="Google API key not configured")
        
        ingester = ChromaDBIngester(
            db_path=db_path,
            collection_name=collection_name,
            api_key=google_api_key
        )
        
        # Delete from vector database
        deleted_count = ingester.delete_by_url(url)
        
        # Remove from database
        removed_from_db = db.delete_website_urls(dataset_id, website_index, [url])
        
        # Remove from link_results.txt (for backward compatibility)
        removed_from_file = remove_urls_from_link_results(base_dir, website_index, [url])
        
        logger.info(f"Deleted {deleted_count} document(s) for page {url} in dataset {dataset_id}, removed {removed_from_db} URL(s) from database, {removed_from_file} URL(s) from link_results.txt")
        
        return {
            "message": "Page deleted successfully",
            "dataset_id": dataset_id,
            "url": url,
            "deleted_count": deleted_count,
            "removed_from_db": removed_from_db,
            "removed_from_file": removed_from_file
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting page {url} from dataset {dataset_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error deleting page: {str(e)}")


@app.delete("/api/datasets/{dataset_id}/folders")
async def delete_folder(
    dataset_id: str,
    website_index: int = Query(0),
    url_prefix: str = Query(..., description="The URL prefix for the folder (e.g., 'https://example.com/docs/')"),
    user_id: str = Depends(require_user_id)
):
    """Delete all pages in a folder (matching URL prefix) from the vector database and link_results.txt."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    try:
        # Determine base directory for this dataset
        dataset_user_id = dataset.get("user_id")
        base_dir = get_scraping_dir(dataset_user_id, dataset_id)
        
        # Determine ChromaDB path and collection name
        db_path = get_chroma_db_path()
        collection_name = f"dataset_{dataset_id}_website_{website_index}"
        
        # Initialize ChromaDB ingester
        from DatabaseIngestion.ingest_to_chromadb import ChromaDBIngester
        
        google_api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not google_api_key:
            raise HTTPException(status_code=500, detail="Google API key not configured")
        
        ingester = ChromaDBIngester(
            db_path=db_path,
            collection_name=collection_name,
            api_key=google_api_key
        )
        
        # Delete from vector database
        deleted_count = ingester.delete_by_url_prefix(url_prefix)
        
        # Get all URLs from database that match the prefix
        all_urls = db.get_website_urls(dataset_id, website_index)
        urls_to_remove = [url for url in all_urls if url.startswith(url_prefix)]
        
        # Remove from database
        removed_from_db = db.delete_website_urls(dataset_id, website_index, urls_to_remove) if urls_to_remove else 0
        
        # Remove from link_results.txt (for backward compatibility)
        removed_from_file = remove_urls_from_link_results(base_dir, website_index, urls_to_remove) if urls_to_remove else 0
        
        logger.info(f"Deleted {deleted_count} document(s) for folder {url_prefix} in dataset {dataset_id}, removed {removed_from_db} URL(s) from database, {removed_from_file} URL(s) from link_results.txt")
        
        return {
            "message": "Folder deleted successfully",
            "dataset_id": dataset_id,
            "url_prefix": url_prefix,
            "deleted_count": deleted_count,
            "removed_from_db": removed_from_db,
            "removed_from_file": removed_from_file
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting folder {url_prefix} from dataset {dataset_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error deleting folder: {str(e)}")


class AddWebsiteRequest(BaseModel):
    url: str
    depth: int = 1  # Depth for recursive crawl. Use depth=0 or depth=1 for single link


class ChatRequest(BaseModel):
    message: str
    dataset_ids: List[str]
    session_id: Optional[str] = None  # Optional session ID to save messages
    n_results: int = 5  # Number of results per collection
    dataset_only: bool = False  # If True, only use dataset (no internet fallback), with more lenient retrieval


class ChatResponse(BaseModel):
    answer: str
    sources: List[Dict[str, str]]
    retrieved_docs: int
    icon_url: Optional[str] = None
    sources_type: Optional[str] = None  # "external" for Tavily, "internal" for datasets


class ChatSessionResponse(BaseModel):
    id: str
    name: str
    datasetIds: List[str]
    messages: List[Dict]
    createdAt: str
    updatedAt: str


class CreateChatSessionRequest(BaseModel):
    name: str
    datasetIds: List[str]


class UpdateChatSessionRequest(BaseModel):
    name: Optional[str] = None
    datasetIds: Optional[List[str]] = None


@app.post("/api/datasets/{dataset_id}/websites", response_model=DatasetResponse)
async def add_website_to_dataset(
    dataset_id: str,
    request: AddWebsiteRequest,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(require_user_id)
):
    """Add a website or single link to an existing dataset.
    
    - If depth > 1: Performs recursive crawl up to the specified depth
    - If depth = 1: Crawls the URL and its immediate links (one level deep)
    - If depth = 0: Treats as single link (no recursive crawl, just the URL itself)
    """
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    # Validate URL
    try:
        # Normalize URL
        url = request.url.strip()
        if not url.startswith(('http://', 'https://')):
            url = f"https://{url}"
        # Validate by creating URL object
        from urllib.parse import urlparse
        parsed = urlparse(url)
        if not parsed.netloc:
            raise ValueError("Invalid URL: missing hostname")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid URL: {str(e)}")
    
    # Determine depth - if 0, treat as single link (depth 1 but only that page)
    # Actually, for single link, we want depth=1 but only crawl that specific URL
    # Let's use depth=0 as a flag for "single link only"
    crawl_depth = 1 if request.depth == 0 else request.depth
    
    # Get current websites
    websites = dataset["websites"]
    
    # Check if URL already exists in dataset
    for website in websites:
        if website["url"] == url:
            raise HTTPException(
                status_code=409,
                detail=f"This URL is already in the dataset"
            )
    
    # Add new website to the list
    new_website = {
        "url": url,
        "depth": crawl_depth,
        "status": "pending",
        "progress": 0.0
    }
    websites.append(new_website)
    
    # Update dataset in database
    updated_dataset = db.update_dataset(dataset_id, websites=websites)
    
    if not updated_dataset:
        raise HTTPException(status_code=500, detail="Failed to update dataset")
    
    # Get the index of the newly added website
    website_index = len(websites) - 1
    
    # Immediately add the root URL to the database so it appears in the tree
    db.add_urls_to_website(dataset_id, website_index, [url])
    
    # Create progress queue if it doesn't exist
    if dataset_id not in progress_streams:
        progress_streams[dataset_id] = asyncio.Queue()
    
    # Start processing the new website in background
    # We'll process just this one website
    website_config = WebsiteConfig(url=url, depth=crawl_depth)
    
    # If depth is 0, we need to handle it specially - just scrape that one URL
    # For now, let's use depth=1 which will crawl the URL and its immediate links
    # But we could modify the scraper to handle depth=0 as "single page only"
    # Actually, let's keep it simple: depth=0 means depth=1 but we'll let the user know
    if request.depth == 0:
        # For single link, we still use depth=1 but the scraper should only get that page
        # The UnifiedWorkflow will handle this correctly
        pass
    
    # Start background task to process just this website
    background_tasks.add_task(
        process_single_website,
        dataset_id,
        dataset["name"],
        website_config,
        website_index,
        user_id
    )
    
    logger.info(f"Added website {url} (depth={crawl_depth}) to dataset {dataset_id}")
    
    return DatasetResponse(**updated_dataset)


async def process_single_website(
    dataset_id: str,
    dataset_name: str,
    website: WebsiteConfig,
    website_index: int,
    user_id: Optional[str] = None
):
    """
    Process a single website that was added to an existing dataset.
    
    This is a convenience wrapper that delegates to process_websites
    for processing a single website.
    """
    # Ensure progress manager exists
    if dataset_id not in progress_managers:
        progress_managers[dataset_id] = ProgressManager(dataset_id, db)
    
    # Update website status to processing
    db.update_website_status(dataset_id, website_index, status="processing", progress=0.0)
    
    # Use the unified processing function with a single website
    await process_websites(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        websites=[(website_index, website)],
        user_id=user_id,
        is_new_dataset=False  # Don't update overall dataset status
    )


@app.delete("/api/datasets/{dataset_id}")
async def delete_dataset(dataset_id: str, user_id: str = Depends(require_user_id)):
    """Delete a dataset and all associated files."""
    dataset = db.get_dataset(dataset_id)
    
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Verify user ownership
    verify_dataset_ownership(dataset, user_id)
    
    try:
        # Delete dataset files from disk
        dataset_user_id = dataset.get("user_id")
        dataset_dir = get_scraping_dir(dataset_user_id, dataset_id)
        
        # Remove directory if it exists
        if dataset_dir.exists():
            try:
                shutil.rmtree(dataset_dir)
                logger.info(f"Deleted dataset directory: {dataset_dir}")
            except Exception as e:
                logger.warning(f"Error deleting dataset directory {dataset_dir}: {e}")
        
        # Clean up progress manager if exists
        if dataset_id in progress_managers:
            del progress_managers[dataset_id]
        
        # Delete from database
        deleted = db.delete_dataset(dataset_id)
        
        if not deleted:
            raise HTTPException(status_code=404, detail="Dataset not found in database")
        
        logger.info(f"Dataset {dataset_id} deleted by user {user_id}")
        
        return {"message": "Dataset deleted successfully", "dataset_id": dataset_id}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting dataset {dataset_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error deleting dataset: {str(e)}")


@app.get("/api/chat/sessions", response_model=List[ChatSessionResponse])
async def get_chat_sessions(user_id: str = Depends(require_user_id)):
    """Get all chat sessions for the current user."""
    sessions = db.get_chat_sessions(user_id)
    return [ChatSessionResponse(**s) for s in sessions]


@app.get("/api/chat/sessions/{session_id}", response_model=ChatSessionResponse)
async def get_chat_session(session_id: str, user_id: str = Depends(require_user_id)):
    """Get a specific chat session by ID."""
    session = db.get_chat_session(session_id, user_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return ChatSessionResponse(**session)


@app.post("/api/chat/sessions", response_model=ChatSessionResponse)
async def create_chat_session(
    request: CreateChatSessionRequest,
    user_id: str = Depends(require_user_id)
):
    """Create a new chat session."""
    session_id = str(uuid.uuid4())
    session = db.create_chat_session(
        session_id=session_id,
        user_id=user_id,
        name=request.name,
        dataset_ids=request.datasetIds
    )
    return ChatSessionResponse(**session)


@app.put("/api/chat/sessions/{session_id}", response_model=ChatSessionResponse)
async def update_chat_session(
    session_id: str,
    request: UpdateChatSessionRequest,
    user_id: str = Depends(require_user_id)
):
    """Update a chat session."""
    session = db.update_chat_session(
        session_id=session_id,
        user_id=user_id,
        name=request.name,
        dataset_ids=request.datasetIds
    )
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return ChatSessionResponse(**session)


@app.delete("/api/chat/sessions/{session_id}")
async def delete_chat_session(session_id: str, user_id: str = Depends(require_user_id)):
    """Delete a chat session."""
    deleted = db.delete_chat_session(session_id, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return {"message": "Chat session deleted successfully", "session_id": session_id}


async def generate_chat_title(messages: List[Dict]) -> Optional[str]:
    """
    Generate a short title for a chat session based on message history.
    Uses OpenRouter API with nvidia/nemotron-nano-12b-vl:free model.
    
    Args:
        messages: List of chat messages (user and assistant)
        
    Returns:
        Generated title or None if generation fails
    """
    openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
    if not openrouter_api_key:
        logger.warning("OPENROUTER_API_KEY not configured, skipping title generation")
        return None
    
    # Only generate title if we have at least one user message and one assistant message
    user_messages = [m for m in messages if m.get("role") == "user"]
    assistant_messages = [m for m in messages if m.get("role") == "assistant"]
    
    if len(user_messages) == 0 or len(assistant_messages) == 0:
        return None
    
    # Build conversation context (limit to first few messages to keep it short)
    conversation_text = ""
    for msg in messages[:6]:  # Limit to first 6 messages (3 exchanges)
        role = msg.get("role", "")
        content = msg.get("content", "")
        if role == "user":
            conversation_text += f"User: {content}\n"
        elif role == "assistant":
            # Truncate assistant response to first 200 chars to keep context short
            truncated = content[:200] + "..." if len(content) > 200 else content
            conversation_text += f"Assistant: {truncated}\n"
    
    # Create prompt for title generation
    prompt = f"""Based on the following conversation, generate a short, concise title (maximum 5-6 words) that summarizes the main topic or question discussed.

Conversation:
{conversation_text}

Generate only the title, nothing else. The title should be suitable for a chat history list. Keep it very short and descriptive."""

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openrouter_api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://sitescribe.app",  # Optional: for analytics
                },
                json={
                    "model": "nvidia/nemotron-nano-12b-v2-vl:free",
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt
                        }
                    ],
                    "temperature": 0.7,
                    "max_tokens": 20,  # Keep it short
                }
            )
            response.raise_for_status()
            result = response.json()
            
            # Extract title from response
            if "choices" in result and len(result["choices"]) > 0:
                title = result["choices"][0].get("message", {}).get("content", "").strip()
                # Remove quotes if present
                title = title.strip('"').strip("'").strip()
                # Keep full title - truncation will be handled on frontend
                return title if title else None
            
    except Exception as e:
        logger.warning(f"Error generating chat title: {e}", exc_info=True)
        return None
    
    return None


# Distance threshold for relevance - documents with distance > this are considered too dissimilar
# Lower distance = more similar. Typical good matches are < 0.30, mediocre matches 0.30-0.35
RELEVANCE_DISTANCE_THRESHOLD = 0.35


def filter_by_distance_threshold(
    documents: List[str],
    metadatas: List[Dict],
    distances: List[float],
    threshold: float = RELEVANCE_DISTANCE_THRESHOLD
) -> Tuple[List[str], List[Dict], List[float]]:
    """
    Pre-filter documents that exceed the distance threshold (too dissimilar).
    
    Args:
        documents: List of retrieved document chunks
        metadatas: List of metadata dictionaries for each document
        distances: List of distance scores for each document
        threshold: Maximum distance to consider a document potentially relevant
    
    Returns:
        Tuple of (filtered_documents, filtered_metadatas, filtered_distances)
    """
    if not distances or len(distances) != len(documents):
        return documents, metadatas, distances
    
    filtered_docs = []
    filtered_metas = []
    filtered_dists = []
    
    for doc, meta, dist in zip(documents, metadatas, distances):
        if dist <= threshold:
            filtered_docs.append(doc)
            filtered_metas.append(meta)
            filtered_dists.append(dist)
    
    if filtered_docs:
        logger.info(f"Distance threshold filter: kept {len(filtered_docs)}/{len(documents)} documents (threshold={threshold})")
    else:
        logger.warning(f"Distance threshold filter: ALL {len(documents)} documents exceeded threshold {threshold} (distances: {distances[:5]}...)")
    
    return filtered_docs, filtered_metas, filtered_dists


def filter_relevant_sources(
    question: str,
    documents: List[str],
    metadatas: List[Dict],
    distances: List[float],
    google_api_key: str,
    min_relevant: int = 2,
    allow_empty: bool = False
) -> Tuple[List[str], List[Dict], List[float]]:
    """
    Filter out irrelevant sources using an LLM agent.
    
    Args:
        question: The user's question
        documents: List of retrieved document chunks
        metadatas: List of metadata dictionaries for each document
        distances: List of distance scores for each document
        google_api_key: Google API key for LLM
        min_relevant: Minimum number of sources to keep (used as guidance, not forced)
        allow_empty: If True, allow returning empty results when nothing is relevant
    
    Returns:
        Tuple of (filtered_documents, filtered_metadatas, filtered_distances)
    """
    if not documents:
        return documents, metadatas, distances
    
    # If we have very few sources, let the LLM still decide relevance
    if len(documents) <= min_relevant and not allow_empty:
        return documents, metadatas, distances
    
    try:
        # Initialize LLM for filtering
        filter_llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash-lite-preview-09-2025",
            temperature=0.3,  # Lower temperature for more consistent filtering
            google_api_key=google_api_key
        )
        
        # Prepare source summaries for the filter agent
        source_summaries = []
        for i, (doc, metadata) in enumerate(zip(documents, metadatas)):
            title = metadata.get('title', metadata.get('url', 'Untitled'))
            url = metadata.get('url', metadata.get('source_url', 'No URL'))
            # Truncate document to first 200 chars for efficiency
            doc_preview = doc[:200] + "..." if len(doc) > 200 else doc
            source_summaries.append(
                f"Source {i+1}:\n"
                f"Title: {title}\n"
                f"URL: {url}\n"
                f"Content preview: {doc_preview}\n"
            )
        
        sources_text = "\n\n".join(source_summaries)
        
        # Create filtering prompt - updated to allow empty results
        filter_prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a strict source relevance filter. Your task is to identify which sources are ACTUALLY relevant to answering a given question.

Analyze each source and determine if it contains information that could help answer the question. Consider:
- Direct relevance: Does the source directly address the question or topic?
- Partial relevance: Does the source contain related information that could be useful?
- Irrelevance: Is the source completely unrelated to the question?

Return a JSON object with a "relevant_indices" array containing the 1-based indices of relevant sources.

CRITICAL RULES:
- ONLY include sources that are genuinely relevant to the question
- If NO sources are relevant to the question, return an EMPTY array: {{"relevant_indices": []}}
- Do NOT include irrelevant sources just to meet a minimum count
- Be honest - if the sources don't contain the requested information, return empty
- Return only valid JSON, no additional text"""),
            ("human", """Question: {question}

Sources to evaluate:
{sources}

Return a JSON object with this exact format:
{{"relevant_indices": [1, 2, 3]}}

Where the numbers are the 1-based indices of ONLY the relevant sources. Return {{"relevant_indices": []}} if none are relevant.""")
        ])
        
        # Create the chain with JSON output parser
        json_parser = JsonOutputParser()
        filter_chain = filter_prompt | filter_llm | json_parser
        
        # Get filtering decision
        result = filter_chain.invoke({
            "question": question,
            "sources": sources_text
        })
        
        # Extract relevant indices (convert from 1-based to 0-based)
        relevant_indices_1based = result.get("relevant_indices", [])
        
        if not relevant_indices_1based:
            if allow_empty:
                # Allow returning empty results when nothing is relevant
                logger.info("Filter agent found NO relevant sources - returning empty (allow_empty=True)")
                return [], [], []
            else:
                # Fallback: keep top sources by distance but warn
                logger.warning("Filter agent returned no relevant sources, keeping top sources by distance (allow_empty=False)")
                num_to_keep = min(min_relevant, len(documents))
                if distances and len(distances) == len(documents):
                    sorted_indices = sorted(range(len(documents)), key=lambda i: distances[i])
                    relevant_indices_0based = sorted_indices[:num_to_keep]
                else:
                    relevant_indices_0based = list(range(num_to_keep))
        else:
            # Convert 1-based to 0-based indices and filter out invalid ones
            relevant_indices_0based = [
                idx - 1 for idx in relevant_indices_1based 
                if 1 <= idx <= len(documents)
            ]
        
        # Filter documents, metadatas, and distances
        if relevant_indices_0based:
            filtered_documents = [documents[i] for i in relevant_indices_0based]
            filtered_metadatas = [metadatas[i] for i in relevant_indices_0based]
            filtered_distances = [distances[i] for i in relevant_indices_0based] if distances else []
        else:
            filtered_documents, filtered_metadatas, filtered_distances = [], [], []
        
        logger.info(f"Filtered {len(documents)} sources down to {len(filtered_documents)} relevant sources")
        
        return filtered_documents, filtered_metadatas, filtered_distances
        
    except Exception as e:
        logger.warning(f"Error filtering sources, keeping all sources: {e}", exc_info=True)
        # On error, return all sources
        return documents, metadatas, distances


def get_favicon_url_from_source_url(url: str) -> str:
    """
    Get favicon URL from a source URL.
    For external URLs, tries to construct the favicon URL directly.
    
    Args:
        url: The source URL
        
    Returns:
        Favicon URL string
    """
    if not url:
        return ""
    
    try:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        if parsed.scheme and parsed.netloc:
            # Try direct favicon.ico URL
            base_url = f"{parsed.scheme}://{parsed.netloc}"
            return f"{base_url}/favicon.ico"
    except Exception:
        pass
    
    return ""


def preprocess_query(query: str) -> str:
    """
    Preprocess and normalize the query for better retrieval.
    
    - Removes trailing punctuation and special characters
    - Normalizes whitespace
    - Handles common typos
    """
    
    # Remove trailing special characters (like ">" in "wencen wu>")
    query = query.rstrip('>!?.,;:')
    
    # Normalize whitespace
    query = ' '.join(query.split())
    
    # Remove multiple spaces
    query = re.sub(r'\s+', ' ', query)
    
    return query.strip()


def expand_query(query: str, google_api_key: str) -> List[str]:
    """
    Generate alternative query formulations to improve retrieval.
    
    Returns a list of query variations including the original.
    """
    try:
        # Use LLM to generate query variations
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash-lite-preview-09-2025",
            google_api_key=google_api_key,
            temperature=0.3
        )
        
        prompt = ChatPromptTemplate.from_messages([
            ("system", "You are a query expansion assistant. Generate alternative search query formulations that would help find the same information. Return only the queries, one per line, without numbering or bullets."),
            ("human", "Generate 2-3 alternative search queries for: {query}\n\nReturn only the queries, one per line.")
        ])
        
        chain = prompt | llm | StrOutputParser()
        expanded = chain.invoke({"query": query})
        
        # Parse the expanded queries
        queries = [query]  # Start with original
        for line in expanded.strip().split('\n'):
            line = line.strip()
            # Remove numbering/bullets if present
            line = re.sub(r'^[\d\.\-\*\)]\s*', '', line)
            if line and line.lower() != query.lower():
                queries.append(line)
        
        # Limit to 3 total queries (original + 2 expansions)
        return queries[:3]
    except Exception as e:
        logger.warning(f"Query expansion failed: {e}, using original query only")
        return [query]


def boost_documents_by_metadata(
    documents: List[str],
    metadatas: List[Dict],
    distances: List[float],
    query: str
) -> Tuple[List[str], List[Dict], List[float]]:
    """
    Boost documents that have exact name/title matches in metadata.
    
    This helps surface specific person/profile pages when searching for names.
    """
    
    # Extract potential names from query (simple heuristic: capitalized words)
    query_words = set(re.findall(r'\b[A-Z][a-z]+\b', query))
    query_lower = query.lower()
    
    # Create a list of (doc, metadata, distance, boost_score)
    scored_items = []
    
    for doc, metadata, distance in zip(documents, metadatas, distances):
        boost = 0.0
        
        # Check title for name matches
        title = metadata.get('title', '').lower()
        if title:
            # Check if query words appear in title
            for word in query_words:
                if word.lower() in title:
                    boost += 0.15  # Boost for name in title
            
            # Check if query is a substring of title (for "wencen wu" in "Wencen Wu | Computer Engineering")
            if query_lower in title:
                boost += 0.25  # Strong boost for exact substring match
        
        # Check source_url for name matches (e.g., "wencen-wu" in URL)
        source_url = metadata.get('source_url', '').lower()
        if source_url:
            # Extract name-like patterns from URL
            url_parts = re.findall(r'[a-z]+', source_url)
            query_parts = re.findall(r'[a-z]+', query_lower)
            if query_parts and any(part in url_parts for part in query_parts):
                boost += 0.1
        
        # Check document content for exact name matches at the start
        doc_start = doc[:200].lower()  # First 200 chars
        if query_lower in doc_start:
            boost += 0.1
        
        # Apply boost (reduce distance)
        boosted_distance = max(0.0, distance - boost)
        scored_items.append((doc, metadata, boosted_distance))
    
    # Sort by boosted distance
    scored_items.sort(key=lambda x: x[2])
    
    # Unpack
    boosted_docs = [item[0] for item in scored_items]
    boosted_metadatas = [item[1] for item in scored_items]
    boosted_distances = [item[2] for item in scored_items]
    
    return boosted_docs, boosted_metadatas, boosted_distances


def check_if_insufficient_context(answer: str) -> bool:
    """
    Check if the LLM answer indicates that the context was insufficient.
    
    Args:
        answer: The LLM-generated answer
        
    Returns:
        True if the answer indicates insufficient context, False otherwise
    """
    if not answer:
        return True
    
    answer_lower = answer.lower()
    
    # Common phrases that indicate insufficient context
    insufficient_phrases = [
        "i don't have",
        "i do not have",
        "i cannot find",
        "i can't find",
        "i don't know",
        "i do not know",
        "not enough information",
        "insufficient information",
        "no information",
        "doesn't contain",
        "does not contain",
        "unable to answer",
        "cannot answer",
        "can't answer",
        "say so clearly",  # From the prompt instruction
        "context doesn't contain",
        "context does not contain",
        "couldn't find any relevant",
        "could not find any relevant"
    ]
    
    # Check if any phrase appears in the answer
    for phrase in insufficient_phrases:
        if phrase in answer_lower:
            return True
    
    return False


def search_with_tavily(query: str) -> Tuple[List[Dict], str]:
    """
    Search for information using Tavily API.
    
    Args:
        query: The search query
        
    Returns:
        Tuple of (list of source dictionaries, formatted context string)
    """
    if not TAVILY_AVAILABLE:
        logger.warning("Tavily not available, skipping web search")
        return [], ""
    
    try:
        tavily_api_key = os.getenv("TAVILY_API_KEY", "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")
        client = TavilyClient(tavily_api_key)
        
        logger.info(f"Searching Tavily for: {query}")
        response = client.search(
            query=query,
            search_depth="advanced",
            max_results=3,
            include_raw_content="markdown"
        )
        
        if not isinstance(response, dict):
            logger.warning(f"Unexpected Tavily response format: {type(response)}")
            return [], ""
        
        results = response.get('results', [])
        if not results:
            logger.info("No results from Tavily")
            return [], ""
        
        # Format results as sources and context
        tavily_sources = []
        context_parts = []
        
        for result in results:
            title = result.get('title', 'Untitled')
            url = result.get('url', '')
            # Use raw_content if available (markdown format), otherwise fall back to content
            content = result.get('raw_content') or result.get('content', '')
            
            tavily_sources.append({
                'title': title,
                'url': url,
                'date': 'Unknown',  # Tavily doesn't always provide dates
                'favicon_url': ''  # Will be set later
            })
            
            # Add to context without source number (will be numbered when combined)
            context_parts.append(f"[Source: {title} ({url})]\n{content}")
        
        context = "\n\n---\n\n".join(context_parts)
        logger.info(f"Retrieved {len(tavily_sources)} results from Tavily")
        
        return tavily_sources, context
        
    except Exception as e:
        logger.error(f"Error searching with Tavily: {e}", exc_info=True)
        return [], ""


def format_conversation_history(messages: List[Dict], max_messages: int = 6, max_chars_per_response: int = 500) -> str:
    """
    Format conversation history for inclusion in the LLM prompt.
    
    IMPORTANT: This only includes questions and brief answer summaries.
    It explicitly EXCLUDES retrieved context/sources to prevent the LLM from
    treating historical responses as citable sources.
    
    Args:
        messages: List of message dictionaries with 'role' and 'content' keys
        max_messages: Maximum number of recent messages to include (default: 6 = 3 exchanges)
        max_chars_per_response: Maximum characters for assistant responses (default: 500)
        
    Returns:
        Formatted string of conversation history (questions and brief answers only)
    """
    if not messages:
        return ""
    
    # Take the most recent messages
    recent_messages = messages[-max_messages:] if len(messages) > max_messages else messages
    
    history_parts = []
    for msg in recent_messages:
        role = msg.get('role', 'unknown')
        content = msg.get('content', '')
        
        if role == 'user':
            # Keep user questions as-is (they're usually short)
            # But still truncate if extremely long
            if len(content) > 300:
                content = content[:300] + "..."
            history_parts.append(f"User: {content}")
            
        elif role == 'assistant':
            # For assistant responses, aggressively strip to just the answer
            # Remove sources section
            for separator in ['---\n\n## Sources', '## Sources', '\n\n---\n\n', '**Sources:**']:
                if separator in content:
                    content = content.split(separator)[0].strip()
            
            # Remove citation brackets to prevent confusion (e.g., [1], [2, 3])
            content = re.sub(r'\[\d+(?:,\s*\d+)*\]', '', content)
            
            # Remove any remaining markdown headers that might look like source references
            content = re.sub(r'^#+\s+.*$', '', content, flags=re.MULTILINE)
            
            # Clean up extra whitespace
            content = re.sub(r'\n{3,}', '\n\n', content).strip()
            
            # Truncate to keep history concise
            if len(content) > max_chars_per_response:
                # Try to truncate at a sentence boundary
                truncated = content[:max_chars_per_response]
                last_period = truncated.rfind('.')
                last_newline = truncated.rfind('\n')
                break_point = max(last_period, last_newline)
                if break_point > max_chars_per_response // 2:
                    content = truncated[:break_point + 1] + "..."
                else:
                    content = truncated + "..."
            
            history_parts.append(f"Assistant: {content}")
    
    return "\n\n".join(history_parts)


@app.post("/api/chat", response_model=ChatResponse)
async def chat_with_datasets(
    request: ChatRequest,
    user_id: str = Depends(require_user_id)
):
    """Chat with RAG using one or more datasets."""
    if not request.dataset_ids:
        raise HTTPException(status_code=400, detail="At least one dataset ID is required")
    
    if not request.message or not request.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    
    try:
        # Get API key
        google_api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not google_api_key:
            raise HTTPException(status_code=500, detail="Google API key not configured")
        
        # Preprocess query (remove typos, normalize)
        processed_query = preprocess_query(request.message)
        logger.info(f"Original query: '{request.message}' -> Processed: '{processed_query}'")
        
        # Fetch conversation history if session_id is provided
        conversation_history = ""
        if request.session_id:
            try:
                session = db.get_chat_session(request.session_id, user_id)
                if session and session.get('messages'):
                    # Format conversation history (exclude the current message which hasn't been saved yet)
                    conversation_history = format_conversation_history(session['messages'])
                    if conversation_history:
                        logger.info(f"Loaded {len(session['messages'])} messages from conversation history")
            except Exception as e:
                logger.warning(f"Failed to load conversation history: {e}")
                # Continue without history - not a critical error
        
        # Expand query for better retrieval (optional - can be disabled for faster responses)
        use_query_expansion = os.getenv("ENABLE_QUERY_EXPANSION", "true").lower() == "true"
        if use_query_expansion:
            expanded_queries = expand_query(processed_query, google_api_key)
            logger.info(f"Query expansion generated {len(expanded_queries)} queries: {expanded_queries}")
        else:
            expanded_queries = [processed_query]
        
        # Get ChromaDB path
        db_path = get_chroma_db_path()
        
        # Initialize ChromaDB client
        client = chromadb.PersistentClient(
            path=db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Initialize embedding function
        embedding_function = embedding_functions.GoogleGenerativeAiEmbeddingFunction(
            api_key=google_api_key,
        )
        
        # Collect all documents from all datasets
        all_documents = []
        all_metadatas = []
        all_distances = []
        # Track which dataset each source belongs to for favicon lookup
        dataset_info_map = {}  # Maps dataset_id to dataset info
        
        # Increase n_results per query to get more candidates (we'll filter/rank later)
        # When dataset_only mode is enabled, retrieve significantly more documents for better coverage
        if request.dataset_only:
            n_results_per_query = max(request.n_results * 3, 20)  # More lenient: 3x results, at least 20
            logger.info(f"Dataset-only mode: increasing results per query to {n_results_per_query}")
        else:
            n_results_per_query = max(request.n_results, 10)  # At least 10 results per query
        
        for dataset_id in request.dataset_ids:
            # Verify dataset ownership
            dataset = db.get_dataset(dataset_id)
            if not dataset:
                logger.warning(f"Dataset {dataset_id} not found, skipping")
                continue
            
            verify_dataset_ownership(dataset, user_id)
            
            # Store dataset info for favicon lookup
            dataset_info_map[dataset_id] = {
                'dataset': dataset,
                'websites': dataset.get("websites", [])
            }
            
            # Query each website collection in the dataset
            for website_idx in range(len(dataset["websites"])):
                collection_name = f"dataset_{dataset_id}_website_{website_idx}"
                
                try:
                    collection = client.get_collection(
                        name=collection_name,
                        embedding_function=embedding_function
                    )
                    
                    # Query with all expanded queries and combine results
                    for query_variant in expanded_queries:
                        results = collection.query(
                            query_texts=[query_variant],
                            n_results=n_results_per_query,
                            include=['documents', 'metadatas', 'distances']
                        )
                        
                        # Add results to combined list
                        docs = results.get('documents', [[]])[0]
                        metadatas = results.get('metadatas', [[]])[0]
                        distances = results.get('distances', [[]])[0]
                        
                        # Add dataset_id and website_idx to each metadata for favicon lookup
                        for metadata in metadatas:
                            metadata['_dataset_id'] = dataset_id
                            metadata['_website_idx'] = website_idx
                        
                        all_documents.extend(docs)
                        all_metadatas.extend(metadatas)
                        all_distances.extend(distances if distances else [])
                    
                except Exception as e:
                    logger.warning(f"Error querying collection {collection_name}: {e}")
                    continue
        
        if not all_documents:
            return ChatResponse(
                answer="I couldn't find any relevant information in the selected datasets to answer your question.",
                sources=[],
                retrieved_docs=0,
                icon_url=None
            )
        
        # Remove duplicate documents (by content hash)
        seen_hashes = set()
        unique_docs = []
        unique_metadatas = []
        unique_distances = []
        
        for doc, metadata, distance in zip(all_documents, all_metadatas, all_distances):
            doc_hash = hash(doc)
            if doc_hash not in seen_hashes:
                seen_hashes.add(doc_hash)
                unique_docs.append(doc)
                unique_metadatas.append(metadata)
                unique_distances.append(distance)
        
        all_documents = unique_docs
        all_metadatas = unique_metadatas
        all_distances = unique_distances
        
        # Apply metadata-based boosting for name/title matches
        if all_documents and all_metadatas and all_distances:
            all_documents, all_metadatas, all_distances = boost_documents_by_metadata(
                all_documents, all_metadatas, all_distances, processed_query
            )
        
        # Sort by distance (lower is better) and take top results
        if all_distances and len(all_distances) == len(all_documents):
            # Combine documents with distances for sorting
            combined = list(zip(all_documents, all_metadatas, all_distances))
            combined.sort(key=lambda x: x[2])  # Sort by distance
            # Take top n_results * number of datasets (but at least 5)
            # When dataset_only mode, keep more documents for better coverage
            if request.dataset_only:
                top_n = max(request.n_results * len(request.dataset_ids) * 2, 10)  # 2x more documents
                logger.info(f"Dataset-only mode: keeping top {top_n} documents")
            else:
                top_n = max(request.n_results * len(request.dataset_ids), 5)
            combined = combined[:top_n]
            if combined:
                all_documents, all_metadatas, all_distances = zip(*combined)
                all_documents = list(all_documents)
                all_metadatas = list(all_metadatas)
                all_distances = list(all_distances)
        
        # Capture retrieved documents before filtering (for logging)
        retrieved_documents_for_log = []
        for i, (doc, metadata) in enumerate(zip(all_documents, all_metadatas)):
            retrieved_documents_for_log.append({
                "index": i,
                "document": doc,
                "metadata": metadata,
                "distance": all_distances[i] if all_distances and i < len(all_distances) else None
            })
        
        # Step 1: Apply distance threshold filter to remove clearly irrelevant documents
        # This is a fast pre-filter before the more expensive LLM-based filtering
        all_documents, all_metadatas, all_distances = filter_by_distance_threshold(
            all_documents, all_metadatas, all_distances,
            threshold=RELEVANCE_DISTANCE_THRESHOLD
        )
        
        # Step 2: Filter out irrelevant sources using an LLM agent
        # When dataset_only mode, be more lenient
        if request.dataset_only:
            min_sources_to_keep = min(3, len(all_documents))
            allow_empty_results = False  # In dataset-only mode, try to return something
            logger.info(f"Dataset-only mode: keeping at least {min_sources_to_keep} sources")
        else:
            min_sources_to_keep = 2
            allow_empty_results = True  # Allow returning nothing if no sources are relevant
        
        all_documents, all_metadatas, all_distances = filter_relevant_sources(
            question=request.message,
            documents=all_documents,
            metadatas=all_metadatas,
            distances=all_distances if all_distances else [],
            google_api_key=google_api_key,
            min_relevant=min_sources_to_keep,
            allow_empty=allow_empty_results
        )
        
        # Check if we have no relevant sources after filtering
        no_relevant_sources = len(all_documents) == 0
        
        # Capture filtered documents (for logging)
        filtered_documents_for_log = []
        for i, (doc, metadata) in enumerate(zip(all_documents, all_metadatas)):
            filtered_documents_for_log.append({
                "index": i,
                "document": doc,
                "metadata": metadata,
                "distance": all_distances[i] if all_distances and i < len(all_distances) else None
            })
        
        # Combine retrieved documents as context with numbered sources
        context_parts = []
        for i, doc in enumerate(all_documents):
            metadata = all_metadatas[i] if i < len(all_metadatas) else {}
            title = metadata.get('title', metadata.get('url', 'Untitled'))
            source_url = metadata.get('url', metadata.get('source_url', 'No URL'))
            source_num = i + 1
            
            context_parts.append(f"[Source {source_num}: {title} ({source_url})]\n{doc}")
        
        if context_parts:
            context = "\n\n---\n\n".join(context_parts)
        else:
            # No relevant sources found - set empty context
            context = "[NO RELEVANT SOURCES FOUND IN KNOWLEDGE BASE]"
            logger.info("No relevant sources found after filtering - context will be empty")
        
        # Initialize LLM for generating responses
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash-lite-preview-09-2025",
            temperature=0.7,
            google_api_key=google_api_key
        )
        
        # Initialize prompt template with inline citation instructions
        # Include conversation history section if available
        system_prompt = """You are a helpful assistant that answers questions based on the provided context from a knowledge base.
            
Use ONLY the information provided in the "Context from knowledge base" section to answer questions. If the context doesn't contain enough information to answer the question, you MUST say clearly: "I don't have information about this topic in the knowledge base."

CRITICAL RULES FOR CITATIONS:
- You can ONLY cite numbered sources from the "Context from knowledge base" section (e.g., [Source 1], [Source 2])
- NEVER cite or reference information from the conversation history - that is only for understanding follow-up questions
- When referencing information, use inline citations with format [N] where N is the source number
- If information comes from multiple sources, use [N, M] format (e.g., [1, 2])
- If NO relevant sources are provided, do NOT make up information or citations

CONVERSATION HISTORY (if provided):
- Use conversation history ONLY to understand what "it", "that", "this" refers to in follow-up questions
- Do NOT use conversation history as a citable source of information
- Do NOT answer based on information that was in previous responses but not in current sources

Be as detailed as possible, use markdown formatting to make the answer more readable."""
        
        # Build human message with optional conversation history
        if conversation_history:
            human_template = """Previous conversation:
{history}

---

Context from knowledge base:
{context}

Current question: {question}

Answer:"""
        else:
            human_template = """Context from knowledge base:
{context}

Question: {question}

Answer:"""
        
        prompt_template = ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            ("human", human_template)
        ])
        
        # Create the chain
        chain = prompt_template | llm | StrOutputParser()
        
        # Build the full prompt structure for logging
        if conversation_history:
            human_message_for_log = f"""Previous conversation:
{conversation_history}

---

Context from knowledge base:
{context}

Current question: {request.message}

Answer:"""
        else:
            human_message_for_log = f"""Context from knowledge base:
{context}

Question: {request.message}

Answer:"""
        
        llm_prompt_for_log = {
            "system": system_prompt,
            "human": human_message_for_log,
            "conversation_history_included": bool(conversation_history)
        }
        
        # Generate answer using LLM (include history if available)
        invoke_params = {
            "context": context,
            "question": request.message
        }
        if conversation_history:
            invoke_params["history"] = conversation_history
            
        answer = chain.invoke(invoke_params)
        
        # Capture the raw LLM response before sources are appended (for logging)
        raw_llm_response = answer
        
        # Check if the answer indicates insufficient context
        tavily_sources = []
        tavily_used = False
        # Skip Tavily fallback when dataset_only mode is enabled
        if request.dataset_only:
            logger.info("Dataset-only mode: skipping Tavily fallback, using only dataset sources")
        elif check_if_insufficient_context(answer):
            logger.info("Answer indicates insufficient context, searching with Tavily...")
            tavily_sources, tavily_context = search_with_tavily(request.message)
            
            if tavily_context:
                tavily_used = True
                # Number Tavily sources starting from 1 (we're replacing vector DB sources)
                tavily_context_parts = tavily_context.split("\n\n---\n\n")
                numbered_tavily_parts = []
                for i, part in enumerate(tavily_context_parts):
                    # Extract source info and renumber starting from 1
                    if part.startswith("[Source: "):
                        source_num = i + 1
                        part = part.replace("[Source: ", f"[Source {source_num}: ", 1)
                    numbered_tavily_parts.append(part)
                numbered_tavily_context = "\n\n---\n\n".join(numbered_tavily_parts)
                
                # Use ONLY Tavily context (replace vector DB context)
                context = numbered_tavily_context
                
                # Update prompt to indicate we have web search results only
                tavily_system_prompt = """You are a helpful assistant that answers questions based on the provided context from web search results.
                    
Use the information provided in the context to answer questions. The context comes from web search results.

IMPORTANT: When referencing information from sources in your answer, you MUST use inline citations with the format [N] where N is the source number (e.g., [1], [2], [3]). 
- If you reference information from a single source, use [N] after that information.
- If you reference information that comes from multiple sources, use [N, M] (comma-separated within the same brackets) to indicate all relevant sources. For example: [1, 2] or [1, 2, 3].
- Always use square brackets with numbers as the delimiter for citations. Use commas to separate multiple source numbers within the same brackets.
- Place citations immediately after the information you're referencing.
- Ensure that the citations are always correct and match the referenced sources

Be as detailed as possible, use markdown formatting to make the answer more readable.

If there is conversation history provided, use it to understand the context of follow-up questions."""
                
                # Build human message with optional conversation history for Tavily
                if conversation_history:
                    tavily_human_template = """Previous conversation:
{history}

---

Context from web search:
{context}

Current question: {question}

Answer:"""
                else:
                    tavily_human_template = """Context from web search:
{context}

Question: {question}

Answer:"""
                
                enhanced_prompt_template = ChatPromptTemplate.from_messages([
                    ("system", tavily_system_prompt),
                    ("human", tavily_human_template)
                ])
                
                # Regenerate answer with ONLY Tavily context (include history if available)
                enhanced_chain = enhanced_prompt_template | llm | StrOutputParser()
                tavily_invoke_params = {
                    "context": context,
                    "question": request.message
                }
                if conversation_history:
                    tavily_invoke_params["history"] = conversation_history
                    
                answer = enhanced_chain.invoke(tavily_invoke_params)
                
                # Update raw response and prompt for logging
                raw_llm_response = answer
                if conversation_history:
                    tavily_human_for_log = f"Previous conversation:\n{conversation_history}\n\n---\n\nContext from web search:\n{context}\n\nCurrent question: {request.message}\n\nAnswer:"
                else:
                    tavily_human_for_log = f"Context from web search:\n{context}\n\nQuestion: {request.message}\n\nAnswer:"
                    
                llm_prompt_for_log = {
                    "system": tavily_system_prompt,
                    "human": tavily_human_for_log,
                    "conversation_history_included": bool(conversation_history)
                }
                logger.info("Regenerated answer with ONLY Tavily search results (vector DB context removed)")
        
        # Extract sources based on whether Tavily was used
        sources = []
        if tavily_used:
            # Only include Tavily sources when Tavily was used
            for tavily_source in tavily_sources:
                # Add favicon URL for Tavily sources
                tavily_source['favicon_url'] = get_favicon_url_from_source_url(tavily_source.get('url', ''))
                sources.append(tavily_source)
        else:
            # Include vector DB sources when Tavily was not used
            for metadata in all_metadatas:
                if metadata:
                    # Standardize source format - always use the same structure
                    url = metadata.get('url') or metadata.get('source_url') or ''
                    title = metadata.get('title') or 'Untitled'
                    date = metadata.get('date') or 'Unknown'
                    
                    # Get favicon URL - check if source belongs to a dataset
                    favicon_url = ""
                    dataset_id = metadata.get('_dataset_id')
                    website_idx = metadata.get('_website_idx', 0)
                    
                    if dataset_id and dataset_id in dataset_info_map:
                        # Use dataset favicon endpoint
                        favicon_url = f"/api/datasets/{dataset_id}/favicon?website_index={website_idx}"
                    else:
                        # Use direct favicon URL from source URL
                        favicon_url = get_favicon_url_from_source_url(url)
                    
                    # Always include the source, even if URL is empty (to show all accessed sources)
                    sources.append({
                        'title': title,
                        'url': url,
                        'date': date,
                        'favicon_url': favicon_url
                    })
        
        # Append sources section to the answer at the end
        if sources:
            sources_section = "\n\n---\n\n## Sources\n\n"
            for idx, source in enumerate(sources, 1):
                source_line = f"{idx}. **{source['title']}**"
                if source['url']:
                    source_line += f" - {source['url']}"
                if source['date'] and source['date'] != 'Unknown':
                    source_line += f" ({source['date']})"
                sources_section += source_line + "\n"
            answer = answer + sources_section
        
        # Save query log to file
        try:
            save_query_log(
                user_id=user_id,
                question=request.message,
                dataset_ids=request.dataset_ids,
                retrieved_documents=retrieved_documents_for_log,
                filtered_documents=filtered_documents_for_log,
                llm_prompt=llm_prompt_for_log,
                llm_response=raw_llm_response,
                session_id=request.session_id,
                tavily_used=tavily_used,
                tavily_sources=tavily_sources if tavily_used else None
            )
        except Exception as e:
            logger.error(f"Failed to save query log: {e}", exc_info=True)
            # Don't fail the request if logging fails
        
        # Find favicon URL for the first dataset (primary dataset)
        icon_url = None
        if request.dataset_ids:
            try:
                first_dataset_id = request.dataset_ids[0]
                first_dataset = db.get_dataset(first_dataset_id)
                if first_dataset and len(first_dataset.get("websites", [])) > 0:
                    # Check if favicon exists
                    dataset_user_id = first_dataset.get("user_id")
                    base_dir = get_scraping_dir(dataset_user_id, first_dataset_id)
                    website_dir = base_dir / "website_0"
                    data_source_dir = website_dir / "data-source"
                    
                    # Try multiple favicon formats and locations
                    favicon_paths = [
                        data_source_dir / "favicon.png",  # Preferred: PNG format
                        data_source_dir / "favicon.ico",  # Fallback: ICO format
                        data_source_dir / "favicon.jpg",   # Fallback: JPG format
                        data_source_dir / "favicon.jpeg",  # Fallback: JPEG format
                    ]
                    
                    # Also check for any favicon.* files
                    favicon_found = None
                    if data_source_dir.exists():
                        # First try the preferred paths
                        for favicon_path in favicon_paths:
                            if favicon_path.exists():
                                favicon_found = favicon_path
                                break
                        
                        # If not found, search for any favicon file
                        if not favicon_found:
                            favicon_files = list(data_source_dir.glob("favicon.*"))
                            if favicon_files:
                                favicon_found = favicon_files[0]
                    
                    if favicon_found:
                        # Construct API URL - we'll use a relative path that the frontend can use
                        icon_url = f"/api/datasets/{first_dataset_id}/favicon?website_index=0"
                        logger.info(f"Found favicon at {favicon_found}, setting icon_url: {icon_url}")
                    else:
                        logger.warning(f"Favicon not found in {data_source_dir} for dataset {first_dataset_id}")
            except Exception as e:
                logger.warning(f"Error finding favicon: {e}", exc_info=True)
                # Don't fail if favicon lookup fails
        
        # Save messages to database if session_id is provided
        if request.session_id:
            try:
                # Verify session belongs to user
                session = db.get_chat_session(request.session_id, user_id)
                if session:
                    # Save user message
                    user_message_id = str(uuid.uuid4())
                    db.add_chat_message(
                        message_id=user_message_id,
                        session_id=request.session_id,
                        role='user',
                        content=request.message
                    )
                    
                    # Save assistant message
                    assistant_message_id = str(uuid.uuid4())
                    db.add_chat_message(
                        message_id=assistant_message_id,
                        session_id=request.session_id,
                        role='assistant',
                        content=answer,
                        icon_url=icon_url,
                        sources_type="external" if tavily_used else "internal"
                    )
                    
                    # Update session's dataset IDs if they changed
                    if set(session.get('datasetIds', [])) != set(request.dataset_ids):
                        db.update_chat_session(
                            session_id=request.session_id,
                            user_id=user_id,
                            dataset_ids=request.dataset_ids
                        )
                    
                    # Generate title if session name is still "New Chat" (run in background)
                    if session.get('name') == 'New Chat':
                        # Run title generation in background to avoid blocking the response
                        async def generate_and_update_title():
                            try:
                                # Get updated session with all messages
                                updated_session = db.get_chat_session(request.session_id, user_id)
                                if updated_session:
                                    messages = updated_session.get('messages', [])
                                    generated_title = await generate_chat_title(messages)
                                    if generated_title:
                                        try:
                                            db.update_chat_session(
                                                session_id=request.session_id,
                                                user_id=user_id,
                                                name=generated_title
                                            )
                                            logger.info(f"Generated chat title: {generated_title} for session {request.session_id}")
                                        except Exception as e:
                                            logger.warning(f"Error updating chat session title: {e}")
                            except Exception as e:
                                logger.warning(f"Error in background title generation: {e}")
                        
                        # Start background task without awaiting
                        asyncio.create_task(generate_and_update_title())
            except Exception as e:
                logger.warning(f"Error saving messages to database: {e}")
                # Don't fail the request if saving fails
        
        return ChatResponse(
            answer=answer,
            sources=sources,
            retrieved_docs=len(all_documents),
            icon_url=icon_url,
            sources_type="external" if tavily_used else "internal"
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error processing chat request: {str(e)}")


@app.on_event("startup")
async def startup_event():
    """Resume processing datasets that were interrupted on server restart."""
    logger = logging.getLogger(__name__)
    logger.info("Starting up API server...")
    
    # Get all processing/pending datasets
    processing_datasets = db.get_processing_datasets()
    
    if processing_datasets:
        logger.info(f"Found {len(processing_datasets)} dataset(s) that were processing. Resuming...")
        
        for dataset in processing_datasets:
            dataset_id = dataset["id"]
            # Mark as pending so they can be retried
            db.update_dataset(dataset_id, status="pending")
            
            # Create progress queue for resuming
            if dataset_id not in progress_streams:
                progress_streams[dataset_id] = asyncio.Queue()
            
            # Convert websites back to WebsiteConfig objects
            websites = [
                WebsiteConfig(url=w["url"], depth=w["depth"])
                for w in dataset["websites"]
            ]
            
            # Resume processing in background
            asyncio.create_task(
                run_scraping_and_ingestion(
                    dataset_id,
                    dataset["name"],
                    websites,
                    dataset.get("user_id")
                )
            )
    else:
        logger.info("No datasets to resume.")


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host=host, port=port)

