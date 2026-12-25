"""Optional single-service web suite; portal remains canonical root.

Only reviewed calculator code is mounted; legacy web app, Neon and its
archived database are not imported or migrated.
"""
from pathlib import Path
import sys

from werkzeug.middleware.dispatcher import DispatcherMiddleware

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"numerology_project"))
sys.path.insert(0,str(ROOT/"development_portal"))

from app import create_app as create_portal  # noqa: E402
from hr_v82 import app as calculator  # noqa: E402


def create_app(settings=None):
    portal=create_portal({**(settings or {}),"SUITE_ENABLED":True})
    return DispatcherMiddleware(portal,{"/numerology":calculator})
