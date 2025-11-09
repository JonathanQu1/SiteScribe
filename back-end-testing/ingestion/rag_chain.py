import chromadb
from chromadb.config import Settings
from typing import Dict, List, Tuple
import logging
from dotenv import load_dotenv
import getpass
import os
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough

# Load environment variables
load_dotenv()

if not os.getenv("GOOGLE_API_KEY"):
    os.environ["GOOGLE_API_KEY"] = getpass.getpass("Provide your Google API Key")

class EnhancedRAGChain:
    def __init__(self, collection_name: str, chroma_db_path: str):
        """
        Initialize the EnhancedRAGChain with both querying and RAG capabilities.
        
        Args:
            collection_name: Name of the ChromaDB collection
            chroma_db_path: Path to the ChromaDB database
        """
        # Setup logging
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)
        
        # Initialize ChromaDB
        self.chroma_client = chromadb.PersistentClient(path=chroma_db_path)
        collections = self.chroma_client.list_collections()
        collection_name = collections[0] if collections else collection_name
        self.collection = self.chroma_client.get_collection(name=collection_name)
        
        # Initialize LLM and conversation tracking
        self.llm = ChatGoogleGenerativeAI(model="gemini-2.0-flash")
        self.conversation_history = []
        self.current_context = ""
        
        # Initialize prompts
        self._initialize_prompts()
        
        # Initialize chains
        self._initialize_chains()
    
    def _initialize_prompts(self):
        """Initialize the prompt templates for the RAG system."""
        self.context_eval_prompt = ChatPromptTemplate.from_messages([
            ("system", "You are a helpful assistant that determines if new context is needed to answer a follow-up question."),
            ("user", """
            Previous conversation and context:
            {history}
            
            Current context:
            {current_context}
            
            New question: {question}
            
            Respond with 'YES' if new context is needed to answer the question, or 'NO' if the current context is sufficient.
            """)
        ])
        
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", "You are a helpful assistant that answers questions based on the provided context. For follow-up questions, use the context from previous questions as well as new context."),
            ("user", """
            Answer the question based on the provided context and conversation history. If you cannot answer the question based on the context, say "I don't have enough information to answer that."

            Provide as much information as possible based on the context and conversation history.

            Previous conversation:
            {history}

            Current context:
            {context}

            Current question: {question}

            Answer the question and cite the sources used (including URLs).
            """)
        ])

    def _initialize_chains(self):
        """Initialize the LangChain chains."""
        self.context_eval_chain = (
            self.context_eval_prompt 
            | self.llm 
            | StrOutputParser()
        )
        
        self.main_chain = (
            RunnablePassthrough.assign(
                context=lambda x: x["context"],
                history=lambda _: self._get_conversation_history()
            ) 
            | self.prompt 
            | self.llm 
            | StrOutputParser()
        )

    def query(self, query_text: str, n_results: int = 3) -> Tuple[str, List[Dict[str, str]]]:
        """
        Query the ChromaDB collection and return relevant documents with their sources.
        
        Args:
            query_text: The query string
            n_results: Number of results to return
            
        Returns:
            Tuple containing:
                - Concatenated relevant text passages
                - List of source metadata (URLs and titles)
        """
        try:
            results = self.collection.query(
                query_texts=[query_text],
                n_results=n_results,
                include=['documents', 'metadatas']
            )
            
            documents = results.get('documents', [[]])[0]
            metadatas = results.get('metadatas', [[]])[0]
            
            combined_text = "\n\n".join(documents) if documents else "No relevant information found."
            
            sources = []
            for metadata in metadatas:
                if metadata:
                    sources.append({
                        "url": metadata.get("url", "No URL available"),
                        "title": metadata.get("title", "No title available")
                    })
            
            return combined_text, sources
            
        except Exception as e:
            self.logger.error(f"Error during query: {str(e)}")
            raise

    def _get_conversation_history(self):
        """Get formatted conversation history."""
        if not self.conversation_history:
            return "No previous conversation."
        return "\n".join(f"Q: {q}\nA: {a}" for q, a in self.conversation_history)
    
    def _needs_new_context(self, question: str) -> bool:
        """Determine if new context is needed for the question."""
        if not self.current_context:
            return True
            
        eval_response = self.context_eval_chain.invoke({
            "history": self._get_conversation_history(),
            "current_context": self.current_context,
            "question": question
        })
        
        return eval_response.strip().upper() == "YES"
    
    def _get_context(self, question: str) -> str:
        """Get context for the question using the query engine."""
        relevant_text, sources = self.query(question)
        
        context = relevant_text + "\n\nSources:\n"
        for source in sources:
            context += f"- {source['title']}: {source['url']}\n"
        
        return context
    
    def get_response(self, question: str) -> str:
        """
        Get a response to a question using the RAG system.
        
        Args:
            question: The user's question
            
        Returns:
            str: The generated response
        """
        if self._needs_new_context(question):
            self.current_context = self._get_context(question)
        
        response = self.main_chain.invoke({
            "question": question,
            "context": self.current_context
        })
        
        self.conversation_history.append((question, response))
        
        return response
