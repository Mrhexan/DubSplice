// Hell oder Dunkel gleich beim Laden setzen, sonst blitzt die Seite kurz in der falschen Farbe auf. Ohne eigene Wahl gilt das System.
{ const t = localStorage.getItem("theme"); if (t === "light" || t === "dark") document.documentElement.dataset.theme = t; }
