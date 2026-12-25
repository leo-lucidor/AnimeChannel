import "@fontsource/fjalla-one/400.css";
import "./style.css";

import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import App from "./App.jsx";
import { Garde } from "./composants.jsx";

createRoot(document.getElementById("racine")).render(
    <Garde>
        <BrowserRouter>
            <App />
        </BrowserRouter>
    </Garde>,
);

if (import.meta.env.PROD && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
