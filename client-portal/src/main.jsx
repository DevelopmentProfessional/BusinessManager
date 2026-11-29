import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "bootstrap/dist/css/bootstrap.min.css";
import "../../Shared/index.css";

document.body.classList.add("client-portal");

async function clearLegacyServiceWorkers() {
  try {
    if ("serviceWorker" in navigator) {
      const registrations = await navigator.serviceWorker.getRegistrations();
      await Promise.all(registrations.map((registration) => registration.unregister()));
    }

    if ("caches" in window) {
      const cacheNames = await caches.keys();
      await Promise.all(cacheNames.map((cacheName) => caches.delete(cacheName)));
    }
  } catch (error) {
    console.warn("Failed to clear legacy client portal service workers.", error);
  }
}

clearLegacyServiceWorkers().finally(() => {
  ReactDOM.createRoot(document.getElementById("root")).render(<App />);
});
