"""
Optimized web scraper that separates fetching from post-processing.

Phase 1: Fetch all URLs asynchronously and save raw HTML
Phase 2: Process all saved HTML files (parse, extract links, convert to markdown)

This approach maximizes parallelism during fetching and allows efficient batch processing.

Dependencies:
    - markitdown: Install with 'pip install markitdown[all]' for full document support
    - curl_cffi: For HTTP requests
    - beautifulsoup4: For HTML parsing
    - aiofiles: For async file operations
    - treelib: For website tree structure
    - spider: Optional Spider API fallback
"""
import asyncio
from concurrent.futures import ProcessPoolExecutor
from curl_cffi.requests import AsyncSession
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import os
from typing import Set, List, Optional, Dict, Tuple
import logging
import aiofiles
from treelib import Tree
import re
from markitdown import MarkItDown
from spider import Spider
import json
import multiprocessing
import hashlib

# Try to import fast HTML parsers
try:
    from selectolax.parser import HTMLParser
    SELECTOLAX_AVAILABLE = True
except ImportError:
    SELECTOLAX_AVAILABLE = False

try:
    import trafilatura
    TRAFILATURA_AVAILABLE = True
except ImportError:
    TRAFILATURA_AVAILABLE = False

try:
    from readability import Document
    READABILITY_AVAILABLE = True
except ImportError:
    READABILITY_AVAILABLE = False

try:
    from markdownify import markdownify as md
    MARKDOWNIFY_AVAILABLE = True
except ImportError:
    MARKDOWNIFY_AVAILABLE = False

# Determine best available parser for BeautifulSoup
def get_parser():
    """Get the best available HTML parser for BeautifulSoup."""
    try:
        import lxml
        return 'lxml'
    except ImportError:
        try:
            import html5lib
            return 'html5lib'
        except ImportError:
            return 'html.parser'  # Built-in, always available

PARSER = get_parser()


# Standalone function for ProcessPoolExecutor (must be picklable, no self reference)
def _extract_main_content_standalone(html_content: str, url: str) -> Tuple[str, Optional[str]]:
    """
    Standalone version of extract_main_content for ProcessPoolExecutor.
    This function must not reference 'self' to be picklable.
    
    Uses improved extraction method:
    - Primary: BeautifulSoup cleanup + markdownify (1.5x faster, 4.6x more content)
    - Fallback: trafilatura, readability-lxml, or plain BeautifulSoup
    """
    title = None
    content = None
    
    # PRIMARY: Improved method using BeautifulSoup cleanup + markdownify
    # This is faster (1.5x) and captures more content (4.6x) than trafilatura
    if MARKDOWNIFY_AVAILABLE:
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Extract title
            title_tag = soup.find('title')
            title = title_tag.get_text(strip=True) if title_tag else None
            
            # Get body
            body = soup.find('body')
            if body:
                # Remove boilerplate elements (but keep content areas!)
                elements_to_remove = [
                    'script', 'style', 'noscript', 'iframe',  # Always remove
                    'nav',  # Navigation menus
                    'input', 'button',  # Form elements
                ]
                for tag_name in elements_to_remove:
                    for tag in body.find_all(tag_name):
                        tag.decompose()
                
                # Remove header/footer experience fragments (AEM specific)
                for xf in body.find_all('div', class_='experiencefragment'):
                    if xf.find(class_=lambda x: x and ('header' in str(x).lower() or 'footer' in str(x).lower())):
                        xf.decompose()
                
                # Remove specific header/footer classes
                for class_pattern in ['header', 'footer', 'marvellBenefitsHeader', 'marvellBenefitsFooter']:
                    for tag in body.find_all(class_=lambda x: x and class_pattern.lower() in str(x).lower()):
                        tag.decompose()
                
                # Remove images
                for img in body.find_all('img'):
                    img.decompose()
                
                # Remove empty links (# or #/)
                for a in body.find_all('a'):
                    href = a.get('href', '')
                    if not href or href == '#' or href == '#/' or (href.startswith('#') and len(href) < 20):
                        a.replace_with(a.get_text())
                
                # Remove navigation-related containers
                for nav_class in ['navigation-grey', 'navigation-dp-container', 'navigation-dp-dropdown', 
                                  'cmp-mrvl-benfits-header', 'leadershipnavigation']:
                    for tag in body.find_all(class_=nav_class):
                        tag.decompose()
                
                # Convert to markdown using markdownify
                content = md(
                    str(body),
                    heading_style="ATX",
                    bullets="-",
                    strip=['div', 'span'],  # Strip wrapper divs/spans but keep content
                )
                
                # Clean up: remove excessive newlines
                content = re.sub(r'\n{3,}', '\n\n', content)
                content = content.strip()
                
                if content:
                    return content, title
        except Exception:
            pass  # Fall through to trafilatura
    
    # FALLBACK 1: trafilatura (if markdownify failed or unavailable)
    if TRAFILATURA_AVAILABLE:
        try:
            extracted = trafilatura.extract(html_content, include_comments=False, 
                                            include_tables=True, include_images=False,
                                            output_format='markdown', url=url)
            if extracted:
                # Extract title from HTML (trafilatura doesn't always include it in markdown)
                if not title:
                    try:
                        soup = BeautifulSoup(html_content, 'html.parser')
                        title_tag = soup.find('title')
                        if title_tag:
                            title = title_tag.get_text().strip()
                    except:
                        pass
                return extracted, title
        except Exception:
            pass
    
    # FALLBACK 2: readability-lxml
    if READABILITY_AVAILABLE:
        try:
            doc = Document(html_content)
            title = doc.title()
            content = doc.summary()
            if content:
                # Convert HTML to simple markdown-like text
                try:
                    soup = BeautifulSoup(content, 'html.parser')
                    # Convert to markdown-like format
                    markdown_parts = []
                    for element in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li', 'ul', 'ol']):
                        if element.name.startswith('h'):
                            level = int(element.name[1])
                            markdown_parts.append(f"{'#' * level} {element.get_text().strip()}\n")
                        elif element.name == 'p':
                            markdown_parts.append(f"{element.get_text().strip()}\n\n")
                        elif element.name in ['li', 'ul', 'ol']:
                            markdown_parts.append(f"- {element.get_text().strip()}\n")
                    content = '\n'.join(markdown_parts)
                except:
                    # If conversion fails, just use text
                    soup = BeautifulSoup(content, 'html.parser')
                    content = soup.get_text(separator='\n\n', strip=True)
                return content, title
        except Exception:
            pass
    
    # FALLBACK 3: extract text with BeautifulSoup (minimal markdown)
    try:
        soup = BeautifulSoup(html_content, 'html.parser')
        title_tag = soup.find('title')
        title = title_tag.get_text().strip() if title_tag else None
        
        # Remove script, style, nav, header, footer, etc.
        for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'aside', 'noscript']):
            tag.decompose()
        
        # Get main content (try <main> or <article> first)
        main_content = soup.find('main') or soup.find('article') or soup.find('body')
        if main_content:
            # Convert to simple markdown
            content_parts = []
            for element in main_content.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li']):
                if element.name.startswith('h'):
                    level = int(element.name[1])
                    content_parts.append(f"{'#' * level} {element.get_text().strip()}\n")
                elif element.name == 'p':
                    content_parts.append(f"{element.get_text().strip()}\n\n")
                elif element.name == 'li':
                    content_parts.append(f"- {element.get_text().strip()}\n")
            
            content = '\n'.join(content_parts) if content_parts else main_content.get_text(separator='\n\n', strip=True)
        else:
            content = soup.get_text(separator='\n\n', strip=True)
        
        return content, title
    except Exception:
        return "", None


class WebScraperOptimized:
    def __init__(self, root_url: str, max_depth: int, 
                 verify_ssl: bool = True, spider_api_key: Optional[str] = None, 
                 save_markdown: bool = True, scrape_directory: bool = False,
                 download_files: bool = False, max_concurrent: int = 100):
        """
        Optimized web scraper with separated fetch and process phases.
        Enhanced with performance optimizations:
        - Selectolax for fast HTML parsing (3-10x faster than BeautifulSoup)
        - Trafilatura/readability-lxml for fast main-content extraction (3-6x faster)
        - MarkItDown only for documents (PDF, DOCX, etc.) - NOT for HTML
        - Pipelining within each phase for better throughput
        
        Args:
            root_url: The root URL to start scraping from
            max_depth: Maximum depth for recursive crawling
            verify_ssl: Whether to verify SSL certificates
            spider_api_key: API key for Spider API fallback (optional)
            save_markdown: Whether to save pages as markdown files
            scrape_directory: If True and root_url points to a file, expand to scrape entire directory
            download_files: If True, download document files (PDF, DOCX, etc.) instead of excluding them
            max_concurrent: Maximum number of concurrent requests during fetch phase
        """
        # Store original URL for reference
        original_url = root_url
        
        # If scrape_directory is True and root_url is a file, expand to parent directory
        if scrape_directory:
            parsed = urlparse(root_url)
            path = parsed.path
            
            file_extensions = ('.html', '.htm', '.php', '.aspx', '.jsp', '.xhtml')
            if path and any(path.lower().endswith(ext) for ext in file_extensions):
                path_parts = path.rstrip('/').split('/')
                if len(path_parts) > 1:
                    directory_path = '/'.join(path_parts[:-1])
                else:
                    directory_path = '/'
                
                if not directory_path.endswith('/'):
                    directory_path += '/'
                
                root_url = f"{parsed.scheme}://{parsed.netloc}{directory_path}"
                if parsed.query:
                    root_url += f"?{parsed.query}"
        
        self.root_url = root_url
        self.max_depth = max_depth
        self.verify_ssl = verify_ssl
        self.max_concurrent = max_concurrent
        
        root_parsed = urlparse(root_url)
        self.preferred_scheme = root_parsed.scheme
        self.save_markdown = save_markdown
        self.download_files = download_files
        self.visited_urls: Set[str] = set()
        
        self.download_extensions = ('.pdf', '.docx', '.txt', '.doc', '.xlsx', '.xls', '.pptx', '.ppt')
        
        # Get domain name and path from root_url for organizing files
        parsed_root = urlparse(root_url)
        domain_name = parsed_root.netloc.replace(':', '_')
        
        path = parsed_root.path.rstrip('/')
        if path:
            path_parts = [part for part in path.split('/') if part]
            sanitized_path = '_'.join(path_parts)
            sanitized_path = re.sub(r'[^\w\-_\.]', '_', sanitized_path)
            site_identifier = f"{domain_name}_{sanitized_path}" if sanitized_path else domain_name
        else:
            site_identifier = domain_name
        
        self.data_dir = os.path.join(site_identifier, "data-source")
        
        self.results_file = os.path.join(self.data_dir, "link_results.txt")
        self.tree_file = os.path.join(self.data_dir, "website_tree.txt")
        self.link_sources_file = os.path.join(self.data_dir, "link_sources.txt")
        self.raw_html_dir = os.path.join(self.data_dir, "raw_html")
        self.markdown_dir = os.path.join(self.data_dir, "markdown_content")
        self.downloads_dir = os.path.join(self.data_dir, "downloaded_files")
        self.metadata_file = os.path.join(self.data_dir, "fetch_metadata.json")  # Store URL -> filename mapping
        
        self.url_tree = {}
        self.tree = Tree()
        
        # Create necessary directories
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.raw_html_dir, exist_ok=True)
        if save_markdown:
            os.makedirs(self.markdown_dir, exist_ok=True)
        if download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)
        
        self.setup_logging()
        
        if scrape_directory and original_url != root_url:
            self.logger.info(f"Expanded file URL to directory: {original_url} -> {root_url}")
        
        # Initialize Spider API if API key is provided
        self.spider_app = None
        if spider_api_key:
            try:
                self.spider_app = Spider(spider_api_key)
                self.logger.info("Spider API initialized successfully")
            except Exception as e:
                self.logger.warning(f"Failed to initialize Spider API: {e}. Fallback will not be available.")
        
        # Initialize MarkItDown for document conversion (PDF, DOCX, etc. only - NOT HTML)
        try:
            self.markitdown = MarkItDown(enable_plugins=False)
            self.logger.info("MarkItDown initialized successfully (for documents only)")
        except Exception as e:
            self.logger.warning(f"Failed to initialize MarkItDown: {e}. Document conversion may not work.")
            self.markitdown = None
        
        # Log available parsers
        self.logger.info(f"Parser availability - Selectolax: {SELECTOLAX_AVAILABLE}, "
                        f"Trafilatura: {TRAFILATURA_AVAILABLE}, Readability: {READABILITY_AVAILABLE}")
        if not SELECTOLAX_AVAILABLE:
            self.logger.warning("Selectolax not available. Install with: pip install selectolax")
        if not TRAFILATURA_AVAILABLE and not READABILITY_AVAILABLE:
            self.logger.warning("Neither trafilatura nor readability available. Install with: pip install trafilatura OR pip install readability-lxml")
        
        # Pre-compile regex patterns
        self.path_patterns = '|'.join([
            r'/search/?', r'/comments/?', r'/login/?', r'/signup/?', r'/register/?',
            r'/rest/?', r'/feed/?', r'/rss/?', r'/atom/?', r'/api/?', r'/cgi-bin/?',
            r'/wp-admin/?', r'/wp-content/cache/?', r'/wp-includes/?', r'/trackback/?',
            r'/cdn-cgi/?', r'/page/?', r'/tag/?', r'/category/?', r'/author/?',
            r'/archive/?', r'/forum/?', r'/community/?', r'/calendar/?', r'/cart/?',
            r'/checkout/?', r'/account/?', r'/media/?', r'/assets/?', r'/wp-json/?',
            r'/amp/?', r'/print/?', r'/mobile/?', r'/app/?'
        ])
        
        self.query_params = {'utm_', 'fbclid', 'gclid', '__twitter', 'source'}
        self.path_regex = re.compile(self.path_patterns, re.IGNORECASE)
        
        self._root_parsed = urlparse(root_url)
        self._root_path = self._root_parsed.path
        if not self._root_path.endswith('/'):
            self._root_path += '/'
        
        self._restrict_to_root_path = self._root_path != '/'
        
        self.excluded_extensions = {
            '.js', '.css', '.jpg', '.jpeg', '.png', '.gif', '.ico',
            '.svg', '.woff', '.woff2', '.ttf', '.eot', '.mp4', '.webp', '.map',
            '.zip', '.rar'
        }
        if not download_files:
            self.excluded_extensions.update(self.download_extensions)
        
        # Metadata storage: URL -> filename mapping for post-processing
        self.fetch_metadata: Dict[str, Dict] = {}
        
        # Create ProcessPoolExecutor for CPU-bound markdown conversion (bypasses GIL)
        # Use CPU count for optimal performance
        cpu_count = multiprocessing.cpu_count()
        self.process_executor = ProcessPoolExecutor(max_workers=cpu_count)

    def setup_logging(self):
        """Setup logging configuration - console only"""
        log_format = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s'
        date_format = '%Y-%m-%d %H:%M:%S'
        
        formatter = logging.Formatter(log_format, date_format)
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.INFO)
        
        self.logger = logging.getLogger('WebScraperOptimized')
        self.logger.setLevel(logging.DEBUG)
        self.logger.addHandler(console_handler)
        
        self.stats_logger = logging.getLogger('WebScraperOptimized.Stats')
        self.stats_logger.addHandler(console_handler)
        self.stats_logger.propagate = False  # Prevent duplicate logging
        
        self.stats = {
            'fetch_phase': {
                'urls_fetched': 0,  # Cumulative across all iterations
                'urls_failed': 0,   # Cumulative across all iterations
                'urls_skipped': 0,  # Cumulative across all iterations
                'start_time': None,
                'end_time': None,
                # Per-iteration counters for progress reporting
                'iteration_fetched': 0,
                'iteration_failed': 0,
                'iteration_skipped': 0,
            },
            'process_phase': {
                'urls_processed': 0,      # Cumulative across all iterations
                'links_extracted': 0,     # Cumulative across all iterations
                'markdown_files_saved': 0, # Cumulative across all iterations
                'start_time': None,
                'end_time': None,
                # Per-iteration counters for progress reporting
                'iteration_processed': 0,
                'iteration_links_extracted': 0,
            },
            'spider_api_total_cost': 0.0,
            'spider_api_cost_breakdown': {
                'total_cost': 0.0,
                'compute_cost': 0.0,
                'file_cost': 0.0,
                'bytes_transferred_cost': 0.0,
                'ai_cost': 0.0,
            },
        }

    def normalize_url(self, url: str) -> str:
        """Normalize URL to use the root URL's scheme consistently."""
        if url.startswith('http://') or url.startswith('https://'):
            parsed = urlparse(url)
            normalized = f"{self.preferred_scheme}://{parsed.netloc}{parsed.path}"
            if parsed.query:
                normalized += f"?{parsed.query}"
            if parsed.fragment:
                normalized += f"#{parsed.fragment}"
            return normalized
        return url

    def is_valid_url(self, url: str) -> bool:
        """Optimized URL validation."""
        try:
            if not url.startswith(('http://', 'https://')):
                return False

            url_parsed = urlparse(url)
            
            if url_parsed.netloc != self._root_parsed.netloc:
                return False
                
            path_lower = url_parsed.path.lower()
            if any(path_lower.endswith(ext) for ext in self.excluded_extensions):
                return False
            
            if self._restrict_to_root_path and not url_parsed.path.startswith(self._root_path):
                return False
            
            if self.path_regex.search(url_parsed.path):
                return False
                
            if url_parsed.query:
                query_params = set(param.split('=')[0] for param in url_parsed.query.split('&'))
                if any(param.startswith(excluded) for excluded in self.query_params for param in query_params):
                    return False
            
            if url_parsed.fragment:
                return False
                
            return True
            
        except Exception as e:
            self.logger.error(f"Error validating URL {url}: {str(e)}")
            return False

    def _truncate_filename(self, filename: str, max_length: int, url: str, extension: str) -> str:
        """
        Truncate filename if too long, appending a hash of the URL to ensure uniqueness.
        
        Args:
            filename: The base filename
            max_length: Maximum length for the filename (excluding extension)
            url: Original URL for hashing if truncation is needed
            extension: File extension (e.g., '.html', '.md')
            
        Returns:
            Truncated filename with extension
        """
        # Reserve space for extension and hash suffix if needed
        # Hash will be 8 characters (first 8 chars of MD5)
        hash_suffix_length = 9  # '_' + 8 char hash
        max_base_length = max_length - len(extension) - hash_suffix_length
        
        if len(filename) <= max_base_length:
            return filename + extension
        
        # Truncate and add hash for uniqueness
        truncated = filename[:max_base_length]
        url_hash = hashlib.md5(url.encode('utf-8')).hexdigest()[:8]
        return f"{truncated}_{url_hash}{extension}"

    def get_html_filename(self, url: str) -> str:
        """Generate a safe filename from URL for HTML files."""
        parsed_url = urlparse(url)
        path_parts = [part for part in parsed_url.path.split('/') if part]
        filename = '_'.join(path_parts) if path_parts else 'index'
        filename = re.sub(r'[^\w\-_\.]', '_', filename)
        if not filename:
            filename = 'index'
        
        # Truncate if too long (max 200 chars to leave room for directory path)
        return self._truncate_filename(filename, max_length=200, url=url, extension='.html')

    def is_document_file(self, url: str) -> bool:
        """Check if URL points to a document file that should be downloaded."""
        if not self.download_files:
            return False
        url_parsed = urlparse(url)
        path_lower = url_parsed.path.lower()
        return any(path_lower.endswith(ext) for ext in self.download_extensions)

    async def fetch_url(self, session: AsyncSession, url: str, semaphore: asyncio.Semaphore) -> Optional[Dict]:
        """
        Fetch a single URL and save raw HTML.
        Returns metadata dict with url, filename, status_code, or None if failed.
        """
        normalized_url = self.normalize_url(url)
        
        if normalized_url in self.visited_urls:
            self.stats['fetch_phase']['urls_skipped'] += 1
            self.stats['fetch_phase']['iteration_skipped'] += 1
            return None
        
        self.visited_urls.add(normalized_url)
        
        async with semaphore:
            try:
                # Check if this is a document file
                if self.is_document_file(normalized_url):
                    await self.download_file(session, normalized_url)
                    return {'url': normalized_url, 'type': 'document', 'status_code': 200}
                
                # Try curl_cffi with retries
                max_retries = 3
                response = None
                html_content = None
                status_code = None
                
                for attempt in range(max_retries):
                    try:
                        response = await session.get(
                            normalized_url,
                            impersonate="chrome110",
                            timeout=30
                        )
                        status_code = response.status_code
                        
                        if status_code == 200:
                            html_content = response.text if hasattr(response, 'text') else ''
                            break
                        else:
                            if attempt < max_retries - 1:
                                wait_time = 2 ** attempt
                                await asyncio.sleep(wait_time)
                            else:
                                if status_code == 404:
                                    self.stats['fetch_phase']['urls_skipped'] += 1
                                    self.stats['fetch_phase']['iteration_skipped'] += 1
                                    return None
                    except Exception as e:
                        if attempt < max_retries - 1:
                            wait_time = 2 ** attempt
                            self.logger.warning(f"Error fetching {normalized_url} (attempt {attempt + 1}/{max_retries}): {str(e)}. Retrying in {wait_time}s...")
                            await asyncio.sleep(wait_time)
                        else:
                            self.logger.error(f"Failed to fetch {normalized_url} after {max_retries} attempts: {str(e)}")
                            raise
                
                # Try Spider API fallback if needed
                if status_code != 200 and self.spider_app:
                    html_content = await self.fallback_to_spider(normalized_url)
                    if html_content:
                        status_code = 200
                    else:
                        self.stats['fetch_phase']['urls_failed'] += 1
                        self.stats['fetch_phase']['iteration_failed'] += 1
                        return None
                
                if status_code != 200:
                    self.stats['fetch_phase']['urls_failed'] += 1
                    self.stats['fetch_phase']['iteration_failed'] += 1
                    return None
                
                # Check content type
                content_type = response.headers.get('content-type', '').lower() if response else ''
                if 'text/html' not in content_type:
                    self.stats['fetch_phase']['urls_skipped'] += 1
                    self.stats['fetch_phase']['iteration_skipped'] += 1
                    return None
                
                # Check if content is empty
                if not html_content or len(html_content.strip()) < 100:
                    if self.spider_app:
                        spider_content = await self.fallback_to_spider(normalized_url)
                        if spider_content and len(spider_content) > len(html_content or ''):
                            html_content = spider_content
                        else:
                            self.stats['fetch_phase']['urls_failed'] += 1
                            self.stats['fetch_phase']['iteration_failed'] += 1
                            return None
                    else:
                        self.stats['fetch_phase']['urls_failed'] += 1
                        self.stats['fetch_phase']['iteration_failed'] += 1
                        return None
                
                # Save raw HTML
                filename = self.get_html_filename(normalized_url)
                filepath = os.path.join(self.raw_html_dir, filename)
                
                async with aiofiles.open(filepath, 'w', encoding='utf-8') as f:
                    await f.write(html_content)
                
                self.stats['fetch_phase']['urls_fetched'] += 1
                self.stats['fetch_phase']['iteration_fetched'] += 1
                self.logger.debug(f"Fetched and saved: {normalized_url} -> {filename}")
                
                return {
                    'url': normalized_url,
                    'filename': filename,
                    'filepath': filepath,
                    'status_code': status_code,
                    'type': 'html'
                }
                
            except Exception as e:
                self.logger.error(f"Error fetching {normalized_url}: {str(e)}")
                self.stats['fetch_phase']['urls_failed'] += 1
                self.stats['fetch_phase']['iteration_failed'] += 1
                return None

    async def download_file(self, session: AsyncSession, url: str) -> None:
        """Download a document file asynchronously. If save_markdown is enabled, also converts to markdown."""
        try:
            response = await session.get(url, impersonate="chrome110", timeout=30)
            if response.status_code == 200:
                url_parsed = urlparse(url)
                filename = os.path.basename(url_parsed.path)
                if not filename:
                    path_parts = [part for part in url_parsed.path.split('/') if part]
                    filename = '_'.join(path_parts) if path_parts else 'download'
                    for ext in self.download_extensions:
                        if url_parsed.path.lower().endswith(ext):
                            filename += ext
                            break
                
                # Sanitize filename and truncate if too long
                filename = re.sub(r'[^\w\-_\.]', '_', filename)
                if not filename:
                    filename = 'download'
                
                # Determine extension
                extension = ''
                for ext in self.download_extensions:
                    if filename.lower().endswith(ext):
                        extension = ext
                        filename = filename[:-len(ext)]
                        break
                
                # Truncate if too long (max 200 chars to leave room for directory path)
                filename = self._truncate_filename(filename, max_length=200, url=url, extension=extension)
                
                filepath = os.path.join(self.downloads_dir, filename)
                async with aiofiles.open(filepath, 'wb') as f:
                    await f.write(response.content)
                self.logger.debug(f"Downloaded file: {filepath} from {url}")
                
                # If save_markdown is enabled, convert the downloaded document to markdown using MarkItDown
                if self.save_markdown and self.markitdown:
                    await self.convert_document_to_markdown(filepath, url)
        except Exception as e:
            self.logger.error(f"Error downloading {url}: {str(e)}")
    
    async def convert_document_to_markdown(self, filepath: str, source_url: str) -> None:
        """
        Convert a downloaded document (PDF, DOCX, XLSX, etc.) to markdown using MarkItDown.
        
        Args:
            filepath: Path to the downloaded file
            source_url: Original URL where the file was downloaded from
        """
        try:
            def convert_file(file_path: str) -> str:
                """Convert file to markdown using MarkItDown."""
                # Create a new MarkItDown instance in the worker process
                markitdown = MarkItDown(enable_plugins=False)
                result = markitdown.convert(file_path)
                return result.text_content
            
            # Convert document to markdown in ProcessPoolExecutor (CPU-bound operation)
            loop = asyncio.get_event_loop()
            markdown_content = await loop.run_in_executor(self.process_executor, convert_file, filepath)
            
            # Generate markdown filename
            base_filename = os.path.splitext(os.path.basename(filepath))[0]
            base_filename = re.sub(r'[^\w\-_\.]', '_', base_filename)
            if not base_filename:
                base_filename = 'converted_document'
            
            # Truncate if too long (max 200 chars to leave room for directory path)
            markdown_filename = self._truncate_filename(base_filename, max_length=200, url=source_url, extension='.md')
            markdown_filepath = os.path.join(self.markdown_dir, markdown_filename)
            
            # Write markdown file
            async with aiofiles.open(markdown_filepath, 'w', encoding='utf-8') as f:
                await f.write(f"# {os.path.basename(filepath)}\n\n")
                await f.write(f"**Source URL:** {source_url}\n\n")
                await f.write(f"**Original File:** {os.path.basename(filepath)}\n\n")
                await f.write("---\n\n")
                await f.write(markdown_content)
            
            self.stats['process_phase']['markdown_files_saved'] += 1
            self.logger.info(f"Converted document to markdown: {markdown_filepath}")
            
        except Exception as e:
            self.logger.warning(f"Could not convert document {filepath} to markdown: {str(e)}. "
                              f"This is normal for unsupported file types.")

    async def fallback_to_spider(self, url: str) -> Optional[str]:
        """Fallback to Spider API when curl_cffi returns no content."""
        if not self.spider_app:
            return None
        
        try:
            self.logger.debug(f"Falling back to Spider API for URL: {url}")
            
            def _spider_scrape():
                params = {
                    'request': 'chrome',
                    'render': True,
                    'wait': 3000,
                }
                return self.spider_app.scrape_url(url, params=params)
            
            loop = asyncio.get_event_loop()
            scraped_data = await loop.run_in_executor(None, _spider_scrape)
            
            cost_data = None
            if isinstance(scraped_data, dict):
                cost_data = scraped_data.get('cost') or scraped_data.get('Cost')
                html_content = scraped_data.get('content') or scraped_data.get('Content') or scraped_data.get('html') or scraped_data.get('HTML') or ''
            elif isinstance(scraped_data, list) and scraped_data:
                cost_data = scraped_data[0].get('cost') or scraped_data[0].get('Cost') if isinstance(scraped_data[0], dict) else None
                html_content = scraped_data[0].get('content') or scraped_data[0].get('Content') or scraped_data[0].get('html') or scraped_data[0].get('HTML') or ''
            else:
                html_content = ''
            
            if cost_data and isinstance(cost_data, dict):
                total_cost = cost_data.get('total_cost', 0) or cost_data.get('totalCost', 0) or 0
                self.stats['spider_api_total_cost'] += total_cost
                
                breakdown = self.stats['spider_api_cost_breakdown']
                breakdown['total_cost'] += total_cost
                breakdown['compute_cost'] += cost_data.get('compute_cost', 0) or cost_data.get('computeCost', 0) or 0
                breakdown['file_cost'] += cost_data.get('file_cost', 0) or cost_data.get('fileCost', 0) or 0
                breakdown['bytes_transferred_cost'] += cost_data.get('bytes_transferred_cost', 0) or cost_data.get('bytesTransferredCost', 0) or 0
                breakdown['ai_cost'] += cost_data.get('ai_cost', 0) or cost_data.get('aiCost', 0) or 0
            
            return html_content if html_content else None
                
        except Exception as e:
            self.logger.error(f"Error in Spider API fallback for {url}: {str(e)}")
            return None

    async def _periodic_progress_update(self, phase: str, total: int, update_interval: float = 4.0):
        """
        Background task that logs progress updates every N seconds.
        
        Args:
            phase: 'fetch' or 'process'
            total: Total number of items to process in this iteration
            update_interval: Seconds between updates (default: 4.0)
        """
        phase_stats = self.stats[f'{phase}_phase']
        start_time = phase_stats['start_time']
        
        while True:
            await asyncio.sleep(update_interval)
            
            current_time = asyncio.get_event_loop().time()
            elapsed = current_time - start_time if start_time else 0
            
            if phase == 'fetch':
                # Use per-iteration counters for accurate progress reporting
                completed = phase_stats['iteration_fetched']
                failed = phase_stats['iteration_failed']
                skipped = phase_stats['iteration_skipped']
                phase_name = "FETCH"
            else:  # process
                # Use per-iteration counters for accurate progress reporting
                completed = phase_stats['iteration_processed']
                failed = 0
                skipped = 0
                phase_name = "PROCESS"
            
            remaining = total - completed - failed - skipped
            progress_pct = (completed / total * 100) if total > 0 else 0
            speed = completed / elapsed if elapsed > 0 else 0
            eta_seconds = remaining / speed if speed > 0 else 0
            
            # Format ETA
            if eta_seconds > 60:
                eta_str = f"{int(eta_seconds // 60)}m {int(eta_seconds % 60)}s"
            else:
                eta_str = f"{int(eta_seconds)}s"
            
            self.logger.info(
                f"[{phase_name} Progress] {completed}/{total} ({progress_pct:.1f}%) | "
                f"Speed: {speed:.2f}/sec | ETA: {eta_str} | "
                f"Elapsed: {int(elapsed)}s"
            )

    async def fetch_phase(self, urls_to_fetch: Set[Tuple[str, int]]) -> Dict[str, Dict]:
        """
        Phase 1: Fetch all URLs asynchronously and save raw HTML.
        Uses pipelining: processes results as they complete instead of waiting for entire batch.
        
        Args:
            urls_to_fetch: Set of (url, depth) tuples to fetch
            
        Returns:
            Dictionary mapping URL to metadata (filename, filepath, status_code)
        """
        # Reset per-iteration counters for accurate progress reporting
        self.stats['fetch_phase']['iteration_fetched'] = 0
        self.stats['fetch_phase']['iteration_failed'] = 0
        self.stats['fetch_phase']['iteration_skipped'] = 0
        
        self.stats['fetch_phase']['start_time'] = asyncio.get_event_loop().time()
        total_urls = len(urls_to_fetch)
        self.logger.info(f"Starting FETCH phase: {total_urls} URLs to fetch")
        
        session = AsyncSession()
        semaphore = asyncio.Semaphore(self.max_concurrent)
        fetch_metadata = {}
        
        # Start periodic progress updates
        progress_task = None
        if total_urls > 0:
            progress_task = asyncio.create_task(self._periodic_progress_update('fetch', total_urls))
        
        try:
            # Create tasks for all URLs
            tasks = {}
            for url, depth in urls_to_fetch:
                normalized_url = self.normalize_url(url)
                if normalized_url not in self.visited_urls:
                    task = asyncio.create_task(self.fetch_url(session, normalized_url, semaphore))
                    tasks[task] = (normalized_url, depth)
            
            # PIPELINING: Process results as they complete instead of waiting for entire batch
            # This overlaps I/O operations for better throughput
            while tasks:
                done, pending = await asyncio.wait(tasks.keys(), return_when=asyncio.FIRST_COMPLETED)
                
                for task in done:
                    url, depth = tasks.pop(task)
                    try:
                        result = task.result()
                        if result:
                            fetch_metadata[url] = result
                            fetch_metadata[url]['depth'] = depth
                    except Exception as e:
                        self.logger.error(f"Exception fetching {url}: {e}")
            
            # Cancel progress updates
            if progress_task:
                progress_task.cancel()
                try:
                    await progress_task
                except asyncio.CancelledError:
                    pass
            
            self.stats['fetch_phase']['end_time'] = asyncio.get_event_loop().time()
            duration = self.stats['fetch_phase']['end_time'] - self.stats['fetch_phase']['start_time']
            
            # Use per-iteration counters for accurate reporting
            iteration_fetched = self.stats['fetch_phase']['iteration_fetched']
            iteration_failed = self.stats['fetch_phase']['iteration_failed']
            iteration_skipped = self.stats['fetch_phase']['iteration_skipped']
            
            self.logger.info(f"FETCH phase complete:")
            self.logger.info(f"  URLs fetched: {iteration_fetched}")
            self.logger.info(f"  URLs failed: {iteration_failed}")
            self.logger.info(f"  URLs skipped: {iteration_skipped}")
            self.logger.info(f"  Duration: {duration:.2f} seconds")
            if duration > 0:
                self.logger.info(f"  Speed: {iteration_fetched/duration:.2f} URLs/second")
            
            return fetch_metadata
            
        finally:
            await session.close()

    async def process_html_file(self, url: str, metadata: Dict) -> Tuple[List[Tuple[str, int]], List[str]]:
        """
        Process a single HTML file: extract links using Selectolax (fast), convert to markdown, save link sources.
        
        Returns:
            Tuple of (list of (discovered_url, depth) tuples, list of link sources to save)
        """
        if metadata.get('type') != 'html':
            return [], []
        
        filepath = metadata['filepath']
        found_urls = []
        link_sources = []
        current_depth = metadata.get('depth', 0)
        
        try:
            # Read HTML file
            async with aiofiles.open(filepath, 'r', encoding='utf-8') as f:
                html_content = await f.read()
            
            # Parse HTML using Selectolax (fast) or BeautifulSoup (fallback)
            title = None
            links_data = []
            
            # Try Selectolax first (3-10x faster for DOM traversal)
            if SELECTOLAX_AVAILABLE:
                try:
                    tree = HTMLParser(html_content)
                    # Extract title
                    title_node = tree.css_first('title')
                    if title_node:
                        title = title_node.text(strip=True)
                    
                    # Extract links (much faster with Selectolax)
                    link_nodes = tree.css('a[href]')
                    for link_node in link_nodes:
                        href = link_node.attributes.get('href')
                        if href:
                            links_data.append({'href': href})
                except Exception as e:
                    self.logger.debug(f"Selectolax parsing failed for {url}: {e}, falling back to BeautifulSoup")
                    # Fallback to BeautifulSoup
                    soup = BeautifulSoup(html_content, PARSER)
                    title_tag = soup.find('title')
                    title = title_tag.get_text().strip() if title_tag else None
                    link_elements = soup.select('a[href]')
                    links_data = [{'href': link.get('href')} for link in link_elements]
            else:
                # Fallback to BeautifulSoup
                soup = BeautifulSoup(html_content, PARSER)
                title_tag = soup.find('title')
                title = title_tag.get_text().strip() if title_tag else None
                link_elements = soup.select('a[href]')
                links_data = [{'href': link.get('href')} for link in link_elements]
            
            # Process links
            for link in links_data:
                href = link.get('href')
                if not href:
                    continue
                    
                absolute_url = urljoin(url, href)
                normalized_absolute_url = self.normalize_url(absolute_url)
                
                if normalized_absolute_url not in self.visited_urls and self.is_valid_url(absolute_url):
                    found_urls.append((normalized_absolute_url, current_depth + 1))
                    
                    # Store in URL tree
                    if url not in self.url_tree:
                        self.url_tree[url] = set()
                    self.url_tree[url].add(normalized_absolute_url)
                    
                    # Collect link source for batch write
                    link_sources.append(f"{url} -> {normalized_absolute_url}\n")
            
            # Convert to markdown if enabled (using fast extractor, not MarkItDown)
            if self.save_markdown:
                await self.save_as_markdown(url, html_content, title, metadata.get('status_code', 200))
            
            self.stats['process_phase']['urls_processed'] += 1
            self.stats['process_phase']['iteration_processed'] += 1
            self.stats['process_phase']['links_extracted'] += len(found_urls)
            self.stats['process_phase']['iteration_links_extracted'] += len(found_urls)
            
            return found_urls, link_sources
            
        except Exception as e:
            self.logger.error(f"Error processing {url}: {str(e)}")
            return [], []

    def extract_main_content(self, html_content: str, url: str) -> Tuple[str, Optional[str]]:
        """
        Extract main content from HTML using trafilatura (preferred) or readability-lxml.
        Returns (content_text, title) tuple.
        This is much faster than full-page conversion and better for RAG.
        """
        title = None
        content = None
        
        # Try trafilatura first (fastest and most robust)
        if TRAFILATURA_AVAILABLE:
            try:
                extracted = trafilatura.extract(html_content, include_comments=False, 
                                                include_tables=True, include_images=False,
                                                output_format='markdown', url=url)
                if extracted:
                    # Extract title from HTML (trafilatura doesn't always include it in markdown)
                    try:
                        soup = BeautifulSoup(html_content, 'html.parser')
                        title_tag = soup.find('title')
                        if title_tag:
                            title = title_tag.get_text().strip()
                    except:
                        pass
                    return extracted, title
            except Exception as e:
                self.logger.debug(f"Trafilatura extraction failed: {e}, trying readability")
        
        # Fallback to readability-lxml
        if READABILITY_AVAILABLE:
            try:
                doc = Document(html_content)
                title = doc.title()
                content = doc.summary()
                if content:
                    # Convert HTML to simple markdown-like text
                    try:
                        soup = BeautifulSoup(content, 'html.parser')
                        # Convert to markdown-like format
                        markdown_parts = []
                        for element in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li', 'ul', 'ol']):
                            if element.name.startswith('h'):
                                level = int(element.name[1])
                                markdown_parts.append(f"{'#' * level} {element.get_text().strip()}\n")
                            elif element.name == 'p':
                                markdown_parts.append(f"{element.get_text().strip()}\n\n")
                            elif element.name in ['li', 'ul', 'ol']:
                                markdown_parts.append(f"- {element.get_text().strip()}\n")
                        content = '\n'.join(markdown_parts)
                    except:
                        # If conversion fails, just use text
                        soup = BeautifulSoup(content, 'html.parser')
                        content = soup.get_text(separator='\n\n', strip=True)
                    return content, title
            except Exception as e:
                self.logger.debug(f"Readability extraction failed: {e}")
        
        # Last resort: extract text with BeautifulSoup (minimal markdown)
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            title_tag = soup.find('title')
            title = title_tag.get_text().strip() if title_tag else None
            
            # Remove script, style, nav, header, footer, etc.
            for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'aside', 'noscript']):
                tag.decompose()
            
            # Get main content (try <main> or <article> first)
            main_content = soup.find('main') or soup.find('article') or soup.find('body')
            if main_content:
                # Convert to simple markdown
                content_parts = []
                for element in main_content.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li']):
                    if element.name.startswith('h'):
                        level = int(element.name[1])
                        content_parts.append(f"{'#' * level} {element.get_text().strip()}\n")
                    elif element.name == 'p':
                        content_parts.append(f"{element.get_text().strip()}\n\n")
                    elif element.name == 'li':
                        content_parts.append(f"- {element.get_text().strip()}\n")
                
                content = '\n'.join(content_parts) if content_parts else main_content.get_text(separator='\n\n', strip=True)
            else:
                content = soup.get_text(separator='\n\n', strip=True)
            
            return content, title
        except Exception as e:
            self.logger.warning(f"Fallback extraction failed: {e}")
            return "", None

    async def save_as_markdown(self, url: str, html_content: str, title: str = None, status_code: int = 200) -> None:
        """Save HTML content as markdown file using fast main-content extraction (trafilatura/readability)."""
        if not self.save_markdown:
            return
        
        try:
            # Extract main content using ProcessPoolExecutor (bypasses GIL for CPU-bound work)
            loop = asyncio.get_event_loop()
            content, extracted_title = await loop.run_in_executor(
                self.process_executor,
                _extract_main_content_standalone,
                html_content,
                url
            )
            
            # Use extracted title if available, otherwise use provided title
            final_title = extracted_title or title or 'Untitled'
            
            filename = self.get_markdown_filename(url)
            filepath = os.path.join(self.markdown_dir, filename)
            
            async with aiofiles.open(filepath, 'w', encoding='utf-8') as f:
                await f.write(f"# {final_title}\n\n")
                await f.write(f"**URL:** {url}\n\n")
                await f.write(f"**Status Code:** {status_code}\n\n")
                await f.write("---\n\n")
                await f.write(content)
            
            self.stats['process_phase']['markdown_files_saved'] += 1
            
        except Exception as e:
            self.logger.error(f"Error saving markdown for {url}: {str(e)}")

    def get_markdown_filename(self, url: str) -> str:
        """Generate a safe filename from URL for markdown files."""
        parsed_url = urlparse(url)
        path_parts = [part for part in parsed_url.path.split('/') if part]
        filename = '_'.join(path_parts) if path_parts else 'index'
        filename = re.sub(r'[^\w\-_\.]', '_', filename)
        if not filename:
            filename = 'index'
        
        # Truncate if too long (max 200 chars to leave room for directory path)
        return self._truncate_filename(filename, max_length=200, url=url, extension='.md')

    async def save_link_sources_batch(self, link_sources: List[str]) -> None:
        """Save link source information in batch for better performance."""
        if not link_sources:
            return
        try:
            async with aiofiles.open(self.link_sources_file, 'a', encoding='utf-8') as f:
                await f.writelines(link_sources)
        except Exception as e:
            self.logger.error(f"Error saving link sources batch: {str(e)}")

    async def process_phase(self, fetch_metadata: Dict[str, Dict]) -> Set[Tuple[str, int]]:
        """
        Phase 2: Process all saved HTML files.
        Uses pipelining: processes files as they complete instead of waiting for entire batch.
        
        Args:
            fetch_metadata: Dictionary mapping URL to metadata from fetch phase
            
        Returns:
            Set of (newly discovered URL, depth) tuples
        """
        # Reset per-iteration counters for accurate progress reporting
        self.stats['process_phase']['iteration_processed'] = 0
        self.stats['process_phase']['iteration_links_extracted'] = 0
        
        self.stats['process_phase']['start_time'] = asyncio.get_event_loop().time()
        html_metadata = {url: meta for url, meta in fetch_metadata.items() if meta.get('type') == 'html'}
        total_files = len(html_metadata)
        self.logger.info(f"Starting PROCESS phase: {total_files} HTML files to process")
        
        all_new_urls = set()
        all_link_sources = []
        
        # Start periodic progress updates
        progress_task = None
        if total_files > 0:
            progress_task = asyncio.create_task(self._periodic_progress_update('process', total_files))
        
        try:
            # Process files in batches with pipelining
            batch_size = 100
            
            for i in range(0, len(html_metadata), batch_size):
                batch = list(html_metadata.items())[i:i + batch_size]
                self.logger.info(f"Processing batch {i//batch_size + 1}/{(len(html_metadata)-1)//batch_size + 1} ({len(batch)} files)")
                
                # PIPELINING: Process files as they complete instead of waiting for entire batch
                tasks = {asyncio.create_task(self.process_html_file(url, metadata)): url 
                        for url, metadata in batch}
                
                while tasks:
                    done, pending = await asyncio.wait(tasks.keys(), return_when=asyncio.FIRST_COMPLETED)
                    
                    for task in done:
                        url = tasks.pop(task)
                        try:
                            result = task.result()
                            if isinstance(result, tuple) and len(result) == 2:
                                found_urls, link_sources = result
                                all_new_urls.update(found_urls)
                                all_link_sources.extend(link_sources)
                        except Exception as e:
                            self.logger.error(f"Exception processing {url}: {e}")
                
                # Batch write link sources periodically for better I/O performance
                if all_link_sources:
                    await self.save_link_sources_batch(all_link_sources)
                    all_link_sources = []
            
            # Write any remaining link sources
            if all_link_sources:
                await self.save_link_sources_batch(all_link_sources)
            
            # Cancel progress updates
            if progress_task:
                progress_task.cancel()
                try:
                    await progress_task
                except asyncio.CancelledError:
                    pass
            
            self.stats['process_phase']['end_time'] = asyncio.get_event_loop().time()
            duration = self.stats['process_phase']['end_time'] - self.stats['process_phase']['start_time']
            
            # Use per-iteration counters for accurate reporting
            iteration_processed = self.stats['process_phase']['iteration_processed']
            iteration_links_extracted = self.stats['process_phase']['iteration_links_extracted']
            
            self.logger.info(f"PROCESS phase complete:")
            self.logger.info(f"  URLs processed: {iteration_processed}")
            self.logger.info(f"  Links extracted: {iteration_links_extracted}")
            self.logger.info(f"  Markdown files saved: {self.stats['process_phase']['markdown_files_saved']}")
            self.logger.info(f"  Duration: {duration:.2f} seconds")
            if duration > 0:
                self.logger.info(f"  Speed: {iteration_processed/duration:.2f} files/second")
            
            return all_new_urls
        except Exception as e:
            # Cancel progress updates on error
            if progress_task:
                progress_task.cancel()
                try:
                    await progress_task
                except asyncio.CancelledError:
                    pass
            raise

    def get_path_parts(self, url: str) -> List[str]:
        """Get the path parts of a URL for tree visualization."""
        url_parsed = urlparse(url)
        path = url_parsed.path.rstrip('/')
        if not path:
            return []
        path_parts = [p for p in path.split('/') if p]
        return path_parts

    def write_tree(self):
        """Write tree structure to file."""
        try:
            with open(self.tree_file, 'w', encoding='utf-8') as f:
                root_parsed = urlparse(self.root_url)
                root_domain = f"{root_parsed.scheme}://{root_parsed.netloc}"
                f.write(f"{root_domain}\n")
                
                file_tree = {}
                for url in self.visited_urls:
                    path_parts = self.get_path_parts(url)
                    current = file_tree
                    for part in path_parts:
                        if part not in current:
                            current[part] = {}
                        current = current[part]
                
                def write_subtree(tree, prefix=""):
                    items = sorted(tree.keys())
                    for i, item in enumerate(items):
                        is_last = i == len(items) - 1
                        
                        if is_last:
                            f.write(f"{prefix}└── {item}\n")
                            new_prefix = prefix + "    "
                        else:
                            f.write(f"{prefix}├── {item}\n")
                            new_prefix = prefix + "│   "
                        
                        write_subtree(tree[item], new_prefix)
                
                write_subtree(file_tree)
                
        except Exception as e:
            self.logger.error(f"Error writing tree: {str(e)}")

    async def scrape(self, resume: bool = True):
        """
        Main scraping method with separated fetch and process phases.
        
        Args:
            resume: If True, resume from existing link_results.txt
        """
        # Track total start time
        total_start_time = asyncio.get_event_loop().time()
        
        # Load existing URLs if resuming
        existing_urls_in_file = set()
        if resume:
            if os.path.exists(self.results_file):
                with open(self.results_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        url = line.strip()
                        if url and url.startswith(('http://', 'https://')):
                            normalized_url = self.normalize_url(url)
                            existing_urls_in_file.add(normalized_url)
                            self.visited_urls.add(normalized_url)
        
        # Initialize link sources file
        link_sources_mode = 'a' if resume and existing_urls_in_file else 'w'
        async with aiofiles.open(self.link_sources_file, link_sources_mode) as f:
            if link_sources_mode == 'w':
                await f.write("# Link Sources: Shows which page discovered which link\n")
                await f.write("# Format: source_url -> discovered_url\n\n")
        
        # Start with root URL
        normalized_root_url = self.normalize_url(self.root_url)
        urls_to_fetch = {(normalized_root_url, 0)} if normalized_root_url not in self.visited_urls else set()
        
        file_mode = 'a' if resume and existing_urls_in_file else 'w'
        
        async with aiofiles.open(self.results_file, file_mode) as f:
            while urls_to_fetch:
                # PHASE 1: Fetch all URLs and save raw HTML
                fetch_metadata = await self.fetch_phase(urls_to_fetch)
                
                # Write fetched URLs to results file
                for url, metadata in fetch_metadata.items():
                    if url not in existing_urls_in_file:
                        await f.write(f"{url}\n")
                        existing_urls_in_file.add(url)
                
                # PHASE 2: Process all HTML files
                new_urls_with_depth = await self.process_phase(fetch_metadata)
                
                # Filter new URLs by depth and validity
                urls_to_fetch = set()
                for url, depth in new_urls_with_depth:
                    if depth <= self.max_depth and url not in self.visited_urls:
                        urls_to_fetch.add((url, depth))
                
                self.logger.info(f"Discovered {len(new_urls_with_depth)} new URLs, {len(urls_to_fetch)} will be fetched in next iteration")
                
                if not urls_to_fetch:
                    self.logger.info("No more URLs to fetch. Scraping complete.")
                    break
        
        # Write tree structure
        self.write_tree()
        
        # Calculate total runtime
        total_end_time = asyncio.get_event_loop().time()
        total_duration = total_end_time - total_start_time
        
        # Calculate pages/sec
        total_pages = self.stats['process_phase']['urls_processed']
        pages_per_second = total_pages / total_duration if total_duration > 0 else 0
        
        # Format duration
        minutes = int(total_duration // 60)
        seconds = total_duration % 60
        
        # Log final statistics
        self.stats_logger.info("=" * 60)
        self.stats_logger.info("SCRAPING COMPLETED - FINAL STATISTICS")
        self.stats_logger.info("=" * 60)
        self.stats_logger.info(f"Total Runtime: {minutes}m {seconds:.2f}s ({total_duration:.2f} seconds)")
        self.stats_logger.info(f"Total Pages Processed: {total_pages}")
        self.stats_logger.info(f"Overall Speed: {pages_per_second:.2f} pages/second")
        self.stats_logger.info("")
        self.stats_logger.info(f"Fetch Phase:")
        self.stats_logger.info(f"  URLs fetched: {self.stats['fetch_phase']['urls_fetched']}")
        self.stats_logger.info(f"  URLs failed: {self.stats['fetch_phase']['urls_failed']}")
        self.stats_logger.info(f"  URLs skipped: {self.stats['fetch_phase']['urls_skipped']}")
        self.stats_logger.info(f"Process Phase:")
        self.stats_logger.info(f"  URLs processed: {self.stats['process_phase']['urls_processed']}")
        self.stats_logger.info(f"  Links extracted: {self.stats['process_phase']['links_extracted']}")
        self.stats_logger.info(f"  Markdown files saved: {self.stats['process_phase']['markdown_files_saved']}")
        
        if self.stats['spider_api_total_cost'] > 0:
            self.stats_logger.info(f"Spider API total cost: ${self.stats['spider_api_total_cost']:.6f}")
        
        # Cleanup ProcessPoolExecutor
        self.process_executor.shutdown(wait=True)


def main():
    """Example usage"""
    root_url = "https://www.sjsu.edu/cmpe/faculty/"
    max_depth = 5
    verify_ssl = False
    spider_api_key = "sk-909227fc-d3a0-441e-a58b-37b6ac19812b"  # Optional
    save_markdown = True
    scrape_directory = True
    max_concurrent = 100  # Maximum concurrent requests during fetch phase
    
    scraper = WebScraperOptimized(
        root_url=root_url,
        max_depth=max_depth,
        verify_ssl=verify_ssl,
        spider_api_key=spider_api_key,
        save_markdown=save_markdown,
        scrape_directory=scrape_directory,
        max_concurrent=max_concurrent
    )
    
    asyncio.run(scraper.scrape(resume=True))


if __name__ == "__main__":
    main()

