import { useCallback, useEffect, useMemo, useRef, useState } from "react";

/** Met tout le cadre en plein écran, pour garder les boutons du site par-dessus la vidéo. */
export function usePleinEcran(cadre) {
    const [ouvert, setOuvert] = useState(false);
    const [actif, setActif] = useState(true); // la souris a bougé récemment
    const minuteur = useRef();

    const montrer = useCallback(() => {
        setActif(true);
        clearTimeout(minuteur.current);
        minuteur.current = setTimeout(() => setActif(false), 2500);
    }, []);

    useEffect(() => {
        const suivre = () => setOuvert(Boolean(document.fullscreenElement));
        document.addEventListener("fullscreenchange", suivre);
        montrer();
        return () => {
            document.removeEventListener("fullscreenchange", suivre);
            clearTimeout(minuteur.current);
        };
    }, [montrer]);

    const basculer = useCallback(() => {
        if (document.fullscreenElement) document.exitFullscreen();
        else cadre.current?.requestFullscreen?.().catch(() => {});
    }, [cadre]);

    return useMemo(() => ({
        possible: document.fullscreenEnabled, ouvert, actif, basculer,
        gestes: { onPointerMove: montrer, onPointerDown: montrer },
    }), [ouvert, actif, basculer, montrer]);
}
