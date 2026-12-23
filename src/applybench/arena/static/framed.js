// Gives the frame the height of the form in it, so the page has one scroll bar.
(() => {
  const frame = document.querySelector("iframe.embed");
  const fit = () => {
    const page = frame.contentDocument;
    if (page?.body) frame.style.height = `${page.documentElement.offsetHeight}px`;
  };
  const watch = () => {
    fit();
    new ResizeObserver(fit).observe(frame.contentDocument.documentElement);
  };
  frame.addEventListener("load", watch);
  if (frame.contentDocument?.readyState === "complete") watch();
})();
