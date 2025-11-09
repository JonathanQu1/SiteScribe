from bs4 import BeautifulSoup
from readability import Document
import trafilatura
import requests
from typing import Dict
import json

class ContentCleaner:
    """Class to handle content cleaning and text extraction"""
    
    @staticmethod
    def clean_with_readability(html: str) -> Dict[str, str]:
        """Use readability-lxml to extract main content and title"""
        doc = Document(html)
        return {
            'title': doc.title(),
            'content': doc.summary(),
            'text': BeautifulSoup(doc.summary(), 'html.parser').get_text(separator=' ', strip=True)
        }
    
    @staticmethod
    def clean_with_trafilatura(html: str) -> str:
        """Use trafilatura to extract clean text"""
        try:
            return trafilatura.extract(html, output_format='text')
        except:
            return None

def process_doc_page(url: str) -> Dict[str, str]:
    """Process a single documentation page and extract its content"""
    try:
        print(f"Fetching {url}...")
        response = requests.get(url, timeout=10)
        if response.status_code != 200:
            print(f"Failed to fetch page: {response.status_code}")
            return None
            
        html = response.text
        
        # Get clean content using readability
        clean_content = ContentCleaner.clean_with_readability(html)
        
        # Get alternative clean text using trafilatura
        trafilatura_text = ContentCleaner.clean_with_trafilatura(html)
        
        result = {
            'url': url,
            'title': clean_content['title'],
            'readability_text': clean_content['text'],
            'trafilatura_text': trafilatura_text,
        }
        
        return result
        
    except Exception as e:
        print(f"Error processing {url}: {str(e)}")
        return None

def save_for_vector_store(content: Dict[str, str], output_file: str = 'aws_doc.json'):
    """Save the cleaned content in a format suitable for vector store ingestion"""
    if not content:
        print("No content to save!")
        return
        
    doc = {
        'url': content['url'],
        'title': content['title'],
        'text': content['trafilatura_text'] or content['readability_text'],  # Prefer trafilatura
        'metadata': {
            'source': 'aws_docs',
            'url': content['url'],
            'title': content['title']
        }
    }
    
    with open(output_file, 'w') as f:
        json.dump(doc, f, indent=2)
    
    print(f"Saved document to {output_file}")

def main():
    # Process a single AWS documentation page
    url = "https://docs.aws.amazon.com/ec2/?icmpid=docs_homepage_featuredsvcs"  # Example URL - replace with your desired page
    
    content = process_doc_page(url)
    
    if not content:
        print("Failed to process the page!")
        return
    
    # Save content for vector store
    save_for_vector_store(content)
    
    # Print preview of results
    print("\nProcessed content:")
    print(f"Title: {content['title']}")
    print(f"URL: {content['url']}")
    print("\nTrafilatura text preview:")
    print(f"{content['trafilatura_text'][:500]}..." if content['trafilatura_text'] else "No trafilatura text")
    print("\nReadability text preview:")
    print(f"{content['readability_text'][:500]}...")

if __name__ == "__main__":
    main() 