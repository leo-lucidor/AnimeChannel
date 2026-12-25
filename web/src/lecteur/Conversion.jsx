import { useEffect, useEffectEvent, useState } from "react";

import { appeler } from "../api.js";

const ABIME = "Le fichier est peut-être abîmé ou incomplet.";
const SANS_FFMPEG = "Installez ffmpeg sur l'ordinateur qui héberge le site : il convertira ce format tout seul. Le README explique comment faire.";

/** Lance la conversion de l'épisode, suit son avancement, puis prévient quand la vidéo est prête. */
export default function Conversion({ id, forcer, possible, ffmpeg, apres }) {
    const [etat, setEtat] = useState({ etat: "attente", pourcent: 0 });
    const [echec, setEchec] = useState(possible ? null : ffmpeg ? ABIME : SANS_FFMPEG);
    const terminer = useEffectEvent(apres);

    useEffect(() => {
        if (!possible) return undefined;
        let arrete = false;
        (async () => {
            let demander = true;
            let erreurs = 0;
            while (!arrete) {
                try {
                    const suite = await appeler(demander ? "POST" : "GET", `/episodes/${id}/conversion`, { forcer });
                    if (arrete) return;
                    if (suite.etat === "pret") return void terminer();
                    if (suite.etat === "echec") return void setEchec(`La conversion a échoué. ${ABIME}`);
                    demander = suite.etat === "absent"; // le site a redémarré entre-temps, on relance
                    setEtat(suite);
                    erreurs = 0;
                } catch (e) {
                    erreurs += 1;
                    if (erreurs > 5 || e.code === 404) return void (arrete || setEchec(e.message));
                }
                await new Promise((suite) => setTimeout(suite, 1500));
            }
        })();
        return () => { arrete = true; };
    }, [id, forcer, possible]);

    if (echec) return <div className="avis"><h2>Cette vidéo ne peut pas être lue</h2><p>{echec}</p></div>;
    return (
        <div className="avis">
            <h2>Préparation de la vidéo</h2>
            <p>Votre navigateur ne lit pas ce format, le site le convertit. Vous pouvez laisser cette page ouverte ou revenir plus tard.</p>
            <progress max="100" value={etat.pourcent} aria-label="Avancement de la conversion" />
            <p>{etat.etat === "cours" ? `${etat.pourcent} %` : "En attente"}</p>
        </div>
    );
}
