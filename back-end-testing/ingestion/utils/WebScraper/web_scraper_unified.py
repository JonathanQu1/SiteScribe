import asyncio
from curl_cffi import requests
from curl_cffi.requests import AsyncSession
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import os
from typing import Set, List, Optional
import logging
import aiofiles
import certifi
from treelib import Tree
import re
from markdownify import markdownify as md
from spider import Spider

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

class WebScraperUnified:
    def __init__(self, root_url: str, max_depth: int, 
                 verify_ssl: bool = True, spider_api_key: Optional[str] = None, 
                 save_markdown: bool = True, scrape_directory: bool = False,
                 download_files: bool = False):
        """
        Unified web scraper that uses curl_cffi as primary method and falls back to Spider API.
        
        Outputs 4 files/directories:
        1. link_results.txt - List of all scraped URLs
        2. website_tree.txt - Tree structure of the website
        3. raw_html/ - Raw HTML files for each page
        4. markdown_content/ - Processed markdown files (if enabled)
        5. downloaded_files/ - Downloaded document files (if download_files=True)
        
        Args:
            root_url: The root URL to start scraping from
            max_depth: Maximum depth for recursive crawling
            verify_ssl: Whether to verify SSL certificates
            spider_api_key: API key for Spider API fallback (optional)
            save_markdown: Whether to save pages as markdown files
            scrape_directory: If True and root_url points to a file, expand to scrape entire directory
            download_files: If True, download document files (PDF, DOCX, etc.) instead of excluding them
        """
        # Store original URL for reference
        original_url = root_url
        
        # If scrape_directory is True and root_url is a file, expand to parent directory
        if scrape_directory:
            parsed = urlparse(root_url)
            path = parsed.path
            
            # Check if URL points to a file (has an extension)
            # Common file extensions for web pages
            file_extensions = ('.html', '.htm', '.php', '.aspx', '.jsp', '.xhtml')
            if path and any(path.lower().endswith(ext) for ext in file_extensions):
                # Extract directory path
                path_parts = path.rstrip('/').split('/')
                if len(path_parts) > 1:
                    # Remove the filename, keep the directory
                    directory_path = '/'.join(path_parts[:-1])
                else:
                    # Root level file, use root directory
                    directory_path = '/'
                
                if not directory_path.endswith('/'):
                    directory_path += '/'
                
                # Reconstruct URL with directory path
                root_url = f"{parsed.scheme}://{parsed.netloc}{directory_path}"
                if parsed.query:
                    root_url += f"?{parsed.query}"
        
        self.root_url = root_url
        self.max_depth = max_depth
        self.verify_ssl = verify_ssl
        self.save_markdown = save_markdown
        self.download_files = download_files
        self.visited_urls: Set[str] = set()
        
        # Document extensions that can be downloaded when download_files=True
        self.download_extensions = ('.pdf', '.docx', '.txt', '.doc', '.xlsx', '.xls', '.pptx', '.ppt')
        
        # Get domain name from root_url for organizing files
        domain_name = urlparse(root_url).netloc.replace(':', '_')
        self.data_dir = os.path.join(domain_name, "data-source")
        
        # Update paths to use domain-specific directory
        self.results_file = os.path.join(self.data_dir, "link_results.txt")
        self.tree_file = os.path.join(self.data_dir, "website_tree.txt")
        self.raw_html_dir = os.path.join(self.data_dir, "raw_html")
        self.markdown_dir = os.path.join(self.data_dir, "markdown_content")
        self.downloads_dir = os.path.join(self.data_dir, "downloaded_files")
        self.url_tree = {}  # Store parent-child relationships
        self.tree = Tree()  # Initialize tree
        
        # Create necessary directories
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.raw_html_dir, exist_ok=True)  # Always create raw_html directory
        if save_markdown:
            os.makedirs(self.markdown_dir, exist_ok=True)
        if download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)
        
        # Setup logging first (needed for Spider API initialization logging)
        self.setup_logging()
        
        # Log directory expansion if it happened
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

        # Add AsyncSession
        self.session = AsyncSession()
        self.request_options = {
            "impersonate": "chrome110",
            "timeout": 30
        }

        # Pre-compile regex patterns for better performance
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
        
        # Compile regex patterns once during initialization
        self.path_regex = re.compile(self.path_patterns, re.IGNORECASE)
        
        # Cache the root domain and path
        self._root_parsed = urlparse(root_url)
        self._root_path = self._root_parsed.path
        if not self._root_path.endswith('/'):
            self._root_path += '/'
        
        # If root path is just '/', allow all paths on the domain
        # Otherwise, restrict to paths starting with root_path
        self._restrict_to_root_path = self._root_path != '/'
            
        # Excluded extensions (non-HTML/web page files)
        # Note: .php, .aspx, .jsp, .html, .htm are web pages and should NOT be excluded
        # If download_files=True, document extensions (.pdf, .docx, etc.) are NOT excluded
        self.excluded_extensions = {
            '.js', '.css', '.jpg', '.jpeg', '.png', '.gif', '.ico',
            '.svg', '.woff', '.woff2', '.ttf', '.eot', '.mp4', '.webp', '.map',
            '.zip', '.rar'
        }
        # Add document extensions to excluded list only if download_files is False
        if not download_files:
            self.excluded_extensions.update(self.download_extensions)

    def setup_logging(self):
        """Setup logging configuration - console only (no file logs)"""
        # Configure logging format with more details
        log_format = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s'
        date_format = '%Y-%m-%d %H:%M:%S'
        
        # Create formatter
        formatter = logging.Formatter(log_format, date_format)
        
        # Setup console handler only (no file logs)
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.INFO)
        
        # Configure root logger
        self.logger = logging.getLogger('WebScraperUnified')
        self.logger.setLevel(logging.DEBUG)
        
        # Add console handler only
        self.logger.addHandler(console_handler)
        
        # Create stats logger (also console only)
        self.stats_logger = logging.getLogger('WebScraperUnified.Stats')
        self.stats_logger.addHandler(console_handler)
        
        # Initialize statistics
        self.stats = {
            'urls_processed': 0,
            'urls_skipped': 0,
            'urls_failed': 0,
            'urls_fallback_spider': 0,
            'raw_html_files_saved': 0,
            'markdown_files_saved': 0,
            'files_downloaded': 0,
            'start_time': None,
            'end_time': None
        }

    def is_valid_url(self, url: str) -> bool:
        """Optimized URL validation with logging."""
        try:
            # Quick check for obvious non-http(s) URLs
            if not url.startswith(('http://', 'https://')):
                self.logger.debug(f"Skipped non-http(s) URL: {url}")
                return False

            # Parse URL once
            url_parsed = urlparse(url)
            
            # Log each validation step
            if url_parsed.netloc != self._root_parsed.netloc:
                self.logger.debug(f"Skipped different domain: {url_parsed.netloc}")
                return False
                
            path_lower = url_parsed.path.lower()
            if any(path_lower.endswith(ext) for ext in self.excluded_extensions):
                self.logger.debug(f"Skipped excluded extension: {url}")
                return False
            
            # Only restrict to root path if root_path is not just '/'
            # This allows crawling the entire domain when root URL is domain root
            if self._restrict_to_root_path and not url_parsed.path.startswith(self._root_path):
                self.logger.debug(f"Skipped non-root path: {url} (root_path: {self._root_path})")
                return False
            
            if self.path_regex.search(url_parsed.path):
                self.logger.debug(f"Skipped excluded pattern: {url}")
                return False
                
            if url_parsed.query:
                query_params = set(param.split('=')[0] for param in url_parsed.query.split('&'))
                if any(param.startswith(excluded) for excluded in self.query_params for param in query_params):
                    self.logger.debug(f"Skipped excluded query param: {url}")
                    return False
            
            if url_parsed.fragment:
                self.logger.debug(f"Skipped URL with fragment: {url}")
                return False
                
            return True
            
        except Exception as e:
            self.logger.error(f"Error validating URL {url}: {str(e)}", exc_info=True)
            return False

    def get_html_filename(self, url: str) -> str:
        """Generate a safe filename from URL for HTML files."""
        parsed_url = urlparse(url)
        path_parts = [part for part in parsed_url.path.split('/') if part]
        filename = '_'.join(path_parts) if path_parts else 'index'
        filename = re.sub(r'[^\w\-_\.]', '_', filename)
        if not filename:
            filename = 'index'
        # Ensure .html extension
        if not filename.endswith('.html'):
            filename += '.html'
        return filename

    def is_document_file(self, url: str) -> bool:
        """Check if URL points to a document file that should be downloaded."""
        if not self.download_files:
            return False
        url_parsed = urlparse(url)
        path_lower = url_parsed.path.lower()
        return any(path_lower.endswith(ext) for ext in self.download_extensions)

    async def download_file(self, url: str) -> None:
        """Download a document file asynchronously."""
        try:
            response = await self.session.get(url, **self.request_options)
            if response.status_code == 200:
                # Get filename from URL
                url_parsed = urlparse(url)
                filename = os.path.basename(url_parsed.path)
                if not filename:
                    # If no filename in path, generate one from URL
                    path_parts = [part for part in url_parsed.path.split('/') if part]
                    filename = '_'.join(path_parts) if path_parts else 'download'
                    # Try to preserve extension
                    for ext in self.download_extensions:
                        if url_parsed.path.lower().endswith(ext):
                            filename += ext
                            break
                
                filepath = os.path.join(self.downloads_dir, filename)
                async with aiofiles.open(filepath, 'wb') as f:
                    await f.write(response.content)
                self.logger.info(f"Downloaded file: {filepath} from {url}")
                self.stats['files_downloaded'] += 1
            else:
                self.logger.warning(f"Failed to download {url}: status code {response.status_code}")
        except Exception as e:
            self.logger.error(f"Error downloading {url}: {str(e)}", exc_info=True)

    async def save_raw_html(self, url: str, html_content: str) -> None:
        """Save raw HTML content to file."""
        try:
            # Generate filename
            filename = self.get_html_filename(url)
            filepath = os.path.join(self.raw_html_dir, filename)
            
            # Write HTML file
            async with aiofiles.open(filepath, 'w', encoding='utf-8') as f:
                await f.write(html_content)
            
            self.logger.info(f"Saved raw HTML to: {filepath}")
            self.stats['raw_html_files_saved'] += 1
            
        except Exception as e:
            self.logger.error(f"Error saving raw HTML for {url}: {str(e)}", exc_info=True)

    async def fallback_to_spider(self, url: str) -> Optional[str]:
        """
        Fallback to Spider API when curl_cffi returns no content.
        Returns HTML content if successful, None otherwise.
        Runs synchronous Spider API calls in executor to avoid blocking.
        """
        if not self.spider_app:
            self.logger.debug("Spider API not available, skipping fallback")
            return None
        
        try:
            self.logger.info(f"Falling back to Spider API for URL: {url}")
            self.stats['urls_fallback_spider'] += 1
            
            # Run synchronous Spider API call in executor
            def _spider_scrape():
                params = {
                    'request': 'chrome',
                    'render': True,
                    'wait': 3000,
                }
                return self.spider_app.scrape_url(url, params=params)
            
            # Execute in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            scraped_data = await loop.run_in_executor(None, _spider_scrape)
            
            # Handle different response structures
            if isinstance(scraped_data, dict):
                html_content = scraped_data.get('content') or scraped_data.get('Content') or scraped_data.get('html') or scraped_data.get('HTML') or ''
            elif isinstance(scraped_data, list) and scraped_data:
                html_content = scraped_data[0].get('content') or scraped_data[0].get('Content') or scraped_data[0].get('html') or scraped_data[0].get('HTML') or ''
            else:
                html_content = ''
            
            if html_content:
                self.logger.info(f"Successfully retrieved content via Spider API for {url}")
                return html_content
            else:
                self.logger.warning(f"Spider API returned no content for {url}")
                return None
                
        except Exception as e:
            self.logger.error(f"Error in Spider API fallback for {url}: {str(e)}", exc_info=True)
            return None

    def get_markdown_filename(self, url: str) -> str:
        """Generate a safe filename from URL for markdown files."""
        parsed_url = urlparse(url)
        path_parts = [part for part in parsed_url.path.split('/') if part]
        filename = '_'.join(path_parts) if path_parts else 'index'
        filename = re.sub(r'[^\w\-_\.]', '_', filename)
        if not filename:
            filename = 'index'
        return f"{filename}.md"

    async def save_as_markdown(self, url: str, html_content: str, title: str = None, status_code: int = 200) -> None:
        """Save HTML content as markdown file."""
        if not self.save_markdown:
            return
        
        try:
            # Convert HTML to markdown
            markdown_content = md(html_content, heading_style="ATX")
            
            # Generate filename
            filename = self.get_markdown_filename(url)
            filepath = os.path.join(self.markdown_dir, filename)
            
            # Write markdown file
            async with aiofiles.open(filepath, 'w', encoding='utf-8') as f:
                await f.write(f"# {title or 'Untitled'}\n\n")
                await f.write(f"**URL:** {url}\n\n")
                await f.write(f"**Status Code:** {status_code}\n\n")
                await f.write("---\n\n")
                await f.write(markdown_content)
            
            self.logger.info(f"Saved markdown to: {filepath}")
            self.stats['markdown_files_saved'] += 1
            
        except Exception as e:
            self.logger.error(f"Error saving markdown for {url}: {str(e)}", exc_info=True)

    def get_relative_path(self, url: str) -> str:
        """Extract the relative path from URL for tree visualization."""
        root_parsed = urlparse(self.root_url)
        url_parsed = urlparse(url)
        
        root_path = root_parsed.path
        if not root_path.endswith('/'):
            root_path += '/'
            
        url_path = url_parsed.path
        if not url_path.endswith('/'):
            url_path += '/'
            
        # Get relative path by removing root path
        relative = url_path[len(root_path):] if url_path.startswith(root_path) else url_path
        return relative.rstrip('/')

    def get_path_parts(self, url: str) -> List[str]:
        """Get the path parts of a URL for tree visualization."""
        url_parsed = urlparse(url)
        path = url_parsed.path.rstrip('/')
        if not path:
            return []
        # Remove leading slash and split
        path_parts = [p for p in path.split('/') if p]
        return path_parts

    def write_tree(self):
        """Write tree structure to file in a format similar to the Unix tree command."""
        try:
            with open(self.tree_file, 'w', encoding='utf-8') as f:
                # Write the root URL as the first line
                root_parsed = urlparse(self.root_url)
                root_domain = f"{root_parsed.scheme}://{root_parsed.netloc}"
                f.write(f"{root_domain}\n")
                
                # Build a file-tree structure from all visited URLs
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
                        
                        # Choose the appropriate prefix characters
                        if is_last:
                            f.write(f"{prefix}└── {item}\n")
                            new_prefix = prefix + "    "
                        else:
                            f.write(f"{prefix}├── {item}\n")
                            new_prefix = prefix + "│   "
                        
                        # Recursively process children
                        write_subtree(tree[item], new_prefix)
                
                # Start the recursive tree writing from root
                write_subtree(file_tree)
                
        except Exception as e:
            self.logger.error(f"Error writing tree: {str(e)}")

    async def process_url(self, url: str, depth: int) -> List[str]:
        """
        Process a URL and return list of found URLs with enhanced logging.
        Falls back to Spider API if curl_cffi returns no content.
        """
        if url in self.visited_urls:
            self.stats['urls_skipped'] += 1
            self.logger.debug(f"Skipping already visited URL: {url}")
            return []

        if depth > self.max_depth:
            self.stats['urls_skipped'] += 1
            self.logger.debug(f"Skipping URL due to depth limit: {url}")
            return []

        self.visited_urls.add(url)
        found_urls = []
        html_content = None
        title = None
        status_code = 200

        try:
            self.logger.info(f"Processing URL (depth {depth}): {url}")
            
            # Check if this is a document file that should be downloaded
            if self.is_document_file(url):
                await self.download_file(url)
                self.stats['urls_processed'] += 1
                self.logger.info(f"Downloaded document file: {url}")
                return []  # Don't try to extract links from document files
            
            # Try curl_cffi with retries (up to 3 attempts for rate limiting)
            max_retries = 3
            response = None
            status_code = None
            html_content = None
            
            for attempt in range(max_retries):
                try:
                    response = await self.session.get(url, **self.request_options)
                    status_code = response.status_code
                    
                    if status_code == 200:
                        # Success! Break out of retry loop
                        html_content = response.text if hasattr(response, 'text') else ''
                        break
                    else:
                        # Non-200 status code - retry if we have attempts left
                        if attempt < max_retries - 1:
                            # Exponential backoff: wait 1s, 2s, 4s
                            wait_time = 2 ** attempt
                            self.logger.warning(
                                f"Non-200 status code ({status_code}) for URL: {url}. "
                                f"Retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})..."
                            )
                            await asyncio.sleep(wait_time)
                        else:
                            # Last attempt failed
                            self.logger.warning(
                                f"Non-200 status code ({status_code}) for URL: {url} after {max_retries} attempts"
                            )
                except Exception as e:
                    if attempt < max_retries - 1:
                        wait_time = 2 ** attempt
                        self.logger.warning(
                            f"Error fetching {url} (attempt {attempt + 1}/{max_retries}): {str(e)}. "
                            f"Retrying in {wait_time}s..."
                        )
                        await asyncio.sleep(wait_time)
                    else:
                        self.logger.error(f"Failed to fetch {url} after {max_retries} attempts: {str(e)}")
                        self.stats['urls_failed'] += 1
                        return []
            
            # If we still don't have a 200 response after retries
            if status_code != 200:
                # 404 is a legitimate "not found" - skip it, don't waste Spider API calls
                if status_code == 404:
                    self.logger.info(f"Skipping 404 URL after retries: {url}")
                    self.stats['urls_skipped'] += 1
                    return []
                
                # For other non-200 status codes (429, 500, 503, etc.), try Spider API as last resort
                if self.spider_app:
                    self.logger.info(f"All retries exhausted for {url} (status {status_code}), falling back to Spider API...")
                    html_content = await self.fallback_to_spider(url)
                    if html_content:
                        status_code = 200  # Consider it successful if Spider API worked
                    else:
                        self.stats['urls_failed'] += 1
                        return []
                else:
                    self.stats['urls_failed'] += 1
                    return []
            
            # Check content type only if we got content from curl_cffi
            content_type = response.headers.get('content-type', '').lower() if response else ''
            if 'text/html' not in content_type:
                self.logger.debug(f"Skipping non-HTML content type ({content_type}): {url}")
                return []
            
            # Check if content is empty or too short (likely a problem)
            if not html_content or len(html_content.strip()) < 100:
                self.logger.warning(f"curl_cffi returned empty or minimal HTML content for {url}, trying Spider API fallback...")
                spider_content = await self.fallback_to_spider(url)
                
                if spider_content and len(spider_content) > len(html_content or ''):
                    # Spider API got better content, use it
                    html_content = spider_content
                elif not html_content:
                    self.stats['urls_failed'] += 1
                    self.logger.warning(f"No content retrieved for {url} from either method")
                    return []

            # Parse HTML and extract links
            soup = BeautifulSoup(html_content, PARSER)
            
            # Extract title if available
            title_tag = soup.find('title')
            if title_tag:
                title = title_tag.get_text().strip()
            
            # Get text content (without HTML tags) to check if it's meaningful
            text_content = soup.get_text(strip=True)
            
            # Check if we have meaningful text content
            # Only trigger fallback if content is actually minimal (< 200 chars)
            # Don't check link count - a page can have lots of content but few crawlable links
            links = soup.select('a[href]')
            self.logger.debug(f"Found {len(links)} links on page: {url}")
            
            # Only use Spider API fallback if content is actually minimal (not based on link count)
            if self.spider_app and len(text_content) < 200:
                self.logger.warning(
                    f"curl_cffi returned minimal content (text: {len(text_content)} chars) for {url}, trying Spider API fallback..."
                )
                spider_content = await self.fallback_to_spider(url)
                if spider_content and len(spider_content) > len(html_content):
                    # Spider API got better content, use it
                    html_content = spider_content
                    soup = BeautifulSoup(html_content, PARSER)
                    text_content = soup.get_text(strip=True)
                    title_tag = soup.find('title')
                    if title_tag:
                        title = title_tag.get_text().strip()
                    links = soup.select('a[href]')
                    self.logger.info(f"Spider API provided better content: {len(text_content)} chars, {len(links)} links")

            for link in links:
                href = link.get('href')
                if not href:
                    continue
                    
                absolute_url = urljoin(url, href)
                
                if absolute_url not in self.visited_urls and self.is_valid_url(absolute_url):
                    found_urls.append(absolute_url)
                    
                    if url not in self.url_tree:
                        self.url_tree[url] = set()
                    self.url_tree[url].add(absolute_url)

            # Save raw HTML (always save)
            if html_content:
                await self.save_raw_html(url, html_content)
            
            # Save as markdown if enabled
            if html_content and self.save_markdown:
                await self.save_as_markdown(url, html_content, title, status_code)

            self.stats['urls_processed'] += 1
            self.logger.info(f"Successfully processed URL {url}. Found {len(found_urls)} valid links.")
            return found_urls

        except Exception as e:
            self.stats['urls_failed'] += 1
            self.logger.error(f"Error processing {url}: {str(e)}", exc_info=True)
            
            # Try fallback on exception if we have Spider API
            if self.spider_app:
                try:
                    html_content = await self.fallback_to_spider(url)
                    if html_content:
                        # Try to extract links from fallback content
                        soup = BeautifulSoup(html_content, PARSER)
                        links = soup.select('a[href]')
                        for link in links:
                            href = link.get('href')
                            if href:
                                absolute_url = urljoin(url, href)
                                if absolute_url not in self.visited_urls and self.is_valid_url(absolute_url):
                                    found_urls.append(absolute_url)
                                    if url not in self.url_tree:
                                        self.url_tree[url] = set()
                                    self.url_tree[url].add(absolute_url)
                        
                        # Save raw HTML (always save)
                        if html_content:
                            await self.save_raw_html(url, html_content)
                        
                        # Save markdown if enabled
                        if self.save_markdown:
                            title_tag = soup.find('title')
                            title = title_tag.get_text().strip() if title_tag else None
                            await self.save_as_markdown(url, html_content, title, 200)
                        
                        self.stats['urls_processed'] += 1
                        self.logger.info(f"Successfully processed URL {url} via fallback. Found {len(found_urls)} valid links.")
                        return found_urls
                except Exception as fallback_error:
                    self.logger.error(f"Fallback also failed for {url}: {str(fallback_error)}")
            
            return []

    async def scrape(self):
        """Main scraping method with enhanced logging."""
        self.stats['start_time'] = asyncio.get_event_loop().time()
        self.logger.info(f"Starting scrape of {self.root_url} with max depth {self.max_depth}")
        
        try:
            urls_to_process = {(self.root_url, 0)}
            all_urls = []
            
            async with aiofiles.open(self.results_file, 'w') as f:
                while urls_to_process:
                    batch_size = min(20, len(urls_to_process))
                    current_batch = list(urls_to_process)[:batch_size]
                    urls_to_process = set(list(urls_to_process)[batch_size:])

                    self.logger.info(f"Processing batch of {batch_size} URLs")
                    tasks = [self.process_url(url, depth) for url, depth in current_batch]
                    results = await asyncio.gather(*tasks)
                    
                    for url, _ in current_batch:
                        all_urls.append(url)
                        await f.write(f"{url}\n")
                    
                    for result_urls, (_, depth) in zip(results, current_batch):
                        new_urls = {(url, depth + 1) for url in result_urls 
                                  if url not in self.visited_urls}
                        urls_to_process.update(new_urls)
                        
                    self.logger.info(f"Batch complete. Queue size: {len(urls_to_process)}")
                    
            self.stats['end_time'] = asyncio.get_event_loop().time()
            duration = self.stats['end_time'] - self.stats['start_time']
            
            # Log final statistics
            self.stats_logger.info("Scraping completed. Final statistics:")
            self.stats_logger.info(f"Total URLs processed: {self.stats['urls_processed']}")
            self.stats_logger.info(f"Total URLs skipped: {self.stats['urls_skipped']}")
            self.stats_logger.info(f"Total URLs failed: {self.stats['urls_failed']}")
            self.stats_logger.info(f"Total URLs using Spider API fallback: {self.stats['urls_fallback_spider']}")
            self.stats_logger.info(f"Total raw HTML files saved: {self.stats['raw_html_files_saved']}")
            self.stats_logger.info(f"Total markdown files saved: {self.stats['markdown_files_saved']}")
            if self.download_files:
                self.stats_logger.info(f"Total files downloaded: {self.stats['files_downloaded']}")
            self.stats_logger.info(f"Total duration: {duration:.2f} seconds")
            if duration > 0:
                self.stats_logger.info(f"Average processing speed: {self.stats['urls_processed']/duration:.2f} URLs/second")
            
            self.logger.info("Scraping completed successfully")

        except Exception as e:
            self.logger.error("Fatal error during scraping", exc_info=True)
            raise
        finally:
            await self.session.close()

def main():
    # Example usage
    # Use domain root to crawl entire site, or specific path to limit scope
    root_url = "https://docs.aws.amazon.com/ec2/latest/instancetypes/instance-types.html"
    # root_url = "https://docs.aws.amazon.com/ec2/"  # Specific path - will only crawl EC2 docs
    max_depth = 4
    verify_ssl = False  # Set to False to bypass SSL verification
    spider_api_key = "sk-909227fc-d3a0-441e-a58b-37b6ac19812b"  # Optional: set to None to disable fallback
    save_markdown = True  # Save pages as markdown files
    scrape_directory = True  # If True, expands file URLs to scrape entire directory
    
    # With scrape_directory=True, the file URL above will be expanded to:
    # https://docs.aws.amazon.com/ec2/latest/instancetypes/
    # This will scrape all content in that directory
    
    # Outputs will be saved to: domain_name/data-source/
    # - link_results.txt
    # - website_tree.txt
    # - raw_html/ (HTML files)
    # - markdown_content/ (Markdown files, if enabled)

    scraper = WebScraperUnified(
        root_url=root_url,
        max_depth=max_depth,
        verify_ssl=verify_ssl,
        spider_api_key=spider_api_key,
        save_markdown=save_markdown,
        scrape_directory=scrape_directory
    )
    asyncio.run(scraper.scrape())
    scraper.write_tree()

if __name__ == "__main__":
    main()

