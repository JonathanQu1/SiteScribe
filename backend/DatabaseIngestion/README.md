# Database Ingestion

This directory contains scripts for ingesting markdown files into ChromaDB vector database.

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set up Google API key:
```bash
export GOOGLE_API_KEY=your_api_key_here
# OR
export GEMINI_API_KEY=your_api_key_here
```

   You can get an API key from [Google AI Studio](https://ai.google.dev/tutorials/embeddings_quickstart).

3. Run the ingestion script:
```bash
python ingest_to_chromadb.py --markdown-dir <path_to_markdown_files> --db-path <path_to_chromadb>
```

## Usage

### Basic Usage

```bash
python ingest_to_chromadb.py \
    --markdown-dir ../cloud.google.com_vertex-ai/data-source/markdown_content \
    --db-path ./chroma_db
```

### With Summaries

```bash
python ingest_to_chromadb.py \
    --markdown-dir ../cloud.google.com_vertex-ai/data-source/markdown_content \
    --db-path ./chroma_db \
    --generate-summaries
```

### Custom Configuration

```bash
python ingest_to_chromadb.py \
    --markdown-dir ../cloud.google.com_vertex-ai/data-source/markdown_content \
    --db-path ./chroma_db \
    --collection-name my_documents \
    --chunk-size 1500 \
    --chunk-overlap 300 \
    --embedding-model models/embedding-001 \
    --generate-summaries
```

## Metadata Stored

Each document chunk in ChromaDB contains the following metadata:

### Required Fields
- **source_url**: The original URL where the content came from
- **date**: File modification date (ISO format)
- **title**: Document title (extracted from H1)
- **summary**: Summary field (empty by default, populated if `--generate-summaries` is used)

### Additional Fields
- **file_path**: Original file path
- **chunk_index**: Index of this chunk within the document
- **total_chunks**: Total number of chunks for this document
- **content_length**: Length of this chunk in characters

## Querying the Database

Example Python code to query the database:

```python
import os
import chromadb
from chromadb.utils import embedding_functions

# Get API key from environment
api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")

# Connect to database
client = chromadb.PersistentClient(path="./chroma_db")
embedding_function = embedding_functions.GoogleGenerativeAiEmbeddingFunction(
    api_key=api_key,
    model_name="models/embedding-001"
)
collection = client.get_collection(
    name="markdown_documents",
    embedding_function=embedding_function
)

# Query by text
results = collection.query(
    query_texts=["How do I train a model?"],
    n_results=5
)

# Query with metadata filters
results = collection.query(
    query_texts=["training models"],
    n_results=10,
    where={"source_url": {"$contains": "cloud.google.com"}},
    where_document={"$contains": "vertex-ai"}
)

# Get all documents from a specific URL
results = collection.get(
    where={"source_url": "https://cloud.google.com/vertex-ai/docs/..."}
)
```

## Additional Metadata Suggestions

Consider adding these fields for better traceability:

1. **scrape_date**: When the page was originally scraped
2. **content_type**: Type of content (docs, blog, tutorial, etc.)
3. **language**: Language of the content
4. **tags**: User-defined tags or categories
5. **author**: Author of the content (if available)
6. **last_updated**: Last update date from the source (if available)
7. **version**: Version of the documentation (if applicable)

