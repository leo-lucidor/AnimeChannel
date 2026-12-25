import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import { appeler, useDonnees } from "../api.js";
import { Affiche, Barre, Chargement, Erreur, Titre } from "../composants.jsx";
import { useAction } from "../contexte.js";
import { nomSaison, pluriel } from "../format.js";

function Etoiles({ note, noter }) {
    return (
        <div className="note">
            <span>Ma note</span>
            <span className="etoiles">
                {[1, 2, 3, 4, 5].map((n) => (
                    <button key={n} className={n <= note ? "pleine" : ""} onClick={() => noter(n === note ? 0 : n)}
                        title={n === note ? "Effacer ma note" : `${n} sur 5`}
                        aria-label={`${n} sur 5${n === note ? " (note actuelle, cliquer pour effacer)" : ""}`}>★</button>
                ))}
            </span>
        </div>
    );
}

function AjouterEpisode({ id, saison, episodes, apres }) {
    const { enCours, erreur, lancer } = useAction();
    const ajouter = (e) => {
        e.preventDefault();
        const donnees = Object.fromEntries(new FormData(e.currentTarget));
        lancer(async () => {
            await appeler("POST", `/animes/${id}/episodes`, donnees);
            await apres(Number(donnees.saison));
        });
    };
    return (
        <>
            {/* La clé remet le formulaire à neuf, avec le numéro suivant, après chaque ajout. */}
            <form key={`${saison}-${episodes.length}`} className="champs ligne" onSubmit={ajouter}>
                <label>Saison <input type="number" name="saison" min="0" max="99" required defaultValue={saison} title="0 pour un hors-série" /></label>
                <label>Numéro <input type="number" name="numero" min="0" required defaultValue={(episodes.at(-1)?.numero ?? 0) + 1} /></label>
                <label>Titre (facultatif) <input name="nom" maxLength="255" /></label>
                <label>Lien <input type="url" name="lien" maxLength="255" required placeholder="https://" /></label>
                <button className="bouton" disabled={enCours}>Ajouter l'épisode</button>
            </form>
            <Erreur>{erreur}</Erreur>
            <p className="discret-texte">YouTube, Dailymotion, Vimeo et les fichiers vidéo directs se lisent ici. Les autres liens (Crunchyroll, ADN, Netflix...) s'ouvrent sur leur site.</p>
        </>
    );
}

export default function Fiche() {
    const { id } = useParams();
    const { donnees: anime, erreur, recharger } = useDonnees(`/animes/${id}`);
    const [params, setParams] = useSearchParams();
    const action = useAction();
    const [ajout, setAjout] = useState(null); // null : ouvert seulement si l'anime est vide
    if (!anime || String(anime.id) !== id) return <Chargement erreur={erreur} recharger={recharger} />;

    const { aLancer, saisons } = anime;
    const demandee = params.has("saison") ? Number(params.get("saison")) : null;
    const saison = saisons.includes(demandee) ? demandee : aLancer?.saison ?? saisons[0] ?? 1;
    const episodes = anime.episodes.filter((e) => e.saison === saison);
    const voirSaison = (s) => setParams({ saison: s }, { replace: true });
    const changer = (methode, chemin, corps) => action.lancer(async () => {
        await appeler(methode, chemin, corps);
        await recharger();
    });
    const retirer = (e) => {
        if (confirm("Retirer cet épisode du site ? Votre fichier vidéo sera conservé.")) changer("DELETE", `/episodes/${e.id}`);
    };
    const suite = aLancer && (saisons.length === 1 && saisons[0] === 1
        ? `l'épisode ${aLancer.numero}` : aLancer.libelle[0].toLowerCase() + aLancer.libelle.slice(1));

    return (
        <>
            <Titre>{anime.titre}</Titre>
            <div className="fiche">
                <Affiche titre={anime.titre} image={anime.affiche} />
                <div>
                    <h1>{anime.titre}</h1>
                    <p className="discret-texte">{[...anime.etiquettes, anime.annee, pluriel(anime.episodes.length, "épisode")].filter(Boolean).join(", ")}</p>
                    {anime.resume && <p className="resume">{anime.resume}</p>}
                    <div className="actions">
                        {aLancer && <Link className="bouton" to={`/regarder/${aLancer.id}`}>{anime.commence ? "Reprendre" : "Regarder"} {suite}</Link>}
                        <button className="bouton discret" disabled={action.enCours}
                            onClick={() => changer("PUT", `/animes/${id}/liste`, { dansListe: !anime.dansListe })}>
                            {anime.dansListe ? "Retirer de ma liste" : "Ajouter à ma liste"}
                        </button>
                        <Link className="bouton discret" to={`/anime/${id}/modifier`}>Modifier</Link>
                    </div>
                    <Etoiles note={anime.note} noter={(note) => changer("PUT", `/animes/${id}/note`, { note })} />
                    <Erreur>{action.erreur}</Erreur>
                </div>
            </div>

            <section>
                <div className="titre-section">
                    <h2>Épisodes</h2>
                    {saisons.length > 1 && (
                        <nav className="filtres" aria-label="Saisons">
                            {saisons.map((s) => <Link key={s} replace to={`?saison=${s}`} aria-current={s === saison ? "true" : undefined}>{nomSaison(s)}</Link>)}
                        </nav>
                    )}
                </div>
                {episodes.length ? (
                    <ol className="episodes">
                        {episodes.map((e) => (
                            <li key={e.id}>
                                <Link to={`/regarder/${e.id}`}>
                                    <span className="numero">{e.numero}</span>
                                    <span className="nom">{e.nom}{!e.vu && <Barre pourcent={e.pourcent} />}</span>
                                    {e.vu && <span className="vu">Vu</span>}
                                </Link>
                                <button className="lien" disabled={action.enCours} onClick={() => retirer(e)} aria-label={`Retirer l'épisode ${e.numero}`}>Retirer</button>
                            </li>
                        ))}
                    </ol>
                ) : <p>Aucun épisode pour l'instant.</p>}
                <details open={ajout ?? !anime.episodes.length} onToggle={(e) => setAjout(e.currentTarget.open)}>
                    <summary>Ajouter un épisode avec un lien</summary>
                    <AjouterEpisode id={id} saison={saison} episodes={episodes} apres={async (s) => { await recharger(); voirSaison(s); }} />
                </details>
            </section>
        </>
    );
}
