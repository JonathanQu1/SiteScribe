"""
Contextual Compressor Node for token optimization.
Implements step 2.4: Trim irrelevant sentences or tokens so you can pass more unique facts to the LLM.
Supports LongLLMLingua compression and extractive summarization.
"""

from typing import Dict, List, Optional, TypedDict, Any
from langchain_core.documents import Document
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
import re
import numpy as np
import os


class CompressionResult(TypedDict):
    """Result from contextual compression."""
    compressed_documents: List[Document]
    compression_ratio: float
    original_tokens: int
    compressed_tokens: int
    method: str
    query: str


class ContextualCompressor:
    """
    Contextual compressor that removes irrelevant content while preserving key information.
    Supports multiple API-based compression strategies:
    1. LLM-based selective compression (primary method)
    2. Extractive summarization 
    3. Sentence-level relevance filtering
    """
    
    def __init__(
        self,
        method: str = "llm_selective",  # "llm_selective", "extractive", "sentence_filter" (removed token_level)
        model: str = "gpt-4o-mini",
        target_compression: float = 0.7,  # Target compression ratio (0.7 = keep 70% of content)
        max_tokens_per_chunk: int = 512,
        relevance_threshold: float = 0.5
    ):
        self.method = method
        self.model = model
        self.target_compression = target_compression
        self.max_tokens_per_chunk = max_tokens_per_chunk
        self.relevance_threshold = relevance_threshold
        
        # Initialize LLM for compression
        self.llm = ChatOpenAI(model=model, temperature=0.1)
        
        # All compression is now LLM-based - no local models
        print("Using LLM-based compression only (no local models)")

    def _estimate_tokens(self, text: str) -> int:
        """Rough token estimation (1 token ≈ 4 characters for English)."""
        return len(text) // 4

    def _llm_selective_compression(self, query: str, documents: List[Document]) -> List[Document]:
        """Use LLM to selectively compress document content."""
        compressed_docs = []
        
        system_prompt = f"""You are an expert content compressor. Your task is to compress document content while preserving information relevant to the query.

Guidelines:
1. Keep sentences directly relevant to the query
2. Remove redundant or tangential information
3. Preserve key facts, numbers, and specific details
4. Maintain readability and context
5. Target compression ratio: {self.target_compression:.1%}

Return only the compressed content, no explanations."""

        for doc in documents:
            if self._estimate_tokens(doc.page_content) <= self.max_tokens_per_chunk:
                # Already small enough, keep as-is
                compressed_docs.append(doc)
                continue
            
            prompt = f"""Query: {query}

Original content:
{doc.page_content}

Compress this content while preserving relevance to the query:"""
            
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=prompt)
            ]
            
            try:
                response = self.llm.invoke(messages)
                compressed_content = response.content.strip()
                
                # Create compressed document
                compressed_doc = Document(
                    page_content=compressed_content,
                    metadata={
                        **doc.metadata,
                        "compression_method": "llm_selective",
                        "original_length": len(doc.page_content),
                        "compressed_length": len(compressed_content)
                    }
                )
                compressed_docs.append(compressed_doc)
                
            except Exception as e:
                print(f"LLM compression failed: {e}")
                # Fallback to original document
                compressed_docs.append(doc)
        
        return compressed_docs

    def _extractive_summarization(self, query: str, documents: List[Document]) -> List[Document]:
        """Extract most relevant sentences from each document."""
        compressed_docs = []
        
        for doc in documents:
            sentences = self._split_sentences(doc.page_content)
            
            if len(sentences) <= 3:
                # Too short to compress meaningfully
                compressed_docs.append(doc)
                continue
            
            # Score sentences based on query relevance
            sentence_scores = self._score_sentences(query, sentences)
            
            # Select top sentences based on target compression
            target_count = max(2, int(len(sentences) * self.target_compression))
            top_indices = np.argsort(sentence_scores)[-target_count:]
            top_indices.sort()  # Maintain original order
            
            # Reconstruct compressed content
            compressed_sentences = [sentences[i] for i in top_indices]
            compressed_content = " ".join(compressed_sentences)
            
            compressed_doc = Document(
                page_content=compressed_content,
                metadata={
                    **doc.metadata,
                    "compression_method": "extractive",
                    "original_sentences": len(sentences),
                    "compressed_sentences": len(compressed_sentences)
                }
            )
            compressed_docs.append(compressed_doc)
        
        return compressed_docs

    def _sentence_filter(self, query: str, documents: List[Document]) -> List[Document]:
        """Filter sentences based on relevance threshold."""
        compressed_docs = []
        
        query_words = set(query.lower().split())
        
        for doc in documents:
            sentences = self._split_sentences(doc.page_content)
            relevant_sentences = []
            
            for sentence in sentences:
                score = self._sentence_relevance_score(query_words, sentence)
                if score >= self.relevance_threshold:
                    relevant_sentences.append(sentence)
            
            # Keep at least one sentence
            if not relevant_sentences and sentences:
                # Take the highest scoring sentence
                scores = [self._sentence_relevance_score(query_words, s) for s in sentences]
                best_idx = np.argmax(scores)
                relevant_sentences = [sentences[best_idx]]
            
            compressed_content = " ".join(relevant_sentences)
            
            compressed_doc = Document(
                page_content=compressed_content,
                metadata={
                    **doc.metadata,
                    "compression_method": "sentence_filter",
                    "relevance_threshold": self.relevance_threshold,
                    "sentences_kept": len(relevant_sentences),
                    "sentences_total": len(sentences)
                }
            )
            compressed_docs.append(compressed_doc)
        
        return compressed_docs



    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences."""
        # Simple sentence splitting (could be improved with spaCy/NLTK)
        sentences = re.split(r'[.!?]+', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        return sentences

    def _score_sentences(self, query: str, sentences: List[str]) -> List[float]:
        """Score sentences based on query relevance."""
        query_words = set(query.lower().split())
        scores = []
        
        for sentence in sentences:
            score = self._sentence_relevance_score(query_words, sentence)
            scores.append(score)
        
        return scores

    def _sentence_relevance_score(self, query_words: set, sentence: str) -> float:
        """Calculate relevance score for a sentence."""
        sentence_words = set(sentence.lower().split())
        
        # Jaccard similarity + length penalty
        intersection = len(query_words.intersection(sentence_words))
        union = len(query_words.union(sentence_words))
        
        if union == 0:
            return 0.0
        
        jaccard = intersection / union
        
        # Boost score for longer sentences (more context)
        length_factor = min(1.0, len(sentence.split()) / 20)
        
        return jaccard * (0.7 + 0.3 * length_factor)

    def compress(
        self,
        query: str,
        documents: List[Document],
        method: Optional[str] = None
    ) -> CompressionResult:
        """
        Compress documents to reduce token count while preserving relevance.
        
        Args:
            query: Search query for relevance filtering
            documents: Documents to compress
            method: Override compression method
            
        Returns:
            CompressionResult with compressed documents and metrics
        """
        if not documents:
            return CompressionResult(
                compressed_documents=[],
                compression_ratio=1.0,
                original_tokens=0,
                compressed_tokens=0,
                method=method or self.method,
                query=query
            )
        
        # Calculate original token count
        original_content = " ".join(doc.page_content for doc in documents)
        original_tokens = self._estimate_tokens(original_content)
        
        # Apply compression based on method
        compression_method = method or self.method
        
        if compression_method == "llm_selective":
            compressed_docs = self._llm_selective_compression(query, documents)
        elif compression_method == "extractive":
            compressed_docs = self._extractive_summarization(query, documents)
        elif compression_method == "sentence_filter":
            compressed_docs = self._sentence_filter(query, documents)
        else:
            # Default to LLM selective compression for any unknown methods
            print(f"Unknown compression method '{compression_method}', using llm_selective")
            compressed_docs = self._llm_selective_compression(query, documents)
        
        # Calculate compression metrics
        compressed_content = " ".join(doc.page_content for doc in compressed_docs)
        compressed_tokens = self._estimate_tokens(compressed_content)
        
        compression_ratio = compressed_tokens / original_tokens if original_tokens > 0 else 1.0
        
        return CompressionResult(
            compressed_documents=compressed_docs,
            compression_ratio=compression_ratio,
            original_tokens=original_tokens,
            compressed_tokens=compressed_tokens,
            method=compression_method,
            query=query
        )


# FastAPI microservice endpoint
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Contextual Compressor Service")

# Initialize compressor
compressor = ContextualCompressor()

class CompressionRequest(BaseModel):
    query: str
    documents: List[Dict[str, Any]]
    method: Optional[str] = None
    target_compression: Optional[float] = None

class CompressionResponse(BaseModel):
    compressed_documents: List[Dict[str, Any]]
    compression_ratio: float
    original_tokens: int
    compressed_tokens: int
    method: str
    query: str
    savings_percent: float

@app.post("/compress", response_model=CompressionResponse)
async def compress_documents(request: CompressionRequest):
    """Compress documents while preserving query relevance."""
    try:
        # Convert dict documents to Document objects
        documents = []
        for doc_dict in request.documents:
            doc = Document(
                page_content=doc_dict.get("content", ""),
                metadata=doc_dict.get("metadata", {})
            )
            documents.append(doc)
        
        # Update compression settings if provided
        if request.target_compression:
            compressor.target_compression = request.target_compression
        
        # Perform compression
        result = compressor.compress(
            request.query,
            documents,
            request.method
        )
        
        savings_percent = (1.0 - result["compression_ratio"]) * 100
        
        return CompressionResponse(
            compressed_documents=[{
                "content": doc.page_content,
                "metadata": doc.metadata
            } for doc in result["compressed_documents"]],
            compression_ratio=result["compression_ratio"],
            original_tokens=result["original_tokens"],
            compressed_tokens=result["compressed_tokens"],
            method=result["method"],
            query=result["query"],
            savings_percent=savings_percent
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "contextual-compressor"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8004)
