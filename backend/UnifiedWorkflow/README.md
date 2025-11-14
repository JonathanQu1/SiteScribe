# Unified Workflow

This module combines web scraping and ChromaDB ingestion into a single, streamlined workflow with straightforward progress streaming.

## Key Improvements

### 1. **Unified Script**
- Previously: Scraping and ingestion were separate scripts/processes
- Now: Single `UnifiedWorkflow` class that handles both operations seamlessly
- Benefits: Simpler architecture, easier to maintain, better error handling

### 2. **Straightforward Progress Streaming**
- Previously: Progress was estimated by monitoring scraper stats indirectly (polling every 2 seconds)
- Now: Progress updates are sent directly from the operations as they happen
- Benefits: More accurate progress, real-time updates, clearer status messages

### 3. **Better Progress Tracking**
- Scraping phase: 0-70% of overall progress
- Ingestion phase: 70-100% of overall progress
- Each phase provides detailed progress updates with meaningful messages

## Usage

### As a Standalone Script

```bash
python scrape_and_ingest.py \
  --root-url https://example.com \
  --max-depth 2 \
  --output-dir ./output \
  --db-path ./chroma_db \
  --collection-name my_collection
```

### As a Python Module

```python
from UnifiedWorkflow import UnifiedWorkflow

# Progress callback
def progress_callback(update):
    print(f"[{update['phase']}] {update['status']}: {update['progress']:.1f}% - {update['message']}")

# Create workflow
workflow = UnifiedWorkflow(
    root_url="https://example.com",
    max_depth=2,
    output_dir="./output",
    db_path="./chroma_db",
    collection_name="my_collection",
    progress_callback=progress_callback
)

# Run workflow
await workflow.run()
```

## Progress Updates

Progress updates are dictionaries with the following structure:

```python
{
    "phase": "scraping" | "ingestion" | "complete" | "error",
    "status": "pending" | "processing" | "completed" | "failed",
    "progress": 0.0-100.0,
    "message": "Human-readable status message",
    "details": {
        # Phase-specific details
        # For scraping: urls_fetched, urls_processed, etc.
        # For ingestion: file, chunks_added, processed, total, etc.
    }
}
```

## Integration with API

The API (`backend/api/main.py`) uses this unified workflow to process datasets. Each website in a dataset is processed through the unified workflow, with progress updates streamed to the frontend via Server-Sent Events (SSE).


