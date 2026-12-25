import { useEffect } from "react";
import { Link, useSearchParams } from "react-router";

import { useDonnees } from "../api.js";
import { Affiche, Barre, Chargement, Titre } from "../composants.jsx";
import { pluriel } from "../format.js";
import { BoutonImport } from "./Gestion.jsx";

const sansAccents = (texte) => texte.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export default function Accueil() {
    const { donnees, erreur, recharger } = useDonnees("/catalogue");
    const [params] = useSearchParams();
    const recherche = (params.get("q") || "").trim();
    const genre = params.get("genre");
    const liste = params.get("liste") === "1";

    // Les vidéos importées automatiquement apparaissent sans recharger la page.
    useEffect(() => {
        const minuteur = setInterval(() => { if (!document.hidden) recharger(); }, 20000);
        return () => clearInterval(minuteur);
    }, [recharger]);

    if (!donnees) return <Chargement erreur={erreur} recharger={recharger} />;
    const { animes, reprendre, dossier } = donnees;

    if (!animes.length) {
        return (
            <div className="vide">
                <Titre>Accueil</Titre>
                <h1>Votre vidéothèque est vide</h1>
                <p>Rangez vos vidéos dans <code>{dossier}</code>, un dossier par anime, puis lancez l'import.</p>
                <div className="actions centre">
                    <BoutonImport apres={recharger}>Importer mes vidéos</BoutonImport>
                    <Link className="bouton discret" to="/ajouter">Ajouter avec un lien</Link>
                </div>
            </div>
        );
    }

    const genres = [...new Set(animes.flatMap((a) => a.etiquettes))].sort((a, b) => a.localeCompare(b, "fr"));
    const visibles = animes.filter((a) => sansAccents(a.titre).includes(sansAccents(recherche))
        && (!genre || a.etiquettes.includes(genre)) && (!liste || a.dansListe));
    const filtre = recherche || genre || liste;
    const [premier, ...autres] = filtre ? [] : reprendre;

    return (
        <>
            <Titre>{liste ? "Ma liste" : "Accueil"}</Titre>
            {premier && (
                <section className="une">
                    <Link to={`/regarder/${premier.id}`} tabIndex="-1" aria-hidden="true"><Affiche titre={premier.anime.titre} image={premier.anime.affiche} /></Link>
                    <div>
                        <h1>{premier.anime.titre}</h1>
                        <p>{premier.libelle}{premier.titre && ` : ${premier.titre}`}</p>
                        <Barre pourcent={premier.pourcent} />
                        <div className="actions">
                            <Link className="bouton" to={`/regarder/${premier.id}`}>{premier.commence ? "Reprendre" : "Lancer l'épisode"}</Link>
                            <Link className="bouton discret" to={`/anime/${premier.anime.id}`}>Tous les épisodes</Link>
                        </div>
                    </div>
                </section>
            )}
            {autres.length > 0 && (
                <section>
                    <h2>Continuer à regarder</h2>
                    <ul className="grille">
                        {autres.map((e) => (
                            <li key={e.id}><Link className="carte" to={`/regarder/${e.id}`}>
                                <Affiche titre={e.anime.titre} image={e.anime.affiche} /><Barre pourcent={e.pourcent} />
                                <strong>{e.anime.titre}</strong><small>{e.libelle}</small>
                            </Link></li>
                        ))}
                    </ul>
                </section>
            )}
            <section>
                <div className="titre-section">
                    <h2>{recherche ? `Résultats pour « ${recherche} »` : liste ? "Ma liste" : "Tous mes animes"}</h2>
                    {genres.length > 1 && !recherche && !liste && (
                        <nav className="filtres" aria-label="Genres">
                            <Link to="/" aria-current={genre ? undefined : "true"}>Tous</Link>
                            {genres.map((nom) => (
                                <Link key={nom} to={`/?${new URLSearchParams({ genre: nom })}`} aria-current={genre === nom ? "true" : undefined}>{nom}</Link>
                            ))}
                        </nav>
                    )}
                </div>
                {visibles.length > 0 ? (
                    <ul className="grille">
                        {visibles.map((a) => (
                            <li key={a.id}><Link className="carte" to={`/anime/${a.id}`}>
                                <Affiche titre={a.titre} image={a.affiche} />
                                <strong>{a.titre}</strong>
                                <small>{a.nbSaisons > 1 && `${a.nbSaisons} saisons, `}{pluriel(a.nbEpisodes, "épisode")}</small>
                            </Link></li>
                        ))}
                    </ul>
                ) : liste ? (
                    <p>Votre liste est vide. Ouvrez un anime et choisissez « Ajouter à ma liste ».</p>
                ) : (
                    <p>Aucun anime ne correspond. <Link to="/">Voir tous les animes</Link></p>
                )}
            </section>
        </>
    );
}
