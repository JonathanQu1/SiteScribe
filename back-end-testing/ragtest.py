# main.py
# ---
# This script provides a complete, runnable example of using PGVector for semantic search
# with a two-table approach in PostgreSQL:
# 1. Summaries: Short, concise summaries that capture the main semantic meaning.
#    These are embedded and stored in PGVector for the initial, high-level search.
# 2. Full Documents: The complete document text stored in a separate PostgreSQL table
#    linked by document ID for full context retrieval.
#
# This approach improves retrieval accuracy by searching over the high "signal"
# summaries, while keeping all data in PostgreSQL for simplicity.

import os
import uuid
import psycopg
from typing import List
from langchain_postgres import PGVector
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
import dotenv

from psycopg_pool import ConnectionPool

dotenv.load_dotenv()

class FullDocumentStore:
    """Simple PostgreSQL store for full document text."""
    
    def __init__(self, connection_string: str, table_name: str = "full_doc_embeddings"):
        self.connection_string = connection_string
        self.table_name = table_name
        self.pool = ConnectionPool(connection_string)
        self._create_table()
    
    def _create_table(self):
        """Create the full documents table if it doesn't exist."""
        with self.pool.connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(f"""
                    CREATE TABLE IF NOT EXISTS {self.table_name} (
                        doc_id VARCHAR PRIMARY KEY,
                        full_text TEXT NOT NULL
                    );
                """)
            conn.commit()
    
    def store_documents(self, doc_ids: List[str], documents: List[Document]):
        """Store full documents by their IDs using batch insert."""
        with self.pool.connection() as conn:
            with conn.cursor() as cursor:
                # Clear existing documents (optional for production; comment out if not needed)
                cursor.execute(f"DELETE FROM {self.table_name}")
                
                # Batch insert
                cursor.executemany(
                    f"INSERT INTO {self.table_name} (doc_id, full_text) VALUES (%s, %s)",
                    [(doc_id, doc.page_content) for doc_id, doc in zip(doc_ids, documents)]
                )
            conn.commit()
    
    def get_document(self, doc_id: str) -> str:
        """Retrieve full document text by ID."""
        with self.pool.connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"SELECT full_text FROM {self.table_name} WHERE doc_id = %s",
                    (doc_id,)
                )
                result = cursor.fetchone()
        
        if result:
            return result[0]
        else:
            raise ValueError(f"Document with ID {doc_id} not found")

# --- 1. Setup: LLMs, Embeddings, and Data ---
try:
    llm = ChatOpenAI(temperature=0)
    embeddings = OpenAIEmbeddings()
except ImportError:
    print("OpenAI libraries not found. Please install with 'pip install langchain-openai'")
    exit()
except Exception as e:
    print(f"Error initializing OpenAI models: {e}")
    print("Please ensure your OPENAI_API_KEY is set as an environment variable.")
    exit()

# --- 2. Data Preparation ---
docs = [
    Document(
        page_content="""
        The James Webb Space Telescope (JWST) is a space telescope designed primarily to conduct infrared astronomy.
        As the largest optical telescope in space, its high resolution and sensitivity allow it to view objects too old,
        distant, or faint for the Hubble Space Telescope. This has enabled a broad range of investigations across many
        fields of astronomy and cosmology, such as observation of the first stars and the formation of the first galaxies,
        and detailed atmospheric characterization of potentially habitable exoplanets. JWST was launched in December 2021.
        """
    ),
    Document(
        page_content="""
        The Great Pyramid of Giza is the largest Egyptian pyramid and the tomb of Fourth Dynasty pharaoh Khufu.
        Built in the 26th century BC during a period of around 27 years, it is the oldest of the Seven Wonders of the
        Ancient World, and the only one to remain largely intact. The pyramid was built by quarrying an estimated
        2.3 million large blocks, weighing 6 million tonnes in total. The majority of the stones are not uniform in
        size or shape and are only roughly dressed.
        """
    ),
    Document(
        page_content="""
        Photosynthesis is a process used by plants, algae, and certain bacteria to convert light energy into
        chemical energy, through a process that converts carbon dioxide and water into sugars (glucose) and oxygen.
        This process is responsible for producing and maintaining the oxygen content of the Earth's atmosphere and
        supplies most of the energy necessary for life on Earth. It is a complex biochemical process that occurs
        in specialized organelles called chloroplasts.
        """
    ),
]

# Constants for configuration
CONNECTION_STRING = "postgresql://langchain:langchain@localhost:6024/langchain"
COLLECTION_NAME = "my_docs"
FULL_DOC_TABLE = "full_doc_embeddings"
CLEAN_START = False  # Set to True for fresh start with table drops

# Optional clean up existing tables for fresh start
if CLEAN_START:
    print("Cleaning up existing tables...")
    try:
        conn = psycopg.connect(CONNECTION_STRING)
        with conn.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS langchain_pg_collection CASCADE;")
            cursor.execute("DROP TABLE IF EXISTS langchain_pg_embedding CASCADE;")
            cursor.execute(f"DROP TABLE IF EXISTS {FULL_DOC_TABLE} CASCADE;")
        conn.commit()
        conn.close()
        print("Existing tables dropped successfully.")
    except Exception as e:
        print(f"Note: Could not drop existing tables (might not exist): {e}")

# Initialize PGVector for summaries
print(f"Initializing PGVector with collection: '{COLLECTION_NAME}'")
try:
    vectorstore = PGVector(
        embeddings=embeddings,
        collection_name=COLLECTION_NAME,
        connection=CONNECTION_STRING,
        use_jsonb=True,
    )
    print("PGVector initialized successfully.")
    
    # Create HNSW index for faster similarity searches (dimension 1536 for OpenAI embeddings)
    conn = psycopg.connect(CONNECTION_STRING)
    with conn.cursor() as cursor:
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS hnsw_idx ON langchain_pg_embedding 
            USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
        """)
    conn.commit()
    conn.close()
    print("HNSW index created for optimized performance.")
except Exception as e:
    print(f"Failed to connect to PGVector or create index. Error: {e}")
    exit()

# Initialize full document store
print("Initializing full document store...")
try:
    full_doc_store = FullDocumentStore(CONNECTION_STRING)
    print("Full document store initialized successfully.")
except Exception as e:
    print(f"Failed to initialize full document store. Error: {e}")
    exit()

# --- 4. Logic for Creating Summaries ---
prompt_template = """
You are an expert summarizer. Your task is to create a concise, one-sentence summary
of the following text that captures its core semantic meaning.
---
Text: {doc}
---
One-sentence summary:"""
summary_prompt = ChatPromptTemplate.from_template(prompt_template)


summary_chain = (
    {"doc": lambda x: x.page_content}
    | summary_prompt
    | llm
    | StrOutputParser()
)

print("\nGenerating summaries for the documents...")
try:
    summaries = summary_chain.batch(docs, {"max_concurrency": 5})
    print("Summaries generated successfully.")
except Exception as e:
    print(f"An error occurred during summary generation: {e}")
    exit()

# --- 5. Storing Documents ---
doc_ids = [str(uuid.uuid4()) for _ in docs]

# Create summary documents with doc_id in metadata
summary_docs = [
    Document(page_content=summary, metadata={"doc_id": doc_id})
    for summary, doc_id in zip(summaries, doc_ids)
]

print("\nStoring documents...")
# Store summaries in PGVector
vectorstore.add_documents(summary_docs)
print("Summaries stored in PGVector.")

# Store full documents in PostgreSQL table
full_doc_store.store_documents(doc_ids, docs)
print("Full documents stored in PostgreSQL table.")

# --- 6. Retrieval Function ---
def retrieve_full_documents(query: str, k: int = 4) -> List[Document]:
    """
    Retrieve full documents by:
    1. Searching summaries in PGVector
    2. Getting doc_ids from metadata
    3. Fetching full text from PostgreSQL table in batch
    """
    # Search for relevant summaries
    summary_results = vectorstore.similarity_search(query, k=k)
    
    # Extract doc_ids
    doc_ids = [result.metadata["doc_id"] for result in summary_results]
    
    # Batch fetch full texts
    full_texts = {}
    conn = psycopg.connect(CONNECTION_STRING)
    with conn.cursor() as cursor:
        cursor.execute(
            f"SELECT doc_id, full_text FROM {FULL_DOC_TABLE} WHERE doc_id = ANY(%s)",
            (doc_ids,)
        )
        results = cursor.fetchall()
        full_texts = {row[0]: row[1] for row in results}
    conn.close()
    
    # Create full documents
    full_documents = []
    for result in summary_results:
        doc_id = result.metadata["doc_id"]
        full_text = full_texts.get(doc_id)
        if not full_text:
            raise ValueError(f"Document with ID {doc_id} not found")
        
        full_doc = Document(
            page_content=full_text,
            metadata={
                "doc_id": doc_id,
                "summary": result.page_content
            }
        )
        full_documents.append(full_doc)
    
    return full_documents

# --- 7. Querying ---
print("\n--- Performing a search ---")
query = "What allows us to see ancient galaxies?"
print(f"Query: '{query}'")

retrieved_docs = retrieve_full_documents(query)

print("\n--- Results ---")
print(f"Found {len(retrieved_docs)} relevant document(s).")
for i, doc in enumerate(retrieved_docs):
    print(f"\n--- Document {i+1} ---")
    print(f"Document ID: {doc.metadata['doc_id']}")
    print(f"Summary: {doc.metadata['summary']}")
    print("Full Document:")
    print(doc.page_content)