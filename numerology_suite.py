"""Optional single-service web suite; portal remains canonical root.

Only reviewed calculator code is mounted; legacy web app, Neon and its
archived database are not imported or migrated.
"""
import sys
from pathlib import Path

from werkzeug.middleware.dispatcher import DispatcherMiddleware

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"numerology_project"))
sys.path.insert(0,str(ROOT/"development_portal"))
sys.path.insert(0,str(ROOT/"telegram_bot"))

from app import create_app as create_portal
from hr_v82 import app as calculator


def create_app(settings=None):
    portal=create_portal({"NUMEROLOGY_ATLAS_ENABLED": True, **(settings or {}),"SUITE_ENABLED":True})
    return DispatcherMiddleware(portal,{"/numerology":calculator})
