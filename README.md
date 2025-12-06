# SiteScribe

**SiteScribe** is a full-stack application that enables users to create searchable knowledge bases from websites and interact with that data through natural language chat, powered by Retrieval-Augmented Generation (RAG).

---

## Overview

SiteScribe allows users to:
1. **Scrape websites** — Crawl any website to a configurable depth and extract content as clean Markdown
2. **Build knowledge bases** — Automatically chunk, embed, and store content in a vector database
3. **Chat with your data** — Ask natural language questions and receive AI-generated answers with source citations

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Frontend (Next.js)                       │
│  • Authentication (Google OAuth)                                │
│  • Dataset Management UI                                        │
│  • Real-time Progress Streaming                                 │
│  • Chat Interface with Citations                                │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Backend API (FastAPI)                      │
│  • RESTful Endpoints                                            │
│  • Web Scraping Pipeline                                        │
│  • Vector Embedding & Storage                                   │
│  • RAG Query Processing                                         │
│  • Web Search Fallback                                          │
└─────────────────────────────────────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
        ┌──────────┐   ┌──────────────┐  ┌──────────┐
        │  SQLite  │   │   ChromaDB   │  │  Gemini  │
        │ Metadata │   │ Vector Store │  │   LLM    │
        └──────────┘   └──────────────┘  └──────────┘
```

---

## Tech Stack

### Frontend
| Technology | Purpose |
|------------|---------|
| **Next.js 15** | React framework with App Router and Turbopack |
| **React 19** | UI components and state management |
| **Tailwind CSS v4** | Utility-first styling |
| **shadcn/ui** | Accessible, customizable component library |
| **better-auth** | Authentication with Google OAuth support |
| **Sonner** | Toast notifications |

### Backend
| Technology | Purpose |
|------------|---------|
| **FastAPI** | High-performance async API framework |
| **ChromaDB** | Vector database for semantic search |
| **Google Gemini** | Embeddings and LLM responses |
| **SQLite** | Persistent metadata storage |
| **Spider API** | Scalable web crawling |
| **Tavily** | Web search fallback when dataset lacks answers |

---

## Core Features

### 🌐 Web Scraping
- Crawl websites to a configurable depth (1–10 levels)
- Intelligent HTML-to-Markdown conversion preserving content structure
- Smart caching to avoid redundant scraping
- Real-time progress updates via Server-Sent Events (SSE)

### 🧠 Knowledge Base Creation
- Automatic content chunking for optimal retrieval
- Vector embeddings via Google Gemini
- Per-dataset isolation in ChromaDB collections
- Per-user data segregation for privacy

### 💬 RAG-Powered Chat
- Natural language queries against your datasets
- Semantic search across all ingested content
- Source citations with clickable references
- Web search fallback via Tavily when dataset lacks information
- Configurable "Dataset Only" mode for strict answers

### 🔐 Authentication & Security
- Google OAuth integration
- Per-user dataset isolation
- Session management with chat history persistence

---

## API Endpoints

### Datasets
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/datasets` | Create a new dataset and start crawling |
| `GET` | `/datasets` | List all user datasets |
| `GET` | `/datasets/{id}` | Get dataset details |
| `DELETE` | `/datasets/{id}` | Delete dataset and all associated data |
| `GET` | `/datasets/{id}/progress` | SSE stream for real-time progress |

### Chat
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/chat` | Send message and get RAG response |
| `GET` | `/chat/sessions` | List chat sessions |
| `POST` | `/chat/sessions` | Create new chat session |
| `GET` | `/chat/sessions/{id}` | Get session with message history |
| `DELETE` | `/chat/sessions/{id}` | Delete chat session |

### Content Management
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/datasets/{id}/websites` | Add website to existing dataset |
| `DELETE` | `/datasets/{id}/page` | Remove page from vector database |
| `DELETE` | `/datasets/{id}/folder` | Remove folder prefix from vector database |

---

## Data Flow

### Ingestion Pipeline
```
URL Input → Web Crawling → HTML Extraction → Markdown Conversion 
    → Content Chunking → Vector Embedding → ChromaDB Storage
```

### Query Pipeline
```
User Question → Embedding → Semantic Search → Document Retrieval 
    → Context Assembly → LLM Generation → Cited Response
```

---

## Chat Flow: Message to Response

```
┌──────────────────┐     ┌─────────────────────┐     ┌──────────────────┐
│  1. Query        │ ──▶ │  2. Document        │ ──▶ │  3. LLM          │
│     Processing   │     │     Retrieval       │     │     Response     │
└──────────────────┘     └─────────────────────┘     └──────────────────┘
```

---

### 1. Query Processing

Prepares the user's question for optimal retrieval.

| Step | Description |
|------|-------------|
| **Validation** | Verify authentication, dataset ownership, non-empty message |
| **Preprocessing** | Remove trailing punctuation, normalize whitespace, fix typos |
| **Query Expansion** | LLM generates 2-3 alternative phrasings to improve recall |

**Example:**
```
Input:  "ESPP benefits>"
   ↓
Cleaned: "ESPP benefits"
   ↓
Expanded: ["ESPP benefits", 
           "employee stock purchase plan advantages", 
           "stock purchase program perks"]
```

---

### 2. Document Retrieval

Finds and ranks the most relevant content from the vector database.

| Step | Description |
|------|-------------|
| **Vector Search** | Embed each query variant → semantic search across all dataset collections in ChromaDB |
| **Deduplication** | Remove duplicate documents by content hash |
| **Metadata Boosting** | Boost documents with exact name/title matches in metadata |
| **Ranking** | Sort by semantic distance (lower = more relevant), keep top-N |
| **Relevance Filtering** | LLM evaluates each document, removes irrelevant ones |
| **Context Assembly** | Format documents with source numbers, titles, and URLs |

**Retrieval modes:**

| Mode | Candidates Retrieved | Min Sources Kept |
|------|---------------------|------------------|
| Normal | N per query | 2 |
| Dataset-only | 3× N per query | 5 |

---

### 3. LLM Response

Generates an answer with citations, with optional web fallback.

| Step | Description |
|------|-------------|
| **Generation** | Gemini receives context + question, generates answer with inline citations `[1]`, `[2]` |
| **Insufficient Check** | Detect if answer indicates "no information available" |
| **Tavily Fallback** | If insufficient AND not in dataset-only mode → search web, regenerate with web context |
| **Formatting** | Append sources section (title, URL, date, favicon) |
| **Persistence** | Save message + response to chat session, log analytics |

**Citation format:**
```markdown
The ESPP allows employees to purchase stock at a 15% discount [1]. 
Enrollment occurs twice yearly [1, 2].

---

## Sources

1. **ESPP Overview** - https://benefits.example.com/espp
2. **Enrollment Guide** - https://benefits.example.com/enroll
```

---

### Decision Points

| Condition | Behavior |
|-----------|----------|
| No documents found | Return "couldn't find relevant information" |
| Dataset-only mode ON | More lenient retrieval, skip Tavily fallback |
| Dataset-only mode OFF | Stricter retrieval, Tavily fallback if insufficient |
| Tavily fallback triggered | Replace dataset context entirely with web results |

---

## Getting Started

### Prerequisites
- Node.js 18+
- Python 3.10+
- Google Cloud API Key (for Gemini)
- Spider API Key (for web crawling)
- Tavily API Key (optional, for web search fallback)

### Frontend Setup
```bash
cd frontend
npm install
npm run dev
```

### Backend Setup
```bash
cd backend/api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

### Environment Variables

**Frontend** (`.env.local`):
```
NEXT_PUBLIC_API_URL=http://localhost:8000
BETTER_AUTH_SECRET=your-auth-secret
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

**Backend** (`.env`):
```
GOOGLE_API_KEY=your-gemini-api-key
SPIDER_API_KEY=your-spider-api-key
TAVILY_API_KEY=your-tavily-api-key
CORS_ORIGINS=http://localhost:3000
```

---

## Project Structure

```
SiteScribe/
├── frontend/              # Next.js application
│   ├── src/
│   │   ├── app/          # App Router pages
│   │   ├── components/   # React components
│   │   └── lib/          # Utilities & API client
│   └── public/           # Static assets
│
├── backend/
│   └── api/              # FastAPI application
│       ├── main.py       # API routes & business logic
│       ├── database.py   # SQLite persistence layer
│       └── scrape_cache.py # Caching utilities
│
└── ProductionData/       # Runtime data storage
    ├── chroma_db/        # Vector database
    ├── sqlite_db/        # Metadata database
    ├── Scraping/         # Cached scraped content
    └── query_logs/       # Query analytics
```

---

## License

MIT

