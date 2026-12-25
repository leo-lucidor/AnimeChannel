# Anime Channel

Site personnel pour regarder ses animes : import des vidéos du disque, reprise de lecture,
épisode suivant automatique, sous-titres, liste personnelle.

## Démarrer

Python 3.10 ou plus récent.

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
      S01E01.mp4
```

Puis **Ajouter > Importer**. On peut relancer l'import à tout moment, seuls les nouveaux fichiers sont ajoutés.

## Une vidéo ne se lit pas

Les navigateurs lisent surtout le MP4 (H.264 et AAC). Pour convertir un MKV avec [ffmpeg](https://ffmpeg.org) :

```bash
ffmpeg -i entree.mkv -map 0:v:0 -map 0:a:0 -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart sortie.mp4
ffmpeg -i entree.mkv -map 0:s:0 sortie.srt    # sous-titres intégrés (texte)
```

Si la vidéo est déjà en H.264, remplacer `-c:v libx264 -pix_fmt yuv420p` par `-c:v copy` : c'est presque instantané.

## Ajouter un compte

```bash
flask --app api.index creer-compte
```

## Base de données

SQLite par défaut, dans `instance/`. Pour réutiliser une base MySQL, dont celle de l'ancienne version du site,
renseigner `DATABASE_URL` dans `.env`. Les tables manquantes et la colonne `affiche` sont ajoutées au démarrage,
et les anciens mots de passe en clair sont hachés à la première connexion.

## Tests

```bash
pip install pytest && pytest
```
