# Anime Channel

Site personnel pour regarder ses animes : import des vidéos du disque, reprise de lecture,
épisode suivant automatique, sous-titres, saisons, profils, notes et statistiques.

## Démarrer

Il faut Python 3.10 ou plus récent, et de préférence [ffmpeg](https://ffmpeg.org) pour lire les MKV :
`winget install ffmpeg` (Windows), `brew install ffmpeg` (Mac), `sudo apt install ffmpeg` (Linux).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
flask --app api.index run
```

Ouvrir <http://127.0.0.1:5000> et créer son compte. Pour regarder depuis un téléphone ou une TV
du même réseau, lancer avec `--host 0.0.0.0`, puis ouvrir `http://<IP du PC>:5000`.
Créer le compte avant : le premier visiteur est celui qui le crée.

## Ranger ses vidéos

Par défaut dans `animes/` (modifiable avec `ANIMES_DIR`, voir `.env.example`) :

```
animes/
  Mon anime/
    affiche.jpg                  # ou poster, cover, folder (.jpg .png .webp)
    01 - Premier épisode.mp4
    01 - Premier épisode.srt     # sous-titres .srt ou .vtt, même nom que la vidéo
    02.mp4
  Autre anime/
    Saison 1/
      S01E01.mkv
    Saison 2/
    Films/                       # ou OAV, Bonus... : rangés dans « Hors-série »
```

Les nouvelles vidéos apparaissent toutes seules, moins d'une minute après la fin de leur copie
(`IMPORT_AUTO=0` pour désactiver). Une vidéo retirée du site n'est pas réimportée ; la page
**Ajouter** permet de la remettre.

## Formats de vidéo

Avec ffmpeg installé, le site convertit les fichiers que les navigateurs ne lisent pas (MKV, HEVC, AC-3...)
et récupère leurs sous-titres texte, en français de préférence.

- Vidéo en H.264 : quelques secondes. HEVC ou 10 bits : plusieurs minutes, selon le processeur.
- L'épisode suivant est préparé pendant qu'on regarde.
- Les originaux ne sont pas modifiés. Les copies vont dans `instance/conversions`, 20 Go au maximum
  (`CACHE_DIR`, `CACHE_GO`).
- Limites : les sous-titres en images (PGS, VobSub) ne sont pas repris, et les sous-titres ASS perdent leur mise en forme.

## Fiches AniList

Affiche, résumé (en anglais), genres et année sont cherchés sur [AniList](https://anilist.co) à partir du nom du dossier.
Seuls les champs vides sont remplis, et seulement si le titre correspond bien. Sinon : **Modifier > Remplir avec AniList**.
Les titres des dossiers sont donc envoyés à AniList ; `ANILIST_AUTO=0` coupe la recherche automatique.

## Passer l'opening

Le bouton « Passer l'opening » (touche S) apparaît si la vidéo contient un chapitre « Opening », ou si on a donné ses
temps dans **Régler l'opening**, sous le lecteur. Le bouton « +85 s » marche toujours.

## Installer l'application sur son téléphone

- iPhone : ouvrir le site dans Safari, puis Partager > Sur l'écran d'accueil.
- Android : Chrome exige une adresse HTTPS. Le plus simple est [Tailscale](https://tailscale.com) sur le PC et le
  téléphone, puis `tailscale serve 5000` : le site devient accessible en HTTPS à vos seuls appareils.

## Profils et comptes

Un compte peut avoir 12 profils, chacun avec sa progression, sa liste, ses notes et ses statistiques. Les profils
n'ont pas de mot de passe. Pour un accès vraiment séparé, créer un autre compte :

```bash
flask --app api.index creer-compte
```

## Base de données

SQLite par défaut, dans `instance/`. Pour réutiliser une base MySQL, dont celle de l'ancienne version du site,
renseigner `DATABASE_URL` dans `.env`. Les tables et colonnes manquantes sont ajoutées au démarrage,
et les anciens mots de passe en clair sont hachés à la première connexion.

## Modifier le site

- `api/` : le serveur Flask (base de données, import, conversion, API JSON sous `/api`).
- `web/` : l'interface React. Sa version construite est dans `api/static/` et fait partie du dépôt :
  Node n'est donc utile que pour la modifier. Ne rien changer à la main dans `api/static/`.

```bash
cd web
npm install
npm run dev      # http://localhost:5173, avec Flask lancé à côté sur le port 5000
npm run build    # à relancer avant de committer
```

## Tests

```bash
pip install pytest && pytest
```
