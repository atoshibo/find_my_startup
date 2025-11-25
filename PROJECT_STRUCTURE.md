# Project Structure

```
Scrapper_startapper/
├── backend/                 # FastAPI backend service
│   ├── backend/
│   │   ├── api/            # API routes
│   │   │   ├── runs.py     # Run management endpoints
│   │   │   ├── results.py  # Results and exports
│   │   │   ├── concepts.py # Concept details
│   │   │   └── startups.py # Startup details
│   │   ├── core/           # Core business logic (placeholder)
│   │   ├── db/             # Database models and setup
│   │   │   ├── models.py   # SQLModel database models
│   │   │   ├── database.py # Database connection
│   │   │   └── init_db.py  # Database initialization
│   │   └── main.py         # FastAPI app entry point
│   ├── requirements.txt    # Python dependencies
│   └── Dockerfile          # Docker image definition
│
├── frontend/               # Next.js React frontend
│   ├── src/
│   │   ├── app/            # Next.js app router pages
│   │   │   ├── page.tsx    # Landing page
│   │   │   ├── runs/       # Run management pages
│   │   │   │   ├── page.tsx        # Runs list
│   │   │   │   ├── new/page.tsx    # New run form
│   │   │   │   └── [id]/page.tsx   # Run details
│   │   │   └── layout.tsx  # Root layout
│   │   └── lib/
│   │       └── api.ts      # API client
│   ├── package.json        # Node dependencies
│   ├── tailwind.config.js # Tailwind CSS config
│   └── Dockerfile          # Docker image definition
│
├── worker/                 # Background processing pipeline
│   ├── worker/
│   │   ├── search/         # Search orchestration
│   │   │   ├── orchestrator.py    # Main search coordinator
│   │   │   ├── query_generator.py # Multilingual query generation
│   │   │   ├── base.py            # Search provider base class
│   │   │   └── providers/         # Search provider implementations
│   │   │       ├── serpapi.py
│   │   │       ├── tavily.py
│   │   │       ├── brave.py
│   │   │       └── bing.py
│   │   ├── fetch/          # Page fetching
│   │   │   ├── fetcher.py  # Main page fetcher
│   │   │   └── robots.py   # Robots.txt checker
│   │   ├── extract/        # Entity extraction
│   │   │   └── extractor.py # LLM-based extraction
│   │   ├── cluster/        # Concept clustering
│   │   │   └── clusterer.py # Clustering and ranking
│   │   ├── db/             # Database models (shared with backend)
│   │   ├── pipeline.py     # Main pipeline orchestrator
│   │   └── main.py         # Worker entry point
│   ├── requirements.txt    # Python dependencies
│   └── Dockerfile          # Docker image definition
│
├── shared/                 # Shared schemas (future)
│   └── schemas/            # Shared Pydantic models
│
├── docker-compose.yml      # Docker Compose configuration
├── .env.example            # Environment variables template
├── .gitignore             # Git ignore rules
├── README.md               # Main documentation
├── QUICKSTART.md           # Quick start guide
└── setup.sh / setup.ps1    # Setup scripts
```

## Key Components

### Backend (FastAPI)
- **API Layer**: RESTful endpoints for runs, results, concepts, startups
- **Database**: SQLModel models for all entities
- **Storage**: SQLite by default, upgradeable to Postgres

### Frontend (Next.js)
- **Pages**: Landing, runs list, new run form, run details
- **UI**: Tailwind CSS for styling
- **API Client**: Axios-based client for backend communication

### Worker (Python Async)
- **Search Orchestrator**: Coordinates multiple search providers
- **Page Fetcher**: Respects robots.txt, handles rate limiting
- **Entity Extractor**: Uses OpenAI to extract structured data
- **Concept Clusterer**: Groups startups and ranks concepts

## Data Flow

1. **User creates run** → Frontend → Backend API → Database
2. **Worker picks up run** → Search Orchestrator → Multiple providers
3. **Results stored** → Page Fetcher → Robots check → Fetch & clean
4. **Extraction** → Entity Extractor → LLM processing → Structured data
5. **Clustering** → Concept Clusterer → Embeddings → Clusters & ranking
6. **Results available** → Frontend displays → User explores & exports

## Database Schema

- `Run`: Discovery run metadata and progress
- `SearchQuery`: Generated search queries
- `SearchResult`: Search results from providers
- `PageRaw`: Raw HTML content
- `PageClean`: Cleaned and extracted text
- `StartupExtracted`: Structured startup data
- `ConceptCluster`: Concept groups with rankings


