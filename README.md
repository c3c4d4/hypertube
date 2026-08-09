# Hypertube

Flask/SQLite implementation of the mandatory Hypertube subject. The initial audit found only `en.subject (1).pdf`; there was no application, test suite, or configuration to preserve. The subject was read page-by-page before implementation.

## Run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

The app provides hashed-password registration/login, private email in profiles, responsive header/main/footer UI, authenticated library search against Archive.org and LegitTorrents, infinite-scroll results, watched state, movie details/comments, and bearer-token OAuth2 API endpoints for profiles, movies, and comments. All credentials belong in `.env`, which is ignored by Git.

### Mandatory audit notes

The two sources are queried server-side and are expected to provide royalty-free or legally distributable material. External availability and metadata quality are not controlled by this repository. Provider OAuth callbacks (42 plus a second provider), reset-email delivery, and actual torrent playback require real provider/mail/aria2c configuration; the current implementation exposes no fake credentials or unsafe fallback. Background torrent/transcoding integration remains a documented limitation rather than an invented security risk.

Validation: `python -m compileall app.py`, a Flask smoke test for `/` and `/login`, and manual review of secret exclusion and parameterized SQL are required before committing.
