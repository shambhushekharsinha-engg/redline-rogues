# REDLINE ROGUES

A full-stack **3D WebGL Street Racing, Tactical Heist & Open-City** game built with **FastAPI**, **WebSockets**, **Three.js**, and **Python Telegram Bot**.

## Architecture

- **Backend (`backend/`)**: FastAPI REST API, WebSocket Co-Op (`coop_ws.py`), JWT & HMAC authentication (`auth.py`), SQLite/PostgreSQL persistence (`database.py`), and anti-automation verification (`anti_bot.py`).
- **3D Frontend (`frontend/`)**: Three.js WebGL engine (`engine_3d.js`) featuring street racing, tactical sniper/gunner combat, 3D garage, and a drivable/walkable open-city mode.
- **Telegram Bot (`bot/`)**: `python-telegram-bot` companion with dynamic Pillow UI cards (`ui_cards.py`) and signed magic-link browser handoffs.
- **CI/CD & Containers**: Docker, Docker Compose, and GitHub Actions (`.github/workflows/ci.yml`).

## Quick Start

```bash
cd backend
cp .env.example .env
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open `http://localhost:8000` in your browser.

## Docker

```bash
docker compose up --build
```

## Tests

```bash
python -m unittest discover -s tests -v
```
