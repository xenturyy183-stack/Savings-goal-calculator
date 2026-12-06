const installButton = document.querySelector(".install-app");
let installPrompt;

if (installButton) {
    window.addEventListener("beforeinstallprompt", (event) => {
        event.preventDefault();
        installPrompt = event;
        installButton.hidden = false;
    });

    installButton.addEventListener("click", async () => {
        if (!installPrompt) {
            return;
        }

        const promptEvent = installPrompt;
        installPrompt = null;
        await promptEvent.prompt();
        await promptEvent.userChoice;
        installButton.hidden = true;
    });

    window.addEventListener("appinstalled", () => {
        installPrompt = null;
        installButton.hidden = true;
    });
}

if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
        navigator.serviceWorker.register("/service-worker.js").catch((error) => {
            console.error("Service worker registration failed:", error);
        });
    });
}
