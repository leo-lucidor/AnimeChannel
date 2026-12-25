const video = document.getElementById("video");
const { progression, jeton, suivant } = video.dataset;
const fin = document.getElementById("fin");
let derniere = 0;
let minuteur;

// --- Progression ---
function enregistrer() {
    if (!Number.isFinite(video.duration) || video.currentTime < 1) return;
    derniere = video.currentTime;
    fetch(progression, {
        method: "POST",
        keepalive: true, // part même si la page se ferme
        headers: { "Content-Type": "application/json", "X-CSRFToken": jeton },
        body: JSON.stringify({ position: Math.min(video.currentTime, video.duration), duree: video.duration }),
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
    if (!video.paused && Math.abs(video.currentTime - derniere) >= 10) enregistrer();
});
video.addEventListener("pause", enregistrer);
window.addEventListener("pagehide", () => { if (!video.paused) enregistrer(); });

// --- Vidéo illisible ---
function illisible() {
    video.hidden = true;
    document.getElementById("erreur").hidden = false;
}
if (video.error) illisible();
video.addEventListener("error", illisible);

// --- Épisode suivant ---
function annuler() {
    clearInterval(minuteur);
    fin.hidden = true;
}
video.addEventListener("ended", () => {
    if (!suivant) return;
    if (document.fullscreenElement) document.exitFullscreen();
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
    f: () => (document.fullscreenElement ? document.exitFullscreen() : video.requestFullscreen()),
    m: () => { video.muted = !video.muted; },
};
document.addEventListener("keydown", (e) => {
    if (video.hidden || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target.closest("input, textarea, select, button, a")) return;
    const action = touches[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (!action) return;
    e.preventDefault();
    e.stopPropagation(); // évite le double effet avec les raccourcis natifs du lecteur
    action();
}, true);
