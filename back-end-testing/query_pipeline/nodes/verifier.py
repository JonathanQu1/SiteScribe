"""
Optimized Verifier Node for hallucination detection and self-verification.
Implements comprehensive verification in a single OpenAI request with Tavily integration.
"""

from typing import Dict, List, Optional, TypedDict, Any, Tuple
from langchain_core.documents import Document
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
from langchain_community.tools.tavily_search import TavilySearchResults
import re
import json
import numpy as np


class VerificationResult(TypedDict):
    """Result from verification."""
    is_valid: bool
    confidence: float
    issues: List[str]
    recommendations: List[str]
    verification_method: str
    detailed_analysis: Dict[str, Any]
    needs_additional_research: bool
    search_queries: List[str]


class OptimizedVerifier:
    """
    Single-request verifier that combines all verification strategies and integrates Tavily search.
    Implements comprehensive verification in one OpenAI call to reduce latency.
    """
    
    def __init__(
        self,
        model: str = "gpt-4o-mini",
        temperature: float = 0.0,
        verification_threshold: float = 0.7,
        enable_tavily: bool = True,
        max_search_results: int = 5
    ):
        self.model = model
        self.temperature = temperature
        self.verification_threshold = verification_threshold
        self.enable_tavily = enable_tavily
        self.max_search_results = max_search_results
        
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        
        if self.enable_tavily:
            try:
                self.tavily_search = TavilySearchResults(max_results=max_search_results)
            except Exception as e:
                print(f"Tavily initialization failed: {e}")
                self.enable_tavily = False
        
        # Comprehensive verification prompt that combines all checks
        self.comprehensive_verification_prompt = """You are an expert fact-checker and verification specialist. Your task is to comprehensively verify an answer in a single analysis.

ANALYZE THE ANSWER FOR:

1. **Factual Accuracy**: Are all claims supported by the provided sources?
2. **Source Attribution**: Are citations properly used and accurate?
3. **Logical Consistency**: Does the reasoning make sense and align with the query?
4. **Completeness**: Are there unsupported claims or information gaps?
5. **Citation Quality**: Do citations match source content accurately?
6. **Query Alignment**: Does the answer properly address the original question?

RESPOND WITH THIS EXACT JSON FORMAT:
{
    "verification_summary": {
        "is_valid": boolean,
        "overall_confidence": 0.0-1.0,
        "verification_method": "comprehensive_single_analysis"
    },
    "detailed_analysis": {
        "factual_accuracy": {
            "score": 0.0-1.0,
            "supported_claims": ["list of well-supported claims"],
            "unsupported_claims": ["list of claims without source support"],
            "missing_citations": ["facts that need citations"]
        },
        "source_attribution": {
            "score": 0.0-1.0,
            "proper_citations": ["correctly cited information"],
            "citation_errors": ["incorrect or missing citations"],
            "source_mismatches": ["citations that don't match source content"]
        },
        "logical_consistency": {
            "score": 0.0-1.0,
            "internal_consistency": "assessment of logical flow",
            "query_alignment": "how well answer addresses the query",
            "reasoning_quality": "assessment of logical reasoning"
        },
        "completeness": {
            "score": 0.0-1.0,
            "coverage_assessment": "how complete the answer is",
            "information_gaps": ["specific gaps or missing information"],
            "sufficient_sources": boolean
        }
    },
    "issues": {
        "critical_issues": ["list of major problems"],
        "minor_issues": ["list of minor problems"],
        "recommendations": ["specific actions to improve the answer"]
    },
    "research_needs": {
        "needs_additional_research": boolean,
        "search_queries": ["specific search queries to find missing information"],
        "research_priorities": ["what information is most critical to find"]
    }
}

IMPORTANT: 
- Base your analysis ONLY on the provided sources
- If information is insufficient, suggest specific search queries
- Be precise about what needs improvement
- Provide actionable recommendations"""

    def _extract_claims(self, answer: str) -> List[str]:
        """Extract factual claims from the answer."""
        sentences = re.split(r'[.!?]+', answer)
        claims = []
        
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) > 10 and not sentence.startswith(('However', 'Additionally', 'Furthermore')):
                clean_sentence = re.sub(r'\[\[\d+\]\]', '', sentence).strip()
                if clean_sentence:
                    claims.append(clean_sentence)
        
        return claims

    def _extract_citations(self, answer: str) -> List[int]:
        """Extract citation numbers from answer."""
        citations = re.findall(r'\[\[(\d+)\]\]', answer)
        return [int(c) for c in citations if c.isdigit()]

    def _format_sources(self, documents: List[Document]) -> str:
        """Format documents as numbered sources."""
        formatted_sources = []
        for i, doc in enumerate(documents, 1):
            source_info = f"Source {i}:"
            if "source_file" in doc.metadata:
                source_info += f" (from {doc.metadata['source_file']})"
            elif "url" in doc.metadata:
                source_info += f" (from {doc.metadata['url']})"
            
            formatted_sources.append(f"{source_info}\n{doc.page_content}\n")
        return "\n".join(formatted_sources)

    def _comprehensive_verify(
        self, 
        query: str, 
        answer: str, 
        documents: List[Document]
    ) -> Dict[str, Any]:
        """Comprehensive verification in a single OpenAI request."""
        
        sources_text = self._format_sources(documents)
        
        prompt = f"""Query: {query}

Answer to verify:
{answer}

Sources:
{sources_text}

Perform comprehensive verification analysis."""
        
        messages = [
            SystemMessage(content=self.comprehensive_verification_prompt),
            HumanMessage(content=prompt)
        ]
        
        try:
            response = self.llm.invoke(messages)
            result = json.loads(response.content)
            
            return result
            
        except (json.JSONDecodeError, Exception) as e:
            print(f"Comprehensive verification failed: {e}")
            # Fallback to basic verification
            return self._fallback_verification(query, answer, documents)

    def _fallback_verification(
        self, 
        query: str, 
        answer: str, 
        documents: List[Document]
    ) -> Dict[str, Any]:
        """Fallback verification when comprehensive verification fails."""
        return {
            "verification_summary": {
                "is_valid": False,
                "overall_confidence": 0.0,
                "verification_method": "fallback_basic"
            },
            "detailed_analysis": {
                "factual_accuracy": {"score": 0.0, "supported_claims": [], "unsupported_claims": [], "missing_citations": []},
                "source_attribution": {"score": 0.0, "proper_citations": [], "citation_errors": [], "source_mismatches": []},
                "logical_consistency": {"score": 0.0, "internal_consistency": "Verification failed", "query_alignment": "Unknown", "reasoning_quality": "Unknown"},
                "completeness": {"score": 0.0, "coverage_assessment": "Unknown", "information_gaps": [], "sufficient_sources": False}
            },
            "issues": {
                "critical_issues": ["Verification parsing failed"],
                "minor_issues": [],
                "recommendations": ["Retry verification or use basic checks"]
            },
            "research_needs": {
                "needs_additional_research": True,
                "search_queries": [query],
                "research_priorities": ["Verify answer accuracy"]
            }
        }

    def _search_additional_information(self, search_queries: List[str]) -> List[Document]:
        """Use Tavily to search for additional information."""
        if not self.enable_tavily or not search_queries:
            return []
        
        additional_docs = []
        
        for query in search_queries[:3]:  # Limit to 3 queries to avoid excessive API calls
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

    def verify(
        self,
        query: str,
        answer: str,
        documents: List[Document],
        reasoning: Optional[str] = None,
        stated_confidence: Optional[float] = None
    ) -> VerificationResult:
        """
        Comprehensive verification of generated answer in a single request.
        
        Args:
            query: Original query
            answer: Generated answer to verify
            documents: Source documents
            reasoning: Chain-of-thought reasoning (optional)
            stated_confidence: Confidence stated by generator
            
        Returns:
            VerificationResult with verification decision and details
        """
        
        if not answer.strip():
            return VerificationResult(
                is_valid=False,
                confidence=0.0,
                issues=["Empty answer provided"],
                recommendations=["Generate a non-empty answer"],
                verification_method="basic_check",
                detailed_analysis={},
                needs_additional_research=False,
                search_queries=[]
            )
        
        # Perform comprehensive verification in one request
        verification_result = self._comprehensive_verify(query, answer, documents)
        
        # Extract key information
        summary = verification_result.get("verification_summary", {})
        detailed = verification_result.get("detailed_analysis", {})
        issues = verification_result.get("issues", {})
        research = verification_result.get("research_needs", {})
        
        # Calculate overall confidence
        scores = [
            detailed.get("factual_accuracy", {}).get("score", 0.0),
            detailed.get("source_attribution", {}).get("score", 0.0),
            detailed.get("logical_consistency", {}).get("score", 0.0),
            detailed.get("completeness", {}).get("score", 0.0)
        ]
        
        overall_confidence = np.mean(scores) if scores else 0.0
        is_valid = overall_confidence >= self.verification_threshold
        
        # Combine all issues and recommendations
        all_issues = []
        all_recommendations = []
        
        if issues.get("critical_issues"):
            all_issues.extend(issues["critical_issues"])
        if issues.get("minor_issues"):
            all_issues.extend(issues["minor_issues"])
        if issues.get("recommendations"):
            all_recommendations.extend(issues["recommendations"])
        
        # Check if additional research is needed
        needs_research = research.get("needs_additional_research", False)
        search_queries = research.get("search_queries", [])
        
        return VerificationResult(
            is_valid=is_valid,
            confidence=overall_confidence,
            issues=all_issues,
            recommendations=all_recommendations,
            verification_method=summary.get("verification_method", "comprehensive_single_analysis"),
            detailed_analysis=verification_result,
            needs_additional_research=needs_research,
            search_queries=search_queries
        )

    def quick_verify(self, answer: str, documents: List[Document]) -> bool:
        """Quick verification for basic sanity checks."""
        if not answer.strip():
            return False
        
        refusal_phrases = ["I don't know", "I cannot answer", "insufficient information", "I don't have enough"]
        if any(phrase.lower() in answer.lower() for phrase in refusal_phrases):
            return len(documents) == 0
        
        if len(answer) < 20:
            return False
        
        if documents:
            citations = self._extract_citations(answer)
            return len(citations) > 0
        
        return True

    def get_additional_research_documents(self, search_queries: List[str]) -> List[Document]:
        """Get additional documents using Tavily search."""
        return self._search_additional_information(search_queries)


# Keep the original Verifier class for backward compatibility
class Verifier(OptimizedVerifier):
    """Backward compatibility wrapper for the original Verifier interface."""
    pass


# FastAPI microservice endpoint
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Optimized Verifier Service")

# Initialize verifier
verifier = OptimizedVerifier()

class VerificationRequest(BaseModel):
    query: str
    answer: str
    documents: List[Dict[str, Any]]
    reasoning: Optional[str] = None
    stated_confidence: Optional[float] = None
    quick_check: bool = False

class VerificationResponse(BaseModel):
    is_valid: bool
    confidence: float
    issues: List[str]
    recommendations: List[str]
    verification_method: str
    detailed_analysis: Dict[str, Any]
    needs_additional_research: bool
    search_queries: List[str]

@app.post("/verify", response_model=VerificationResponse)
async def verify_answer(request: VerificationRequest):
    """Verify generated answer for hallucinations and accuracy."""
    try:
        # Convert dict documents to Document objects
        documents = []
        for doc_dict in request.documents:
            doc = Document(
                page_content=doc_dict.get("content", ""),
                metadata=doc_dict.get("metadata", {})
            )
            documents.append(doc)
        
        if request.quick_check:
            # Quick verification
            is_valid = verifier.quick_verify(request.answer, documents)
            return VerificationResponse(
                is_valid=is_valid,
                confidence=0.8 if is_valid else 0.2,
                issues=[] if is_valid else ["Quick check failed"],
                recommendations=[] if is_valid else ["Perform full verification"],
                verification_method="quick_check",
                detailed_analysis={},
                needs_additional_research=False,
                search_queries=[]
            )
        
        # Full verification
        result = verifier.verify(
            request.query,
            request.answer,
            documents,
            request.reasoning,
            request.stated_confidence
        )
        
        return VerificationResponse(**result)
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "optimized_verifier"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8006)
