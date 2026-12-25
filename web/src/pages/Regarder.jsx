import { useRef, useState } from "react";
import { Link, useParams } from "react-router";

import { appeler, useDonnees } from "../api.js";
import { Chargement, Erreur, Titre } from "../composants.jsx";
import { useAction, useSite } from "../contexte.js";
import { nomSaison, temps } from "../format.js";
import Conversion from "../lecteur/Conversion.jsx";
import Lecteur from "../lecteur/Lecteur.jsx";
import { usePleinEcran } from "../lecteur/pleinEcran.js";

function ReglageOpening({ episode, video, apres }) {
    const { annoncer } = useSite();
    const { enCours, erreur, lancer } = useAction();
    const [debut, setDebut] = useState(temps(episode.reglageOpening[0]));
    const [fin, setFin] = useState(temps(episode.reglageOpening[1]));
    const envoyer = (e) => {
        e.preventDefault();
        lancer(async () => {
            const { opening } = await appeler("PUT", `/animes/${episode.anime.id}/opening`, { debut: debut.trim(), fin: fin.trim() });
            annoncer(opening ? "Opening enregistré pour tous les épisodes." : "Réglage de l'opening effacé.");
            await apres();
        });
    };
    const maintenant = () => temps(video.current?.currentTime ?? 0);
    return (
        <details>
            <summary>Régler l'opening</summary>
            <form className="champs opening" onSubmit={envoyer}>
                <label>Début <input inputMode="numeric" placeholder="1:20" value={debut} onChange={(e) => setDebut(e.target.value)} /></label>
                <button type="button" className="bouton discret" onClick={() => setDebut(maintenant())}>Début : maintenant</button>
                <label>Fin <input inputMode="numeric" placeholder="2:50" value={fin} onChange={(e) => setFin(e.target.value)} /></label>
                <button type="button" className="bouton discret" onClick={() => setFin(maintenant())}>Fin : maintenant</button>
                <button className="bouton" disabled={enCours}>Enregistrer</button>
            </form>
            <Erreur>{erreur}</Erreur>
            <p className="discret-texte">Ce réglage vaut pour tous les épisodes de l'anime. Sans réglage, le site utilise les chapitres de la vidéo s'il y en a.</p>
        </details>
    );
}

export default function Regarder() {
    const { id } = useParams();
    const { donnees: e, erreur, recharger } = useDonnees(`/episodes/${id}`);
    const cadre = useRef(null);
    const video = useRef(null);
    const pleinEcran = usePleinEcran(cadre);
    const bloque = useRef(false); // vrai après « Marquer vu », jusqu'à la reprise de la lecture
    const action = useAction();
    const [refuse, setRefuse] = useState(null); // épisode dont le navigateur n'a pas voulu l'original
    if (!e) return <Chargement erreur={erreur} recharger={recharger} />;

    const { anime } = e;
    const marquer = () => action.lancer(async () => {
        const vu = !e.vu;
        bloque.current = true;
        video.current?.pause();
        await appeler("PUT", `/episodes/${e.id}/vu`, { vu });
        await recharger();
    });
    const pret = async () => {
        await recharger();
        setRefuse(null);
    };
    const convertir = e.genre === "conversion" || (refuse === e.id && !e.converti);

    return (
        <div className="lecteur">
            <Titre>{`${anime.titre}, ${e.libelle}`}</Titre>
            {/* Ce cadre reste en place d'un épisode à l'autre, donc le plein écran aussi. */}
            <div className={`ecran ${pleinEcran.actif ? "actif" : ""}`} ref={cadre} {...pleinEcran.gestes}>
                {convertir ? (
                    <Conversion key={e.id} id={e.id} forcer={e.genre === "video"} possible={e.convertible} ffmpeg={e.ffmpeg} apres={pret} />
                ) : e.genre === "video" ? (
                    <Lecteur key={`${e.id}-${e.converti}`} episode={e} video={video} bloque={bloque} pleinEcran={pleinEcran} illisible={() => setRefuse(e.id)} />
                ) : e.genre === "iframe" ? (
                    <iframe key={e.id} src={e.adresse} title={`${anime.titre}, ${e.libelle}`} allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
                        referrerPolicy="strict-origin-when-cross-origin" allowFullScreen />
                ) : e.genre === "externe" && e.adresse ? (
                    <div className="avis">
                        <h2>Cet épisode se regarde sur son site d'origine</h2>
                        <a className="bouton" href={e.adresse} target="_blank" rel="noopener noreferrer">Ouvrir l'épisode</a>
                    </div>
                ) : (
                    <div className="avis">
                        <h2>Fichier introuvable</h2>
                        <p>La vidéo a été déplacée, renommée ou son disque n'est pas branché.</p>
                    </div>
                )}
            </div>

            <div className="sous-ecran">
                <div>
                    <h1><Link to={`/anime/${anime.id}?saison=${e.saison}`}>{anime.titre}</Link></h1>
                    <p>{e.libelle}{e.titre && ` : ${e.titre}`}</p>
                </div>
                <div className="actions">
                    {e.genre === "video" && !convertir && (
                        <button className="bouton discret" title="Avancer de 85 secondes" onClick={() => { video.current.currentTime += 85; }}>+85 s</button>
                    )}
                    {e.precedent && <Link className="bouton discret" to={`/regarder/${e.precedent}`}>Précédent</Link>}
                    <button className="bouton discret" disabled={action.enCours} onClick={marquer}>{e.vu ? "Marquer non vu" : "Marquer vu"}</button>
                    {e.suivant && <Link className="bouton" to={`/regarder/${e.suivant}`}>Épisode suivant</Link>}
                </div>
            </div>
            <Erreur>{action.erreur}</Erreur>
            {e.genre === "video" && !convertir && (
                <>
                    <p className="touches discret-texte">Espace : pause. Flèches : reculer ou avancer de 10 s, volume. S : passer l'opening. F : plein écran. M : muet.</p>
                    <ReglageOpening key={anime.id} episode={e} video={video} apres={recharger} />
                </>
            )}
            {anime.saisons.length > 1 && (
                <nav className="filtres saisons" aria-label="Saisons">
                    {anime.saisons.map((s) => <Link key={s} to={`/anime/${anime.id}?saison=${s}`} aria-current={s === e.saison ? "true" : undefined}>{nomSaison(s)}</Link>)}
                </nav>
            )}
            <nav className="numeros" aria-label="Épisodes">
                {e.episodes.map((x) => (
                    <Link key={x.id} to={`/regarder/${x.id}`} title={x.nom + (x.vu ? " (vu)" : "")} className={x.vu ? "deja-vu" : ""}
                        aria-current={x.id === e.id ? "page" : undefined}>{x.numero}</Link>
                ))}
            </nav>
        </div>
    );
}
