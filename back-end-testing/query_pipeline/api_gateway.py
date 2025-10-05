"""
API Gateway for the Query Pipeline
Orchestrates microservices and provides unified API
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List, Optional, Any
import httpx
import asyncio
import logging
import os
from datetime import datetime
import json

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Query Pipeline API Gateway",
    description="Unified API for advanced RAG query processing",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Service URLs from environment
SERVICES = {
    "classifier": os.getenv("CLASSIFIER_URL", "http://localhost:8001"),
    "retriever": os.getenv("RETRIEVER_URL", "http://localhost:8002"),
    "generator": os.getenv("GENERATOR_URL", "http://localhost:8005"),
    "verifier": os.getenv("VERIFIER_URL", "http://localhost:8006"),
}

# HTTP client for service calls
http_client = httpx.AsyncClient(timeout=30.0)

class QueryRequest(BaseModel):
    query: str
    context: Optional[str] = None
    max_retries: int = 3
    verification_threshold: float = 0.7

class QueryResponse(BaseModel):
    query: str
    answer: str
    reasoning: str
    citations: List[Dict[str, Any]]
    confidence: float
    is_verified: bool
    verification_confidence: float
    sources_count: int
    retry_count: int
    total_time_seconds: float
    step_timings: Dict[str, float]
    pipeline_metadata: Dict[str, Any]

class HealthResponse(BaseModel):
    status: str
    timestamp: str
    services: Dict[str, str]

async def call_service(service_name: str, endpoint: str, data: dict) -> dict:
    """Call a microservice and return the response."""
    url = f"{SERVICES[service_name]}{endpoint}"
    
    try:
        response = await http_client.post(url, json=data)
        response.raise_for_status()
        return response.json()
    except httpx.RequestError as e:
        logger.error(f"Request to {service_name} failed: {e}")
        raise HTTPException(status_code=503, detail=f"Service {service_name} unavailable")
    except httpx.HTTPStatusError as e:
        logger.error(f"HTTP error from {service_name}: {e}")
        raise HTTPException(status_code=e.response.status_code, detail=f"Service {service_name} error")

async def check_service_health(service_name: str) -> str:
    """Check health of a specific service."""
    try:
        url = f"{SERVICES[service_name]}/health"
        response = await http_client.get(url, timeout=5.0)
        return "healthy" if response.status_code == 200 else "unhealthy"
    except:
        return "unreachable"

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Check health of all services."""
    
    # Check all services in parallel
    health_checks = {
        name: check_service_health(name) 
        for name in SERVICES.keys()
    }
    
    service_health = {}
    for name, check in health_checks.items():
        service_health[name] = await check
    
    overall_status = "healthy" if all(status == "healthy" for status in service_health.values()) else "degraded"
    
    return HealthResponse(
        status=overall_status,
        timestamp=datetime.now().isoformat(),
        services=service_health
    )

@app.post("/query", response_model=QueryResponse)
async def process_query(request: QueryRequest):
    """Process a query through the complete pipeline."""
    
    start_time = datetime.now()
    step_timings = {}
    
    try:
        # Step 1: Classify query
        logger.info(f"Processing query: {request.query}")
        
        classify_start = datetime.now()
        classification = await call_service("classifier", "/classify", {
            "query": request.query,
            "context": request.context
        })
        step_timings["classify"] = (datetime.now() - classify_start).total_seconds()
        
        logger.info(f"Classification: needs_retrieval={classification['needs_retrieval']}")
        
        # Initialize variables
        documents = []
        sources_count = 0
        retrieval_method = "none"
        
        # Step 2: Retrieve if needed
        if classification["needs_retrieval"]:
            retrieve_start = datetime.now()
            
            # Process sub-queries if multiple
            all_documents = []
            for sub_query in classification["sub_queries"]:
                retrieval = await call_service("retriever", "/retrieve", {
                    "query": sub_query
                })
                all_documents.extend(retrieval["documents"])
            
            # Remove duplicates (simple deduplication)
            unique_docs = []
            seen_content = set()
            for doc in all_documents:
                content_hash = hash(doc["content"])
                if content_hash not in seen_content:
                    seen_content.add(content_hash)
                    unique_docs.append(doc)
            
            documents = unique_docs
            sources_count = len(documents)
            retrieval_method = "dense_vector"
            
            step_timings["retrieve"] = (datetime.now() - retrieve_start).total_seconds()
            logger.info(f"Retrieved {sources_count} documents")
        
        # Step 3: Generate answer
        retry_count = 0
        max_retries = request.max_retries
        
        while retry_count <= max_retries:
            generate_start = datetime.now()
            
            if retry_count == 0:
                # Initial generation
                generation = await call_service("generator", "/generate", {
                    "query": request.query,
                    "documents": documents,
                    "context": request.context,
                    "enable_cot": True,
                    "enable_citations": True
                })
            else:
                # Regeneration with feedback
                generation = await call_service("generator", "/generate/feedback", {
                    "query": request.query,
                    "documents": documents,
                    "previous_answer": generation["answer"],
                    "feedback": "; ".join(verification.get("recommendations", []))
                })
            
            step_timings[f"generate_{retry_count}"] = (datetime.now() - generate_start).total_seconds()
            logger.info(f"Generated answer (attempt {retry_count + 1}) with confidence {generation['confidence']:.2f}")
            
            # Step 4: Verify answer
            verify_start = datetime.now()
            verification = await call_service("verifier", "/verify", {
                "query": request.query,
                "answer": generation["answer"],
                "documents": documents,
                "reasoning": generation["reasoning"],
                "stated_confidence": generation["confidence"]
            })
            step_timings[f"verify_{retry_count}"] = (datetime.now() - verify_start).total_seconds()
            
            logger.info(f"Verification: valid={verification['is_valid']}, confidence={verification['confidence']:.2f}")
            
            # Check if verification passes or max retries reached
            if verification["is_valid"] or verification["confidence"] >= request.verification_threshold or retry_count >= max_retries:
                break
            
            retry_count += 1
            logger.info(f"Verification failed, retrying ({retry_count}/{max_retries})")
        
        # Calculate total time
        total_time = (datetime.now() - start_time).total_seconds()
        
        # Build response
        response = QueryResponse(
            query=request.query,
            answer=generation["answer"],
            reasoning=generation["reasoning"],
            citations=generation["citations"],
            confidence=generation["confidence"],
            is_verified=verification["is_valid"],
            verification_confidence=verification["confidence"],
            sources_count=sources_count,
            retry_count=retry_count,
            total_time_seconds=total_time,
            step_timings=step_timings,
            pipeline_metadata={
                "needs_retrieval": classification["needs_retrieval"],

                "retrieval_method": retrieval_method,
                "verification_issues": verification.get("issues", []),
                "sub_queries": classification.get("sub_queries", [request.query])
            }
        )
        
        logger.info(f"Query processed successfully in {total_time:.2f}s")
        return response
        
    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}")
        total_time = (datetime.now() - start_time).total_seconds()
        
        # Return error response
        return QueryResponse(
            query=request.query,
            answer="I apologize, but I encountered an error while processing your query. Please try again.",
            reasoning=f"Pipeline error: {str(e)}",
            citations=[],
            confidence=0.0,
            is_verified=False,
            verification_confidence=0.0,
            sources_count=0,
            retry_count=0,
            total_time_seconds=total_time,
            step_timings=step_timings,
            pipeline_metadata={
                "error_message": str(e)
            }
        )

@app.post("/query/stream")
async def stream_query(request: QueryRequest):
    """Stream query processing steps (for real-time updates)."""
    # This would implement server-sent events for real-time updates
    # For now, returning the same as the regular query endpoint
    return await process_query(request)

@app.get("/services/status")
async def get_services_status():
    """Get detailed status of all services."""
    
    status_checks = {}
    for name in SERVICES.keys():
        try:
            url = f"{SERVICES[name]}/health"
            response = await http_client.get(url, timeout=5.0)
            status_checks[name] = {
                "status": "healthy" if response.status_code == 200 else "unhealthy",
                "response_time_ms": response.elapsed.total_seconds() * 1000,
                "details": response.json() if response.status_code == 200 else None
            }
        except Exception as e:
            status_checks[name] = {
                "status": "unreachable",
                "error": str(e)
            }
    
    return {
        "timestamp": datetime.now().isoformat(),
        "services": status_checks
    }

@app.on_event("startup")
async def startup_event():
    """Initialize the API gateway."""
    logger.info("Starting Query Pipeline API Gateway")
    logger.info(f"Service URLs: {SERVICES}")

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    await http_client.aclose()
    logger.info("API Gateway shutdown complete")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
