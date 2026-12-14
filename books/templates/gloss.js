// Shows a word in Latin letters when it is tapped on a device without hover, where the title tooltips of the gloss spans never appear.
{
  const tip = document.getElementById("gloss");
  const touch = matchMedia("(hover: none)");
  // The listener is on <main>, not the document, because iOS Safari sends no click for a tap on plain text to a document-level listener.
  document.querySelector("main").addEventListener("click", (e) => {
    if (!touch.matches) return;
    const word = e.target.closest("span[title]");
    if (!word) return;
    tip.textContent = word.title;
    tip.showPopover();
    const r = word.getBoundingClientRect();
    tip.style.left = `${Math.max(4, Math.min(r.left, innerWidth - tip.offsetWidth - 4))}px`;
    tip.style.top = `${r.bottom + 4}px`;
  });
  addEventListener("scroll", () => tip.matches(":popover-open") && tip.hidePopover(), { passive: true });
}
