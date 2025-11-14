"""
Simple Chat Pipeline for Vector Database

This script provides an interactive chat interface to query your ChromaDB vector database.
It uses RAG (Retrieval-Augmented Generation) to answer questions based on your stored documents.

Usage:
    python chat_with_vectordb.py [--db-path <path>] [--collection-name <name>] [--n-results <n>]
"""

import os
import argparse
import logging
from typing import List, Dict, Optional
from pathlib import Path

import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class VectorDBChat:
    """Simple chat interface for querying ChromaDB vector database."""
    
    def __init__(
        self,
        db_path: str = "../DatabaseIngestion/chroma_db",
        collection_name: str = "markdown_documents",
        n_results: int = 5,
        api_key: Optional[str] = None
    ):
        """
        Initialize the chat interface.
        
        Args:
            db_path: Path to ChromaDB database
            collection_name: Name of the collection to query
            n_results: Number of results to retrieve per query
            api_key: Google API key (if not provided, will try to get from env vars)
        """
        self.db_path = db_path
        self.collection_name = collection_name
        self.n_results = n_results
        
        # Get API key from parameter or environment variable
        if api_key is None:
            api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        
        if not api_key:
            raise ValueError(
                "Google API key is required. Set GOOGLE_API_KEY or GEMINI_API_KEY environment variable, "
                "or pass api_key parameter."
            )
        
        # Initialize ChromaDB client
        self.client = chromadb.PersistentClient(
            path=db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Initialize embedding function (must match the one used during ingestion)
        self.embedding_function = embedding_functions.GoogleGenerativeAiEmbeddingFunction(
            api_key=api_key,
        )
        
        # Get collection
        try:
            self.collection = self.client.get_collection(
                name=collection_name,
                embedding_function=self.embedding_function
            )
            logger.info(f"Connected to collection '{collection_name}' at '{db_path}'")
        except Exception as e:
            logger.error(f"Failed to get collection '{collection_name}': {e}")
            logger.info("Available collections:")
            for col in self.client.list_collections():
                logger.info(f"  - {col.name}")
            raise
        
        # Initialize LLM for generating responses
        self.llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash-lite-preview-09-2025",
            temperature=0.7,
            google_api_key=api_key
        )
        
        # Initialize prompt template
        self.prompt_template = ChatPromptTemplate.from_messages([
            ("system", """You are a helpful assistant that answers questions based on the provided context from a knowledge base.
            
Use only the information provided in the context to answer questions. If the context doesn't contain enough information to answer the question, say so clearly.

When referencing information, you can mention the source URL if available in the context.

Be as detailed as possible."""),
            ("human", """Context from knowledge base:
{context}

Question: {question}

Answer:""")
        ])
        
        # Create the chain
        self.chain = self.prompt_template | self.llm | StrOutputParser()
        
        # Conversation history (optional, for context)
        self.conversation_history = []
    
    def query(self, question: str) -> Dict:
        """
        Query the vector database and generate a response.
        
        Args:
            question: The user's question
            
        Returns:
            Dictionary containing:
                - answer: Generated answer
                - sources: List of source metadata
                - retrieved_docs: Retrieved document chunks
        """
        try:
            # Query the vector database
            results = self.collection.query(
                query_texts=[question],
                n_results=self.n_results,
                include=['documents', 'metadatas', 'distances']
            )
            
            # Extract results
            documents = results.get('documents', [[]])[0]
            metadatas = results.get('metadatas', [[]])[0]
            distances = results.get('distances', [[]])[0]
            
            if not documents:
                return {
                    'answer': "I couldn't find any relevant information in the knowledge base to answer your question.",
                    'sources': [],
                    'retrieved_docs': []
                }
            
            # Combine retrieved documents as context
            context_parts = []
            for i, doc in enumerate(documents):
                metadata = metadatas[i] if i < len(metadatas) else {}
                title = metadata.get('title', 'Untitled')
                source_url = metadata.get('source_url', 'No URL')
                
                context_parts.append(f"[Source: {title} ({source_url})]\n{doc}")
            
            context = "\n\n---\n\n".join(context_parts)
            
            # Generate answer using LLM
            answer = self.chain.invoke({
                "context": context,
                "question": question
            })
            
            # Extract unique sources
            sources = []
            seen_urls = set()
            for metadata in metadatas:
                if metadata:
                    url = metadata.get('source_url', '')
                    title = metadata.get('title', 'Untitled')
                    if url and url not in seen_urls:
                        sources.append({
                            'title': title,
                            'url': url,
                            'date': metadata.get('date', 'Unknown')
                        })
                        seen_urls.add(url)
            
            return {
                'answer': answer,
                'sources': sources,
                'retrieved_docs': len(documents),
                'distances': distances[:3] if distances else []  # Show top 3 distances
            }
            
        except Exception as e:
            logger.error(f"Error during query: {e}")
            return {
                'answer': f"Sorry, I encountered an error: {str(e)}",
                'sources': [],
                'retrieved_docs': 0
            }
    
    def get_collection_info(self) -> Dict:
        """Get information about the collection."""
        count = self.collection.count()
        return {
            'collection_name': self.collection_name,
            'total_documents': count,
            'db_path': self.db_path
        }
    
    def chat_loop(self):
        """Run an interactive chat loop."""
        print("=" * 70)
        print("Vector Database Chat Interface")
        print("=" * 70)
        
        # Show collection info
        info = self.get_collection_info()
        print(f"\nCollection: {info['collection_name']}")
        print(f"Total documents: {info['total_documents']}")
        print(f"Database path: {info['db_path']}")
        print(f"Retrieving top {self.n_results} results per query")
        print("\nType 'quit', 'exit', or 'q' to end the conversation.")
        print("Type 'info' to see collection information.")
        print("=" * 70)
        print()
        
        while True:
            try:
                # Get user input
                question = input("You: ").strip()
                
                if not question:
                    continue
                
                # Handle special commands
                if question.lower() in ['quit', 'exit', 'q']:
                    print("\nGoodbye!")
                    break
                
                if question.lower() == 'info':
                    info = self.get_collection_info()
                    print(f"\nCollection: {info['collection_name']}")
                    print(f"Total documents: {info['total_documents']}")
                    print(f"Database path: {info['db_path']}\n")
                    continue
                
                # Query and get response
                print("\nThinking...")
                result = self.query(question)
                
                # Display answer
                print(f"\nAssistant: {result['answer']}\n")
                
                # Display sources
                if result['sources']:
                    print("Sources:")
                    for i, source in enumerate(result['sources'], 1):
                        print(f"  {i}. {source['title']}")
                        print(f"     {source['url']}")
                        if source.get('date'):
                            print(f"     Date: {source['date']}")
                    print()
                
                # Show retrieval stats
                if result.get('distances'):
                    print(f"Retrieved {result['retrieved_docs']} document(s)")
                    print(f"Top similarity scores: {[f'{d:.3f}' for d in result['distances'][:3]]}\n")
                
                print("-" * 70)
                print()
                
            except KeyboardInterrupt:
                print("\n\nGoodbye!")
                break
            except Exception as e:
                logger.error(f"Error in chat loop: {e}")
                print(f"\nError: {e}\n")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Interactive chat interface for ChromaDB vector database'
    )
    
    parser.add_argument(
        '--db-path',
        type=str,
        default='../DatabaseIngestion/chroma_db',
        help='Path to ChromaDB database (default: ../DatabaseIngestion/chroma_db)'
    )
    
    parser.add_argument(
        '--collection-name',
        type=str,
        default='markdown_documents',
        help='Name of the ChromaDB collection (default: markdown_documents)'
    )
    
    parser.add_argument(
        '--n-results',
        type=int,
        default=5,
        help='Number of results to retrieve per query (default: 5)'
    )
    
    parser.add_argument(
        '--api-key',
        type=str,
        default="AIzaSyA694QZVt3rIetDn5aNU0ixGMvTiKF2lr0",
        help='Google API key (default: from GOOGLE_API_KEY or GEMINI_API_KEY env var)'
    )
    
    args = parser.parse_args()
    
    # Resolve db_path to absolute path
    db_path = Path(args.db_path).resolve()
    
    try:
        # Initialize chat interface
        chat = VectorDBChat(
            db_path=str(db_path),
            collection_name=args.collection_name,
            n_results=args.n_results,
            api_key=args.api_key
        )
        
        # Start chat loop
        chat.chat_loop()
        
    except Exception as e:
        logger.error(f"Failed to initialize chat interface: {e}")
        return 1
    
    return 0


if __name__ == "__main__":
    exit(main())

