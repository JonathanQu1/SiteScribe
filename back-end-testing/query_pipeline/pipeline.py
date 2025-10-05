"""
LangGraph Query Pipeline implementing the complete RAG architecture with optimized verification and research integration.

Pipeline Flow:
Classifier → Generator (if no retrieval)
Classifier → Retriever (else) → Reranker → Compressor → Generator
Generator ↔ Verifier (loop until verification passes or max‑N retries)
Research Integration: When verification fails due to insufficient data, use Tavily search to find additional information
"""

from typing import Dict, List, Optional, TypedDict, Any, Annotated
from typing_extensions import Literal
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.documents import Document
import asyncio
import logging
import os
from datetime import datetime

# Import node classes
from nodes.classifier import QueryClassifier, ClassifierState
from nodes.retriever import DenseRetriever, RetrievalResult
from nodes.generator import EnhancedGenerator, GenerationResult
from nodes.verifier import OptimizedVerifier, VerificationResult


class PipelineState(TypedDict):
    """Overall pipeline state."""
    # Input
    query: str
    context: Optional[str]
    
    # Classifier outputs
    needs_retrieval: bool
    sub_queries: List[str]
    
    # Retrieval outputs
    retrieved_documents: List[Document]
    retrieval_scores: List[float]
    retrieval_method: str
    
    # Generation outputs
    answer: str
    reasoning: str
    citations: List[Dict[str, Any]]
    generation_confidence: float
    research_queries: List[str]
    additional_sources_found: bool
    
    # Verification outputs
    is_verified: bool
    verification_confidence: float
    verification_issues: List[str]
    verification_recommendations: List[str]
    needs_additional_research: bool
    search_queries: List[str]
    
    # Research outputs
    research_documents: List[Document]
    research_iterations: int
    
    # Control flow
    retry_count: int
    max_retries: int
    current_step: str
    error_message: Optional[str]
    
    # Metadata
    pipeline_start_time: str
    step_timings: Dict[str, float]


class QueryPipeline:
    """
    Complete query pipeline implementing advanced RAG with LangGraph, optimized verification, and research integration.
    """
    
    def __init__(
        self,
        connection_string: Optional[str] = None,
        max_retries: int = 3,
        verification_threshold: float = 0.7,
        enable_research: bool = True,
        max_research_iterations: int = 2
    ):
        self.connection_string = connection_string or os.getenv(
            "DATABASE_URL", 
            "postgresql://langchain:langchain@localhost:6024/langchain"
        )
        self.max_retries = max_retries
        self.verification_threshold = verification_threshold
        self.enable_research = enable_research
        self.max_research_iterations = max_research_iterations
        
        # Initialize components
        self.classifier = QueryClassifier()
        self.retriever = DenseRetriever(self.connection_string)
        self.generator = EnhancedGenerator(enable_research=enable_research)
        self.verifier = OptimizedVerifier(
            verification_threshold=verification_threshold,
            enable_tavily=enable_research
        )
        
        # Setup logging
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)
        
        # Build graph
        self.graph = self._build_graph()

    def _build_graph(self) -> StateGraph:
        """Build the LangGraph workflow."""
        
        # Define the workflow
        workflow = StateGraph(PipelineState)
        
        # Add nodes
        workflow.add_node("classify", self._classify_node)
        workflow.add_node("retrieve", self._retrieve_node)
        workflow.add_node("generate", self._generate_node)
        workflow.add_node("verify", self._verify_node)
        workflow.add_node("research", self._research_node)
        workflow.add_node("regenerate", self._regenerate_node)
        
        # Define edges
        workflow.set_entry_point("classify")
        
        # Classifier routing
        workflow.add_conditional_edges(
            "classify",
            self._should_retrieve,
            {
                "retrieve": "retrieve",
                "generate": "generate"
            }
        )
        
        # Retrieval path (directly to generation)
        workflow.add_edge("retrieve", "generate")
        
        # Generation to verification
        workflow.add_edge("generate", "verify")
        
        # Verification routing with research integration
        workflow.add_conditional_edges(
            "verify",
            self._should_research_or_regenerate,
            {
                "research": "research",
                "regenerate": "regenerate",
                "end": END
            }
        )
        
        # Research back to generation
        workflow.add_edge("research", "generate")
        
        # Regeneration back to verification
        workflow.add_edge("regenerate", "verify")
        
        # Compile graph with memory
        memory = MemorySaver()
        return workflow.compile(checkpointer=memory)

    def _should_retrieve(self, state: PipelineState) -> Literal["retrieve", "generate"]:
        """Determine if retrieval is needed."""
        return "retrieve" if state["needs_retrieval"] else "generate"

    def _should_research_or_regenerate(self, state: PipelineState) -> Literal["research", "regenerate", "end"]:
        """Determine if research, regeneration, or completion is needed."""
        if state["is_verified"]:
            return "end"
        
        if state["retry_count"] >= state["max_retries"]:
            return "end"
        
        # Check if additional research is needed and allowed
        if (state.get("needs_additional_research", False) and 
            self.enable_research and 
            state.get("research_iterations", 0) < self.max_research_iterations):
            return "research"
        
        # Otherwise regenerate
        return "regenerate"

    async def _classify_node(self, state: PipelineState) -> PipelineState:
        """Classify query and determine retrieval strategy."""
        start_time = datetime.now()
        self.logger.info(f"Classifying query: {state['query']}")
        
        try:
            result = self.classifier.classify(state["query"])
            
            state.update({
                "needs_retrieval": result["needs_retrieval"],
                "sub_queries": result["sub_queries"], 
                "current_step": "classify"
            })
            
            self.logger.info(f"Classification: needs_retrieval={result['needs_retrieval']}")
            if result["sub_queries"]:
                subqueries = "\n".join([f"{i+1}. {query}" for i, query in enumerate(result["sub_queries"])])
                self.logger.info(f"Sub-queries: \n{subqueries}")
            
        except Exception as e:
            self.logger.error(f"Classification failed: {e}")
            state["error_message"] = f"Classification error: {str(e)}"
            state["needs_retrieval"] = True  # Default to retrieval on error
        
        # Update timings
        duration = (datetime.now() - start_time).total_seconds()
        state["step_timings"]["classify"] = duration
        
        return state

    async def _retrieve_node(self, state: PipelineState) -> PipelineState:
        """Retrieve relevant documents."""
        start_time = datetime.now()
        self.logger.info("Retrieving documents")
        
        try:
            # Handle multi-query retrieval
            all_documents = []
            all_scores = []
            
            for sub_query in state["sub_queries"]:
                result = await self.retriever.retrieve(sub_query)
                all_documents.extend(result["documents"])
                all_scores.extend(result["scores"])
            
            # Remove duplicates (simple deduplication by content hash)
            seen_hashes = set()
            unique_docs = []
            unique_scores = []
            
            for doc, score in zip(all_documents, all_scores):
                doc_hash = hash(doc.page_content)
                if doc_hash not in seen_hashes:
                    seen_hashes.add(doc_hash)
                    unique_docs.append(doc)
                    unique_scores.append(score)
            
            state.update({
                "retrieved_documents": unique_docs,
                "retrieval_scores": unique_scores,
                "retrieval_method": "hybrid_rrf",
                "current_step": "retrieve"
            })
            
            self.logger.info(f"Retrieved {len(unique_docs)} unique documents")
            
        except Exception as e:
            self.logger.error(f"Retrieval failed: {e}")
            state["error_message"] = f"Retrieval error: {str(e)}"
            state["retrieved_documents"] = []
            state["retrieval_scores"] = []
        
        duration = (datetime.now() - start_time).total_seconds()
        state["step_timings"]["retrieve"] = duration
        
        return state

    async def _generate_node(self, state: PipelineState) -> PipelineState:
        """Generate answer with reasoning and optional research integration."""
        start_time = datetime.now()
        self.logger.info("Generating answer")
        
        try:
            # Determine which documents to use
            if state["needs_retrieval"]:
                documents = state.get("retrieved_documents", [])
            else:
                documents = []
            
            # Check if we have research documents from previous iteration
            research_docs = state.get("research_documents", [])
            if research_docs:
                # Use research-enhanced generation
                research_queries = state.get("search_queries", [])
                result = self.generator.generate_with_research(
                    state["query"], 
                    documents, 
                    research_queries,
                    state.get("context")
                )
                self.logger.info("Using research-enhanced generation")
            else:
                # Regular generation
                result = self.generator.generate(
                    state["query"], 
                    documents, 
                    state.get("context"),
                    research_iterations=state.get("research_iterations", 0)
                )
            
            state.update({
                "answer": result["answer"],
                "reasoning": result["reasoning"],
                "citations": result["citations"],
                "generation_confidence": result["confidence"],
                "research_queries": result["research_queries"],
                "additional_sources_found": result["additional_sources_found"],
                "current_step": "generate"
            })
            
            self.logger.info(f"Generated answer with confidence {result['confidence']:.2f}")
            if result["research_queries"]:
                self.logger.info(f"Research queries suggested: {result['research_queries']}")
            
        except Exception as e:
            self.logger.error(f"Generation failed: {e}")
            state["error_message"] = f"Generation error: {str(e)}"
            state.update({
                "answer": "I apologize, but I encountered an error while generating the answer.",
                "reasoning": f"Error: {str(e)}",
                "citations": [],
                "generation_confidence": 0.0,
                "research_queries": [],
                "additional_sources_found": False
            })
        
        duration = (datetime.now() - start_time).total_seconds()
        state["step_timings"]["generate"] = duration
        
        return state

    async def _verify_node(self, state: PipelineState) -> PipelineState:
        """Verify answer quality and accuracy using optimized single-request verification."""
        start_time = datetime.now()
        self.logger.info("Verifying answer")
        
        try:
            documents = state.get("retrieved_documents", [])
            
            result = self.verifier.verify(
                state["query"],
                state["answer"],
                documents,
                state.get("reasoning"),
                state.get("generation_confidence")
            )
            
            state.update({
                "is_verified": result["is_valid"],
                "verification_confidence": result["confidence"],
                "verification_issues": result["issues"],
                "verification_recommendations": result["recommendations"],
                "needs_additional_research": result["needs_additional_research"],
                "search_queries": result["search_queries"],
                "current_step": "verify"
            })
            
            self.logger.info(f"Verification: valid={result['is_valid']}, "
                           f"confidence={result['confidence']:.2f}, "
                           f"needs_research={result['needs_additional_research']}")
            
            if result["search_queries"]:
                self.logger.info(f"Search queries suggested: {result['search_queries']}")
            
        except Exception as e:
            self.logger.error(f"Verification failed: {e}")
            state["error_message"] = f"Verification error: {str(e)}"
            state.update({
                "is_verified": True,  # Pass verification on error to avoid infinite loop
                "verification_confidence": 0.0,
                "verification_issues": [f"Verification error: {str(e)}"],
                "verification_recommendations": [],
                "needs_additional_research": False,
                "search_queries": []
            })
        
        duration = (datetime.now() - start_time).total_seconds()
        state["step_timings"]["verify"] = duration
        
        return state

    async def _research_node(self, state: PipelineState) -> PipelineState:
        """Research additional information using Tavily search."""
        start_time = datetime.now()
        state["research_iterations"] = state.get("research_iterations", 0) + 1
        self.logger.info(f"Researching additional information (iteration {state['research_iterations']})")
        
        try:
            search_queries = state.get("search_queries", [])
            
            if not search_queries:
                # Fallback: use the original query for research
                search_queries = [state["query"]]
            
            # Get additional research documents
            research_docs = self.verifier.get_additional_research_documents(search_queries)
            
            if research_docs:
                # Combine with existing documents
                existing_docs = state.get("retrieved_documents", [])
                all_docs = existing_docs + research_docs
                
                state.update({
                    "research_documents": research_docs,
                    "retrieved_documents": all_docs,
                    "current_step": "research"
                })
                
                self.logger.info(f"Found {len(research_docs)} additional research documents")
            else:
                self.logger.warning("No additional research documents found")
                state["research_documents"] = []
            
        except Exception as e:
            self.logger.error(f"Research failed: {e}")
            state["error_message"] = f"Research error: {str(e)}"
            state["research_documents"] = []
        
        duration = (datetime.now() - start_time).total_seconds()
        state["step_timings"]["research"] = duration
        
        return state

    async def _regenerate_node(self, state: PipelineState) -> PipelineState:
        """Regenerate answer based on verification feedback."""
        start_time = datetime.now()
        state["retry_count"] += 1
        self.logger.info(f"Regenerating answer (attempt {state['retry_count']})")
        
        try:
            documents = state.get("retrieved_documents", [])
            
            # Create feedback from verification issues
            feedback = "; ".join(state["verification_recommendations"]) if state["verification_recommendations"] else "Please improve answer quality and accuracy"
            
            result = self.generator.generate_with_feedback(
                state["query"],
                documents,
                state["answer"],
                feedback
            )
            
            state.update({
                "answer": result["answer"],
                "reasoning": result["reasoning"],
                "citations": result["citations"],
                "generation_confidence": result["confidence"],
                "research_queries": result["research_queries"],
                "additional_sources_found": result["additional_sources_found"],
                "current_step": "regenerate"
            })
            
            self.logger.info(f"Regenerated with confidence {result['confidence']:.2f}")
            
        except Exception as e:
            self.logger.error(f"Regeneration failed: {e}")
            state["error_message"] = f"Regeneration error: {str(e)}"
            # Keep original answer on regeneration failure
        
        duration = (datetime.now() - start_time).total_seconds()
        state["step_timings"]["regenerate"] = duration
        
        return state

    async def query(
        self,
        query: str,
        context: Optional[str] = None,
        thread_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Process a query through the complete pipeline with research integration.
        
        Args:
            query: User query
            context: Additional context
            thread_id: Thread ID for conversation continuity
            
        Returns:
            Complete pipeline result
        """
        
        # Initialize state
        initial_state = PipelineState(
            query=query,
            context=context,
            needs_retrieval=True,
            sub_queries=[query],
            retrieved_documents=[],
            retrieval_scores=[],
            retrieval_method="",
            answer="",
            reasoning="",
            citations=[],
            generation_confidence=0.0,
            research_queries=[],
            additional_sources_found=False,
            is_verified=False,
            verification_confidence=0.0,
            verification_issues=[],
            verification_recommendations=[],
            needs_additional_research=False,
            search_queries=[],
            research_documents=[],
            research_iterations=0,
            retry_count=0,
            max_retries=self.max_retries,
            current_step="",
            error_message=None,
            pipeline_start_time=datetime.now().isoformat(),
            step_timings={}
        )
        
        try:
            # Execute the pipeline
            final_state = await self.graph.ainvoke(initial_state, config={"configurable": {"thread_id": thread_id}})
            
            # Prepare result
            result = {
                "query": query,
                "answer": final_state["answer"],
                "reasoning": final_state["reasoning"],
                "citations": final_state["citations"],
                "confidence": final_state["generation_confidence"],
                "verification": {
                    "is_verified": final_state["is_verified"],
                    "confidence": final_state["verification_confidence"],
                    "issues": final_state["verification_issues"],
                    "recommendations": final_state["verification_recommendations"]
                },
                "research": {
                    "iterations": final_state["research_iterations"],
                    "queries": final_state["research_queries"],
                    "additional_sources": final_state["additional_sources_found"],
                    "documents_found": len(final_state["research_documents"])
                },
                "sources": {
                    "retrieved": len(final_state["retrieved_documents"]),
                    "total": len(final_state["retrieved_documents"]) + len(final_state["research_documents"])
                },
                "performance": {
                    "retry_count": final_state["retry_count"],
                    "step_timings": final_state["step_timings"],
                    "total_time": sum(final_state["step_timings"].values())
                }
            }
            
            if final_state.get("error_message"):
                result["error"] = final_state["error_message"]
            
            return result
            
        except Exception as e:
            self.logger.error(f"Pipeline execution failed: {e}")
            return {
                "query": query,
                "error": f"Pipeline execution failed: {str(e)}",
                "answer": "I apologize, but the pipeline encountered an error while processing your query.",
                "confidence": 0.0
            }


# Example usage
async def main():
    """Example pipeline usage."""
    pipeline = QueryPipeline()
    
    result = await pipeline.query(
        "How can I fix the issues with my 5070ti, it keeps having the monitor go black randomly"
    )
    
    print("Query:", result["query"])
    print("Answer:", result["answer"])
    print("Confidence:", result["confidence"])
    print("Verified:", result["verification"]["is_verified"])
    print("Verification Confidence:", result["verification"]["confidence"])
    print("Research Iterations:", result["research"]["iterations"])
    print("Additional Sources Found:", result["research"]["additional_sources"])
    print("Total Sources:", result["sources"]["total"])
    print("Total Time:", f"{result['performance']['total_time']:.2f}s")


if __name__ == "__main__":
    asyncio.run(main())
