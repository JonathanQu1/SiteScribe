"""
Unified Scraping and Ingestion Workflow

This script combines web scraping and ChromaDB ingestion into a single workflow
with straightforward progress streaming. Progress updates are sent directly from
the operations rather than being monitored indirectly.

Progress phases (standardized names):
- "scraping" (0-70%): Fetching and processing web pages
- "embedding" (70-100%): Converting content to embeddings and storing in ChromaDB
- "complete": Workflow finished successfully
- "error": Workflow failed

Usage:
    python scrape_and_ingest.py --root-url <url> --max-depth <depth> --output-dir <dir> --db-path <path>
"""

import os
import sys
import asyncio
import logging
from pathlib import Path
from typing import Optional, Callable, Dict, Any
from urllib.parse import urlparse, urljoin
import aiofiles
from curl_cffi.requests import AsyncSession
from bs4 import BeautifulSoup

# Try to import PIL/Pillow for image conversion
try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# Add parent directories to path for imports
backend_dir = Path(__file__).parent.parent
sys.path.insert(0, str(backend_dir))

from Scraper.web_scraper_optimized import WebScraperOptimized
from DatabaseIngestion.ingest_to_chromadb import ChromaDBIngester, MarkdownParser

logger = logging.getLogger(__name__)

# Phase constants for standardized naming
PHASE_SCRAPING = "scraping"
PHASE_EMBEDDING = "embedding"  # Was "ingestion" - renamed for clarity
PHASE_COMPLETE = "complete"
PHASE_ERROR = "error"

# Status constants
STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


class UnifiedWorkflow:
    """
    Unified workflow that combines scraping and ingestion with progress streaming.
    """
    
    def __init__(
        self,
        root_url: str,
        max_depth: int,
        output_dir: str,
        db_path: str,
        collection_name: str,
        google_api_key: Optional[str] = None,
        spider_api_key: Optional[str] = None,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        verify_ssl: bool = True,
        max_concurrent: int = 50
    ):
        """
        Initialize unified workflow.
        
        Args:
            root_url: Root URL to scrape
            max_depth: Maximum crawl depth
            output_dir: Directory for scraped data
            db_path: Path to ChromaDB database
            collection_name: Name of ChromaDB collection
            google_api_key: Google API key for embeddings
            spider_api_key: Optional Spider API key for fallback
            progress_callback: Callback function for progress updates
            verify_ssl: Whether to verify SSL certificates
            max_concurrent: Maximum concurrent requests
        """
        self.root_url = root_url
        self.max_depth = max_depth
        self.output_dir = Path(output_dir)
        self.db_path = db_path
        self.collection_name = collection_name
        self.progress_callback = progress_callback
        self.verify_ssl = verify_ssl
        self.max_concurrent = max_concurrent
        
        # Get API keys from environment if not provided
        self.google_api_key = google_api_key or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        self.spider_api_key = spider_api_key or os.getenv("SPIDER_API_KEY")
        
        if not self.google_api_key:
            raise ValueError("Google API key is required. Set GOOGLE_API_KEY or GEMINI_API_KEY environment variable.")
        
        # Initialize components
        self.scraper = None
        self.ingester = None
        
    def _send_progress(self, phase: str, status: str, progress: float, message: str, details: Optional[Dict] = None):
        """
        Send progress update via callback.
        
        Args:
            phase: One of PHASE_SCRAPING, PHASE_EMBEDDING, PHASE_COMPLETE, PHASE_ERROR
            status: One of STATUS_PENDING, STATUS_PROCESSING, STATUS_COMPLETED, STATUS_FAILED
            progress: Progress percentage (0-100)
            message: Human-readable status message
            details: Additional details dict
        """
        if self.progress_callback:
            update = {
                "phase": phase,
                "status": status,
                "progress": progress,
                "message": message,
                "details": details or {}
            }
            try:
                self.progress_callback(update)
            except Exception as e:
                logger.warning(f"Error in progress callback: {e}")
    
    async def run(self):
        """
        Run the unified workflow: scrape then embed.
        
        Phases:
        1. Scraping (0-70%): Fetch and process web pages
        2. Embedding (70-100%): Convert to embeddings and store in ChromaDB
        """
        try:
            # Phase 1: Scraping (0-70% of progress)
            await self._scrape_phase()
            
            # Phase 2: Embedding (70-100% of progress)
            await self._embedding_phase()
            
            self._send_progress(
                phase=PHASE_COMPLETE,
                status=STATUS_COMPLETED,
                progress=100.0,
                message="Workflow completed successfully!"
            )
            
        except Exception as e:
            error_msg = f"Workflow failed: {str(e)}"
            logger.error(error_msg, exc_info=True)
            self._send_progress(
                phase=PHASE_ERROR,
                status=STATUS_FAILED,
                progress=0.0,
                message=error_msg,
                details={"error": str(e)}
            )
            raise
    
    async def _scrape_phase(self):
        """Phase 1: Scrape the website (0-70% of progress)."""
        self._send_progress(
            phase=PHASE_SCRAPING,
            status=STATUS_PROCESSING,
            progress=0.0,
            message=f"Starting to scrape {self.root_url}..."
        )
        
        # Create scraper
        self.scraper = WebScraperOptimized(
            root_url=self.root_url,
            max_depth=self.max_depth,
            verify_ssl=self.verify_ssl,
            spider_api_key=self.spider_api_key,
            save_markdown=True,
            scrape_directory=False,
            download_files=False,
            max_concurrent=self.max_concurrent
        )
        
        # Override data directory
        self.scraper.data_dir = str(self.output_dir / "data-source")
        self.scraper.raw_html_dir = str(self.output_dir / "data-source" / "raw_html")
        self.scraper.markdown_dir = str(self.output_dir / "data-source" / "markdown_content")
        self.scraper.results_file = str(self.output_dir / "data-source" / "link_results.txt")
        self.scraper.tree_file = str(self.output_dir / "data-source" / "website_tree.txt")
        self.scraper.link_sources_file = str(self.output_dir / "data-source" / "link_sources.txt")
        self.scraper.downloads_dir = str(self.output_dir / "data-source" / "downloaded_files")
        self.scraper.metadata_file = str(self.output_dir / "data-source" / "fetch_metadata.json")
        
        # Create directories
        os.makedirs(self.scraper.raw_html_dir, exist_ok=True)
        os.makedirs(self.scraper.markdown_dir, exist_ok=True)
        os.makedirs(self.scraper.data_dir, exist_ok=True)
        
        # Track progress during scraping
        initial_stats = {
            'fetch_phase': {'urls_fetched': 0, 'urls_failed': 0, 'urls_skipped': 0},
            'process_phase': {'urls_processed': 0, 'links_extracted': 0}
        }
        
        # Start progress monitoring task
        monitor_task = asyncio.create_task(
            self._monitor_scraping_progress(initial_stats)
        )
        
        try:
            # Run scraper
            await self.scraper.scrape(resume=False)
            
            # Final scraping progress update
            final_stats = self.scraper.stats
            fetched = final_stats['fetch_phase']['urls_fetched']
            processed = final_stats['process_phase']['urls_processed']
            
            self._send_progress(
                phase=PHASE_SCRAPING,
                status=STATUS_COMPLETED,
                progress=70.0,
                message=f"Scraping complete! Fetched {fetched} URLs, processed {processed} pages. Starting embedding...",
                details={
                    "urls_fetched": fetched,
                    "urls_processed": processed,
                    "urls_failed": final_stats['fetch_phase']['urls_failed'],
                    "links_extracted": final_stats['process_phase']['links_extracted']
                }
            )
            
            # Fetch and save favicon
            await self._fetch_favicon()
            
        finally:
            # Cancel monitoring task
            monitor_task.cancel()
            try:
                await monitor_task
            except asyncio.CancelledError:
                pass
    
    async def _monitor_scraping_progress(self, initial_stats: Dict):
        """Monitor scraping progress and send updates."""
        last_fetched = initial_stats['fetch_phase']['urls_fetched']
        last_processed = initial_stats['process_phase']['urls_processed']
        
        while True:
            await asyncio.sleep(2)  # Check every 2 seconds
            
            if not self.scraper:
                break
            
            stats = self.scraper.stats
            fetched = stats['fetch_phase']['urls_fetched']
            processed = stats['process_phase']['urls_processed']
            
            # Only send update if there's progress
            if fetched > last_fetched or processed > last_processed:
                # Estimate progress: scraping phase is 0-70%
                # Use processed as main indicator (more accurate)
                total_work = max(fetched, processed)
                
                if total_work > 0:
                    # Progress within scraping phase (0-70%)
                    if processed > 0:
                        # Use processed as primary metric
                        progress_pct = min(70, (processed / max(total_work, processed)) * 70)
                    else:
                        # Still fetching
                        progress_pct = min(35, (fetched / max(total_work, fetched)) * 35)
                    
                    self._send_progress(
                        phase=PHASE_SCRAPING,
                        status=STATUS_PROCESSING,
                        progress=progress_pct,
                        message=f"Fetched {fetched} URLs, processed {processed} pages",
                        details={
                            "urls_fetched": fetched,
                            "urls_processed": processed,
                            "urls_failed": stats['fetch_phase']['urls_failed'],
                            "links_extracted": stats['process_phase']['links_extracted']
                        }
                    )
                
                last_fetched = fetched
                last_processed = processed
    
    def _convert_favicon_to_png_sync(self, input_path: Path, output_path: Path) -> bool:
        """
        Synchronous helper to convert favicon to PNG format.
        This is run in an executor to avoid blocking the event loop.
        
        Args:
            input_path: Path to the original favicon file
            output_path: Path where PNG should be saved
            
        Returns:
            True if conversion was successful, False otherwise
        """
        if not PIL_AVAILABLE:
            return False
        
        try:
            # Open the image
            with Image.open(input_path) as img:
                # Convert RGBA mode to ensure transparency is preserved
                if img.mode not in ('RGBA', 'RGB', 'P'):
                    # Convert to RGBA if it has transparency, otherwise RGB
                    if img.mode == 'P' and 'transparency' in img.info:
                        img = img.convert('RGBA')
                    elif img.mode == 'P':
                        img = img.convert('RGB')
                    else:
                        img = img.convert('RGBA' if img.mode in ('LA', 'PA') else 'RGB')
                
                # Resize if too large (favicons should be small, max 256x256)
                max_size = 256
                if img.width > max_size or img.height > max_size:
                    img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                
                # Save as PNG with optimization
                img.save(output_path, 'PNG', optimize=True)
                return True
        except Exception as e:
            logger.warning(f"Error converting favicon to PNG: {e}")
            return False
    
    async def _convert_favicon_to_png(self, input_path: Path, output_path: Path) -> bool:
        """
        Convert favicon to PNG format for unified storage (async wrapper).
        
        Args:
            input_path: Path to the original favicon file
            output_path: Path where PNG should be saved
            
        Returns:
            True if conversion was successful, False otherwise
        """
        if not PIL_AVAILABLE:
            logger.warning("PIL/Pillow not available, cannot convert favicon to PNG")
            return False
        
        # Run conversion in executor to avoid blocking
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            self._convert_favicon_to_png_sync,
            input_path,
            output_path
        )
        
        if result:
            logger.info(f"Converted favicon to PNG: {input_path} -> {output_path}")
        
        return result
    
    async def _fetch_favicon(self):
        """
        Fetch and save the website's favicon in unified PNG format.
        Tries multiple methods:
        1. Check if favicon.png already exists (from cache)
        2. Look for favicon in HTML <link> tags
        3. Fall back to /favicon.ico
        4. Convert to PNG format for unified storage
        """
        try:
            # Check if favicon.png already exists (unified format)
            data_source_dir = self.output_dir / "data-source"
            favicon_png_path = data_source_dir / "favicon.png"
            if favicon_png_path.exists():
                logger.info(f"Favicon.png already exists: {favicon_png_path}")
                return
            
            # Check if there's an old format favicon that needs conversion
            existing_favicons = [f for f in data_source_dir.glob("favicon.*") if f.suffix != '.png']
            if existing_favicons:
                # Convert existing favicon to PNG
                old_favicon = existing_favicons[0]
                if await self._convert_favicon_to_png(old_favicon, favicon_png_path):
                    # Delete old format favicon
                    try:
                        old_favicon.unlink()
                        logger.info(f"Removed old format favicon: {old_favicon}")
                    except Exception as e:
                        logger.warning(f"Error removing old favicon: {e}")
                    return
            
            # Get the root page HTML to find favicon link
            root_html_path = Path(self.scraper.raw_html_dir)
            root_html_files = list(root_html_path.glob("*.html"))
            
            favicon_url = None
            favicon_path = None
            
            # Try to find favicon from HTML
            if root_html_files:
                # Read the first HTML file (usually the root page)
                try:
                    async with aiofiles.open(root_html_files[0], 'r', encoding='utf-8') as f:
                        html_content = await f.read()
                    
                    soup = BeautifulSoup(html_content, 'html.parser')
                    
                    # Look for favicon links
                    favicon_links = soup.find_all('link', rel=lambda x: x and ('icon' in x.lower() or 'shortcut' in x.lower()))
                    
                    if favicon_links:
                        # Get the first favicon link
                        favicon_link = favicon_links[0]
                        href = favicon_link.get('href')
                        if href:
                            favicon_url = urljoin(self.root_url, href)
                            logger.info(f"Found favicon link in HTML: {favicon_url}")
                except Exception as e:
                    logger.warning(f"Error reading HTML to find favicon: {e}")
            
            # Fall back to /favicon.ico if no link found
            if not favicon_url:
                parsed = urlparse(self.root_url)
                favicon_url = f"{parsed.scheme}://{parsed.netloc}/favicon.ico"
                logger.info(f"Using default favicon location: {favicon_url}")
            
            # Download the favicon
            try:
                async with AsyncSession(verify=self.verify_ssl, timeout=10) as session:
                    response = await session.get(favicon_url, allow_redirects=True)
                    
                    if response.status_code == 200:
                        # Save to temporary file first (we'll convert to PNG)
                        temp_favicon_path = data_source_dir / "favicon_temp"
                        async with aiofiles.open(temp_favicon_path, 'wb') as f:
                            await f.write(response.content)
                        
                        # Convert to PNG format (unified format)
                        favicon_png_path = data_source_dir / "favicon.png"
                        
                        if PIL_AVAILABLE:
                            # Convert to PNG
                            if await self._convert_favicon_to_png(temp_favicon_path, favicon_png_path):
                                # Delete temporary file
                                try:
                                    temp_favicon_path.unlink()
                                except Exception as e:
                                    logger.warning(f"Error removing temp favicon: {e}")
                                logger.info(f"Successfully saved favicon as PNG: {favicon_png_path}")
                            else:
                                # Conversion failed, try to save as-is if it's already PNG
                                content_type = response.headers.get('content-type', '').lower()
                                if 'image/png' in content_type:
                                    # Already PNG, just rename
                                    temp_favicon_path.rename(favicon_png_path)
                                    logger.info(f"Saved PNG favicon: {favicon_png_path}")
                                else:
                                    # Keep temp file as fallback (but log warning)
                                    logger.warning(f"Could not convert favicon to PNG, keeping original format")
                                    temp_favicon_path.rename(data_source_dir / "favicon_original")
                        else:
                            # PIL not available, check if it's already PNG
                            content_type = response.headers.get('content-type', '').lower()
                            if 'image/png' in content_type:
                                temp_favicon_path.rename(favicon_png_path)
                                logger.info(f"Saved PNG favicon: {favicon_png_path}")
                            else:
                                # Determine extension and save with original format
                                parsed_favicon = urlparse(favicon_url)
                                path = parsed_favicon.path.lower()
                                if path.endswith('.png'):
                                    ext = '.png'
                                elif path.endswith('.svg'):
                                    ext = '.svg'
                                elif path.endswith('.jpg') or path.endswith('.jpeg'):
                                    ext = '.jpg'
                                elif path.endswith('.ico'):
                                    ext = '.ico'
                                else:
                                    ext = '.ico'  # Default
                                
                                temp_favicon_path.rename(data_source_dir / f"favicon{ext}")
                                logger.warning(f"PIL not available, saved favicon in original format: favicon{ext}")
                    else:
                        logger.warning(f"Failed to fetch favicon from {favicon_url}: HTTP {response.status_code}")
            except Exception as e:
                logger.warning(f"Error downloading favicon from {favicon_url}: {e}")
                
        except Exception as e:
            logger.warning(f"Error fetching favicon: {e}")
            # Don't fail the entire workflow if favicon fetch fails
    
    async def _embedding_phase(self):
        """Phase 2: Embed markdown files into ChromaDB (70-100% of progress)."""
        self._send_progress(
            phase=PHASE_EMBEDDING,
            status=STATUS_PROCESSING,
            progress=70.0,
            message="Starting embedding phase..."
        )
        
        # Initialize ingester
        self.ingester = ChromaDBIngester(
            db_path=self.db_path,
            collection_name=self.collection_name,
            api_key=self.google_api_key
        )
        
        # Find all markdown files
        markdown_dir = self.scraper.markdown_dir
        if not os.path.exists(markdown_dir):
            self._send_progress(
                phase=PHASE_EMBEDDING,
                status=STATUS_COMPLETED,
                progress=100.0,
                message="No markdown files found to embed"
            )
            return
        
        md_files = list(Path(markdown_dir).glob("**/*.md"))
        total_files = len(md_files)
        
        if total_files == 0:
            self._send_progress(
                phase=PHASE_EMBEDDING,
                status=STATUS_COMPLETED,
                progress=100.0,
                message="No markdown files found to embed"
            )
            return
        
        self._send_progress(
            phase=PHASE_EMBEDDING,
            status=STATUS_PROCESSING,
            progress=70.0,
            message=f"Found {total_files} markdown files. Starting embedding..."
        )
        
        # Embed files one by one with progress updates
        processed_files = 0
        total_chunks = 0
        
        for file_path in md_files:
            try:
                chunks_added, stats = self.ingester.ingest_file(
                    str(file_path),
                    generate_summary=False,
                    chunk_size=None,  # No chunking - store complete documents
                    chunk_overlap=200
                )
                
                processed_files += 1
                total_chunks += chunks_added
                
                # Progress: 70-100% (embedding phase)
                progress = 70.0 + (processed_files / total_files) * 30.0
                
                self._send_progress(
                    phase=PHASE_EMBEDDING,
                    status=STATUS_PROCESSING,
                    progress=progress,
                    message=f"Embedding documents ({processed_files}/{total_files})",
                    details={
                        "file": str(file_path),
                        "file_name": file_path.name,
                        "chunks_added": chunks_added,
                        "processed": processed_files,
                        "total": total_files,
                        "total_chunks": total_chunks
                    }
                )
                
                # Yield to event loop to allow progress updates to be processed
                # This prevents all updates from being queued at once
                await asyncio.sleep(0.001)  # 1ms delay allows monitor task to process updates
                
            except Exception as e:
                logger.error(f"Error embedding {file_path}: {e}")
                # Continue with other files
                continue
        
        # Get final collection info
        collection_info = self.ingester.get_collection_info()
        
        self._send_progress(
            phase=PHASE_EMBEDDING,
            status=STATUS_COMPLETED,
            progress=100.0,
            message=f"Embedding complete! {collection_info['total_documents']} documents embedded and stored in ChromaDB.",
            details={
                "total_documents": collection_info['total_documents'],
                "collection_name": collection_info['collection_name'],
                "files_processed": processed_files,
                "total_chunks": total_chunks
            }
        )
    
    # Alias for backward compatibility
    async def _ingestion_phase(self):
        """Deprecated: Use _embedding_phase instead."""
        return await self._embedding_phase()


async def main():
    """Example usage."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Unified scraping and ingestion workflow')
    parser.add_argument('--root-url', required=True, help='Root URL to scrape')
    parser.add_argument('--max-depth', type=int, default=2, help='Maximum crawl depth')
    parser.add_argument('--output-dir', required=True, help='Output directory for scraped data')
    parser.add_argument('--db-path', required=True, help='Path to ChromaDB database')
    parser.add_argument('--collection-name', default='markdown_documents', help='ChromaDB collection name')
    parser.add_argument('--google-api-key', help='Google API key (or set GOOGLE_API_KEY env var)')
    parser.add_argument('--spider-api-key', help='Spider API key (optional)')
    
    args = parser.parse_args()
    
    # Progress callback for console output
    def progress_callback(update: Dict[str, Any]):
        print(f"[{update['phase']}] {update['status']}: {update['progress']:.1f}% - {update['message']}")
    
    workflow = UnifiedWorkflow(
        root_url=args.root_url,
        max_depth=args.max_depth,
        output_dir=args.output_dir,
        db_path=args.db_path,
        collection_name=args.collection_name,
        google_api_key=args.google_api_key,
        spider_api_key=args.spider_api_key,
        progress_callback=progress_callback
    )
    
    await workflow.run()


if __name__ == "__main__":
    asyncio.run(main())

