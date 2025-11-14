import asyncio
from curl_cffi import requests
from curl_cffi.requests import AsyncSession
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import os
from typing import Set, List
import logging
import aiofiles
import certifi
from treelib import Tree
import re

class WebScraper:
    def __init__(self, root_url: str, max_depth: int, download_files: bool = False, verify_ssl: bool = True):
        self.root_url = root_url
        self.max_depth = max_depth
        self.download_files = download_files
        self.verify_ssl = verify_ssl
        self.visited_urls: Set[str] = set()
        self.download_extensions = ('.pdf', '.docx', '.txt', '.doc', '.xlsx', '.xls')
        
        # Get domain name from root_url for organizing files
        domain_name = urlparse(root_url).netloc.replace(':', '_')
        self.data_dir = os.path.join(domain_name, "data-source")
        
        # Update paths to use domain-specific directory
        self.results_file = os.path.join(self.data_dir, "link_results.txt")
        self.tree_file = os.path.join(self.data_dir, "website_tree.txt")
        self.downloads_dir = os.path.join(self.data_dir, "downloaded_files")
        self.url_tree = {}  # Store parent-child relationships
        self.tree = Tree()  # Initialize tree
        
        # Create necessary directories
        os.makedirs(self.data_dir, exist_ok=True)
        if download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)
        
        # Setup logging
        self.setup_logging()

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
            
        # Combine download and excluded extensions
        self.excluded_extensions = {
            '.php', '.js', '.css', '.jpg', '.jpeg', '.png', '.gif', '.ico',
            '.svg', '.woff', '.woff2', '.ttf', '.eot', '.mp4', '.webp', '.map'
        }
        if not download_files:
            self.excluded_extensions.update(self.download_extensions)

    def setup_logging(self):
        """Setup enhanced logging configuration"""
        # Create logs directory inside data_dir
        self.logs_dir = os.path.join(self.data_dir, "logs")
        os.makedirs(self.logs_dir, exist_ok=True)
        
        # Create different log files for different purposes
        log_file = os.path.join(self.logs_dir, "scraper.log")
        error_file = os.path.join(self.logs_dir, "errors.log")
        stats_file = os.path.join(self.logs_dir, "stats.log")
        
        # Configure logging format with more details
        log_format = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s'
        date_format = '%Y-%m-%d %H:%M:%S'
        
        # Create formatter
        formatter = logging.Formatter(log_format, date_format)
        
        # Setup file handlers
        file_handler = logging.FileHandler(log_file)
        file_handler.setFormatter(formatter)
        file_handler.setLevel(logging.INFO)
        
        error_handler = logging.FileHandler(error_file)
        error_handler.setFormatter(formatter)
        error_handler.setLevel(logging.ERROR)
        
        stats_handler = logging.FileHandler(stats_file)
        stats_handler.setFormatter(formatter)
        stats_handler.setLevel(logging.INFO)
        
        # Setup console handler
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.INFO)
        
        # Configure root logger
        self.logger = logging.getLogger('WebScraper')
        self.logger.setLevel(logging.DEBUG)
        
        # Add handlers
        self.logger.addHandler(file_handler)
        self.logger.addHandler(error_handler)
        self.logger.addHandler(console_handler)
        
        # Create stats logger
        self.stats_logger = logging.getLogger('WebScraper.Stats')
        self.stats_logger.addHandler(stats_handler)
        
        # Initialize statistics
        self.stats = {
            'urls_processed': 0,
            'urls_skipped': 0,
            'urls_failed': 0,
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
            
            if not url_parsed.path.startswith(self._root_path):
                self.logger.debug(f"Skipped non-root path: {url}")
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

    async def download_file(self, url: str) -> None:
        """Download file asynchronously."""
        try:
            response = await self.session.get(url, **self.request_options)
            if response.status_code == 200:
                filename = os.path.join(self.downloads_dir, url.split('/')[-1])
                async with aiofiles.open(filename, 'wb') as f:
                    await f.write(response.content)
                self.logger.info(f"Downloaded: {filename} from {url}")
        except Exception as e:
            self.logger.error(f"Error downloading {url}: {str(e)}")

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
        """Process a URL and return list of found URLs with enhanced logging."""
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

        try:
            self.logger.info(f"Processing URL (depth {depth}): {url}")
            response = await self.session.get(url, **self.request_options)
            
            if response.status_code != 200:
                self.stats['urls_failed'] += 1
                self.logger.warning(f"Non-200 status code ({response.status_code}) for URL: {url}")
                return []

            content_type = response.headers.get('content-type', '').lower()
            if 'text/html' not in content_type:
                self.logger.debug(f"Skipping non-HTML content type ({content_type}): {url}")
                return []

            soup = BeautifulSoup(response.text, 'lxml')
            links = soup.select('a[href]')
            self.logger.debug(f"Found {len(links)} links on page: {url}")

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

            self.stats['urls_processed'] += 1
            self.logger.info(f"Successfully processed URL {url}. Found {len(found_urls)} valid links.")
            return found_urls

        except Exception as e:
            self.stats['urls_failed'] += 1
            self.logger.error(f"Error processing {url}: {str(e)}", exc_info=True)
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
            self.stats_logger.info(f"Total files downloaded: {self.stats['files_downloaded']}")
            self.stats_logger.info(f"Total duration: {duration:.2f} seconds")
            self.stats_logger.info(f"Average processing speed: {self.stats['urls_processed']/duration:.2f} URLs/second")
            
            self.logger.info("Scraping completed successfully")

        except Exception as e:
            self.logger.error("Fatal error during scraping", exc_info=True)
            raise
        finally:
            await self.session.close()

def main():
    # Example usage
    root_url = "https://docs.aws.amazon.com/ec2/?icmpid=docs_homepage_featuredsvcs"
    max_depth = 4
    download_files = True
    verify_ssl = False  # Set to False to bypass SSL verification

    scraper = WebScraper(root_url, max_depth, download_files, verify_ssl)
    asyncio.run(scraper.scrape())
    scraper.write_tree()

if __name__ == "__main__":
    main()