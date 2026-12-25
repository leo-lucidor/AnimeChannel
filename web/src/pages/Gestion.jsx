import { Link, useNavigate, useParams } from "react-router";

import { appeler, useDonnees } from "../api.js";
import { Chargement, Erreur, Titre } from "../composants.jsx";
import { useAction, useSite } from "../contexte.js";
import { pluriel } from "../format.js";

export function BoutonImport({ children, retires = 0, apres }) {
    const { annoncer } = useSite();
    const { enCours, erreur, lancer } = useAction();
    const importer = (e) => {
        e.preventDefault();
        const remettre = new FormData(e.currentTarget).has("retires");
        lancer(async () => {
            const bilan = await appeler("POST", "/scanner", { retires: remettre });
            let message = bilan.episodes
                ? `${pluriel(bilan.episodes, "épisode")} et ${pluriel(bilan.animes, "anime")} en plus.`
                : "Aucune nouvelle vidéo trouvée.";
            if (bilan.ignores) message += ` ${pluriel(bilan.ignores, "fichier")} au nom trop long, laissé de côté.`;
            annoncer(message);
            await apres(bilan);
        });
    };
    return (
        <form onSubmit={importer}>
            {retires > 0 && (
                <label className="case"><input type="checkbox" name="retires" /> Remettre aussi {pluriel(retires, "vidéo")} que vous aviez retirée{retires > 1 && "s"}</label>
            )}
            <button className="bouton" disabled={enCours}>{enCours ? "Import en cours" : children}</button>
            <Erreur>{erreur}</Erreur>
        </form>
    );
}

function Formulaire({ anime, categories }) {
    const { enCours, erreur, lancer } = useAction();
    const naviguer = useNavigate();
    const envoyer = (e) => {
        e.preventDefault();
        const donnees = Object.fromEntries(new FormData(e.currentTarget));
        lancer(async () => {
            const { id } = await appeler(anime ? "PUT" : "POST", anime ? `/animes/${anime.id}` : "/animes", donnees);
            naviguer(`/anime/${id}`);
        });
    };
    const parDefaut = anime?.idCategorie ?? categories.find((c) => c.nom === "Non classé")?.id;
    return (
        <form className="champs" onSubmit={envoyer}>
            <label>Titre <input name="titre" required maxLength="255" defaultValue={anime?.titre} /></label>
            <label>Catégorie
                <select name="idCategorie" defaultValue={parDefaut}>
                    {categories.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
                </select></label>
            <label>Genres, séparés par des virgules (facultatif) <input name="genres" maxLength="255" defaultValue={anime?.genres} /></label>
            <label>Année (facultatif) <input name="annee" inputMode="numeric" maxLength="4" defaultValue={anime?.annee ?? ""} /></label>
            <label>Résumé <textarea name="resume" rows="6" maxLength="3000" defaultValue={anime?.resume} /></label>
            <label>Adresse de l'affiche (facultatif) <input type="url" name="affiche" maxLength="500"
                placeholder={anime?.afficheLocale ? "Image du dossier utilisée" : "https://"}
                defaultValue={(!anime?.afficheLocale && anime?.affiche) || ""} /></label>
            <Erreur>{erreur}</Erreur>
            <button className="bouton" disabled={enCours}>{anime ? "Enregistrer" : "Créer la fiche"}</button>
        </form>
    );
}

export function Ajouter() {
    const { donnees, erreur, recharger } = useDonnees("/gestion");
    const naviguer = useNavigate();
    if (!donnees) return <Chargement erreur={erreur} recharger={recharger} />;
    return (
        <div className="etroit">
            <Titre>Ajouter</Titre>
            <section>
                <h1>Importer mes vidéos</h1>
                <p>
                    {donnees.surveille
                        ? <>Les vidéos copiées dans <code>{donnees.dossier}</code> apparaissent toutes seules, moins d'une minute après la fin de la copie.</>
                        : <>Le site ajoute les vidéos rangées dans <code>{donnees.dossier}</code>.</>}
                    {" "}Chaque dossier devient un anime, chaque sous-dossier « Saison » une saison :
                </p>
                <pre>{`Mon anime/
  affiche.jpg
  01 - Premier épisode.mp4
  01 - Premier épisode.srt
  02.mkv
Autre anime/
  Saison 1/
  Saison 2/
  Films/`}</pre>
                <BoutonImport retires={donnees.retires} apres={(bilan) => (bilan.episodes ? naviguer("/") : recharger())}>Importer maintenant</BoutonImport>
            </section>
            <section>
                <h2>Créer une fiche à la main</h2>
                <Formulaire categories={donnees.categories} />
            </section>
        </div>
    );
}

export function Modifier() {
    const { id } = useParams();
    const fiche = useDonnees(`/animes/${id}`);
    const gestion = useDonnees("/gestion");
    const { annoncer } = useSite();
    const { enCours, erreur, lancer } = useAction();
    const naviguer = useNavigate();
    const anime = fiche.donnees;
    if (!anime) return <Chargement {...fiche} />;
    if (!gestion.donnees) return <Chargement {...gestion} />;
    const supprimer = () => {
        if (!confirm(`Retirer « ${anime.titre} » et sa progression ?`)) return;
        lancer(async () => {
            await appeler("DELETE", `/animes/${id}`);
            annoncer(`« ${anime.titre} » a été retiré du site. Vos fichiers vidéo n'ont pas été touchés.`);
            naviguer("/");
        });
    };
    return (
        <div className="etroit">
            <Titre>{`Modifier ${anime.titre}`}</Titre>
            <section>
                <h1>Modifier la fiche</h1>
                <p><Link to={`/anime/${id}/infos`}>Remplir avec AniList</Link></p>
                <Formulaire anime={anime} categories={gestion.donnees.categories} />
            </section>
            <section>
                <h2>Retirer du site</h2>
                <p>La fiche et la progression de tous les profils sont effacées, vos fichiers vidéo sont conservés. L'import automatique ne les remettra pas ; pour les récupérer, passez par la page Ajouter.</p>
                <button className="bouton discret" disabled={enCours} onClick={supprimer}>Retirer cet anime</button>
                <Erreur>{erreur}</Erreur>
            </section>
        </div>
    );
}
