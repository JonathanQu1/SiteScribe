"""
Query Classifier Node with Self-RAG reflection.
Implements step 2.1: Self‑RAG style reflection decides whether retrieval is necessary 
and decomposes complex questions into sub‑queries.
"""

from typing import Dict, List, Optional, TypedDict
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
import json
import re


class ClassifierState(TypedDict):
    """State for the classifier node."""
    query: str
    needs_retrieval: bool
    sub_queries: List[str]


class QueryClassifier:
    """
    Self-RAG inspired query classifier that determines:
    1. Whether retrieval is necessary
    2. Query complexity and type
    3. Sub-query decomposition for complex queries
    """
    
    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.1):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        
        self.system_prompt = """You are an expert query analyzer. Your task is to:

1. Determine if a query NEEDS retrieval from external documents
2. Decompose complex queries into focused sub-queries if needed

Guidelines for retrieval necessity:
- NEEDS RETRIEVAL: Factual questions, current events, specific domain knowledge, technical details
- NO RETRIEVAL: General knowledge, mathematical calculations, creative tasks, personal opinions

For complex queries, break them into 2-4 focused sub-queries that can be answered independently. These subqueries will be used to retreive documents using semantic search.

Respond with valid JSON only:
{
    "needs_retrieval": boolean,
    "sub_queries": ["sub_query_1", "sub_query_2", ...],
    "reasoning": "Brief explanation of your decision"
}"""

    def classify(self, query: str) -> ClassifierState:
        """Classify a query and determine retrieval strategy."""
        
        messages = [
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=f"Query: {query}")
        ]
        
        response = self.llm.invoke(messages)
        
        try:
            # Extract JSON from response
            json_match = re.search(r'\{.*\}', response.content, re.DOTALL)
            if json_match:
                result = json.loads(json_match.group())
            else:
                result = json.loads(response.content)
                
            # Validate and set defaults
            needs_retrieval = result.get("needs_retrieval", True)
            sub_queries = result.get("sub_queries", [])
            
            # Ensure we always have at least the original query
            if not sub_queries or len(sub_queries) == 0:
                sub_queries = [query]
            
            # If no retrieval needed, use original query only
            if not needs_retrieval:
                sub_queries = [query]
                
        except (json.JSONDecodeError, KeyError) as e:
            # Fallback for malformed responses
            print(f"Classifier parsing error: {e}")
            needs_retrieval = True
            sub_queries = [query]
        
        return ClassifierState(
            query=query,
            needs_retrieval=needs_retrieval,
            sub_queries=sub_queries
        )

    def refine_query(self, query: str, context: Optional[str] = None) -> str:
        """Refine query based on conversation context or feedback."""
        if not context:
            return query
            
        refine_prompt = f"""Given the original query and additional context, 
        refine the query to be more specific and answerable:

        Original query: {query}
        Context: {context}
        
        Provide a refined, focused query:"""
        
        messages = [
            SystemMessage(content="You are a query refinement expert."),
            HumanMessage(content=refine_prompt)
        ]
        
        response = self.llm.invoke(messages)
        return response.content.strip()


# FastAPI microservice endpoint
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Query Classifier Service")

classifier = QueryClassifier()

class QueryRequest(BaseModel):
    query: str
    context: Optional[str] = None

class ClassifierResponse(BaseModel):
    needs_retrieval: bool
    sub_queries: List[str]
    original_query: str

@app.post("/classify", response_model=ClassifierResponse)
async def classify_query(request: QueryRequest):
    """Classify a query and determine retrieval strategy."""
    try:
        # Refine query if context provided
        query = request.query
        if request.context:
            query = classifier.refine_query(query, request.context)
        
        result = classifier.classify(query)
        
        return ClassifierResponse(
            needs_retrieval=result["needs_retrieval"],
            sub_queries=result["sub_queries"],
            original_query=request.query
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "query-classifier"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
