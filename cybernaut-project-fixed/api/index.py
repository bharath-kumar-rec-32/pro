import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bookstore"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.wsgi import get_wsgi_application
from werkzeug.middleware.dispatcher import DispatcherMiddleware

from sentiment.app import app as sentiment_app
from skin.app import app as skin_app

app = DispatcherMiddleware(get_wsgi_application(), {
    "/sentiment": sentiment_app,
    "/skin": skin_app,
})
