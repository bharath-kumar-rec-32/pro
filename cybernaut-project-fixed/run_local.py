from werkzeug.serving import run_simple
from api.index import app

run_simple("127.0.0.1", 8000, app, use_reloader=True, threaded=True)
