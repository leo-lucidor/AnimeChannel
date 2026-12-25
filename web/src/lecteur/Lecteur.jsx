import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";

import { appeler } from "../api.js";

const ATTENTE_SUIVANT = 8;

export default function Lecteur({ episode, video, bloque, pleinEcran, illisible }) {
    const { id, suivant, opening } = episode;
    const naviguer = useNavigate();
    const auto = useLocation().state?.auto;
    const [dansOpening, setDansOpening] = useState(false);
    const [reste, setReste] = useState(null); // secondes avant l'épisode suivant
    // Valeurs qui changent plusieurs fois par seconde : pas besoin de redessiner.
    const suivi = useRef({ envoye: 0, instant: 0, regarde: 0, prepare: false });

    const enregistrer = useEffectEvent((v) => {
        const s = suivi.current;
        if (!Number.isFinite(v.duration) || v.currentTime < 1) return;
        // Rien de nouveau depuis le dernier envoi : ne pas écraser un « vu » mis à la main.
        if (!s.regarde && Math.abs(v.currentTime - s.envoye) < 1) return;
        const corps = { position: Math.min(v.currentTime, v.duration), duree: v.duration, regarde: Math.min(3600, s.regarde) };
        s.envoye = v.currentTime;
        s.regarde = 0;
        if (bloque.current) return; // un envoi effacerait le choix « vu » ou « non vu »
        // keepalive : part même si la page se ferme
        appeler("POST", `/episodes/${id}/progression`, corps, { keepalive: true }).catch(() => {});
    });

    // Enregistre la position en quittant l'épisode ou en fermant la page.
    useEffect(() => {
        const v = video.current;
        const quitter = () => enregistrer(v);
        bloque.current = false;
        window.addEventListener("pagehide", quitter);
        return () => {
            window.removeEventListener("pagehide", quitter);
            quitter();
        };
    }, [video, bloque]);

    const demarrer = (e) => {
        const v = e.currentTarget;
        if (episode.position > 5 && episode.position < v.duration) v.currentTime = episode.position;
        suivi.current.envoye = suivi.current.instant = v.currentTime;
        if (auto) v.play().catch(() => {});
    };

    const avancer = (e) => {
        const v = e.currentTarget;
        const s = suivi.current;
        const ecart = v.currentTime - s.instant;
        s.instant = v.currentTime;
        if (!v.paused && ecart > 0 && ecart < 2 * Math.max(1, v.playbackRate)) s.regarde += ecart / v.playbackRate;
        setDansOpening(Boolean(opening && s.instant >= opening[0] && s.instant < opening[1] - 1));
        if (!v.paused && Math.abs(s.instant - s.envoye) >= 10) enregistrer(v);
        // La suite est convertie pendant qu'on regarde, pour enchaîner sans attendre.
        if (episode.preparerSuivant && !s.prepare && (s.instant > 60 || s.instant > v.duration / 2)) {
            s.prepare = true;
            appeler("POST", `/episodes/${suivant}/conversion`, { avance: true }).catch(() => {});
        }
    };

    const passerOpening = () => {
        if (!dansOpening) return;
        video.current.currentTime = opening[1];
        setDansOpening(false);
    };

    const lancerSuivant = useEffectEvent(() => naviguer(`/regarder/${suivant}`, { state: { auto: true } }));
    useEffect(() => {
        if (reste === null) return undefined;
        if (reste <= 0) return void lancerSuivant();
        const minuteur = setTimeout(() => setReste(reste - 1), 1000);
        return () => clearTimeout(minuteur);
    }, [reste]);

    const clavier = useEffectEvent((e) => {
        const v = video.current;
        if (!v || e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input, textarea, select")) return;
        if (e.key === " " && e.target.closest?.("button, a, summary")) return;
        const volume = (ecart) => { v.volume = Math.min(1, Math.max(0, v.volume + ecart)); };
        const action = {
            " ": () => (v.paused ? v.play().catch(() => {}) : v.pause()),
            ArrowLeft: () => { v.currentTime -= 10; },
            ArrowRight: () => { v.currentTime += 10; },
            ArrowUp: () => volume(0.1),
            ArrowDown: () => volume(-0.1),
            f: pleinEcran.basculer,
            s: passerOpening,
            m: () => { v.muted = !v.muted; },
        }[e.key.length === 1 ? e.key.toLowerCase() : e.key];
        if (!action) return;
        e.preventDefault();
        e.stopPropagation(); // évite le double effet avec les raccourcis natifs du lecteur
        action();
    });
    useEffect(() => {
        const ecouter = (e) => clavier(e);
        document.addEventListener("keydown", ecouter, true);
        return () => document.removeEventListener("keydown", ecouter, true);
    }, []);

    return (
        <>
            <video ref={video} src={episode.adresse} controls playsInline preload="metadata"
                controlsList={pleinEcran.possible ? "nofullscreen" : undefined}
                onLoadedMetadata={demarrer} onTimeUpdate={avancer} onError={illisible}
                onPause={(e) => enregistrer(e.currentTarget)} onPlay={() => { bloque.current = false; setReste(null); }}
                onEnded={() => {
                    if (!suivant) return;
                    if (document.fullscreenElement === video.current) document.exitFullscreen();
                    setReste(ATTENTE_SUIVANT);
                }}>
                {episode.sousTitres && <track kind="subtitles" srcLang="fr" label="Sous-titres" src={episode.sousTitres} default />}
            </video>
            {pleinEcran.possible && (
                <button className="bouton plein-ecran" onClick={(e) => { e.currentTarget.blur(); pleinEcran.basculer(); }}>
                    {pleinEcran.ouvert ? "Quitter le plein écran" : "Plein écran"}
                </button>
            )}
            {dansOpening && <button className="bouton passer" onClick={passerOpening}>Passer l'opening</button>}
            {reste !== null && (
                <div className="avis">
                    <p>Épisode suivant dans {reste} s</p>
                    <div className="actions centre">
                        <button className="bouton" onClick={() => setReste(0)}>Lancer maintenant</button>
                        <button className="bouton discret" onClick={() => setReste(null)}>Rester ici</button>
                    </div>
                </div>
            )}
        </>
    );
}
