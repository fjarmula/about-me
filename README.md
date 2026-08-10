# Filip Jarmula's AI Assistant

An AI assistant that answers questions about Filip using his documents and
GitHub repositories as grounded knowledge sources.

## Project Structure

```
app/
├── __init__.py
├── agent.py             # Gemini and source orchestration
├── custom_types.py      # Shared Pydantic models
├── github_mcp.py        # Read-only GitHub MCP client
├── ingest.py            # PDF/TXT ingestion command
├── main.py              # FastAPI application entry point
├── markdown_renderer.py # Safe assistant-response formatting
├── vector_db.py         # Persistent Qdrant retrieval
├── templates/
│   └── index.html       # Chat page markup
└── core/
    ├── __init__.py
    └── config.py        # Application settings
public/
├── chat.js              # Browser chat behavior
├── styles.css           # Chat interface styles
└── favicon.ico
```

## Getting Started

Install the required dependencies using [uv](https://docs.astral.sh/uv/):

```bash
uv sync
cp .env.example .env
```

Add your Gemini API key to `.env`. The GitHub token is optional and enables
repository search:

```dotenv
GEMINI_API_KEY=your_api_key
GITHUB_PERSONAL_ACCESS_TOKEN=your_github_token
```

Model names, storage paths, and retrieval settings have defaults in
`app/custom_types.py`. Override them through `.env` only when needed; all supported
overrides are documented in `.env.example`.

## Add Knowledge for RAG

Place your resume and other source documents in the `knowledge/` directory. PDF
and UTF-8 text files are supported. The files are ignored by Git so personal
documents are not committed accidentally.

Build or rebuild the local vector database after changing the documents:

```bash
uv run python -m app.ingest
```

The generated Qdrant database is stored in `data/qdrant/` and is also ignored
by Git. Ingestion replaces the existing collection so removed or edited files
do not leave stale chunks behind.

For a hosted Qdrant deployment, set `QDRANT_URL` and `QDRANT_API_KEY` before
running the same ingestion command. The app then indexes and queries that remote
collection instead of local storage.

## Connect GitHub MCP

Create a fine-grained GitHub personal access token with read-only access to the
repositories the assistant may inspect. The username defaults to `fjarmula`; set
`GITHUB_USERNAME` only if that changes.

```dotenv
GITHUB_PERSONAL_ACCESS_TOKEN=github_pat_your_token
```

The app connects to GitHub's official remote MCP server and requests only the
`repos` toolset in read-only mode. Restart the app after changing `.env`.

## Running Locally

```bash
uv run uvicorn app.main:app --reload --port 5001
```

Then open <http://127.0.0.1:5001>. You can also use `npx vercel dev`
to emulate the Vercel environment locally.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Chat interface |
| `POST` | `/chat` | Send a message and conversation history |
| `GET` | `/docs` | Interactive API docs (Swagger UI) |

## Deployment Note

Vercel serves files from `public/` through its CDN. Configure `GEMINI_API_KEY`,
`GITHUB_PERSONAL_ACCESS_TOKEN`, `QDRANT_URL`, and `QDRANT_API_KEY` in the Vercel
project settings. Run ingestion with the hosted Qdrant variables locally before
deploying so the remote collection contains the document chunks.
