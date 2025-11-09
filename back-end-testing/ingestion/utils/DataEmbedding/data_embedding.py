import os
import chromadb
from chromadb.config import Settings
from curl_cffi import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse
import logging
from typing import List, Dict
import asyncio
from curl_cffi.requests import AsyncSession
import json
import hashlib
import aiofiles

class DataEmbedder:
    def __init__(self, links_file: str, raw_data_dir: str, chroma_db_dir: str, collection_name: str):
        """
        Initialize the DataEmbedder class.
        
        Args:
            links_file: Path to the file containing URLs
            raw_data_dir: Directory where raw data should be saved
            chroma_db_dir: Directory where ChromaDB should store its data
        """
        self.links_file = links_file
        self.raw_data_dir = raw_data_dir
        self.chroma_db_dir = chroma_db_dir
        
        # Initialize Chroma with persistence using provided directory
        self.chroma_client = chromadb.PersistentClient(path=chroma_db_dir)
        
        # Create collection based on domain name
        self.collection = self.chroma_client.get_or_create_collection(name=collection_name)
        
        # Setup logging
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)
        
        # Setup async session
        self.session = AsyncSession()
        self.request_options = {
            "impersonate": "chrome110",
            "timeout": 30
        }

    def get_safe_filename(self, url: str) -> str:
        """
        Create a safe filename from URL.
        """
        # Create a hash of the URL to ensure unique filenames
        url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
        
        # Get the last part of the URL path
        path = urlparse(url).path
        filename = os.path.basename(path)
        
        # If filename is empty, use the domain name
        if not filename:
            filename = urlparse(url).netloc.replace('.', '_')
        
        # Remove any unsafe characters and add the hash
        safe_filename = f"{url_hash}_{filename}"
        safe_filename = ''.join(c for c in safe_filename if c.isalnum() or c in '._-')
        
        return f"{safe_filename}.json"

    async def save_raw_content(self, content_dict: Dict[str, str]):
        """
        Save raw content to a JSON file.
        """
        filename = self.get_safe_filename(content_dict["url"])
        filepath = os.path.join(self.raw_data_dir, filename)
        
        async with aiofiles.open(filepath, 'w', encoding='utf-8') as f:
            await f.write(json.dumps(content_dict, indent=2, ensure_ascii=False))

    async def fetch_url_content(self, url: str) -> Dict[str, str]:
        """
        Fetch content from a URL and extract relevant information.
        
        Args:
            url: URL to fetch
            
        Returns:
            Dictionary containing extracted text and metadata
        """
        try:
            response = await self.session.get(url, **self.request_options)
            
            if response.status_code != 200:
                self.logger.warning(f"Failed to fetch {url}: Status code {response.status_code}")
                return None

            content_type = response.headers.get('content-type', '').lower()
            if 'text/html' not in content_type:
                self.logger.warning(f"Skipping non-HTML content: {url}")
                return None

            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract title
            title = soup.title.string if soup.title else ""
            
            # Extract main content (remove scripts, styles, and navigation)
            for tag in soup(['script', 'style', 'nav', 'header', 'footer']):
                tag.decompose()
            
            # Get text content
            text_content = soup.get_text(separator=' ', strip=True)
            
            content_dict = {
                "url": url,
                "title": title,
                "content": text_content,
            }
            
            # Save raw content
            await self.save_raw_content(content_dict)
            
            return content_dict
            
        except Exception as e:
            self.logger.error(f"Error processing {url}: {str(e)}")
            return None

    async def process_urls(self, urls: List[str], batch_size: int = 10):
        """
        Process URLs in batches and store in ChromaDB.
        
        Args:
            urls: List of URLs to process
            batch_size: Number of URLs to process in parallel
        """
        for i in range(0, len(urls), batch_size):
            batch = urls[i:i + batch_size]
            tasks = [self.fetch_url_content(url) for url in batch]
            results = await asyncio.gather(*tasks)
            
            # Filter out None results and prepare data for ChromaDB
            valid_results = [r for r in results if r is not None]
            
            if valid_results:
                self.collection.add(
                    documents=[r["content"] for r in valid_results],
                    metadatas=[{"url": r["url"], "title": r["title"]} for r in valid_results],
                    ids=[str(i + idx) for idx in range(len(valid_results))]
                )
                
            self.logger.info(f"Processed batch {i//batch_size + 1}")

    async def ingest(self):
        """Process the links file and embed the data"""
        try:
            async with aiofiles.open(self.links_file, 'r') as f:
                urls = [line.strip() for line in await f.readlines()]
                
            self.logger.info(f"Found {len(urls)} URLs to process")
            
            # Process URLs in batches
            await self.process_urls(urls)
            
            self.logger.info("Completed processing all URLs")
            self.logger.info(f"Raw data saved in: {self.raw_data_dir}")
            
            # Get collection stats
            collection_stats = self.collection.count()
            self.logger.info(f"Total documents in ChromaDB: {collection_stats}")

            #Print collection name  
            self.logger.info(f"Collection name: {self.collection.name}")
        except Exception as e:
            self.logger.error(f"Error during ingestion: {str(e)}")
            raise
        finally:
            await self.session.close()
