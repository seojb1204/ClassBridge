// Register before the router. Window hashchange can invoke handlers in registration
// order even if a late listener requested capture. Keep checks on the current view.
export function checkDraftNavigation(event) {
  const view = document.getElementById("view");
  if (view && !view.dispatchEvent(new Event("beforeviewchange", { cancelable: true }))) {
    event.stopImmediatePropagation();
  }
}

// Guard only a live, edited view. No local storage, draft API or form data in history.
export function guardDraft(owner, hasChanges, message, onChange = () => {}) {
  const hash = location.hash;
  let guard;
  const active = () => owner.isConnected && !document.body.hidden && hasChanges();

  function release() {
    guard?.abort();
    guard = null;
    onChange(false);
  }

  function allow() {
    // A session timeout, account switch or logout must always clear private content.
    if (active() && !window.confirm(message)) return false;
    release();
    return true;
  }

  function update() {
    if (!active()) { if (guard) release(); return; }
    if (guard) return;
    guard = new AbortController();
    const options = { capture: true, signal: guard.signal };
    onChange(true);
    // Intercept local links before the browser creates a new history entry.
    document.addEventListener("click", event => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
          event.altKey || event.shiftKey) return;
      const link = event.target.closest("a[href^='#/']");
      if (!link || link.hasAttribute("download") || link.target || link.hash === hash) return;
      if (!allow()) { event.preventDefault(); event.stopImmediatePropagation(); }
    }, options);
    // Back, Forward and programmatic changes have already moved in history.
    // Cancel before the router replaces the view. Back can then be tried again.
    owner.closest("#view")?.addEventListener("beforeviewchange", event => {
      if (location.hash === hash || allow()) return;
      event.preventDefault();
      history.pushState(null, "", hash);
    }, options);
    window.addEventListener("beforeunload", event => {
      if (!active()) return;
      event.preventDefault();
      event.returnValue = true;
    }, options);
  }
  owner.addEventListener("input", update);
  owner.addEventListener("change", update);
  return { update, release, dirty: () => Boolean(guard) && active() };
}
