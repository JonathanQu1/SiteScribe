"""
Cross-encoder Reranker Node for semantic precision.
Implements step 2.3: Re‑score top‑k hits for semantic precision.
Supports both Cohere rerank-v3.5 and local cross-encoder models.
"""

from typing import Dict, List, Optional, TypedDict, Any, Union
from langchain_core.documents import Document
import numpy as np
import os
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import requests
import json


class RerankResult(TypedDict):
    """Result from reranking."""
    documents: List[Document]
    scores: List[float]
    original_scores: List[float]
    rerank_method: str
    query: str


class CrossEncoderReranker:
    """
    Cross-encoder reranker supporting multiple backends:
    1. Cohere rerank-v3.5 (best quality, API-based)
    2. Local cross-encoder models (faster, self-hosted)
    3. Sentence-BERT cross-encoder (fallback)
    """
    
    def __init__(
        self,
        method: str = "cohere",  # "cohere", "local", "sbert"
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        api_key: Optional[str] = None,
        device: str = "auto"
    ):
        self.method = method
        self.model_name = model_name
        self.api_key = api_key or os.getenv("COHERE_API_KEY")
        
        # Auto-detect device
        if device == "auto":
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device
        
        # Initialize model based on method
        self.model = None
        self.tokenizer = None
        
        if method in ["local", "sbert"]:
            self._load_local_model()

    def _load_local_model(self):
        """Load local cross-encoder model."""
        try:
            print(f"Loading cross-encoder model: {self.model_name}")
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            self.model = AutoModelForSequenceClassification.from_pretrained(self.model_name)
            self.model.to(self.device)
            self.model.eval()
            print(f"Model loaded on {self.device}")
        except Exception as e:
            print(f"Failed to load local model: {e}")
            # Fallback to simpler model
            self.model_name = "cross-encoder/ms-marco-TinyBERT-L-2-v2"
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            self.model = AutoModelForSequenceClassification.from_pretrained(self.model_name)
            self.model.to(self.device)
            self.model.eval()

    def _cohere_rerank(self, query: str, documents: List[Document], top_k: int = 10) -> List[float]:
        """Use Cohere rerank-v3.5 API for reranking."""
        if not self.api_key:
            raise ValueError("Cohere API key required for Cohere reranking")
        
        # Prepare documents for Cohere
        cohere_docs = []
        for i, doc in enumerate(documents):
            cohere_docs.append({
                "id": str(i),
                "text": doc.page_content
            })
        
        # Call Cohere rerank API
        url = "https://api.cohere.ai/v1/rerank"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "model": "rerank-english-v3.0",  # Use v3.0 as v3.5 may not be available
            "query": query,
            "documents": cohere_docs,
            "top_n": min(top_k, len(documents)),
            "return_documents": False
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=30)
            response.raise_for_status()
            result = response.json()
            
            # Extract scores and create full score array
            scores = [0.0] * len(documents)
            for item in result.get("results", []):
                index = int(item["id"])
                scores[index] = item["relevance_score"]
            
            return scores
            
        except Exception as e:
            print(f"Cohere rerank failed: {e}")
            # Fallback to local reranking
            return self._local_rerank(query, documents)

    def _local_rerank(self, query: str, documents: List[Document]) -> List[float]:
        """Use local cross-encoder model for reranking."""
        if self.model is None or self.tokenizer is None:
            raise ValueError("Local model not initialized")
        
        scores = []
        
        # Process in batches to handle memory constraints
        batch_size = 8
        
        with torch.no_grad():
            for i in range(0, len(documents), batch_size):
                batch_docs = documents[i:i + batch_size]
                batch_pairs = [(query, doc.page_content) for doc in batch_docs]
                
                # Tokenize batch
                inputs = self.tokenizer(
                    batch_pairs,
                    padding=True,
                    truncation=True,
                    max_length=512,
                    return_tensors="pt"
                ).to(self.device)
                
                # Get predictions
                outputs = self.model(**inputs)
                
                # Convert logits to scores (apply sigmoid for probability)
                batch_scores = torch.sigmoid(outputs.logits).squeeze().cpu().numpy()
                
                # Handle single item case
                if batch_scores.ndim == 0:
                    batch_scores = [float(batch_scores)]
                else:
                    batch_scores = batch_scores.tolist()
                
                scores.extend(batch_scores)
        
        return scores

    def _sbert_rerank(self, query: str, documents: List[Document]) -> List[float]:
        """Simplified semantic similarity reranking using embeddings."""
        try:
            from sentence_transformers import SentenceTransformer, util
            
            # Load model
            model = SentenceTransformer('all-MiniLM-L6-v2')
            
            # Encode query and documents
            query_embedding = model.encode([query])
            doc_texts = [doc.page_content for doc in documents]
            doc_embeddings = model.encode(doc_texts)
            
            # Calculate cosine similarities
            similarities = util.cos_sim(query_embedding, doc_embeddings)[0]
            scores = similarities.cpu().numpy().tolist()
            
            return scores
            
        except ImportError:
            print("sentence-transformers not available, using fallback scoring")
            # Simple fallback - return uniform scores
            return [0.5] * len(documents)

    def rerank(
        self, 
        query: str, 
        documents: List[Document],
        original_scores: Optional[List[float]] = None,
        top_k: int = 10
    ) -> RerankResult:
        """
        Rerank documents using cross-encoder model.
        
        Args:
            query: Search query
            documents: List of documents to rerank
            original_scores: Original retrieval scores (optional)
            top_k: Number of top documents to return
            
        Returns:
            RerankResult with reranked documents and scores
        """
        if not documents:
            return RerankResult(
                documents=[],
                scores=[],
                original_scores=[],
                rerank_method=self.method,
                query=query
            )
        
        # Get rerank scores based on method
        if self.method == "cohere":
            rerank_scores = self._cohere_rerank(query, documents, top_k)
        elif self.method == "local":
            rerank_scores = self._local_rerank(query, documents)
        elif self.method == "sbert":
            rerank_scores = self._sbert_rerank(query, documents)
        else:
            raise ValueError(f"Unknown rerank method: {self.method}")
        
        # Combine with original scores if provided (weighted average)
        if original_scores and len(original_scores) == len(rerank_scores):
            # Normalize scores to [0,1] range
            orig_normalized = self._normalize_scores(original_scores)
            rerank_normalized = self._normalize_scores(rerank_scores)
            
            # Weighted combination (70% rerank, 30% original)
            combined_scores = [
                0.7 * r + 0.3 * o 
                for r, o in zip(rerank_normalized, orig_normalized)
            ]
        else:
            combined_scores = rerank_scores
            original_scores = original_scores or [0.0] * len(documents)
        
        # Sort by combined scores and take top-k
        scored_docs = list(zip(documents, combined_scores, original_scores))
        scored_docs.sort(key=lambda x: x[1], reverse=True)
        
        top_docs = scored_docs[:top_k]
        
        return RerankResult(
            documents=[doc for doc, _, _ in top_docs],
            scores=[score for _, score, _ in top_docs],
            original_scores=[orig for _, _, orig in top_docs],
            rerank_method=self.method,
            query=query
        )

    def _normalize_scores(self, scores: List[float]) -> List[float]:
        """Normalize scores to [0,1] range."""
        if not scores:
            return scores
        
        min_score = min(scores)
        max_score = max(scores)
        
        if max_score == min_score:
            return [0.5] * len(scores)
        
        return [(s - min_score) / (max_score - min_score) for s in scores]


# FastAPI microservice endpoint
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Cross-Encoder Reranker Service")

# Initialize reranker (will be done on startup)
reranker = None

class RerankRequest(BaseModel):
    query: str
    documents: List[Dict[str, Any]]  # List of {content, metadata} dicts
    original_scores: Optional[List[float]] = None
    top_k: int = 10
    method: Optional[str] = None  # Override default method

class RerankResponse(BaseModel):
    documents: List[Dict[str, Any]]
    scores: List[float]
    original_scores: List[float]
    rerank_method: str
    query: str
    count: int

@app.on_event("startup")
async def startup_event():
    """Initialize reranker on startup."""
    global reranker
    # Try Cohere first, fallback to local
    cohere_key = os.getenv("COHERE_API_KEY")
    if cohere_key:
        reranker = CrossEncoderReranker(method="cohere", api_key=cohere_key)
    else:
        print("No Cohere API key found, using local cross-encoder")
        reranker = CrossEncoderReranker(method="local")

@app.post("/rerank", response_model=RerankResponse)
async def rerank_documents(request: RerankRequest):
    """Rerank documents using cross-encoder model."""
    try:
        # Convert dict documents to Document objects
        documents = []
        for doc_dict in request.documents:
            doc = Document(
                page_content=doc_dict.get("content", ""),
                metadata=doc_dict.get("metadata", {})
            )
            documents.append(doc)
        
        # Use specific method if requested
        if request.method and request.method != reranker.method:
            temp_reranker = CrossEncoderReranker(method=request.method)
            result = temp_reranker.rerank(
                request.query,
                documents,
                request.original_scores,
                request.top_k
            )
        else:
            result = reranker.rerank(
                request.query,
                documents, 
                request.original_scores,
                request.top_k
            )
        
        return RerankResponse(
            documents=[{
                "content": doc.page_content,
                "metadata": doc.metadata
            } for doc in result["documents"]],
            scores=result["scores"],
            original_scores=result["original_scores"],
            rerank_method=result["rerank_method"],
            query=result["query"],
            count=len(result["documents"])
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "cross-encoder-reranker"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
