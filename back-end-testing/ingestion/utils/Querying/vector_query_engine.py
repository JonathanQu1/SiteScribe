import chromadb
from typing import Dict, List, Tuple
import logging
from chromadb.config import Settings
from dotenv import load_dotenv


class QueryEngine:
    def __init__(self, collection_name: str, chroma_db_path: str = "./chroma_db"):
        load_dotenv()
        """
        Initialize the QueryEngine.
        
        Args:
            collection_name: Name of the ChromaDB collection to query
            chroma_db_path: Path to the ChromaDB database
        """
        # Setup logging
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)
        
        # Initialize ChromaDB client
        self.chroma_client = chromadb.PersistentClient(path=chroma_db_path)
        self.collection = self.chroma_client.get_collection(name=collection_name)
        chroma_client = chromadb.Client(Settings(anonymized_telemetry=False))
        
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
            # Query the collection
            results = self.collection.query(
                query_texts=[query_text],
                n_results=n_results,
                include=['documents', 'metadatas']
            )
            
            # Extract documents and metadata
            documents = results.get('documents', [[]])[0]  # List of matching documents
            metadatas = results.get('metadatas', [[]])[0]  # List of metadata for matching documents
            
            # Combine the relevant text passages
            combined_text = "\n\n".join(documents) if documents else "No relevant information found."
            
            # Format source information
            sources = []
            for metadata in metadatas:
                if metadata:  # Check if metadata exists
                    sources.append({
                        "url": metadata.get("url", "No URL available"),
                        "title": metadata.get("title", "No title available")
                    })
            
            return combined_text, sources
            
        except Exception as e:
            self.logger.error(f"Error during query: {str(e)}")
            raise
