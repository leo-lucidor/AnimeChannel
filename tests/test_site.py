import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from api.app import create_app  # noqa: E402
from api.bibliotheque import analyser_nom, lecteur  # noqa: E402
from api.modeles import Anime, Episode, Utilisateur, db  # noqa: E402


def config(tmp_path):
    return {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/t.db", "SECRET_KEY": "t",
            "ANIMES_DIR": str(tmp_path / "animes"), "WTF_CSRF_ENABLED": False, "TESTING": True}


@pytest.fixture
def app(tmp_path):
    dossier = tmp_path / "animes" / "Mon anime"
    dossier.mkdir(parents=True)
    (dossier / "01 - Début.mp4").write_bytes(bytes(range(100)))
    (dossier / "01 - Début.srt").write_text("1\n00:00:01,500 --> 00:00:02,000\nBonjour, toi\n")
    (dossier / "02.mp4").write_bytes(b"x")
    (dossier / "poster.jpg").write_bytes(b"img")
    (tmp_path / "secret.mp4").write_bytes(b"secret")
    return create_app(config(tmp_path))


@pytest.fixture
def client(app):
    c = app.test_client()
    r = c.post("/installation", data={"nom": "Léo", "email": "a@b.fr", "mot_de_passe": "motdepasse"})
    assert r.status_code == 302
    c.post("/scanner")
    return c


@pytest.mark.parametrize("nom,attendu", [
    ("[Team] Mon anime - 03 - Le départ [1080p]", (3, "Le départ")),
    ("Mon.anime.S01E12.1080p.x264", (12, "")),
    ("Mon anime - 07v2 VOSTFR", (7, "")),
    ("Épisode 5 - La fin", (5, "La fin")),
    ("01 - Les 7 épées", (1, "Les 7 épées")),
    ("24", (24, "")),
    ("Bande annonce", (None, "Bande annonce")),
])
def test_analyse_des_noms(nom, attendu):
    assert analyser_nom(nom, "Mon anime") == attendu


@pytest.mark.parametrize("lien,genre", [
    ("https://www.youtube.com/watch?v=abc-1_2", "iframe"), ("https://youtu.be/abc", "iframe"),
    ("https://www.dailymotion.com/video/x1y2", "iframe"), ("https://www.dailymotion.com/video", "externe"),
    ("https://vimeo.com/123", "iframe"), ("https://exemple.fr/a.mp4?x=1", "video"),
    ("https://www.crunchyroll.com/watch/X", "externe"), ("javascript:alert(1)", "externe"),
])
def test_liens(lien, genre):
    assert lecteur(lien)[0] == genre


def test_acces_reserve(app, client):
    anonyme = app.test_client()
    for page in ("/", "/video/1", "/sous-titres/1", "/affiche/1", "/anime/1"):
        assert anonyme.get(page).location == "/connexion"
    assert anonyme.post("/scanner").status_code == 401
    assert anonyme.get("/installation").location == "/connexion"
    faux = anonyme.post("/connexion", data={"email": "' or 1=1 -- ", "mot_de_passe": "x"})
    assert "incorrect" in faux.text
    assert anonyme.post("/connexion", data={"email": "A@b.fr", "mot_de_passe": "motdepasse"}).location == "/"


def test_import_et_pages(app, client):
    client.post("/scanner")  # un second import ne crée pas de doublon
    with app.app_context():
        assert [(e.numeroEpisode, e.nomE) for e in Episode.query] == [(1, "Début"), (2, "Épisode 2")]
        assert Anime.query.count() == 1
    for page in ("/", "/?q=mon", "/?liste=1", "/anime/1", "/regarder/1", "/ajouter", "/anime/1/modifier"):
        assert client.get(page).status_code == 200, page
    assert client.get("/affiche/1").data == b"img"
    assert client.get("/anime/99").status_code == 404
    partiel = client.get("/video/1", headers={"Range": "bytes=10-19"})
    assert partiel.status_code == 206 and partiel.data == bytes(range(10, 20))
    assert "00:00:01.500 --> 00:00:02.000\nBonjour, toi" in client.get("/sous-titres/1").text


def test_renommer_garde_le_lien_avec_le_dossier(app, client, tmp_path):
    client.post("/anime/1/modifier", data={"nom": "Autre titre"})
    (tmp_path / "animes" / "Mon anime" / "03.mp4").write_bytes(b"x")
    client.post("/scanner")
    with app.app_context():
        assert [(a.nomA, len(a.episodes)) for a in Anime.query] == [("Autre titre", 3)]
        assert Anime.query.one().affiche  # l'affiche du dossier est conservée


def test_progression(client):
    assert client.post("/progression/1", json={"position": 50, "duree": 100}).json == {"vu": False}
    assert "Reprendre l'épisode 1" in client.get("/anime/1").text
    assert client.post("/progression/1", json={"position": 95, "duree": 100}).json == {"vu": True}
    assert "Reprendre l'épisode 2" in client.get("/anime/1").text
    for mauvais in ({}, {"position": "nan", "duree": 1}, {"position": 5, "duree": 1}, [1]):
        assert client.post("/progression/1", json=mauvais).status_code == 400
    client.post("/anime/1/supprimer")
    assert client.get("/regarder/1").status_code == 404
    assert client.get("/").status_code == 200


def test_pas_de_sortie_du_dossier(app, client):
    with app.app_context():
        episode = db.session.get(Episode, 1)
        episode.lienEpisode = "local:../secret.mp4"
        db.session.commit()
    assert client.get("/video/1").status_code == 404
    client.post("/anime/1/episodes", data={"numero": 9, "lien": "local:../secret.mp4"})
    with app.app_context():
        assert Episode.query.filter_by(numeroEpisode=9).count() == 0


def test_csrf_actif(tmp_path):
    c = create_app({**config(tmp_path), "WTF_CSRF_ENABLED": True}).test_client()
    assert c.post("/installation", data={"nom": "a"}).status_code == 400


def test_ancienne_base(tmp_path):
    base = sqlite3.connect(tmp_path / "t.db")
    base.executescript("""
        create table Utilisateur (idUtilisateur integer primary key, nom text, prenom text, email text, motDePasse text);
        create table CategorieAnime (idCategorie integer primary key, nomC text);
        create table Anime (idAnime integer primary key, nomA text, resumeAnime text, idCategorie int);
        insert into Utilisateur values (1, 'L', 'E', 'a@b.fr', 'clair');
        insert into CategorieAnime values (1, 'Isekai');
        insert into Anime values (1, 'Ancien', '', 1);""")
    base.close()
    app = create_app(config(tmp_path))
    c = app.test_client()
    assert c.post("/connexion", data={"email": "a@b.fr", "mot_de_passe": "clair"}).location == "/"
    assert "Ancien" in c.get("/").text
    with app.app_context():
        assert Utilisateur.query.one().motDePasse.startswith("scrypt:")
