import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// La version construite va dans api/static : Flask la sert sans avoir besoin de Node.
export default defineConfig(({ command }) => ({
    plugins: [react()],
    base: command === "build" ? "/static/" : "/",
    build: { outDir: "../api/static", emptyOutDir: true },
    server: { proxy: { "/api": "http://127.0.0.1:5000", "/static": { target: "http://127.0.0.1:5000" } } },
}));
