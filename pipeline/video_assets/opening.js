(() => {
  const cover = document.getElementById('cover');
  const title = cover?.querySelector('.cover-t')?.textContent?.trim();
  if (!cover || !title) return;

  // Reuse only artwork actually placed in the opening scene. Stage icons and
  // remote URLs are excluded; the packaged player needs no extra network access.
  const inlineRaster = /^data:image\/(?:png|jpeg|webp);base64,/i;
  const picture = [...document.querySelectorAll('#stage image')]
    .map((image) => ({
      src: image.getAttribute('href') || '',
      width: Number(image.getAttribute('width')),
      height: Number(image.getAttribute('height')),
    }))
    .filter((image) => image.width >= 400 && image.height >= 220 && inlineRaster.test(image.src))
    .sort((a, b) => b.width * b.height - a.width * a.height)[0];

  const atomTopic = document.getElementById('ss-video-opening')?.dataset.art === 'atom';
  if (picture || atomTopic) {
    const art = document.createElement('span');
    art.className = 'ss-opening-art';
    art.setAttribute('aria-hidden', 'true');
    if (picture) {
      const image = new Image();
      image.alt = '';
      image.addEventListener('error', () => {
        art.remove();
        cover.classList.remove('ss-opening-illustrated');
      }, {once: true});
      art.classList.add('ss-opening-figure');
      art.append(image);
      image.src = picture.src;
    } else {
      art.classList.add('ss-opening-atom');
      for (let index = 0; index < 3; index++) {
        const orbit = document.createElement('span');
        orbit.className = 'ss-opening-orbit';
        orbit.append(document.createElement('i'));
        art.append(orbit);
      }
      const nucleus = document.createElement('span');
      nucleus.className = 'ss-opening-nucleus';
      art.append(nucleus);
    }
    cover.append(art);
    cover.classList.add('ss-opening-illustrated');
  }

  const play = cover.querySelector('#coverGo')?.textContent?.trim();
  if (play) cover.setAttribute('aria-label', `${play}: ${title}`);
  cover.classList.add('ss-opening-cover');
})();
