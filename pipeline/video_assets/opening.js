(() => {
  const cover = document.getElementById('cover');
  const title = cover?.querySelector('.cover-t')?.textContent?.trim();
  if (!cover || !title) return;

  const play = cover.querySelector('#coverGo')?.textContent?.trim();
  if (play) cover.setAttribute('aria-label', play + ': ' + title);
  cover.classList.add('ss-opening-cover');

  function addArtwork(kind) {
    const art = document.createElement('span');
    art.className = 'ss-opening-art ss-opening-' + kind;
    art.setAttribute('aria-hidden', 'true');
    cover.append(art);
    cover.classList.add('ss-opening-illustrated');
    return art;
  }

  function fallback() {
    const attributes = document.getElementById('ss-video-opening')?.dataset;
    if (attributes?.art === 'atom') {
      const art = addArtwork('atom');
      for (let index = 0; index < 3; index++) {
        const orbit = document.createElement('span');
        orbit.className = 'ss-opening-orbit';
        orbit.append(document.createElement('i'));
        art.append(orbit);
      }
      const nucleus = document.createElement('span');
      nucleus.className = 'ss-opening-nucleus';
      art.append(nucleus);
    } else if (attributes?.artSrc) {
      const image = new Image();
      image.alt = '';
      addArtwork('motif').append(image);
      image.src = attributes.artSrc;
    }
  }

  // A large placement may contain a tiny thumbnail. Check the original pixels.
  const inlineRaster = /^data:image\/(?:png|jpeg|webp);base64,/i;
  const sources = new Set();
  for (const element of document.querySelectorAll('#stage image')) {
    const src = element.getAttribute('href') || '';
    if (Number(element.getAttribute('width')) >= 400
        && Number(element.getAttribute('height')) >= 220 && inlineRaster.test(src)) sources.add(src);
    if (sources.size === 6) break;
  }
  if (!sources.size) {
    fallback();
    return;
  }
  Promise.all([...sources].map(async (src) => {
    const image = new Image();
    image.alt = '';
    image.src = src;
    try {
      await image.decode();
    } catch {
      return null;
    }
    const edges = [image.naturalWidth, image.naturalHeight];
    return Math.min(...edges) >= 360 && Math.max(...edges) >= 640 ? image : null;
  })).then((images) => {
    if (cover.hidden) return;
    const selected = images.filter(Boolean).sort((a, b) =>
      b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight)[0];
    if (selected) addArtwork('figure').append(selected);
    else fallback();
  });
})();
