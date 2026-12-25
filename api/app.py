import os
import secrets
import threading
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask
from flask_wtf.csrf import CSRFProtect

from .anilist import Remplissage
from .bibliotheque import Surveillance
from .comptes import creer_utilisateur
from .conversion import Convertisseur
from .modeles import Utilisateur, db, preparer_base
from .routes import definir_routes

RACINE = Path(__file__).resolve().parent.parent


def cle_secrete(dossier):
    fichier = dossier / "secret_key"
    if not fichier.exists():
        fichier.write_text(secrets.token_hex(32))
        fichier.chmod(0o600)
    return fichier.read_text().strip()


def active(nom):
    """Une option est active sauf si elle vaut 0 dans .env."""
    return os.environ.get(nom, "1").strip().lower() not in ("0", "non", "false")


def create_app(config=None):
    load_dotenv(RACINE / ".env")
    app = Flask(__name__, instance_path=str(RACINE / "instance"))
    app.config.update(
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL"),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        ANIMES_DIR=os.environ.get("ANIMES_DIR") or str(RACINE / "animes"),
        SURVEILLANCE=active("IMPORT_AUTO"),
        INTERVALLE_SURVEILLANCE=15,
        ANILIST_AUTO=active("ANILIST_AUTO"),
        ANILIST_URL="https://graphql.anilist.co",
        ANILIST_PAUSE=2.5,  # secondes entre deux recherches, pour rester sous la limite d'AniList
        CACHE_DIR=os.environ.get("CACHE_DIR") or str(RACINE / "instance" / "conversions"),
        CACHE_GO=float(os.environ.get("CACHE_GO") or 20),
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,
        WTF_CSRF_TIME_LIMIT=None,  # une page de lecture peut rester ouverte longtemps
    )
    app.config.update(config or {})
    if not app.config["SQLALCHEMY_DATABASE_URI"] or not app.config["SECRET_KEY"]:
        Path(app.instance_path).mkdir(exist_ok=True)
    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + str(Path(app.instance_path) / "anime.db")
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = cle_secrete(Path(app.instance_path))
    app.config["ANIMES_DIR"] = str(Path(app.config["ANIMES_DIR"]).expanduser().resolve())

    db.init_app(app)
    CSRFProtect(app)
    with app.app_context():
        preparer_base()

    app.extensions["convertisseur"] = Convertisseur(app.config["CACHE_DIR"], app.config["CACHE_GO"])
    app.extensions["remplissage"] = Remplissage(app)
    app.extensions["surveillance"] = Surveillance(app, app.extensions["remplissage"].lancer)
    definir_routes(app)
    demarrer_au_premier_acces(app)

    @app.cli.command("creer-compte")
    @click.option("--nom", prompt="Pseudo")
    @click.option("--email", prompt="E-mail")
    @click.password_option("--mot-de-passe", prompt="Mot de passe")
    def creer_compte(nom, email, mot_de_passe):
        """Ajoute un compte (famille, amis...)."""
        if Utilisateur.query.filter_by(email=email.strip().lower()).first():
            raise click.ClickException("Un compte utilise déjà cet e-mail.")
        creer_utilisateur(nom, email, mot_de_passe)
        click.echo("Compte créé.")

    return app


def demarrer_au_premier_acces(app):
    """L'import automatique ne tourne que si le site sert des pages, pas en ligne de commande."""
    verrou = threading.Lock()
    deja = []

    @app.before_request
    def demarrer():
        if app.config["SURVEILLANCE"] and not deja:
            with verrou:
                if not deja:
                    deja.append(True)
                    app.extensions["surveillance"].demarrer()
                    app.extensions["remplissage"].lancer()
