const installButton = document.querySelector(".install-app");
const installHelp = document.querySelector(".install-help");
let installPrompt;

if (installButton) {
    const installed = window.matchMedia("(display-mode: standalone)").matches
        || window.navigator.standalone === true;
    installButton.hidden = installed;

    window.addEventListener("beforeinstallprompt", (event) => {
        event.preventDefault();
        installPrompt = event;
    });

    installButton.addEventListener("click", async () => {
        if (/Android/i.test(navigator.userAgent)) {
            if (installButton.dataset.androidApk === "true") {
                window.location.assign("/download/mobile-app");
            } else if (installHelp) {
                installHelp.hidden = false;
            }
            return;
        }

        if (!installPrompt) {
            if (installHelp) {
                installHelp.hidden = false;
            }
            return;
        }

        const promptEvent = installPrompt;
        installPrompt = null;
        await promptEvent.prompt();
        const choice = await promptEvent.userChoice;
        if (choice.outcome === "accepted") {
            installButton.hidden = true;
        } else if (installHelp) {
            installHelp.hidden = false;
        }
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
