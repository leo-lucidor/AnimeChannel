"""Point d'entrée WSGI : expose l'application sous le nom `app`."""
from .app import create_app

app = create_app()
