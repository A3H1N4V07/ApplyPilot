/* Runs only on the ApplyPilot website: tells the page this extension's ID so users never paste it. */
document.documentElement.dataset.applypilotExtensionId = chrome.runtime.id;
window.postMessage({ type: "applypilot-extension", id: chrome.runtime.id }, location.origin);
