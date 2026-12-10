"""WSGI entry point used by gunicorn on Render."""

from app import create_app

app = create_app()
