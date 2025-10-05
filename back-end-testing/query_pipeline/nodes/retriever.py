"""
Dense Vector Retriever Node using OpenAI embeddings API.
Simple, API-based vector similarity search without local dependencies.
"""

from typing import Dict, List, Optional, TypedDict, Any
from langchain_openai import OpenAIEmbeddings
from langchain_postgres import PGVector
from langchain_core.documents import Document
from sqlalchemy import text
import asyncio
import os
import re
import json


class RetrievalResult(TypedDict):
    """Result from hybrid retrieval."""
    documents: List[Document]
    scores: List[float]
    query: str


class DenseRetriever:
    """
    Simple dense vector retriever using OpenAI embeddings API.
    Pure vector similarity search without any local processing.
    """
    
    def __init__(
        self,
        connection_string: str,
        collection_name: str = "site_scribe_chunks",
        doc_collection_name: str = "site_scribe_docs",
        embedding_model: str = "text-embedding-3-small",
        k_results: int = 10,
        small_doc_threshold: int = 1000  # Token threshold for retrieving full document
    ):
        self.connection_string = connection_string
        self.collection_name = collection_name
        self.doc_collection_name = doc_collection_name
        self.k_results = k_results
        self.small_doc_threshold = small_doc_threshold
        
        # Initialize embeddings and vector stores (all API-based)
        self.embeddings = OpenAIEmbeddings(model=embedding_model)
        
        # Chunk vectorstore
        self.vectorstore = PGVector(
            embeddings=self.embeddings,
            collection_name=collection_name,
            connection=connection_string,
            use_jsonb=True,
        )
        
        # Document vectorstore (for summaries and full documents)
        self.doc_vectorstore = PGVector(
            embeddings=self.embeddings,
            collection_name=doc_collection_name,
            connection=connection_string,
            use_jsonb=True,
        )

    def _estimate_tokens(self, text: str) -> int:
        """Rough token estimation (1 token ≈ 4 characters for English)."""
        return len(text) // 4

    def _get_full_document(self, doc_id: str) -> Optional[Document]:
        """Retrieve the full document content directly by doc_id using SQL query."""
        try:
            # Use direct SQL query to avoid wasteful OpenAI API call
            # Get the database engine from the vectorstore
            engine = self.doc_vectorstore._engine
            
            with engine.connect() as conn:
                # Query directly using SQL to get document by metadata filter
                query = text("""
                    SELECT document, cmetadata 
                    FROM langchain_pg_embedding 
                    WHERE collection_id = (
                        SELECT uuid FROM langchain_pg_collection 
                        WHERE name = :collection_name
                    )
                    AND cmetadata @> :metadata_filter
                    LIMIT 1
                """)
                
                result = conn.execute(query, {
                    "collection_name": self.doc_collection_name,
                    "metadata_filter": json.dumps({"doc_id": doc_id, "content_type": "full_document"})
                })
                
                row = result.fetchone()
                if not row:
                    print(f"No full document found for doc_id: {doc_id}")
                    return None
                
                # Create Document object from the result
                document_content = row[0]
                metadata = dict(row[1]) if row[1] else {}
                metadata["is_expanded"] = True
                
                return Document(page_content=document_content, metadata=metadata)
            
        except Exception as e:
            print(f"Failed to retrieve full document for {doc_id}: {e}")
            # Fallback to the old method if SQL query fails
            try:
                full_docs = self.doc_vectorstore.similarity_search(
                    "",  # Empty query
                    k=1,  # Only need one document
                    filter={"doc_id": doc_id, "content_type": "full_document"}
                )
                
                if not full_docs:
                    return None
                
                full_doc = full_docs[0]
                full_doc.metadata["is_expanded"] = True
                return full_doc
                
            except Exception as fallback_e:
                print(f"Fallback method also failed: {fallback_e}")
                return None

    def _expand_small_documents(self, results: List[tuple]) -> List[tuple]:
        """Expand small chunks to full documents when beneficial."""
        expanded_results = []
        processed_doc_ids = set()
        print(f"Retriever: Expanding {len(results)} results")
        for doc, score in results:
            doc_id = doc.metadata.get("doc_id")
            
            # Skip if we already processed this document (avoid duplicate expansions)
            if doc_id in processed_doc_ids:
                continue
                
            # Estimate tokens in current chunk
            token_count = self._estimate_tokens(doc.page_content)
            
            # If chunk is small, try to get the full document
            if token_count < self.small_doc_threshold and doc_id:
                full_doc = self._get_full_document(doc_id)
                full_doc_token_count = self._estimate_tokens(full_doc.page_content)
                if full_doc_token_count < 5000:
                    print(f"📄 Expanded small chunk ({token_count} tokens) to full document ({full_doc_token_count} tokens) for doc: {doc_id}")
                    expanded_results.append((full_doc, score))
                    processed_doc_ids.add(doc_id)
                else:
                    # Fallback to original chunk if expansion fails
                    print(f"⚠️  Failed to expand chunk for doc: {doc_id}, keeping original chunk")
                    expanded_results.append((doc, score))
                    processed_doc_ids.add(doc_id)
            else:
                # Keep original chunk if it's large enough or expansion not possible
                expanded_results.append((doc, score))
                if doc_id:
                    processed_doc_ids.add(doc_id)
        
        return expanded_results

    def _vector_search(self, query: str, k: int) -> List[tuple]:
        """Perform pure vector similarity search."""
        try:
            # Use OpenAI embeddings API via LangChain
            print(f"Retriever: Performing vector search for query - {query} with k_results- {k}")
            results = self.vectorstore.similarity_search_with_score(query, k=k)
            print(f"Retrieved {len(results)} results")
            # Convert distance to similarity score (assuming cosine distance)
            scored_results = []
            for doc, distance in results:
                similarity = max(0.0, 1.0 - distance)  # Convert distance to similarity
                scored_results.append((doc, similarity))
            
            return scored_results
            
        except Exception as e:
            print(f"Vector search failed: {e}")
            import traceback
            traceback.print_exc()
            return []

    async def retrieve(self, query: str) -> RetrievalResult:
        """
        Perform dense vector retrieval with automatic document expansion for small chunks.
        
        Args:
            query: Search query
            
        Returns:
            RetrievalResult with documents and metadata
        """
        
        # Simple vector search
        results = self._vector_search(query, self.k_results)
        
        # Expand small documents to full documents when beneficial
        expanded_results = self._expand_small_documents(results)
        
        docs = [doc for doc, score in expanded_results]
        scores = [score for doc, score in expanded_results]
        
        return RetrievalResult(
            documents=docs,
            scores=scores,
            query=query
        )

    def retrieve_by_doc_id(self, doc_id: str, k: int = 10) -> List[Document]:
        """Retrieve chunks from a specific document using direct SQL query."""
        try:
            # Use direct SQL query to avoid wasteful OpenAI API call
            # Get the database engine from the vectorstore
            engine = self.vectorstore._engine
            
            with engine.connect() as conn:
                # Query directly using SQL to get documents by metadata filter
                query = text("""
                    SELECT document, cmetadata 
                    FROM langchain_pg_embedding 
                    WHERE collection_id = (
                        SELECT uuid FROM langchain_pg_collection 
                        WHERE name = :collection_name
                    )
                    AND cmetadata @> :metadata_filter
                    ORDER BY cmetadata->'chunk_index'
                    LIMIT :limit_k
                """)
                
                result = conn.execute(query, {
                    "collection_name": self.collection_name,
                    "metadata_filter": json.dumps({"doc_id": doc_id}),
                    "limit_k": k
                })
                
                documents = []
                for row in result:
                    document_content = row[0]
                    metadata = dict(row[1]) if row[1] else {}
                    documents.append(Document(page_content=document_content, metadata=metadata))
                
                return documents
            
        except Exception as e:
            print(f"Failed to retrieve documents for doc_id {doc_id}: {e}")
            # Fallback to the old method if SQL query fails
            return self.vectorstore.similarity_search(
                "",
                k=k,
                filter={"doc_id": doc_id}
            )
    
    def search_full_documents(self, query: str, k: int = 4) -> List[Document]:
        """Search full documents directly."""
        return self.doc_vectorstore.similarity_search(
            query,
            k=k,
            filter={"content_type": "full_document"}
        )


# FastAPI microservice endpoint
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Dense Vector Retriever Service")

# Initialize retriever (will be done on startup)
retriever = None

class RetrievalRequest(BaseModel):
    query: str
    k: Optional[int] = 10
    doc_id: Optional[str] = None

class RetrievalResponse(BaseModel):
    documents: List[Dict[str, Any]]
    scores: List[float]
    query: str
    count: int

@app.on_event("startup")
async def startup_event():
    """Initialize retriever on startup."""
    global retriever
    connection_string = os.getenv(
        "DATABASE_URL", 
        "postgresql://langchain:langchain@localhost:6024/langchain"
    )
    retriever = DenseRetriever(
        connection_string,
        collection_name="site_scribe_chunks",
        doc_collection_name="site_scribe_docs"
    )

@app.post("/retrieve", response_model=RetrievalResponse)
async def retrieve_documents(request: RetrievalRequest):
    """Retrieve documents using dense vector search."""
    try:
        if request.doc_id:
            # Retrieve from specific document
            docs = retriever.retrieve_by_doc_id(request.doc_id, request.k or 10)
            return RetrievalResponse(
                documents=[{
                    "content": doc.page_content,
                    "metadata": doc.metadata
                } for doc in docs],
                scores=[1.0] * len(docs),  # No scoring for doc-specific retrieval
                query=request.query,
                count=len(docs)
            )
        
        # Regular dense vector retrieval
        result = await retriever.retrieve(request.query)
        
        return RetrievalResponse(
            documents=[{
                "content": doc.page_content,
                "metadata": doc.metadata
            } for doc in result["documents"]],
            scores=result["scores"],
            query=result["query"],
            count=len(result["documents"])
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "dense-retriever"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
