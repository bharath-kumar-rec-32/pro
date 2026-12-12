# AI Hub: Bookstore + Sentiment Analyzer + Skin Classifier

One Vercel app, one database (MongoDB Atlas).

| Path          | Project                          | Stack                               |
| ------------- | -------------------------------- | ----------------------------------- |
| `/`           | BookRiot bookstore (+ `/admin/`) | Django 5.2 + django-mongodb-backend |
| `/sentiment/` | Product Sentiment Analyzer       | Flask + Selenium + VADER + PyMongo  |
| `/skin/`      | Skin Disease Classifier          | Flask + ONNX Runtime                |

## Repository layout (must be at the repo ROOT)

```
api/index.py          <- the single Vercel function (mounts all three apps)
bookstore/            <- Django project (manage.py lives here)
sentiment/            <- Flask sentiment app
skin/                 <- Flask skin app + models/skin_disease_model.onnx
skin/training/        <- training scripts (NOT deployed)
vercel.json  requirements.txt  .python-version  throttle.py
```

Do not put training CSVs, `.keras` files, `venv/` or `.env` in the repo (see `.gitignore`).

## Why "framework": null matters

`requirements.txt` lists Flask and Django, so Vercel auto-detects a Python
framework preset. A framework preset takes precedence over `api/index.py`, so only one
app would answer every request and `/sentiment/` and `/skin/` return "Not Found".
`vercel.json` sets `"framework": null` (= "Other") so `api/index.py` is used.
Also set Settings -> Build and Deployment -> Framework Preset = **Other**.

## Run locally

```
python -m venv venv && venv\Scripts\activate        # Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                               # fill MONGO_URI etc.
cd bookstore && python manage.py migrate && python manage.py seed_books && python manage.py createsuperuser && cd ..
python run_local.py                                  # http://127.0.0.1:8000
```

## Deploy

1. MongoDB Atlas: cluster, DB user, Network Access `0.0.0.0/0`.
2. Run the `migrate` / `seed_books` / `createsuperuser` commands above once (they write to Atlas).
3. Push to GitHub (repo root = this folder).
4. vercel.com -> Add New -> Project -> import repo -> Framework Preset **Other** -> Root Directory `./`
   -> add environment variables -> Deploy.

| Env var               | Value                 |
| --------------------- | --------------------- |
| `MONGO_URI`           | Atlas URI             |
| `MONGO_BOOKSTORE_DB`  | `bookstore`           |
| `MONGO_DB_NAME`       | `sentiment_dashboard` |
| `DJANGO_SECRET_KEY`   | random string         |
| `SECRET_KEY`          | random string         |
| `GEMINI_API_KEY`      | Google AI Studio key  |
| `SELENIUM_REMOTE_URL` | optional, Selenium hub URL |

## Troubleshooting "Not Found"

| What you see | Meaning | Fix |
| --- | --- | --- |
| Vercel page: `404 NOT_FOUND` + `DEPLOYMENT_NOT_FOUND` | No successful deployment | Open Deployments -> latest -> Build Logs and fix the error |
| Vercel page: `404 NOT_FOUND` + `NOT_FOUND` | Deployed but no function matched | Check repo root layout, Framework Preset = Other |
| Plain "Not Found" on `/sentiment/` or `/skin/` | A framework preset hijacked routing | Keep `"framework": null` in `vercel.json` |
| "Not Found" on `/` only | Django route/DB problem | Check Runtime Logs and `MONGO_URI` |

## Notes

- Function timeout 300 s; request bodies max 4.5 MB (skin uploads capped at 4 MB).
- Vercel cannot run Chrome: scraping needs `SELENIUM_REMOTE_URL` (Selenium hub elsewhere).
- Retrain: `cd skin/training`, put data in `skin/training/data/`, run `train.py`, `evaluate.py`,
  then `python tools/convert_to_onnx.py skin/training/models/skin_disease_model.keras`.
