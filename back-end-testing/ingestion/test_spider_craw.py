from spider import Spider
from markdownify import markdownify as md
import os
from urllib.parse import urlparse
import re
from curl_cffi import requests
from bs4 import BeautifulSoup
import time
import logging

# Setup logging with timestamps
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

API_KEY = "sk-909227fc-d3a0-441e-a58b-37b6ac19812b"

app = Spider(API_KEY)
# Only scrape the home page - use scrape_url with Chrome rendering for JavaScript
params = {
    'request': 'chrome',
    'render': True,  # Enable JavaScript rendering
    'wait': 3000,    # Wait 3 seconds for JS to execute
}

url = 'https://docs.aws.amazon.com/'

# Time the Spider API call
logger.info("="*60)
logger.info("Starting scraping process")
logger.info("="*60)
start_time = time.perf_counter()

spider_start = time.perf_counter()
logger.info(f"Calling Spider API scrape_url for URL: {url}")
scraped_data = app.scrape_url(url, params=params)
spider_end = time.perf_counter()
spider_duration = spider_end - spider_start
logger.info(f"✓ Spider API scrape_url completed in {spider_duration:.2f} seconds")

# Debug: Print the structure of the result
logger.info("DEBUG: Scraped data structure:")
logger.info(f"Type: {type(scraped_data)}")
if isinstance(scraped_data, dict):
    logger.info(f"Keys: {scraped_data.keys()}")
    logger.info(f"Data: {scraped_data}")
elif isinstance(scraped_data, list):
    logger.info(f"List length: {len(scraped_data)}")
    if scraped_data:
        logger.info(f"First item type: {type(scraped_data[0])}")
        logger.info(f"First item keys: {scraped_data[0].keys() if isinstance(scraped_data[0], dict) else 'Not a dict'}")
        logger.info(f"First item: {scraped_data[0]}")

# Create output directory for markdown files
dir_start = time.perf_counter()
parsed_url = urlparse(url)
domain_name = parsed_url.netloc.replace(':', '_').replace('.', '_')
output_dir = os.path.join(domain_name, "markdown_content")
os.makedirs(output_dir, exist_ok=True)
dir_end = time.perf_counter()
logger.info(f"✓ Output directory setup completed in {dir_end - dir_start:.4f} seconds")

# Process the scraped data and save as markdown
logger.info("Processing scraped data...")
# Handle both single dict response and list response
if isinstance(scraped_data, dict):
    results = [scraped_data]
elif isinstance(scraped_data, list):
    results = scraped_data
else:
    logger.error(f"Unexpected scraped_data type: {type(scraped_data)}")
    results = []

for idx, result in enumerate(results, 1):
    result_start = time.perf_counter()
    logger.info(f"\n{'='*60}")
    logger.info(f"Processing Result {idx}")
    logger.info(f"{'='*60}")
    
    # Handle different response structures
    if isinstance(result, dict):
        result_url = result.get('url', 'N/A')
        result_title = result.get('title') or result.get('Title') or 'N/A'
        result_status = result.get('status_code') or result.get('status') or result.get('Status Code') or 'N/A'
        html_content = result.get('content') or result.get('Content') or result.get('html') or result.get('HTML') or ''
        error = result.get('error')
        
        logger.info(f"URL: {result_url}")
        logger.info(f"Title: {result_title}")
        logger.info(f"Status Code: {result_status}")
        
        # If no content in the result, try to fetch it
        fetch_start = time.perf_counter()
        if not html_content and result_url != 'N/A':
            logger.info(f"Content not found in API response, fetching content for {result_url}...")
            try:
                # First, try using Spider API's fetch method if it exists
                if hasattr(app, 'fetch'):
                    logger.info("Attempting to use Spider API fetch method...")
                    fetch_api_start = time.perf_counter()
                    fetch_result = app.fetch(result_url)
                    fetch_api_end = time.perf_counter()
                    logger.info(f"  Spider fetch method took {fetch_api_end - fetch_api_start:.2f} seconds")
                    html_content = fetch_result.get('content') or fetch_result.get('html') or ''
                elif hasattr(app, 'scrape'):
                    logger.info("Attempting to use Spider API scrape method...")
                    scrape_api_start = time.perf_counter()
                    scrape_result = app.scrape(result_url)
                    scrape_api_end = time.perf_counter()
                    logger.info(f"  Spider scrape method took {scrape_api_end - scrape_api_start:.2f} seconds")
                    html_content = scrape_result.get('content') or scrape_result.get('html') or ''
                
                # If still no content, try scraping again with Chrome rendering
                if not html_content:
                    logger.info("No content found, trying scrape_url again with Chrome rendering...")
                    retry_start = time.perf_counter()
                    try:
                        # Try scraping with explicit Chrome rendering parameters
                        chrome_params = {
                            'request': 'chrome',
                        }
                        retry_result = app.scrape_url(result_url, params=chrome_params)
                        retry_end = time.perf_counter()
                        logger.info(f"  Retry scrape took {retry_end - retry_start:.2f} seconds")
                        
                        if isinstance(retry_result, dict):
                            html_content = retry_result.get('content') or retry_result.get('html') or retry_result.get('HTML') or ''
                            if not result_title or result_title == 'N/A':
                                result_title = retry_result.get('title') or retry_result.get('Title') or 'N/A'
                            result_status = retry_result.get('status_code') or retry_result.get('status') or 200
                        elif isinstance(retry_result, list) and retry_result:
                            html_content = retry_result[0].get('content') or retry_result[0].get('html') or retry_result[0].get('HTML') or ''
                            if not result_title or result_title == 'N/A':
                                result_title = retry_result[0].get('title') or retry_result[0].get('Title') or 'N/A'
                            result_status = retry_result[0].get('status_code') or retry_result[0].get('status') or 200
                    except Exception as retry_error:
                        logger.error(f"Retry scrape failed: {retry_error}")
            except Exception as e:
                logger.error(f"Error fetching content: {e}")
        
        fetch_end = time.perf_counter()
        if fetch_start < fetch_end:
            logger.info(f"✓ Content fetching completed in {fetch_end - fetch_start:.2f} seconds")
        
        if error:
            logger.error(f"Error: {error}")
        elif html_content:
            # Convert HTML to markdown
            convert_start = time.perf_counter()
            logger.info("Converting HTML to markdown...")
            markdown_content = md(html_content, heading_style="ATX")
            convert_end = time.perf_counter()
            logger.info(f"✓ HTML to markdown conversion completed in {convert_end - convert_start:.2f} seconds")
            
            # Create filename from URL
            filename_start = time.perf_counter()
            parsed_result_url = urlparse(result_url)
            path_parts = [part for part in parsed_result_url.path.split('/') if part]
            filename = '_'.join(path_parts) if path_parts else 'index'
            filename = re.sub(r'[^\w\-_\.]', '_', filename)
            if not filename:
                filename = f'result_{idx}'
            filename = f"{filename}.md"
            filepath = os.path.join(output_dir, filename)
            filename_end = time.perf_counter()
            logger.info(f"✓ Filename generation took {filename_end - filename_start:.4f} seconds")
            
            # Write markdown file
            write_start = time.perf_counter()
            logger.info(f"Writing markdown file to {filepath}...")
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"# {result_title}\n\n")
                f.write(f"**URL:** {result_url}\n\n")
                f.write(f"**Status Code:** {result_status}\n\n")
                f.write("---\n\n")
                f.write(markdown_content)
            write_end = time.perf_counter()
            logger.info(f"✓ File writing completed in {write_end - write_start:.2f} seconds")
            
            logger.info(f"✓ Saved markdown to: {filepath}")
            logger.info(f"Content preview: {markdown_content[:200]}...")
        else:
            logger.warning("No content available for this URL")
    else:
        logger.warning(f"Unexpected result type: {type(result)}")
        logger.warning(f"Result: {result}")
    
    result_end = time.perf_counter()
    logger.info(f"✓ Total time for Result {idx}: {result_end - result_start:.2f} seconds")
    logger.info(f"{'='*60}\n")

# Calculate total time
end_time = time.perf_counter()
total_duration = end_time - start_time
logger.info("="*60)
logger.info("SCRAPING SUMMARY")
logger.info("="*60)
logger.info(f"Total execution time: {total_duration:.2f} seconds")
logger.info(f"Spider API call: {spider_duration:.2f} seconds ({spider_duration/total_duration*100:.1f}%)")
logger.info("="*60)

