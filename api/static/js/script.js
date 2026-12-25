const video = document.getElementById("video");
const { progression, suivant } = video.dataset;
const { jeton, preparer } = lecteur.dataset; // « lecteur » vient de conversion.js
const ecran = document.getElementById("ecran");
const passer = document.getElementById("passer");
const [debutOpening, finOpening] = (video.dataset.opening || "").split(",").map(Number);
const fin = document.getElementById("fin");
let derniere = 0;
let minuteur;
let regarde = 0; // secondes réellement vues depuis le dernier envoi
let instant = 0;
let suivantPrepare = false;

// --- Progression ---
function enregistrer() {
    if (!Number.isFinite(video.duration) || video.currentTime < 1) return;
    derniere = video.currentTime;
    const temps = Math.min(3600, regarde);
    regarde = 0;
    fetch(progression, {
        method: "POST",
        keepalive: true, // part même si la page se ferme
        headers: { "Content-Type": "application/json", "X-CSRFToken": jeton },
        body: JSON.stringify({ position: Math.min(video.currentTime, video.duration), duree: video.duration, regarde: temps }),
    }).catch(() => {});
}

function demarrer() {
    const position = Number(video.dataset.position);
    if (position > 5 && position < video.duration) video.currentTime = position;
    if (location.hash === "#auto") video.play().catch(() => {});
}
if (video.readyState >= 1) demarrer();
else video.addEventListener("loadedmetadata", demarrer, { once: true });

video.addEventListener("timeupdate", () => {
    const ecart = video.currentTime - instant;
    instant = video.currentTime;
    if (ecart > 0 && ecart < 2 * Math.max(1, video.playbackRate)) regarde += ecart / video.playbackRate;
    passer.hidden = !(finOpening && instant >= debutOpening && instant < finOpening - 1);
    // La suite est convertie pendant qu'on regarde, pour enchaîner sans attendre.
    if (preparer && !suivantPrepare && (instant > 60 || instant > video.duration / 2)) {
        suivantPrepare = true;
        fetch(preparer, { method: "POST", headers: { "X-CSRFToken": jeton } }).catch(() => {});
    }
    if (!video.paused && Math.abs(video.currentTime - derniere) >= 10) enregistrer();
});
video.addEventListener("pause", enregistrer);
window.addEventListener("pagehide", () => { if (!video.paused) enregistrer(); });

// --- Vidéo illisible : on tente une conversion, sauf si c'en est déjà une ---
function illisible() {
    if (video.hidden) return;
    video.hidden = true;
    document.getElementById("plein-ecran").hidden = true;
    if ("converti" in video.dataset) echecLecture();
    else convertir(true);
}
if (video.error) illisible();
video.addEventListener("error", illisible);

// --- Opening ---
function passerOpening() {
    if (passer.hidden) return;
    video.currentTime = finOpening;
    passer.hidden = true;
}
passer.addEventListener("click", passerOpening);
document.getElementById("avancer").addEventListener("click", () => { video.currentTime += 85; });
for (const bouton of document.querySelectorAll("[data-instant]")) {
    bouton.addEventListener("click", () => {
        const s = Math.floor(video.currentTime);
        document.getElementById(bouton.dataset.instant).value = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    });
}

// --- Plein écran : tout le cadre, pour garder les boutons par-dessus la vidéo ---
const boutonPlein = document.getElementById("plein-ecran");
function pleinEcran() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (ecran.requestFullscreen) ecran.requestFullscreen().catch(() => {});
}
if (document.fullscreenEnabled && !video.hidden) {
    video.setAttribute("controlsList", "nofullscreen");
    boutonPlein.hidden = false;
    boutonPlein.addEventListener("click", () => { boutonPlein.blur(); pleinEcran(); });
    document.addEventListener("fullscreenchange", () => {
        boutonPlein.textContent = document.fullscreenElement ? "Quitter le plein écran" : "Plein écran";
    });
    let inactif;
    const montrer = () => {
        ecran.classList.add("actif");
        clearTimeout(inactif);
        inactif = setTimeout(() => ecran.classList.remove("actif"), 2500);
    };
    for (const evenement of ["pointermove", "pointerdown"]) ecran.addEventListener(evenement, montrer);
    montrer();
}

// --- Épisode suivant ---
function annuler() {
    clearInterval(minuteur);
    fin.hidden = true;
}
video.addEventListener("ended", () => {
    if (!suivant) return;
    if (document.fullscreenElement === video) document.exitFullscreen();
    let reste = 8;
    document.getElementById("secondes").textContent = reste;
    fin.hidden = false;
    clearInterval(minuteur);
    minuteur = setInterval(() => {
        reste -= 1;
        document.getElementById("secondes").textContent = reste;
        if (reste <= 0) {
            clearInterval(minuteur);
            location.href = suivant;
        }
    }, 1000);
});
video.addEventListener("play", annuler);
document.getElementById("annuler").addEventListener("click", annuler);
document.getElementById("lancer").addEventListener("click", () => { location.href = suivant; });

// --- Clavier ---
const volume = (ecart) => { video.volume = Math.min(1, Math.max(0, video.volume + ecart)); };
const touches = {
    " ": () => (video.paused ? video.play().catch(() => {}) : video.pause()),
    ArrowLeft: () => { video.currentTime -= 10; },
    ArrowRight: () => { video.currentTime += 10; },
    ArrowUp: () => volume(0.1),
    ArrowDown: () => volume(-0.1),
    f: pleinEcran,
    s: passerOpening,
    m: () => { video.muted = !video.muted; },
};
document.addEventListener("keydown", (e) => {
    if (video.hidden || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target.closest("input, textarea, select")) return;
    if (e.key === " " && e.target.closest("button, a, summary")) return;
    const action = touches[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (!action) return;
    e.preventDefault();
    e.stopPropagation(); // évite le double effet avec les raccourcis natifs du lecteur
    action();
}, true);
