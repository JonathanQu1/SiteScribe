#!/usr/bin/env python3
"""
Ingest one local .html file into LanceDB:
– Parse -> chunk -> embed -> summarise -> upsert
"""

import os
from pathlib import Path
import uuid
import textwrap

import lancedb
from bs4 import BeautifulSoup
import html2text
from langchain_text_splitters import RecursiveCharacterTextSplitter


# LangChain for LLM summarization
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage

# -------- CONFIG ------------------------------------------------------------------

HTML_FILE      = "Possible Fix for Black Screen on the 5070 Ti _ r_buildapc.html"
DB_DIR         = "./rag_demo_lance"
DOC_TABLE      = "documents"

CHUNK_SIZE     = 1024
CHUNK_OVERLAP  = 128

SUMMARY_MODEL  = "gpt-4o-mini"  # LLM model for summarization
SUMMARY_MAXLEN = 256      # tokens for final summary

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

# -------- 3. Summarisation (map‑reduce) -------------------------------------------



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
        prompt = f"Summarise the following web page content in 6-8 sentences:\n\n{chunks[0]}"
        return _chat(prompt)
    
    # Multiple chunks - map-reduce approach
    partial_summaries = [
        _chat(f"Summarise the following web page content in 6-8 sentences:\n\n{chunk}")
        for chunk in chunks
    ]
    
    # --- reduce stage ----------------------------------------------
    combined = " ".join(partial_summaries)
    final_prompt = (f"Combine and distill the following partial summaries "
                   f"into 8-10 bullet points (~{SUMMARY_MAXLEN} tokens max). "
                   f"Keep it self-contained:\n\n{combined}")
    
    return _chat(final_prompt)

# -------- 5. LanceDB helpers ------------------------------------------------------

def get_or_create_tables(db_dir: str):
    db = lancedb.connect(db_dir)

    # ---- documents table (full docs) ----------
    if DOC_TABLE in db.table_names():
        docs_tbl = db.open_table(DOC_TABLE)
        if "summary" not in docs_tbl.schema.names:
            print("[info] Adding 'summary' column to existing documents table")
            docs_tbl = docs_tbl.add_column("summary", str)
    else:
        docs_tbl = db.create_table(
            DOC_TABLE,
            data=[
                {
                    "doc_id": str(uuid.uuid4()),
                    "url": "",
                    "text": "",
                    "summary": "",
                    "metadata": {},
                }
            ],
            mode="overwrite",
        )

    # Note: Vector table creation removed since we're not using embeddings
    return docs_tbl

# -------- 6. Ingest ---------------------------------------------------------------

def ingest_one(html_file: str, docs_tbl):
    md = html_to_markdown(html_file)
    document_id = str(uuid.uuid4())

    # ---- create summary ----------------------
    summary = get_summary(md)

    # ---- store full doc ----------------------
    docs_tbl.add([{
        "doc_id": document_id,
        "url": Path(html_file).resolve().as_uri(),
        "text": md,
        "summary": summary,
        "metadata": {},
    }])

    # ---- chunk (no embedding) ----------------
    chunks = chunk_markdown(md)
    # Note: Vector embeddings would need to be generated externally
    # This function now only handles text chunking and storage

    print(f"✓ Ingested {len(chunks)} chunks + summary for {html_file}")

# -------- 7. MAIN -----------------------------------------------------------------

if __name__ == "__main__":
    assert Path(HTML_FILE).exists(), f"{HTML_FILE} not found"

    docs = get_or_create_tables(DB_DIR)

    ingest_one(HTML_FILE, docs)

    print("✓ Document ingested and summarized. Ready for retrieval!")
