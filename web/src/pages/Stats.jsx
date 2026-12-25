import { Link } from "react-router";

import { useDonnees } from "../api.js";
import { Chargement, Titre } from "../composants.jsx";
import { dateFr, duree } from "../format.js";

const ECHELLES = [10, 30, 60, 120, 180, 240, 360, 480, 720, 1440];

function Graphique({ jours }) {
    const maximum = Math.max(...jours.map((j) => j.minutes));
    if (!maximum) return <p>Rien pour l'instant. Regardez un épisode et revenez ici.</p>;
    const echelle = ECHELLES.find((e) => e >= maximum) ?? maximum;
    return (
        <>
            <div className="graphique" aria-hidden="true">
                <div className="axe"><span>{echelle}</span><span>{echelle / 2}</span><span>0</span></div>
                <div className="colonnes">
                    {jours.map((j) => (
                        <div key={j.date} className="colonne" data-info={`${dateFr(j.date, false)} : ${duree(j.minutes)}`}>
                            <span style={{ height: `${(100 * j.minutes) / echelle}%` }} />
                        </div>
                    ))}
                </div>
                <div className="dates"><span>{dateFr(jours[0].date, false)}</span><span>{dateFr(jours[jours.length >> 1].date, false)}</span><span>Aujourd'hui</span></div>
            </div>
            <details>
                <summary>Voir en tableau</summary>
                <Tableau titres={["Jour", "Temps"]} lignes={jours.filter((j) => j.minutes).reverse()}>
                    {(j) => <tr key={j.date}><td>{dateFr(j.date)}</td><td>{duree(j.minutes)}</td></tr>}
                </Tableau>
            </details>
        </>
    );
}

function Tableau({ titres, lignes, children }) {
    return (
        <table>
            <thead><tr>{titres.map((t) => <th key={t}>{t}</th>)}</tr></thead>
            <tbody>{lignes.map(children)}</tbody>
        </table>
    );
}

export default function Stats() {
    const { donnees: s, erreur, recharger } = useDonnees("/stats");
    if (!s) return <Chargement erreur={erreur} recharger={recharger} />;
    return (
        <>
            <Titre>Statistiques</Titre>
            <h1>Mes statistiques</h1>
            <dl className="chiffres">
                <div><dt>Temps de visionnage</dt><dd>{duree(Math.round(s.secondes / 60))}</dd></div>
                <div><dt>Épisodes vus</dt><dd>{s.vus}</dd></div>
                <div><dt>Animes terminés</dt><dd>{s.termines}</dd></div>
            </dl>
            <p className="discret-texte">Le temps compte les vidéos lues sur le site, pas les lecteurs YouTube, Dailymotion ou Vimeo.</p>
            <section>
                <h2>Minutes regardées par jour, sur {s.jours.length} jours</h2>
                <Graphique jours={s.jours} />
            </section>
            {s.genres.length > 0 && (
                <section>
                    <h2>Genres les plus regardés</h2>
                    <Tableau titres={["Genre", "Épisodes vus"]} lignes={s.genres}>
                        {(g) => <tr key={g.nom}><td><Link to={`/?${new URLSearchParams({ genre: g.nom })}`}>{g.nom}</Link></td><td>{g.episodes}</td></tr>}
                    </Tableau>
                </section>
            )}
            {s.notes.length > 0 && (
                <section>
                    <h2>Mes notes</h2>
                    <Tableau titres={["Anime", "Note"]} lignes={s.notes}>
                        {(n) => <tr key={n.id}><td><Link to={`/anime/${n.id}`}>{n.titre}</Link></td><td>{n.note} / 5</td></tr>}
                    </Tableau>
                </section>
            )}
            {s.historique.length > 0 && (
                <section>
                    <h2>Historique</h2>
                    <Tableau titres={["Épisode", "Avancement", "Date"]} lignes={s.historique}>
                        {(h) => (
                            <tr key={h.id}>
                                <td><Link to={`/regarder/${h.id}`}>{h.titre}</Link><br /><small className="discret-texte">{h.libelle}</small></td>
                                <td>{h.vu ? "Vu" : `${h.pourcent} %`}</td><td>{dateFr(h.date)}</td>
                            </tr>
                        )}
                    </Tableau>
                </section>
            )}
        </>
    );
}
