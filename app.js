(() => {
  const pages = window.MANGA_PAGES || [];
  const audioManifest = window.MANGA_AUDIO || { characters: {}, pages: {} };
  const readerEl = document.getElementById('reader');
  const cursorRing = document.getElementById('cursorRing');
  const radiusSlider = document.getElementById('radiusSlider');
  const radiusValue = document.getElementById('radiusValue');
  const brushControl = document.getElementById('brushControl');
  const resetBtn = document.getElementById('resetBtn');
  const pageIndicator = document.getElementById('pageIndicator');
  const pageJumpBtn = document.getElementById('pageJumpBtn');
  const pagerBar = document.getElementById('pagerBar');
  const pagerLabel = document.getElementById('pagerLabel');
  const prevPageBtn = document.getElementById('prevPageBtn');
  const nextPageBtn = document.getElementById('nextPageBtn');

  const indexToggleBtn = document.getElementById('indexToggleBtn');
  const indexCloseBtn = document.getElementById('indexCloseBtn');
  const indexDrawer = document.getElementById('indexDrawer');
  const indexGrid = document.getElementById('indexGrid');
  const drawerBackdrop = document.getElementById('drawerBackdrop');

  const bgmToggleBtn = document.getElementById('bgmToggleBtn');
  const uiRestoreBtn = document.getElementById('uiRestoreBtn');
  const voiceToggleBtn = document.getElementById('voiceToggleBtn');
  const voiceBar = document.getElementById('voiceBar');
  const voicePlayBtn = document.getElementById('voicePlayBtn');
  const voicePrevBtn = document.getElementById('voicePrevBtn');
  const voiceNextBtn = document.getElementById('voiceNextBtn');
  const voiceSpeakerEl = document.getElementById('voiceSpeaker');
  const voiceProgressEl = document.getElementById('voiceProgress');
  const voiceCaptionEl = document.getElementById('voiceCaption');
  const voiceAutoBtn = document.getElementById('voiceAutoBtn');
  const voiceMuteBtn = document.getElementById('voiceMuteBtn');
  const voiceVolumeSlider = document.getElementById('voiceVolumeSlider');

  let currentMode = 'aura'; // 'aura' | 'paint' | 'panel' | 'color'
  let currentLayout = 'scroll'; // 'scroll' | 'paged'
  let currentPageIdx = 0;
  let radius = Number(radiusSlider.value);

  const pageStates = new Map();
  const indexThumbs = [];

  // Voice-Over Controller State
  let voiceEnabled = true;
  let autoAdvance = true;
  let isPlaying = false;
  let isMuted = false;
  let activeVoicePageId = null;
  let activeLineIdx = -1;
  let pauseTimer = null;
  let autoScrollLockUntil = 0;
  let uiHidden = false;

  function setUiHidden(hidden) {
    uiHidden = hidden;
    document.body.classList.toggle('ui-hidden', hidden);
    syncLayoutMetrics();
  }

  function syncLayoutMetrics() {
    document.documentElement.style.setProperty('--app-h', `${window.innerHeight}px`);
    if (uiHidden) return;
    const mastheadEl = document.querySelector('.masthead');
    const mastheadH = mastheadEl ? Math.ceil(mastheadEl.getBoundingClientRect().height) : 56;
    const topSpace = mastheadH + 10;
    let bottomSpace = 14;

    const voiceVisible = voiceBar && voiceBar.classList.contains('visible');
    const pagerVisible = pagerBar && pagerBar.classList.contains('visible');

    if (pagerVisible && voiceVisible) {
      const pagerH = Math.ceil(pagerBar.getBoundingClientRect().height);
      const voiceBottom = pagerH + 20;
      voiceBar.style.bottom = `${voiceBottom}px`;
      const voiceH = Math.ceil(voiceBar.getBoundingClientRect().height);
      bottomSpace = voiceBottom + voiceH + 10;
    } else if (voiceVisible) {
      voiceBar.style.bottom = '';
      const voiceH = Math.ceil(voiceBar.getBoundingClientRect().height);
      bottomSpace = voiceH + 22;
    } else if (pagerVisible) {
      const pagerH = Math.ceil(pagerBar.getBoundingClientRect().height);
      bottomSpace = pagerH + 22;
    }

    document.documentElement.style.setProperty('--paged-top', `${topSpace}px`);
    document.documentElement.style.setProperty('--paged-bottom', `${bottomSpace}px`);
    if (currentLayout !== 'paged') {
      readerEl.style.paddingTop = `${topSpace + 10}px`;
      readerEl.style.paddingBottom = `${bottomSpace + 12}px`;
    } else {
      readerEl.style.paddingTop = '';
      readerEl.style.paddingBottom = '';
    }
  }

  window.addEventListener('resize', syncLayoutMetrics);
  const audioEl = new Audio();
  const preloadEl = new Audio();
  audioEl.volume = voiceVolumeSlider ? Number(voiceVolumeSlider.value) : 0.9;

  // Background Music Controller (loops while reading, ducks during dialogue)
  let bgmEnabled = true;
  const BGM_VOLUME = 0.24;
  const BGM_DUCKED_VOLUME = 0.08;
  const bgmEl = new Audio('assets/audio/bgm_200f.mp3?v=2');
  bgmEl.loop = true;
  bgmEl.volume = BGM_VOLUME;

  function syncBgmState() {
    bgmEl.volume = isPlaying && !isMuted ? BGM_DUCKED_VOLUME : BGM_VOLUME;
    if (bgmToggleBtn) {
      bgmToggleBtn.classList.toggle('active', bgmEnabled);
      bgmToggleBtn.setAttribute('aria-pressed', String(bgmEnabled));
    }
    if (!bgmEnabled) {
      if (!bgmEl.paused) bgmEl.pause();
      return;
    }
    if (bgmEl.paused) {
      bgmEl.play().catch(() => {
        // Browser autoplay policy: will start on first user gesture
      });
    }
  }

  function setBgmEnabled(enabled) {
    bgmEnabled = enabled;
    syncBgmState();
  }

  function unlockBgmOnGesture() {
    if (bgmEnabled && bgmEl.paused) {
      bgmEl.play().catch(() => {});
    }
  }
  window.addEventListener('pointerdown', unlockBgmOnGesture, { once: true });
  window.addEventListener('keydown', unlockBgmOnGesture, { once: true });

  function findNextVoicedPageIdx(fromIdx) {
    for (let i = fromIdx; i < pages.length; i++) {
      if (getPlayableIndices(getPageLines(pages[i].id)).length > 0) return i;
    }
    return -1;
  }

  function scrollBubbleIntoView(pageId, lineIdx) {
    const state = pageStates.get(pageId);
    if (!state || !state.bubbleEls) return;
    const el = state.bubbleEls[lineIdx];
    if (!el) return;

    const rect = el.getBoundingClientRect();
    const mastheadEl = document.querySelector('.masthead');
    const topSafe = (mastheadEl ? mastheadEl.getBoundingClientRect().bottom : 56) + 20;
    const bottomBarTop =
      voiceBar && voiceBar.classList.contains('visible')
        ? voiceBar.getBoundingClientRect().top
        : window.innerHeight;
    const bottomSafe = bottomBarTop - 20;
    const safeHeight = Math.max(120, bottomSafe - topSafe);
    const safeCenter = topSafe + safeHeight * 0.48;
    const bubbleCenter = rect.top + rect.height / 2;
    const delta = bubbleCenter - safeCenter;

    // Smoothly scroll whenever the bubble is off-center or outside the safe reading band
    if (Math.abs(delta) > 36 || rect.top < topSafe || rect.bottom > bottomSafe) {
      autoScrollLockUntil = Date.now() + 900;
      window.scrollTo({
        top: Math.max(0, window.scrollY + delta),
        behavior: 'smooth',
      });
    }
  }

  function getCharacterInfo(speakerKey) {
    const chars = audioManifest.characters || {};
    return chars[speakerKey] || { displayName: speakerKey || 'Narrator', color: '#f2bc38' };
  }

  function getPageLines(pageId) {
    return (audioManifest.pages && audioManifest.pages[pageId]) || [];
  }

  function getPlayableIndices(lines) {
    const idxs = [];
    lines.forEach((l, i) => {
      if (l.audio) idxs.push(i);
    });
    return idxs;
  }

  function clearSpeakingHighlights() {
    document.querySelectorAll('.bubble-hitbox.is-speaking').forEach((el) => {
      el.classList.remove('is-speaking');
    });
  }

  function highlightBubble(pageId, lineIdx, shouldScroll = true) {
    clearSpeakingHighlights();
    const state = pageStates.get(pageId);
    if (!state || !state.bubbleEls) return;
    const el = state.bubbleEls[lineIdx];
    if (el) {
      el.classList.add('is-speaking');
      if (shouldScroll) {
        requestAnimationFrame(() => scrollBubbleIntoView(pageId, lineIdx));
      }
    }
  }

  function updateVoiceUIForCurrentPage() {
    syncBgmState();
    if (!voiceBar) return;
    const page = pages[currentPageIdx];
    if (!page) return;
    const lines = getPageLines(page.id);
    const playable = getPlayableIndices(lines);
    const nextVoicedIdx = findNextVoicedPageIdx(currentPageIdx);

    voicePlayBtn.disabled = playable.length === 0 && nextVoicedIdx === -1;
    voicePlayBtn.textContent = isPlaying ? '❚❚' : '▶';
    voicePlayBtn.setAttribute('aria-label', isPlaying ? 'Pause voice-over' : 'Play voice-over');

    if (activeVoicePageId === page.id && activeLineIdx >= 0 && lines[activeLineIdx]) {
      const line = lines[activeLineIdx];
      const charInfo = getCharacterInfo(line.speaker);
      voiceSpeakerEl.textContent = charInfo.displayName;
      voiceSpeakerEl.style.setProperty('--speaker-color', charInfo.color);
      voiceProgressEl.textContent = `${activeLineIdx + 1} / ${lines.length}`;
      voiceCaptionEl.textContent = line.audio
        ? line.text
        : `${line.text} (audio not generated yet)`;
      voicePrevBtn.disabled = activeLineIdx <= 0;
      voiceNextBtn.disabled = activeLineIdx >= lines.length - 1;
      return;
    }

    voiceSpeakerEl.style.removeProperty('--speaker-color');
    if (lines.length === 0) {
      voiceSpeakerEl.textContent = 'Silent Page';
      voiceProgressEl.textContent = '0 / 0';
      voiceCaptionEl.textContent =
        nextVoicedIdx !== -1
          ? `${page.isCover ? (page.label || 'Cover') : 'No dialogue'} — press Play to start reading`
          : page.isCover
            ? (page.label || 'Cover')
            : 'No dialogue on this page';
      voicePrevBtn.disabled = true;
      voiceNextBtn.disabled = true;
    } else if (playable.length === 0) {
      voiceSpeakerEl.textContent = 'Pilot Pending';
      voiceProgressEl.textContent = `0 / ${lines.length}`;
      voiceCaptionEl.textContent = `${lines.length} lines extracted — run generate_voiceover.py for this page`;
      voicePrevBtn.disabled = true;
      voiceNextBtn.disabled = true;
    } else {
      const first = lines[playable[0]];
      const charInfo = getCharacterInfo(first.speaker);
      voiceSpeakerEl.textContent = `${charInfo.displayName} · Ready`;
      voiceSpeakerEl.style.setProperty('--speaker-color', charInfo.color);
      voiceProgressEl.textContent = `0 / ${lines.length}`;
      voiceCaptionEl.textContent = 'Press Play (Space) or click any speech bubble';
      voicePrevBtn.disabled = true;
      voiceNextBtn.disabled = false;
    }
  }

  function stopVoice(resetIndex = false) {
    if (pauseTimer) {
      clearTimeout(pauseTimer);
      pauseTimer = null;
    }
    audioEl.pause();
    audioEl.currentTime = 0;
    isPlaying = false;
    if (resetIndex) {
      activeVoicePageId = null;
      activeLineIdx = -1;
      clearSpeakingHighlights();
    }
    updateVoiceUIForCurrentPage();
  }

  function playLine(pageId, lineIdx) {
    const lines = getPageLines(pageId);
    const line = lines[lineIdx];
    if (!line) return;

    if (pauseTimer) {
      clearTimeout(pauseTimer);
      pauseTimer = null;
    }

    const pageIdx = pages.findIndex((p) => p.id === pageId);
    if (pageIdx !== -1 && pageIdx !== currentPageIdx) {
      currentPageIdx = pageIdx;
      if (currentLayout === 'paged') {
        applyLayoutVisibility();
      } else {
        updateIndicators();
      }
    }

    activeVoicePageId = pageId;
    activeLineIdx = lineIdx;

    if (!line.audio) {
      audioEl.pause();
      isPlaying = false;
      highlightBubble(pageId, lineIdx, true);
      updateVoiceUIForCurrentPage();
      return;
    }

    audioEl.src = line.audio;
    audioEl.muted = isMuted;
    audioEl.volume = voiceVolumeSlider ? Number(voiceVolumeSlider.value) : 0.9;
    isPlaying = true;
    highlightBubble(pageId, lineIdx, true);
    updateVoiceUIForCurrentPage();

    // Preload next line on the same page
    const nextLine = lines[lineIdx + 1];
    if (nextLine && nextLine.audio) {
      preloadEl.src = nextLine.audio;
    }

    audioEl.play().catch(() => {
      isPlaying = false;
      updateVoiceUIForCurrentPage();
    });
  }

  function toggleVoicePlay() {
    const page = pages[currentPageIdx];
    if (!page) return;
    const lines = getPageLines(page.id);
    const playable = getPlayableIndices(lines);

    if (isPlaying) {
      if (pauseTimer) {
        clearTimeout(pauseTimer);
        pauseTimer = null;
      }
      audioEl.pause();
      isPlaying = false;
      updateVoiceUIForCurrentPage();
      return;
    }

    // If current page is silent (e.g. cover or illustration), jump to next voiced page
    if (playable.length === 0) {
      const nextVoicedIdx = findNextVoicedPageIdx(currentPageIdx);
      if (nextVoicedIdx === -1) return;
      const targetPage = pages[nextVoicedIdx];
      const targetPlayable = getPlayableIndices(getPageLines(targetPage.id));
      goToPage(nextVoicedIdx, { preserveVoice: true, skipScroll: true });
      playLine(targetPage.id, targetPlayable[0]);
      return;
    }

    // Resume if paused mid-line on the current page
    if (activeVoicePageId === page.id && activeLineIdx >= 0 && audioEl.src && !audioEl.ended && audioEl.currentTime > 0) {
      isPlaying = true;
      highlightBubble(page.id, activeLineIdx, true);
      updateVoiceUIForCurrentPage();
      audioEl.play().catch(() => {
        isPlaying = false;
        updateVoiceUIForCurrentPage();
      });
      return;
    }

    const startIdx =
      activeVoicePageId === page.id && activeLineIdx >= 0 && lines[activeLineIdx]?.audio
        ? activeLineIdx
        : playable[0];
    playLine(page.id, startIdx);
  }

  function stepVoiceLine(delta) {
    const page = pages[currentPageIdx];
    if (!page) return;
    const lines = getPageLines(page.id);
    if (!lines.length) return;
    const baseIdx = activeVoicePageId === page.id && activeLineIdx >= 0 ? activeLineIdx : -1;
    const nextIdx = Math.max(0, Math.min(lines.length - 1, baseIdx + delta));
    playLine(page.id, nextIdx);
  }

  function setVoiceEnabled(enabled) {
    voiceEnabled = enabled;
    document.body.classList.toggle('voice-disabled', !enabled);
    if (voiceToggleBtn) {
      voiceToggleBtn.classList.toggle('active', enabled);
      voiceToggleBtn.setAttribute('aria-pressed', String(enabled));
    }
    if (voiceBar) {
      voiceBar.classList.toggle('visible', enabled);
    }
    syncLayoutMetrics();
    if (!enabled) {
      stopVoice(true);
    } else {
      updateVoiceUIForCurrentPage();
    }
  }

  function advanceFromPage(fromPageIdx) {
    const nextPageIdx = fromPageIdx + 1;
    if (nextPageIdx >= pages.length) {
      stopVoice(true);
      return;
    }

    const nextPage = pages[nextPageIdx];
    const nextLines = getPageLines(nextPage.id);
    const nextPlayable = getPlayableIndices(nextLines);

    if (nextPlayable.length > 0) {
      goToPage(nextPageIdx, { preserveVoice: true, skipScroll: true });
      playLine(nextPage.id, nextPlayable[0]);
      return;
    }

    // Silent artwork/transition page — scroll to show it briefly, then continue if voiced pages remain
    const upcomingVoiced = findNextVoicedPageIdx(nextPageIdx + 1);
    if (upcomingVoiced !== -1) {
      clearSpeakingHighlights();
      activeVoicePageId = nextPage.id;
      activeLineIdx = -1;
      goToPage(nextPageIdx, { preserveVoice: true });
      pauseTimer = setTimeout(() => {
        pauseTimer = null;
        if (!isPlaying) return;
        advanceFromPage(nextPageIdx);
      }, 1700);
      return;
    }

    stopVoice(true);
  }

  audioEl.addEventListener('ended', () => {
    if (!isPlaying || !activeVoicePageId) return;
    const lines = getPageLines(activeVoicePageId);
    const currentLine = lines[activeLineIdx];
    const delay = (currentLine && currentLine.pauseAfterMs) || 320;

    pauseTimer = setTimeout(() => {
      pauseTimer = null;
      if (!isPlaying) return;

      // Find next playable line on this page
      let nextIdx = activeLineIdx + 1;
      while (nextIdx < lines.length && !lines[nextIdx].audio) {
        nextIdx++;
      }

      if (nextIdx < lines.length) {
        playLine(activeVoicePageId, nextIdx);
        return;
      }

      // Finished page — auto-advance smoothly through silent or voiced pages
      if (autoAdvance) {
        const activeIdx = pages.findIndex((p) => p.id === activeVoicePageId);
        advanceFromPage(activeIdx !== -1 ? activeIdx : currentPageIdx);
        return;
      }

      stopVoice(true);
    }, delay);
  });

  function setRadius(val) {
    radius = val;
    document.documentElement.style.setProperty('--radius', `${val}px`);
    if (radiusValue) radiusValue.textContent = String(val);
  }

  function formatFolio(page, idx) {
    if (page.isCover) return page.label || 'Cover';
    const pageNum = pages.slice(0, idx + 1).filter((p) => !p.isCover).length;
    const padded = String(pageNum).padStart(2, '0');
    return page.width > page.height ? `SPREAD ${padded}` : `P. ${padded}`;
  }

  function updateIndicators() {
    const total = pages.length || 1;
    const current = String(currentPageIdx + 1).padStart(2, '0');
    const totalStr = String(total).padStart(2, '0');
    pageIndicator.textContent = `${current} / ${totalStr}`;
    pagerLabel.textContent = `Page ${currentPageIdx + 1} / ${total}`;
    prevPageBtn.disabled = currentPageIdx <= 0;
    nextPageBtn.disabled = currentPageIdx >= total - 1;

    indexThumbs.forEach((thumb, i) => {
      thumb.classList.toggle('is-current', i === currentPageIdx);
    });
    updateVoiceUIForCurrentPage();
  }

  function openDrawer() {
    indexDrawer.classList.add('open');
    drawerBackdrop.classList.add('open');
    indexDrawer.setAttribute('aria-hidden', 'false');
    indexToggleBtn.setAttribute('aria-expanded', 'true');
    const activeThumb = indexThumbs[currentPageIdx];
    if (activeThumb) {
      activeThumb.scrollIntoView({ block: 'nearest' });
    }
  }

  function closeDrawer() {
    indexDrawer.classList.remove('open');
    drawerBackdrop.classList.remove('open');
    indexDrawer.setAttribute('aria-hidden', 'true');
    indexToggleBtn.setAttribute('aria-expanded', 'false');
  }

  function toggleDrawer() {
    if (indexDrawer.classList.contains('open')) {
      closeDrawer();
    } else {
      openDrawer();
    }
  }

  function buildIndexThumb(page, idx) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'index-thumb';
    if (page.width > page.height) btn.classList.add('is-spread');

    const img = document.createElement('img');
    img.src = page.isCover ? page.color : page.bw;
    img.alt = formatFolio(page, idx);
    img.loading = 'lazy';
    img.decoding = 'async';

    const label = document.createElement('span');
    label.className = 'index-thumb-label';
    label.textContent = formatFolio(page, idx);

    btn.append(img, label);
    btn.addEventListener('click', () => {
      goToPage(idx);
      closeDrawer();
    });

    indexThumbs.push(btn);
    return btn;
  }

  function buildPageCard(page, idx) {
    const card = document.createElement('section');
    const isSpread = page.width > page.height;
    card.className = page.isCover
      ? 'page-card is-cover'
      : `page-card mode-${currentMode}`;
    if (isSpread) card.classList.add('is-spread');
    card.style.aspectRatio = `${page.width} / ${page.height}`;
    card.dataset.index = idx;
    card.dataset.id = page.id;

    const bwImg = document.createElement('img');
    bwImg.className = 'page-bw';
    bwImg.src = page.bw;
    bwImg.alt = page.isCover ? (page.label || 'Cover') : `Page ${idx + 1} (black and white)`;
    bwImg.loading = idx < 4 ? 'eager' : 'lazy';
    bwImg.decoding = 'async';

    const tag = document.createElement('span');
    tag.className = 'page-number-tag';
    tag.textContent = formatFolio(page, idx);

    if (page.isCover) {
      card.append(bwImg, tag);
      return card;
    }

    const colImg = document.createElement('img');
    colImg.className = 'page-color';
    colImg.src = page.color;
    colImg.alt = `Page ${idx + 1} (color)`;
    colImg.loading = idx < 4 ? 'eager' : 'lazy';
    colImg.decoding = 'async';

    const paintCanvas = document.createElement('canvas');
    paintCanvas.className = 'paint-canvas';
    paintCanvas.width = page.width;
    paintCanvas.height = page.height;

    const maskCanvas = document.createElement('canvas');
    maskCanvas.width = page.width;
    maskCanvas.height = page.height;

    const panelOverlay = document.createElement('div');
    panelOverlay.className = 'panel-overlay';

    const revealedPanels = new Set();

    (page.panels || []).forEach((p, pIdx) => {
      const box = document.createElement('div');
      box.className = 'panel-hitbox';
      box.style.left = `${p.x * 100}%`;
      box.style.top = `${p.y * 100}%`;
      box.style.width = `${p.w * 100}%`;
      box.style.height = `${p.h * 100}%`;
      box.dataset.label = p.name;

      box.addEventListener('click', (e) => {
        if (currentMode !== 'panel') return;
        e.stopPropagation();
        if (revealedPanels.has(pIdx)) {
          revealedPanels.delete(pIdx);
          box.classList.remove('revealed');
        } else {
          revealedPanels.add(pIdx);
          box.classList.add('revealed');
          if (voiceEnabled) {
            const pageLines = getPageLines(page.id);
            const panelLineIdx = pageLines.findIndex((l) => l.panelIndex === pIdx && l.audio);
            if (panelLineIdx !== -1) {
              playLine(page.id, panelLineIdx);
            }
          }
        }
        renderRevealedPanels(page.id);
      });

      panelOverlay.appendChild(box);
    });

    const bubbleOverlay = document.createElement('div');
    bubbleOverlay.className = 'bubble-overlay';
    const bubbleEls = [];
    const pageLines = getPageLines(page.id);

    pageLines.forEach((line, lIdx) => {
      if (!line.bbox) return;
      const charInfo = getCharacterInfo(line.speaker);
      const bEl = document.createElement('div');
      bEl.className = line.audio ? 'bubble-hitbox has-audio' : 'bubble-hitbox no-audio';
      bEl.style.left = `${line.bbox.x * 100}%`;
      bEl.style.top = `${line.bbox.y * 100}%`;
      bEl.style.width = `${line.bbox.w * 100}%`;
      bEl.style.height = `${line.bbox.h * 100}%`;
      bEl.style.setProperty('--speaker-color', charInfo.color);
      bEl.dataset.speakerLabel = line.audio ? charInfo.displayName : `${charInfo.displayName} (no audio)`;
      bEl.title = `${charInfo.displayName}: ${line.text}`;

      let downX = 0;
      let downY = 0;
      bEl.addEventListener('pointerdown', (e) => {
        downX = e.clientX;
        downY = e.clientY;
      });
      bEl.addEventListener('click', (e) => {
        if (!voiceEnabled) return;
        // Avoid triggering click if user was dragging a Nen Paint brush stroke
        if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return;
        e.stopPropagation();
        currentPageIdx = idx;
        updateIndicators();
        playLine(page.id, lIdx);
      });

      bubbleOverlay.appendChild(bEl);
      bubbleEls[lIdx] = bEl;
    });

    card.append(bwImg, colImg, paintCanvas, panelOverlay, bubbleOverlay, tag);

    let rafId = null;
    let lastClientX = 0;
    let lastClientY = 0;
    let lastPaintX = null;
    let lastPaintY = null;

    function applyPointerUpdate() {
      rafId = null;
      const rect = card.getBoundingClientRect();
      const x = lastClientX - rect.left;
      const y = lastClientY - rect.top;

      card.style.setProperty('--mx', `${x}px`);
      card.style.setProperty('--my', `${y}px`);

      if (currentMode === 'paint') {
        const scaleX = page.width / rect.width;
        const scaleY = page.height / rect.height;
        const px = x * scaleX;
        const py = y * scaleY;
        const pr = radius * scaleX;
        paintStroke(page.id, lastPaintX, lastPaintY, px, py, pr);
        lastPaintX = px;
        lastPaintY = py;
      }
    }

    card.addEventListener('pointerenter', () => {
      lastPaintX = null;
      lastPaintY = null;
      if (currentMode === 'aura' || currentMode === 'paint') {
        if (currentMode === 'aura') card.classList.add('is-hovering');
        cursorRing.classList.add('visible');
      }
    });

    card.addEventListener('pointerleave', () => {
      lastPaintX = null;
      lastPaintY = null;
      card.classList.remove('is-hovering');
      cursorRing.classList.remove('visible');
    });

    card.addEventListener('pointermove', (e) => {
      lastClientX = e.clientX;
      lastClientY = e.clientY;
      cursorRing.style.left = `${e.clientX}px`;
      cursorRing.style.top = `${e.clientY}px`;

      if (currentMode === 'aura') {
        card.classList.add('is-hovering');
        cursorRing.classList.add('visible');
      } else if (currentMode === 'paint') {
        cursorRing.classList.add('visible');
      }

      if (!rafId) {
        rafId = requestAnimationFrame(applyPointerUpdate);
      }
    });

    pageStates.set(page.id, {
      page,
      card,
      colImg,
      paintCanvas,
      maskCanvas,
      panelOverlay,
      revealedPanels,
      bubbleEls,
    });

    return card;
  }

  function stampMask(mCtx, cx, cy, r) {
    const grad = mCtx.createRadialGradient(cx, cy, r * 0.35, cx, cy, r);
    grad.addColorStop(0, 'rgba(0,0,0,1)');
    grad.addColorStop(0.7, 'rgba(0,0,0,0.65)');
    grad.addColorStop(1, 'rgba(0,0,0,0)');

    mCtx.fillStyle = grad;
    mCtx.beginPath();
    mCtx.arc(cx, cy, r, 0, Math.PI * 2);
    mCtx.fill();
  }

  function paintStroke(pageId, x1, y1, x2, y2, r) {
    const state = pageStates.get(pageId);
    if (!state || !state.colImg.complete || state.colImg.naturalWidth === 0) return;

    const { maskCanvas, paintCanvas, colImg, page } = state;
    const mCtx = maskCanvas.getContext('2d');
    const pCtx = paintCanvas.getContext('2d');

    if (x1 === null || y1 === null) {
      stampMask(mCtx, x2, y2, r);
      x1 = x2;
      y1 = y2;
    } else {
      const dx = x2 - x1;
      const dy = y2 - y1;
      const dist = Math.hypot(dx, dy);
      const step = Math.max(8, r * 0.22);
      const steps = Math.max(1, Math.ceil(dist / step));
      for (let i = 1; i <= steps; i++) {
        const t = i / steps;
        stampMask(mCtx, x1 + dx * t, y1 + dy * t, r);
      }
    }

    const minX = Math.max(0, Math.floor(Math.min(x1, x2) - r));
    const minY = Math.max(0, Math.floor(Math.min(y1, y2) - r));
    const maxX = Math.min(page.width, Math.ceil(Math.max(x1, x2) + r));
    const maxY = Math.min(page.height, Math.ceil(Math.max(y1, y2) + r));
    const w = maxX - minX;
    const h = maxY - minY;
    if (w <= 0 || h <= 0) return;

    pCtx.save();
    pCtx.clearRect(minX, minY, w, h);
    pCtx.drawImage(maskCanvas, minX, minY, w, h, minX, minY, w, h);
    pCtx.globalCompositeOperation = 'source-in';
    pCtx.drawImage(colImg, minX, minY, w, h, minX, minY, w, h);
    pCtx.restore();
  }

  function renderRevealedPanels(pageId) {
    const state = pageStates.get(pageId);
    if (!state || !state.colImg.complete || state.colImg.naturalWidth === 0) return;

    const { paintCanvas, colImg, page, revealedPanels } = state;
    const pCtx = paintCanvas.getContext('2d');
    pCtx.clearRect(0, 0, page.width, page.height);

    if (revealedPanels.size === 0) return;

    pCtx.save();
    pCtx.beginPath();
    revealedPanels.forEach((idx) => {
      const p = page.panels[idx];
      if (!p) return;
      pCtx.rect(p.x * page.width, p.y * page.height, p.w * page.width, p.h * page.height);
    });
    pCtx.clip();
    pCtx.drawImage(colImg, 0, 0, page.width, page.height);
    pCtx.restore();
  }

  function resetAllPages() {
    pageStates.forEach((state) => {
      const { paintCanvas, maskCanvas, page, revealedPanels, panelOverlay } = state;
      paintCanvas.getContext('2d').clearRect(0, 0, page.width, page.height);
      maskCanvas.getContext('2d').clearRect(0, 0, page.width, page.height);
      revealedPanels.clear();
      panelOverlay.querySelectorAll('.panel-hitbox').forEach((el) => el.classList.remove('revealed'));
    });
  }

  function setMode(mode) {
    currentMode = mode;
    document.querySelectorAll('[data-mode]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.mode === mode);
    });

    const usesRadius = mode === 'aura' || mode === 'paint';
    brushControl.classList.toggle('is-disabled', !usesRadius);
    cursorRing.classList.remove('visible');

    pageStates.forEach((state) => {
      state.card.classList.remove('mode-aura', 'mode-paint', 'mode-panel', 'mode-color', 'is-hovering');
      state.card.classList.add(`mode-${mode}`);
      if (mode === 'panel') {
        renderRevealedPanels(state.page.id);
      } else if (mode === 'aura' || mode === 'color') {
        const { paintCanvas, page } = state;
        paintCanvas.getContext('2d').clearRect(0, 0, page.width, page.height);
      }
    });
  }

  function setLayout(layout) {
    currentLayout = layout;
    document.querySelectorAll('[data-layout]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.layout === layout);
    });
    readerEl.classList.toggle('paged', layout === 'paged');
    pagerBar.classList.toggle('visible', layout === 'paged');
    document.body.classList.toggle('is-paged', layout === 'paged');
    applyLayoutVisibility();
    syncLayoutMetrics();
  }

  function applyLayoutVisibility() {
    const cards = readerEl.querySelectorAll('.page-card');
    cards.forEach((card, idx) => {
      if (currentLayout === 'paged') {
        card.style.display = idx === currentPageIdx ? 'block' : 'none';
      } else {
        card.style.display = 'block';
      }
    });
    updateIndicators();
  }

  function goToPage(idx, opts = {}) {
    if (idx < 0 || idx >= pages.length) return;
    if (!opts.preserveVoice && activeVoicePageId && pages[idx].id !== activeVoicePageId) {
      stopVoice(true);
    }
    currentPageIdx = idx;
    if (currentLayout === 'paged') {
      applyLayoutVisibility();
      if (!opts.skipScroll) window.scrollTo({ top: 0, behavior: 'instant' });
    } else {
      updateIndicators();
      if (!opts.skipScroll) {
        autoScrollLockUntil = Date.now() + 900;
        const target = readerEl.querySelector(`.page-card[data-index="${idx}"]`);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    }
  }

  if (!pages.length) {
    readerEl.innerHTML = '<p style="color:#8b909d;margin-top:4rem;">No pages found in assets/pages_manifest.js.</p>';
    return;
  }

  const fragment = document.createDocumentFragment();
  const thumbFragment = document.createDocumentFragment();
  pages.forEach((page, idx) => {
    fragment.appendChild(buildPageCard(page, idx));
    thumbFragment.appendChild(buildIndexThumb(page, idx));
  });
  readerEl.appendChild(fragment);
  indexGrid.appendChild(thumbFragment);

  const observer = new IntersectionObserver(
    (entries) => {
      if (currentLayout !== 'scroll') return;
      if (isPlaying || Date.now() < autoScrollLockUntil) return;
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          currentPageIdx = Number(entry.target.dataset.index);
          updateIndicators();
        }
      });
    },
    { threshold: 0.4 }
  );
  readerEl.querySelectorAll('.page-card').forEach((card) => observer.observe(card));

  document.querySelectorAll('[data-mode]').forEach((btn) => {
    btn.addEventListener('click', () => setMode(btn.dataset.mode));
  });

  document.querySelectorAll('[data-layout]').forEach((btn) => {
    btn.addEventListener('click', () => setLayout(btn.dataset.layout));
  });

  radiusSlider.addEventListener('input', (e) => setRadius(Number(e.target.value)));
  resetBtn.addEventListener('click', resetAllPages);
  prevPageBtn.addEventListener('click', () => goToPage(currentPageIdx - 1));
  nextPageBtn.addEventListener('click', () => goToPage(currentPageIdx + 1));

  indexToggleBtn.addEventListener('click', toggleDrawer);
  pageJumpBtn.addEventListener('click', openDrawer);
  indexCloseBtn.addEventListener('click', closeDrawer);
  drawerBackdrop.addEventListener('click', closeDrawer);

  if (uiRestoreBtn) {
    uiRestoreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      setUiHidden(false);
    });
  }

  // Tap/click on page toggles YouTube-style immersive UI (except in panel/paint drag or bubble clicks)
  let readerDownX = 0;
  let readerDownY = 0;
  readerEl.addEventListener('pointerdown', (e) => {
    readerDownX = e.clientX;
    readerDownY = e.clientY;
  });
  readerEl.addEventListener('click', (e) => {
    if (Math.hypot(e.clientX - readerDownX, e.clientY - readerDownY) > 8) return;
    if (e.target.closest('.bubble-hitbox, .panel-hitbox, button, input, a')) return;
    if (currentMode === 'panel' || currentMode === 'paint') return;
    setUiHidden(!uiHidden);
  });

  if (bgmToggleBtn) {
    bgmToggleBtn.addEventListener('click', () => setBgmEnabled(!bgmEnabled));
  }
  if (voiceToggleBtn) {
    voiceToggleBtn.addEventListener('click', () => setVoiceEnabled(!voiceEnabled));
  }
  if (voicePlayBtn) {
    voicePlayBtn.addEventListener('click', toggleVoicePlay);
  }
  if (voicePrevBtn) {
    voicePrevBtn.addEventListener('click', () => stepVoiceLine(-1));
  }
  if (voiceNextBtn) {
    voiceNextBtn.addEventListener('click', () => stepVoiceLine(1));
  }
  if (voiceAutoBtn) {
    voiceAutoBtn.addEventListener('click', () => {
      autoAdvance = !autoAdvance;
      voiceAutoBtn.classList.toggle('active', autoAdvance);
      voiceAutoBtn.setAttribute('aria-pressed', String(autoAdvance));
    });
  }
  if (voiceMuteBtn) {
    voiceMuteBtn.addEventListener('click', () => {
      isMuted = !isMuted;
      audioEl.muted = isMuted;
      voiceMuteBtn.textContent = isMuted ? '🔇' : '🔊';
    });
  }
  if (voiceVolumeSlider) {
    voiceVolumeSlider.addEventListener('input', (e) => {
      audioEl.volume = Number(e.target.value);
      if (audioEl.volume > 0 && isMuted) {
        isMuted = false;
        audioEl.muted = false;
        if (voiceMuteBtn) voiceMuteBtn.textContent = '🔊';
      }
    });
  }

  document.addEventListener('keydown', (e) => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
    if (e.key === 'Escape') {
      if (indexDrawer.classList.contains('open')) {
        closeDrawer();
      } else if (uiHidden) {
        setUiHidden(false);
      }
    } else if (e.key === 'h' || e.key === 'H') {
      setUiHidden(!uiHidden);
    } else if (e.key === ' ' && voiceEnabled) {
      e.preventDefault();
      toggleVoicePlay();
    } else if (e.key === 'b' || e.key === 'B') {
      setBgmEnabled(!bgmEnabled);
    } else if (e.key === 'v' || e.key === 'V') {
      setVoiceEnabled(!voiceEnabled);
    } else if ((e.key === 'm' || e.key === 'M') && voiceEnabled && voiceMuteBtn) {
      voiceMuteBtn.click();
    } else if (e.key === 'i' || e.key === 'I') {
      toggleDrawer();
    } else if (e.key === 'r' || e.key === 'R') {
      resetAllPages();
    } else if (e.key === 'ArrowRight' || e.key === 'j' || e.key === 'J') {
      goToPage(currentPageIdx + 1);
    } else if (e.key === 'ArrowLeft' || e.key === 'k' || e.key === 'K') {
      goToPage(currentPageIdx - 1);
    }
  });

  setRadius(radius);
  updateIndicators();
  requestAnimationFrame(syncLayoutMetrics);
})();
