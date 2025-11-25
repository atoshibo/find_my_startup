# Quick Start Guide

## Prerequisites Check

Before starting, ensure you have:
- ✅ Python 3.11+ installed
- ✅ Node.js 18+ installed  
- ✅ Docker and Docker Compose (optional but recommended)
- ✅ At least one search API key (SerpAPI, Tavily, Brave, or Bing)
- ✅ OpenAI API key (for LLM extraction)

## Step 1: Environment Setup

1. Copy the environment template:
   ```bash
   # On Linux/Mac
   cp .env.example .env
   
   # On Windows PowerShell
   Copy-Item .env.example .env
   ```

2. Edit `.env` and add your API keys:
   ```env
   OPENAI_API_KEY=sk-...
   SERPAPI_KEY=...  # At least one search provider is recommended
   ```

## Step 2: Start with Docker (Easiest)

```bash
docker-compose up -d
```

This will start:
- Backend API on http://localhost:8000
- Frontend UI on http://localhost:3000
- Worker process (background)
- Redis (for task queue)

## Step 2 Alternative: Local Development

### Backend
```bash
cd backend
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m backend.db.init_db
uvicorn backend.main:app --reload
```

### Worker (in another terminal)
```bash
cd worker
# Use same venv or create new one
pip install -r requirements.txt
python -m gsr_worker.main
```

### Frontend (in another terminal)
```bash
cd frontend
npm install
npm run dev
```

## Step 3: Create Your First Run

1. Open http://localhost:3000 in your browser
2. Click "Start New Discovery Run"
3. Enter seed topics (e.g., "AI for retail ops, field data collection")
4. Configure settings:
   - Max pages per query: 10 (default)
   - Languages: EN, FR, RU (or auto-detect)
   - Strict robots mode: ON (recommended)
5. Click "Start Discovery Run"

## Step 4: Monitor Progress

- View runs at http://localhost:3000/runs
- Click on a run to see detailed progress
- Wait for status to change to "completed"

## Step 5: Explore Results

Once a run is completed:
- View concepts ranked by replicability
- Browse startups by concept
- Export data as CSV
- Filter by sector, country, traction

## Troubleshooting

### "No search providers available"
- Add at least one search API key to `.env`
- Restart the worker service

### "OpenAI client not available"
- Add `OPENAI_API_KEY` to `.env`
- Restart the worker service

### Database errors
- Run `python -m backend.db.init_db` to reinitialize
- Check file permissions on `backend/data/`

### Frontend can't connect to API
- Ensure backend is running on port 8000
- Check `NEXT_PUBLIC_API_URL` in frontend environment

## Next Steps

- Read the full [README.md](README.md) for detailed documentation
- Customize search providers in `worker/gsr_worker/search/providers/`
- Add more languages in `worker/gsr_worker/search/query_generator.py`
- Configure rate limits and concurrency in `.env`


