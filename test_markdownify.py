#!/usr/bin/env python3
"""
Test script to compare HTML-to-Markdown conversion methods.

Compares:
- PRODUCTION: trafilatura (with readability-lxml and BeautifulSoup fallbacks)
- ALTERNATIVE: markdownify library
"""

from bs4 import BeautifulSoup
from typing import Tuple, Optional

# Path to the HTML file
HTML_FILE = "ProductionData/Cache/www_marvellbenefits____10_3913b86c909ec736/data-source/raw_html/us_financial_employee-stock-purchase-plan.html.html"

# Check available libraries
try:
    import trafilatura
    TRAFILATURA_AVAILABLE = True
except ImportError:
    TRAFILATURA_AVAILABLE = False
    print("WARNING: trafilatura not installed. Run: pip install trafilatura")

try:
    from readability import Document
    READABILITY_AVAILABLE = True
except ImportError:
    READABILITY_AVAILABLE = False
    print("WARNING: readability-lxml not installed. Run: pip install readability-lxml")

try:
    from markdownify import markdownify as md, MarkdownConverter
    MARKDOWNIFY_AVAILABLE = True
except ImportError:
    MARKDOWNIFY_AVAILABLE = False
    print("WARNING: markdownify not installed. Run: pip install markdownify")


# =============================================================================
# PRODUCTION METHOD (from web_scraper_optimized.py)
# =============================================================================

def production_extract_main_content(html_content: str, url: str = "") -> Tuple[str, Optional[str]]:
    """
    EXACT copy of _extract_main_content_standalone from web_scraper_optimized.py
    This is how we convert HTML to markdown in production.
    """
    title = None
    content = None
    
    # Try trafilatura first (fastest and most robust)
    if TRAFILATURA_AVAILABLE:
        try:
            extracted = trafilatura.extract(
                html_content, 
                include_comments=False, 
                include_tables=True, 
                include_images=False,
                output_format='markdown', 
                url=url
            )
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
            print(f"  trafilatura failed: {e}")
    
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
            print(f"  readability-lxml failed: {e}")
    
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
        print(f"  BeautifulSoup fallback failed: {e}")
        return "", None


def run_production():
    """Run the production conversion method."""
    print("=" * 70)
    print("PRODUCTION METHOD (trafilatura -> readability-lxml -> BeautifulSoup)")
    print("=" * 70)
    print(f"Libraries available:")
    print(f"  - trafilatura: {TRAFILATURA_AVAILABLE}")
    print(f"  - readability-lxml: {READABILITY_AVAILABLE}")
    print("-" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    content, title = production_extract_main_content(html_content, url="https://example.com/espp")
    
    print(f"\n📄 TITLE: {title}\n")
    print("📝 CONTENT:")
    print("-" * 70)
    print(content)
    print("-" * 70)
    print(f"\n📊 Content length: {len(content)} characters")
    return content, title


# =============================================================================
# MARKDOWNIFY ALTERNATIVES
# =============================================================================

def run_markdownify_basic():
    """Basic markdownify conversion with default settings."""
    if not MARKDOWNIFY_AVAILABLE:
        print("markdownify not available")
        return None
        
    print("\n" + "=" * 70)
    print("MARKDOWNIFY: Basic (default settings)")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    markdown = md(html_content)
    print(markdown)
    print("-" * 70)
    print(f"\n📊 Content length: {len(markdown)} characters")
    return markdown


def run_markdownify_stripped():
    """Markdownify with stripped tags."""
    if not MARKDOWNIFY_AVAILABLE:
        print("markdownify not available")
        return None
        
    print("\n" + "=" * 70)
    print("MARKDOWNIFY: Stripped (remove script, style, nav, etc.)")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    markdown = md(
        html_content,
        strip=['script', 'style', 'meta', 'link', 'nav', 'head', 'input', 'button', 'iframe'],
        heading_style="ATX",
        bullets="-",
    )
    print(markdown)
    print("-" * 70)
    print(f"\n📊 Content length: {len(markdown)} characters")
    return markdown


def run_markdownify_body_only():
    """Extract body and convert with markdownify."""
    if not MARKDOWNIFY_AVAILABLE:
        print("markdownify not available")
        return None
        
    print("\n" + "=" * 70)
    print("MARKDOWNIFY: Body only (pre-clean with BeautifulSoup)")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    soup = BeautifulSoup(html_content, "html.parser")
    body = soup.find("body")
    
    if body:
        # Remove unwanted elements
        for tag in body.find_all(['script', 'style', 'nav', 'link', 'meta', 'input', 'button', 'iframe']):
            tag.decompose()
        
        markdown = md(
            str(body),
            heading_style="ATX",
            bullets="-",
        )
        print(markdown)
        print("-" * 70)
        print(f"\n📊 Content length: {len(markdown)} characters")
        return markdown
    return None


def run_markdownify_main_content():
    """Extract main content areas and convert with markdownify."""
    if not MARKDOWNIFY_AVAILABLE:
        print("markdownify not available")
        return None
        
    print("\n" + "=" * 70)
    print("MARKDOWNIFY: Main content only (richtext + accordions)")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    soup = BeautifulSoup(html_content, "html.parser")
    content_parts = []
    
    # Get the page title
    title = soup.find('title')
    if title:
        content_parts.append(f"# {title.get_text(strip=True)}\n")
    
    # Get richtext content
    for richtext in soup.find_all(class_='richtext'):
        markdown = md(str(richtext), heading_style="ATX", bullets="-")
        content_parts.append(markdown)
    
    # Get accordion content
    for accordion in soup.find_all(class_='accordion-container'):
        header = accordion.find(class_='accordion-header')
        content = accordion.find(class_='accordion-content')
        
        if header:
            header_text = header.find('span')
            if header_text:
                content_parts.append(f"\n## {header_text.get_text(strip=True)}\n")
        
        if content:
            markdown = md(str(content), heading_style="ATX", bullets="-")
            content_parts.append(markdown)
    
    result = "\n".join(content_parts)
    print(result)
    print("-" * 70)
    print(f"\n📊 Content length: {len(result)} characters")
    return result


# =============================================================================
# IMPROVED METHOD - Best of both worlds
# =============================================================================

def improved_extract_content(html_content: str, url: str = "") -> Tuple[str, Optional[str]]:
    """
    IMPROVED extraction method:
    - Removes nav, header, footer, scripts, styles (like trafilatura intent)
    - Keeps all content from body (accordions, richtext, etc.)
    - Strips images and decorative elements
    - Uses markdownify for clean markdown output
    """
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # Extract title
    title_tag = soup.find('title')
    title = title_tag.get_text(strip=True) if title_tag else None
    
    # Get body
    body = soup.find('body')
    if not body:
        return "", title
    
    # Remove boilerplate elements (but NOT the content areas!)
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
        # Check if it contains header or footer
        if xf.find(class_=lambda x: x and ('header' in x.lower() or 'footer' in x.lower())):
            xf.decompose()
    
    # Remove specific header/footer classes
    for class_pattern in ['header', 'footer', 'marvellBenefitsHeader', 'marvellBenefitsFooter']:
        for tag in body.find_all(class_=lambda x: x and class_pattern.lower() in str(x).lower()):
            tag.decompose()
    
    # Remove images (user doesn't want them)
    for img in body.find_all('img'):
        img.decompose()
    
    # Remove empty links (# or #/)
    for a in body.find_all('a'):
        href = a.get('href', '')
        if not href or href == '#' or href == '#/' or href.startswith('#'):
            # Replace with just the text content
            a.replace_with(a.get_text())
    
    # Remove navigation-related containers
    for nav_class in ['navigation-grey', 'navigation-dp-container', 'navigation-dp-dropdown', 
                      'cmp-mrvl-benfits-header', 'leadershipnavigation']:
        for tag in body.find_all(class_=nav_class):
            tag.decompose()
    
    # Convert to markdown using markdownify
    if MARKDOWNIFY_AVAILABLE:
        content = md(
            str(body),
            heading_style="ATX",
            bullets="-",
            strip=['div', 'span'],  # Strip wrapper divs/spans but keep content
        )
    else:
        # Fallback: manual extraction
        content_parts = []
        for element in body.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li']):
            text = element.get_text(strip=True)
            if not text:
                continue
            if element.name.startswith('h'):
                level = int(element.name[1])
                content_parts.append(f"{'#' * level} {text}\n")
            elif element.name == 'p':
                content_parts.append(f"{text}\n\n")
            elif element.name == 'li':
                content_parts.append(f"- {text}\n")
        content = '\n'.join(content_parts)
    
    # Clean up: remove excessive newlines
    import re
    content = re.sub(r'\n{3,}', '\n\n', content)
    content = content.strip()
    
    return content, title


def run_improved():
    """Run the improved extraction method."""
    print("=" * 70)
    print("IMPROVED METHOD (clean body + markdownify, no nav/images)")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    content, title = improved_extract_content(html_content)
    
    print(f"\n📄 TITLE: {title}\n")
    print("📝 CONTENT:")
    print("-" * 70)
    print(content)
    print("-" * 70)
    print(f"\n📊 Content length: {len(content)} characters")
    return content, title


# =============================================================================
# COMPARISON
# =============================================================================

def run_comparison():
    """Run all methods and compare."""
    print("=" * 70)
    print("COMPARISON: Production vs Improved vs Markdownify")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    # Production method
    print("\n🏭 PRODUCTION (trafilatura) - CURRENT:")
    print("-" * 70)
    prod_content, prod_title = production_extract_main_content(html_content)
    print(prod_content)
    print(f"\n📊 Length: {len(prod_content)} chars")
    
    # Improved method
    print("\n\n✨ IMPROVED (clean body + markdownify) - PROPOSED:")
    print("-" * 70)
    improved_content, _ = improved_extract_content(html_content)
    print(improved_content)
    print(f"\n📊 Length: {len(improved_content)} chars")
    
    print("\n\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Production (trafilatura):  {len(prod_content):>6} chars")
    print(f"Improved (proposed):       {len(improved_content):>6} chars")


# =============================================================================
# BENCHMARK
# =============================================================================

def run_benchmark(iterations: int = 40):
    """Benchmark production vs improved method over multiple iterations."""
    import time
    
    print("=" * 70)
    print(f"BENCHMARK: {iterations} iterations each")
    print("=" * 70)
    
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    print(f"\nFile size: {len(html_content):,} bytes")
    print(f"Iterations: {iterations}\n")
    
    # Warm up
    print("Warming up...")
    production_extract_main_content(html_content)
    improved_extract_content(html_content)
    
    # Benchmark production (trafilatura)
    print("\n🏭 Benchmarking PRODUCTION (trafilatura)...")
    prod_times = []
    prod_lengths = []
    for i in range(iterations):
        start = time.perf_counter()
        content, _ = production_extract_main_content(html_content)
        elapsed = time.perf_counter() - start
        prod_times.append(elapsed)
        prod_lengths.append(len(content))
        if (i + 1) % 10 == 0:
            print(f"  Completed {i + 1}/{iterations}")
    
    prod_avg = sum(prod_times) / len(prod_times)
    prod_min = min(prod_times)
    prod_max = max(prod_times)
    prod_total = sum(prod_times)
    
    # Benchmark improved (markdownify)
    print("\n✨ Benchmarking IMPROVED (markdownify)...")
    improved_times = []
    improved_lengths = []
    for i in range(iterations):
        start = time.perf_counter()
        content, _ = improved_extract_content(html_content)
        elapsed = time.perf_counter() - start
        improved_times.append(elapsed)
        improved_lengths.append(len(content))
        if (i + 1) % 10 == 0:
            print(f"  Completed {i + 1}/{iterations}")
    
    improved_avg = sum(improved_times) / len(improved_times)
    improved_min = min(improved_times)
    improved_max = max(improved_times)
    improved_total = sum(improved_times)
    
    # Results
    print("\n" + "=" * 70)
    print("RESULTS")
    print("=" * 70)
    
    print("\n📊 PRODUCTION (trafilatura):")
    print(f"   Total time:   {prod_total:.3f}s")
    print(f"   Average:      {prod_avg * 1000:.2f}ms per page")
    print(f"   Min:          {prod_min * 1000:.2f}ms")
    print(f"   Max:          {prod_max * 1000:.2f}ms")
    print(f"   Output size:  {prod_lengths[0]} chars")
    
    print("\n✨ IMPROVED (markdownify):")
    print(f"   Total time:   {improved_total:.3f}s")
    print(f"   Average:      {improved_avg * 1000:.2f}ms per page")
    print(f"   Min:          {improved_min * 1000:.2f}ms")
    print(f"   Max:          {improved_max * 1000:.2f}ms")
    print(f"   Output size:  {improved_lengths[0]} chars")
    
    print("\n📈 COMPARISON:")
    if improved_avg < prod_avg:
        speedup = prod_avg / improved_avg
        print(f"   Improved is {speedup:.2f}x FASTER than production")
    else:
        slowdown = improved_avg / prod_avg
        print(f"   Improved is {slowdown:.2f}x SLOWER than production")
    
    content_ratio = improved_lengths[0] / prod_lengths[0] if prod_lengths[0] > 0 else float('inf')
    print(f"   Content captured: {content_ratio:.1f}x more with improved ({improved_lengths[0]} vs {prod_lengths[0]} chars)")
    
    print("\n" + "=" * 70)
    print("THROUGHPUT (pages per second):")
    print("=" * 70)
    print(f"   Production: {iterations / prod_total:.1f} pages/sec")
    print(f"   Improved:   {iterations / improved_total:.1f} pages/sec")


if __name__ == "__main__":
    import sys
    
    print("HTML to Markdown Conversion Test")
    print("=" * 70)
    print(f"Input file: {HTML_FILE}\n")
    
    modes = {
        "prod": ("Production method (trafilatura chain)", run_production),
        "improved": ("IMPROVED: clean body + markdownify, no nav/images", run_improved),
        "compare": ("Compare production vs improved", run_comparison),
        "benchmark": ("Benchmark: 40 iterations, production vs improved", lambda: run_benchmark(40)),
        "md-basic": ("Markdownify basic", run_markdownify_basic),
        "md-stripped": ("Markdownify stripped", run_markdownify_stripped),
        "md-body": ("Markdownify body only", run_markdownify_body_only),
        "md-main": ("Markdownify main content", run_markdownify_main_content),
    }
    
    if len(sys.argv) > 1:
        mode = sys.argv[1]
        if mode == "benchmark":
            # Allow custom iteration count: python3 test.py benchmark 100
            iterations = int(sys.argv[2]) if len(sys.argv) > 2 else 40
            run_benchmark(iterations)
        elif mode in modes:
            modes[mode][1]()
        else:
            print(f"Unknown mode: {mode}")
            print("\nAvailable modes:")
            for k, (desc, _) in modes.items():
                print(f"  {k:12} - {desc}")
            print("\nFor benchmark, you can specify iterations: python3 test_markdownify.py benchmark 100")
    else:
        print("Available modes:")
        for k, (desc, _) in modes.items():
            print(f"  {k:12} - {desc}")
        print("\nFor benchmark, you can specify iterations: python3 test_markdownify.py benchmark 100")
        print("\nDefault: running 'prod' mode (production method)\n")
        run_production()
