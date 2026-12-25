"""Tables de la base. Les quatre premières reprennent le schéma d'origine du site."""
import re
from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

db = SQLAlchemy()

CATEGORIES = ["Isekai", "Shonen", "Shojo", "Seinen", "Josei", "Kodomo", "Mecha",
              "Romance", "Comédie", "Fantastique", "Tranche de vie", "Non classé"]
NON_CLASSE = "Non classé"
NB_COULEURS = 6

# Colonnes ajoutées depuis l'ancienne version du site : (table, colonne, type SQL)
COLONNES_AJOUTEES = [
    ("Anime", "affiche", "VARCHAR(500)"),
    ("Anime", "annee", "INTEGER"),
    ("Anime", "genres", "VARCHAR(255)"),
    ("Anime", "anilist", "INTEGER"),
    ("Anime", "openingDebut", "INTEGER"),
    ("Anime", "openingFin", "INTEGER"),
    ("Episode", "saison", "INTEGER NOT NULL DEFAULT 1"),
]


class Utilisateur(db.Model):
    __tablename__ = "Utilisateur"
    idUtilisateur = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(255), nullable=False)
    prenom = db.Column(db.String(255), nullable=False, default="")
    email = db.Column(db.String(255), nullable=False, unique=True)
    motDePasse = db.Column(db.String(255), nullable=False)

    profils = db.relationship("Profil", order_by="Profil.idProfil")


class CategorieAnime(db.Model):
    __tablename__ = "CategorieAnime"
    idCategorie = db.Column(db.Integer, primary_key=True)
    nomC = db.Column(db.String(255), nullable=False)


class Anime(db.Model):
    __tablename__ = "Anime"
    idAnime = db.Column(db.Integer, primary_key=True)
    nomA = db.Column(db.String(255), nullable=False)
    resumeAnime = db.Column(db.String(3000), nullable=False, default="")
    idCategorie = db.Column(db.ForeignKey("CategorieAnime.idCategorie"), nullable=False)
    affiche = db.Column(db.String(500))
    annee = db.Column(db.Integer)
    genres = db.Column(db.String(255))
    # Identifiant AniList ; None = jamais cherché, 0 = cherché sans résultat sûr
    anilist = db.Column(db.Integer)
    openingDebut = db.Column(db.Integer)
    openingFin = db.Column(db.Integer)

    categorie = db.relationship(CategorieAnime)
    # Les hors-série (saison 0) passent après les vraies saisons
    episodes = db.relationship(
        "Episode", back_populates="anime", cascade="all, delete-orphan",
        order_by="(Episode.saison == 0, Episode.saison, Episode.numeroEpisode, Episode.idEpisode)")
    favoris = db.relationship("Favori", cascade="all, delete-orphan")
    notes = db.relationship("Note", cascade="all, delete-orphan")

    @property
    def saisons(self):
        return sorted({e.saison for e in self.episodes}, key=lambda s: (s == 0, s))

    @property
    def etiquettes(self):
        """Catégorie et genres, sans doublon."""
        noms = [] if self.categorie.nomC == NON_CLASSE else [self.categorie.nomC]
        noms += [n for n in (self.genres or "").split(", ") if n and n not in noms]
        return noms


class Episode(db.Model):
    __tablename__ = "Episode"
    idEpisode = db.Column(db.Integer, primary_key=True)
    nomE = db.Column(db.String(255), nullable=False)
    numeroEpisode = db.Column(db.Integer, nullable=False)
    saison = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    idAnime = db.Column(db.ForeignKey("Anime.idAnime"), nullable=False)
    # « local:Dossier/fichier.mp4 » ou une adresse http(s)
    lienEpisode = db.Column(db.String(255), nullable=False)

    anime = db.relationship(Anime, back_populates="episodes")
    suivis = db.relationship("Suivi", back_populates="episode", cascade="all, delete-orphan")
    visionnages = db.relationship("Visionnage", back_populates="episode",
                                  cascade="all, delete-orphan")

    @property
    def titre(self):
        """Le titre, ou None s'il ne dit rien de plus que le numéro."""
        return None if re.fullmatch(r"[ÉéEe]pisode \d+", self.nomE) else self.nomE

    @property
    def libelle(self):
        if self.saison == 0:
            return f"Hors-série {self.numeroEpisode}"
        if self.anime.saisons == [1]:
            return f"Épisode {self.numeroEpisode}"
        return f"Saison {self.saison}, épisode {self.numeroEpisode}"


class Profil(db.Model):
    __tablename__ = "Profil"
    idProfil = db.Column(db.Integer, primary_key=True)
    idUtilisateur = db.Column(db.ForeignKey("Utilisateur.idUtilisateur"), nullable=False)
    nom = db.Column(db.String(40), nullable=False)
    couleur = db.Column(db.Integer, nullable=False, default=0)

    suivis = db.relationship("Suivi", cascade="all, delete-orphan")
    favoris = db.relationship("Favori", cascade="all, delete-orphan")
    notes = db.relationship("Note", cascade="all, delete-orphan")
    visionnages = db.relationship("Visionnage", cascade="all, delete-orphan")


class Suivi(db.Model):
    """Où en est un profil dans un épisode."""
    __tablename__ = "Suivi"
    idProfil = db.Column(db.ForeignKey("Profil.idProfil"), primary_key=True)
    idEpisode = db.Column(db.ForeignKey("Episode.idEpisode"), primary_key=True)
    position = db.Column(db.Float, nullable=False, default=0)
    duree = db.Column(db.Float, nullable=False, default=0)
    vu = db.Column(db.Boolean, nullable=False, default=False)
    maj = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    episode = db.relationship(Episode, back_populates="suivis")

    @property
    def pourcent(self):
        if self.vu:
            return 100
        return min(100, round(100 * self.position / self.duree)) if self.duree else 0


class Favori(db.Model):
    __tablename__ = "Favori"
    idProfil = db.Column(db.ForeignKey("Profil.idProfil"), primary_key=True)
    idAnime = db.Column(db.ForeignKey("Anime.idAnime"), primary_key=True)


class Note(db.Model):
    __tablename__ = "Note"
    idProfil = db.Column(db.ForeignKey("Profil.idProfil"), primary_key=True)
    idAnime = db.Column(db.ForeignKey("Anime.idAnime"), primary_key=True)
    valeur = db.Column(db.Integer, nullable=False)


class Visionnage(db.Model):
    """Temps réellement regardé, cumulé par jour et par épisode."""
    __tablename__ = "Visionnage"
    idProfil = db.Column(db.ForeignKey("Profil.idProfil"), primary_key=True)
    idEpisode = db.Column(db.ForeignKey("Episode.idEpisode"), primary_key=True)
    jour = db.Column(db.Date, primary_key=True, default=date.today)
    secondes = db.Column(db.Float, nullable=False, default=0)

    episode = db.relationship(Episode, back_populates="visionnages")


class FichierRetire(db.Model):
    """Vidéo retirée du site par l'utilisateur : l'import automatique ne la remet pas."""
    __tablename__ = "FichierRetire"
    lien = db.Column(db.String(255), primary_key=True)


def creer_profil(utilisateur, nom):
    profil = Profil(idUtilisateur=utilisateur.idUtilisateur, nom=nom.strip()[:40] or "Moi",
                    couleur=len(utilisateur.profils) % NB_COULEURS)
    utilisateur.profils.append(profil)
    db.session.flush()
    return profil


def preparer_base():
    """Crée ce qui manque et convertit les anciennes tables, sans perdre de données."""
    db.create_all()
    for table, colonne, genre in COLONNES_AJOUTEES:
        if colonne not in {c["name"] for c in inspect(db.engine).get_columns(table)}:
            db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {colonne} {genre}"))
    db.session.commit()

    if not db.session.query(CategorieAnime).first():
        db.session.add_all(CategorieAnime(nomC=nom) for nom in CATEGORIES)

    # Avant les profils, la progression et la liste étaient rattachées au compte.
    tables = {t.lower(): t for t in inspect(db.engine).get_table_names()}
    for utilisateur in Utilisateur.query.filter(~Utilisateur.profils.any()):
        profil = creer_profil(utilisateur, utilisateur.nom)
        ids = {"p": profil.idProfil, "u": utilisateur.idUtilisateur}
        if "progression" in tables:
            db.session.execute(text(
                "INSERT INTO Suivi (idProfil, idEpisode, position, duree, vu, maj) "
                f"SELECT :p, idEpisode, position, duree, vu, maj FROM {tables['progression']} "
                "WHERE idUtilisateur = :u"), ids)
        if "maliste" in tables:
            db.session.execute(text(
                "INSERT INTO Favori (idProfil, idAnime) "
                f"SELECT :p, idAnime FROM {tables['maliste']} WHERE idUtilisateur = :u"), ids)
    db.session.commit()
    # Une fois copiées, elles bloqueraient la suppression d'épisodes (clés étrangères).
    for ancienne in ("progression", "maliste"):
        if ancienne in tables:
            db.session.execute(text(f"DROP TABLE {tables[ancienne]}"))
    db.session.commit()


def categorie_par_defaut():
    categorie = CategorieAnime.query.filter_by(nomC=NON_CLASSE).first()
    if not categorie:
        categorie = CategorieAnime(nomC=NON_CLASSE)
        db.session.add(categorie)
        db.session.flush()
    return categorie
