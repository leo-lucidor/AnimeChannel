"""Tables de la base. Les quatre premières reprennent le schéma d'origine du site."""
from datetime import datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

db = SQLAlchemy()

CATEGORIES = ["Isekai", "Shonen", "Shojo", "Seinen", "Josei", "Kodomo", "Mecha",
              "Romance", "Comédie", "Fantastique", "Tranche de vie", "Non classé"]


class Utilisateur(db.Model):
    __tablename__ = "Utilisateur"
    idUtilisateur = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(255), nullable=False)
    prenom = db.Column(db.String(255), nullable=False, default="")
    email = db.Column(db.String(255), nullable=False, unique=True)
    motDePasse = db.Column(db.String(255), nullable=False)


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

    categorie = db.relationship(CategorieAnime)
    episodes = db.relationship("Episode", back_populates="anime", cascade="all, delete-orphan",
                               order_by="Episode.numeroEpisode, Episode.idEpisode")
    favoris = db.relationship("MaListe", cascade="all, delete-orphan")


class Episode(db.Model):
    __tablename__ = "Episode"
    idEpisode = db.Column(db.Integer, primary_key=True)
    nomE = db.Column(db.String(255), nullable=False)
    numeroEpisode = db.Column(db.Integer, nullable=False)
    idAnime = db.Column(db.ForeignKey("Anime.idAnime"), nullable=False)
    # « local:Dossier/fichier.mp4 » ou une adresse http(s)
    lienEpisode = db.Column(db.String(255), nullable=False)

    anime = db.relationship(Anime, back_populates="episodes")
    progressions = db.relationship("Progression", back_populates="episode",
                                   cascade="all, delete-orphan")


class Progression(db.Model):
    __tablename__ = "Progression"
    idUtilisateur = db.Column(db.ForeignKey("Utilisateur.idUtilisateur"), primary_key=True)
    idEpisode = db.Column(db.ForeignKey("Episode.idEpisode"), primary_key=True)
    position = db.Column(db.Float, nullable=False, default=0)
    duree = db.Column(db.Float, nullable=False, default=0)
    vu = db.Column(db.Boolean, nullable=False, default=False)
    maj = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    episode = db.relationship(Episode, back_populates="progressions")

    @property
    def pourcent(self):
        if self.vu:
            return 100
        return min(100, round(100 * self.position / self.duree)) if self.duree else 0


class MaListe(db.Model):
    __tablename__ = "MaListe"
    idUtilisateur = db.Column(db.ForeignKey("Utilisateur.idUtilisateur"), primary_key=True)
    idAnime = db.Column(db.ForeignKey("Anime.idAnime"), primary_key=True)


def preparer_base():
    """Crée ce qui manque, sans jamais toucher aux données existantes."""
    db.create_all()
    colonnes = {c["name"] for c in inspect(db.engine).get_columns("Anime")}
    if "affiche" not in colonnes:  # base créée par l'ancienne version du site
        db.session.execute(text("ALTER TABLE Anime ADD COLUMN affiche VARCHAR(500)"))
        db.session.commit()
    if not db.session.query(CategorieAnime).first():
        db.session.add_all(CategorieAnime(nomC=nom) for nom in CATEGORIES)
        db.session.commit()


def categorie_par_defaut():
    categorie = CategorieAnime.query.filter_by(nomC="Non classé").first()
    if not categorie:
        categorie = CategorieAnime(nomC="Non classé")
        db.session.add(categorie)
        db.session.flush()
    return categorie
