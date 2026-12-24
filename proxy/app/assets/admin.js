// Pages through the requests table in place. The page links are real, so anything
// that goes wrong here ends in an ordinary page load of the same address.
(() => {
  const card = () => document.getElementById("requests");
  let latest;
  let leaving = false;

  async function show(address, fromClick) {
    latest?.abort();
    leaving = false;
    const request = (latest = new AbortController());
    card().setAttribute("aria-busy", "true");

    try {
      const query = new URL(address, location.href).search;
      // An expired session redirects to sign-in, which only a real page load can follow.
      const response = await fetch("/admin/requests" + query, { redirect: "manual", signal: request.signal });
      if (!response.ok) throw new Error("No page of requests");
      const html = await response.text();
      // A newer request has taken over, so this answer is out of date.
      if (request !== latest) return;

      card().outerHTML = html;
      if (fromClick) history.pushState(null, "", address);
      card().querySelector(".pager .current")?.focus({ preventScroll: true });
    } catch {
      // Includes being aborted by a newer request, which must carry on undisturbed.
      if (request !== latest) return;
      if (leaving) {
        card().removeAttribute("aria-busy");
        return;
      }
      if (fromClick) location.assign(address);
      else location.reload();
    }
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest("#requests .pager a");
    // Leave new tabs, new windows and downloads to the browser.
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    show(link.href, true);
  });

  // Back and Forward. The browser has already changed the address.
  window.addEventListener("popstate", () => show(location.href, false));

  // Leaving cancels a load in progress, which some browsers report as a failure. Note it, so
  // that the fallback doesn't pull the person back here. Not every browser sends both events.
  const leave = () => { leaving = true; };
  window.addEventListener("beforeunload", leave);
  window.addEventListener("pagehide", leave);

  // Restored by Back with a load cut short: start afresh.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && card()?.hasAttribute("aria-busy")) location.reload();
  });
})();
