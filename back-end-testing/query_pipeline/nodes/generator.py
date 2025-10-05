"""
Enhanced Generator Node with Chain-of-Thought reasoning and Tavily integration.
Implements step 2.6: Feed compressed passages + chain‑of‑thought hints to LLM.
Supports reasoning-aware generation with citations and self-improving research.
"""

from typing import Dict, List, Optional, TypedDict, Any
from langchain_core.documents import Document
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
from langchain_community.tools.tavily_search import TavilySearchResults
import re
import json


class GenerationResult(TypedDict):
    """Result from generation."""
    answer: str
    reasoning: str
    citations: List[Dict[str, Any]]
    confidence: float
    query: str
    sources_used: int
    research_queries: List[str]
    additional_sources_found: bool


class EnhancedGenerator:
    """
    Reasoning-aware generator that produces answers with Chain-of-Thought reasoning.
    Supports citation generation, confidence estimation, and self-improving research.
    """
    
    def __init__(
        self,
        model: str = "gpt-4o",
        temperature: float = 0.1,
        max_tokens: int = 1024,
        enable_cot: bool = True,
        enable_citations: bool = True,
        enable_research: bool = True,
        max_research_iterations: int = 2
    ):
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.enable_cot = enable_cot
        self.enable_citations = enable_citations
        self.enable_research = enable_research
        self.max_research_iterations = max_research_iterations
        
        self.llm = ChatOpenAI(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens
        )
        
        # Initialize Tavily search if research is enabled
        if self.enable_research:
            try:
                self.tavily_search = TavilySearchResults(max_results=5)
            except Exception as e:
                print(f"Tavily initialization failed: {e}")
                self.enable_research = False
        
        self.cot_system_prompt = """You are an expert AI assistant that provides accurate, well-reasoned answers. Follow these guidelines:

1. **Chain-of-Thought Reasoning**: Think through the problem step-by-step before providing your final answer.

2. **Citation Format**: When referencing information from sources, use [[N]] format where N is the source number (1, 2, 3, etc.).

3. **Structure your response as JSON**:
{
    "reasoning": "Your step-by-step thinking process",
    "answer": "Your final answer with citations [[1]], [[2]], etc.",
    "confidence": 0.0-1.0 (your confidence in the answer),
    "sources_used": [1, 2, 3] (list of source numbers you referenced),
    "research_needs": {
        "needs_additional_research": boolean,
        "search_queries": ["specific queries to find missing information"],
        "research_priorities": ["what information is most critical"]
    }
}

4. **Guidelines**:
   - Base your answer ONLY on the provided sources
   - If information is insufficient, suggest specific search queries
   - Highlight any uncertainties or limitations
   - Provide specific details and evidence from sources
   - Maintain objectivity and accuracy"""

        self.research_enhanced_prompt = """You are an expert AI assistant with access to additional research capabilities. You have both original sources and newly found information.

ORIGINAL SOURCES:
{original_sources}

ADDITIONAL RESEARCH SOURCES:
{research_sources}

Your task is to generate an improved answer that incorporates the new information while maintaining accuracy and proper citations.

Structure your response as JSON:
{
    "reasoning": "Your step-by-step thinking process incorporating new information",
    "answer": "Your improved answer with citations from both original [[1]], [[2]] and research sources [[R1]], [[R2]]",
    "confidence": 0.0-1.0 (your confidence in the improved answer),
    "sources_used": {
        "original": [1, 2, 3],
        "research": ["R1", "R2"]
    },
    "improvements_made": ["list of specific improvements from research"],
    "research_queries": ["queries that were successfully answered"]
}

Guidelines:
- Cite original sources with [[N]] format
- Cite research sources with [[RN]] format where N is the research source number
- Clearly indicate what information came from research vs. original sources
- Maintain the same high standards for accuracy and reasoning"""

        self.simple_system_prompt = """You are a helpful AI assistant. Provide accurate, concise answers based on the given context. If you reference specific information, indicate which source it came from using [[N]] format."""

    def _format_sources(self, documents: List[Document], prefix: str = "") -> str:
        """Format documents as numbered sources with optional prefix."""
        formatted_sources = []
        
        for i, doc in enumerate(documents, 1):
            source_info = f"{prefix}Source {i}:"
            
            # Add source metadata if available
            metadata = doc.metadata
            if "source_file" in metadata:
                source_info += f" (from {metadata['source_file']})"
            elif "url" in metadata:
                source_info += f" (from {metadata['url']})"
            elif "source" in metadata and metadata["source"] == "tavily_search":
                source_info += f" (web search: {metadata.get('title', 'Unknown')})"
            
            # Add chunk information if available
            if "chunk_index" in metadata:
                source_info += f" [Chunk {metadata['chunk_index']}]"
            
            formatted_sources.append(f"{source_info}\n{doc.page_content}\n")
        
        return "\n".join(formatted_sources)

    def _parse_generation_response(self, response_text: str) -> Dict[str, Any]:
        """Parse the LLM response and extract structured information."""
        try:
            # Try to extract JSON from the response
            json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                
                # Extract citations from the answer text
                citations = self._extract_citations(parsed.get("answer", ""))
                
                return {
                    "answer": parsed.get("answer", ""),
                    "reasoning": parsed.get("reasoning", ""),
                    "confidence": parsed.get("confidence", 0.5),
                    "sources_used": parsed.get("sources_used", []),
                    "research_needs": parsed.get("research_needs", {}),
                    "citations": citations
                }
            else:
                # Fallback: treat entire response as answer
                citations = self._extract_citations(response_text)
                return {
                    "answer": response_text,
                    "reasoning": "No explicit reasoning provided",
                    "confidence": 0.5,
                    "sources_used": [],
                    "research_needs": {"needs_additional_research": False, "search_queries": []},
                    "citations": citations
                }
                
        except (json.JSONDecodeError, Exception) as e:
            print(f"Failed to parse generation response: {e}")
            # Fallback: treat entire response as answer
            citations = self._extract_citations(response_text)
            return {
                "answer": response_text,
                "reasoning": "Response parsing failed",
                "confidence": 0.3,
                "sources_used": [],
                "research_needs": {"needs_additional_research": False, "search_queries": []},
                "citations": citations
            }

    def _extract_citations(self, text: str) -> List[Dict[str, Any]]:
        """Extract citations and their context from text."""
        citations = []
        citation_pattern = r'\[\[(\d+)\]\]'
        
        for match in re.finditer(citation_pattern, text):
            citation_num = int(match.group(1))
            
            # Get context around citation (sentence level)
            start = max(0, text.rfind('.', 0, match.start()) + 1)
            end = text.find('.', match.end())
            if end == -1:
                end = len(text)
            
            context = text[start:end].strip()
            
            citations.append({
                "citation_number": citation_num,
                "context": context,
                "position": match.start()
            })
        
        return citations

    def _search_additional_information(self, search_queries: List[str]) -> List[Document]:
        """Use Tavily to search for additional information."""
        if not self.enable_research or not search_queries:
            return []
        
        additional_docs = []
        
        for query in search_queries[:3]:  # Limit to 3 queries
            try:
                search_results = self.tavily_search.invoke(query)
                
                for result in search_results:
                    # Convert Tavily result to Document format
                    doc = Document(
                        page_content=result.get("content", ""),
                        metadata={
                            "source": "tavily_search",
                            "url": result.get("url", ""),
                            "title": result.get("title", ""),
                            "query": query
                        }
                    )
                    additional_docs.append(doc)
                    
            except Exception as e:
                print(f"Tavily search failed for query '{query}': {e}")
                continue
        
        return additional_docs

    def generate(
        self,
        query: str,
        documents: List[Document],
        context: Optional[str] = None,
        research_iterations: int = 0
    ) -> GenerationResult:
        """
        Generate answer with reasoning and optional research integration.
        
        Args:
            query: User query
            documents: Source documents
            context: Additional context
            research_iterations: Number of research iterations performed
            
        Returns:
            GenerationResult with answer and metadata
        """
        
        # Format sources
        sources_text = self._format_sources(documents)
        
        # Build prompt
        if context:
            prompt = f"""Context: {context}

Query: {query}

Sources:
{sources_text}

Generate a comprehensive answer with reasoning."""
        else:
            prompt = f"""Query: {query}

Sources:
{sources_text}

Generate a comprehensive answer with reasoning."""
        
        # Choose appropriate system prompt
        if self.enable_cot:
            system_prompt = self.cot_system_prompt
        else:
            system_prompt = self.simple_system_prompt
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=prompt)
        ]
        
        try:
            response = self.llm.invoke(messages)
            result = self._parse_generation_response(response.content)
            
            # Add metadata
            result["query"] = query
            result["research_queries"] = result.get("research_needs", {}).get("search_queries", [])
            result["additional_sources_found"] = research_iterations > 0
            
            return GenerationResult(**result)
            
        except Exception as e:
            print(f"Generation failed: {e}")
            return GenerationResult(
                answer=f"I apologize, but I encountered an error while generating the answer: {str(e)}",
                reasoning=f"Error: {str(e)}",
                citations=[],
                confidence=0.0,
                query=query,
                sources_used=0,
                research_queries=[],
                additional_sources_found=False
            )

    def generate_with_research(
        self,
        query: str,
        original_documents: List[Document],
        research_queries: List[str],
        context: Optional[str] = None
    ) -> GenerationResult:
        """
        Generate answer incorporating additional research from Tavily search.
        
        Args:
            query: User query
            original_documents: Original source documents
            research_queries: Search queries for additional information
            context: Additional context
            
        Returns:
            GenerationResult with enhanced answer
        """
        
        # Search for additional information
        research_documents = self._search_additional_information(research_queries)
        
        if not research_documents:
            # Fall back to regular generation if research fails
            return self.generate(query, original_documents, context, research_iterations=1)
        
        # Format both sets of sources
        original_sources = self._format_sources(original_documents, "Original ")
        research_sources = self._format_sources(research_documents, "Research ")
        
        # Build research-enhanced prompt
        prompt = f"""Query: {query}

{original_sources}

{research_sources}

Generate an improved answer that incorporates the new research information."""
        
        messages = [
            SystemMessage(content=self.research_enhanced_prompt),
            HumanMessage(content=prompt)
        ]
        
        try:
            response = self.llm.invoke(messages)
            result = self._parse_generation_response(response.content)
            
            # Add metadata
            result["query"] = query
            result["research_queries"] = research_queries
            result["additional_sources_found"] = True
            
            return GenerationResult(**result)
            
        except Exception as e:
            print(f"Research-enhanced generation failed: {e}")
            # Fall back to regular generation
            return self.generate(query, original_documents, context, research_iterations=1)

    def generate_with_feedback(
        self,
        query: str,
        documents: List[Document],
        previous_answer: str,
        feedback: str
    ) -> GenerationResult:
        """
        Generate improved answer based on verification feedback.
        
        Args:
            query: User query
            documents: Source documents
            previous_answer: Previous answer that failed verification
            feedback: Verification feedback and recommendations
            
        Returns:
            GenerationResult with improved answer
        """
        
        sources_text = self._format_sources(documents)
        
        feedback_prompt = f"""Query: {query}

Previous Answer (that needs improvement):
{previous_answer}

Verification Feedback:
{feedback}

Sources:
{sources_text}

Generate an improved answer that addresses the verification feedback while maintaining accuracy and proper citations."""
        
        messages = [
            SystemMessage(content=self.cot_system_prompt),
            HumanMessage(content=feedback_prompt)
        ]
        
        try:
            response = self.llm.invoke(messages)
            result = self._parse_generation_response(response.content)
            
            # Add metadata
            result["query"] = query
            result["research_queries"] = result.get("research_needs", {}).get("search_queries", [])
            result["additional_sources_found"] = False
            
            return GenerationResult(**result)
            
        except Exception as e:
            print(f"Feedback-based generation failed: {e}")
            return GenerationResult(
                answer=f"I apologize, but I encountered an error while improving the answer: {str(e)}",
                reasoning=f"Error: {str(e)}",
                citations=[],
                confidence=0.0,
                query=query,
                sources_used=0,
                research_queries=[],
                additional_sources_found=False
            )


# FastAPI microservice endpoint
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Generator Service")

# Initialize generator
generator = EnhancedGenerator()

class GenerationRequest(BaseModel):
    query: str
    documents: List[Dict[str, Any]]
    context: Optional[str] = None
    enable_cot: Optional[bool] = None
    enable_citations: Optional[bool] = None
    enable_research: Optional[bool] = None
    max_research_iterations: Optional[int] = None

class MultiStepRequest(BaseModel):
    sub_queries: List[str]
    documents_per_query: List[List[Dict[str, Any]]]

class FeedbackRequest(BaseModel):
    query: str
    documents: List[Dict[str, Any]]
    previous_answer: str
    feedback: str

class GenerationResponse(BaseModel):
    answer: str
    reasoning: str
    citations: List[Dict[str, Any]]
    confidence: float
    query: str
    sources_used: int
    research_queries: List[str]
    additional_sources_found: bool

@app.post("/generate", response_model=GenerationResponse)
async def generate_answer(request: GenerationRequest):
    """Generate answer with reasoning and citations."""
    try:
        # Convert dict documents to Document objects
        documents = []
        for doc_dict in request.documents:
            doc = Document(
                page_content=doc_dict.get("content", ""),
                metadata=doc_dict.get("metadata", {})
            )
            documents.append(doc)
        
        # Override settings if provided
        if request.enable_cot is not None:
            generator.enable_cot = request.enable_cot
        if request.enable_citations is not None:
            generator.enable_citations = request.enable_citations
        if request.enable_research is not None:
            generator.enable_research = request.enable_research
        if request.max_research_iterations is not None:
            generator.max_research_iterations = request.max_research_iterations
        
        result = generator.generate(
            request.query,
            documents,
            request.context
        )
        
        return GenerationResponse(**result)
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate/multi-step", response_model=GenerationResponse)
async def generate_multi_step_answer(request: MultiStepRequest):
    """Generate answer for multi-step queries."""
    try:
        # Convert documents
        documents_per_query = []
        for doc_list in request.documents_per_query:
            docs = []
            for doc_dict in doc_list:
                doc = Document(
                    page_content=doc_dict.get("content", ""),
                    metadata=doc_dict.get("metadata", {})
                )
                docs.append(doc)
            documents_per_query.append(docs)
        
        result = generator.generate_multi_step(
            request.sub_queries,
            documents_per_query
        )
        
        return GenerationResponse(**result)
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate/feedback", response_model=GenerationResponse)
async def generate_with_feedback(request: FeedbackRequest):
    """Generate improved answer based on feedback."""
    try:
        # Convert documents
        documents = []
        for doc_dict in request.documents:
            doc = Document(
                page_content=doc_dict.get("content", ""),
                metadata=doc_dict.get("metadata", {})
            )
            documents.append(doc)
        
        result = generator.generate_with_feedback(
            request.query,
            documents,
            request.previous_answer,
            request.feedback
        )
        
        return GenerationResponse(**result)
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "generator"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8005)
