import json
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from api.anilist import meilleure  # noqa: E402
from api.app import create_app  # noqa: E402
from api.bibliotheque import analyser_nom, lecteur, saison_du_dossier  # noqa: E402
from api.modeles import Anime, Episode, Favori, Profil, Suivi, Utilisateur, db  # noqa: E402


def config(tmp_path):
    return {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/t.db", "SECRET_KEY": "t",
            "ANIMES_DIR": str(tmp_path / "animes"), "WTF_CSRF_ENABLED": False, "TESTING": True,
            "SURVEILLANCE": False, "ANILIST_AUTO": False, "ANILIST_PAUSE": 0,
            "CACHE_DIR": str(tmp_path / "cache")}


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
    ("[Team] Mon anime - 03 - Le départ [1080p]", (None, 3, "Le départ")),
    ("Mon.anime.S01E12.1080p.x264", (1, 12, "")),
    ("Mon anime - 07v2 VOSTFR", (None, 7, "")),
    ("Épisode 5 - La fin", (None, 5, "La fin")),
    ("01 - Les 7 épées", (None, 1, "Les 7 épées")),
    ("24", (None, 24, "")),
    ("Bande annonce", (None, None, "Bande annonce")),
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
    for page in ("/", "/?q=mon", "/?liste=1", "/anime/1", "/regarder/1", "/ajouter", "/anime/1/modifier", "/stats", "/profils",
                 "/profils?gerer=1", "/sw.js", "/hors-ligne", "/static/manifest.webmanifest"):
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
    for mauvais in ({}, {"position": "nan", "duree": 1}, {"position": 5, "duree": 1}, [1],
                    {"position": 1, "duree": 2, "regarde": "nan"}):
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


# --- Profils ---

def test_profils_separes(app, client):
    client.post("/progression/1", json={"position": 50, "duree": 100})
    client.post("/anime/1/liste")
    client.post("/anime/1/note", data={"valeur": 4})
    client.post("/profils", data={"nom": "Zoé"})
    client.post("/profils/2/choisir")
    assert "Reprendre" not in client.get("/anime/1").text
    assert "Votre liste est vide" in client.get("/?liste=1").text
    assert "4 / 5" not in client.get("/stats").text
    client.post("/profils/1/choisir")
    assert "4 / 5" in client.get("/stats").text
    client.post("/anime/1/note", data={"valeur": 4})  # recliquer efface
    assert "4 / 5" not in client.get("/stats").text

    # une nouvelle connexion avec plusieurs profils demande qui regarde
    autre = app.test_client()
    autre.post("/connexion", data={"email": "a@b.fr", "mot_de_passe": "motdepasse"})
    assert autre.get("/").location == "/profils"
    assert autre.get("/profils").status_code == 200

    client.post("/profils/1/supprimer")
    client.post("/profils/2/supprimer")  # le dernier reste
    with app.app_context():
        assert [p.nom for p in Profil.query] == ["Zoé"]
        assert Suivi.query.count() == Favori.query.count() == 0


def test_profil_d_un_autre_compte(app, client):
    app.test_cli_runner().invoke(args=["creer-compte", "--nom", "B", "--email", "b@b.fr",
                                       "--mot-de-passe", "motdepasse"])
    assert client.post("/profils/2/choisir").status_code == 404
    assert client.post("/profils/2/supprimer").status_code == 404


def test_statistiques(client):
    for _ in range(2):
        client.post("/progression/1", json={"position": 95, "duree": 100, "regarde": 1800})
    page = client.get("/stats").text
    assert "1 h 00" in page and "Mon anime" in page


# --- Saisons et import automatique ---

@pytest.mark.parametrize("nom,saison", [
    ("Saison 2", 2), ("season_03", 3), ("S1 VOSTFR", 1), ("Films", 0), ("OAV", 0),
    ("Spirale", None), ("Naruto", None), ("Sp 2020", None)])
def test_dossier_de_saison(nom, saison):
    assert saison_du_dossier(nom) == saison


def test_saisons(app, client, tmp_path):
    for chemin in ("Saison 1/01.mp4", "Saison 2/01.mp4", "Films/Le film.mp4", "S03E05.mp4"):
        fichier = tmp_path / "animes" / "Grande série" / chemin
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_bytes(b"x")
    client.post("/scanner")
    with app.app_context():
        fiche = Anime.query.filter_by(nomA="Grande série").one()
        assert [(e.saison, e.numeroEpisode) for e in fiche.episodes] == [(1, 1), (2, 1), (3, 5), (0, 1)]
        assert fiche.episodes[1].libelle == "Saison 2, épisode 1"
        numero = fiche.idAnime
    assert "Saison 3" in client.get(f"/anime/{numero}?saison=2").text


def test_regroupe_les_anciennes_fiches_par_saison(app, client, tmp_path):
    """L'import d'avant créait une fiche par saison : la progression doit survivre."""
    with app.app_context():
        for saison in (1, 2):
            fiche = Anime(nomA=f"Série – Saison {saison}", idCategorie=1)
            fiche.episodes.append(Episode(nomE="Épisode 1", numeroEpisode=1,
                                          lienEpisode=f"local:Série/Saison {saison}/01.mp4"))
            db.session.add(fiche)
        db.session.flush()
        dernier = fiche.episodes[0].idEpisode
        db.session.add(Suivi(idProfil=1, idEpisode=dernier, position=5, duree=10))
        db.session.add(Favori(idProfil=1, idAnime=fiche.idAnime))
        db.session.commit()
    client.post("/scanner")
    with app.app_context():
        serie = Anime.query.filter(Anime.nomA.startswith("Série")).one()
        assert serie.nomA == "Série" and [e.saison for e in serie.episodes] == [1, 2]
        assert db.session.get(Suivi, (1, dernier)).position == 5
        assert Favori.query.one().idAnime == serie.idAnime


def test_import_automatique(app, client, tmp_path):
    surveillance = app.extensions["surveillance"]
    fichier = tmp_path / "animes" / "Mon anime" / "03.mp4"
    fichier.write_bytes(b"debut")
    assert surveillance.passer() is None       # vu une première fois
    fichier.write_bytes(b"debut et suite")
    assert surveillance.passer() is None       # encore en cours de copie
    assert surveillance.passer()["episodes"] == 1

    client.post("/episode/3/supprimer")        # retiré : ne doit pas revenir tout seul
    assert surveillance.passer() is None and surveillance.passer() is None
    client.post("/scanner")
    with app.app_context():
        assert Episode.query.count() == 2
    client.post("/scanner", data={"retires": "1"})
    with app.app_context():
        assert Episode.query.count() == 3


# --- Opening ---

def test_opening(client):
    client.post("/anime/1/opening", data={"episode": 1, "debut": "1:20", "fin": "2:50"})
    assert 'data-opening="80,170"' in client.get("/regarder/2").text
    for debut, fin in (("2:00", "1:00"), ("1:75", "3:00"), ("", "1:00"), ("abc", "1:00")):
        client.post("/anime/1/opening", data={"episode": 1, "debut": debut, "fin": fin})
        assert 'data-opening="80,170"' in client.get("/regarder/1").text
    client.post("/anime/1/opening", data={"episode": 1, "debut": "", "fin": ""})
    assert "data-opening" not in client.get("/regarder/1").text


# --- AniList (faux serveur local) ---

MEDIAS = [
    {"id": 7, "title": {"romaji": "Mon Animé", "english": None, "native": "僕"}, "synonyms": [],
     "description": "Ligne 1<br><br><i>Ligne</i> &amp; 2", "genres": ["Comedy", "Action"],
     "startDate": {"year": 2016}, "coverImage": {"extraLarge": "https://img.example/7.jpg"}},
    {"id": 8, "title": {"romaji": "Tout autre chose"}, "synonyms": None, "description": None,
     "genres": None, "startDate": None, "coverImage": None}]


@pytest.fixture
def anilist(app):
    class Faux(BaseHTTPRequestHandler):
        def do_POST(self):
            requete = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            recues.append(requete["variables"]["recherche"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"data": {"Page": {"media": MEDIAS}}}).encode())

        def log_message(self, *_):
            pass

    recues = []
    serveur = HTTPServer(("127.0.0.1", 0), Faux)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    app.config["ANILIST_URL"] = f"http://127.0.0.1:{serveur.server_port}/"
    yield recues
    serveur.shutdown()


def test_anilist_automatique(app, client, anilist):
    client.post("/ajouter", data={"nom": "Inconnu au bataillon", "resume": "Le mien"})
    app.extensions["remplissage"].passer()
    app.extensions["remplissage"].passer()  # rien n'est cherché deux fois
    assert anilist == ["Mon anime", "Inconnu au bataillon"]
    with app.app_context():
        fiche, inconnu = Anime.query.order_by(Anime.idAnime)
        assert (fiche.anilist, fiche.annee, fiche.genres) == (7, 2016, "Comédie, Action")
        assert fiche.resumeAnime == "Ligne 1\n\nLigne & 2"
        assert fiche.affiche.startswith("local:")  # l'image du dossier est gardée
        assert (inconnu.anilist, inconnu.resumeAnime, inconnu.affiche) == (0, "Le mien", None)
    assert "Mon anime" in client.get("/?genre=Comédie").text


def test_anilist_titre_abrege():
    fiches = [{"noms": ["Sousou no Frieren", "Frieren: Beyond Journey's End"]}, {"noms": ["Frierenix Z"]}]
    assert meilleure(fiches, "Frieren") is fiches[0]
    assert meilleure([{"noms": ["Boruto"]}], "Naruto") is None
    assert meilleure(fiches, "Journey") is None and meilleure(fiches, "Frie") is None


def test_anilist_manuel_et_panne(app, client, anilist):
    assert "Tout autre chose" in client.get("/anime/1/infos").text
    client.post("/anime/1/infos", data={"q": "x", "choix": "7"})
    with app.app_context():
        assert db.session.get(Anime, 1).affiche == "https://img.example/7.jpg"
    app.config["ANILIST_URL"] = "http://127.0.0.1:9/"
    assert "injoignable" in client.get("/anime/1/infos").text


# --- Conversion ---

@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
@pytest.mark.parametrize("codec,copie", [("libx264", True), ("libx265", False)])
def test_conversion_mkv(app, client, tmp_path, codec, copie):
    srt, chapitres = tmp_path / "s.srt", tmp_path / "c.txt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n")
    chapitres.write_text(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1\nSTART=2\nEND=32\ntitle=Opening\n")
    mkv = tmp_path / "animes" / "Mon anime" / "03.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:r=5:d=40",
                    "-f", "lavfi", "-i", "sine=d=40", "-i", srt, "-i", chapitres,
                    "-map", "0", "-map", "1", "-map", "2", "-map_chapters", "3", "-c:v", codec,
                    "-pix_fmt", "yuv420p", "-c:a", "ac3", "-c:s", "ass", mkv], check=True,
                   capture_output=True)
    client.post("/scanner")
    page = client.get("/regarder/3").text
    assert 'id="conversion" >' in page and "<video" not in page
    assert client.post("/conversion/3").json["etat"] in ("attente", "cours", "pret")
    limite = time.time() + 40
    while client.get("/conversion/3").json["etat"] != "pret":
        assert client.get("/conversion/3").json["etat"] != "echec" and time.time() < limite
        time.sleep(.1)
    page = client.get("/regarder/3").text
    assert "<video" in page and 'data-opening="2,32"' in page
    assert "Bonjour" in client.get("/sous-titres/3").text
    converti = next((tmp_path / "cache").glob("*.mp4"))
    assert client.get("/video/3").data == converti.read_bytes()
    codecs = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                             "-of", "csv=p=0", converti], capture_output=True, text=True).stdout.split()
    assert codecs == ["h264", "aac"]
    assert not list((tmp_path / "cache").glob("*.partiel*"))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
def test_conversion_impossible(client):
    client.post("/conversion/2?forcer=1")  # 02.mp4 n'est pas une vidéo
    limite = time.time() + 10
    while client.get("/conversion/2").json["etat"] != "echec":
        assert time.time() < limite
        time.sleep(.05)


# --- Migration ---

def test_base_de_la_version_sans_profils(tmp_path):
    base = sqlite3.connect(tmp_path / "t.db")
    base.executescript("""
        create table Utilisateur (idUtilisateur integer primary key, nom text, prenom text, email text, motDePasse text);
        create table CategorieAnime (idCategorie integer primary key, nomC text);
        create table Anime (idAnime integer primary key, nomA text, resumeAnime text, idCategorie int, affiche text);
        create table Episode (idEpisode integer primary key, nomE text, numeroEpisode int, idAnime int, lienEpisode text);
        create table Progression (idUtilisateur int, idEpisode int, position float, duree float, vu boolean, maj datetime);
        create table MaListe (idUtilisateur int, idAnime int);
        insert into Utilisateur values (1, 'Léo', '', 'a@b.fr', 'x');
        insert into CategorieAnime values (1, 'Isekai');
        insert into Anime values (1, 'A', '', 1, null);
        insert into Episode values (1, 'E', 1, 1, 'https://youtu.be/abc');
        insert into Progression values (1, 1, 42, 100, 0, '2026-12-24 20:00:00.000000');
        insert into MaListe values (1, 1);""")
    base.close()
    for _ in range(2):  # un second démarrage ne change rien
        app = create_app(config(tmp_path))
        with app.app_context():
            assert Profil.query.one().nom == "Léo"
            assert Suivi.query.one().position == 42 and Favori.query.count() == 1
            assert Episode.query.one().saison == 1
