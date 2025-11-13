import os
from pathlib import Path
import shutil
import asyncio
import subprocess
import threading
from utils.WebScraper.web_scraper_cffi import WebScraper
from utils.DataEmbedding.data_embedding import DataEmbedder

def create_directory_structure(base_dir):
    """Create the required directory structure"""
    directories = [
        'data-source/downloaded_files',
        'data-source/raw_data',
        'chroma_db',
    ]
    if os.path.exists(base_dir):
        print(f"Removing existing directory: {base_dir}")
        shutil.rmtree(base_dir)
    
    for dir_path in directories:
        print(f"Creating directory: {dir_path}")
        Path(os.path.join(base_dir, dir_path)).mkdir(parents=True, exist_ok=True)

def run_streamlit(chroma_db_dir, collection_name):
    """Run the Streamlit UI with the ChromaDB directory and collection name"""
    subprocess.run(["streamlit", "run", "app.py", "--", chroma_db_dir, collection_name])

async def main():
    # Configuration parameters
    website_url = "https://www.sjsu.edu/cmpe/faculty"
    max_depth = 4
    download_files = True
    verify_ssl = False 

    # Create directory structure
    collection_name = website_url.split("//")[1].split("/")[0]
    create_directory_structure(collection_name)
    
    # Initialize paths
    downloaded_files_dir = os.path.join(collection_name, "data-source/downloaded_files")
    raw_data_dir = os.path.join(collection_name, "data-source/raw_data")
    chroma_db_dir = os.path.join(collection_name, "chroma_db")
    link_results_path = os.path.join(collection_name, "data-source/link_results.txt")
    website_tree_path = os.path.join(collection_name, "data-source/website_tree.txt")

    # Initialize web scraper
    scraper = WebScraper(website_url, max_depth, download_files, verify_ssl)
    await scraper.scrape()
    print(f"Scraping complete, results in {link_results_path}")
    scraper.write_tree()
    print(f"Website tree written in {website_tree_path}")

    # Initialize data embedder with link results file
    data_embedder = DataEmbedder(link_results_path, raw_data_dir, chroma_db_dir, collection_name)
    await data_embedder.ingest()
    print(f"Data embedding complete, results in {raw_data_dir}")

    # Start Streamlit UI with ChromaDB directory and collection name
    print("Starting Streamlit UI...")
    run_streamlit(chroma_db_dir, collection_name)

if __name__ == "__main__":
    asyncio.run(main()) 