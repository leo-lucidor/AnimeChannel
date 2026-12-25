import os
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from flask import (Response, abort, flash, g, redirect, render_template, request, send_from_directory,
                   session, url_for)
from flask_wtf.csrf import CSRFError
from werkzeug.utils import safe_join

from . import anilist, conversion
from .bibliotheque import LOCAL, en_vtt, fichier_sous_titres, lecteur, lien_http, retirer, scanner
from .comptes import creer_utilisateur, verifier_mot_de_passe
from .modeles import (Anime, CategorieAnime, Episode, Favori, FichierRetire, Note, Profil, Suivi,
                      Utilisateur, Visionnage, categorie_par_defaut, creer_profil, db)

SEUIL_VU = 0.92  # au-delà, il ne reste que le générique
ROUTES_PUBLIQUES = {"connexion", "installation", "service_worker", "hors_ligne"}
SANS_PROFIL = {"profils", "ajouter_profil", "choisir_profil", "modifier_profil", "supprimer_profil",
               "deconnexion"}
JOURS_GRAPHIQUE = 30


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


def lire_temps(texte):
    """« 1:35 » ou « 95 » -> 95 ; None si vide ; ValueError si illisible."""
    texte = (texte or "").strip()
    if not texte:
        return None
    trouve = re.fullmatch(r"(?:(\d{1,3}):)?(\d{1,4})", texte)
    if not trouve or (trouve[1] and int(trouve[2]) > 59):
        raise ValueError(texte)
    return int(trouve[1] or 0) * 60 + int(trouve[2])


def ecrire_temps(secondes):
    return "" if secondes is None else f"{secondes // 60}:{secondes % 60:02d}"


def ecrire_duree(secondes):
    minutes = round((secondes or 0) / 60)
    return f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"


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
        if request.endpoint == "static":
            return None
        if session.get("uid"):
            g.utilisateur = db.session.get(Utilisateur, session["uid"])
        if not g.utilisateur:
            if request.endpoint in ROUTES_PUBLIQUES:
                return None
            if request.method != "GET":
                abort(401)
            return redirect(url_for("connexion"))
        profils = g.utilisateur.profils
        g.profil = next((p for p in profils if p.idProfil == session.get("pid")), None)
        if not g.profil and len(profils) <= 1:
            g.profil = profils[0] if profils else creer_profil(g.utilisateur, g.utilisateur.nom)
            db.session.commit()
            session["pid"] = g.profil.idProfil
        if g.profil or request.endpoint in ROUTES_PUBLIQUES | SANS_PROFIL:
            return None
        return redirect(url_for("profils")) if request.method == "GET" else abort(409)

    @app.context_processor
    def outils():
        def url_affiche(anime):
            if (anime.affiche or "").startswith(LOCAL):
                return url_for("affiche", id=anime.idAnime)
            return anime.affiche if lien_http(anime.affiche) else None
        return {"url_affiche": url_affiche, "utilisateur": g.get("utilisateur"),
                "profil": g.get("profil"), "temps": ecrire_temps, "duree": ecrire_duree}

    @app.errorhandler(404)
    def introuvable(_):
        return render_template("erreur.html", message="Cette page n'existe pas."), 404

    @app.errorhandler(CSRFError)
    def formulaire_expire(_):
        return render_template("erreur.html", message="Ce formulaire a expiré. "
                               "Revenez en arrière, rechargez la page et recommencez."), 400

    # --- Application installable ---------------------------------------------

    @app.get("/sw.js")
    def service_worker():
        reponse = send_from_directory(app.static_folder, "js/sw.js", mimetype="text/javascript")
        reponse.headers["Cache-Control"] = "no-cache"
        return reponse

    @app.get("/hors-ligne")
    def hors_ligne():
        return send_from_directory(app.static_folder, "hors-ligne.html")

    # --- Comptes -------------------------------------------------------------

    @app.route("/connexion", methods=["GET", "POST"])
    def connexion():
        if g.utilisateur:
            return redirect(url_for("home"))
        if not Utilisateur.query.first():
            return redirect(url_for("installation"))
        erreur = None
        if request.method == "POST":
            email = request.form.get("email", "").strip()
            trouve = Utilisateur.query.filter(
                db.func.lower(Utilisateur.email) == email.lower()).first()
            if trouve and verifier_mot_de_passe(trouve, request.form.get("mot_de_passe", "")):
                ouvrir_session(trouve)
                return redirect(url_for("home"))
            erreur = "E-mail ou mot de passe incorrect."
        return render_template("connexion.html", installation=False, erreur=erreur)

    @app.route("/installation", methods=["GET", "POST"])
    def installation():
        """Création du tout premier compte ; fermée ensuite."""
        if Utilisateur.query.first():
            return redirect(url_for("connexion"))
        erreur = None
        if request.method == "POST":
            nom = request.form.get("nom", "").strip()
            email = request.form.get("email", "").strip()
            mot_de_passe = request.form.get("mot_de_passe", "")
            if not nom or "@" not in email:
                erreur = "Indiquez un pseudo et un e-mail valide."
            elif len(mot_de_passe) < 8:
                erreur = "Le mot de passe doit faire au moins 8 caractères."
            else:
                ouvrir_session(creer_utilisateur(nom[:255], email[:255], mot_de_passe))
                return redirect(url_for("home"))
        return render_template("connexion.html", installation=True, erreur=erreur)

    def ouvrir_session(utilisateur):
        session.clear()
        session.permanent = True
        session["uid"] = utilisateur.idUtilisateur

    @app.post("/deconnexion")
    def deconnexion():
        session.clear()
        return redirect(url_for("connexion"))

    # --- Profils -------------------------------------------------------------

    def mon_profil(id):
        profil = db.session.get(Profil, id)
        if not profil or profil.idUtilisateur != g.utilisateur.idUtilisateur:
            abort(404)
        return profil

    @app.get("/profils")
    def profils():
        return render_template("profils.html", profils=g.utilisateur.profils,
                               gerer=request.args.get("gerer") == "1")

    @app.post("/profils")
    def ajouter_profil():
        nom = request.form.get("nom", "").strip()
        if not nom:
            flash("Donnez un nom au profil.")
        elif len(g.utilisateur.profils) >= 12:
            flash("Un compte peut avoir 12 profils au maximum.")
        else:
            creer_profil(g.utilisateur, nom)
            db.session.commit()
        return redirect(url_for("profils"))

    @app.post("/profils/<int:id>/choisir")
    def choisir_profil(id):
        session["pid"] = mon_profil(id).idProfil
        return redirect(url_for("home"))

    @app.post("/profils/<int:id>/modifier")
    def modifier_profil(id):
        profil = mon_profil(id)
        profil.nom = request.form.get("nom", "").strip()[:40] or profil.nom
        db.session.commit()
        return redirect(url_for("profils", gerer=1))

    @app.post("/profils/<int:id>/supprimer")
    def supprimer_profil(id):
        profil = mon_profil(id)
        if len(g.utilisateur.profils) == 1:
            flash("Il faut garder au moins un profil.")
        else:
            db.session.delete(profil)
            db.session.commit()
        return redirect(url_for("profils", gerer=1))

    # --- Catalogue -----------------------------------------------------------

    @app.get("/")
    def home():
        recherche = request.args.get("q", "").strip()
        genre = request.args.get("genre", "").strip()
        seulement_liste = request.args.get("liste") == "1"
        suivi = suivis()
        ma_liste = {f.idAnime for f in Favori.query.filter_by(idProfil=g.profil.idProfil)}

        tous = Anime.query.options(db.selectinload(Anime.episodes),
                                   db.joinedload(Anime.categorie)).all()
        tous.sort(key=lambda a: a.nomA.lower())
        animes = [a for a in tous
                  if recherche.lower() in a.nomA.lower()
                  and (not genre or genre in a.etiquettes)
                  and (not seulement_liste or a.idAnime in ma_liste)]

        reprendre = []
        if not (recherche or genre or seulement_liste):
            for anime in tous:
                dates = [suivi[e.idEpisode].maj for e in anime.episodes if e.idEpisode in suivi]
                episode = episode_a_lancer(anime, suivi) if dates else None
                if episode:
                    reprendre.append((max(dates), episode))
            reprendre.sort(key=lambda r: r[0], reverse=True)

        return render_template(
            "home.html", animes=animes, total=len(tous), suivi=suivi,
            reprendre=[e for _, e in reprendre[:7]], recherche=recherche,
            genres=sorted({n for a in tous for n in a.etiquettes}), genre=genre,
            seulement_liste=seulement_liste, dossier=app.config["ANIMES_DIR"])

    @app.get("/anime/<int:id>")
    def anime(id):
        fiche = db.get_or_404(Anime, id)
        suivi = suivis()
        a_lancer = episode_a_lancer(fiche, suivi)
        saison = request.args.get("saison", type=int)
        if saison not in fiche.saisons:
            saison = a_lancer.saison if a_lancer else (fiche.saisons or [1])[0]
        note = db.session.get(Note, (g.profil.idProfil, id))
        return render_template(
            "anime.html", anime=fiche, suivi=suivi, a_lancer=a_lancer, saison=saison,
            episodes=[e for e in fiche.episodes if e.saison == saison],
            commence=any(e.idEpisode in suivi for e in fiche.episodes),
            note=note.valeur if note else 0,
            dans_liste=bool(db.session.get(Favori, (g.profil.idProfil, id))))

    @app.get("/affiche/<int:id>")
    def affiche(id):
        image = db.get_or_404(Anime, id).affiche or ""
        if not image.startswith(LOCAL):
            abort(404)
        return send_from_directory(app.config["ANIMES_DIR"], image[len(LOCAL):], max_age=3600)

    @app.post("/anime/<int:id>/liste")
    def basculer_liste(id):
        db.get_or_404(Anime, id)
        cle = (g.profil.idProfil, id)
        ligne = db.session.get(Favori, cle)
        if ligne:
            db.session.delete(ligne)
        else:
            db.session.add(Favori(idProfil=cle[0], idAnime=id))
        db.session.commit()
        return redirect(url_for("anime", id=id))

    @app.post("/anime/<int:id>/note")
    def noter_anime(id):
        db.get_or_404(Anime, id)
        valeur = request.form.get("valeur", type=int)
        if valeur is None or not 1 <= valeur <= 5:
            abort(400)
        ligne = db.session.get(Note, (g.profil.idProfil, id))
        if ligne and ligne.valeur == valeur:  # recliquer sur sa note l'efface
            db.session.delete(ligne)
        elif ligne:
            ligne.valeur = valeur
        else:
            db.session.add(Note(idProfil=g.profil.idProfil, idAnime=id, valeur=valeur))
        db.session.commit()
        return redirect(url_for("anime", id=id))

    # --- Lecture -------------------------------------------------------------

    def fichier_a_servir(chemin):
        """La version convertie si elle existe, sinon l'original s'il est lisible, sinon None."""
        converti = convertisseur.resultat(chemin)
        if converti:
            return converti
        return chemin if conversion.lisible(chemin) else None

    @app.get("/regarder/<int:id>")
    def regarder(id):
        episode = db.get_or_404(Episode, id)
        fiche = episode.anime
        genre, adresse = lecteur(episode.lienEpisode)
        local = genre == "local"
        avec_sous_titres = converti = False
        chapitre = None
        if local:
            chemin = chemin_local(episode)
            if not chemin:
                genre = "introuvable"
            else:
                chapitre = conversion.opening(chemin)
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
        else:
            opening = chapitre
        episodes = fiche.episodes
        rang = episodes.index(episode)
        suivi = suivis()
        return render_template(
            "regarder.html", episode=episode, anime=fiche, genre=genre, adresse=adresse,
            local=local, converti=converti, ffmpeg=conversion.disponible(), opening=opening,
            sous_titres=url_for("sous_titres", id=id) if avec_sous_titres else None,
            suivi=suivi, progression=suivi.get(id),
            precedent=episodes[rang - 1] if rang else None,
            suivant=episodes[rang + 1] if rang + 1 < len(episodes) else None)

    @app.get("/video/<int:id>")
    def video(id):
        chemin = chemin_local(db.get_or_404(Episode, id))
        if not chemin:
            abort(404)
        fichier = convertisseur.resultat(chemin) or chemin
        # conditional=True (par défaut) gère les requêtes Range : avance rapide sans tout charger
        types = {".mkv": "video/x-matroska", ".m4v": "video/mp4", ".mov": "video/mp4"}
        return send_from_directory(fichier.parent, fichier.name,
                                   mimetype=types.get(fichier.suffix.lower()))

    @app.get("/sous-titres/<int:id>")
    def sous_titres(id):
        chemin = chemin_local(db.get_or_404(Episode, id))
        fichier = (fichier_sous_titres(chemin) or convertisseur.sous_titres(chemin)) if chemin else None
        if not fichier:
            abort(404)
        return Response(en_vtt(fichier), mimetype="text/vtt")

    @app.route("/conversion/<int:id>", methods=["GET", "POST"])
    def convertir(id):
        """GET : avancement. POST : lance la conversion si elle est nécessaire."""
        chemin = chemin_local(db.get_or_404(Episode, id))
        if not chemin or not conversion.disponible():
            abort(404)
        if request.method == "GET":
            return convertisseur.etat(chemin)
        force = request.args.get("forcer") == "1"  # le navigateur a refusé l'original
        if not force and fichier_a_servir(chemin):
            return {"etat": "pret", "pourcent": 100}
        return convertisseur.demander(chemin, avance=request.args.get("avance") == "1",
                                      tout_reencoder=force)

    def suivre(id):
        ligne = db.session.get(Suivi, (g.profil.idProfil, id))
        if not ligne:
            ligne = Suivi(idProfil=g.profil.idProfil, idEpisode=id, position=0, duree=0, vu=False)
            db.session.add(ligne)
        return ligne

    @app.post("/progression/<int:id>")
    def progression(id):
        db.get_or_404(Episode, id)
        donnees = request.get_json(silent=True)
        try:
            position, duree = float(donnees["position"]), float(donnees["duree"])
            regarde = float(donnees.get("regarde", 0))
        except (AttributeError, TypeError, KeyError, ValueError):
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

    @app.post("/episode/<int:id>/vu")
    def basculer_vu(id):
        db.get_or_404(Episode, id)
        ligne = suivre(id)
        if ligne.vu:
            db.session.delete(ligne)
        else:
            ligne.vu, ligne.position = True, 0
        db.session.commit()
        return redirect(url_for("regarder", id=id))

    @app.post("/anime/<int:id>/opening")
    def regler_opening(id):
        fiche = db.get_or_404(Anime, id)
        episode = db.get_or_404(Episode, request.form.get("episode", 0, type=int))
        try:
            debut = lire_temps(request.form.get("debut"))
            fin = lire_temps(request.form.get("fin"))
            if (debut is None) != (fin is None) or (fin is not None and fin <= debut):
                raise ValueError
        except ValueError:
            flash("Opening non enregistré : indiquez un début et une fin, par exemple 1:20 et 2:50.")
        else:
            fiche.openingDebut, fiche.openingFin = debut, fin
            db.session.commit()
            flash("Opening enregistré pour tous les épisodes." if fin else "Réglage de l'opening effacé.")
        return redirect(url_for("regarder", id=episode.idEpisode))

    # --- Statistiques ---------------------------------------------------------

    @app.get("/stats")
    def stats():
        moi = g.profil.idProfil
        aujourdhui = date.today()
        total, = db.session.query(db.func.sum(Visionnage.secondes)).filter_by(idProfil=moi).one()
        par_jour = dict(db.session.query(Visionnage.jour, db.func.sum(Visionnage.secondes))
                        .filter(Visionnage.idProfil == moi,
                                Visionnage.jour > aujourdhui - timedelta(days=JOURS_GRAPHIQUE))
                        .group_by(Visionnage.jour))
        jours = [aujourdhui - timedelta(days=n) for n in reversed(range(JOURS_GRAPHIQUE))]
        jours = [{"date": j, "minutes": round(par_jour.get(j, 0) / 60)} for j in jours]
        plus_haut = max(j["minutes"] for j in jours)
        echelle = next((e for e in (10, 30, 60, 120, 180, 240, 360, 480, 720, 1440) if e >= plus_haut),
                       plus_haut)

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
        return render_template("stats.html", total=total or 0, vus=len(vus), termines=termines,
                               jours=jours, echelle=echelle, historique=historique[:50],
                               genres=[(n, c) for n, c in genres.most_common(5) if c], notes=notes)

    # --- Gestion -------------------------------------------------------------

    @app.post("/scanner")
    def lancer_scan():
        dossier = app.config["ANIMES_DIR"]
        if not os.path.isdir(dossier):
            flash(f"Le dossier {dossier} n'existe pas. Créez-le ou changez ANIMES_DIR dans .env.")
            return redirect(url_for("ajouter"))
        bilan = scanner(dossier, reprendre_retires=request.form.get("retires") == "1")
        app.extensions["remplissage"].lancer()
        if bilan["episodes"]:
            message = f"{bilan['episodes']} épisode(s) ajouté(s), dont {bilan['animes']} nouvel(s) anime(s)."
        else:
            message = "Aucune nouvelle vidéo trouvée."
        if bilan["ignores"]:
            message += f" {bilan['ignores']} fichier(s) ignoré(s) : nom trop long."
        flash(message)
        return redirect(url_for("home" if bilan["episodes"] else "ajouter"))

    def formulaire_anime(fiche):
        """Remplit la fiche depuis le formulaire ; renvoie une erreur ou None."""
        nom = request.form.get("nom", "").strip()
        image = request.form.get("affiche", "").strip()
        annee = request.form.get("annee", "").strip()
        if not nom:
            return "Le titre est obligatoire."
        if image and not lien_http(image):
            return "L'affiche doit être une adresse commençant par http:// ou https://."
        if annee and not re.fullmatch(r"(19|20)\d\d", annee):
            return "L'année doit comporter quatre chiffres, par exemple 2016."
        categorie = db.session.get(CategorieAnime, request.form.get("categorie", 0, type=int))
        fiche.nomA = nom[:255]
        fiche.resumeAnime = request.form.get("resume", "").strip()[:3000]
        fiche.idCategorie = (categorie or categorie_par_defaut()).idCategorie
        fiche.annee = int(annee) if annee else None
        noms = [n.strip() for n in request.form.get("genres", "").split(",")]
        fiche.genres = ", ".join(dict.fromkeys(n for n in noms if n))[:255] or None
        if image or not (fiche.affiche or "").startswith(LOCAL):
            fiche.affiche = image[:500] or None
        return None

    def page_formulaire(fiche, erreur=None):
        return render_template(
            "formulaire.html", anime=fiche, erreur=erreur, dossier=app.config["ANIMES_DIR"],
            surveille=app.config["SURVEILLANCE"], retires=FichierRetire.query.count(),
            categories=CategorieAnime.query.order_by(CategorieAnime.nomC).all())

    @app.route("/ajouter", methods=["GET", "POST"])
    def ajouter():
        if request.method == "GET":
            return page_formulaire(None)
        fiche = Anime()
        erreur = formulaire_anime(fiche)
        if erreur:
            return page_formulaire(None, erreur), 400
        db.session.add(fiche)
        db.session.commit()
        app.extensions["remplissage"].lancer()
        return redirect(url_for("anime", id=fiche.idAnime))

    @app.route("/anime/<int:id>/modifier", methods=["GET", "POST"])
    def modifier(id):
        fiche = db.get_or_404(Anime, id)
        if request.method == "GET":
            return page_formulaire(fiche)
        erreur = formulaire_anime(fiche)
        if erreur:
            return page_formulaire(fiche, erreur), 400
        db.session.commit()
        return redirect(url_for("anime", id=id))

    @app.route("/anime/<int:id>/infos", methods=["GET", "POST"])
    def infos(id):
        """Choix manuel de la fiche AniList."""
        fiche = db.get_or_404(Anime, id)
        recherche = request.values.get("q", "").strip()[:200] or fiche.nomA
        erreur, resultats = None, []
        try:
            resultats = anilist.chercher(app.config["ANILIST_URL"], recherche)
        except anilist.ErreurAniList as exc:
            erreur = str(exc)
        if request.method == "POST" and not erreur:
            choix = request.form.get("choix", type=int)
            choisie = next((r for r in resultats if r["id"] == choix), None)
            if choisie:
                anilist.appliquer(fiche, choisie, remplacer=True)
                db.session.commit()
                return redirect(url_for("anime", id=id))
        return render_template("infos.html", anime=fiche, terme=recherche,
                               resultats=resultats, erreur=erreur)

    @app.post("/anime/<int:id>/supprimer")
    def supprimer(id):
        fiche = db.get_or_404(Anime, id)
        nom = fiche.nomA
        retirer(fiche.episodes)
        db.session.delete(fiche)
        db.session.commit()
        flash(f"« {nom} » a été retiré du site. Vos fichiers vidéo n'ont pas été touchés.")
        return redirect(url_for("home"))

    @app.post("/anime/<int:id>/episodes")
    def ajouter_episode(id):
        fiche = db.get_or_404(Anime, id)
        lien = request.form.get("lien", "").strip()
        numero = request.form.get("numero", type=int)
        saison = request.form.get("saison", 1, type=int)
        if not lien_http(lien) or len(lien) > 255:
            flash("Le lien doit commencer par http:// ou https:// et faire moins de 255 caractères.")
        elif numero is None or not 0 <= numero < 100000 or not 0 <= saison < 100:
            flash("Indiquez une saison et un numéro d'épisode valides.")
        elif any((e.saison, e.numeroEpisode) == (saison, numero) for e in fiche.episodes):
            flash(f"L'épisode {numero} existe déjà dans cette saison.")
        else:
            nom = request.form.get("nom", "").strip() or f"Épisode {numero}"
            fiche.episodes.append(Episode(saison=saison, numeroEpisode=numero, nomE=nom[:255],
                                          lienEpisode=lien))
            db.session.commit()
        return redirect(url_for("anime", id=id, saison=saison))

    @app.post("/episode/<int:id>/supprimer")
    def supprimer_episode(id):
        episode = db.get_or_404(Episode, id)
        retour = {"id": episode.idAnime, "saison": episode.saison}
        retirer([episode])
        db.session.delete(episode)
        db.session.commit()
        return redirect(url_for("anime", **retour))
