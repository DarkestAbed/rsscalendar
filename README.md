# RSSCalendar

Combine multiple public or password-protected ICS calendars into a single RSS
feed. Self-hosted, Dockerized, Python 3.13.

## What it does

- Manage a list of ICS source URLs (each optionally protected with HTTP basic auth).
- Fetches and parses each source on a schedule, expanding recurring events.
- Exposes **one combined RSS feed** at `/feed.xml` covering the next 30 days.
- Dark-themed web UI at `/` to add/remove sources and preview upcoming events.

## Prebuilt image

A multi-arch image is published to the GitHub Container Registry from `main`:

```bash
docker pull ghcr.io/darkestabed/rsscalendar:latest
```

You can run it directly without building:

```bash
docker run -p 8000:8000 -v "$PWD/data:/app/data" \
  -e BASE_URL=http://localhost:8000 \
  ghcr.io/darkestabed/rsscalendar:latest
```

## Run with Docker Compose

The compose file pulls the prebuilt image from GHCR (no local build needed):

```bash
docker compose up
```

Then open <http://localhost:8000>.

- UI:           http://localhost:8000/
- RSS feed:     http://localhost:8000/feed.xml

The SQLite database is persisted in the `./data` volume, so your feeds and
cached events survive restarts.

To build locally instead of pulling (e.g. while developing), use Docker directly:

```bash
docker build -t rsscalendar:dev . && docker compose up
# or, temporarily swap the image field in docker-compose.yml for a local tag
```

## Configuration (environment variables)

| Variable          | Default     | Meaning                                            |
| ----------------- | ----------- | -------------------------------------------------- |
| `PORT`            | `8000`      | Frontend port the UI and RSS feed are served on    |
| `REFRESH_MINUTES` | `30`        | How often to re-fetch all ICS sources               |
| `WINDOW_DAYS`     | `30`        | Events from now through N days appear in the feed  |
| `BASE_URL`        | localhost   | Public base URL used for RSS self-links            |
| `DB_PATH`         | `./data/…`  | SQLite database path                                |
| `HOST`            | `0.0.0.0`   | Bind address inside the container                   |

For the Docker setup these are read from a `.env` file (see `.env.example`):

```bash
cp .env.example .env
# edit .env, e.g. set PORT=8010, then:
docker compose up
```

You can also set them inline for a single run:

```bash
PORT=8010 docker compose up
```

## Run locally (without Docker)

```bash
uv venv --python 3.13 && source .venv/bin/activate
uv pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Security notes

- The UI and RSS feed are **open** — no app-level auth. This is intended for
  localhost / trusted networks. Do not expose the port directly to the internet
  without putting it behind a reverse proxy with auth.
- ICS source credentials are stored in plaintext in the local SQLite file. They
  are used only to fetch the configured ICS URLs.

## Layout

```
app/
  main.py   # FastHTML app: routes, UI, scheduler
  db.py     # SQLite schema + access
  ics.py    # fetch + parse + recurring expansion
  rss.py    # build the combined RSS 2.0 feed
data/       # SQLite database (volume)
```