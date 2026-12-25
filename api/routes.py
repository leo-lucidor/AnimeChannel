"""API JSON du site, sous /api. Le reste des adresses renvoie l'application React (dossier web/)."""
import os
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from flask import Response, abort, g, request, send_from_directory, session, url_for
from flask_wtf.csrf import CSRFError, generate_csrf
from werkzeug.exceptions import HTTPException
from werkzeug.utils import safe_join

from . import anilist, conversion
from .bibliotheque import LOCAL, en_vtt, fichier_sous_titres, lecteur, lien_http, retirer, scanner
from .comptes import creer_utilisateur, verifier_mot_de_passe
from .modeles import (Anime, CategorieAnime, Episode, Favori, FichierRetire, Note, Profil, Suivi,
                      Utilisateur, Visionnage, categorie_par_defaut, creer_profil, db)

SEUIL_VU = 0.92  # au-delà, il ne reste que le générique
ROUTES_PUBLIQUES = {"static", "application", "service_worker", "etat_session", "connexion",
                    "installation", "deconnexion"}
SANS_PROFIL = {"ajouter_profil", "choisir_profil", "modifier_profil", "supprimer_profil"}
JOURS_GRAPHIQUE = 30


class Refus(Exception):
    """Erreur à montrer telle quelle à l'utilisateur."""

    def __init__(self, message, code=400):
        super().__init__(message)
        self.message, self.code = message, code


def corps():
    donnees = request.get_json(silent=True)
    return donnees if isinstance(donnees, dict) else {}


def texte(donnees, cle, maximum=255):
    valeur = donnees.get(cle)
    return str(valeur).strip()[:maximum] if isinstance(valeur, (str, int)) else ""


def entier(donnees, cle, defaut=None):
    try:
        return int(donnees.get(cle, defaut))
    except (TypeError, ValueError):
        return None


def suivis():
    """Suivis du profil, par identifiant d'épisode."""
    return {s.idEpisode: s for s in Suivi.query.filter_by(idProfil=g.profil.idProfil)}


def episode_a_lancer(anime, suivi):
    """Le premier épisode après le dernier vu, ou celui resté en cours."""
    touches = [e for e in anime.episodes if e.idEpisode in suivi]
    if not touches:
        return anime.episodes[0] if anime.episodes else None
    dernier = max(touches, key=lambda e: suivi[e.idEpisode].maj)
    if not suivi[dernier.idEpisode].vu:
        return dernier
    reste = anime.episodes[anime.episodes.index(dernier) + 1:]
    return next((e for e in reste if e.idEpisode not in suivi or not suivi[e.idEpisode].vu), None)


def lire_temps(saisie):
    """« 1:35 » ou « 95 » -> 95 ; None si vide ; ValueError si illisible."""
    if not saisie:
        return None
    trouve = re.fullmatch(r"(?:(\d{1,3}):)?(\d{1,4})", saisie)
    if not trouve or (trouve[1] and int(trouve[2]) > 59):
        raise ValueError(saisie)
    return int(trouve[1] or 0) * 60 + int(trouve[2])


# --- Mise en JSON ------------------------------------------------------------

def json_affiche(anime):
    if (anime.affiche or "").startswith(LOCAL):
        return url_for("affiche", id=anime.idAnime)
    return anime.affiche if lien_http(anime.affiche) else None


def json_episode(episode, suivi):
    ligne = suivi.get(episode.idEpisode)
    return {"id": episode.idEpisode, "numero": episode.numeroEpisode, "saison": episode.saison,
            "nom": episode.nomE, "titre": episode.titre, "libelle": episode.libelle,
            "vu": bool(ligne and ligne.vu), "pourcent": ligne.pourcent if ligne else 0,
            "commence": bool(ligne)}


def json_profil(profil):
    return {"id": profil.idProfil, "nom": profil.nom, "couleur": profil.couleur}


def definir_routes(app):
    convertisseur = app.extensions["convertisseur"]

    def chemin_local(episode):
        """Chemin de la vidéo sur le disque, ou None."""
        genre, relatif = lecteur(episode.lienEpisode)
        chemin = safe_join(app.config["ANIMES_DIR"], relatif) if genre == "local" else None
        return Path(chemin) if chemin and os.path.isfile(chemin) else None

    @app.before_request
    def exiger_connexion():
        g.utilisateur = g.profil = None
        if request.endpoint in ("static", "application", "service_worker"):
            return
        if session.get("uid"):
            g.utilisateur = db.session.get(Utilisateur, session["uid"])
        if not g.utilisateur:
            if request.endpoint not in ROUTES_PUBLIQUES:
                raise Refus("Connectez-vous pour continuer.", 401)
            return
        profils = g.utilisateur.profils
        g.profil = next((p for p in profils if p.idProfil == session.get("pid")), None)
        if not g.profil and len(profils) <= 1:
            g.profil = profils[0] if profils else creer_profil(g.utilisateur, g.utilisateur.nom)
            db.session.commit()
            session["pid"] = g.profil.idProfil
        if not g.profil and request.endpoint not in ROUTES_PUBLIQUES | SANS_PROFIL:
            raise Refus("Choisissez un profil.", 409)

    # --- Erreurs -------------------------------------------------------------

    @app.errorhandler(Refus)
    def refus(exc):
        return {"erreur": exc.message}, exc.code

    @app.errorhandler(CSRFError)
    def jeton_perime(_):
        return {"erreur": "La page a expiré. Rechargez-la et recommencez.", "code": "csrf"}, 400

    @app.errorhandler(HTTPException)
    def erreur_http(exc):
        messages = {404: "Introuvable.", 400: "Demande invalide."}
        return {"erreur": messages.get(exc.code, "Une erreur est survenue.")}, exc.code

    # --- Application React ---------------------------------------------------

    @app.get("/")
    @app.get("/<path:chemin>")
    def application(chemin=""):
        """Toutes les pages : c'est React qui choisit quoi afficher selon l'adresse."""
        if chemin.startswith("api/"):
            abort(404)
        reponse = send_from_directory(app.static_folder, "index.html")
        reponse.headers["Cache-Control"] = "no-cache"
        return reponse

    @app.get("/sw.js")
    def service_worker():
        reponse = send_from_directory(app.static_folder, "sw.js", mimetype="text/javascript")
        reponse.headers["Cache-Control"] = "no-cache"
        return reponse

    # --- Session et comptes --------------------------------------------------

    @app.get("/api/session")
    def etat_session():
        return {
            "jeton": generate_csrf(),
            "installation": not g.utilisateur and not Utilisateur.query.first(),
            "connecte": bool(g.utilisateur),
            "profil": json_profil(g.profil) if g.profil else None,
            "profils": [json_profil(p) for p in g.utilisateur.profils] if g.utilisateur else [],
        }

    def ouvrir_session(utilisateur):
        session.clear()
        session.permanent = True
        session["uid"] = utilisateur.idUtilisateur

    @app.post("/api/connexion")
    def connexion():
        donnees = corps()
        email = texte(donnees, "email").lower()
        trouve = Utilisateur.query.filter(db.func.lower(Utilisateur.email) == email).first()
        if not trouve or not verifier_mot_de_passe(trouve, str(donnees.get("motDePasse", ""))):
            raise Refus("E-mail ou mot de passe incorrect.")
        ouvrir_session(trouve)
        return {}

    @app.post("/api/installation")
    def installation():
        """Création du tout premier compte ; fermée ensuite."""
        if Utilisateur.query.first():
            raise Refus("Un compte existe déjà. Connectez-vous.", 403)
        donnees = corps()
        nom, email = texte(donnees, "nom"), texte(donnees, "email")
        mot_de_passe = str(donnees.get("motDePasse", ""))
        if not nom or "@" not in email:
            raise Refus("Indiquez un pseudo et un e-mail valide.")
        if len(mot_de_passe) < 8:
            raise Refus("Le mot de passe doit faire au moins 8 caractères.")
        ouvrir_session(creer_utilisateur(nom, email, mot_de_passe))
        return {}

    @app.post("/api/deconnexion")
    def deconnexion():
        session.clear()
        return {}

    # --- Profils -------------------------------------------------------------

    def mon_profil(id):
        profil = db.session.get(Profil, id)
        if not profil or profil.idUtilisateur != g.utilisateur.idUtilisateur:
            abort(404)
        return profil

    @app.post("/api/profils")
    def ajouter_profil():
        nom = texte(corps(), "nom", 40)
        if not nom:
            raise Refus("Donnez un nom au profil.")
        if len(g.utilisateur.profils) >= 12:
            raise Refus("Un compte peut avoir 12 profils au maximum.")
        profil = creer_profil(g.utilisateur, nom)
        db.session.commit()
        return json_profil(profil)

    @app.post("/api/profils/<int:id>/choisir")
    def choisir_profil(id):
        session["pid"] = mon_profil(id).idProfil
        return {}

    @app.patch("/api/profils/<int:id>")
    def modifier_profil(id):
        profil = mon_profil(id)
        profil.nom = texte(corps(), "nom", 40) or profil.nom
        db.session.commit()
        return json_profil(profil)

    @app.delete("/api/profils/<int:id>")
    def supprimer_profil(id):
        profil = mon_profil(id)
        if len(g.utilisateur.profils) == 1:
            raise Refus("Il faut garder au moins un profil.")
        db.session.delete(profil)
        db.session.commit()
        return {}

    # --- Catalogue -----------------------------------------------------------

    @app.get("/api/catalogue")
    def catalogue():
        suivi = suivis()
        ma_liste = {f.idAnime for f in Favori.query.filter_by(idProfil=g.profil.idProfil)}
        tous = Anime.query.options(db.selectinload(Anime.episodes),
                                   db.joinedload(Anime.categorie)).all()
        tous.sort(key=lambda a: a.nomA.lower())
        reprendre = []
        for anime in tous:
            dates = [suivi[e.idEpisode].maj for e in anime.episodes if e.idEpisode in suivi]
            episode = episode_a_lancer(anime, suivi) if dates else None
            if episode:
                reprendre.append((max(dates), episode))
        reprendre.sort(key=lambda r: r[0], reverse=True)
        return {
            "dossier": app.config["ANIMES_DIR"],
            "animes": [{"id": a.idAnime, "titre": a.nomA, "affiche": json_affiche(a),
                        "etiquettes": a.etiquettes, "nbSaisons": len(a.saisons),
                        "nbEpisodes": len(a.episodes), "dansListe": a.idAnime in ma_liste}
                       for a in tous],
            "reprendre": [json_episode(e, suivi) | {"anime": {
                "id": e.idAnime, "titre": e.anime.nomA, "affiche": json_affiche(e.anime)}}
                for _, e in reprendre[:7]],
        }

    @app.get("/api/animes/<int:id>")
    def anime(id):
        fiche = db.get_or_404(Anime, id)
        suivi = suivis()
        a_lancer = episode_a_lancer(fiche, suivi)
        note = db.session.get(Note, (g.profil.idProfil, id))
        return {
            "id": id, "titre": fiche.nomA, "resume": fiche.resumeAnime, "affiche": json_affiche(fiche),
            "afficheLocale": (fiche.affiche or "").startswith(LOCAL),
            "idCategorie": fiche.idCategorie, "genres": fiche.genres or "", "annee": fiche.annee,
            "etiquettes": fiche.etiquettes, "saisons": fiche.saisons,
            "episodes": [json_episode(e, suivi) for e in fiche.episodes],
            "aLancer": json_episode(a_lancer, suivi) if a_lancer else None,
            "commence": any(e.idEpisode in suivi for e in fiche.episodes),
            "note": note.valeur if note else 0,
            "dansListe": bool(db.session.get(Favori, (g.profil.idProfil, id))),
        }

    @app.get("/api/animes/<int:id>/affiche")
    def affiche(id):
        image = db.get_or_404(Anime, id).affiche or ""
        if not image.startswith(LOCAL):
            abort(404)
        return send_from_directory(app.config["ANIMES_DIR"], image[len(LOCAL):], max_age=3600)

    @app.put("/api/animes/<int:id>/liste")
    def changer_liste(id):
        db.get_or_404(Anime, id)
        cle = (g.profil.idProfil, id)
        ligne = db.session.get(Favori, cle)
        voulu = corps().get("dansListe") is True
        if voulu and not ligne:
            db.session.add(Favori(idProfil=cle[0], idAnime=id))
        elif ligne and not voulu:
            db.session.delete(ligne)
        db.session.commit()
        return {"dansListe": voulu}

    @app.put("/api/animes/<int:id>/note")
    def noter_anime(id):
        """De 1 à 5 ; 0 efface la note."""
        db.get_or_404(Anime, id)
        valeur = entier(corps(), "note")
        if valeur is None or not 0 <= valeur <= 5:
            abort(400)
        ligne = db.session.get(Note, (g.profil.idProfil, id))
        if ligne and not valeur:
            db.session.delete(ligne)
        elif ligne:
            ligne.valeur = valeur
        elif valeur:
            db.session.add(Note(idProfil=g.profil.idProfil, idAnime=id, valeur=valeur))
        db.session.commit()
        return {"note": valeur}

    # --- Lecture -------------------------------------------------------------

    def fichier_a_servir(chemin):
        """La version convertie si elle existe, sinon l'original s'il est lisible, sinon None."""
        converti = convertisseur.resultat(chemin)
        if converti:
            return converti
        return chemin if conversion.lisible(chemin) else None

    @app.get("/api/episodes/<int:id>")
    def episode(id):
        actuel = db.get_or_404(Episode, id)
        fiche = actuel.anime
        genre, adresse = lecteur(actuel.lienEpisode)
        local = genre == "local"
        avec_sous_titres = converti = False
        opening = None
        if local:
            chemin = chemin_local(actuel)
            if not chemin:
                genre = "introuvable"
            else:
                opening = conversion.opening(chemin)
                fichier = fichier_a_servir(chemin)
                if fichier:
                    genre, adresse = "video", url_for("video", id=id)
                    converti = fichier != chemin
                    avec_sous_titres = bool(fichier_sous_titres(chemin)
                                            or convertisseur.sous_titres(chemin))
                    if converti:
                        os.utime(fichier)  # les plus anciennes conversions sont effacées en premier
                else:
                    genre = "conversion"
        if fiche.openingDebut is not None and fiche.openingFin:
            opening = (fiche.openingDebut, fiche.openingFin)
        episodes = fiche.episodes
        rang = episodes.index(actuel)
        suivi = suivis()
        ligne = suivi.get(id)
        suivant = episodes[rang + 1] if rang + 1 < len(episodes) else None
        ffmpeg = conversion.disponible()
        return json_episode(actuel, suivi) | {
            "genre": genre, "adresse": adresse if genre in ("video", "iframe", "externe") else None,
            "convertible": local and ffmpeg, "converti": converti, "ffmpeg": ffmpeg,
            "sousTitres": url_for("sous_titres", id=id) if avec_sous_titres else None,
            "position": ligne.position if ligne and not ligne.vu else 0,
            "opening": opening, "reglageOpening": [fiche.openingDebut, fiche.openingFin],
            "anime": {"id": fiche.idAnime, "titre": fiche.nomA, "saisons": fiche.saisons},
            "episodes": [json_episode(e, suivi) for e in episodes if e.saison == actuel.saison],
            "precedent": episodes[rang - 1].idEpisode if rang else None,
            "suivant": suivant.idEpisode if suivant else None,
            "preparerSuivant": bool(ffmpeg and suivant and suivant.lienEpisode.startswith(LOCAL)),
        }

    @app.get("/api/episodes/<int:id>/video")
    def video(id):
        chemin = chemin_local(db.get_or_404(Episode, id))
        if not chemin:
            abort(404)
        fichier = convertisseur.resultat(chemin) or chemin
        # conditional=True (par défaut) gère les requêtes Range : avance rapide sans tout charger
        types = {".mkv": "video/x-matroska", ".m4v": "video/mp4", ".mov": "video/mp4"}
        return send_from_directory(fichier.parent, fichier.name,
                                   mimetype=types.get(fichier.suffix.lower()))

    @app.get("/api/episodes/<int:id>/sous-titres")
    def sous_titres(id):
        chemin = chemin_local(db.get_or_404(Episode, id))
        fichier = (fichier_sous_titres(chemin) or convertisseur.sous_titres(chemin)) if chemin else None
        if not fichier:
            abort(404)
        return Response(en_vtt(fichier), mimetype="text/vtt")

    @app.route("/api/episodes/<int:id>/conversion", methods=["GET", "POST"])
    def convertir(id):
        """GET : avancement. POST : lance la conversion si elle est nécessaire."""
        chemin = chemin_local(db.get_or_404(Episode, id))
        if not chemin or not conversion.disponible():
            abort(404)
        if request.method == "GET":
            return convertisseur.etat(chemin)
        donnees = corps()
        force = donnees.get("forcer") is True  # le navigateur a refusé l'original
        if not force and fichier_a_servir(chemin):
            return {"etat": "pret", "pourcent": 100}
        return convertisseur.demander(chemin, avance=donnees.get("avance") is True,
                                      tout_reencoder=force)

    def suivre(id):
        ligne = db.session.get(Suivi, (g.profil.idProfil, id))
        if not ligne:
            ligne = Suivi(idProfil=g.profil.idProfil, idEpisode=id, position=0, duree=0, vu=False)
            db.session.add(ligne)
        return ligne

    @app.post("/api/episodes/<int:id>/progression")
    def progression(id):
        db.get_or_404(Episode, id)
        donnees = corps()
        try:
            position, duree = float(donnees["position"]), float(donnees["duree"])
            regarde = float(donnees.get("regarde", 0))
        except (TypeError, KeyError, ValueError):
            abort(400)
        if not 0 <= position <= duree < 1e6 or not 0 <= regarde <= 3600:  # refuse aussi NaN
            abort(400)
        ligne = suivre(id)
        ligne.position, ligne.duree = position, duree
        ligne.vu = duree > 0 and position / duree >= SEUIL_VU
        if regarde:
            jour = db.session.get(Visionnage, (g.profil.idProfil, id, date.today()))
            if not jour:
                jour = Visionnage(idProfil=g.profil.idProfil, idEpisode=id, jour=date.today(), secondes=0)
                db.session.add(jour)
            jour.secondes += regarde
        db.session.commit()
        return {"vu": ligne.vu}

    @app.put("/api/episodes/<int:id>/vu")
    def marquer_vu(id):
        db.get_or_404(Episode, id)
        ligne = suivre(id)
        vu = corps().get("vu") is True
        if vu:
            ligne.vu, ligne.position = True, 0
        elif ligne in db.session.new:
            db.session.expunge(ligne)
        else:
            db.session.delete(ligne)
        db.session.commit()
        return {"vu": vu}

    @app.put("/api/animes/<int:id>/opening")
    def regler_opening(id):
        fiche = db.get_or_404(Anime, id)
        try:
            debut = lire_temps(texte(corps(), "debut"))
            fin = lire_temps(texte(corps(), "fin"))
            if (debut is None) != (fin is None) or (fin is not None and fin <= debut):
                raise ValueError
        except ValueError:
            raise Refus("Indiquez un début et une fin, par exemple 1:20 et 2:50.") from None
        fiche.openingDebut, fiche.openingFin = debut, fin
        db.session.commit()
        return {"opening": [debut, fin] if fin else None}

    # --- Statistiques ---------------------------------------------------------

    @app.get("/api/stats")
    def stats():
        moi = g.profil.idProfil
        aujourdhui = date.today()
        total, = db.session.query(db.func.sum(Visionnage.secondes)).filter_by(idProfil=moi).one()
        par_jour = dict(db.session.query(Visionnage.jour, db.func.sum(Visionnage.secondes))
                        .filter(Visionnage.idProfil == moi,
                                Visionnage.jour > aujourdhui - timedelta(days=JOURS_GRAPHIQUE))
                        .group_by(Visionnage.jour))
        jours = [aujourdhui - timedelta(days=n) for n in reversed(range(JOURS_GRAPHIQUE))]

        historique = (Suivi.query.filter_by(idProfil=moi)
                      .options(db.joinedload(Suivi.episode).joinedload(Episode.anime))
                      .order_by(Suivi.maj.desc()).all())
        vus = {s.idEpisode for s in historique if s.vu}
        termines = 0
        genres = Counter()
        for fiche in Anime.query.options(db.selectinload(Anime.episodes)):
            faits = sum(e.idEpisode in vus for e in fiche.episodes)
            termines += bool(faits) and faits == len(fiche.episodes)
            for nom in fiche.etiquettes:
                genres[nom] += faits
        notes = (Note.query.filter_by(idProfil=moi).join(Anime, Anime.idAnime == Note.idAnime)
                 .add_entity(Anime).order_by(Note.valeur.desc(), Anime.nomA).all())
        return {
            "secondes": round(total or 0), "vus": len(vus), "termines": termines,
            "jours": [{"date": j.isoformat(), "minutes": round(par_jour.get(j, 0) / 60)} for j in jours],
            "genres": [{"nom": n, "episodes": c} for n, c in genres.most_common(5) if c],
            "notes": [{"id": a.idAnime, "titre": a.nomA, "note": n.valeur} for n, a in notes],
            "historique": [{"id": s.idEpisode, "titre": s.episode.anime.nomA, "libelle": s.episode.libelle,
                            "vu": s.vu, "pourcent": s.pourcent, "date": s.maj.date().isoformat()}
                           for s in historique[:50]],
        }

    # --- Gestion -------------------------------------------------------------

    @app.get("/api/gestion")
    def gestion():
        return {"dossier": app.config["ANIMES_DIR"], "surveille": app.config["SURVEILLANCE"],
                "retires": FichierRetire.query.count(),
                "categories": [{"id": c.idCategorie, "nom": c.nomC}
                               for c in CategorieAnime.query.order_by(CategorieAnime.nomC)]}

    @app.post("/api/scanner")
    def lancer_scan():
        dossier = app.config["ANIMES_DIR"]
        if not os.path.isdir(dossier):
            raise Refus(f"Le dossier {dossier} n'existe pas. Créez-le ou changez ANIMES_DIR dans .env.")
        bilan = scanner(dossier, reprendre_retires=corps().get("retires") is True)
        app.extensions["remplissage"].lancer()
        return bilan

    def remplir_fiche(fiche):
        """Remplit la fiche depuis la demande."""
        donnees = corps()
        nom, image, annee = texte(donnees, "titre"), texte(donnees, "affiche", 501), texte(donnees, "annee")
        if not nom:
            raise Refus("Le titre est obligatoire.")
        if image and (not lien_http(image) or len(image) > 500):
            raise Refus("L'affiche doit être une adresse commençant par http:// ou https://, "
                        "de 500 caractères au maximum.")
        if annee and not re.fullmatch(r"(19|20)\d\d", annee):
            raise Refus("L'année doit comporter quatre chiffres, par exemple 2016.")
        categorie = db.session.get(CategorieAnime, entier(donnees, "idCategorie") or 0)
        fiche.nomA = nom
        fiche.resumeAnime = texte(donnees, "resume", 3000)
        fiche.idCategorie = (categorie or categorie_par_defaut()).idCategorie
        fiche.annee = int(annee) if annee else None
        noms = [n.strip() for n in texte(donnees, "genres").split(",")]
        fiche.genres = ", ".join(dict.fromkeys(n for n in noms if n)) or None
        if image or not (fiche.affiche or "").startswith(LOCAL):
            fiche.affiche = image or None

    @app.post("/api/animes")
    def ajouter():
        fiche = Anime()
        remplir_fiche(fiche)
        db.session.add(fiche)
        db.session.commit()
        app.extensions["remplissage"].lancer()
        return {"id": fiche.idAnime}

    @app.put("/api/animes/<int:id>")
    def modifier(id):
        remplir_fiche(db.get_or_404(Anime, id))
        db.session.commit()
        return {"id": id}

    @app.delete("/api/animes/<int:id>")
    def supprimer(id):
        fiche = db.get_or_404(Anime, id)
        retirer(fiche.episodes)
        db.session.delete(fiche)
        db.session.commit()
        return {}

    @app.route("/api/animes/<int:id>/anilist", methods=["GET", "POST"])
    def fiche_anilist(id):
        """GET : propositions pour ?q=. POST {q, choix} : applique la fiche choisie."""
        fiche = db.get_or_404(Anime, id)
        recherche = texte(corps() if request.method == "POST" else request.args, "q", 200) or fiche.nomA
        try:
            resultats = anilist.chercher(app.config["ANILIST_URL"], recherche)
        except anilist.ErreurAniList as exc:
            raise Refus(str(exc), 502) from exc
        if request.method == "GET":
            return {"titre": fiche.nomA, "resultats": [
                {c: r[c] for c in ("id", "titre", "annee", "genres", "affiche")} for r in resultats]}
        choisie = next((r for r in resultats if r["id"] == entier(corps(), "choix")), None)
        if not choisie:
            abort(404)
        anilist.appliquer(fiche, choisie, remplacer=True)
        db.session.commit()
        return {}

    @app.post("/api/animes/<int:id>/episodes")
    def ajouter_episode(id):
        fiche = db.get_or_404(Anime, id)
        donnees = corps()
        lien = texte(donnees, "lien", 256)
        numero, saison = entier(donnees, "numero"), entier(donnees, "saison", 1)
        if not lien_http(lien) or len(lien) > 255:
            raise Refus("Le lien doit commencer par http:// ou https:// et faire moins de 255 caractères.")
        if numero is None or saison is None or not 0 <= numero < 100000 or not 0 <= saison < 100:
            raise Refus("Indiquez une saison et un numéro d'épisode valides.")
        if any((e.saison, e.numeroEpisode) == (saison, numero) for e in fiche.episodes):
            raise Refus(f"L'épisode {numero} existe déjà dans cette saison.")
        fiche.episodes.append(Episode(saison=saison, numeroEpisode=numero, lienEpisode=lien,
                                      nomE=texte(donnees, "nom") or f"Épisode {numero}"))
        db.session.commit()
        return {}

    @app.delete("/api/episodes/<int:id>")
    def supprimer_episode(id):
        actuel = db.get_or_404(Episode, id)
        retirer([actuel])
        db.session.delete(actuel)
        db.session.commit()
        return {}
