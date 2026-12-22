const ALLOWED_PREFIX = "https://discord.com/channels/1493922476315512832";

function enforceServer() {
  const url = window.location.href;
  if (!url.startsWith(ALLOWED_PREFIX)) {
    window.location.replace(ALLOWED_PREFIX);
  }
}

enforceServer();

let lastUrl = window.location.href;
const observer = new MutationObserver(() => {
  if (window.location.href !== lastUrl) {
    lastUrl = window.location.href;
    enforceServer();
  }
});

const start = () => {
  observer.observe(document.documentElement, { childList: true, subtree: true });
};

if (document.documentElement) {
  start();
} else {
  document.addEventListener("DOMContentLoaded", start);
}
