# MyProductivity

Personal productivity, daily planning and performance analytics app.

- `frontend/`: Next.js, React, TypeScript, Tailwind, shadcn/ui
- `backend/`: FastAPI, SQLAlchemy, Alembic
- Database and login: Supabase (Postgres and Auth)

## Run the backend locally

```bash
docker compose up -d
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
pytest
uvicorn app.main:app --reload
```
