"""
Unified Workflow Module

Combines web scraping and ChromaDB ingestion into a single workflow
with straightforward progress streaming.
"""

from .scrape_and_ingest import UnifiedWorkflow

__all__ = ['UnifiedWorkflow']


