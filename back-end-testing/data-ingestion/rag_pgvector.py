#!/usr/bin/env python3
"""
Ingest one local .html file into PGVector:
– Parse -> chunk -> summarise -> store in PostgreSQL with vector embeddings
"""

import os
from pathlib import Path
import uuid
import textwrap
import psycopg
from typing import List

# HTML parsing
from bs4 import BeautifulSoup
import html2text

# LangChain components
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain.schema import HumanMessage, SystemMessage
from langchain_postgres import PGVector
from langchain_core.documents import Document

import dotenv
dotenv.load_dotenv()

# -------- CONFIG ------------------------------------------------------------------

HTML_FILE      = "Possible Fix for Black Screen on the 5070 Ti _ r_buildapc.html"
CONNECTION_STRING = "postgresql://langchain:langchain@localhost:6024/langchain"
COLLECTION_NAME = "site_scribe_docs"
CHUNKS_COLLECTION = "site_scribe_chunks"

CHUNK_SIZE     = 1024
CHUNK_OVERLAP  = 128

SUMMARY_MODEL  = "gpt-4o-mini"  # LLM model for summarization
SUMMARY_MAXLEN = 256      # tokens for final summary

CLEAN_START = False  # Set to True for fresh start with table drops

# -------- 1. Parse HTML -----------------------------------------------------------

def html_to_markdown(html_path: str) -> str:
    with open(html_path, "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return html2text.html2text(str(soup)).strip()

# -------- 2. Chunking -------------------------------------------------------------

def chunk_markdown(md_text: str):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", " ", ""],
    )
    return splitter.split_text(md_text)

# -------- 3. Summarisation --------------------------------------------------------

def get_summary(markdown: str) -> str:
    """Map-reduce summarization using LangChain LLM."""
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY not set for LLM summarization")
    
    llm = ChatOpenAI(
        model=SUMMARY_MODEL,
        temperature=0.3,
        max_tokens=SUMMARY_MAXLEN
    )
    
    def _chat(prompt: str) -> str:
        messages = [
            SystemMessage(content="You are a concise expert web-page summariser."),
            HumanMessage(content=prompt)
        ]
        response = llm.invoke(messages)
        return response.content.strip()
    
    # --- map stage -------------------------------------------------
    chunk_chars = 14_000
    chunks = textwrap.wrap(markdown, chunk_chars, break_long_words=False, break_on_hyphens=False)
    
    if len(chunks) == 1:
        # Single chunk, summarize directly
        prompt = f"Summarise the following web page content in 6-8 sentences:\\n\\n{chunks[0]}"
        return _chat(prompt)
    
    # Multiple chunks - map-reduce approach
    partial_summaries = [
        _chat(f"Summarise the following web page content in 6-8 sentences:\\n\\n{chunk}")
        for chunk in chunks
    ]
    
    # --- reduce stage ----------------------------------------------
    combined = " ".join(partial_summaries)
    final_prompt = (f"Combine and distill the following partial summaries "
                   f"into 8-10 bullet points (~{SUMMARY_MAXLEN} tokens max). "
                   f"Keep it self-contained:\\n\\n{combined}")
    
    return _chat(final_prompt)

# -------- 4. PGVector Setup -------------------------------------------------------

def setup_pgvector():
    """Initialize PGVector stores for documents and chunks."""
    
    # Initialize embeddings
    embeddings = OpenAIEmbeddings()
    
    # Optional clean up existing tables for fresh start
    if CLEAN_START:
        print("Cleaning up existing tables...")
        try:
            conn = psycopg.connect(CONNECTION_STRING)
            with conn.cursor() as cursor:
                cursor.execute("DROP TABLE IF EXISTS langchain_pg_collection CASCADE;")
                cursor.execute("DROP TABLE IF EXISTS langchain_pg_embedding CASCADE;")
            conn.commit()
            conn.close()
            print("Existing tables dropped successfully.")
        except Exception as e:
            print(f"Note: Could not drop existing tables (might not exist): {e}")

    # Initialize PGVector for documents (summaries)
    print(f"Initializing PGVector for documents with collection: '{COLLECTION_NAME}'")
    try:
        doc_vectorstore = PGVector(
            embeddings=embeddings,
            collection_name=COLLECTION_NAME,
            connection=CONNECTION_STRING,
            use_jsonb=True,
        )
        print("Document vectorstore initialized successfully.")
    except Exception as e:
        print(f"Failed to connect to PGVector for documents. Error: {e}")
        raise

    # Initialize PGVector for chunks
    print(f"Initializing PGVector for chunks with collection: '{CHUNKS_COLLECTION}'")
    try:
        chunk_vectorstore = PGVector(
            embeddings=embeddings,
            collection_name=CHUNKS_COLLECTION,
            connection=CONNECTION_STRING,
            use_jsonb=True,
        )
        print("Chunk vectorstore initialized successfully.")
    except Exception as e:
        print(f"Failed to connect to PGVector for chunks. Error: {e}")
        raise

    # PGVector will use default indexing for similarity searches
    
    return doc_vectorstore, chunk_vectorstore



# -------- 5. Ingest ---------------------------------------------------------------

def ingest_one(html_file: str, doc_vectorstore, chunk_vectorstore):
    """Ingest one HTML file into PGVector."""
    
    # Parse HTML to markdown
    md = html_to_markdown(html_file)
    document_id = str(uuid.uuid4())
    
    print(f"Processing {html_file}...")
    
    # ---- create summary ----------------------
    print("Generating summary...")
    summary = get_summary(md)
    

    # ---- store full document -----------------
    full_doc_metadata = {
        "doc_id": document_id,
        "source_file": Path(html_file).name,
        "url": Path(html_file).resolve().as_uri(),
        "content_type": "full_document",
        "summary": summary
    }
    
    full_doc = Document(
        page_content=md,
        metadata=full_doc_metadata
    )
    
    doc_vectorstore.add_documents([full_doc])
    print("✓ Full document stored in PGVector")
    
    # ---- chunk + store -----------------------
    print("Creating and storing chunks...")
    chunks = chunk_markdown(md)
    
    chunk_docs = []
    for i, chunk_text in enumerate(chunks):
        chunk_metadata = {
            "doc_id": document_id,
            "chunk_id": str(uuid.uuid4()),
            "chunk_index": i,
            "source_file": Path(html_file).name,
            "content_type": "chunk"
        }
        
        chunk_doc = Document(
            page_content=chunk_text,
            metadata=chunk_metadata
        )
        chunk_docs.append(chunk_doc)
    
    # Store all chunks at once
    chunk_vectorstore.add_documents(chunk_docs)
    
    print(f"✓ Ingested {len(chunks)} chunks + summary + full document for {html_file}")
    return document_id, len(chunks)

# -------- 6. Query Functions ------------------------------------------------------

def search_documents(query: str, doc_vectorstore, k: int = 4):
    """Search document summaries."""
    results = doc_vectorstore.similarity_search(
        query, 
        k=k,
        filter={"content_type": "summary"}
    )
    return results

def search_full_documents(query: str, doc_vectorstore, k: int = 4):
    """Search full documents."""
    results = doc_vectorstore.similarity_search(
        query, 
        k=k,
        filter={"content_type": "full_document"}
    )
    return results

def search_chunks(query: str, chunk_vectorstore, k: int = 10):
    """Search document chunks."""
    results = chunk_vectorstore.similarity_search(query, k=k)
    return results

def search_by_doc_id(doc_id: str, chunk_vectorstore):
    """Get all chunks for a specific document."""
    results = chunk_vectorstore.similarity_search(
        "", 
        k=100,  # Get many results
        filter={"doc_id": doc_id}
    )
    # Sort by chunk_index
    results.sort(key=lambda x: x.metadata.get("chunk_index", 0))
    return results

def get_full_document_by_id(doc_id: str, doc_vectorstore):
    """Get the full document by doc_id."""
    results = doc_vectorstore.similarity_search(
        "",
        k=1,
        filter={"doc_id": doc_id, "content_type": "full_document"}
    )
    return results[0] if results else None

# -------- 7. MAIN -----------------------------------------------------------------

if __name__ == "__main__":
    assert Path(HTML_FILE).exists(), f"{HTML_FILE} not found"
    
    print("🚀 Starting PGVector RAG ingestion...")
    
    # Setup PGVector
    doc_store, chunk_store = setup_pgvector()
    
    # Ingest document
    doc_id, chunk_count = ingest_one(HTML_FILE, doc_store, chunk_store)
    
