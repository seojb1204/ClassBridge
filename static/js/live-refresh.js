// One active page watcher. Never replace a dialog or an input being edited.
let stop = () => {};
export function watchRefresh(root, refresh, onError = () => {}, interval = 30000) {
  if (!root.isConnected) return;
  stop();
  const path = location.hash;
  let running = false;
  async function update() {
    if (running || document.hidden || location.hash !== path || !root.isConnected ||
        document.querySelector('#modal-root [role="dialog"]') ||
        root.querySelector('input:focus, textarea:focus, select:focus')) return;
    running = true;
    try { await refresh(); } catch { onError(); } finally { running = false; }
  }
  // An interval of zero opts into focus / reconnect only (no periodic reads).
  const timer = interval > 0 ? setInterval(update, interval) : null;
  const changed = () => { if (location.hash !== path) stop(); };
  document.addEventListener('visibilitychange', update);
  window.addEventListener('focus', update);
  window.addEventListener('online', update);
  window.addEventListener('hashchange', changed);
  const dispose = () => {
    clearInterval(timer);
    document.removeEventListener('visibilitychange', update);
    window.removeEventListener('focus', update);
    window.removeEventListener('online', update);
    window.removeEventListener('hashchange', changed);
    if (stop === dispose) stop = () => {};
  };
  stop = dispose;
  return dispose;
}
