// Pages through the requests table in place. The page links are real, so anything
// that goes wrong here ends in an ordinary page load of the same address.
(() => {
  const card = () => document.getElementById("requests");
  let latest;

  async function show(address, fromClick) {
    latest?.abort();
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

  // Leaving cancels a load in progress, which some browsers report as a failure. Disown it,
  // so that it can't pull the person back here.
  window.addEventListener("beforeunload", () => { latest = undefined; });
})();
