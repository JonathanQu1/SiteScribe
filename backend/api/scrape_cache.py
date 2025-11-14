"""
Scrape Cache Utility

Provides deduplication for scraped content by caching scraped data
based on normalized URL + depth combinations. This allows reusing
scraped content when multiple users or the same user requests the
same website with the same depth.
"""

import os
import shutil
import hashlib
import logging
from pathlib import Path
from urllib.parse import urlparse, urlunparse
from typing import Optional, Tuple

logger = logging.getLogger(__name__)


def normalize_url(url: str) -> str:
    """
    Normalize a URL to create a consistent cache key.
    
    Normalization includes:
    - Converting to lowercase scheme and netloc
    - Removing query parameters
    - Removing fragments
    - Normalizing trailing slashes
    - Converting http to https (for consistency)
    
    Args:
        url: The URL to normalize
        
    Returns:
        Normalized URL string
    """
    try:
        parsed = urlparse(url)
        
        # Normalize scheme (prefer https)
        scheme = parsed.scheme.lower()
        if scheme == 'http':
            scheme = 'https'  # Prefer https for consistency
        
        # Normalize netloc (lowercase)
        netloc = parsed.netloc.lower()
        
        # Normalize path (remove trailing slash except for root)
        path = parsed.path.rstrip('/')
        if not path:
            path = '/'
        
        # Remove query and fragment
        # Build normalized URL
        normalized = urlunparse((scheme, netloc, path, '', '', ''))
        
        return normalized
    except Exception as e:
        logger.warning(f"Error normalizing URL {url}: {e}")
        return url


def get_cache_key(url: str, depth: int) -> str:
    """
    Generate a cache key for a URL + depth combination.
    
    Args:
        url: The normalized URL
        depth: The crawl depth
        
    Returns:
        Cache key string (hash-based)
    """
    normalized_url = normalize_url(url)
    key_string = f"{normalized_url}:{depth}"
    
    # Create a hash for the cache key (shorter, filesystem-friendly)
    key_hash = hashlib.sha256(key_string.encode()).hexdigest()[:16]
    
    # Also include a readable portion for debugging
    parsed = urlparse(normalized_url)
    domain_part = parsed.netloc.replace('.', '_').replace(':', '_')[:20]
    path_part = parsed.path.replace('/', '_').replace('-', '_')[:15] or 'root'
    
    cache_key = f"{domain_part}_{path_part}_{depth}_{key_hash}"
    
    return cache_key


def get_cache_dir(base_datasets_dir: Path) -> Path:
    """
    Get the base cache directory.
    
    Args:
        base_datasets_dir: Base directory where datasets are stored 
                          (e.g., ProductionData/Scraping/user_id/dataset_id or ProductionData/Scraping/dataset_id)
        
    Returns:
        Path to cache directory (ProductionData/Cache)
    """
    # base_datasets_dir could be:
    # - ProductionData/Scraping/user_id/dataset_id (with user_id)
    # - ProductionData/Scraping/dataset_id (without user_id)
    # We want: ProductionData/Cache
    
    # Walk up until we find the ProductionData directory
    current = base_datasets_dir
    while current.name != "ProductionData" and current.parent != current:
        current = current.parent
    
    # Now current should be the ProductionData directory
    cache_dir = current / "Cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def find_cached_scrape(url: str, depth: int, base_datasets_dir: Path) -> Optional[Path]:
    """
    Check if a scraped website already exists in cache.
    
    Args:
        url: The URL to check
        depth: The crawl depth
        base_datasets_dir: Base directory where datasets are stored
        
    Returns:
        Path to cached data directory if found, None otherwise
    """
    cache_dir = get_cache_dir(base_datasets_dir)
    cache_key = get_cache_key(url, depth)
    cached_path = cache_dir / cache_key
    
    # Check if cache exists and has required directories/files
    if cached_path.exists():
        data_source = cached_path / "data-source"
        if data_source.exists():
            # Check for key files/directories that indicate a successful scrape
            markdown_dir = data_source / "markdown_content"
            raw_html_dir = data_source / "raw_html"
            results_file = data_source / "link_results.txt"
            
            # Consider cached if it has markdown or raw_html content
            if (markdown_dir.exists() and any(markdown_dir.iterdir())) or \
               (raw_html_dir.exists() and any(raw_html_dir.iterdir())) or \
               (results_file.exists() and results_file.stat().st_size > 0):
                logger.info(f"Found cached scrape for {url} (depth {depth}) at {cached_path}")
                return cached_path
    
    return None


def copy_cached_scrape(cached_path: Path, target_dir: Path) -> bool:
    """
    Copy cached scraped data to target directory.
    
    Args:
        cached_path: Path to cached scrape data
        target_dir: Target directory to copy to
        
    Returns:
        True if copy was successful, False otherwise
    """
    try:
        # Ensure target directory exists
        target_dir.mkdir(parents=True, exist_ok=True)
        
        # Copy the entire data-source directory
        cached_data_source = cached_path / "data-source"
        target_data_source = target_dir / "data-source"
        
        if cached_data_source.exists():
            # Remove target if it exists
            if target_data_source.exists():
                shutil.rmtree(target_data_source)
            
            # Copy recursively
            shutil.copytree(cached_data_source, target_data_source)
            
            logger.info(f"Copied cached scrape from {cached_path} to {target_dir}")
            return True
        else:
            logger.warning(f"Cached path {cached_path} does not have data-source directory")
            return False
            
    except Exception as e:
        logger.error(f"Error copying cached scrape from {cached_path} to {target_dir}: {e}")
        return False


def store_scrape_in_cache(scrape_dir: Path, url: str, depth: int, base_datasets_dir: Path) -> bool:
    """
    Store scraped data in cache for future reuse.
    
    IMPORTANT: This function COPIES data to cache, it does NOT move or remove
    the original data from the scraping directory. The original data remains
    intact in the scraping directory.
    
    Args:
        scrape_dir: Directory containing scraped data (should have data-source subdirectory)
                   This directory will NOT be modified - data is copied, not moved.
        url: The URL that was scraped
        depth: The crawl depth used
        base_datasets_dir: Base directory where datasets are stored
        
    Returns:
        True if storage was successful, False otherwise
    """
    try:
        cache_dir = get_cache_dir(base_datasets_dir)
        cache_key = get_cache_key(url, depth)
        cache_path = cache_dir / cache_key
        
        # Check if scrape_dir has data-source
        scrape_data_source = scrape_dir / "data-source"
        if not scrape_data_source.exists():
            logger.warning(f"Scrape directory {scrape_dir} does not have data-source subdirectory")
            return False
        
        # Check if data-source has content
        markdown_dir = scrape_data_source / "markdown_content"
        raw_html_dir = scrape_data_source / "raw_html"
        results_file = scrape_data_source / "link_results.txt"
        
        has_content = (
            (markdown_dir.exists() and any(markdown_dir.iterdir())) or
            (raw_html_dir.exists() and any(raw_html_dir.iterdir())) or
            (results_file.exists() and results_file.stat().st_size > 0)
        )
        
        if not has_content:
            logger.warning(f"Scrape directory {scrape_dir} has no content to cache")
            return False
        
        # Remove existing cache if it exists (only removes cache, not original)
        if cache_path.exists():
            shutil.rmtree(cache_path)
        
        # Create cache directory
        cache_path.mkdir(parents=True, exist_ok=True)
        
        # COPY data-source to cache (original data in scrape_dir remains untouched)
        cache_data_source = cache_path / "data-source"
        shutil.copytree(scrape_data_source, cache_data_source)
        
        logger.info(f"Copied scrape to cache (original preserved): {url} (depth {depth}) -> {cache_path}")
        return True
        
    except Exception as e:
        logger.error(f"Error storing scrape in cache: {e}")
        return False


def _is_directory_empty(dir_path: Path) -> bool:
    """
    Check if a directory is empty (no files, only empty subdirectories).
    
    Args:
        dir_path: Path to directory to check
        
    Returns:
        True if directory is empty, False otherwise
    """
    if not dir_path.exists() or not dir_path.is_dir():
        return True
    
    try:
        # Check if directory has any files
        for item in dir_path.iterdir():
            if item.is_file():
                return False
            elif item.is_dir():
                # Recursively check subdirectories
                if not _is_directory_empty(item):
                    return False
        return True
    except Exception as e:
        logger.warning(f"Error checking if directory {dir_path} is empty: {e}")
        return False


def cleanup_empty_directories(scrape_dir: Path, base_datasets_dir: Path) -> None:
    """
    Delete empty directories after moving data to cache.
    
    This function will:
    1. Delete the scrape_dir if it's empty (or only contains empty subdirectories)
    2. Walk up the directory tree and delete parent directories if they become empty
    3. Stop at the base_datasets_dir or SiteScribe root to avoid deleting important directories
    
    Args:
        scrape_dir: Directory that was scraped (e.g., www.sjsu.edu_cmpe_faculty)
        base_datasets_dir: Base directory where datasets are stored (stop point for cleanup)
    """
    try:
        # Convert to Path if needed
        scrape_dir = Path(scrape_dir)
        base_datasets_dir = Path(base_datasets_dir)
        
        # Resolve absolute paths for comparison
        scrape_dir = scrape_dir.resolve()
        base_datasets_dir = base_datasets_dir.resolve()
        
        # Don't delete if scrape_dir doesn't exist
        if not scrape_dir.exists():
            return
        
        # Find the SiteScribe root directory (where this code is located)
        # Walk up from base_datasets_dir to find ProductionData, then get its parent
        site_scribe_root = None
        current = base_datasets_dir
        while current.parent != current:
            if current.name == "ProductionData":
                site_scribe_root = current.parent
                break
            current = current.parent
        
        # If we couldn't find SiteScribe root, try to find it from scrape_dir
        if site_scribe_root is None:
            current = scrape_dir
            while current.parent != current:
                # Look for common markers like ProductionData, backend, frontend
                if any((current / marker).exists() for marker in ["ProductionData", "backend", "frontend"]):
                    site_scribe_root = current
                    break
                current = current.parent
        
        # Determine stop point: use base_datasets_dir if scrape_dir is under it, otherwise use site_scribe_root
        try:
            scrape_dir.relative_to(base_datasets_dir)
            stop_point = base_datasets_dir
        except ValueError:
            # scrape_dir is not under base_datasets_dir
            # Only clean up if it's under site_scribe_root (to avoid deleting system directories)
            if site_scribe_root:
                try:
                    scrape_dir.relative_to(site_scribe_root)
                    stop_point = site_scribe_root
                except ValueError:
                    logger.warning(f"Scrape directory {scrape_dir} is not under SiteScribe root {site_scribe_root}, skipping cleanup")
                    return
            else:
                logger.warning(f"Could not determine SiteScribe root for {scrape_dir}, skipping cleanup")
                return
        
        # Start from scrape_dir and walk up, deleting empty directories
        current_dir = scrape_dir
        
        while current_dir.exists() and current_dir != stop_point:
            # Check if current directory is empty
            if _is_directory_empty(current_dir):
                try:
                    current_dir.rmdir()
                    logger.info(f"Deleted empty directory: {current_dir}")
                    # Move up to parent directory
                    current_dir = current_dir.parent
                except OSError as e:
                    # Directory not empty or permission error, stop here
                    logger.debug(f"Could not delete {current_dir}: {e}")
                    break
            else:
                # Directory is not empty, stop here
                break
                
    except Exception as e:
        logger.error(f"Error cleaning up empty directories for {scrape_dir}: {e}")

