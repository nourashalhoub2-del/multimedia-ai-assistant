# Backend (Member 3 — FastAPI)

## Setup

From the repository root:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example ..\.env
```

## Run

```bash
cd backend
.venv\Scripts\activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health: http://127.0.0.1:8000/api/v1/health  
- OpenAPI: http://127.0.0.1:8000/docs  

### LiveKit token (optional until configured)

Set `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `LIVEKIT_URL` in `.env`.  
`POST /api/v1/livekit/token` returns **503** when any are missing (no placeholder JWTs).  
If the client omits `room_name`, the backend uses **`assist-{session_id}`** (see `docs/api-contract.md` §4.1).

## Tests

```bash
cd backend
.venv\Scripts\activate
pytest -v
```
