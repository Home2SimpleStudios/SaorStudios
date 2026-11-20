// Runs inside a page that import_html is drawing (see html.py). The editor never loads this file.
// Everything hangs off one object, so the page's own names are left alone.
window.__clipwright = (() => {
  const SOLO_CSS = `
    html.clipwright-solo, html.clipwright-solo * { visibility: hidden !important; }
    html.clipwright-solo, html.clipwright-solo body { background: none !important; }
    html.clipwright-solo [data-clipwright-solo],
    html.clipwright-solo [data-clipwright-solo] * { visibility: visible !important; }
    html.clipwright-solo [data-clipwright-solo] [data-clipwright-layer],
    html.clipwright-solo [data-clipwright-solo] [data-clipwright-layer] * { visibility: hidden !important; }`;
  const began = new WeakMap();   // animation -> page time (seconds) at which it began
  let firstSeek = true;
  let layers = [];

  const nextFrame = () => new Promise((done) => requestAnimationFrame(done));

  // Resolves when the page can be drawn: fonts are loaded, and so is whatever the page itself
  // is waiting for, if it sets `window.ready` to a promise.
  async function ready() {
    await document.fonts.ready;
    await window.ready;
  }

  // Show the page as it is `seconds` after it loaded. The page's own renderAt(seconds) runs first;
  // then every CSS animation, CSS transition and SVG animation is held at that time. An animation
  // that appears later (renderAt added a class, say) counts from the frame it appeared in.
  async function seek(seconds) {
    if (typeof window.renderAt === 'function') await window.renderAt(seconds);
    for (const animation of document.getAnimations()) {
      if (!began.has(animation)) began.set(animation, firstSeek ? 0 : seconds);
      animation.pause();
      animation.currentTime = (seconds - began.get(animation)) * 1000;
    }
    for (const svg of document.querySelectorAll('svg')) {
      svg.pauseAnimations();
      svg.setCurrentTime(seconds);
    }
    firstSeek = false;
    await nextFrame();
  }

  // Make every element matching `selector` a layer. Returns the layers' names (the data-layer
  // attribute, else the id, else a number), or null when the selector is not valid CSS.
  function findLayers(selector) {
    try {
      layers = [...document.querySelectorAll(selector)];
    } catch {
      return null;
    }
    const style = document.createElement('style');
    style.textContent = SOLO_CSS;
    document.documentElement.append(style);
    return layers.map((element, index) => {
      element.setAttribute('data-clipwright-layer', '');
      return element.dataset.layer || element.id || `layer-${index + 1}`;
    });
  }

  // Leave only layer `index` visible: what it draws itself, without the layers nested inside it.
  async function solo(index) {
    layers.forEach((element, i) => element.toggleAttribute('data-clipwright-solo', i === index));
    document.documentElement.classList.add('clipwright-solo');
    await nextFrame();
  }

  return { ready, seek, findLayers, solo };
})();
