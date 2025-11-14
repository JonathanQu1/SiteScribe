"""
ChromaDB Ingestion Script for Markdown Files

This script processes markdown files and stores them in ChromaDB vector database.
Each entry contains:
- Source URL
- Date (file modification date or ingestion date)
- Title
- Optional summary
- Additional metadata for traceability

Usage:
    python ingest_to_chromadb.py --markdown-dir <path> --db-path <path> [--generate-summaries]
"""

import os
import re
import json
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class MarkdownParser:
    """Parse markdown files to extract metadata and content."""
    
    @staticmethod
    def extract_metadata(markdown_content: str, file_path: str) -> Dict[str, str]:
        """
        Extract metadata from markdown file.
        
        Expected format:
        # Title
        
        **URL:** https://example.com/page
        
        ---
        
        Content...
        """
        metadata = {
            'file_path': file_path,
            'title': '',
            'source_url': '',
            'content': ''
        }
        
        lines = markdown_content.split('\n')
        
        # Extract title (first H1)
        if lines and lines[0].startswith('#'):
            metadata['title'] = lines[0].lstrip('#').strip()
        
        # Extract URL
        url_pattern = r'\*\*URL:\*\*\s*(.+)'
        
        for line in lines:
            url_match = re.search(url_pattern, line)
            if url_match:
                metadata['source_url'] = url_match.group(1).strip()
                break
        
        # Extract content (everything after the separator ---)
        separator_idx = -1
        for i, line in enumerate(lines):
            if line.strip() == '---':
                separator_idx = i
                break
        
        if separator_idx >= 0:
            content_lines = lines[separator_idx + 1:]
            metadata['content'] = '\n'.join(content_lines).strip()
        else:
            # If no separator, use all content after metadata
            metadata['content'] = markdown_content
        
        return metadata
    
    @staticmethod
    def chunk_content(content: str, chunk_size: int = 1000, chunk_overlap: int = 200) -> List[str]:
        """
        Split content into chunks for vector storage.
        
        Args:
            content: The content to chunk
            chunk_size: Maximum characters per chunk
            chunk_overlap: Overlap between chunks
        
        Returns:
            List of content chunks
        """
        if len(content) <= chunk_size:
            return [content]
        
        chunks = []
        start = 0
        
        while start < len(content):
            end = start + chunk_size
            
            # Try to break at sentence boundary
            if end < len(content):
                # Look for sentence endings
                for i in range(end, max(start, end - 200), -1):
                    if content[i] in '.!?\n':
                        end = i + 1
                        break
            
            chunk = content[start:end].strip()
            if chunk:
                chunks.append(chunk)
            
            # Move start forward with overlap
            start = end - chunk_overlap
        
        return chunks


class ChromaDBIngester:
    """Handle ingestion of markdown files into ChromaDB."""
    
    def __init__(
        self,
        db_path: str = "./chroma_db",
        collection_name: str = "markdown_documents",
        api_key: Optional[str] = None
    ):
        """
        Initialize ChromaDB ingester.
        
        Args:
            db_path: Path to ChromaDB database
            collection_name: Name of the collection
            api_key: Google API key (if not provided, will try to get from GOOGLE_API_KEY or GEMINI_API_KEY env var)
        """
        self.db_path = db_path
        self.collection_name = collection_name
        
        # Initialize ChromaDB client
        self.client = chromadb.PersistentClient(
            path=db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Get API key from parameter or environment variable
        if api_key is None:
            api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        
        if not api_key:
            raise ValueError(
                "Google API key is required. Set GOOGLE_API_KEY or GEMINI_API_KEY environment variable, "
                "or pass api_key parameter."
            )
        
        # Initialize Google Generative AI embedding function
        self.embedding_function = embedding_functions.GoogleGenerativeAiEmbeddingFunction(
            api_key=api_key,
        )
        
        # Get or create collection
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_function,
            metadata={"description": "Markdown documents with source URLs, dates, titles, and summaries"}
        )
        
        logger.info(f"Initialized ChromaDB collection '{collection_name}' at '{db_path}'")
    
    def generate_summary(self, content: str, max_length: int = 200) -> str:
        """
        Generate a summary of the content.
        
        This is a simple extractive summary. For better results, consider using
        an LLM-based summarization approach.
        
        Args:
            content: Content to summarize
            max_length: Maximum length of summary
        
        Returns:
            Summary string
        """
        # Simple extractive summary: take first few sentences
        sentences = re.split(r'[.!?]\s+', content)
        summary = ''
        
        for sentence in sentences:
            if len(summary) + len(sentence) < max_length:
                summary += sentence + '. '
            else:
                break
        
        return summary.strip() or content[:max_length] + "..."
    
    def ingest_file(
        self,
        file_path: str,
        generate_summary: bool = False,
        chunk_size: Optional[int] = None,
        chunk_overlap: int = 200
    ) -> Tuple[int, Dict]:
        """
        Ingest a single markdown file into ChromaDB.
        
        Args:
            file_path: Path to markdown file
            generate_summary: Whether to generate summaries
            chunk_size: Size of content chunks (None or 0 to disable chunking)
            chunk_overlap: Overlap between chunks (ignored if chunking disabled)
        
        Returns:
            Tuple of (number of chunks added, statistics dict)
        """
        try:
            # Read file
            with open(file_path, 'r', encoding='utf-8') as f:
                markdown_content = f.read()
            
            # Parse metadata
            parser = MarkdownParser()
            metadata = parser.extract_metadata(markdown_content, file_path)
            
            # Get file modification date
            file_stat = os.stat(file_path)
            file_date = datetime.fromtimestamp(file_stat.st_mtime).isoformat()
            
            # Generate summary if requested
            document_summary = ""
            if generate_summary:
                document_summary = self.generate_summary(metadata['content'])
            
            # Chunk content if chunking is enabled
            if chunk_size and chunk_size > 0:
                chunks = parser.chunk_content(
                    metadata['content'],
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap
                )
            else:
                # No chunking - store entire document as single entry
                chunks = [metadata['content']] if metadata['content'] else []
            
            if not chunks:
                logger.warning(f"No content found in {file_path}")
                return 0, {'status': 'skipped', 'reason': 'no_content'}
            
            # Prepare documents for ingestion
            ids = []
            documents = []
            metadatas = []
            
            for i, chunk in enumerate(chunks):
                # Create unique ID
                if len(chunks) == 1:
                    # Single document - use file stem as ID
                    chunk_id = Path(file_path).stem
                else:
                    # Multiple chunks - append index
                    chunk_id = f"{Path(file_path).stem}_{i}"
                
                # Prepare metadata
                chunk_metadata = {
                    'source_url': metadata['source_url'],
                    'date': file_date,
                    'title': metadata['title'],
                    'summary': document_summary if i == 0 else '',  # Summary only on first chunk
                    'file_path': file_path,
                    'content_length': str(len(chunk))
                }
                
                # Add chunking metadata only if chunking is enabled
                if chunk_size and chunk_size > 0 and len(chunks) > 1:
                    chunk_metadata['chunk_index'] = str(i)
                    chunk_metadata['total_chunks'] = str(len(chunks))
                
                ids.append(chunk_id)
                documents.append(chunk)
                metadatas.append(chunk_metadata)
            
            # Add to collection (ChromaDB is thread-safe)
            self.collection.add(
                ids=ids,
                documents=documents,
                metadatas=metadatas
            )
            
            stats = {
                'status': 'success',
                'chunks': len(chunks),
                'title': metadata['title'],
                'source_url': metadata['source_url']
            }
            
            logger.info(f"Ingested {len(chunks)} {'chunk' if len(chunks) > 1 else 'document'} from {file_path}")
            return len(chunks), stats
            
        except Exception as e:
            logger.error(f"Error ingesting {file_path}: {str(e)}")
            return 0, {'status': 'error', 'error': str(e)}
    
    def ingest_directory(
        self,
        markdown_dir: str,
        generate_summary: bool = False,
        chunk_size: Optional[int] = None,
        chunk_overlap: int = 200,
        recursive: bool = True,
        max_workers: int = 4
    ) -> Dict:
        """
        Ingest all markdown files from a directory.
        
        Args:
            markdown_dir: Directory containing markdown files
            generate_summary: Whether to generate summaries
            chunk_size: Size of content chunks (None or 0 to disable chunking)
            chunk_overlap: Overlap between chunks (ignored if chunking disabled)
            recursive: Whether to search recursively
            max_workers: Number of parallel workers (default: 4)
        
        Returns:
            Statistics dictionary
        """
        markdown_dir = Path(markdown_dir)
        
        if not markdown_dir.exists():
            raise ValueError(f"Directory does not exist: {markdown_dir}")
        
        # Find all markdown files
        pattern = "**/*.md" if recursive else "*.md"
        markdown_files = list(markdown_dir.glob(pattern))
        
        logger.info(f"Found {len(markdown_files)} markdown files in {markdown_dir}")
        logger.info(f"Using {max_workers} parallel workers")
        if chunk_size is None or chunk_size == 0:
            logger.info("Chunking disabled - storing complete documents")
        
        stats = {
            'total_files': len(markdown_files),
            'successful': 0,
            'failed': 0,
            'skipped': 0,
            'total_chunks': 0,
            'errors': []
        }
        
        # Process files in parallel
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_file = {
                executor.submit(
                    self.ingest_file,
                    str(file_path),
                    generate_summary,
                    chunk_size,
                    chunk_overlap
                ): file_path
                for file_path in markdown_files
            }
            
            # Process completed tasks
            completed = 0
            for future in as_completed(future_to_file):
                file_path = future_to_file[future]
                completed += 1
                
                try:
                    chunks_added, file_stats = future.result()
                    
                    logger.info(f"Completed [{completed}/{len(markdown_files)}]: {file_path.name}")
                    
                    if file_stats['status'] == 'success':
                        stats['successful'] += 1
                        stats['total_chunks'] += chunks_added
                    elif file_stats['status'] == 'skipped':
                        stats['skipped'] += 1
                    else:
                        stats['failed'] += 1
                        stats['errors'].append({
                            'file': str(file_path),
                            'error': file_stats.get('error', 'Unknown error')
                        })
                except Exception as e:
                    stats['failed'] += 1
                    stats['errors'].append({
                        'file': str(file_path),
                        'error': str(e)
                    })
                    logger.error(f"Unexpected error processing {file_path.name}: {str(e)}")
        
        logger.info("=" * 60)
        logger.info("INGESTION COMPLETE")
        logger.info("=" * 60)
        logger.info(f"Total files processed: {stats['total_files']}")
        logger.info(f"Successful: {stats['successful']}")
        logger.info(f"Failed: {stats['failed']}")
        logger.info(f"Skipped: {stats['skipped']}")
        logger.info(f"Total {'chunks' if chunk_size and chunk_size > 0 else 'documents'} created: {stats['total_chunks']}")
        
        if stats['errors']:
            logger.warning(f"Errors encountered: {len(stats['errors'])}")
            for error in stats['errors'][:5]:  # Show first 5 errors
                logger.warning(f"  - {error['file']}: {error['error']}")
        
        return stats
    
    def get_collection_info(self) -> Dict:
        """Get information about the collection."""
        count = self.collection.count()
        return {
            'collection_name': self.collection_name,
            'total_documents': count,
            'db_path': self.db_path
        }
    
    def delete_by_url(self, source_url: str) -> int:
        """
        Delete all documents with a specific source_url.
        
        Args:
            source_url: The source URL to delete
            
        Returns:
            Number of documents deleted
        """
        try:
            # Get all documents with this source_url
            results = self.collection.get(
                where={"source_url": source_url}
            )
            
            if not results['ids']:
                logger.info(f"No documents found with source_url: {source_url}")
                return 0
            
            # Delete by IDs
            self.collection.delete(ids=results['ids'])
            deleted_count = len(results['ids'])
            logger.info(f"Deleted {deleted_count} document(s) with source_url: {source_url}")
            return deleted_count
            
        except Exception as e:
            logger.error(f"Error deleting documents by URL {source_url}: {str(e)}")
            raise
    
    def delete_by_url_prefix(self, url_prefix: str) -> int:
        """
        Delete all documents whose source_url starts with the given prefix.
        Useful for deleting folders (all pages under a path).
        
        Args:
            url_prefix: URL prefix to match (e.g., "https://example.com/docs/")
            
        Returns:
            Number of documents deleted
        """
        try:
            # ChromaDB doesn't support prefix matching directly in where clause,
            # so we need to get all documents and filter
            all_results = self.collection.get()
            
            if not all_results['ids']:
                logger.info("No documents found in collection")
                return 0
            
            # Filter by URL prefix
            ids_to_delete = []
            for i, metadata in enumerate(all_results['metadatas']):
                source_url = metadata.get('source_url', '')
                if source_url.startswith(url_prefix):
                    ids_to_delete.append(all_results['ids'][i])
            
            if not ids_to_delete:
                logger.info(f"No documents found with URL prefix: {url_prefix}")
                return 0
            
            # Delete by IDs
            self.collection.delete(ids=ids_to_delete)
            deleted_count = len(ids_to_delete)
            logger.info(f"Deleted {deleted_count} document(s) with URL prefix: {url_prefix}")
            return deleted_count
            
        except Exception as e:
            logger.error(f"Error deleting documents by URL prefix {url_prefix}: {str(e)}")
            raise


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Ingest markdown files into ChromaDB vector database'
    )
    
    parser.add_argument(
        '--markdown-dir',
        type=str,
        required=True,
        help='Directory containing markdown files to ingest'
    )
    
    parser.add_argument(
        '--db-path',
        type=str,
        default='./chroma_db',
        help='Path to ChromaDB database (default: ./chroma_db)'
    )
    
    parser.add_argument(
        '--collection-name',
        type=str,
        default='markdown_documents',
        help='Name of the ChromaDB collection (default: markdown_documents)'
    )
    
    parser.add_argument(
        '--generate-summaries',
        action='store_true',
        help='Generate summaries for documents (adds to metadata)'
    )
    
    parser.add_argument(
        '--chunk-size',
        type=int,
        default=None,
        help='Size of content chunks in characters. Default: None (no chunking - stores complete documents). Set a value > 0 to enable chunking.'
    )
    
    parser.add_argument(
        '--chunk-overlap',
        type=int,
        default=200,
        help='Overlap between chunks in characters (default: 200, ignored if chunking disabled)'
    )
    
    parser.add_argument(
        '--no-chunking',
        action='store_true',
        help='Explicitly disable chunking (this is the default behavior - flag provided for clarity)'
    )
    
    parser.add_argument(
        '--max-workers',
        type=int,
        default=4,
        help='Number of parallel workers for processing files (default: 4)'
    )
    
    parser.add_argument(
        '--embedding-model',
        type=str,
        default='models/embedding-001',
        help='Google embedding model to use (default: models/embedding-001)'
    )
    
    parser.add_argument(
        '--api-key',
        type=str,
        default=None,
        help='Google API key (default: from GOOGLE_API_KEY or GEMINI_API_KEY env var)'
    )
    
    parser.add_argument(
        '--no-recursive',
        action='store_true',
        help='Do not search recursively for markdown files'
    )
    
    args = parser.parse_args()
    
    # Determine chunk size - disable if --no-chunking is set or chunk_size is 0
    chunk_size = None if args.no_chunking or (args.chunk_size is not None and args.chunk_size == 0) else args.chunk_size
    
    # Initialize ingester
    ingester = ChromaDBIngester(
        db_path=args.db_path,
        collection_name=args.collection_name,
        api_key=args.api_key
    )
    
    # Show collection info before ingestion
    info = ingester.get_collection_info()
    logger.info(f"Collection info: {info}")
    
    # Ingest files
    stats = ingester.ingest_directory(
        markdown_dir=args.markdown_dir,
        generate_summary=args.generate_summaries,
        chunk_size=chunk_size,
        chunk_overlap=args.chunk_overlap,
        recursive=not args.no_recursive,
        max_workers=args.max_workers
    )
    
    # Show final collection info
    final_info = ingester.get_collection_info()
    logger.info(f"Final collection info: {final_info}")


if __name__ == "__main__":
    main()

