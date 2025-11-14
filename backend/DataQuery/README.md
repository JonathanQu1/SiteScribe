# Data Query - Vector Database Chat Pipeline

This directory contains a simple chat interface for querying your ChromaDB vector database.

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set up Google API key (same as used for ingestion):
```bash
export GOOGLE_API_KEY=your_api_key_here
# OR
export GEMINI_API_KEY=your_api_key_here
```

## Usage

### Basic Usage

Start the interactive chat interface:
```bash
python chat_with_vectordb.py
```

### Custom Configuration

```bash
python chat_with_vectordb.py \
    --db-path ../DatabaseIngestion/chroma_db \
    --collection-name markdown_documents \
    --n-results 5
```

### Command Line Options

- `--db-path`: Path to ChromaDB database (default: `../DatabaseIngestion/chroma_db`)
- `--collection-name`: Name of the ChromaDB collection (default: `markdown_documents`)
- `--n-results`: Number of results to retrieve per query (default: 5)
- `--api-key`: Google API key (default: from environment variables)

### Interactive Commands

- Type your question and press Enter to query the database
- Type `quit`, `exit`, or `q` to end the conversation
- Type `info` to see collection information

## How It Works

1. **Retrieval**: Your question is converted to an embedding and used to search the vector database for similar documents
2. **Context Building**: The top N most relevant document chunks are retrieved
3. **Generation**: A language model (Gemini) generates an answer based on the retrieved context
4. **Sources**: The system displays the sources (URLs and titles) used to generate the answer

## Example Session

```
You: What is machine learning?

Assistant: Machine learning is a subset of artificial intelligence that enables systems to learn and improve from experience without being explicitly programmed...

Sources:
  1. Introduction to Machine Learning
     https://example.com/ml-intro
     Date: 2024-01-15

Retrieved 5 document(s)
Top similarity scores: ['0.892', '0.856', '0.823']
```

## Notes

- The chat interface uses the same embedding function as the ingestion script (Google Generative AI embeddings)
- Make sure the collection name matches the one used during ingestion
- The database path should point to the same ChromaDB instance used for ingestion


