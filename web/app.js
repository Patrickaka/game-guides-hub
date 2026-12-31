(() => {
  const state = {
    games: [],
    currentGameId: null,
    currentStageId: null,
    currentStageData: null,
    currentDossierSection: null,
    dossierCache: {},
    activeFloorMapIdx: 0,
    homeFilter: 'all',
    homePlatform: 'all',
    homeStatus: 'all',
    homeDossierOnly: false,
    homeSort: 'recent',
    homeSearch: '',
    ambientResetTimer: null,
    ambientToken: 0,
    ambientSceneUrl: '',
    ambientKey: '',
    paletteCache: new Map(),
    flushTimer: null,
    pollTimer: null,
    activeMapIdx: 0,
    companion: {
      gameId: '',
      tab: '',
      quizMonth: 'all',
      quizExamOnly: false,
      quizSearch: '',
      slFilter: 'all',
      abTrophyFilter: 'all',
      abTrophySearch: '',
      dqFilter: 'all',
      dqSearch: '',
      ykFilter: 'all',
      ykSearch: '',
      n3Filter: 'all',
      n3Search: '',
    },
    isOffline: typeof navigator !== 'undefined' && navigator.onLine === false,
    offlineBusy: false,
    offlineFlushing: false,
    offlineFlushQueued: false,
    mobileOffline: { hasDownloaded: false, deviceCount: 0, gameIds: [], updatedAt: 0 },
    librarySummary: null,
    library: {
      loaded: false,
      games: [],
      syncState: {},
      config: null,
      stats: null,
      syncingProviders: new Set(),
      platformFilter: 'all',
      statusFilter: 'all',
      sourceFilter: 'all',
      sort: 'recent',
      search: '',
      showHidden: false,
      activeCfgTab: 'steam',
      aiProviderDrafts: null,
      aiModelsCache: { gemini: null, openai: null },
      aiModelsReqSeq: { gemini: 0, openai: 0 },
      visibleLimit: 24,
      pageSize: 24,
      viewMode: localStorage.getItem('guide_lib_view') === 'compact' ? 'compact' : 'grid',
      psSubView: 'owned',
      psLangFilter: 'all',
      psLangSync: null,
      psLangPollTimer: null,
      psLangSyncRequested: new Set(),
      detailLangLoading: false,
      detailLangReqSeq: 0,
      psPlus: {
        locale: localStorage.getItem('guide_ps_plus_locale') || 'zh-hans-hk',
        loading: false,
        loadingLocale: '',
        error: '',
        data: null,
        tier: 'all',
        device: 'all',
        ownership: 'all',
        language: 'all',
        genre: 'all',
        search: '',
        sort: 'added',
        visibleLimit: 24,
        pageSize: 24,
        reqSeq: 0,
        langSync: null,
        langPollTimer: null,
        langSyncRequested: new Set(),
      },
      detailGameId: null,
      detailGame: null,
      detailAwards: null,
      detailDossier: null,
      detailLoading: false,
      detailDossierLoading: false,
      detailTranslatingDossier: false,
      detailTranslatingAwards: false,
      detailFilter: 'all',
      detailGrade: 'all',
      detailGroup: 'all',
      detailSort: 'default',
      detailSearch: '',
      detailShowHidden: false,
      detailLimit: 30,
      revealedIds: new Set(),
    },
  };

  const $ = (id) => document.getElementById(id);

  // Theme management
  function initTheme() {
    const saved = localStorage.getItem('guide_theme');
    const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    const theme = saved || (prefersDark ? 'dark' : 'light');
    document.documentElement.setAttribute('data-theme', theme);
  }
  function toggleTheme() {
    const cur = document.documentElement.getAttribute('data-theme');
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('guide_theme', next);
  }

  // Sync pill indicator & Offline Pack Persistence (iPhone / iPad PWA Airplane Mode)
  const OFFLINE_CACHE_NAME = 'guide-offline-v1';
  const LS_OUTBOX = 'guide_offline_outbox_v1';
  const LS_OFFLINE_META = 'guide_offline_meta_v1';
  const LS_BOOTSTRAP_CACHE = 'guide_offline_bootstrap_v1';
  const LS_OFFLINE_DEVICE_ID = 'guide_offline_device_id_v1';
  const LS_MOBILE_OFFLINE_REPORTED = 'guide_mobile_offline_reported_v1';

  function readJsonLS(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return fallback;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' ? parsed : fallback;
    } catch (_) {
      return fallback;
    }
  }

  function writeJsonLS(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (_) {}
  }

  function getOfflineOutbox() {
    return readJsonLS(LS_OUTBOX, {});
  }

  function saveOfflineOutbox(outbox) {
    writeJsonLS(LS_OUTBOX, outbox || {});
  }

  function getOfflineMeta() {
    const meta = readJsonLS(LS_OFFLINE_META, { shellCachedAt: 0, shellBytes: 0, games: {} });
    if (!meta.games || typeof meta.games !== 'object') meta.games = {};
    return meta;
  }

  function saveOfflineMeta(meta) {
    writeJsonLS(LS_OFFLINE_META, meta);
  }

  function isMobileClient() {
    if (typeof navigator === 'undefined') return false;
    if (navigator.userAgentData && navigator.userAgentData.mobile === true) return true;
    const ua = String(navigator.userAgent || '');
    if (/iPhone|iPad|iPod|Android|Mobile|HarmonyOS|Silk|Kindle/i.test(ua)) return true;
    if (navigator.platform === 'MacIntel' && Number(navigator.maxTouchPoints) > 1) return true;
    return false;
  }

  function getOrCreateOfflineDeviceId() {
    try {
      const existing = localStorage.getItem(LS_OFFLINE_DEVICE_ID);
      if (existing && /^[a-zA-Z0-9_-]{8,64}$/.test(existing)) return existing;
      const generated = (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function')
        ? `m_${crypto.randomUUID().replace(/-/g, '')}`
        : `m_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 14)}`;
      localStorage.setItem(LS_OFFLINE_DEVICE_ID, generated);
      return generated;
    } catch (_) {
      return '';
    }
  }

  let mobileOfflineReportSeq = 0;
  let mobileOfflineReportCtrl = null;

  function getLocalCachedGameIds() {
    const meta = getOfflineMeta();
    if (!meta.shellCachedAt || !meta.games || typeof meta.games !== 'object') return [];
    const activeIds = new Set((state.games || []).map((g) => g && g.id).filter(Boolean));
    return Object.entries(meta.games)
      .filter(([gid, entry]) => entry && entry.cachedAt && (!activeIds.size || activeIds.has(gid)))
      .map(([gid]) => gid)
      .sort();
  }

  function hasMobileOfflinePack() {
    return !!(state.mobileOffline && state.mobileOffline.hasDownloaded);
  }

  // PC 端打开且服务端未记录任何移动端离线包时，不展示「离线有更新」提醒
  function shouldSuppressOfflineStale() {
    return !isMobileClient() && !hasMobileOfflinePack();
  }

  async function reportMobileOfflineStatus(hasPack, gameIds = []) {
    if (!isMobileClient()) return;
    const offlineNow = state.isOffline || (typeof navigator !== 'undefined' && navigator.onLine === false);
    if (offlineNow) return;
    const deviceId = getOrCreateOfflineDeviceId();
    if (!deviceId) return;
    const ids = hasPack ? Array.from(new Set((gameIds || []).filter(Boolean))).sort() : [];
    if (hasPack && !ids.length) return;
    const seq = ++mobileOfflineReportSeq;
    if (mobileOfflineReportCtrl) {
      mobileOfflineReportCtrl.abort();
      mobileOfflineReportCtrl = null;
    }
    const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
    mobileOfflineReportCtrl = ctrl;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), 2000) : null;
    try {
      const res = await fetch('/api/offline/mobile-status', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ deviceId, hasPack: !!hasPack, gameIds: ids }),
        ...(ctrl ? { signal: ctrl.signal } : {}),
      });
      if (seq !== mobileOfflineReportSeq || !res.ok) return;
      const data = await res.json();
      if (seq !== mobileOfflineReportSeq) return;
      if (data && data.mobileOffline && typeof data.mobileOffline === 'object') {
        state.mobileOffline = data.mobileOffline;
      }
      try {
        if (hasPack) {
          localStorage.setItem(LS_MOBILE_OFFLINE_REPORTED, JSON.stringify(ids));
        } else {
          localStorage.removeItem(LS_MOBILE_OFFLINE_REPORTED);
        }
      } catch (_) {}
    } catch (_) {
    } finally {
      if (timer) clearTimeout(timer);
      if (mobileOfflineReportCtrl === ctrl) mobileOfflineReportCtrl = null;
    }
  }

  function getTotalPendingCount() {
    const outbox = getOfflineOutbox();
    let total = 0;
    Object.values(outbox).forEach((entry) => {
      if (entry && entry.items && typeof entry.items === 'object') {
        total += Object.keys(entry.items).length;
      }
    });
    return total;
  }

  function hasPendingOutbox() {
    const outbox = getOfflineOutbox();
    return Object.values(outbox).some((entry) => {
      if (!entry || typeof entry !== 'object') return false;
      const itemCount = entry.items ? Object.keys(entry.items).length : 0;
      return itemCount > 0 || !!entry.lastStage;
    });
  }

  function applyOfflineOverlay(game) {
    if (!game) return;
    const entry = getOfflineOutbox()[game.id];
    if (!entry) return;
    if (!game.checked) game.checked = {};
    if (entry.items && typeof entry.items === 'object') {
      Object.entries(entry.items).forEach(([id, checked]) => {
        if (checked) game.checked[id] = true;
        else delete game.checked[id];
      });
    }
    if (entry.lastStage) {
      game.lastStage = entry.lastStage;
    }
    if (state.isOffline && entry.updatedAt && entry.updatedAt > (game.lastUpdated || 0)) {
      game.lastUpdated = entry.updatedAt;
    }
  }

  function computeGameOfflineFingerprint(game) {
    if (!game) return '';
    const coverH = (game.cover && game.cover.hash) || '';
    const stageParts = (game.publishedStages || []).map((st) => {
      const mHashes = (st.maps || []).map((m) => `${m.file || ''}:${m.hash || ''}`).join(',');
      const fmHashes = (st.floorMaps || []).map((fm) => `${fm.file || ''}:${fm.hash || ''}`).join(',');
      return `${st.id}:${(st.itemIds || []).length}:${mHashes}${fmHashes ? `;fm:${fmHashes}` : ''}`;
    });
    const dInfo = game.dossierInfo;
    const dPart = dInfo
      ? `|d:${dInfo.hash || ''}:${(dInfo.media || []).map((m) => `${m.file || ''}:${m.hash || ''}`).join(',')}`
      : '';
    return `c:${coverH}|${stageParts.join('|')}${dPart}`;
  }

  function getGameOfflineStatus(game) {
    if (!game) return { status: 'none', entry: null };
    const meta = getOfflineMeta();
    const entry = meta.games[game.id] || null;
    if (!entry || !entry.cachedAt || !meta.shellCachedAt) {
      return { status: 'none', entry: null };
    }
    const curFp = computeGameOfflineFingerprint(game);
    if (entry.fingerprint && curFp && entry.fingerprint !== curFp) {
      return { status: 'stale', entry };
    }
    return { status: 'ready', entry };
  }

  function getOfflineReadyCounts() {
    const games = state.games || [];
    let ready = 0;
    let stale = 0;
    let bytes = getOfflineMeta().shellBytes || 0;
    games.forEach((g) => {
      const st = getGameOfflineStatus(g);
      if (st.status === 'ready') {
        ready++;
        bytes += (st.entry && st.entry.bytes) || 0;
      } else if (st.status === 'stale') {
        stale++;
        bytes += (st.entry && st.entry.bytes) || 0;
      }
    });
    return { total: games.length, ready, stale, bytes };
  }

  function formatBytesShort(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return '0 KB';
    if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  function saveBootstrapSnapshotLocal() {
    if (!state.games || !state.games.length) return;
    writeJsonLS(LS_BOOTSTRAP_CACHE, {
      games: state.games,
      librarySummary: state.librarySummary || null,
      mobileOffline: state.mobileOffline || null,
      savedAt: Date.now(),
    });
  }

  function setSyncPill(mode, text) {
    const el = $('sync-pill');
    if (!el) return;
    el.className = 'sync-pill' + (mode ? ' ' + mode : '');
    el.textContent = text;
  }

  function refreshSyncPill() {
    const pending = getTotalPendingCount();
    const offlineNow = state.isOffline || (typeof navigator !== 'undefined' && navigator.onLine === false);
    if (state.offlineFlushing) {
      setSyncPill('syncing', pending > 0 ? `正在同步 ${pending} 项...` : '同步中...');
      return;
    }
    if (offlineNow) {
      setSyncPill('offline', pending > 0 ? `离线 · 待同步 ${pending} 项` : '离线阅读模式');
      return;
    }
    if (pending > 0) {
      setSyncPill('error', `待同步 ${pending} 项`);
      return;
    }
    const counts = getOfflineReadyCounts();
    setSyncPill('', counts.ready > 0 ? '已云端同步 · 离线就绪' : '已云端同步');
  }

  async function ensureServiceWorker() {
    if (!('serviceWorker' in navigator)) return null;
    try {
      const reg = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
      return reg;
    } catch (_) {
      return null;
    }
  }

  async function apiFetch(url, opts = {}) {
    const res = await fetch(url, {
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
      ...opts,
    });
    if (res.status === 401) {
      window.location.replace('/login');
      throw new Error('unauthorized');
    }
    return res;
  }

  function getGame(gid) {
    return state.games.find((g) => g.id === gid) || null;
  }

  // Versioned asset URLs & background image preloading
  const preloadedImageUrls = new Set();

  function mapAssetUrl(gameId, mapObj) {
    const base = `/content/${encodeURIComponent(gameId)}/assets/${encodeURIComponent(mapObj.file)}`;
    return mapObj.hash ? `${base}?v=${encodeURIComponent(mapObj.hash)}` : base;
  }

  function mediaAssetUrl(gameId, item) {
    if (!item || !item.file) return '';
    const base = `/content/${encodeURIComponent(gameId)}/media/${encodeURIComponent(item.file)}`;
    return item.hash ? `${base}?v=${encodeURIComponent(item.hash)}` : base;
  }

  function mapVideoUrl(gameId, mapObj) {
    if (!mapObj || !mapObj.video) return '';
    const base = `/content/${encodeURIComponent(gameId)}/assets/${encodeURIComponent(mapObj.video)}`;
    return mapObj.videoHash ? `${base}?v=${encodeURIComponent(mapObj.videoHash)}` : base;
  }

  function canAutoPlayAmbientVideo() {
    if (window.innerWidth < 768) return false;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false;
    if (navigator.connection && navigator.connection.saveData) return false;
    return true;
  }

  function initHeroAmbientVideo() {
    const vid = $('hero-art-video');
    if (!vid) return;
    if (!canAutoPlayAmbientVideo()) {
      vid.pause();
      vid.classList.remove('is-playing');
      return;
    }
    const src = vid.getAttribute('data-src');
    if (!src) return;
    if (!vid.getAttribute('src')) {
      vid.src = src;
    }
    const playNow = () => {
      vid.play().then(() => vid.classList.add('is-playing')).catch(() => {});
    };
    if (vid.readyState >= 2) {
      playNow();
    } else {
      vid.addEventListener('canplay', playNow, { once: true });
    }
  }

  function preloadImage(url) {
    if (!url || preloadedImageUrls.has(url)) return;
    preloadedImageUrls.add(url);
    const img = new Image();
    img.decoding = 'async';
    img.src = url;
  }

  function preloadStageMaps(gameId, maps) {
    (maps || []).forEach((m) => {
      if (m && m.file) preloadImage(mapAssetUrl(gameId, m));
    });
  }

  function scheduleBackgroundPreload(game) {
    if (!game || !game.publishedStages) return;
    if (navigator.connection && navigator.connection.saveData) return;
    const run = () => {
      game.publishedStages.forEach((st) => {
        preloadStageMaps(game.id, st.maps);
      });
    };
    if (typeof window.requestIdleCallback === 'function') {
      window.requestIdleCallback(run, { timeout: 2500 });
    } else {
      setTimeout(run, 1200);
    }
  }

  function isVersioned(game) {
    return !!(game && game.meta && game.meta.mode === 'versioned');
  }

  function getCurrentVersionObj(game) {
    const vers = (game && game.meta && game.meta.versions) || [];
    return vers.find((v) => v.status === 'current') || vers[0] || null;
  }

  function getStageVersionId(game, stageId) {
    if (!game || !stageId) return null;
    const planEntry = (game.meta.stagePlan || []).find((e) => e.id === stageId);
    if (planEntry && planEntry.version) return planEntry.version;
    const pub = (game.publishedStages || []).find((s) => s.id === stageId);
    if (pub && pub.version) return pub.version;
    return null;
  }

  function getActiveVersionId(game) {
    if (!isVersioned(game)) return null;
    if (state.currentStageData && state.currentStageData.version) return state.currentStageData.version;
    const byId = getStageVersionId(game, state.currentStageId);
    if (byId) return byId;
    const cur = getCurrentVersionObj(game);
    return cur ? cur.id : null;
  }

  function buildItemVersionMap(game) {
    const map = {};
    (game.publishedStages || []).forEach((st) => {
      const ver = st.version || getStageVersionId(game, st.id) || '';
      (st.itemIds || []).forEach((id) => { map[id] = ver; });
    });
    return map;
  }

  function computeMetrics(game, versionId = null) {
    const allDefs = game.meta.metrics || [];
    const defs = versionId
      ? allDefs.filter((m) => !m.version || m.version === versionId)
      : allDefs;
    const counts = {};
    defs.forEach((m) => { counts[m.key] = m.base || 0; });
    const checked = game.checked || {};
    const hasScopedMetrics = defs.some((m) => !!m.version);
    const itemVerMap = hasScopedMetrics ? buildItemVersionMap(game) : null;
    const defByKey = {};
    defs.forEach((m) => { defByKey[m.key] = m; });

    (game.allChecklist || []).forEach((item) => {
      if (!checked[item.id] || !item.metric) return;
      const mDef = defByKey[item.metric];
      if (!mDef) return;
      if (mDef.version && itemVerMap && itemVerMap[item.id] !== mDef.version) return;
      counts[item.metric] = (counts[item.metric] || 0) + (item.metricValue || 1);
    });
    return defs.map((m) => {
      let val = counts[m.key] || 0;
      if (m.compute === 'maxHearts') {
        const containers = counts.bossHearts || 0;
        const pieces = counts.heartPieces || 0;
        val = (m.base || 3) + containers + Math.floor(pieces / 4);
      }
      return { ...m, current: val };
    });
  }

  function computeGameCompletion(game, versionId = null) {
    const checked = game.checked || {};
    if (versionId) {
      let total = 0;
      let done = 0;
      (game.publishedStages || []).forEach((st) => {
        const stVer = st.version || getStageVersionId(game, st.id);
        if (stVer !== versionId) return;
        (st.itemIds || []).forEach((id) => {
          total++;
          if (checked[id]) done++;
        });
      });
      return { done, total, pct: total ? Math.round((done / total) * 100) : 0 };
    }
    const total = (game.allChecklist || []).length;
    let done = 0;
    (game.allChecklist || []).forEach((it) => { if (checked[it.id]) done++; });
    return { done, total, pct: total ? Math.round((done / total) * 100) : 0 };
  }

  // Minimal safe Markdown renderer with inline [[check:id]] support
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function renderInline(text, checklistMap, checkedMap) {
    let html = escapeHtml(text);
    // [[check:item_id]] inline checkbox
    html = html.replace(/\[\[check:([a-zA-Z0-9_.:-]+)\]\]/g, (_, id) => {
      const item = checklistMap[id];
      if (!item) return '';
      const isChecked = !!checkedMap[id];
      return `<label class="inline-check${isChecked ? ' checked' : ''}" data-sync-id="${escapeHtml(id)}"><input type="checkbox" data-check-id="${escapeHtml(id)}"${isChecked ? ' checked' : ''} /><span>${escapeHtml(item.label)}</span></label>`;
    });
    // [[copy:CODE]] clickable copyable redeem code chip
    html = html.replace(/\[\[copy:([^\]]+)\]\]/g, (_, rawCode) => {
      const code = rawCode.trim();
      return `<button type="button" class="copy-code" data-copy="${code}" title="点击复制"><code>${code}</code><span class="copy-tag">复制</span></button>`;
    });
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    return html;
  }

  function parseList(lines, startIdx, checklistMap, checkedMap) {
    const first = lines[startIdx];
    const ulFirst = first.match(/^(\s*)[-*]\s+(.*)$/);
    const olFirst = ulFirst ? null : first.match(/^(\s*)(\d+)\.\s+(.*)$/);
    if (!ulFirst && !olFirst) return { html: '', nextIdx: startIdx };

    const isUl = !!ulFirst;
    const tag = isUl ? 'ul' : 'ol';
    const startNum = isUl ? 1 : parseInt(olFirst[2], 10);
    const baseIndent = (ulFirst || olFirst)[1].length;
    const itemRe = isUl ? /^(\s*)[-*]\s+(.*)$/ : /^(\s*)\d+\.\s+(.*)$/;
    const anyListRe = /^(\s*)(?:[-*]|\d+\.)\s+/;

    const items = [];
    let i = startIdx;

    while (i < lines.length) {
      const m = lines[i].match(itemRe);
      if (!m || m[1].length !== baseIndent) break;

      let itemHtml = renderInline(m[2], checklistMap, checkedMap);
      i++;

      while (i < lines.length) {
        const next = lines[i];
        if (!next.trim()) break;
        const lm = next.match(anyListRe);
        if (lm) {
          if (lm[1].length > baseIndent) {
            const nested = parseList(lines, i, checklistMap, checkedMap);
            itemHtml += nested.html;
            i = nested.nextIdx;
            continue;
          }
          break;
        }
        const nextIndent = next.match(/^(\s*)/)[1].length;
        if (
          nextIndent > baseIndent &&
          !/^\s*(#{2,4})\s+/.test(next) &&
          !next.trim().startsWith('>') &&
          !/^---+$/.test(next.trim())
        ) {
          itemHtml += `<br />${renderInline(next.trim(), checklistMap, checkedMap)}`;
          i++;
          continue;
        }
        break;
      }

      items.push(`<li>${itemHtml}</li>`);
    }

    const startAttr = !isUl && startNum > 1 ? ` start="${startNum}"` : '';
    return { html: `<${tag}${startAttr}>${items.join('')}</${tag}>`, nextIdx: i };
  }

  function renderMarkdown(md, checklistMap, checkedMap) {
    const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i++; continue; }

      // Headings
      const hm = line.match(/^(#{2,4})\s+(.*)$/);
      if (hm) {
        const level = hm[1].length;
        out.push(`<h${level}>${renderInline(hm[2].trim(), checklistMap, checkedMap)}</h${level}>`);
        i++;
        continue;
      }

      // Horizontal rule
      if (/^---+$/.test(line.trim())) {
        out.push('<hr />');
        i++;
        continue;
      }

      // Blockquote
      if (line.startsWith('>')) {
        const qLines = [];
        while (i < lines.length && lines[i].startsWith('>')) {
          qLines.push(lines[i].replace(/^>\s?/, ''));
          i++;
        }
        const inner = renderMarkdown(qLines.join('\n'), checklistMap, checkedMap);
        out.push(`<blockquote>${inner}</blockquote>`);
        continue;
      }

      // Table
      if (line.includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]+\s*$/.test(lines[i + 1])) {
        const parseRow = (r) => r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
        const headers = parseRow(line);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
          rows.push(parseRow(lines[i]));
          i++;
        }
        const thead = '<thead><tr>' + headers.map((h) => `<th>${renderInline(h, checklistMap, checkedMap)}</th>`).join('') + '</tr></thead>';
        const tbody = '<tbody>' + rows.map((r) => '<tr>' + r.map((c) => `<td>${renderInline(c, checklistMap, checkedMap)}</td>`).join('') + '</tr>').join('') + '</tbody>';
        out.push(`<div class="table-wrap"><table>${thead}${tbody}</table></div>`);
        continue;
      }

      // Unordered or ordered list (with nested indented sub-lists)
      if (/^\s*(?:[-*]|\d+\.)\s+/.test(line)) {
        const parsed = parseList(lines, i, checklistMap, checkedMap);
        if (parsed.nextIdx > i) {
          out.push(parsed.html);
          i = parsed.nextIdx;
          continue;
        }
      }

      // Paragraph
      const pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !/^(#{2,4})\s+/.test(lines[i]) &&
        !lines[i].startsWith('>') &&
        !/^\s*(?:[-*]|\d+\.)\s+/.test(lines[i]) &&
        !/^---+$/.test(lines[i].trim())
      ) {
        pLines.push(lines[i]);
        i++;
      }
      if (pLines.length) {
        out.push(`<p>${pLines.map((l) => renderInline(l, checklistMap, checkedMap)).join('<br />')}</p>`);
      } else {
        i++;
      }
    }
    return out.join('\n');
  }

  function getDefaultTargetStage(game) {
    const versioned = isVersioned(game);
    const curVer = versioned ? getCurrentVersionObj(game) : null;
    if (game.lastStage && game.publishedStages.some((s) => s.id === game.lastStage)) {
      return game.lastStage;
    }
    if (versioned && curVer) {
      const firstCur = (game.meta.stagePlan || []).find(
        (e) => e.version === curVer.id && game.publishedStages.some((s) => s.id === e.id)
      );
      return firstCur ? firstCur.id : (game.publishedStages[0] ? game.publishedStages[0].id : null);
    }
    return game.publishedStages[0] ? game.publishedStages[0].id : null;
  }

  function getGameCoverUrl(game) {
    if (game.cover && game.cover.file) {
      return mapAssetUrl(game.id, game.cover);
    }
    for (const st of game.publishedStages || []) {
      if (st.maps && st.maps[0] && st.maps[0].file) {
        return mapAssetUrl(game.id, st.maps[0]);
      }
    }
    return '';
  }

  function shortGameTitle(title) {
    const m = String(title || '').match(/《([^》]+)》/);
    return m ? m[1] : String(title || '');
  }

  function hslToRgb(h, s, l) {
    const c = (1 - Math.abs(2 * l - 1)) * s;
    const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
    const m = l - c / 2;
    let r = 0, g = 0, b = 0;
    if (h < 60) { r = c; g = x; }
    else if (h < 120) { r = x; g = c; }
    else if (h < 180) { g = c; b = x; }
    else if (h < 240) { g = x; b = c; }
    else if (h < 300) { r = x; b = c; }
    else { r = c; b = x; }
    return [Math.round((r + m) * 255), Math.round((g + m) * 255), Math.round((b + m) * 255)];
  }

  function extractAmbientPalette(url) {
    if (!url || typeof document === 'undefined') return Promise.resolve(null);
    if (state.paletteCache.has(url)) return Promise.resolve(state.paletteCache.get(url));
    return new Promise((resolve) => {
      const img = new Image();
      img.decoding = 'async';
      img.onload = () => {
        try {
          const canvas = document.createElement('canvas');
          const sz = 24;
          canvas.width = sz;
          canvas.height = sz;
          const ctx = canvas.getContext('2d');
          if (!ctx) return resolve(null);
          ctx.drawImage(img, 0, 0, sz, sz);
          const data = ctx.getImageData(0, 0, sz, sz).data;
          const bins = new Array(12).fill(0).map(() => ({ w: 0, hCos: 0, hSin: 0, s: 0 }));
          for (let i = 0; i < data.length; i += 4) {
            if (data[i + 3] < 180) continue;
            const r = data[i] / 255, g = data[i + 1] / 255, b = data[i + 2] / 255;
            const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
            const l = (mx + mn) / 2;
            if (l < 0.08 || l > 0.90) continue;
            const d = mx - mn;
            const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
            if (s < 0.14) continue;
            let h = 0;
            if (d !== 0) {
              if (mx === r) h = ((g - b) / d + (g < b ? 6 : 0)) * 60;
              else if (mx === g) h = ((b - r) / d + 2) * 60;
              else h = ((r - g) / d + 4) * 60;
            }
            const midWeight = 1 - Math.abs(l - 0.50) * 1.4;
            const w = s * Math.max(0.25, midWeight);
            const bi = Math.floor(h / 30) % 12;
            const rad = (h * Math.PI) / 180;
            bins[bi].w += w;
            bins[bi].hCos += Math.cos(rad) * w;
            bins[bi].hSin += Math.sin(rad) * w;
            bins[bi].s += s * w;
          }
          const ranked = bins
            .map((b, i) => ({ ...b, i }))
            .filter((b) => b.w > 0.2)
            .sort((a, b) => b.w - a.w);
          if (!ranked.length) {
            state.paletteCache.set(url, null);
            return resolve(null);
          }
          const binHue = (b) => ((Math.atan2(b.hSin, b.hCos) * 180) / Math.PI + 360) % 360;
          const h1 = binHue(ranked[0]);
          const s1 = Math.max(0.42, Math.min(0.72, ranked[0].s / ranked[0].w));
          const alt = ranked.find((b) => {
            const diff = Math.abs(binHue(b) - h1);
            return Math.min(diff, 360 - diff) >= 34;
          });
          const h2 = alt ? binHue(alt) : (h1 + 38) % 360;
          const s2 = alt ? Math.max(0.38, Math.min(0.68, alt.s / alt.w)) : Math.max(0.36, s1 - 0.08);
          const pal = {
            a: hslToRgb(h1, s1, 0.50),
            b: hslToRgb(h2, s2, 0.58),
          };
          state.paletteCache.set(url, pal);
          resolve(pal);
        } catch (_) {
          resolve(null);
        }
      };
      img.onerror = () => resolve(null);
      img.src = url;
    });
  }

  function applyCustomAmbientPalette(backdrop, pal) {
    if (!backdrop) return;
    if (pal && pal.a && pal.b) {
      backdrop.style.setProperty('--amb-rgb-a', pal.a.join(', '));
      backdrop.style.setProperty('--amb-rgb-b', pal.b.join(', '));
      backdrop.classList.add('has-custom-palette');
    } else {
      backdrop.style.removeProperty('--amb-rgb-a');
      backdrop.style.removeProperty('--amb-rgb-b');
      backdrop.classList.remove('has-custom-palette');
    }
  }

  function setSceneArtBackground(sceneEl, url, token, smoothSwap) {
    if (!sceneEl) return;
    if (!url) {
      state.ambientSceneUrl = '';
      sceneEl.classList.remove('active');
      sceneEl.style.backgroundImage = '';
      return;
    }
    const cssUrl = `url("${url.replace(/"/g, '%22')}")`;
    if (state.ambientSceneUrl === url) {
      sceneEl.style.backgroundImage = cssUrl;
      sceneEl.classList.add('active');
      return;
    }
    if (!smoothSwap || !state.ambientSceneUrl) {
      state.ambientSceneUrl = url;
      sceneEl.style.backgroundImage = cssUrl;
      sceneEl.classList.add('active');
      return;
    }
    // Preload before swapping so upgrading cover -> wide screenshot never flashes blank
    const pre = new Image();
    pre.decoding = 'async';
    pre.onload = () => {
      if (state.ambientToken !== token) return;
      state.ambientSceneUrl = url;
      sceneEl.style.backgroundImage = cssUrl;
      sceneEl.classList.add('active');
    };
    pre.onerror = () => {};
    pre.src = url;
  }

  function setHomeAmbient(theme, coverUrl, opts = {}) {
    const backdrop = $('home-backdrop');
    const wash = $('backdrop-cover-wash');
    const sceneEl = $('backdrop-scene-art');
    if (!backdrop) return;
    if (state.ambientResetTimer) {
      clearTimeout(state.ambientResetTimer);
      state.ambientResetTimer = null;
    }
    const token = ++state.ambientToken;
    const mode = opts.mode === 'detail' ? 'detail' : 'shelf';
    const nextKey = opts.key || `${mode}:${coverUrl || ''}`;
    const sameKey = !!opts.key && state.ambientKey === opts.key;
    state.ambientKey = nextKey;
    const sceneUrl = mode === 'detail' ? (opts.sceneUrl || coverUrl || '') : '';

    backdrop.setAttribute('data-ambient-theme', theme || 'default');
    backdrop.setAttribute('data-ambient-mode', mode);
    if (opts.gameId) {
      backdrop.setAttribute('data-ambient-game', opts.gameId);
    } else {
      backdrop.removeAttribute('data-ambient-game');
    }
    if (opts.extractPalette && coverUrl && state.paletteCache.has(coverUrl)) {
      applyCustomAmbientPalette(backdrop, state.paletteCache.get(coverUrl));
    } else if (!sameKey) {
      applyCustomAmbientPalette(backdrop, null);
    }

    if (wash) {
      if (coverUrl) {
        wash.style.backgroundImage = `url("${coverUrl.replace(/"/g, '%22')}")`;
        wash.classList.add('active');
      } else {
        wash.classList.remove('active');
      }
    }
    setSceneArtBackground(sceneEl, sceneUrl, token, sameKey);

    if (opts.extractPalette && coverUrl && !state.paletteCache.has(coverUrl)) {
      extractAmbientPalette(coverUrl).then((pal) => {
        if (state.ambientToken !== token || !pal) return;
        applyCustomAmbientPalette(backdrop, pal);
      });
    }
  }

  function scheduleHomeAmbientReset() {
    if (state.ambientResetTimer) clearTimeout(state.ambientResetTimer);
    state.ambientResetTimer = setTimeout(() => {
      if (state.currentGameId || state.library.detailGameId) return;
      setHomeAmbient('default', '');
    }, 180);
  }

  function sortGamesByRecent(games) {
    return (games || []).slice().sort((a, b) => {
      const dt = (Number(b.lastUpdated) || 0) - (Number(a.lastUpdated) || 0);
      if (dt !== 0) return dt;
      const aid = String(a.id || '');
      const bid = String(b.id || '');
      return aid < bid ? -1 : (aid > bid ? 1 : 0);
    });
  }

  function renderHomeHeroMeta() {
    const games = state.games || [];
    let totalStages = 0;
    let totalDone = 0;
    let totalItems = 0;
    games.forEach((g) => {
      totalStages += (g.publishedStages || []).length;
      const curVer = isVersioned(g) ? getCurrentVersionObj(g) : null;
      const c = computeGameCompletion(g, curVer ? curVer.id : null);
      totalDone += c.done;
      totalItems += c.total;
    });
    const totalPct = totalItems ? Math.round((totalDone / totalItems) * 100) : 0;

    const statsEl = $('home-stats');
    if (statsEl) {
      statsEl.innerHTML = `
        <div class="hero-stat">
          <span class="hero-stat-label">收录手札</span>
          <div class="hero-stat-val">${games.length}<span class="hero-stat-sub">部作品</span></div>
        </div>
        <div class="hero-stat">
          <span class="hero-stat-label">已上线篇目</span>
          <div class="hero-stat-val">${totalStages}<span class="hero-stat-sub">篇攻略</span></div>
        </div>
        <div class="hero-stat">
          <span class="hero-stat-label">累计收集打卡</span>
          <div class="hero-stat-val">${totalPct}%<span class="hero-stat-sub">${totalDone}/${totalItems}</span></div>
        </div>
      `;
    }

    const actionsEl = $('home-hero-actions');
    if (actionsEl && games.length) {
      const recent = sortGamesByRecent(games)[0];
      const hasProgress = recent && ((recent.lastUpdated || 0) > 0 || recent.lastStage);
      const targetGame = hasProgress ? recent : games[0];
      const targetStageId = getDefaultTargetStage(targetGame);
      const targetStageObj = (targetGame.publishedStages || []).find((s) => s.id === targetStageId);
      const shortName = shortGameTitle(targetGame.meta.title);
      const ctaText = hasProgress ? `继续阅读 · ${shortName}` : `翻开手札 · ${shortName}`;
      const noteText = targetStageObj
        ? (isVersioned(targetGame)
            ? `定位：${targetStageObj.title}`
            : `定位：第 ${targetStageObj.id} 阶段 · ${targetStageObj.title}`)
        : '点击立即进入攻略阅读';

      const offCounts = getOfflineReadyCounts();
      const allOffReady = offCounts.total > 0 && offCounts.ready === offCounts.total;
      const hasOffStale = !shouldSuppressOfflineStale() && offCounts.stale > 0;
      const offBtnLabel = allOffReady
        ? '离线手札 · 已就绪'
        : (hasOffStale ? '离线手札 · 有更新' : '离线手札包');

      actionsEl.innerHTML = `
        <button id="btn-hero-resume" type="button" class="hero-cta">
          <span>${escapeHtml(ctaText)}</span>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
        </button>
        <button id="btn-hero-offline" type="button" class="ghost-action-btn hero-offline-btn${allOffReady ? ' is-ready' : ''}" title="一键缓存全部攻略图文与路线图，iPhone / iPad 飞机上断网也能看并勾选进度">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
          <span>${escapeHtml(offBtnLabel)}</span>
        </button>
        <span class="hero-cta-note">${escapeHtml(noteText)}</span>
      `;
      const resumeBtn = $('btn-hero-resume');
      if (resumeBtn) {
        resumeBtn.addEventListener('click', () => openGame(targetGame.id, targetStageId));
      }
      const offBtn = $('btn-hero-offline');
      if (offBtn) {
        offBtn.addEventListener('click', () => openOfflineModal());
      }
    }
  }

  function getGamePlatforms(game) {
    const raw = String((game && game.meta && game.meta.platform) || '').toLowerCase();
    const set = new Set();
    if (/ps5|ps4|playstation/.test(raw)) set.add('ps5');
    if (/switch|ns2|\bns\b/.test(raw)) set.add('switch');
    if (/\bpc\b|steam/.test(raw)) set.add('pc');
    if (/xbox/.test(raw)) set.add('xbox');
    if (/移动|ios|android|手机/.test(raw)) set.add('mobile');
    return set;
  }

  function getGameStatusKey(game) {
    const versioned = isVersioned(game);
    const curVer = versioned ? getCurrentVersionObj(game) : null;
    const comp = computeGameCompletion(game, curVer ? curVer.id : null);
    if (comp.total > 0 && comp.pct >= 100) return 'done';
    if (comp.done > 0) return 'active';
    return 'unstarted';
  }

  function hasActiveHomeFilters() {
    return (
      state.homeFilter !== 'all'
      || state.homePlatform !== 'all'
      || state.homeStatus !== 'all'
      || !!state.homeDossierOnly
      || String(state.homeSearch || '').trim() !== ''
    );
  }

  function resetHomeFilters() {
    state.homeFilter = 'all';
    state.homePlatform = 'all';
    state.homeStatus = 'all';
    state.homeDossierOnly = false;
    state.homeSearch = '';
    const inp = $('shelf-search');
    if (inp) inp.value = '';
    const clr = $('btn-shelf-search-clear');
    if (clr) clr.classList.add('hidden');
    setHomeAmbient('default', '');
    renderHomeFilters();
    renderHomeCards();
  }

  function getFilteredHomeGames() {
    const q = String(state.homeSearch || '').trim().toLowerCase();
    const matched = state.games.filter((g) => {
      if (state.homeFilter === 'versioned') {
        if (!isVersioned(g)) return false;
      } else if (state.homeFilter.startsWith('genre:')) {
        const targetGenre = state.homeFilter.slice(6);
        if (String((g.meta && g.meta.genre) || '').trim() !== targetGenre) return false;
      }
      if (state.homePlatform !== 'all') {
        if (!getGamePlatforms(g).has(state.homePlatform)) return false;
      }
      if (state.homeStatus !== 'all') {
        if (getGameStatusKey(g) !== state.homeStatus) return false;
      }
      if (state.homeDossierOnly) {
        if (!(g.meta && g.meta.dossier)) return false;
      }
      if (q) {
        const m = g.meta || {};
        const hay = [
          g.id,
          m.title,
          m.subtitle,
          m.platform,
          m.genre,
          ...(Array.isArray(m.tags) ? m.tags : []),
          ...(Array.isArray(m.aliases) ? m.aliases : []),
        ].filter(Boolean).join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (state.homeSort === 'progress') {
      return [...matched].sort((a, b) => {
        const ca = computeGameCompletion(a, isVersioned(a) && getCurrentVersionObj(a) ? getCurrentVersionObj(a).id : null);
        const cb = computeGameCompletion(b, isVersioned(b) && getCurrentVersionObj(b) ? getCurrentVersionObj(b).id : null);
        if (cb.pct !== ca.pct) return cb.pct - ca.pct;
        return cb.done - ca.done;
      });
    }
    if (state.homeSort === 'title') {
      return [...matched].sort((a, b) => String((a.meta && a.meta.title) || a.id).localeCompare(String((b.meta && b.meta.title) || b.id), 'zh-CN'));
    }
    return sortGamesByRecent(matched);
  }

  function renderHomeFilters() {
    const wrap = $('shelf-filters');
    if (wrap) {
      const platDefs = [
        { key: 'all', label: '全部平台', count: state.games.length },
        { key: 'ps5', label: 'PS5', count: state.games.filter((g) => getGamePlatforms(g).has('ps5')).length },
        { key: 'switch', label: 'Switch / NS2', count: state.games.filter((g) => getGamePlatforms(g).has('switch')).length },
        { key: 'pc', label: 'PC', count: state.games.filter((g) => getGamePlatforms(g).has('pc')).length },
        { key: 'xbox', label: 'Xbox', count: state.games.filter((g) => getGamePlatforms(g).has('xbox')).length },
        { key: 'mobile', label: '移动端', count: state.games.filter((g) => getGamePlatforms(g).has('mobile')).length },
      ].filter((p) => p.key === 'all' || p.count > 0);

      if (!platDefs.some((p) => p.key === state.homePlatform)) state.homePlatform = 'all';

      wrap.innerHTML = platDefs.map((p) => `
        <button
          type="button"
          role="tab"
          aria-selected="${state.homePlatform === p.key ? 'true' : 'false'}"
          class="filter-pill${state.homePlatform === p.key ? ' active' : ''}"
          data-shelf-plat="${escapeHtml(p.key)}"
        >
          <span>${escapeHtml(p.label)}</span>
          <span class="filter-pill-count">${p.count}</span>
        </button>
      `).join('');
      const platThemeMap = { ps5: 'violet', switch: 'crimson', pc: 'cobalt', xbox: 'emerald', mobile: 'rose', all: 'default' };
      wrap.querySelectorAll('[data-shelf-plat]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const next = btn.getAttribute('data-shelf-plat') || 'all';
          if (next === state.homePlatform) return;
          state.homePlatform = next;
          setHomeAmbient(platThemeMap[next] || 'default', '');
          renderHomeFilters();
          renderHomeCards();
        });
      });
    }

    const subWrap = $('shelf-subfilters');
    if (subWrap) {
      const genreOrder = ['JRPG', '动作 RPG', '动作冒险', '动作平台', '开放世界'];
      const genreCounts = new Map();
      state.games.forEach((g) => {
        const ge = String((g.meta && g.meta.genre) || '').trim();
        if (ge) genreCounts.set(ge, (genreCounts.get(ge) || 0) + 1);
      });
      const orderedGenres = [
        ...genreOrder.filter((ge) => genreCounts.has(ge)),
        ...Array.from(genreCounts.keys()).filter((ge) => !genreOrder.includes(ge)),
      ];
      const verCount = state.games.filter((g) => isVersioned(g)).length;
      const genreTabs = [
        { key: 'all', label: '全部题材' },
        ...orderedGenres.map((ge) => ({ key: `genre:${ge}`, label: ge })),
      ];
      if (verCount > 0) genreTabs.push({ key: 'versioned', label: '版本专题' });
      if (!genreTabs.some((t) => t.key === state.homeFilter)) state.homeFilter = 'all';

      const statusDefs = [
        { key: 'all', label: '全部进度' },
        { key: 'active', label: '进行中' },
        { key: 'unstarted', label: '未开始' },
        { key: 'done', label: '已完成' },
      ];
      const sortDefs = [
        { key: 'recent', label: '最近浏览' },
        { key: 'progress', label: '完成度' },
        { key: 'title', label: '名称' },
      ];
      const hasDossierAny = state.games.some((g) => g.meta && g.meta.dossier);
      subWrap.innerHTML = `
        <div class="shelf-pill-group" role="group" aria-label="按题材筛选">
          ${genreTabs.map((t) => `<button type="button" aria-pressed="${state.homeFilter === t.key ? 'true' : 'false'}" class="shelf-subpill${state.homeFilter === t.key ? ' active' : ''}" data-filter="${escapeHtml(t.key)}">${escapeHtml(t.label)}</button>`).join('')}
        </div>
        <div class="shelf-pill-group" role="group" aria-label="按完成进度筛选">
          ${statusDefs.map((s) => `<button type="button" aria-pressed="${state.homeStatus === s.key ? 'true' : 'false'}" class="shelf-subpill${state.homeStatus === s.key ? ' active' : ''}" data-shelf-status="${s.key}">${escapeHtml(s.label)}</button>`).join('')}
        </div>
        ${hasDossierAny ? `<button type="button" aria-pressed="${state.homeDossierOnly ? 'true' : 'false'}" class="shelf-subpill is-toggle${state.homeDossierOnly ? ' active' : ''}" id="btn-shelf-dossier">✦ 含终极档案</button>` : ''}
        <div class="shelf-pill-group" role="group" aria-label="排序方式">
          ${sortDefs.map((s) => `<button type="button" aria-pressed="${state.homeSort === s.key ? 'true' : 'false'}" class="shelf-subpill${state.homeSort === s.key ? ' active' : ''}" data-shelf-sort="${s.key}">${escapeHtml(s.label)}</button>`).join('')}
        </div>
        ${hasActiveHomeFilters() ? '<button type="button" class="shelf-reset-btn" id="btn-shelf-reset">重置筛选</button>' : ''}
      `;
      subWrap.querySelectorAll('[data-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.homeFilter = btn.getAttribute('data-filter') || 'all';
          renderHomeFilters();
          renderHomeCards();
        });
      });
      subWrap.querySelectorAll('[data-shelf-status]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.homeStatus = btn.getAttribute('data-shelf-status') || 'all';
          renderHomeFilters();
          renderHomeCards();
        });
      });
      const dosBtn = subWrap.querySelector('#btn-shelf-dossier');
      if (dosBtn) {
        dosBtn.addEventListener('click', () => {
          state.homeDossierOnly = !state.homeDossierOnly;
          renderHomeFilters();
          renderHomeCards();
        });
      }
      subWrap.querySelectorAll('[data-shelf-sort]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.homeSort = btn.getAttribute('data-shelf-sort') || 'recent';
          renderHomeFilters();
          renderHomeCards();
        });
      });
      const rstBtn = subWrap.querySelector('#btn-shelf-reset');
      if (rstBtn) {
        rstBtn.addEventListener('click', resetHomeFilters);
      }
    }

    const searchInp = $('shelf-search');
    if (searchInp && searchInp !== document.activeElement) {
      searchInp.value = state.homeSearch || '';
    }
    const clrBtn = $('btn-shelf-search-clear');
    if (clrBtn) {
      clrBtn.classList.toggle('hidden', !String(state.homeSearch || '').trim());
    }
  }

  function renderHomeCards() {
    const grid = $('games-grid');
    grid.innerHTML = '';

    const filtered = getFilteredHomeGames();
    const badge = $('shelf-result-badge');
    if (badge) {
      if (hasActiveHomeFilters()) {
        badge.textContent = `筛选命中 ${filtered.length} / ${state.games.length} 部`;
        badge.classList.remove('hidden');
      } else {
        badge.textContent = '';
        badge.classList.add('hidden');
      }
    }

    if (!filtered.length) {
      grid.innerHTML = `
        <div class="shelf-empty">
          <p style="margin:0 0 12px;">当前筛选条件下暂无匹配手札，可调整分类或清空关键词。</p>
          <button type="button" class="ghost-action-btn" id="btn-shelf-empty-reset">重置全部筛选</button>
        </div>
      `;
      const empReset = $('btn-shelf-empty-reset');
      if (empReset) empReset.addEventListener('click', resetHomeFilters);
      return;
    }

    filtered.forEach((game, idx) => {
      const versioned = isVersioned(game);
      const curVer = versioned ? getCurrentVersionObj(game) : null;
      const curVerId = curVer ? curVer.id : null;
      const comp = computeGameCompletion(game, curVerId);
      const metrics = computeMetrics(game, curVerId).slice(0, 6);
      const coverUrl = getGameCoverUrl(game);
      const cardTheme = game.meta.theme || (versioned ? 'rose' : 'emerald');

      const card = document.createElement('article');
      card.className = 'game-card';
      card.setAttribute('data-card-theme', cardTheme);
      card.setAttribute('tabindex', '0');
      card.setAttribute('role', 'button');
      card.setAttribute('aria-label', `打开 ${game.meta.title}`);
      card.style.animationDelay = `${Math.min(idx * 70, 280)}ms`;

      let topLeftChip = '<span class="cover-chip">✦ 全收集流程</span>';
      let bottomMeta = '';
      let progressLeftText = `已上线 ${game.publishedStages.length} / ${(game.meta.stagePlan || []).length} 阶段`;
      let footLeftText = game.lastStage ? `继续第 ${game.lastStage} 阶段` : '从第 01 阶段开始';
      let enterLabel = game.lastStage ? '继续阅读' : '翻开手札';

      if (versioned && curVer) {
        const curPlan = (game.meta.stagePlan || []).filter((e) => e.version === curVer.id);
        const curPubCount = curPlan.filter((e) => game.publishedStages.some((s) => s.id === e.id)).length;
        const archivedCount = (game.meta.versions || []).filter((v) => v.status === 'archived').length;
        topLeftChip = `<span class="cover-chip cover-chip-live">${escapeHtml(curVer.label)} · 进行中</span>`;
        bottomMeta = curVer.period || '';
        progressLeftText = `${curVer.label} · 已上线 ${curPubCount} 篇专题${archivedCount ? `（+${archivedCount} 归档版本）` : ''}`;
        const lastPub = game.lastStage ? game.publishedStages.find((s) => s.id === game.lastStage) : null;
        footLeftText = lastPub ? `继续：${lastPub.title}` : `进入 ${curVer.label} 专题`;
        enterLabel = lastPub ? '继续阅读' : '进入专题';
      }

      const kpiClass = metrics.length === 4 || metrics.length === 2 ? 'kpi-strip kpi-cols-2' : 'kpi-strip';
      const coverVideoUrl = (game.coverVideo && game.coverVideo.file) ? mapAssetUrl(game.id, game.coverVideo) : '';
      const coverImgHtml = coverUrl
        ? `<img src="${escapeHtml(coverUrl)}" alt="${escapeHtml(game.meta.title)} 封面插画" width="1344" height="756" decoding="async" />`
        : '';
      const coverVideoHtml = coverVideoUrl
        ? `<video class="game-cover-video" data-src="${escapeHtml(coverVideoUrl)}" muted loop playsinline preload="none" aria-hidden="true"></video>`
        : '';
      const offSt = getGameOfflineStatus(game);
      const showOffStale = offSt.status === 'stale' && !shouldSuppressOfflineStale();
      const offBadgeHtml = offSt.status === 'ready'
        ? '<span class="cover-chip cover-chip-offline" title="已缓存离线包，飞行模式可直接阅读">✓ 已离线</span>'
        : (showOffStale
            ? '<span class="cover-chip cover-chip-offline is-stale" title="攻略有新内容，建议联网更新离线包">离线有更新</span>'
            : '');

      card.innerHTML = `
        <div class="game-cover">
          ${coverImgHtml}
          ${coverVideoHtml}
          <div class="cover-top-bar">
            <div class="lib-chip-row">
              ${topLeftChip}
              ${offBadgeHtml}
            </div>
            ${game.meta.platform ? `<span class="cover-chip cover-chip-muted">${escapeHtml(game.meta.platform)}</span>` : ''}
          </div>
          <div class="cover-bottom-bar">
            <span class="cover-meta-text">${escapeHtml(bottomMeta)}</span>
            <span class="cover-pct-badge${comp.pct === 100 && comp.total > 0 ? ' done' : ''}">${comp.pct}%</span>
          </div>
        </div>
        <div class="game-card-body">
          <div class="game-card-head">
            <h3>${escapeHtml(game.meta.title)}</h3>
            <p class="game-card-sub">${escapeHtml(game.meta.subtitle || '')}</p>
            ${(game.meta.genre || (Array.isArray(game.meta.tags) && game.meta.tags.length) || game.meta.dossier) ? `
              <div class="card-tag-row">
                ${game.meta.genre ? `<span class="card-genre-tag">${escapeHtml(game.meta.genre)}</span>` : ''}
                ${game.meta.dossier ? '<span class="card-meta-tag">✦ 终极档案</span>' : ''}
                ${(Array.isArray(game.meta.tags) ? game.meta.tags.slice(0, 2) : []).map((tg) => `<span class="card-meta-tag">${escapeHtml(tg)}</span>`).join('')}
              </div>
            ` : ''}
          </div>
          <div>
            <div class="card-progress-meta">
              <span>${escapeHtml(progressLeftText)}</span>
              <strong>${comp.done} / ${comp.total} 项</strong>
            </div>
            <div class="progress-track"><div class="progress-fill${comp.pct === 100 && comp.total > 0 ? ' done' : ''}" style="width:${comp.pct}%"></div></div>
          </div>
          <div class="${kpiClass}">
            ${metrics.map((m) => `
              <div class="kpi-mini">
                <span class="kpi-mini-label">${escapeHtml(m.label)}</span>
                <span class="kpi-mini-val">${m.current}${m.total ? `<span class="kpi-mini-den">/${m.total}</span>` : ''}${m.unit ? `<span class="kpi-mini-den">${escapeHtml(m.unit)}</span>` : ''}</span>
              </div>
            `).join('')}
          </div>
          <div class="game-card-foot">
            <span class="game-card-foot-label">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>
              <span>${escapeHtml(footLeftText)}</span>
            </span>
            <span class="card-enter-pill">${escapeHtml(enterLabel)} →</span>
          </div>
        </div>
      `;

      const handleOpen = () => {
        openGame(game.id, getDefaultTargetStage(game));
      };
      const playCardVideo = () => {
        if (!canAutoPlayAmbientVideo()) return;
        const cv = card.querySelector('video.game-cover-video');
        if (!cv) return;
        const vsrc = cv.getAttribute('data-src');
        if (!vsrc) return;
        if (!cv.getAttribute('src')) cv.src = vsrc;
        cv.play().then(() => cv.classList.add('is-playing')).catch(() => {});
      };
      const stopCardVideo = () => {
        const cv = card.querySelector('video.game-cover-video');
        if (!cv) return;
        cv.classList.remove('is-playing');
        cv.pause();
      };
      card.addEventListener('pointerenter', (e) => {
        if (e.pointerType === 'touch') return;
        setHomeAmbient(cardTheme, coverUrl, { gameId: game.id });
        playCardVideo();
      });
      card.addEventListener('pointerleave', (e) => {
        if (e.pointerType === 'touch') return;
        stopCardVideo();
        scheduleHomeAmbientReset();
      });
      card.addEventListener('focus', () => {
        setHomeAmbient(cardTheme, coverUrl, { gameId: game.id });
        playCardVideo();
      });
      card.addEventListener('blur', () => {
        stopCardVideo();
        scheduleHomeAmbientReset();
      });
      card.addEventListener('click', handleOpen);
      card.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          handleOpen();
        }
      });
      grid.appendChild(card);
    });
  }

  function updateTopNav(active) {
    const gBtn = $('nav-guides');
    const lBtn = $('nav-library');
    if (gBtn) gBtn.classList.toggle('active', active !== 'library');
    if (lBtn) lBtn.classList.toggle('active', active === 'library');
  }

  function updateLibraryNavBadge(total) {
    const badge = $('nav-library-count');
    if (!badge) return;
    if (typeof total === 'number' && total > 0) {
      badge.textContent = String(total);
      badge.classList.remove('hidden');
    } else {
      badge.classList.add('hidden');
    }
  }

  function setGlobalBackdropVisible(visible) {
    const bd = $('home-backdrop');
    if (bd) bd.classList.toggle('hidden', !visible);
  }

  function platformAmbientTheme(platform) {
    if (platform === 'ps5') return 'violet';
    if (platform === 'ns') return 'crimson';
    if (platform === 'steam') return 'cobalt';
    return 'default';
  }

  // Render Home Shelf
  function renderHome() {
    state.currentGameId = null;
    state.currentStageId = null;
    state.currentDossierSection = null;
    state.library.detailGameId = null;
    if (window.GuideDossier && window.GuideDossier.unbind) window.GuideDossier.unbind($('stage-article'));
    stopPolling();
    stopPsLanguagePolls();
    setGlobalBackdropVisible(true);
    $('view-home').classList.remove('hidden');
    $('view-game').classList.add('hidden');
    $('view-game').removeAttribute('data-game-theme');
    $('view-game').removeAttribute('data-game-id');
    if ($('view-library')) $('view-library').classList.add('hidden');
    if ($('view-library-detail')) $('view-library-detail').classList.add('hidden');
    $('btn-drawer').classList.add('hidden');
    updateTopNav('guides');
    setHomeAmbient('default', '');
    renderHomeHeroMeta();
    renderHomeFilters();
    renderHomeCards();
    initHeroAmbientVideo();
  }

  function renderSidebar() {
    const game = getGame(state.currentGameId);
    if (!game) return;
    const versioned = isVersioned(game);
    const activeVerId = versioned ? getActiveVersionId(game) : null;
    const activeVerObj = versioned
      ? ((game.meta.versions || []).find((v) => v.id === activeVerId) || getCurrentVersionObj(game))
      : null;
    const comp = computeGameCompletion(game, activeVerId);

    const subText = versioned && activeVerObj
      ? `${activeVerObj.label}「${activeVerObj.title}」 · 已勾 ${comp.done}/${comp.total} 项 (${comp.pct}%)`
      : `${game.meta.platform || ''} · 已勾 ${comp.done}/${comp.total} 项 (${comp.pct}%)`;

    const offSt = getGameOfflineStatus(game);
    const showOffStale = offSt.status === 'stale' && !shouldSuppressOfflineStale();
    const offBtnCls = offSt.status === 'ready'
      ? 'sidebar-offline-btn is-ready'
      : (showOffStale ? 'sidebar-offline-btn is-stale' : 'sidebar-offline-btn');
    const offBtnText = offSt.status === 'ready'
      ? '✓ 本攻略已离线就绪 · 管理'
      : (showOffStale ? '离线包有新内容 · 点此更新' : '下载本攻略离线包（登机可用）');

    $('sidebar-game-info').innerHTML = `
      <h2>${escapeHtml(game.meta.title)}</h2>
      <p>${escapeHtml(subText)}</p>
      <div class="progress-track" style="margin-bottom:10px;">
        <div class="progress-fill${comp.pct === 100 && comp.total > 0 ? ' done' : ''}" style="width:${comp.pct}%"></div>
      </div>
      <button id="btn-sidebar-offline" type="button" class="${offBtnCls}">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
        <span>${escapeHtml(offBtnText)}</span>
      </button>
    `;
    const sbOffBtn = $('btn-sidebar-offline');
    if (sbOffBtn) {
      sbOffBtn.addEventListener('click', () => {
        closeDrawer();
        openOfflineModal(game.id);
      });
    }

    const metrics = computeMetrics(game, activeVerId);
    $('sidebar-metrics').innerHTML = metrics.map((m) => `
      <div class="metric-chip">
        <span class="metric-chip-name">${escapeHtml(m.label)}</span>
        <span class="metric-chip-val">${m.current}${m.total ? ' / ' + m.total : ''}${escapeHtml(m.unit || '')}</span>
      </div>
    `).join('');

    const sectionLabelEl = document.querySelector('.sidebar-section-label');
    if (sectionLabelEl) {
      sectionLabelEl.textContent = versioned ? '版本专题目录' : '阶段目录';
    }

    const dossierBox = $('sidebar-dossier');
    const dossierMeta = game.meta && game.meta.dossier;
    if (dossierBox) {
      if (dossierMeta && Array.isArray(dossierMeta.sections) && dossierMeta.sections.length) {
        dossierBox.classList.remove('hidden');
        dossierBox.innerHTML = `
          <div class="sidebar-section-label sidebar-dossier-label">${escapeHtml(dossierMeta.title || '终极档案')}</div>
          <nav class="dossier-nav-list" aria-label="${escapeHtml(dossierMeta.title || '终极档案专题')}">
            ${dossierMeta.sections.map((sec) => {
              const isAct = state.currentDossierSection === sec.id;
              const ico = (window.GuideDossier && window.GuideDossier.getIcon) ? window.GuideDossier.getIcon(sec.id) : '';
              return `
                <button type="button" class="dossier-nav-item${isAct ? ' active' : ''}" data-sidebar-dossier="${escapeHtml(sec.id)}">
                  <span class="dossier-nav-ico">${ico}</span>
                  <span class="dossier-nav-title">${escapeHtml(sec.label)}</span>
                  ${sec.badge ? `<span class="dossier-nav-pill">${escapeHtml(sec.badge)}</span>` : ''}
                </button>
              `;
            }).join('')}
          </nav>
        `;
        dossierBox.querySelectorAll('[data-sidebar-dossier]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const secId = btn.getAttribute('data-sidebar-dossier');
            if (!secId) return;
            closeDrawer();
            openDossier(game.id, secId);
          });
        });
      } else {
        dossierBox.classList.add('hidden');
        dossierBox.innerHTML = '';
      }
    }

    const publishedMap = {};
    game.publishedStages.forEach((s) => { publishedMap[s.id] = s; });
    const checked = game.checked || {};

    const plan = game.meta.stagePlan || game.publishedStages.map((s) => ({ id: s.id, title: s.title }));
    const list = $('stage-list');
    list.innerHTML = '';

    const buildStageBtn = (entry) => {
      const pub = publishedMap[entry.id];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'stage-item' + (!state.currentDossierSection && entry.id === state.currentStageId ? ' active' : '') + (!pub ? ' planned' : '');
      const titlePrefix = versioned
        ? (entry.badge ? `<span class="stage-badge">${escapeHtml(entry.badge)}</span>` : '')
        : `${escapeHtml(entry.id)} · `;
      if (pub) {
        const sDone = pub.itemIds.filter((id) => checked[id]).length;
        const sTotal = pub.itemIds.length;
        const isDone = sTotal > 0 && sDone === sTotal;
        btn.innerHTML = `
          <div>
            <span class="stage-item-title">${titlePrefix}${escapeHtml(entry.title)}</span>
            <span class="stage-item-sub">${escapeHtml(pub.estimatedTime || '')}</span>
          </div>
          <span class="stage-pill${isDone ? ' done' : ''}">${sDone}/${sTotal}</span>
        `;
        btn.addEventListener('click', () => {
          closeDrawer();
          openStage(game.id, entry.id);
        });
      } else {
        btn.disabled = true;
        btn.innerHTML = `
          <div>
            <span class="stage-item-title">${titlePrefix}${escapeHtml(entry.title)}</span>
            <span class="stage-item-sub">待发布</span>
          </div>
          <span class="stage-pill">未上线</span>
        `;
      }
      return btn;
    };

    if (versioned && Array.isArray(game.meta.versions) && game.meta.versions.length) {
      game.meta.versions.forEach((ver) => {
        const entries = plan.filter((e) => e.version === ver.id);
        const details = document.createElement('details');
        details.className = 'version-group';
        if (ver.status === 'current' || ver.id === activeVerId) details.open = true;

        const isCurrent = ver.status === 'current';
        const summary = document.createElement('summary');
        summary.className = 'version-group-head';
        summary.innerHTML = `
          <div class="version-group-meta">
            <span class="version-group-name">${escapeHtml(ver.label)} · ${escapeHtml(ver.title || '')}</span>
            ${ver.period ? `<span class="version-group-period">${escapeHtml(ver.period)}</span>` : ''}
          </div>
          <span class="version-tag ${isCurrent ? 'current' : 'archived'}">${isCurrent ? '进行中' : '已归档'}</span>
        `;
        details.appendChild(summary);

        const body = document.createElement('div');
        body.className = 'version-group-body';
        entries.forEach((entry) => body.appendChild(buildStageBtn(entry)));
        details.appendChild(body);
        list.appendChild(details);
      });
      return;
    }

    plan.forEach((entry) => {
      list.appendChild(buildStageBtn(entry));
    });
  }

  function renderMoonPhaseSvg(phase) {
    const p = String(phase || 'full');
    if (p === 'new') {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4" stroke-dasharray="2 3" opacity="0.7"/></svg>';
    }
    if (p === 'crescent') {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M15.2 4.3A8 8 0 1 0 19.7 15.8 6.4 6.4 0 0 1 15.2 4.3z"/></svg>';
    }
    if (p === 'half') {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16Z" fill="currentColor"/></svg>';
    }
    if (p === 'gibbous') {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 1 1 0 16 4.6 8 0 0 1 0-16Z" fill="currentColor"/></svg>';
    }
    if (p === 'promised' || p === 'darkhour') {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 6.5V12l3.8 2.2"/><circle cx="12" cy="12" r="2.2" fill="currentColor"/></svg>';
    }
    return '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="1.3" stroke-dasharray="2.5 3.5" opacity="0.85"/></svg>';
  }

  function renderStageCalendarRibbon(stage) {
    const gr = stage && stage.galaxyRibbon;
    if (gr && typeof gr === 'object') {
      const gChips = [];
      if (gr.badge) {
        gChips.push(`<span class="p3r-moon-pill"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(-24 12 12)"/><circle cx="12" cy="12" r="2.2" fill="currentColor"/></svg><span>${escapeHtml(gr.badge)}</span></span>`);
      }
      if (gr.botsTarget) gChips.push(`<span class="p3r-cal-chip is-boss">${escapeHtml(gr.botsTarget)}</span>`);
      if (gr.puzzlesTarget) gChips.push(`<span class="p3r-cal-chip">${escapeHtml(gr.puzzlesTarget)}</span>`);
      if (gr.warpsTarget) gChips.push(`<span class="p3r-cal-chip">${escapeHtml(gr.warpsTarget)}</span>`);
      if (gr.shipPart) gChips.push(`<span class="p3r-cal-chip">${escapeHtml(gr.shipPart)}</span>`);
      if (gr.alert) gChips.push(`<span class="p3r-cal-chip is-warn">${escapeHtml(gr.alert)}</span>`);
      return gChips.length ? `<div class="p3r-moon-ribbon">${gChips.join('')}</div>` : '';
    }
    const cal = stage && stage.calendar;
    if (!cal || typeof cal !== 'object') return '';
    const chips = [];
    if (cal.moonLabel) {
      chips.push(`<span class="p3r-moon-pill">${renderMoonPhaseSvg(cal.moonPhase)}<span>${escapeHtml(cal.moonLabel)}</span></span>`);
    }
    if (cal.dateRange) {
      chips.push(`<span class="p3r-cal-chip">${escapeHtml(cal.dateRange)}</span>`);
    }
    if (cal.fullMoonBoss) {
      chips.push(`<span class="p3r-cal-chip is-boss">${escapeHtml(cal.fullMoonBoss)}</span>`);
    }
    if (cal.tartarusBlock) {
      chips.push(`<span class="p3r-cal-chip">${escapeHtml(cal.tartarusBlock)}</span>`);
    }
    if (cal.deadlineAlert) {
      chips.push(`<span class="p3r-cal-chip is-warn">${escapeHtml(cal.deadlineAlert)}</span>`);
    }
    return chips.length ? `<div class="p3r-moon-ribbon">${chips.join('')}</div>` : '';
  }

  function ensureCompanionGameScope(game) {
    if (!game) return;
    if (state.companion.gameId !== game.id) {
      state.companion.gameId = game.id;
      state.companion.tab = '';
      state.companion.quizMonth = 'all';
      state.companion.quizExamOnly = false;
      state.companion.quizSearch = '';
      state.companion.slFilter = 'all';
      state.companion.abTrophyFilter = 'all';
      state.companion.abTrophySearch = '';
      state.companion.dqFilter = 'all';
      state.companion.dqSearch = '';
      state.companion.ykFilter = 'all';
      state.companion.ykSearch = '';
      state.companion.n3Filter = 'all';
      state.companion.n3Search = '';
    }
  }

  function getCompanionStats(game) {
    const comp = game && game.meta && game.meta.companion;
    if (!comp) return null;
    const checked = game.checked || {};
    if (comp.type === 'nioh3') {
      const myths = Array.isArray(comp.myths) ? comp.myths : [];
      const skills = Array.isArray(comp.skills) ? comp.skills : [];
      const weapons = Array.isArray(comp.weapons) ? comp.weapons : [];
      const bosses = Array.isArray(comp.bosses) ? comp.bosses : [];
      return {
        type: 'nioh3',
        mythsDone: myths.filter((m) => m.checkId && checked[m.checkId]).length,
        mythsTotal: myths.length,
        skillsTotal: skills.length,
        weaponsTotal: weapons.length,
        bossesTotal: bosses.length,
      };
    }
    if (comp.type === 'yk3') {
      const subs = Array.isArray(comp.substories) ? comp.substories : [];
      const lockers = Array.isArray(comp.lockers) ? comp.lockers : [];
      const bosses = Array.isArray(comp.bosses) ? comp.bosses : [];
      const trophies = Array.isArray(comp.trophies) ? comp.trophies : [];
      const lockersDone = lockers.filter((l) => l.checkId && checked[l.checkId]).length;
      return {
        type: 'yk3',
        subsDone: subs.filter((s) => s.checkId && checked[s.checkId]).length,
        subsTotal: subs.length,
        lockersDone,
        lockersTotal: lockers.length,
        bossesTotal: bosses.length,
        trophiesDone: trophies.filter((t) => t.checkId && checked[t.checkId]).length,
        trophiesTotal: trophies.length,
      };
    }
    if (comp.type === 'dq7r') {
      const tablets = Array.isArray(comp.tablets) ? comp.tablets : [];
      const medals = Array.isArray(comp.medals) ? comp.medals : [];
      const vocations = Array.isArray(comp.vocations) ? comp.vocations : [];
      const puzzles = Array.isArray(comp.puzzles) ? comp.puzzles : [];
      let medalsDone = 0;
      medals.forEach((m) => {
        if (m.checkId && checked[m.checkId]) medalsDone += Number(m.count || 1);
      });
      return {
        type: 'dq7r',
        tabletsDone: tablets.filter((t) => t.checkId && checked[t.checkId]).length,
        tabletsTotal: tablets.length,
        medalsDone,
        medalsTotal: 100,
        vocationsTotal: vocations.length,
        puzzlesTotal: puzzles.length,
      };
    }
    if (comp.type === 'astro-bot') {
      const warps = Array.isArray(comp.warps) ? comp.warps : [];
      const galaxies = Array.isArray(comp.galaxies) ? comp.galaxies : [];
      const trophies = Array.isArray(comp.trophies) ? comp.trophies : [];
      const challenges = Array.isArray(comp.challenges) ? comp.challenges : [];
      const baseTrophies = trophies.filter((t) => t.category !== 'dlc');
      return {
        type: 'astro-bot',
        warpsDone: warps.filter((w) => w.checkId && checked[w.checkId]).length,
        warpsTotal: warps.length,
        galaxiesDone: galaxies.filter((g) => g.checkId && checked[g.checkId]).length,
        galaxiesTotal: galaxies.length,
        baseTrophiesDone: baseTrophies.filter((t) => t.checkId && checked[t.checkId]).length,
        baseTrophiesTotal: baseTrophies.length,
        trophiesTotal: trophies.length,
        challengesTotal: challenges.length,
      };
    }
    const slList = Array.isArray(comp.socialLinks) ? comp.socialLinks : [];
    const leList = Array.isArray(comp.linkedEpisodes) ? comp.linkedEpisodes : [];
    const fragList = Array.isArray(comp.twilightFragments) ? comp.twilightFragments : [];
    const slMax = slList.filter((s) => s.maxCheckId && checked[s.maxCheckId]).length;
    const slUnlocked = slList.filter((s) => (s.unlockCheckId && checked[s.unlockCheckId]) || (s.maxCheckId && checked[s.maxCheckId])).length;
    const leDone = leList.filter((l) => l.doneCheckId && checked[l.doneCheckId]).length;
    const fragDone = fragList.filter((f) => f.checkId && checked[f.checkId]).length;
    return {
      type: 'p3r',
      quizTotal: (comp.quizzes || []).length,
      slUnlocked,
      slMax,
      slTotal: slList.length,
      leDone,
      leTotal: leList.length,
      fragDone,
      fragTotal: fragList.length,
    };
  }

  function renderAstroTrophyResultsHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const list = (comp && comp.trophies) || [];
    const checked = game.checked || {};
    const term = String(state.companion.abTrophySearch || '').trim().toLowerCase();
    const flt = state.companion.abTrophyFilter || 'all';
    const gradeLabel = { platinum: '白金', gold: '金杯', silver: '银杯', bronze: '铜杯' };
    const filtered = list.filter((t) => {
      const done = !!(t.checkId && checked[t.checkId]);
      if (flt === 'pending' && done) return false;
      if (flt === 'misc' && t.category !== 'misc') return false;
      if (flt === 'dlc' && t.category !== 'dlc') return false;
      if (flt === 'major' && !(t.grade === 'platinum' || t.grade === 'gold' || t.grade === 'silver')) return false;
      if (term) {
        const hay = `${t.name} ${t.en || ''} ${t.desc || ''} ${t.stage || ''}`.toLowerCase();
        if (!hay.includes(term)) return false;
      }
      return true;
    });
    if (!filtered.length) {
      return '<div class="sees-empty">没有匹配到对应奖杯，试试换个关键词或筛选条件。</div>';
    }
    return `
      <div class="sees-sl-grid">
        ${filtered.map((t) => {
          const isDone = !!(t.checkId && checked[t.checkId]);
          const g = t.grade || 'bronze';
          return `
            <div class="sees-sl-card${isDone ? ' is-max' : ''}" data-ab-trophy-card="${escapeHtml(t.checkId || '')}" data-ab-trophy-cat="${escapeHtml(t.category || '')}">
              <div class="sees-sl-head">
                ${t.checkId ? `<label class="check-inline" style="min-width:0;gap:7px;"><input type="checkbox" data-sees-frag-id="${escapeHtml(t.checkId)}"${isDone ? ' checked' : ''} /><span class="sees-sl-name">${escapeHtml(t.name)}</span></label>` : `<span class="sees-sl-name">${escapeHtml(t.name)}</span>`}
                <span class="ab-grade-badge is-${escapeHtml(g)}">${escapeHtml(gradeLabel[g] || g)}</span>
              </div>
              ${t.en ? `<div style="font-size:11px;color:var(--muted);">${escapeHtml(t.en)}</div>` : ''}
              <div class="sees-sl-meta">${escapeHtml(t.desc || '')}</div>
              <div class="sees-sl-foot">
                <span class="sees-status-badge${isDone ? ' is-max' : ''}">${isDone ? '✓ 已解锁' : (t.category === 'dlc' ? '免费更新 DLC' : '本篇白金必拿')}</span>
                ${t.stage ? `<button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(t.stage)}">第 ${escapeHtml(t.stage)} 阶段 →</button>` : ''}
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  function renderAstroCompanionBodyHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    if (!comp || !tab) return '';
    const checked = game.checked || {};

    if (tab === 'warps') {
      const warps = comp.warps || [];
      return `
        <div class="sees-body">
          <div class="sees-sl-grid">
            ${warps.map((w) => {
              const isDone = !!(w.checkId && checked[w.checkId]);
              return `
                <div class="sees-sl-card${isDone ? ' is-max' : ''}">
                  <div class="sees-sl-head">
                    ${w.checkId ? `<label class="check-inline" style="min-width:0;gap:7px;"><input type="checkbox" data-sees-frag-id="${escapeHtml(w.checkId)}"${isDone ? ' checked' : ''} /><span class="sees-roman">${escapeHtml(w.num)}</span><span class="sees-sl-name">${escapeHtml(w.sourceLevel)} → ${escapeHtml(w.targetLevel)}</span></label>` : `<div class="sees-arcana-wrap"><span class="sees-roman">${escapeHtml(w.num)}</span><span class="sees-sl-name">${escapeHtml(w.sourceLevel)} → ${escapeHtml(w.targetLevel)}</span></div>`}
                    <span class="sees-status-badge${isDone ? ' is-max' : ''}">${isDone ? '✓ 已开启' : escapeHtml(w.galaxy)}</span>
                  </div>
                  <div class="sees-sl-meta">${escapeHtml(w.hint)}</div>
                  <div class="sees-sl-foot">
                    <button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(w.stage)}">源关卡：第 ${escapeHtml(w.stage)} 阶段</button>
                    <button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(w.targetStage)}">失落关：第 ${escapeHtml(w.targetStage)} 阶段 →</button>
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        </div>
      `;
    }

    if (tab === 'trophies') {
      const allTr = comp.trophies || [];
      const baseCnt = allTr.filter((t) => t.category !== 'dlc').length;
      const dlcCnt = allTr.length - baseCnt;
      const allLabel = dlcCnt > 0 ? `全部 (${baseCnt}+${dlcCnt}组)` : `全部 (${allTr.length})`;
      const filters = [
        { k: 'all', label: allLabel },
        { k: 'misc', label: '易漏杂项铜杯' },
        { k: 'major', label: '白金 / 金 / 银' },
        { k: 'dlc', label: '免费更新 DLC' },
        { k: 'pending', label: '仅看未解锁' },
      ];
      return `
        <div class="sees-body">
          <div class="sees-toolbar">
            <div class="sees-search-box">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
              <input id="ab-trophy-search" class="sees-search-input" type="search" value="${escapeHtml(state.companion.abTrophySearch)}" placeholder="搜奖杯名 / VIP 角色 / 关卡（如 乌鸦、金蛋、托尔、桐生）..." />
            </div>
          </div>
          <div class="sees-filter-row" style="margin-bottom:10px;">
            ${filters.map((f) => `<button type="button" class="sees-pill${state.companion.abTrophyFilter === f.k ? ' active' : ''}" data-ab-trophy-filter="${escapeHtml(f.k)}">${escapeHtml(f.label)}</button>`).join('')}
          </div>
          <div id="ab-trophy-results">${renderAstroTrophyResultsHtml(game)}</div>
        </div>
      `;
    }

    if (tab === 'galaxies') {
      const galaxies = comp.galaxies || [];
      return `
        <div class="sees-body">
          <div class="sees-tower-grid" style="margin-bottom:0;">
            ${galaxies.map((g) => {
              const isDone = !!(g.checkId && checked[g.checkId]);
              return `
                <div class="sees-block-card${isDone ? ' is-done' : ''}">
                  <div class="sees-sl-head">
                    <span class="sees-sl-name">${escapeHtml(g.name)}</span>
                    <span class="sees-status-badge${isDone ? ' is-max' : ''}">${isDone ? '★ 已全清' : escapeHtml(g.part)}</span>
                  </div>
                  <div class="sees-block-floors">机器人 ${escapeHtml(String(g.bots))} · 拼图 ${escapeHtml(String(g.puzzles))}${g.warps ? ` · 旋涡 ${escapeHtml(String(g.warps))}` : ''}</div>
                  <div class="sees-sl-meta"><strong>首领：</strong>${escapeHtml(g.boss)}</div>
                  <div class="sees-sl-meta">${escapeHtml(g.note)}</div>
                  ${g.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">${escapeHtml(g.en || '')}</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(g.stage)}">第 ${escapeHtml(g.stage)} 阶段 →</button></div>` : ''}
                </div>
              `;
            }).join('')}
          </div>
        </div>
      `;
    }

    if (tab === 'challenges') {
      const list = comp.challenges || [];
      return `
        <div class="sees-body">
          <div class="sees-sl-grid">
            ${list.map((c) => `
              <div class="sees-sl-card">
                <div class="sees-sl-head">
                  <span class="sees-sl-name">${escapeHtml(c.name)}</span>
                  <span class="sees-status-badge is-unlocked">${escapeHtml(c.group)}</span>
                </div>
                <div class="sees-block-floors">${escapeHtml(c.target)}</div>
                <div class="sees-sl-meta">${escapeHtml(c.tip)}</div>
                ${c.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">高难与速通口诀</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(c.stage)}">第 ${escapeHtml(c.stage)} 阶段 →</button></div>` : ''}
              </div>
            `).join('')}
          </div>
        </div>
      `;
    }

    return '';
  }

  function renderCompanionQuizResultsHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const quizzes = (comp && comp.quizzes) || [];
    const qTerm = String(state.companion.quizSearch || '').trim().toLowerCase();
    const filtered = quizzes.filter((q) => {
      if (state.companion.quizMonth !== 'all' && q.month !== state.companion.quizMonth) return false;
      if (state.companion.quizExamOnly && !q.exam) return false;
      if (qTerm) {
        const hay = `${q.date} ${q.question} ${q.answer} ${q.note || ''}`.toLowerCase();
        if (!hay.includes(qTerm)) return false;
      }
      return true;
    });
    if (!filtered.length) {
      return '<div class="sees-empty">没有匹配到对应课堂或考试题目，试试换个日期或关键词。</div>';
    }
    return `
      <div class="sees-quiz-grid">
        ${filtered.map((q) => `
          <div class="sees-quiz-card${q.exam ? ' is-exam' : ''}">
            <div class="sees-quiz-top">
              <span class="sees-date-tag">${escapeHtml(q.date)}</span>
              ${q.exam ? `<span class="sees-exam-badge">${escapeHtml(q.examLabel || '考试')}</span>` : ''}
            </div>
            <div class="sees-quiz-q">${escapeHtml(q.question)}</div>
            <div class="sees-quiz-a">${escapeHtml(q.answer)}</div>
            ${q.note ? `<div class="sees-quiz-note">${escapeHtml(q.note)}</div>` : ''}
          </div>
        `).join('')}
      </div>
    `;
  }

  function renderCompanionBodyHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    if (!comp || !tab) return '';
    const checked = game.checked || {};

    if (tab === 'quiz') {
      const quizzes = comp.quizzes || [];
      const months = ['all', '4月', '5月', '6月', '7月', '9月', '10月', '11月', '12月', '1月'];
      return `
        <div class="sees-body">
          <div class="sees-toolbar">
            <div class="sees-search-box">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
              <input id="sees-quiz-search" class="sees-search-input" type="search" value="${escapeHtml(state.companion.quizSearch)}" placeholder="搜日期 / 题目 / 简中答案（如 5/19、毕达哥拉斯、维纳斯）..." />
            </div>
            <button type="button" class="sees-pill${state.companion.quizExamOnly ? ' active' : ''}" data-sees-exam-toggle="1">仅看期中/期末考</button>
          </div>
          <div class="sees-filter-row" style="margin-bottom:10px;">
            ${months.map((m) => `<button type="button" class="sees-pill${state.companion.quizMonth === m ? ' active' : ''}" data-sees-month="${escapeHtml(m)}">${m === 'all' ? `全部 (${quizzes.length})` : escapeHtml(m)}</button>`).join('')}
          </div>
          <div id="sees-quiz-results">${renderCompanionQuizResultsHtml(game)}</div>
        </div>
      `;
    }

    if (tab === 'sl') {
      const list = comp.socialLinks || [];
      const filters = [
        { k: 'all', label: `全部 (${list.length})` },
        { k: 'school', label: '校内优先' },
        { k: 'town', label: '校外 / 假日' },
        { k: 'night', label: '夜间' },
        { k: 'auto', label: '剧情自动' },
        { k: 'pending', label: '仅看未 MAX' },
      ];
      const filtered = list.filter((s) => {
        const isMax = !!(s.maxCheckId && checked[s.maxCheckId]);
        if (state.companion.slFilter === 'pending') return !isMax;
        if (state.companion.slFilter !== 'all' && s.category !== state.companion.slFilter) return false;
        return true;
      });
      return `
        <div class="sees-body">
          <div class="sees-filter-row" style="margin-bottom:10px;">
            ${filters.map((f) => `<button type="button" class="sees-pill${state.companion.slFilter === f.k ? ' active' : ''}" data-sees-sl-filter="${escapeHtml(f.k)}">${escapeHtml(f.label)}</button>`).join('')}
          </div>
          ${filtered.length ? `
            <div class="sees-sl-grid">
              ${filtered.map((s) => {
                const isMax = !!(s.maxCheckId && checked[s.maxCheckId]);
                const isUnlocked = isMax || !!(s.unlockCheckId && checked[s.unlockCheckId]);
                const cls = isMax ? ' is-max' : (isUnlocked ? ' is-unlocked' : '');
                const badgeText = isMax ? '★ MAX' : (isUnlocked ? '已建联' : '未建联');
                const badgeCls = isMax ? ' is-max' : (isUnlocked ? ' is-unlocked' : '');
                const targetStage = isUnlocked && s.maxStage ? s.maxStage : s.unlockStage;
                const jumpText = isUnlocked && s.maxStage ? `第 ${s.maxStage} 阶段满级` : (s.unlockStage ? `第 ${s.unlockStage} 阶段建联` : '');
                return `
                  <div class="sees-sl-card${cls}">
                    <div class="sees-sl-head">
                      <div class="sees-arcana-wrap">
                        <span class="sees-roman">${escapeHtml(s.roman)}</span>
                        <span class="sees-sl-name">${escapeHtml(s.arcana)} · ${escapeHtml(s.name)}</span>
                      </div>
                      <span class="sees-status-badge${badgeCls}">${badgeText}</span>
                    </div>
                    <div class="sees-sl-meta">${escapeHtml(s.unlock)}</div>
                    <div class="sees-sl-days">
                      ${(s.days || []).map((d) => `<span class="sees-day-dot">${escapeHtml(d)}</span>`).join('')}
                    </div>
                    ${s.warning ? `<div class="sees-sl-warn">${escapeHtml(s.warning)}</div>` : ''}
                    <div class="sees-sl-foot">
                      <span style="color:var(--muted);">${escapeHtml(s.persona || '')}</span>
                      ${targetStage ? `<button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(targetStage)}">${escapeHtml(jumpText)} →</button>` : ''}
                    </div>
                  </div>
                `;
              }).join('')}
            </div>
          ` : '<div class="sees-empty">当前筛选下已全部达成 MAX！</div>'}
        </div>
      `;
    }

    if (tab === 'linked') {
      const list = comp.linkedEpisodes || [];
      return `
        <div class="sees-body">
          <div class="sees-le-grid">
            ${list.map((le) => {
              const isDone = !!(le.doneCheckId && checked[le.doneCheckId]);
              return `
                <div class="sees-le-card${isDone ? ' is-done' : ''}">
                  <div class="sees-sl-head">
                    <span class="sees-sl-name">${escapeHtml(le.name)}</span>
                    <span class="sees-status-badge${isDone ? ' is-max' : ''}">${isDone ? '★ 已完结' : `解锁：${escapeHtml(le.persona)}`}</span>
                  </div>
                  ${le.warning ? `<div class="sees-sl-warn">${escapeHtml(le.warning)}</div>` : ''}
                  <div class="sees-le-eps">
                    ${(le.episodes || []).map((ep) => `
                      <div class="sees-le-ep">
                        <strong>${escapeHtml(ep.label)}</strong>
                        <span>${escapeHtml(ep.window)}</span>
                      </div>
                    `).join('')}
                  </div>
                  ${le.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">终极面具：${escapeHtml(le.persona)}</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(le.stage)}">查看关键阶段 →</button></div>` : ''}
                </div>
              `;
            }).join('')}
          </div>
        </div>
      `;
    }

    if (tab === 'tartarus') {
      const blocks = comp.tartarusBlocks || [];
      const frags = comp.twilightFragments || [];
      const fragDone = frags.filter((f) => f.checkId && checked[f.checkId]).length;
      return `
        <div class="sees-body">
          <div class="sees-tower-grid">
            ${blocks.map((b) => {
              const isDone = !!(b.checkId && checked[b.checkId]);
              return `
                <div class="sees-block-card${isDone ? ' is-done' : ''}">
                  <div class="sees-sl-head">
                    <span class="sees-sl-name">${escapeHtml(b.name)}</span>
                    <span class="sees-status-badge${isDone ? ' is-max' : ''}">${isDone ? '✓ 已突破' : escapeHtml(b.openDate)}</span>
                  </div>
                  <div class="sees-block-floors">${escapeHtml(b.floors)} · 满月：${escapeHtml(b.boss)}</div>
                  <div class="sees-sl-meta">${escapeHtml(b.note)}</div>
                  ${b.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">门槛：${escapeHtml(b.border)}</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(b.stage)}">第 ${escapeHtml(b.stage)} 阶段 →</button></div>` : ''}
                </div>
              `;
            }).join('')}
          </div>
          ${frags.length ? `
            <div class="sees-frag-head">
              <span>城市隐藏黄昏碎片全 17 枚（直接勾选实时云同步）</span>
              <span class="sees-live-chip">${fragDone} / ${frags.length} 枚</span>
            </div>
            <div class="sees-frag-grid">
              ${frags.map((f) => {
                const isC = !!(f.checkId && checked[f.checkId]);
                return `
                  <label class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(f.checkId)}">
                    <input type="checkbox" data-sees-frag-id="${escapeHtml(f.checkId)}"${isC ? ' checked' : ''} />
                    <span class="sees-frag-loc"><span class="sees-frag-area">${escapeHtml(f.area)}</span>${escapeHtml(f.spot)}${f.note ? `（${escapeHtml(f.note)}）` : ''}</span>
                  </label>
                `;
              }).join('')}
            </div>
          ` : ''}
        </div>
      `;
    }

    return '';
  }

  function renderDq7rCompanionResultsHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    const checked = game.checked || {};
    const term = String(state.companion.dqSearch || '').trim().toLowerCase();
    const flt = state.companion.dqFilter || 'all';

    if (tab === 'tablets') {
      const list = (comp.tablets || []).filter((t) => {
        const done = !!(t.checkId && checked[t.checkId]);
        if (flt === 'pending' && done) return false;
        if ((flt === '过去' || flt === '现代') && t.era !== flt) return false;
        if (term && !`${t.no} ${t.era} ${t.color || ''} ${t.loc} ${t.how}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到神奇石板。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((t) => {
            const isC = !!(t.checkId && checked[t.checkId]);
            return `
              <div class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(t.checkId || '')}">
                <label class="check-inline" style="min-width:0;flex:1;gap:7px;cursor:pointer;">
                  ${t.checkId ? `<input type="checkbox" data-sees-frag-id="${escapeHtml(t.checkId)}"${isC ? ' checked' : ''} />` : ''}
                  <span class="sees-frag-loc"><span class="sees-frag-area">#${escapeHtml(String(t.no))} · ${escapeHtml(t.era)} · ${escapeHtml(t.color || '石板')}</span>${escapeHtml(t.loc)}：${escapeHtml(t.how)}</span>
                </label>
                ${t.stage ? `<button type="button" class="sees-jump-btn" style="flex:0 0 auto;margin-left:6px;" data-sees-jump-stage="${escapeHtml(t.stage)}">阶段${escapeHtml(t.stage)}</button>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      `;
    }

    if (tab === 'medals') {
      const list = (comp.medals || []).filter((m) => {
        const done = !!(m.checkId && checked[m.checkId]);
        if (flt === 'pending' && done) return false;
        if (flt === 'key' && !m.keyReq) return false;
        if ((flt === '过去' || flt === '现代') && m.era !== flt) return false;
        if (term && !`${m.no} ${m.flowNo || ''} ${m.era} ${m.loc} ${m.how} ${m.keyReq || ''}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到小徽章。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((m) => {
            const isC = !!(m.checkId && checked[m.checkId]);
            return `
              <div class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(m.checkId || '')}">
                <label class="check-inline" style="min-width:0;flex:1;gap:7px;cursor:pointer;">
                  ${m.checkId ? `<input type="checkbox" data-sees-frag-id="${escapeHtml(m.checkId)}"${isC ? ' checked' : ''} />` : ''}
                  <span class="sees-frag-loc"><span class="sees-frag-area">#${escapeHtml(String(m.no))} · ${escapeHtml(m.era)}${m.keyReq ? ` · 需${escapeHtml(m.keyReq)}` : ''}</span>${escapeHtml(m.loc)}：${escapeHtml(m.how)}</span>
                </label>
                ${m.stage ? `<button type="button" class="sees-jump-btn" style="flex:0 0 auto;margin-left:6px;" data-sees-jump-stage="${escapeHtml(m.stage)}">阶段${escapeHtml(m.stage)}</button>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      `;
    }

    if (tab === 'vocations') {
      const list = (comp.vocations || []).filter((v) => {
        if (flt !== 'all' && v.tier !== flt) return false;
        if (term && !`${v.name} ${v.unlock || ''} ${v.burst} ${v.effect}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到职业或潜能爆发。</div>';
      return `
        <div class="sees-sl-grid">
          ${list.map((v) => `
            <div class="sees-sl-card${v.tier === 'ultimate' ? ' is-max' : ''}">
              <div class="sees-sl-head">
                <span class="sees-sl-name">${escapeHtml(v.name)}</span>
                <span class="sees-status-badge${v.tier === 'ultimate' ? ' is-max' : ''}">${escapeHtml(v.tierLabel || v.tier)}</span>
              </div>
              <div class="sees-block-floors">潜能爆发：${escapeHtml(v.burst)}</div>
              <div class="sees-sl-meta">${escapeHtml(v.effect)}</div>
              ${v.unlock ? `<div class="sees-sl-foot"><span style="color:var(--muted);">解锁：${escapeHtml(v.unlock)}</span></div>` : ''}
            </div>
          `).join('')}
        </div>
      `;
    }

    if (tab === 'puzzles') {
      const list = (comp.puzzles || []).filter((p) => {
        if (term && !`${p.name} ${p.group} ${p.target} ${p.tip}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到解谜或 Boss 口诀。</div>';
      return `
        <div class="sees-sl-grid">
          ${list.map((p) => `
            <div class="sees-sl-card">
              <div class="sees-sl-head">
                <span class="sees-sl-name">${escapeHtml(p.name)}</span>
                <span class="sees-status-badge is-unlocked">${escapeHtml(p.group)}</span>
              </div>
              <div class="sees-block-floors">${escapeHtml(p.target)}</div>
              <div class="sees-sl-meta">${escapeHtml(p.tip)}</div>
              ${p.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">实机核验速查</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(p.stage)}">第 ${escapeHtml(p.stage)} 阶段 →</button></div>` : ''}
            </div>
          `).join('')}
        </div>
      `;
    }

    return '';
  }

  function renderDq7rCompanionBodyHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    if (!comp || !tab) return '';
    const filterMap = {
      tablets: [
        { k: 'all', label: `全部 (${(comp.tablets || []).length})` },
        { k: '过去', label: '过去时空' },
        { k: '现代', label: '现代时空' },
        { k: 'pending', label: '仅看未收' },
      ],
      medals: [
        { k: 'all', label: '全部 (100枚)' },
        { k: '过去', label: '过去时空' },
        { k: '现代', label: '现代时空' },
        { k: 'key', label: '需钥匙' },
        { k: 'pending', label: '仅看未收' },
      ],
      vocations: [
        { k: 'all', label: `全部 (${(comp.vocations || []).length})` },
        { k: 'starter', label: '初始' },
        { k: 'basic', label: '基本' },
        { k: 'advanced', label: '高阶' },
        { k: 'ultimate', label: '终极' },
      ],
      puzzles: [],
    };
    const placeholderMap = {
      tablets: '搜石板编号、地点或颜色（如：东方塔、井底、斗技场、银、金）...',
      medals: '搜小徽章序号、地点或钥匙（如：墓碑、死地、最后的钥匙、#94）...',
      vocations: '搜职业、潜能爆发或转职条件（如：神之手、分身、勇者、魔力暴走）...',
      puzzles: '搜机关解谜、猜人答案或 Boss 弱点（如：狮龟鹰蛇、左牛马犬、金字塔、修罗）...',
    };
    const filters = filterMap[tab] || [];
    return `
      <div class="sees-body">
        <div class="sees-toolbar">
          <div class="sees-search-box">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input id="dq-comp-search" class="sees-search-input" type="search" value="${escapeHtml(state.companion.dqSearch)}" placeholder="${escapeHtml(placeholderMap[tab] || '输入关键词检索...')}" />
          </div>
        </div>
        ${filters.length ? `
          <div class="sees-filter-row" style="margin-bottom:10px;">
            ${filters.map((f) => `<button type="button" class="sees-pill${state.companion.dqFilter === f.k ? ' active' : ''}" data-dq-comp-filter="${escapeHtml(f.k)}">${escapeHtml(f.label)}</button>`).join('')}
          </div>
        ` : ''}
        <div id="dq-comp-results">${renderDq7rCompanionResultsHtml(game)}</div>
      </div>
    `;
  }

  function renderYk3CompanionResultsHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    const checked = game.checked || {};
    const term = String(state.companion.ykSearch || '').trim().toLowerCase();
    const flt = state.companion.ykFilter || 'all';

    if (tab === 'substories') {
      const list = (comp.substories || []).filter((s) => {
        const done = !!(s.checkId && checked[s.checkId]);
        if (flt === 'pending' && done) return false;
        if (flt === 'recruit' && !s.recruit) return false;
        if ((flt === '琉球街' || flt === '神室町') && s.area !== flt) return false;
        if (term && !`${s.no} ${s.name} ${s.unlock} ${s.area} ${s.loc} ${s.tip} ${s.recruit || ''}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到支线剧情。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((s) => {
            const isC = !!(s.checkId && checked[s.checkId]);
            return `
              <div class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(s.checkId || '')}">
                <label class="check-inline" style="min-width:0;flex:1;gap:7px;cursor:pointer;">
                  ${s.checkId ? `<input type="checkbox" data-sees-frag-id="${escapeHtml(s.checkId)}"${isC ? ' checked' : ''} />` : ''}
                  <span class="sees-frag-loc"><span class="sees-frag-area">#${escapeHtml(String(s.no).padStart(2, '0'))} · ${escapeHtml(s.area)}${s.recruit ? ` · 招募${escapeHtml(s.recruit)}` : ''}</span>${escapeHtml(s.name)}（${escapeHtml(s.loc)}）— ${escapeHtml(s.tip)}</span>
                </label>
                ${s.stage ? `<button type="button" class="sees-jump-btn" style="flex:0 0 auto;margin-left:6px;" data-sees-jump-stage="${escapeHtml(s.stage)}">阶段${escapeHtml(s.stage)}</button>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      `;
    }

    if (tab === 'lockers') {
      const list = (comp.lockers || []).filter((l) => {
        const done = !!(l.checkId && checked[l.checkId]);
        if (flt === 'pending' && done) return false;
        if (flt === 'ryukyu' && l.cityKey !== 'ryukyu') return false;
        if (flt === 'kamurocho' && l.cityKey !== 'kamurocho') return false;
        if (flt === 'high' && !l.isHigh) return false;
        if (term && !`${l.code} ${l.city} ${l.loc} ${l.special || ''} ${l.reward}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到寄存箱钥匙。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((l) => {
            const isC = !!(l.checkId && checked[l.checkId]);
            return `
              <div class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(l.checkId || '')}">
                <label class="check-inline" style="min-width:0;flex:1;gap:7px;cursor:pointer;">
                  ${l.checkId ? `<input type="checkbox" data-sees-frag-id="${escapeHtml(l.checkId)}"${isC ? ' checked' : ''} />` : ''}
                  <span class="sees-frag-loc"><span class="sees-frag-area">${escapeHtml(l.city)} ${escapeHtml(l.code)}${l.isHigh ? ' · 高空L2+R2' : ''} · 5把同组</span>${escapeHtml(l.loc)} → ${escapeHtml(l.reward)}</span>
                </label>
                ${l.stage ? `<button type="button" class="sees-jump-btn" style="flex:0 0 auto;margin-left:6px;" data-sees-jump-stage="${escapeHtml(l.stage)}">阶段${escapeHtml(l.stage)}</button>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      `;
    }

    if (tab === 'bosses') {
      const grpLabel = { story: '本篇主线', amon: '双亚门终战', darkties: '外传/生存战' };
      const list = (comp.bosses || []).filter((b) => {
        if (flt !== 'all' && b.group !== flt) return false;
        if (term && !`${b.name} ${b.loc || ''} ${b.weak || ''} ${b.tip || ''}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到 Boss 或试炼记录。</div>';
      return `
        <div class="sees-sl-grid">
          ${list.map((b) => `
            <div class="sees-sl-card${b.star ? ' is-max' : ''}">
              <div class="sees-sl-head">
                <span class="sees-sl-name">${escapeHtml(b.name)}</span>
                <span class="sees-status-badge${b.star ? ' is-max' : ' is-unlocked'}">${escapeHtml(grpLabel[b.group] || '核心首领')}</span>
              </div>
              <div class="sees-block-floors">${escapeHtml(b.loc || '')} · 破法：${escapeHtml(b.weak || '')}</div>
              <div class="sees-sl-meta">${escapeHtml(b.tip || '')}</div>
              ${b.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">实机破招速查</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(b.stage)}">第 ${escapeHtml(b.stage)} 阶段 →</button></div>` : ''}
            </div>
          `).join('')}
        </div>
      `;
    }

    if (tab === 'trophies') {
      const gradeZh = { platinum: '白金', gold: '金杯', silver: '银杯', bronze: '铜杯' };
      const list = (comp.trophies || []).filter((t) => {
        const done = !!(t.checkId && checked[t.checkId]);
        if (flt === 'pending' && done) return false;
        if (flt === 'high' && t.grade === 'bronze') return false;
        if (flt === 'darkties' && t.cat !== 'darkties') return false;
        if (term && !`${t.no} ${t.name} ${t.desc} ${t.tip || ''}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到奖杯记录。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((t) => {
            const isC = !!(t.checkId && checked[t.checkId]);
            return `
              <div class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(t.checkId || '')}">
                <label class="check-inline" style="min-width:0;flex:1;gap:7px;cursor:pointer;">
                  ${t.checkId ? `<input type="checkbox" data-sees-frag-id="${escapeHtml(t.checkId)}"${isC ? ' checked' : ''} />` : ''}
                  <span class="sees-frag-loc"><span class="sees-frag-area">#${escapeHtml(String(t.no).padStart(2, '0'))} · ${escapeHtml(gradeZh[t.grade] || '奖杯')}</span>${escapeHtml(t.name)} — ${escapeHtml(t.desc)}</span>
                </label>
                ${t.stage ? `<button type="button" class="sees-jump-btn" style="flex:0 0 auto;margin-left:6px;" data-sees-jump-stage="${escapeHtml(t.stage)}">阶段${escapeHtml(t.stage)}</button>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      `;
    }

    return '';
  }

  function renderYk3CompanionBodyHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    if (!comp || !tab) return '';
    const filterMap = {
      substories: [
        { k: 'all', label: `全部 (${(comp.substories || []).length})` },
        { k: '琉球街', label: '琉球街' },
        { k: '神室町', label: '神室町' },
        { k: 'recruit', label: '招队友' },
        { k: 'pending', label: '仅看未清' },
      ],
      lockers: [
        { k: 'all', label: '双城全部 (100)' },
        { k: 'ryukyu', label: '琉球街 (50)' },
        { k: 'kamurocho', label: '神室町 (50)' },
        { k: 'high', label: '高空 x5' },
        { k: 'pending', label: '仅看未收' },
      ],
      bosses: [
        { k: 'all', label: `全部 (${(comp.bosses || []).length})` },
        { k: 'story', label: '本篇主线' },
        { k: 'amon', label: '双亚门' },
        { k: 'darkties', label: '外传/生存战' },
      ],
      trophies: [
        { k: 'all', label: `全部 (${(comp.trophies || []).length})` },
        { k: 'high', label: '白金/银杯' },
        { k: 'darkties', label: '外传专属' },
        { k: 'pending', label: '仅看未解锁' },
      ],
    };
    const placeholderMap = {
      substories: '搜支线名、编号、选项或队友（如：冲绳面条、冲浪者、阿现、韩流、亚门）...',
      lockers: '搜钥匙编号、地标或奖励（如：F4、F5、真岛像、雪月花、西公园）...',
      bosses: '搜 Boss、招式或地点（如：神田、真岛、刘家龙、峰义孝、亚门、800%）...',
      trophies: '搜奖杯名或条件（如：尽得真传、苦瓜、神田、地狱生存战、像个傻瓜）...',
    };
    const filters = filterMap[tab] || [];
    return `
      <div class="sees-body">
        <div class="sees-toolbar">
          <div class="sees-search-box">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input id="yk-comp-search" class="sees-search-input" type="search" value="${escapeHtml(state.companion.ykSearch)}" placeholder="${escapeHtml(placeholderMap[tab] || '输入关键词检索...')}" />
          </div>
        </div>
        ${filters.length ? `
          <div class="sees-filter-row" style="margin-bottom:10px;">
            ${filters.map((f) => `<button type="button" class="sees-pill${state.companion.ykFilter === f.k ? ' active' : ''}" data-yk-comp-filter="${escapeHtml(f.k)}">${escapeHtml(f.label)}</button>`).join('')}
          </div>
        ` : ''}
        <div id="yk-comp-results">${renderYk3CompanionResultsHtml(game)}</div>
      </div>
    `;
  }

  function renderNioh3CompanionResultsHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    const checked = game.checked || {};
    const term = String(state.companion.n3Search || '').trim().toLowerCase();
    const flt = state.companion.n3Filter || 'all';

    if (tab === 'myths') {
      const list = (comp.myths || []).filter((m) => {
        const done = !!(m.checkId && checked[m.checkId]);
        if (flt === 'pending' && done) return false;
        if (['sengoku', 'heian', 'bakumatsu'].includes(flt) && m.eraKey !== flt) return false;
        if (term && !`${m.no} ${m.era} ${m.name} ${m.loc} ${m.req} ${m.reward} ${m.tip}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到奇谭支线。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((m) => {
            const isC = !!(m.checkId && checked[m.checkId]);
            return `
              <div class="sees-frag-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(m.checkId || '')}">
                <label class="check-inline" style="min-width:0;flex:1;gap:7px;cursor:pointer;">
                  ${m.checkId ? `<input type="checkbox" data-sees-frag-id="${escapeHtml(m.checkId)}"${isC ? ' checked' : ''} />` : ''}
                  <span class="sees-frag-loc"><span class="sees-frag-area">#${escapeHtml(String(m.no).padStart(2, '0'))} · ${escapeHtml(m.era)}</span>${escapeHtml(m.name)}（${escapeHtml(m.loc)}）— ${escapeHtml(m.tip)}</span>
                </label>
                ${m.stage ? `<button type="button" class="sees-jump-btn" style="flex:0 0 auto;margin-left:6px;" data-sees-jump-stage="${escapeHtml(m.stage)}">阶段${escapeHtml(m.stage)}</button>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      `;
    }

    if (tab === 'skills') {
      const list = (comp.skills || []).filter((s) => {
        if (flt !== 'all' && s.cat !== flt) return false;
        if (term && !`${s.no} ${s.catLabel} ${s.name} ${s.how}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到技能记录。</div>';
      return `
        <div class="sees-frag-grid">
          ${list.map((s) => `
            <div class="sees-frag-row">
              <span class="sees-frag-loc"><span class="sees-frag-area">#${escapeHtml(String(s.no).padStart(3, '0'))} · ${escapeHtml(s.catLabel)}</span><strong>${escapeHtml(s.name)}</strong> — ${escapeHtml(s.how)}</span>
            </div>
          `).join('')}
        </div>
      `;
    }

    if (tab === 'weapons') {
      const list = (comp.weapons || []).filter((w) => {
        if (flt !== 'all' && w.style !== flt) return false;
        if (term && !`${w.name} ${w.styleLabel} ${w.stats} ${w.skills} ${w.combo}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到武器或武技。</div>';
      return `
        <div class="sees-sl-grid">
          ${list.map((w) => `
            <div class="sees-sl-card">
              <div class="sees-sl-head">
                <span class="sees-sl-name">${escapeHtml(w.name)}</span>
                <span class="sees-status-badge is-unlocked">${escapeHtml(w.styleLabel)} · ${escapeHtml(w.stats)}</span>
              </div>
              <div class="sees-block-floors">连招：${escapeHtml(w.combo)}</div>
              <div class="sees-sl-meta">${escapeHtml(w.skills)}</div>
            </div>
          `).join('')}
        </div>
      `;
    }

    if (tab === 'bosses') {
      const grpLabel = { sengoku: '1572 战国', heian: '平安/古代', bakumatsu: '1864 幕末', edo: '江户/野外' };
      const list = (comp.bosses || []).filter((b) => {
        if (flt !== 'all' && b.group !== flt) return false;
        if (term && !`${b.name} ${b.loc || ''} ${b.weak || ''} ${b.tip || ''}`.toLowerCase().includes(term)) return false;
        return true;
      });
      if (!list.length) return '<div class="sees-empty">没有匹配到 BOSS 记录。</div>';
      return `
        <div class="sees-sl-grid">
          ${list.map((b) => `
            <div class="sees-sl-card${b.star ? ' is-max' : ''}">
              <div class="sees-sl-head">
                <span class="sees-sl-name">${escapeHtml(b.name)}</span>
                <span class="sees-status-badge${b.star ? ' is-max' : ' is-unlocked'}">${escapeHtml(grpLabel[b.group] || 'BOSS')}</span>
              </div>
              <div class="sees-block-floors">${escapeHtml(b.loc || '')} · 破法：${escapeHtml(b.weak || '')}</div>
              <div class="sees-sl-meta">${escapeHtml(b.tip || '')}</div>
              ${b.stage ? `<div class="sees-sl-foot"><span style="color:var(--muted);">实机破招速查</span><button type="button" class="sees-jump-btn" data-sees-jump-stage="${escapeHtml(b.stage)}">第 ${escapeHtml(b.stage)} 阶段 →</button></div>` : ''}
            </div>
          `).join('')}
        </div>
      `;
    }

    return '';
  }

  function renderNioh3CompanionBodyHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    const tab = state.companion.tab;
    if (!comp || !tab) return '';
    const filterMap = {
      myths: [
        { k: 'all', label: `全部 (${(comp.myths || []).length})` },
        { k: 'sengoku', label: '战国(15)' },
        { k: 'heian', label: '平安(12)' },
        { k: 'bakumatsu', label: '幕末(11)' },
        { k: 'pending', label: '仅看未清' },
      ],
      skills: [
        { k: 'all', label: `全部 (${(comp.skills || []).length})` },
        { k: 'common', label: '共通(42)' },
        { k: 'samurai', label: '武士(39)' },
        { k: 'ninja', label: '忍者(40)' },
      ],
      weapons: [
        { k: 'all', label: '全部 14 种' },
        { k: 'samurai', label: '武士(7)' },
        { k: 'ninja', label: '忍者(7)' },
      ],
      bosses: [
        { k: 'all', label: `全部 (${(comp.bosses || []).length})` },
        { k: 'sengoku', label: '战国' },
        { k: 'heian', label: '平安/古代' },
        { k: 'bakumatsu', label: '幕末' },
        { k: 'edo', label: '江户/修罗' },
      ],
    };
    const placeholderMap = {
      myths: '搜奇谭名、NPC 或解锁条件（如：铁匠、大太法师、龙麻吕、风魔、巴御前、冲田）...',
      skills: '搜技能名或地点（如：流水、残心、识破、妖姿洞、祇园、商人）...',
      weapons: '搜武器、武技或连招（如：无想剑、飞天剑、手甲、旋棍、鬼舞、番鹰）...',
      bosses: '搜 BOSS、弱点或属性避坑（如：蛇骨婆、武田、源赖朝、涂佛、冲田、血刀修罗）...',
    };
    const filters = filterMap[tab] || [];
    return `
      <div class="sees-body">
        <div class="sees-toolbar">
          <div class="sees-search-box">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input id="n3-comp-search" class="sees-search-input" type="search" value="${escapeHtml(state.companion.n3Search)}" placeholder="${escapeHtml(placeholderMap[tab] || '输入关键词检索...')}" />
          </div>
        </div>
        ${filters.length ? `
          <div class="sees-filter-row" style="margin-bottom:10px;">
            ${filters.map((f) => `<button type="button" class="sees-pill${state.companion.n3Filter === f.k ? ' active' : ''}" data-n3-comp-filter="${escapeHtml(f.k)}">${escapeHtml(f.label)}</button>`).join('')}
          </div>
        ` : ''}
        <div id="n3-comp-results">${renderNioh3CompanionResultsHtml(game)}</div>
      </div>
    `;
  }

  function renderCompanionHubHtml(game) {
    const comp = game && game.meta && game.meta.companion;
    if (!comp) return '';
    ensureCompanionGameScope(game);
    const stats = getCompanionStats(game);
    const activeTab = state.companion.tab;
    if (comp.type === 'nioh3') {
      const n3Tabs = [
        { id: 'myths', label: '38 奇谭支线', count: `${stats.mythsDone}/${stats.mythsTotal}` },
        { id: 'skills', label: '121 技能入手', count: `${stats.skillsTotal}项` },
        { id: 'weapons', label: '14 武器连招', count: `${stats.weaponsTotal}把` },
        { id: 'bosses', label: '19 BOSS 破法', count: `${stats.bossesTotal}战` },
      ];
      return `
        <section id="sees-companion-root" class="sees-hub" aria-label="${escapeHtml(comp.title || '战国阴阳随行卷轴')}">
          <div class="sees-head">
            <div class="sees-brand">
              <div class="sees-emblem" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 17.5L3 6V3h3l11.5 11.5"/><path d="M13 19l6-6"/><path d="M16 16l4 4"/></svg>
              </div>
              <div class="sees-title-wrap">
                <div class="sees-title-row">
                  <h2 class="sees-title">${escapeHtml(comp.title || '战国阴阳随行卷轴')}</h2>
                  <span class="sees-live-chip">奇谭 ${stats.mythsDone}/${stats.mythsTotal} · ${stats.skillsTotal} 技能 · ${stats.weaponsTotal} 武器</span>
                </div>
                <p class="sees-sub">${escapeHtml(comp.subtitle || '随时速查全 38 奇谭（实时勾选同步）、121 项全技能入手表、14 武器连招循环与 19 核心 Boss 破法')}</p>
              </div>
            </div>
            <div class="sees-tabs" role="tablist">
              ${n3Tabs.map((t) => `
                <button type="button" role="tab" aria-selected="${activeTab === t.id ? 'true' : 'false'}" class="sees-tab-btn${activeTab === t.id ? ' active' : ''}" data-sees-tab="${t.id}">
                  <span>${escapeHtml(t.label)}</span>
                  <span class="sees-tab-count">${escapeHtml(t.count)}</span>
                </button>
              `).join('')}
            </div>
          </div>
          ${renderNioh3CompanionBodyHtml(game)}
        </section>
      `;
    }
    if (comp.type === 'yk3') {
      const ykTabs = [
        { id: 'substories', label: '31 支线速查', count: `${stats.subsDone}/${stats.subsTotal}` },
        { id: 'lockers', label: '100 钥匙定位', count: `${stats.lockersDone}/${stats.lockersTotal}` },
        { id: 'bosses', label: 'Boss 与双亚门', count: `${stats.bossesTotal}战` },
        { id: 'trophies', label: '62 白金奖杯', count: `${stats.trophiesDone}/${stats.trophiesTotal}` },
      ];
      return `
        <section id="sees-companion-root" class="sees-hub" aria-label="${escapeHtml(comp.title || '神室 × 琉球随身终端')}">
          <div class="sees-head">
            <div class="sees-brand">
              <div class="sees-emblem" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.5" cy="15.5" r="4.5"/><path d="M11 12l9-9"/><path d="M17 6l3 3"/><path d="M14 9l2 2"/></svg>
              </div>
              <div class="sees-title-wrap">
                <div class="sees-title-row">
                  <h2 class="sees-title">${escapeHtml(comp.title || '神室 × 琉球随身终端')}</h2>
                  <span class="sees-live-chip">支线 ${stats.subsDone}/${stats.subsTotal} · 钥匙 ${stats.lockersDone}/${stats.lockersTotal} · 奖杯 ${stats.trophiesDone}/${stats.trophiesTotal}</span>
                </div>
                <p class="sees-sub">${escapeHtml(comp.subtitle || '随时速查全 31 支线（实时勾选同步）、双城 100 把寄存箱钥匙、核心 Boss 破法与 62 白金奖杯')}</p>
              </div>
            </div>
            <div class="sees-tabs" role="tablist">
              ${ykTabs.map((t) => `
                <button type="button" role="tab" aria-selected="${activeTab === t.id ? 'true' : 'false'}" class="sees-tab-btn${activeTab === t.id ? ' active' : ''}" data-sees-tab="${t.id}">
                  <span>${escapeHtml(t.label)}</span>
                  <span class="sees-tab-count">${escapeHtml(t.count)}</span>
                </button>
              `).join('')}
            </div>
          </div>
          ${renderYk3CompanionBodyHtml(game)}
        </section>
      `;
    }
    if (comp.type === 'dq7r') {
      const dqTabs = [
        { id: 'tablets', label: '71 石板速查', count: `${stats.tabletsDone}/${stats.tabletsTotal}` },
        { id: 'medals', label: '100 小徽章', count: `${stats.medalsDone}/${stats.medalsTotal}` },
        { id: 'vocations', label: '26 职业潜能', count: `${stats.vocationsTotal}职` },
        { id: 'puzzles', label: '解谜与Boss口诀', count: `${stats.puzzlesTotal}条` },
      ];
      return `
        <section id="sees-companion-root" class="sees-hub" aria-label="${escapeHtml(comp.title || '神秘神殿石板罗盘')}">
          <div class="sees-head">
            <div class="sees-brand">
              <div class="sees-emblem" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
              </div>
              <div class="sees-title-wrap">
                <div class="sees-title-row">
                  <h2 class="sees-title">${escapeHtml(comp.title || '神秘神殿石板罗盘')}</h2>
                  <span class="sees-live-chip">石板 ${stats.tabletsDone}/${stats.tabletsTotal} · 小徽章 ${stats.medalsDone}/${stats.medalsTotal}</span>
                </div>
                <p class="sees-sub">${escapeHtml(comp.subtitle || '随时速查全 71 神奇石板、100 小徽章（实时同步勾选）、26 职业潜能爆发与全机关 Boss 破法')}</p>
              </div>
            </div>
            <div class="sees-tabs" role="tablist">
              ${dqTabs.map((t) => `
                <button type="button" role="tab" aria-selected="${activeTab === t.id ? 'true' : 'false'}" class="sees-tab-btn${activeTab === t.id ? ' active' : ''}" data-sees-tab="${t.id}">
                  <span>${escapeHtml(t.label)}</span>
                  <span class="sees-tab-count">${escapeHtml(t.count)}</span>
                </button>
              `).join('')}
            </div>
          </div>
          ${renderDq7rCompanionBodyHtml(game)}
        </section>
      `;
    }
    if (comp.type === 'astro-bot') {
      const abTabs = [
        { id: 'warps', label: '10 失落旋涡', count: `${stats.warpsDone}/${stats.warpsTotal}` },
        { id: 'trophies', label: '白金与DLC奖杯', count: `${stats.baseTrophiesDone}/${stats.baseTrophiesTotal}` },
        { id: 'galaxies', label: '全星系矩阵', count: `${stats.galaxiesDone}/${stats.galaxiesTotal}` },
        { id: 'challenges', label: '虚空与速通口诀', count: `${stats.challengesTotal}条` },
      ];
      return `
        <section id="sees-companion-root" class="sees-hub" aria-label="${escapeHtml(comp.title || 'DualSense 星际导航仪')}">
          <div class="sees-head">
            <div class="sees-brand">
              <div class="sees-emblem" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(-24 12 12)"/><circle cx="12" cy="12" r="2.2" fill="currentColor"/></svg>
              </div>
              <div class="sees-title-wrap">
                <div class="sees-title-row">
                  <h2 class="sees-title">${escapeHtml(comp.title || 'DualSense 星际导航仪')}</h2>
                  <span class="sees-live-chip">旋涡 ${stats.warpsDone}/${stats.warpsTotal} · 本篇奖杯 ${stats.baseTrophiesDone}/${stats.baseTrophiesTotal}</span>
                </div>
                <p class="sees-sub">${escapeHtml(comp.subtitle || '随时速查失落银河 10 处旋涡、全奖杯条件、星系账目与高难虚空破关口诀')}</p>
              </div>
            </div>
            <div class="sees-tabs" role="tablist">
              ${abTabs.map((t) => `
                <button type="button" role="tab" aria-selected="${activeTab === t.id ? 'true' : 'false'}" class="sees-tab-btn${activeTab === t.id ? ' active' : ''}" data-sees-tab="${t.id}">
                  <span>${escapeHtml(t.label)}</span>
                  <span class="sees-tab-count">${escapeHtml(t.count)}</span>
                </button>
              `).join('')}
            </div>
          </div>
          ${renderAstroCompanionBodyHtml(game)}
        </section>
      `;
    }
    const tabs = [
      { id: 'quiz', label: '课堂与考试', count: `${stats.quizTotal}题` },
      { id: 'sl', label: '22 社群排期', count: `${stats.slMax}/${stats.slTotal}` },
      { id: 'linked', label: '6 组联动红线', count: `${stats.leDone}/${stats.leTotal}` },
      { id: 'tartarus', label: '爬塔与碎片', count: `${stats.fragDone}/${stats.fragTotal}` },
    ];
    return `
      <section id="sees-companion-root" class="sees-hub" aria-label="${escapeHtml(comp.title || '随身战术终端')}">
        <div class="sees-head">
          <div class="sees-brand">
            <div class="sees-emblem" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/><path d="M16.5 5.5A7 7 0 0 0 7.5 18.5" opacity=".55"/></svg>
            </div>
            <div class="sees-title-wrap">
              <div class="sees-title-row">
                <h2 class="sees-title">${escapeHtml(comp.title || 'S.E.E.S. 随身战术终端')}</h2>
                <span class="sees-live-chip">社群MAX ${stats.slMax}/${stats.slTotal} · 碎片 ${stats.fragDone}/${stats.fragTotal}</span>
              </div>
              <p class="sees-sub">${escapeHtml(comp.subtitle || '点选下方胶囊随时速查全学年简中答案、社群排期、联动死线与黄昏碎片，支持离线使用')}</p>
            </div>
          </div>
          <div class="sees-tabs" role="tablist">
            ${tabs.map((t) => `
              <button type="button" role="tab" aria-selected="${activeTab === t.id ? 'true' : 'false'}" class="sees-tab-btn${activeTab === t.id ? ' active' : ''}" data-sees-tab="${t.id}">
                <span>${escapeHtml(t.label)}</span>
                <span class="sees-tab-count">${escapeHtml(t.count)}</span>
              </button>
            `).join('')}
          </div>
        </div>
        ${renderCompanionBodyHtml(game)}
      </section>
    `;
  }

  function bindCompanionHub(root, game) {
    if (!root || !game || !game.meta || !game.meta.companion) return;
    root.querySelectorAll('[data-sees-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = btn.getAttribute('data-sees-tab') || '';
        state.companion.tab = state.companion.tab === next ? '' : next;
        state.companion.dqFilter = 'all';
        state.companion.dqSearch = '';
        state.companion.ykFilter = 'all';
        state.companion.ykSearch = '';
        state.companion.n3Filter = 'all';
        state.companion.n3Search = '';
        refreshCompanionHub(game);
      });
    });
    const searchInput = root.querySelector('#sees-quiz-search');
    if (searchInput) {
      let composing = false;
      const applyFilter = () => {
        state.companion.quizSearch = searchInput.value;
        const resEl = root.querySelector('#sees-quiz-results');
        if (resEl) resEl.innerHTML = renderCompanionQuizResultsHtml(game);
      };
      searchInput.addEventListener('compositionstart', () => { composing = true; });
      searchInput.addEventListener('compositionend', () => {
        composing = false;
        applyFilter();
      });
      searchInput.addEventListener('input', () => {
        if (composing) return;
        applyFilter();
      });
    }
    const examBtn = root.querySelector('[data-sees-exam-toggle]');
    if (examBtn) {
      examBtn.addEventListener('click', () => {
        state.companion.quizExamOnly = !state.companion.quizExamOnly;
        examBtn.classList.toggle('active', state.companion.quizExamOnly);
        const resEl = root.querySelector('#sees-quiz-results');
        if (resEl) resEl.innerHTML = renderCompanionQuizResultsHtml(game);
      });
    }
    root.querySelectorAll('[data-sees-month]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.companion.quizMonth = btn.getAttribute('data-sees-month') || 'all';
        root.querySelectorAll('[data-sees-month]').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-sees-month') === state.companion.quizMonth);
        });
        const resEl = root.querySelector('#sees-quiz-results');
        if (resEl) resEl.innerHTML = renderCompanionQuizResultsHtml(game);
      });
    });
    root.querySelectorAll('[data-sees-sl-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.companion.slFilter = btn.getAttribute('data-sees-sl-filter') || 'all';
        refreshCompanionHub(game);
      });
    });
    root.querySelectorAll('[data-sees-jump-stage]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
        const sid = btn.getAttribute('data-sees-jump-stage');
        if (!sid) return;
        if (sid === state.currentStageId) {
          const el = $('master-checklist');
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
          return;
        }
        openStage(game.id, sid);
        window.scrollTo({ top: 0, behavior: 'smooth' });
      });
    });
    const abSearch = root.querySelector('#ab-trophy-search');
    if (abSearch) {
      let abComposing = false;
      const applyAb = () => {
        state.companion.abTrophySearch = abSearch.value;
        const resEl = root.querySelector('#ab-trophy-results');
        if (resEl) {
          resEl.innerHTML = renderAstroTrophyResultsHtml(game);
          resEl.querySelectorAll('input[data-sees-frag-id]').forEach((inp) => {
            inp.addEventListener('change', () => {
              const id = inp.getAttribute('data-sees-frag-id');
              if (id) applyLocalToggle(game, [{ id, checked: inp.checked }]);
            });
          });
          resEl.querySelectorAll('[data-sees-jump-stage]').forEach((btn) => {
            btn.addEventListener('click', () => {
              const sid = btn.getAttribute('data-sees-jump-stage');
              if (!sid) return;
              if (sid === state.currentStageId) {
                const el = $('master-checklist');
                if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
                return;
              }
              openStage(game.id, sid);
              window.scrollTo({ top: 0, behavior: 'smooth' });
            });
          });
        }
      };
      abSearch.addEventListener('compositionstart', () => { abComposing = true; });
      abSearch.addEventListener('compositionend', () => { abComposing = false; applyAb(); });
      abSearch.addEventListener('input', () => { if (!abComposing) applyAb(); });
    }
    root.querySelectorAll('[data-ab-trophy-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.companion.abTrophyFilter = btn.getAttribute('data-ab-trophy-filter') || 'all';
        refreshCompanionHub(game);
      });
    });
    const dqSearch = root.querySelector('#dq-comp-search');
    if (dqSearch) {
      let dqComp = false;
      const bindDqResults = (resEl) => {
        resEl.querySelectorAll('input[data-sees-frag-id]').forEach((inp) => {
          inp.addEventListener('change', () => {
            const id = inp.getAttribute('data-sees-frag-id');
            if (id) applyLocalToggle(game, [{ id, checked: inp.checked }]);
          });
        });
        resEl.querySelectorAll('[data-sees-jump-stage]').forEach((btn) => {
          btn.addEventListener('click', (e) => {
            if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
            const sid = btn.getAttribute('data-sees-jump-stage');
            if (!sid) return;
            if (sid === state.currentStageId) {
              const el = $('master-checklist');
              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
              return;
            }
            openStage(game.id, sid);
            window.scrollTo({ top: 0, behavior: 'smooth' });
          });
        });
      };
      const applyDq = () => {
        state.companion.dqSearch = dqSearch.value;
        const resEl = root.querySelector('#dq-comp-results');
        if (resEl) {
          resEl.innerHTML = renderDq7rCompanionResultsHtml(game);
          bindDqResults(resEl);
        }
      };
      dqSearch.addEventListener('compositionstart', () => { dqComp = true; });
      dqSearch.addEventListener('compositionend', () => { dqComp = false; applyDq(); });
      dqSearch.addEventListener('input', () => { if (!dqComp) applyDq(); });
    }
    root.querySelectorAll('[data-dq-comp-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.companion.dqFilter = btn.getAttribute('data-dq-comp-filter') || 'all';
        refreshCompanionHub(game);
      });
    });
    const ykSearch = root.querySelector('#yk-comp-search');
    if (ykSearch) {
      let ykComp = false;
      const bindYkResults = (resEl) => {
        resEl.querySelectorAll('input[data-sees-frag-id]').forEach((inp) => {
          inp.addEventListener('change', () => {
            const id = inp.getAttribute('data-sees-frag-id');
            if (id) applyLocalToggle(game, [{ id, checked: inp.checked }]);
          });
        });
        resEl.querySelectorAll('[data-sees-jump-stage]').forEach((btn) => {
          btn.addEventListener('click', (e) => {
            if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
            const sid = btn.getAttribute('data-sees-jump-stage');
            if (!sid) return;
            if (sid === state.currentStageId) {
              const el = $('master-checklist');
              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
              return;
            }
            openStage(game.id, sid);
            window.scrollTo({ top: 0, behavior: 'smooth' });
          });
        });
      };
      const applyYk = () => {
        state.companion.ykSearch = ykSearch.value;
        const resEl = root.querySelector('#yk-comp-results');
        if (resEl) {
          resEl.innerHTML = renderYk3CompanionResultsHtml(game);
          bindYkResults(resEl);
        }
      };
      ykSearch.addEventListener('compositionstart', () => { ykComp = true; });
      ykSearch.addEventListener('compositionend', () => { ykComp = false; applyYk(); });
      ykSearch.addEventListener('input', () => { if (!ykComp) applyYk(); });
    }
    root.querySelectorAll('[data-yk-comp-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.companion.ykFilter = btn.getAttribute('data-yk-comp-filter') || 'all';
        refreshCompanionHub(game);
      });
    });
    const n3Search = root.querySelector('#n3-comp-search');
    if (n3Search) {
      let n3Comp = false;
      const bindN3Results = (resEl) => {
        resEl.querySelectorAll('input[data-sees-frag-id]').forEach((inp) => {
          inp.addEventListener('change', () => {
            const id = inp.getAttribute('data-sees-frag-id');
            if (id) applyLocalToggle(game, [{ id, checked: inp.checked }]);
          });
        });
        resEl.querySelectorAll('[data-sees-jump-stage]').forEach((btn) => {
          btn.addEventListener('click', (e) => {
            if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
            const sid = btn.getAttribute('data-sees-jump-stage');
            if (!sid) return;
            if (sid === state.currentStageId) {
              const el = $('master-checklist');
              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
              return;
            }
            openStage(game.id, sid);
            window.scrollTo({ top: 0, behavior: 'smooth' });
          });
        });
      };
      const applyN3 = () => {
        state.companion.n3Search = n3Search.value;
        const resEl = root.querySelector('#n3-comp-results');
        if (resEl) {
          resEl.innerHTML = renderNioh3CompanionResultsHtml(game);
          bindN3Results(resEl);
        }
      };
      n3Search.addEventListener('compositionstart', () => { n3Comp = true; });
      n3Search.addEventListener('compositionend', () => { n3Comp = false; applyN3(); });
      n3Search.addEventListener('input', () => { if (!n3Comp) applyN3(); });
    }
    root.querySelectorAll('[data-n3-comp-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.companion.n3Filter = btn.getAttribute('data-n3-comp-filter') || 'all';
        refreshCompanionHub(game);
      });
    });
    root.querySelectorAll('input[data-sees-frag-id]').forEach((inp) => {
      inp.addEventListener('change', () => {
        const id = inp.getAttribute('data-sees-frag-id');
        if (id) applyLocalToggle(game, [{ id, checked: inp.checked }]);
      });
    });
  }

  function updateCompanionLiveCounts(root, game) {
    const stats = getCompanionStats(game);
    if (!root || !stats) return;
    const chip = root.querySelector('.sees-title-row .sees-live-chip');
    if (stats.type === 'nioh3') {
      if (chip) chip.textContent = `奇谭 ${stats.mythsDone}/${stats.mythsTotal} · ${stats.skillsTotal} 技能 · ${stats.weaponsTotal} 武器`;
      const n3Map = {
        myths: `${stats.mythsDone}/${stats.mythsTotal}`,
        skills: `${stats.skillsTotal}项`,
        weapons: `${stats.weaponsTotal}把`,
        bosses: `${stats.bossesTotal}战`,
      };
      Object.entries(n3Map).forEach(([tabId, txt]) => {
        const cnt = root.querySelector(`[data-sees-tab="${tabId}"] .sees-tab-count`);
        if (cnt) cnt.textContent = txt;
      });
      return;
    }
    if (stats.type === 'yk3') {
      if (chip) chip.textContent = `支线 ${stats.subsDone}/${stats.subsTotal} · 钥匙 ${stats.lockersDone}/${stats.lockersTotal} · 奖杯 ${stats.trophiesDone}/${stats.trophiesTotal}`;
      const ykMap = {
        substories: `${stats.subsDone}/${stats.subsTotal}`,
        lockers: `${stats.lockersDone}/${stats.lockersTotal}`,
        bosses: `${stats.bossesTotal}战`,
        trophies: `${stats.trophiesDone}/${stats.trophiesTotal}`,
      };
      Object.entries(ykMap).forEach(([tabId, txt]) => {
        const cnt = root.querySelector(`[data-sees-tab="${tabId}"] .sees-tab-count`);
        if (cnt) cnt.textContent = txt;
      });
      return;
    }
    if (stats.type === 'dq7r') {
      if (chip) chip.textContent = `石板 ${stats.tabletsDone}/${stats.tabletsTotal} · 小徽章 ${stats.medalsDone}/${stats.medalsTotal}`;
      const dqMap = {
        tablets: `${stats.tabletsDone}/${stats.tabletsTotal}`,
        medals: `${stats.medalsDone}/${stats.medalsTotal}`,
        vocations: `${stats.vocationsTotal}职`,
        puzzles: `${stats.puzzlesTotal}条`,
      };
      Object.entries(dqMap).forEach(([tabId, txt]) => {
        const cnt = root.querySelector(`[data-sees-tab="${tabId}"] .sees-tab-count`);
        if (cnt) cnt.textContent = txt;
      });
      return;
    }
    if (stats.type === 'astro-bot') {
      if (chip) chip.textContent = `旋涡 ${stats.warpsDone}/${stats.warpsTotal} · 本篇奖杯 ${stats.baseTrophiesDone}/${stats.baseTrophiesTotal}`;
      const abMap = {
        warps: `${stats.warpsDone}/${stats.warpsTotal}`,
        trophies: `${stats.baseTrophiesDone}/${stats.baseTrophiesTotal}`,
        galaxies: `${stats.galaxiesDone}/${stats.galaxiesTotal}`,
        challenges: `${stats.challengesTotal}条`,
      };
      Object.entries(abMap).forEach(([tabId, txt]) => {
        const cnt = root.querySelector(`[data-sees-tab="${tabId}"] .sees-tab-count`);
        if (cnt) cnt.textContent = txt;
      });
      return;
    }
    if (chip) chip.textContent = `社群MAX ${stats.slMax}/${stats.slTotal} · 碎片 ${stats.fragDone}/${stats.fragTotal}`;
    const countMap = {
      quiz: `${stats.quizTotal}题`,
      sl: `${stats.slMax}/${stats.slTotal}`,
      linked: `${stats.leDone}/${stats.leTotal}`,
      tartarus: `${stats.fragDone}/${stats.fragTotal}`,
    };
    Object.entries(countMap).forEach(([tabId, txt]) => {
      const cnt = root.querySelector(`[data-sees-tab="${tabId}"] .sees-tab-count`);
      if (cnt) cnt.textContent = txt;
    });
    const fragChip = root.querySelector('.sees-frag-head .sees-live-chip');
    if (fragChip) fragChip.textContent = `${stats.fragDone} / ${stats.fragTotal} 枚`;
  }

  function refreshCompanionHub(game, opts = {}) {
    const existing = $('sees-companion-root');
    if (!existing || !game || !game.meta || !game.meta.companion) return;
    if (opts.liveSyncOnly && (state.companion.tab === '' || state.companion.tab === 'quiz' || state.companion.tab === 'challenges' || state.companion.tab === 'vocations' || state.companion.tab === 'puzzles' || state.companion.tab === 'bosses' || state.companion.tab === 'skills' || state.companion.tab === 'weapons')) {
      updateCompanionLiveCounts(existing, game);
      return;
    }
    const n3SearchEl = existing.querySelector('#n3-comp-search');
    if (opts.liveSyncOnly && n3SearchEl && n3SearchEl === document.activeElement) {
      updateCompanionLiveCounts(existing, game);
      const checkedMap = game.checked || {};
      existing.querySelectorAll('#n3-comp-results [data-sync-id]').forEach((row) => {
        const cid = row.getAttribute('data-sync-id');
        if (!cid) return;
        const done = !!checkedMap[cid];
        row.classList.toggle('checked', done);
        const inp = row.querySelector('input[data-sees-frag-id]');
        if (inp) inp.checked = done;
      });
      return;
    }
    const ykSearchEl = existing.querySelector('#yk-comp-search');
    if (opts.liveSyncOnly && ykSearchEl && ykSearchEl === document.activeElement) {
      updateCompanionLiveCounts(existing, game);
      const checkedMap = game.checked || {};
      existing.querySelectorAll('#yk-comp-results [data-sync-id]').forEach((row) => {
        const cid = row.getAttribute('data-sync-id');
        if (!cid) return;
        const done = !!checkedMap[cid];
        row.classList.toggle('checked', done);
        const inp = row.querySelector('input[data-sees-frag-id]');
        if (inp) inp.checked = done;
      });
      return;
    }
    const dqSearchEl = existing.querySelector('#dq-comp-search');
    if (opts.liveSyncOnly && dqSearchEl && dqSearchEl === document.activeElement) {
      updateCompanionLiveCounts(existing, game);
      const checkedMap = game.checked || {};
      existing.querySelectorAll('#dq-comp-results [data-sync-id]').forEach((row) => {
        const cid = row.getAttribute('data-sync-id');
        if (!cid) return;
        const done = !!checkedMap[cid];
        row.classList.toggle('checked', done);
        const inp = row.querySelector('input[data-sees-frag-id]');
        if (inp) inp.checked = done;
      });
      return;
    }
    if (opts.liveSyncOnly && state.companion.tab === 'trophies' && existing.querySelector('#ab-trophy-search') === document.activeElement) {
      updateCompanionLiveCounts(existing, game);
      const checkedMap = game.checked || {};
      existing.querySelectorAll('#ab-trophy-results [data-ab-trophy-card]').forEach((card) => {
        const cid = card.getAttribute('data-ab-trophy-card');
        if (!cid) return;
        const done = !!checkedMap[cid];
        const cat = card.getAttribute('data-ab-trophy-cat');
        card.classList.toggle('is-max', done);
        const inp = card.querySelector('input[data-sees-frag-id]');
        if (inp) inp.checked = done;
        const badge = card.querySelector('.sees-status-badge');
        if (badge) {
          badge.classList.toggle('is-max', done);
          badge.textContent = done ? '✓ 已解锁' : (cat === 'dlc' ? '免费更新 DLC' : '本篇白金必拿');
        }
      });
      return;
    }
    const prevScrollEl = opts.liveSyncOnly ? existing.querySelector('.sees-frag-grid, .sees-sl-grid, .sees-quiz-grid') : null;
    const prevScrollTop = prevScrollEl ? prevScrollEl.scrollTop : 0;
    const tmp = document.createElement('div');
    tmp.innerHTML = renderCompanionHubHtml(game).trim();
    const nextEl = tmp.firstElementChild;
    if (!nextEl) return;
    existing.replaceWith(nextEl);
    bindCompanionHub(nextEl, game);
    if (prevScrollTop > 0) {
      const nextScrollEl = nextEl.querySelector('.sees-frag-grid, .sees-sl-grid, .sees-quiz-grid');
      if (nextScrollEl) nextScrollEl.scrollTop = prevScrollTop;
    }
  }

  function mountProseToc(article) {
    const prose = article && article.querySelector('.prose');
    if (!prose) return;
    const headings = Array.from(prose.querySelectorAll('h2'));
    if (headings.length < 2) return;
    const strip = document.createElement('nav');
    strip.className = 'stage-toc-strip';
    strip.setAttribute('aria-label', '本阶段章节速跳');
    const label = document.createElement('span');
    label.className = 'stage-toc-label';
    label.textContent = '章节速跳';
    strip.appendChild(label);
    headings.forEach((h2, idx) => {
      const anchorId = `stage-sec-${idx + 1}`;
      h2.id = anchorId;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'stage-toc-pill';
      btn.textContent = h2.textContent.trim();
      btn.addEventListener('click', () => {
        h2.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      strip.appendChild(btn);
    });
    const chkBtn = document.createElement('button');
    chkBtn.type = 'button';
    chkBtn.className = 'stage-toc-pill is-check';
    chkBtn.textContent = '✓ 总检查';
    chkBtn.addEventListener('click', () => {
      const target = $('master-checklist');
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    strip.appendChild(chkBtn);
    prose.insertBefore(strip, prose.firstChild);
  }

  function renderStageArticle() {
    const game = getGame(state.currentGameId);
    const stage = state.currentStageData;
    if (!game || !stage) return;

    const checked = game.checked || {};
    const checklist = stage.checklist || [];
    const checklistMap = {};
    checklist.forEach((it) => { checklistMap[it.id] = it; });

    const doneCount = checklist.filter((it) => checked[it.id]).length;
    const pct = checklist.length ? Math.round((doneCount / checklist.length) * 100) : 0;

    // Group checklist
    const groups = [];
    const groupMap = {};
    checklist.forEach((it) => {
      const gname = it.group || '检查项';
      if (!groupMap[gname]) {
        groupMap[gname] = { name: gname, items: [] };
        groups.push(groupMap[gname]);
      }
      groupMap[gname].items.push(it);
    });

    const versioned = isVersioned(game);
    const unitWord = (game.meta && game.meta.unitLabel) || (versioned ? '专题' : '阶段');
    const mapsHeading = stage.mapsHeading || (versioned ? '配套手绘水彩概览图' : '配套复古路线图');
    const maps = stage.maps || [];
    if (state.activeMapIdx >= maps.length) state.activeMapIdx = 0;
    const activeMap = maps[state.activeMapIdx];

    const activeMapVideo = mapVideoUrl(game.id, activeMap);

    const floorMaps = Array.isArray(stage.floorMaps) ? stage.floorMaps : [];
    if (state.activeFloorMapIdx >= floorMaps.length) state.activeFloorMapIdx = 0;
    const activeFloorMap = floorMaps[state.activeFloorMapIdx];
    const floorMapsHeading = stage.floorMapsHeading || '实机迷宫走法图解';
    const floorMapsTag = stage.floorMapsTag || '带编号步序 · 实机对照';
    const floorMapsHtml = floorMaps.length ? `
      <section class="maps-block floor-maps-block">
        <div class="maps-head">
          <div class="floor-maps-title-wrap">
            <strong>${escapeHtml(floorMapsHeading)}</strong>
            <span class="floor-maps-tag">${escapeHtml(floorMapsTag)}</span>
          </div>
          <div class="maps-tabs">
            ${floorMaps.map((fm, idx) => `
              <button type="button" class="tab-btn${idx === state.activeFloorMapIdx ? ' active' : ''}" data-floor-map-idx="${idx}">
                ${escapeHtml(fm.title)}
              </button>
            `).join('')}
          </div>
        </div>
        <div id="floor-map-frame" class="map-frame floor-map-frame">
          <img id="active-floor-map-img" src="${escapeHtml(mediaAssetUrl(game.id, activeFloorMap))}" alt="${escapeHtml(activeFloorMap.title)}" loading="lazy" decoding="async" />
        </div>
        <div class="map-caption">
          <span id="floor-map-caption-text">${escapeHtml(activeFloorMap.caption || '')}</span>
          <span>点击走法图可全屏放大对照</span>
        </div>
      </section>
    ` : '';

    const dossierMeta = game.meta && game.meta.dossier;
    const dossierStripHtml = (dossierMeta && Array.isArray(dossierMeta.sections) && dossierMeta.sections.length) ? `
      <section class="dos-quick-strip" aria-label="${escapeHtml(dossierMeta.title || '终极档案快捷入口')}">
        <div class="dos-quick-head">
          <span class="dos-quick-badge">${escapeHtml(dossierMeta.title || '终极档案')}</span>
          <span class="dos-quick-sub">${escapeHtml(dossierMeta.subtitle || '')}</span>
        </div>
        <div class="dos-quick-pills">
          ${dossierMeta.sections.map((sec) => {
            const ico = (window.GuideDossier && window.GuideDossier.getIcon) ? window.GuideDossier.getIcon(sec.id) : '';
            return `<button type="button" class="dos-quick-btn" data-quick-dossier="${escapeHtml(sec.id)}">${ico}<span>${escapeHtml(sec.label)}</span></button>`;
          }).join('')}
        </div>
      </section>
    ` : '';
    const mapsHtml = maps.length ? `
      <section class="maps-block">
        <div class="maps-head">
          <strong>${escapeHtml(mapsHeading)}</strong>
          <div class="maps-tabs">
            ${maps.map((m, idx) => `
              <button type="button" class="tab-btn${idx === state.activeMapIdx ? ' active' : ''}" data-map-idx="${idx}">
                ${escapeHtml(m.title)}
              </button>
            `).join('')}
          </div>
        </div>
        <div id="map-frame" class="map-frame">
          <img id="active-map-img" src="${escapeHtml(mapAssetUrl(game.id, activeMap))}" alt="${escapeHtml(activeMap.title)}" width="1344" height="756" decoding="async" fetchpriority="high" />
          <button id="btn-map-tour" type="button" class="map-tour-btn${activeMapVideo ? '' : ' hidden'}" aria-pressed="false">▶ 动态巡礼</button>
        </div>
        <div class="map-caption">
          <span id="map-caption-text">${escapeHtml(activeMap.caption || '')}</span>
          <span>点击图片可全屏放大</span>
        </div>
      </section>
    ` : '';

    const cel = stage.celebrationVideo;
    const celVideoUrl = (cel && cel.file) ? mapAssetUrl(game.id, cel) : '';
    const celPosterUrl = (cel && cel.poster) ? mapAssetUrl(game.id, { file: cel.poster, hash: cel.posterHash }) : '';
    const celebrationHtml = celVideoUrl ? `
      <section class="celebration-card">
        <div class="celebration-head">
          <strong>${escapeHtml(cel.title || '100% 毕业纪念短片')}</strong>
          <span>${escapeHtml(cel.badge || 'Flow 动态纪念')}</span>
        </div>
        <div class="celebration-frame">
          <video src="${escapeHtml(celVideoUrl)}"${celPosterUrl ? ` poster="${escapeHtml(celPosterUrl)}"` : ''} controls muted loop playsinline preload="metadata"></video>
        </div>
        ${cel.caption ? `<p class="stage-end-note" style="margin-top:10px;padding-top:10px;">${escapeHtml(cel.caption)}</p>` : ''}
      </section>
    ` : '';

    const overviewHtml = (stage.overview || []).map((kv) => `
      <div class="overview-cell">
        <span>${escapeHtml(kv.label)}</span>
        <strong>${escapeHtml(kv.value)}</strong>
      </div>
    `).join('');

    const publishedIdx = game.publishedStages.findIndex((s) => s.id === stage.id);
    const nextPreview = stage.nextStagePreview;
    const nextPublished = (nextPreview && nextPreview.id
      ? game.publishedStages.find((s) => s.id === nextPreview.id)
      : null) || (publishedIdx >= 0 ? game.publishedStages[publishedIdx + 1] : null);

    const isSelfFinale = !!(nextPreview && nextPreview.id && nextPreview.id === stage.id);
    const nextHtml = nextPreview ? `
      <section class="next-card">
        <div>
          <div class="stage-kicker">${isSelfFinale ? '完结里程碑' : (versioned ? '下一专题' : `下一阶段 · ${escapeHtml(nextPreview.id)}`)}</div>
          <h3>${escapeHtml(nextPreview.title)}</h3>
          <p>${escapeHtml(nextPreview.summary)}</p>
        </div>
        ${isSelfFinale
          ? '<span class="stage-pill done">✦ 全流程完结</span>'
          : (nextPublished
            ? `<button id="btn-go-next" type="button" class="primary-btn">${versioned ? `前往：${escapeHtml(nextPublished.title)} →` : `前往第 ${escapeHtml(nextPublished.id)} 阶段 →`}</button>`
            : `<span class="stage-pill">待审核发布</span>`)}
      </section>
    ` : '';

    const heroKicker = stage.kicker || (versioned
      ? `${stage.version ? stage.version + ' 版本专题' : '版本专题'}${stage.estimatedTime ? ' · ' + stage.estimatedTime : ''}`
      : `第 ${stage.id} 阶段 · ${stage.estimatedTime || ''}`);
    const endNoteLabel = stage.endNoteLabel || (versioned ? '本专题完成目标：' : '阶段结束位置：');
    const checklistTitle = stage.checklistTitle || (versioned
      ? `${stage.title} · 总检查`
      : `第 ${stage.id} 阶段 · 总检查`);

    const calendarRibbonHtml = renderStageCalendarRibbon(stage);
    const companionHtml = renderCompanionHubHtml(game);

    const article = $('stage-article');
    article.innerHTML = `
      <section class="stage-hero">
        ${calendarRibbonHtml}
        <div class="stage-kicker">${escapeHtml(heroKicker)}</div>
        <h1>${escapeHtml(stage.title)}</h1>
        ${stage.subtitle ? `<p style="margin:0;color:var(--muted);font-size:14px;">${escapeHtml(stage.subtitle)}</p>` : ''}
        <div class="overview-grid">${overviewHtml}</div>
        ${stage.endPoint ? `<p class="stage-end-note"><strong>${escapeHtml(endNoteLabel)}</strong>${escapeHtml(stage.endPoint)}</p>` : ''}
      </section>

      ${companionHtml}

      ${dossierStripHtml}

      ${celebrationHtml}

      ${mapsHtml}

      ${floorMapsHtml}

      <section class="prose">
        ${renderMarkdown(stage.markdown, checklistMap, checked)}
      </section>

      <section id="master-checklist" class="checklist-card">
        <div class="checklist-head">
          <div>
            <h2>${escapeHtml(checklistTitle)}</h2>
            <div class="checklist-stats">
              <span id="stage-pct" class="checklist-pct${pct === 100 && checklist.length ? ' done' : ''}">${pct}%</span>
              <span id="stage-count" style="font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums;">${doneCount} / ${checklist.length} 项</span>
            </div>
          </div>
          <div class="checklist-actions">
            <button id="btn-stage-all" type="button" class="secondary-btn">${doneCount === checklist.length && checklist.length ? `取消本${escapeHtml(unitWord)}全选` : `本${escapeHtml(unitWord)}全部打勾`}</button>
            <button id="btn-stage-reset" type="button" class="secondary-btn">重置本${escapeHtml(unitWord)}</button>
          </div>
        </div>
        <div class="progress-track">
          <div id="stage-bar" class="progress-fill${pct === 100 && checklist.length ? ' done' : ''}" style="width:${pct}%"></div>
        </div>
        ${groups.map((g) => {
          const gDone = g.items.filter((it) => checked[it.id]).length;
          return `
            <div class="check-group">
              <div class="check-group-head">
                <span>${escapeHtml(g.name)}</span>
                <span data-group-count="${escapeHtml(g.name)}">${gDone}/${g.items.length}</span>
              </div>
              <div class="check-grid">
                ${g.items.map((it) => {
                  const isC = !!checked[it.id];
                  return `
                    <label class="check-row${isC ? ' checked' : ''}" data-sync-id="${escapeHtml(it.id)}">
                      <input type="checkbox" data-check-id="${escapeHtml(it.id)}"${isC ? ' checked' : ''} />
                      <span>${escapeHtml(it.label)}</span>
                    </label>
                  `;
                }).join('')}
              </div>
            </div>
          `;
        }).join('')}
        ${stage.missableNote ? `<p class="stage-end-note">${escapeHtml(stage.missableNote)}</p>` : ''}
      </section>

      ${nextHtml}
    `;

    // Bind map tabs (swap in place without rebuilding the article DOM), optional tour video toggle, & lightbox
    const mapFrame = $('map-frame');
    const tourBtn = $('btn-map-tour');
    const clearTourVideo = () => {
      if (!mapFrame) return;
      const oldVid = mapFrame.querySelector('video.map-tour-video');
      if (oldVid) {
        oldVid.pause();
        oldVid.remove();
      }
      if (tourBtn) {
        tourBtn.classList.remove('is-active');
        tourBtn.setAttribute('aria-pressed', 'false');
        tourBtn.textContent = '▶ 动态巡礼';
      }
    };
    const tabBtns = article.querySelectorAll('[data-map-idx]');
    tabBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.getAttribute('data-map-idx'));
        if (idx === state.activeMapIdx || !maps[idx]) return;
        clearTourVideo();
        state.activeMapIdx = idx;
        const m = maps[idx];
        tabBtns.forEach((b) => b.classList.toggle('active', Number(b.getAttribute('data-map-idx')) === idx));
        const imgEl = $('active-map-img');
        if (imgEl) {
          imgEl.src = mapAssetUrl(game.id, m);
          imgEl.alt = m.title || '';
        }
        const capEl = $('map-caption-text');
        if (capEl) capEl.textContent = m.caption || '';
        if (tourBtn) {
          tourBtn.classList.toggle('hidden', !mapVideoUrl(game.id, m));
        }
      });
    });
    if (tourBtn && mapFrame) {
      tourBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const existing = mapFrame.querySelector('video.map-tour-video');
        if (existing) {
          clearTourVideo();
          return;
        }
        const m = maps[state.activeMapIdx];
        const vurl = mapVideoUrl(game.id, m);
        if (!vurl) return;
        const vid = document.createElement('video');
        vid.className = 'map-tour-video';
        vid.src = vurl;
        vid.poster = mapAssetUrl(game.id, m);
        vid.muted = true;
        vid.loop = true;
        vid.playsInline = true;
        vid.autoplay = true;
        vid.addEventListener('click', (ev) => ev.stopPropagation());
        mapFrame.insertBefore(vid, tourBtn);
        vid.play().catch(() => {});
        tourBtn.classList.add('is-active');
        tourBtn.setAttribute('aria-pressed', 'true');
        tourBtn.textContent = '■ 静态原图';
      });
    }
    if (mapFrame && maps.length) {
      mapFrame.addEventListener('click', () => {
        const m = maps[state.activeMapIdx];
        if (!m) return;
        $('lightbox-img').src = mapAssetUrl(game.id, m);
        $('lightbox-caption').textContent = `${m.title}${m.caption ? ' — ' + m.caption : ''}`;
        $('lightbox').classList.remove('hidden');
      });
    }

    // Bind quick dossier strip & stage floorMaps (real numbered palace floor diagrams)
    article.querySelectorAll('[data-quick-dossier]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const secId = btn.getAttribute('data-quick-dossier');
        if (secId) openDossier(game.id, secId);
      });
    });
    const floorTabBtns = article.querySelectorAll('[data-floor-map-idx]');
    floorTabBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.getAttribute('data-floor-map-idx'));
        if (idx === state.activeFloorMapIdx || !floorMaps[idx]) return;
        state.activeFloorMapIdx = idx;
        const fm = floorMaps[idx];
        floorTabBtns.forEach((b) => b.classList.toggle('active', Number(b.getAttribute('data-floor-map-idx')) === idx));
        const imgEl = $('active-floor-map-img');
        if (imgEl) {
          imgEl.src = mediaAssetUrl(game.id, fm);
          imgEl.alt = fm.title || '';
        }
        const capEl = $('floor-map-caption-text');
        if (capEl) capEl.textContent = fm.caption || '';
      });
    });
    const floorMapFrame = $('floor-map-frame');
    if (floorMapFrame && floorMaps.length) {
      floorMapFrame.addEventListener('click', () => {
        const fm = floorMaps[state.activeFloorMapIdx];
        if (!fm) return;
        $('lightbox-img').src = mediaAssetUrl(game.id, fm);
        $('lightbox-caption').textContent = `${fm.title}${fm.caption ? ' — ' + fm.caption : ''}`;
        $('lightbox').classList.remove('hidden');
      });
    }

    // Immediately preload other maps in this stage, then warm other stages when idle
    preloadStageMaps(game.id, maps);
    scheduleBackgroundPreload(game);

    // Bind click-to-copy chips (e.g. redeem codes)
    article.querySelectorAll('button.copy-code[data-copy]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const val = btn.getAttribute('data-copy') || '';
        const tag = btn.querySelector('.copy-tag');
        let ok = false;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(val);
            ok = true;
          }
        } catch (_) {}
        if (!ok) {
          const ta = document.createElement('textarea');
          ta.value = val;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          try { ok = document.execCommand('copy'); } catch (_) {}
          document.body.removeChild(ta);
        }
        if (ok && tag) {
          btn.classList.add('copied');
          tag.textContent = '已复制';
          clearTimeout(btn._copyTimer);
          btn._copyTimer = setTimeout(() => {
            btn.classList.remove('copied');
            tag.textContent = '复制';
          }, 1600);
        }
      });
    });

    // Bind checkboxes (both inline in prose & in master checklist)
    article.querySelectorAll('input[data-check-id]').forEach((input) => {
      input.addEventListener('change', () => {
        const id = input.getAttribute('data-check-id');
        applyLocalToggle(game, [{ id, checked: input.checked }]);
      });
    });

    const btnAll = $('btn-stage-all');
    if (btnAll) {
      btnAll.addEventListener('click', () => {
        const allChecked = checklist.every((it) => !!(game.checked || {})[it.id]);
        applyLocalToggle(game, checklist.map((it) => ({ id: it.id, checked: !allChecked })));
      });
    }
    const btnReset = $('btn-stage-reset');
    if (btnReset) {
      btnReset.addEventListener('click', () => {
        if (!window.confirm('确认清空本阶段的所有勾选记录吗？')) return;
        applyLocalToggle(game, checklist.map((it) => ({ id: it.id, checked: false })));
      });
    }
    const btnNext = $('btn-go-next');
    if (btnNext && nextPublished) {
      btnNext.addEventListener('click', () => {
        openStage(game.id, nextPublished.id);
        window.scrollTo({ top: 0, behavior: 'smooth' });
      });
    }
    bindCompanionHub($('sees-companion-root'), game);
    mountProseToc(article);
    if (window.GuideAI && window.GuideAI.mountGuideTools) {
      window.GuideAI.mountGuideTools(article, game, stage);
    }
  }

  function syncDomCheckboxes(game) {
    const checked = game.checked || {};
    const stage = state.currentStageData;
    if (!stage) return;

    document.querySelectorAll('[data-sync-id]').forEach((label) => {
      const id = label.getAttribute('data-sync-id');
      const val = !!checked[id];
      label.classList.toggle('checked', val);
      const inp = label.querySelector('input[type="checkbox"]');
      if (inp && inp.checked !== val) inp.checked = val;
    });

    const checklist = stage.checklist || [];
    const done = checklist.filter((it) => checked[it.id]).length;
    const pct = checklist.length ? Math.round((done / checklist.length) * 100) : 0;
    const pctEl = $('stage-pct');
    const cntEl = $('stage-count');
    const barEl = $('stage-bar');
    const allBtn = $('btn-stage-all');
    if (pctEl) {
      pctEl.textContent = `${pct}%`;
      pctEl.classList.toggle('done', pct === 100 && checklist.length > 0);
    }
    if (cntEl) cntEl.textContent = `${done} / ${checklist.length} 项`;
    if (barEl) {
      barEl.style.width = `${pct}%`;
      barEl.classList.toggle('done', pct === 100 && checklist.length > 0);
    }
    if (allBtn) {
      const unitWord = (game.meta && game.meta.unitLabel) || (isVersioned(game) ? '专题' : '阶段');
      allBtn.textContent = done === checklist.length && checklist.length
        ? `取消本${unitWord}全选`
        : `本${unitWord}全部打勾`;
    }

    const groupCounts = {};
    checklist.forEach((it) => {
      const g = it.group || '检查项';
      if (!groupCounts[g]) groupCounts[g] = { d: 0, t: 0 };
      groupCounts[g].t++;
      if (checked[it.id]) groupCounts[g].d++;
    });
    Object.entries(groupCounts).forEach(([g, c]) => {
      const el = document.querySelector(`[data-group-count="${CSS.escape(g)}"]`);
      if (el) el.textContent = `${c.d}/${c.t}`;
    });
    if ($('sees-companion-root')) {
      refreshCompanionHub(game, { liveSyncOnly: true });
    }
  }

  function applyLocalToggle(game, updates) {
    if (!game.checked) game.checked = {};
    const outbox = getOfflineOutbox();
    if (!outbox[game.id]) outbox[game.id] = { items: {}, lastStage: null, updatedAt: 0 };
    if (!outbox[game.id].items) outbox[game.id].items = {};
    updates.forEach(({ id, checked }) => {
      if (checked) game.checked[id] = true;
      else delete game.checked[id];
      outbox[game.id].items[id] = !!checked;
    });
    if (state.currentStageId) {
      outbox[game.id].lastStage = state.currentStageId;
      game.lastStage = state.currentStageId;
    }
    outbox[game.id].updatedAt = Date.now();
    saveOfflineOutbox(outbox);
    saveBootstrapSnapshotLocal();
    syncDomCheckboxes(game);
    renderSidebar();
    refreshSyncPill();
    scheduleFlush(game.id);
  }

  function scheduleFlush(gameId) {
    if (state.isOffline || (typeof navigator !== 'undefined' && navigator.onLine === false)) {
      refreshSyncPill();
      return;
    }
    setSyncPill('syncing', '同步中...');
    if (state.flushTimer) clearTimeout(state.flushTimer);
    state.flushTimer = setTimeout(() => flushAllOfflineOutboxes(), 220);
  }

  async function flushAllOfflineOutboxes() {
    if (!hasPendingOutbox()) {
      refreshSyncPill();
      return true;
    }
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      state.isOffline = true;
      refreshSyncPill();
      return false;
    }
    if (state.offlineFlushing) {
      state.offlineFlushQueued = true;
      return false;
    }
    state.offlineFlushing = true;
    state.offlineFlushQueued = false;
    refreshSyncPill();
    let allOk = true;
    try {
      const snapshotOutbox = getOfflineOutbox();
      const gameIds = Object.keys(snapshotOutbox);
      for (const gid of gameIds) {
        const entry = snapshotOutbox[gid];
        if (!entry || typeof entry !== 'object') continue;
        const sentItems = entry.items && typeof entry.items === 'object' ? { ...entry.items } : {};
        const batch = Object.entries(sentItems).map(([id, checked]) => ({ id, checked: !!checked }));
        const sentStage = entry.lastStage || null;
        if (!batch.length && !sentStage) {
          const cur = getOfflineOutbox();
          delete cur[gid];
          saveOfflineOutbox(cur);
          continue;
        }
        const payload = { items: batch };
        if (sentStage) payload.lastStage = sentStage;
        const res = await apiFetch(`/api/progress/${encodeURIComponent(gid)}`, {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error('sync_failed');
        const data = await res.json();
        const game = getGame(gid);
        if (game) {
          game.lastUpdated = data.lastUpdated || game.lastUpdated;
          if (sentStage) game.lastStage = sentStage;
        }
        // Only clear items whose value didn't change while request was in-flight
        const latest = getOfflineOutbox();
        if (latest[gid]) {
          const remItems = {};
          Object.entries(latest[gid].items || {}).forEach(([id, val]) => {
            if (!(id in sentItems) || sentItems[id] !== !!val) {
              remItems[id] = !!val;
            }
          });
          const remStage = latest[gid].lastStage && latest[gid].lastStage !== sentStage
            ? latest[gid].lastStage
            : null;
          if (Object.keys(remItems).length > 0 || remStage) {
            latest[gid] = { items: remItems, lastStage: remStage, updatedAt: Date.now() };
          } else {
            delete latest[gid];
          }
          saveOfflineOutbox(latest);
        }
      }
      state.isOffline = false;
      saveBootstrapSnapshotLocal();
    } catch (err) {
      allOk = false;
      if (!err || err.message !== 'unauthorized') {
        state.isOffline = true;
      }
    } finally {
      state.offlineFlushing = false;
      refreshSyncPill();
      if ($('offline-modal') && !$('offline-modal').classList.contains('hidden')) {
        renderOfflineModal();
      }
      if (state.offlineFlushQueued && !state.isOffline) {
        state.offlineFlushQueued = false;
        setTimeout(() => flushAllOfflineOutboxes(), 120);
      }
    }
    return allOk;
  }

  async function pollRemote() {
    if (hasPendingOutbox()) {
      await flushAllOfflineOutboxes();
      return;
    }
    if (!state.currentGameId) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      state.isOffline = true;
      refreshSyncPill();
      return;
    }
    const game = getGame(state.currentGameId);
    if (!game) return;
    try {
      const res = await apiFetch(`/api/progress/${encodeURIComponent(game.id)}?since=${game.lastUpdated || 0}`);
      if (!res.ok) return;
      const data = await res.json();
      state.isOffline = false;
      if (data.changed) {
        game.checked = data.checked || {};
        game.lastUpdated = data.lastUpdated || 0;
        if (data.lastStage) game.lastStage = data.lastStage;
        applyOfflineOverlay(game);
        saveBootstrapSnapshotLocal();
        syncDomCheckboxes(game);
        renderSidebar();
        if (state.currentDossierSection && state.dossierCache[game.id] && window.GuideDossier && window.GuideDossier.syncProgress) {
          window.GuideDossier.syncProgress($('stage-article'), game, state.dossierCache[game.id], state.currentDossierSection);
        }
      }
      refreshSyncPill();
    } catch (_) {
      state.isOffline = true;
      refreshSyncPill();
    }
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(pollRemote, 12000);
  }
  function stopPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  async function openGame(gameId, stageId, dossierSection = null) {
    state.currentGameId = gameId;
    state.currentDossierSection = dossierSection || null;
    state.library.detailGameId = null;
    stopPsLanguagePolls();
    setGlobalBackdropVisible(true);
    $('view-home').classList.add('hidden');
    if ($('view-library')) $('view-library').classList.add('hidden');
    if ($('view-library-detail')) $('view-library-detail').classList.add('hidden');
    $('view-game').classList.remove('hidden');
    $('btn-drawer').classList.remove('hidden');
    updateTopNav('guides');
    const game = getGame(gameId);
    if (game) {
      const gCover = getGameCoverUrl(game);
      const explicitTheme = game.meta && game.meta.theme;
      const gTheme = explicitTheme || (isVersioned(game) ? 'rose' : 'emerald');
      $('view-game').setAttribute('data-game-theme', gTheme);
      $('view-game').setAttribute('data-game-id', gameId);
      setHomeAmbient(gTheme, gCover, {
        mode: 'detail',
        key: `guide:${gameId}`,
        gameId,
        sceneUrl: gCover,
        extractPalette: !explicitTheme,
      });
    } else {
      $('view-game').removeAttribute('data-game-theme');
      $('view-game').removeAttribute('data-game-id');
      setHomeAmbient('default', '', { mode: 'detail' });
    }
    if (dossierSection && game && game.meta && game.meta.dossier) {
      await openDossier(gameId, dossierSection);
      startPolling();
      return;
    }
    const sid = stageId || (game && game.publishedStages[0] ? game.publishedStages[0].id : null);
    if (sid) {
      await openStage(gameId, sid);
    } else {
      renderSidebar();
      $('stage-article').innerHTML = '<div class="prose"><p>该游戏尚未发布阶段内容。</p></div>';
    }
    startPolling();
  }

  async function openDossier(gameId, sectionId = 'systems') {
    const game = getGame(gameId);
    if (!game || !game.meta || !game.meta.dossier) return;
    const normalizedSec = (window.GuideDossier && window.GuideDossier.normalizeSection)
      ? window.GuideDossier.normalizeSection(game, sectionId)
      : (sectionId || 'systems');
    state.currentGameId = gameId;
    state.currentDossierSection = normalizedSec;
    const targetHash = `#/${gameId}/dossier/${normalizedSec}`;
    if (window.location.hash !== targetHash) {
      window.location.hash = targetHash;
    }
    renderSidebar();
    let ddata = state.dossierCache[gameId];
    if (!ddata) {
      $('stage-article').innerHTML = '<div class="prose"><p style="color:var(--muted)">正在加载终极档案内容...</p></div>';
      let res;
      try {
        res = await apiFetch(`/api/games/${encodeURIComponent(gameId)}/dossier`);
      } catch (err) {
        if (err && err.message === 'unauthorized') return;
        if (state.currentGameId !== gameId || state.currentDossierSection !== normalizedSec) return;
        state.isOffline = true;
        refreshSyncPill();
        $('stage-article').innerHTML = `
          <div class="offline-stage-empty">
            <h3>当前处于离线模式</h3>
            <p>终极档案数据尚未缓存到本机离线包。恢复网络后点击「离线手札包」更新缓存，即可离线查阅全套资料与立绘。</p>
            <button id="btn-stage-open-offline" type="button" class="primary-btn">查看离线手札包状态</button>
          </div>
        `;
        if ($('btn-stage-open-offline')) {
          $('btn-stage-open-offline').addEventListener('click', () => openOfflineModal(gameId));
        }
        return;
      }
      if (state.currentGameId !== gameId || state.currentDossierSection !== normalizedSec) return;
      if (!res.ok) {
        const isOffMiss = res.status === 503 || res.headers.get('X-Offline-Cache') === 'miss';
        if (isOffMiss) {
          state.isOffline = true;
          refreshSyncPill();
          $('stage-article').innerHTML = `
            <div class="offline-stage-empty">
              <h3>终极档案尚未缓存离线包</h3>
              <p>当前处于断网离线状态，请联网后点击「离线手札包」一键更新缓存，即可离线查阅终极档案与迷宫实机走法图。</p>
              <button id="btn-stage-open-offline" type="button" class="primary-btn">查看离线手札包</button>
            </div>
          `;
          if ($('btn-stage-open-offline')) {
            $('btn-stage-open-offline').addEventListener('click', () => openOfflineModal(gameId));
          }
        } else {
          $('stage-article').innerHTML = '<div class="prose"><p>终极档案加载失败，请刷新重试。</p></div>';
        }
        return;
      }
      const fromOfflineCache = res.headers.get('X-Offline-Cache') === '1';
      state.isOffline = fromOfflineCache || (typeof navigator !== 'undefined' && navigator.onLine === false);
      const payload = await res.json();
      ddata = payload && payload.dossier;
      if (ddata) state.dossierCache[gameId] = ddata;
      refreshSyncPill();
    }
    if (!ddata || state.currentGameId !== gameId || state.currentDossierSection !== normalizedSec) return;
    if (window.GuideDossier && window.GuideDossier.render) {
      window.GuideDossier.render($('stage-article'), game, ddata, normalizedSec);
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  async function openStage(gameId, stageId) {
    state.currentDossierSection = null;
    state.currentStageId = stageId;
    state.activeMapIdx = 0;
    state.activeFloorMapIdx = 0;
    if (window.GuideDossier && window.GuideDossier.unbind) window.GuideDossier.unbind($('stage-article'));
    window.location.hash = `#/${gameId}/${stageId}`;
    const game = getGame(gameId);
    if (game) game.lastStage = stageId;
    renderSidebar();
    $('stage-article').innerHTML = '<div class="prose"><p style="color:var(--muted)">正在加载攻略内容...</p></div>';
    let res;
    try {
      res = await apiFetch(`/api/games/${encodeURIComponent(gameId)}/stages/${encodeURIComponent(stageId)}`);
    } catch (err) {
      if (err && err.message === 'unauthorized') return;
      if (state.currentGameId !== gameId || state.currentStageId !== stageId || state.currentDossierSection) return;
      state.isOffline = true;
      refreshSyncPill();
      $('stage-article').innerHTML = `
        <div class="offline-stage-empty">
          <h3>当前处于离线模式</h3>
          <p>该阶段攻略尚未缓存到本机离线包。你可以先从左侧目录切换到已缓存的阶段，或恢复网络后一键缓存整部攻略。</p>
          <button id="btn-stage-open-offline" type="button" class="primary-btn">查看离线手札包状态</button>
        </div>
      `;
      if ($('btn-stage-open-offline')) {
        $('btn-stage-open-offline').addEventListener('click', () => openOfflineModal(gameId));
      }
      return;
    }
    if (state.currentGameId !== gameId || state.currentStageId !== stageId || state.currentDossierSection) return;
    if (!res.ok) {
      const isOffMiss = res.status === 503 || res.headers.get('X-Offline-Cache') === 'miss';
      if (isOffMiss) {
        state.isOffline = true;
        refreshSyncPill();
        $('stage-article').innerHTML = `
          <div class="offline-stage-empty">
            <h3>该阶段尚未缓存离线包</h3>
            <p>当前处于断网离线状态，请联网后点击「离线手札包」一键缓存整部攻略即可免联网查看全部阶段与路线图。</p>
            <button id="btn-stage-open-offline" type="button" class="primary-btn">查看离线手札包</button>
          </div>
        `;
        if ($('btn-stage-open-offline')) {
          $('btn-stage-open-offline').addEventListener('click', () => openOfflineModal(gameId));
        }
      } else {
        $('stage-article').innerHTML = '<div class="prose"><p>加载失败，请刷新重试。</p></div>';
      }
      return;
    }
    const fromOfflineCache = res.headers.get('X-Offline-Cache') === '1';
    state.isOffline = fromOfflineCache || (typeof navigator !== 'undefined' && navigator.onLine === false);
    const data = await res.json();
    if (state.currentGameId !== gameId || state.currentStageId !== stageId || state.currentDossierSection) return;
    state.currentStageData = data.stage;
    if (game) {
      game.checked = data.checked || {};
      game.lastUpdated = data.lastUpdated || 0;
      applyOfflineOverlay(game);
      saveBootstrapSnapshotLocal();
    }
    renderSidebar();
    renderStageArticle();
    refreshSyncPill();
    // Record last visited stage silently when online, or queue in offline outbox
    if (!state.isOffline) {
      apiFetch(`/api/progress/${encodeURIComponent(gameId)}`, {
        method: 'POST',
        body: JSON.stringify({ items: [], lastStage: stageId }),
      })
        .then((r) => (r && r.ok ? r.json() : null))
        .then((d) => {
          if (game && d && d.lastUpdated) {
            game.lastUpdated = Math.max(game.lastUpdated || 0, d.lastUpdated);
            saveBootstrapSnapshotLocal();
          }
        })
        .catch(() => {});
    } else if (game) {
      const outbox = getOfflineOutbox();
      const now = Date.now();
      if (!outbox[game.id]) outbox[game.id] = { items: {}, lastStage: stageId, updatedAt: now };
      else {
        outbox[game.id].lastStage = stageId;
        outbox[game.id].updatedAt = now;
      }
      saveOfflineOutbox(outbox);
      applyOfflineOverlay(game);
      saveBootstrapSnapshotLocal();
    }
  }

  // Mobile drawer helpers
  function openDrawer() {
    $('sidebar').classList.add('open');
    $('drawer-backdrop').classList.remove('hidden');
  }
  function closeDrawer() {
    $('sidebar').classList.remove('open');
    $('drawer-backdrop').classList.add('hidden');
  }

  // =========================================================================
  // Multi-Platform Game Library (Steam / PS5 auto-sync + NS Exophase + Manual)
  // =========================================================================

  const LIB_PLATFORMS = {
    steam: { label: 'Steam', badge: 'Steam', defaultSub: 'Steam', defaultOwnership: 'digital' },
    ps5: { label: 'PS5 / PlayStation', badge: 'PS5', defaultSub: 'PS5', defaultOwnership: 'physical' },
    ns: { label: 'NS / Switch', badge: 'NS', defaultSub: 'Switch 2', defaultOwnership: 'physical' },
  };
  const LIB_STATUS_LABELS = {
    playing: '正在玩',
    backlog: '想玩 / 囤积',
    completed: '已通关',
    platinum: '100% / 白金',
    dropped: '搁置',
    wishlist: '愿望单',
  };
  const LIB_OWNERSHIP_LABELS = {
    physical: '实体盘/卡带',
    digital: '数字版',
    subscription: '会员库',
    unknown: '',
  };
  const LIB_SOURCE_LABELS = {
    steam: 'Steam 同步',
    psn: 'PSN 同步',
    exophase: 'Exophase 中转',
    manual: '手动补录',
  };

  function formatPlaytime(minutes) {
    const m = Number(minutes) || 0;
    if (m <= 0) return '未记录时长';
    if (m < 60) return `${m} 分钟`;
    const hours = m / 60;
    return `${hours >= 100 ? Math.round(hours) : Math.round(hours * 10) / 10} 小时`;
  }

  function formatDateShort(tsMs) {
    const ts = Number(tsMs) || 0;
    if (!ts) return '';
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return '';
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }

  function formatDateTimeShort(tsMs) {
    const ts = Number(tsMs) || 0;
    if (!ts) return '';
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return '';
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return `${y}-${m}-${day} ${hh}:${mm}`;
  }

  function formatRelativeTime(tsMs) {
    const ts = Number(tsMs) || 0;
    if (!ts) return '尚未同步';
    const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
    if (diffSec < 60) return '刚刚';
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)} 分钟前`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} 小时前`;
    if (diffSec < 86400 * 30) return `${Math.floor(diffSec / 86400)} 天前`;
    return formatDateShort(ts);
  }

  function showLibraryBanner(text, isError = false) {
    const el = $('lib-sync-banner');
    if (!el) return;
    if (!text) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    el.textContent = text;
    el.className = 'lib-banner' + (isError ? ' is-error' : '');
  }

  function applyLibrarySnapshot(snap) {
    if (!snap) return;
    state.library.loaded = true;
    state.library.games = Array.isArray(snap.games) ? snap.games : [];
    state.library.syncState = snap.syncState || {};
    state.library.config = snap.config || null;
    state.library.stats = snap.stats || null;
    if (snap.psLanguageSync) {
      state.library.psLangSync = snap.psLanguageSync;
    }
    if (snap.stats) updateLibraryNavBadge(snap.stats.total);
  }

  function recomputeLocalLibraryStats() {
    const visible = state.library.games.filter((g) => !g.hidden);
    const byPlatform = { steam: 0, ps5: 0, ns: 0 };
    const byStatus = { playing: 0, backlog: 0, completed: 0, platinum: 0, dropped: 0, wishlist: 0 };
    let totalMinutes = 0;
    let manual = 0;
    visible.forEach((g) => {
      if (byPlatform[g.platform] !== undefined) byPlatform[g.platform]++;
      if (byStatus[g.status] !== undefined) byStatus[g.status]++;
      totalMinutes += Number(g.playtimeMinutes) || 0;
      if (g.source === 'manual') manual++;
    });
    state.library.stats = {
      total: visible.length,
      hidden: state.library.games.length - visible.length,
      manual,
      totalMinutes,
      byPlatform,
      byStatus,
    };
    updateLibraryNavBadge(visible.length);
  }

  async function loadLibrary() {
    const loc = state.library.psPlus.locale || 'zh-hans-hk';
    const res = await apiFetch(`/api/library?includeHidden=1&psLocale=${encodeURIComponent(loc)}`);
    if (!res.ok) throw new Error('load_library_failed');
    const snap = await res.json();
    applyLibrarySnapshot(snap);
    renderLibraryView();
  }

  async function openLibrary() {
    state.currentGameId = null;
    state.currentStageId = null;
    state.currentDossierSection = null;
    state.library.detailGameId = null;
    if (window.GuideDossier && window.GuideDossier.unbind) window.GuideDossier.unbind($('stage-article'));
    stopPolling();
    closeDrawer();
    setGlobalBackdropVisible(true);
    setHomeAmbient('default', '');
    $('view-home').classList.add('hidden');
    $('view-game').classList.add('hidden');
    $('view-game').removeAttribute('data-game-theme');
    $('view-game').removeAttribute('data-game-id');
    if ($('view-library-detail')) $('view-library-detail').classList.add('hidden');
    $('view-library').classList.remove('hidden');
    $('btn-drawer').classList.add('hidden');
    updateTopNav('library');
    if (window.location.hash !== '#/library') {
      window.location.hash = '#/library';
    }
    if (!state.library.loaded) {
      $('lib-games-grid').innerHTML = '<div class="lib-empty"><p>正在加载多平台游戏藏馆...</p></div>';
    } else {
      renderLibraryView();
    }
    try {
      await loadLibrary();
    } catch (_) {
      if (state.isOffline || (typeof navigator !== 'undefined' && navigator.onLine === false)) {
        showLibraryBanner('当前处于离线模式，仅「手札书架」中的离线攻略支持断网阅读；恢复网络后即可查看游戏库。', false);
        if (!state.library.loaded) {
          $('lib-games-grid').innerHTML = '<div class="lib-empty"><h3>当前处于离线模式</h3><p>飞行模式下仅支持阅读已缓存的攻略手札与勾选进度，请点击左上角「手札书架」继续查看攻略。</p></div>';
        }
      } else {
        showLibraryBanner('加载游戏库失败，请刷新重试。', true);
      }
    }
  }

  // Bespoke inline SVG medals & icons (zero external image requests, crisp in light & dark modes)
  const EDIT_ICON_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>';
  const LOCK_ICON_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>';
  const GEMINI_SPARK_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2l2.2 6.5L20.7 10.7l-6.5 2.2L12 19.4l-2.2-6.5-6.5-2.2 6.5-2.2L12 2z"/></svg>';

  function buildPsGeminiAskPrompt({ title, altTitle = '', devices = [], tierDesc = '', playtimeMinutes = 0, trophyProgress = null, languages = null } = {}) {
    const t = String(title || '').trim();
    const alt = String(altTitle || '').trim();
    const gameLabel = (alt && alt !== t) ? `${t}（${alt}）` : t;
    const platText = Array.isArray(devices) && devices.length ? devices.join('/') : 'PS5';
    const extras = [platText];
    if (tierDesc) extras.push(tierDesc);
    if (languages && languages.known) {
      const langDesc = [languages.badge, languages.voiceBadge].filter(Boolean).join('+');
      if (langDesc) extras.push(`支持语言：${langDesc}`);
    }
    if (playtimeMinutes > 0) extras.push(`已游玩 ${formatPlaytime(playtimeMinutes)}`);
    if (trophyProgress !== null && trophyProgress !== undefined) extras.push(`当前奖杯进度 ${trophyProgress}%`);
    return `请用中文介绍一下 PlayStation 游戏《${gameLabel}》（${extras.join('，')}）：核心玩法与优缺点、媒体和玩家口碑、通关与白金大概需要多少小时、白金难度及有没有容易错过的奖杯，值不值得玩？`;
  }

  function renderGeminiAskLinkHtml(promptText, labelText = '问 Gemini') {
    const geminiUrl = `https://gemini.google.com/app?prompt=${encodeURIComponent(promptText)}`;
    return `<a class="award-lookup-btn award-gemini-btn" href="${escapeHtml(geminiUrl)}" data-gemini-prompt="${escapeHtml(promptText)}" data-gemini-label="${escapeHtml(labelText)}" target="_blank" rel="noopener noreferrer" title="打开 Gemini 自动提问（桌面端配油猴脚本自动填入发送，未安装时已复制提示词）">${GEMINI_SPARK_SVG}<span>${escapeHtml(labelText)}</span></a>`;
  }

  function bindGeminiPromptLinks(container) {
    if (!container) return;
    container.querySelectorAll('.award-gemini-btn[data-gemini-prompt]').forEach((link) => {
      if (link.dataset.geminiBound === '1') return;
      link.dataset.geminiBound = '1';
      link.addEventListener('click', (e) => {
        e.stopPropagation();
        const promptText = link.getAttribute('data-gemini-prompt') || '';
        if (!promptText) return;
        const origLabel = link.getAttribute('data-gemini-label') || '问 Gemini';
        const label = link.querySelector('span');
        const markCopied = () => {
          link.classList.add('copied');
          if (label) label.textContent = '已复制';
          clearTimeout(link._copyTimer);
          link._copyTimer = setTimeout(() => {
            link.classList.remove('copied');
            if (label) label.textContent = origLabel;
          }, 1600);
        };
        const fallbackCopy = () => {
          const ta = document.createElement('textarea');
          ta.value = promptText;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          let copied = false;
          try { copied = document.execCommand('copy'); } catch (_) {}
          document.body.removeChild(ta);
          if (copied) markCopied();
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(promptText).then(markCopied).catch(fallbackCopy);
        } else {
          fallbackCopy();
        }
      });
    });
  }

  function trophyIconSvg(type, size = 14) {
    if (type === 'achievement') {
      return `<svg class="trophy-svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2l2.4 6.9L21.3 11.3l-6.9 2.4L12 20.6l-2.4-6.9-6.9-2.4 6.9-2.4L12 2z"/><circle cx="18.5" cy="5.5" r="1.4" opacity=".8"/></svg>`;
    }
    if (type === 'platinum') {
      return `<svg class="trophy-svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2l3.2 4.6L21 8.5l-4 4.4.8 5.8L12 16l-5.8 2.7.8-5.8-4-4.4 5.8-1.9L12 2zm0 4.3l-1.9 2.7-3.4 1.1 2.3 2.6-.5 3.4 3.5-1.6 3.5 1.6-.5-3.4 2.3-2.6-3.4-1.1L12 6.3z"/></svg>`;
    }
    return `<svg class="trophy-svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6 4h12v3a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5V4zm-3 1h2v3a3 3 0 0 1-2-2.8V5zm16 0h2v.2A3 3 0 0 1 19 8V5zm-8 8h2v4h3v2H8v-2h3v-4z"/></svg>`;
  }

  function renderTrophyMiniStrip(trophies) {
    if (!trophies || typeof trophies !== 'object') return '';
    const items = [
      { key: 'platinum', cls: 't-plat', val: trophies.platinum || 0, title: '白金' },
      { key: 'gold', cls: 't-gold', val: trophies.gold || 0, title: '金杯' },
      { key: 'silver', cls: 't-silver', val: trophies.silver || 0, title: '银杯' },
      { key: 'bronze', cls: 't-bronze', val: trophies.bronze || 0, title: '铜杯' },
    ];
    return `<span class="trophy-mini-strip">${items.map((it) => (
      `<span class="trophy-mini-item${it.val === 0 ? ' is-zero' : ''}" title="${it.title}"><span class="${it.cls}">${trophyIconSvg(it.key, 13)}</span><span>${it.val}</span></span>`
    )).join('')}</span>`;
  }

  function renderLibraryHeroSpotlight() {
    const spot = $('lib-hero-spotlight');
    if (!spot) return;
    const visible = state.library.games.filter((g) => !g.hidden);
    const featured = visible
      .slice()
      .sort((a, b) => (b.lastPlayedAt || 0) - (a.lastPlayedAt || 0) || (b.playtimeMinutes || 0) - (a.playtimeMinutes || 0))[0];

    if (!featured) {
      spot.className = 'library-hero-visual is-empty';
      spot.innerHTML = `
        <div class="hero-visual-frame" aria-hidden="true"></div>
        <div>
          <strong style="display:block;font-size:17px;margin-bottom:6px;">等待收录你的第一部藏品</strong>
          <span style="font-size:13px;opacity:.85;">配置 Steam / PS5 / NS 同步或点击手动补录</span>
        </div>
      `;
      spot.onclick = null;
      return;
    }

    spot.className = 'library-hero-visual';
    const coverSrc = featured.coverProxyUrl || featured.coverUrl || '';
    const platMeta = LIB_PLATFORMS[featured.platform] || { badge: featured.platform.toUpperCase() };
    const subLabel = featured.subPlatform || platMeta.badge;
    const pct = featured.trophyProgress !== null && featured.trophyProgress !== undefined
      ? Math.max(0, Math.min(100, Number(featured.trophyProgress) || 0))
      : null;

    spot.innerHTML = `
      ${coverSrc ? `<img src="${escapeHtml(coverSrc)}" alt="${escapeHtml(featured.title)}" decoding="async" fetchpriority="high" />` : ''}
      <div class="hero-visual-frame" aria-hidden="true"></div>
      <div class="spotlight-top-bar">
        <span class="cover-chip cover-chip-live">最近游玩</span>
        <span class="cover-chip cover-chip-muted">${escapeHtml(subLabel)}</span>
      </div>
      <div class="spotlight-bottom-bar">
        <div class="spotlight-caption">
          <span class="spotlight-label">点击翻开作品档案</span>
          <h3 class="spotlight-title">${escapeHtml(featured.title)}</h3>
          <div class="spotlight-meta">${escapeHtml(formatPlaytime(featured.playtimeMinutes))}${featured.lastPlayedAt ? ` · ${escapeHtml(formatDateShort(featured.lastPlayedAt))}` : ''}</div>
        </div>
        ${pct !== null ? `<span class="cover-pct-badge${pct === 100 ? ' done' : ''}">${pct}%</span>` : ''}
      </div>
    `;
    spot.onclick = () => openLibraryDetail(featured.id);
    spot.onpointerenter = (e) => {
      if (e.pointerType === 'touch') return;
      setHomeAmbient(platformAmbientTheme(featured.platform), coverSrc);
    };
    spot.onpointerleave = (e) => {
      if (e.pointerType === 'touch') return;
      scheduleHomeAmbientReset();
    };
  }

  function renderLibraryStats() {
    const el = $('lib-stats');
    if (!el) return;
    const stats = state.library.stats || { total: 0, manual: 0, totalMinutes: 0, byStatus: {} };
    const totalHours = Math.round(((stats.totalMinutes || 0) / 60) * 10) / 10;
    const playing = (stats.byStatus && stats.byStatus.playing) || 0;
    const finished = ((stats.byStatus && stats.byStatus.completed) || 0) + ((stats.byStatus && stats.byStatus.platinum) || 0);
    el.innerHTML = `
      <div class="hero-stat">
        <span class="hero-stat-label">藏馆总数</span>
        <div class="hero-stat-val">${stats.total || 0}<span class="hero-stat-sub">款${stats.manual ? `·手动${stats.manual}` : ''}</span></div>
      </div>
      <div class="hero-stat">
        <span class="hero-stat-label">累计时长</span>
        <div class="hero-stat-val">${totalHours}<span class="hero-stat-sub">小时</span></div>
      </div>
      <div class="hero-stat">
        <span class="hero-stat-label">通关 / 白金</span>
        <div class="hero-stat-val">${finished}<span class="hero-stat-sub">款${playing ? `·在玩${playing}` : ''}</span></div>
      </div>
    `;
  }

  function renderProvidersStrip() {
    const strip = $('lib-providers-strip');
    if (!strip) return;
    const cfg = state.library.config || {};
    const sState = state.library.syncState || {};
    const stats = state.library.stats || { byPlatform: {} };
    const globalAuto = !!(cfg.autoSync && cfg.autoSync.enabled);

    const defs = [
      { key: 'steam', name: 'Steam', badge: 'Steam', allowManual: false },
      { key: 'ps5', name: 'PlayStation', badge: 'PS5', allowManual: true },
      { key: 'ns', name: 'Nintendo Switch', badge: 'NS', allowManual: true },
    ];

    strip.innerHTML = defs.map((d) => {
      const pcfg = cfg[d.key] || {};
      const pst = sState[d.key] || {};
      const count = (stats.byPlatform && stats.byPlatform[d.key]) || 0;
      const isSyncing = state.library.syncingProviders.has(d.key) || pst.status === 'syncing';
      const configured = !!pcfg.configured;
      const autoOn = globalAuto && !!pcfg.enabled && !!pcfg.autoSync && configured;

      let dotClass = 'provider-dot';
      let metaClass = 'provider-meta';
      let metaText = '尚未配置同步凭证';
      if (isSyncing) {
        dotClass += ' syncing';
        metaText = '正在同步最新记录...';
      } else if (pst.status === 'error' && pst.message) {
        dotClass += ' error';
        metaClass += ' is-error';
        metaText = pst.message;
      } else if (pst.lastSuccessAt) {
        dotClass += ' live';
        metaText = `上次同步 ${formatRelativeTime(pst.lastSuccessAt)}`;
      } else if (configured) {
        metaText = '已配置，点击「同步」立即拉取';
      }

      const tagHtml = autoOn
        ? `<span class="provider-tag auto">每 ${cfg.autoSync.intervalHours || 6}h 自动</span>`
        : `<span class="provider-tag">${configured ? '按需手动' : '未连接'}</span>`;

      return `
        <div class="provider-card" data-plat="${d.key}">
          <div class="provider-head">
            <div class="provider-title-wrap">
              <span class="${dotClass}" aria-hidden="true"></span>
              <span class="provider-name">${escapeHtml(d.name)}</span>
              ${tagHtml}
            </div>
            <div class="provider-head-right">
              ${d.key === 'ps5' ? `<button type="button" class="provider-psplus-pill" data-open-psplus="catalog" title="查看本月会免与 PSN 会员游戏库">${PS_PLUS_ICON_SVG}<span>PS+ 会员库</span></button>` : ''}
              <span class="provider-count">${count} 款</span>
            </div>
          </div>
          <div class="provider-foot">
            <span class="${metaClass}" title="${escapeHtml(pst.message || metaText)}">${escapeHtml(metaText)}</span>
            <div class="provider-btns">
              ${d.allowManual ? `<button type="button" class="mini-btn" data-quick-add="${d.key}">+ 补录</button>` : ''}
              <button type="button" class="mini-btn" data-open-cfg="${d.key}">设置</button>
              <button type="button" class="mini-btn mini-btn-primary" data-sync-one="${d.key}"${isSyncing ? ' disabled' : ''}>${isSyncing ? '同步中' : '同步'}</button>
            </div>
          </div>
        </div>
      `;
    }).join('');

    strip.querySelectorAll('[data-open-cfg]').forEach((btn) => {
      btn.addEventListener('click', () => openLibrarySyncModal(btn.getAttribute('data-open-cfg')));
    });
    strip.querySelectorAll('[data-open-psplus]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.library.platformFilter = 'ps5';
        state.library.psSubView = btn.getAttribute('data-open-psplus') || 'catalog';
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryPlatformTabs();
        renderPsPlusSections();
        renderLibraryGrid();
        const anchor = $('lib-ps-subtabs') || $('lib-ps-catalog-panel');
        if (anchor && anchor.scrollIntoView) {
          anchor.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    });
    strip.querySelectorAll('[data-quick-add]').forEach((btn) => {
      btn.addEventListener('click', () => openLibraryGameModal({ presetPlatform: btn.getAttribute('data-quick-add') }));
    });
    strip.querySelectorAll('[data-sync-one]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const prov = btn.getAttribute('data-sync-one');
        const pcfg = (state.library.config || {})[prov] || {};
        if (!pcfg.configured) {
          openLibrarySyncModal(prov);
          return;
        }
        triggerLibrarySync([prov]);
      });
    });
  }

  function renderLibraryPlatformTabs() {
    const wrap = $('lib-platform-tabs');
    if (!wrap) return;
    const stats = state.library.stats || { total: 0, byPlatform: {} };
    const tabs = [
      { key: 'all', label: '全部平台', count: stats.total || 0 },
      { key: 'steam', label: 'Steam', count: (stats.byPlatform && stats.byPlatform.steam) || 0 },
      { key: 'ps5', label: 'PS5', count: (stats.byPlatform && stats.byPlatform.ps5) || 0 },
      { key: 'ns', label: 'NS', count: (stats.byPlatform && stats.byPlatform.ns) || 0 },
    ];
    wrap.innerHTML = tabs.map((t) => `
      <button
        type="button"
        role="tab"
        aria-selected="${state.library.platformFilter === t.key ? 'true' : 'false'}"
        class="filter-pill${state.library.platformFilter === t.key ? ' active' : ''}"
        data-lib-plat="${t.key}"
      >
        <span>${escapeHtml(t.label)}</span>
        <span class="filter-pill-count">${t.count}</span>
      </button>
    `).join('');
    wrap.querySelectorAll('[data-lib-plat]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextPlat = btn.getAttribute('data-lib-plat') || 'all';
        if (nextPlat !== 'ps5') {
          state.library.psSubView = 'owned';
        }
        state.library.platformFilter = nextPlat;
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryPlatformTabs();
        renderPsPlusSections();
        renderLibraryGrid();
      });
    });

    const hiddenBtn = $('btn-lib-toggle-hidden');
    if (hiddenBtn) {
      const hiddenCount = (stats && stats.hidden) || 0;
      hiddenBtn.textContent = state.library.showHidden ? `隐藏中 (${hiddenCount})` : `已隐藏 (${hiddenCount})`;
      hiddenBtn.classList.toggle('active', state.library.showHidden);
    }
    const gBtn = $('btn-lib-view-grid');
    const cBtn = $('btn-lib-view-compact');
    if (gBtn) gBtn.classList.toggle('active', state.library.viewMode === 'grid');
    if (cBtn) cBtn.classList.toggle('active', state.library.viewMode === 'compact');
  }

  function getFilteredLibraryGames() {
    const lib = state.library;
    const kw = (lib.search || '').trim().toLowerCase();
    const list = lib.games.filter((g) => {
      if (lib.showHidden) {
        if (!g.hidden) return false;
      } else if (g.hidden) {
        return false;
      }
      if (lib.platformFilter !== 'all' && g.platform !== lib.platformFilter) return false;
      if (lib.platformFilter === 'ps5' && lib.psLangFilter !== 'all') {
        if (!matchesPsLanguageFilter(g.languages, lib.psLangFilter)) return false;
      }
      if (lib.statusFilter !== 'all' && g.status !== lib.statusFilter) return false;
      if (lib.sourceFilter === 'manual' && g.source !== 'manual') return false;
      if (lib.sourceFilter === 'synced' && g.source === 'manual') return false;
      if (lib.sourceFilter === 'physical' && g.ownership !== 'physical') return false;
      if (lib.sourceFilter === 'guided' && !g.guideId) return false;
      const semIds = window.GuideAI && window.GuideAI.getSemanticFilterIds ? window.GuideAI.getSemanticFilterIds() : null;
      if (semIds && !semIds.has(g.id)) return false;
      if (kw && !semIds) {
        const hay = `${g.title || ''} ${g.altTitle || ''} ${g.notes || ''} ${g.subPlatform || ''}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });

    list.sort((a, b) => {
      if (lib.sort === 'playtime') {
        return (b.playtimeMinutes || 0) - (a.playtimeMinutes || 0) || (b.lastPlayedAt || 0) - (a.lastPlayedAt || 0);
      }
      if (lib.sort === 'progress') {
        return (b.trophyProgress ?? -1) - (a.trophyProgress ?? -1) || (b.playtimeMinutes || 0) - (a.playtimeMinutes || 0);
      }
      if (lib.sort === 'title') {
        return String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN');
      }
      if (lib.sort === 'updated') {
        return (b.updatedAt || 0) - (a.updatedAt || 0);
      }
      // default: recent
      return (b.lastPlayedAt || 0) - (a.lastPlayedAt || 0) || (b.playtimeMinutes || 0) - (a.playtimeMinutes || 0) || (b.updatedAt || 0) - (a.updatedAt || 0);
    });
    return list;
  }

  function bindStatusSelect(statusSel, g) {
    if (!statusSel) return;
    statusSel.addEventListener('change', async () => {
      const nextStatus = statusSel.value;
      statusSel.setAttribute('data-status', nextStatus);
      const prevStatus = g.status;
      g.status = nextStatus;
      recomputeLocalLibraryStats();
      renderLibraryStats();
      try {
        const res = await apiFetch(`/api/library/games/${encodeURIComponent(g.id)}`, {
          method: 'PATCH',
          body: JSON.stringify({ status: nextStatus, psLocale: state.library.psPlus.locale }),
        });
        if (!res.ok) throw new Error('status_update_failed');
        const data = await res.json();
        if (data.game) Object.assign(g, data.game);
      } catch (_) {
        g.status = prevStatus;
        statusSel.value = prevStatus;
        statusSel.setAttribute('data-status', prevStatus);
        recomputeLocalLibraryStats();
        renderLibraryStats();
        showLibraryBanner('状态保存失败，请检查网络连接。', true);
      }
    });
  }

  function renderLibraryPagination(shownCount, totalCount) {
    const bar = $('lib-pagination');
    if (!bar) return;
    if (totalCount <= shownCount) {
      bar.classList.add('hidden');
      bar.innerHTML = '';
      return;
    }
    const remaining = totalCount - shownCount;
    const nextBatch = Math.min(state.library.pageSize, remaining);
    bar.classList.remove('hidden');
    bar.innerHTML = `
      <span>当前显示 <strong>${shownCount}</strong> / ${totalCount} 款（按需加载可大幅节省图片流量）</span>
      <div class="lib-pagination-btns">
        <button id="btn-lib-load-more" type="button" class="primary-btn">加载更多 (+${nextBatch})</button>
        <button id="btn-lib-show-all" type="button" class="secondary-btn">展开全部 (${totalCount})</button>
      </div>
    `;
    const moreBtn = $('btn-lib-load-more');
    if (moreBtn) {
      moreBtn.addEventListener('click', () => {
        state.library.visibleLimit += state.library.pageSize;
        renderLibraryGrid();
      });
    }
    const allBtn = $('btn-lib-show-all');
    if (allBtn) {
      allBtn.addEventListener('click', () => {
        state.library.visibleLimit = totalCount;
        renderLibraryGrid();
      });
    }
  }

  function renderLibraryGrid() {
    const grid = $('lib-games-grid');
    if (!grid) return;
    if (state.library.platformFilter === 'ps5' && state.library.psSubView === 'catalog') {
      renderLibraryPagination(0, 0);
      return;
    }
    const allItems = getFilteredLibraryGames();
    const isCompact = state.library.viewMode === 'compact';
    grid.classList.toggle('is-compact', isCompact);

    if (!allItems.length) {
      renderLibraryPagination(0, 0);
      const hasAny = state.library.games.some((g) => !g.hidden);
      if (!hasAny && !state.library.showHidden) {
        grid.innerHTML = `
          <div class="lib-empty">
            <h3>游戏库还是空的</h3>
            <p>你可以先在「同步设置」里配置 Steam API Key、PS5 NPSSO 或 NS Exophase 账号自动拉取，也可以直接手动补录 PS5 实体盘与 NS 卡带。</p>
            <div class="modal-actions" style="justify-content:center;">
              <button type="button" class="primary-btn" id="btn-empty-settings">配置平台同步</button>
              <button type="button" class="secondary-btn" id="btn-empty-add-ps5">+ 补录 PS5 游戏</button>
              <button type="button" class="secondary-btn" id="btn-empty-add-ns">+ 补录 NS 游戏</button>
            </div>
          </div>
        `;
        if ($('btn-empty-settings')) $('btn-empty-settings').addEventListener('click', () => openLibrarySyncModal('steam'));
        if ($('btn-empty-add-ps5')) $('btn-empty-add-ps5').addEventListener('click', () => openLibraryGameModal({ presetPlatform: 'ps5' }));
        if ($('btn-empty-add-ns')) $('btn-empty-add-ns').addEventListener('click', () => openLibraryGameModal({ presetPlatform: 'ns' }));
      } else {
        grid.innerHTML = '<div class="lib-empty"><p>当前筛选条件下暂无匹配游戏。</p></div>';
      }
      return;
    }

    const limit = isCompact ? Math.max(state.library.visibleLimit, 60) : state.library.visibleLimit;
    const items = allItems.slice(0, limit);
    renderLibraryPagination(items.length, allItems.length);

    grid.innerHTML = '';
    items.forEach((g, idx) => {
      const platMeta = LIB_PLATFORMS[g.platform] || { badge: g.platform.toUpperCase() };
      const subLabel = g.subPlatform || platMeta.badge;
      const ownLabel = LIB_OWNERSHIP_LABELS[g.ownership] || '';
      const isManual = g.source === 'manual';
      const lastPlayedText = g.lastPlayedAt ? `最近 ${formatDateShort(g.lastPlayedAt)}` : (LIB_SOURCE_LABELS[g.source] || '');
      const linkedGuide = g.guideId ? getGame(g.guideId) : null;

      if (isCompact) {
        const row = document.createElement('article');
        row.className = 'lib-compact-row' + (g.hidden ? ' is-hidden-item' : '');
        let achSummary = '';
        if (g.trophyProgress !== null && g.trophyProgress !== undefined) {
          if (g.trophies && typeof g.trophies === 'object') {
            achSummary = `奖杯 ${g.trophyProgress}%${g.trophies.platinum ? ' · 白金' : ''}`;
          } else if (g.achievementsTotal) {
            achSummary = `成就 ${g.achievementsEarned || 0}/${g.achievementsTotal} (${g.trophyProgress}%)`;
          } else {
            achSummary = `${g.trophyProgress}%`;
          }
        }
        let guideChip = '';
        if (linkedGuide) {
          const curVer = isVersioned(linkedGuide) ? getCurrentVersionObj(linkedGuide) : null;
          const comp = computeGameCompletion(linkedGuide, curVer ? curVer.id : null);
          guideChip = `<button type="button" class="lib-compact-guide" data-open-guide="${escapeHtml(linkedGuide.id)}">攻略 ${comp.pct}% →</button>`;
        }
        const langBadgesCompact = g.platform === 'ps5' ? renderPsLanguageBadgesHtml(g.languages, { compact: true }) : '';
        row.innerHTML = `
          <div class="lib-compact-main lib-compact-main-click" role="button" tabindex="0">
            <div class="lib-compact-top">
              <span class="provider-badge plat-${escapeHtml(g.platform)}">${escapeHtml(subLabel)}</span>
              ${isManual ? '<span class="provider-tag">手动</span>' : ''}
              ${ownLabel ? `<span class="provider-tag">${escapeHtml(ownLabel)}</span>` : ''}
              ${langBadgesCompact}
              <span class="lib-compact-title" title="${escapeHtml(g.title)}">${escapeHtml(g.title)}</span>
              ${guideChip}
            </div>
            <div class="lib-compact-sub">
              <span>${escapeHtml(lastPlayedText)}</span>
              ${g.notes ? `<span>${escapeHtml(g.notes)}</span>` : ''}
            </div>
          </div>
          <div class="lib-compact-metrics">
            <span>${escapeHtml(formatPlaytime(g.playtimeMinutes))}</span>
            ${achSummary ? `<small>${escapeHtml(achSummary)}</small>` : ''}
          </div>
          <div class="lib-compact-actions">
            <select class="lib-status-select" data-status-id="${escapeHtml(g.id)}" data-status="${escapeHtml(g.status)}" aria-label="修改游玩状态">
              ${Object.entries(LIB_STATUS_LABELS).map(([k, lbl]) => `<option value="${k}"${g.status === k ? ' selected' : ''}>${escapeHtml(lbl)}</option>`).join('')}
            </select>
            ${g.platform === 'ps5' ? renderGeminiAskLinkHtml(buildPsGeminiAskPrompt({ title: g.title, altTitle: g.altTitle, devices: [subLabel], playtimeMinutes: g.playtimeMinutes, trophyProgress: g.trophyProgress, languages: g.languages })) : ''}
            <button type="button" class="mini-btn" data-open-detail="${escapeHtml(g.id)}">详情 →</button>
            <button type="button" class="lib-icon-edit" data-edit-lib="${escapeHtml(g.id)}" title="编辑游戏信息" aria-label="编辑游戏信息">${EDIT_ICON_SVG}</button>
          </div>
        `;
        bindGeminiPromptLinks(row);
        const mainClick = row.querySelector('.lib-compact-main-click');
        if (mainClick) {
          mainClick.addEventListener('click', (e) => {
            if (e.target.closest('button, select')) return;
            openLibraryDetail(g.id);
          });
          mainClick.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              openLibraryDetail(g.id);
            }
          });
        }
        const guideBtn = row.querySelector('[data-open-guide]');
        if (guideBtn) {
          guideBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            if (linkedGuide) openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide));
          });
        }
        bindStatusSelect(row.querySelector('[data-status-id]'), g);
        const detBtn = row.querySelector('[data-open-detail]');
        if (detBtn) detBtn.addEventListener('click', () => openLibraryDetail(g.id));
        const editBtn = row.querySelector('[data-edit-lib]');
        if (editBtn) editBtn.addEventListener('click', () => openLibraryGameModal({ game: g }));
        grid.appendChild(row);
        return;
      }

      const card = document.createElement('article');
      card.className = 'lib-card' + (g.hidden ? ' is-hidden-item' : '');
      card.setAttribute('data-plat', g.platform);
      card.setAttribute('tabindex', '0');
      card.style.animationDelay = `${Math.min(idx * 35, 240)}ms`;
      const fallbackText = (g.title || '').trim().slice(0, 12);
      const coverSrc = g.coverProxyUrl || g.coverUrl || '';
      const pctVal = (g.trophyProgress !== null && g.trophyProgress !== undefined)
        ? Math.max(0, Math.min(100, Number(g.trophyProgress) || 0))
        : null;

      const coverHtml = coverSrc
        ? `<img src="${escapeHtml(coverSrc)}" alt="${escapeHtml(g.title)}" loading="lazy" decoding="async" />`
        : `<span class="lib-cover-fallback">${escapeHtml(fallbackText)}</span>`;

      let progressHtml = '';
      if (pctVal !== null) {
        let detail = '';
        if (g.trophies && typeof g.trophies === 'object') {
          detail = renderTrophyMiniStrip(g.trophies);
        } else if (g.achievementsTotal) {
          detail = `<span class="trophy-mini-item"><span class="t-steam">${trophyIconSvg('achievement', 13)}</span><span>成就 ${g.achievementsEarned || 0}/${g.achievementsTotal}</span></span>`;
        }
        progressHtml = `
          <div class="lib-trophy-block">
            <div class="lib-trophy-head">
              ${detail || '<span>完成度</span>'}
              <strong>${pctVal}%</strong>
            </div>
            <div class="progress-track"><div class="progress-fill${pctVal === 100 ? ' done' : ''}" style="width:${pctVal}%"></div></div>
          </div>
        `;
      }

      let guideHtml = '';
      if (linkedGuide) {
        const curVer = isVersioned(linkedGuide) ? getCurrentVersionObj(linkedGuide) : null;
        const comp = computeGameCompletion(linkedGuide, curVer ? curVer.id : null);
        guideHtml = `
          <button type="button" class="lib-guide-link" data-open-guide="${escapeHtml(linkedGuide.id)}">
            <span>关联攻略 · ${escapeHtml(shortGameTitle(linkedGuide.meta.title))}</span>
            <span>${comp.pct}% →</span>
          </button>
        `;
      }

      const langBadgesCard = g.platform === 'ps5' ? renderPsLanguageBadgesHtml(g.languages) : '';
      card.innerHTML = `
        <div class="lib-cover" data-plat="${escapeHtml(g.platform)}">
          ${coverHtml}
          <div class="cover-top-bar">
            <div class="lib-chip-row">
              <span class="cover-chip">${escapeHtml(subLabel)}</span>
              ${isManual ? '<span class="cover-chip lib-chip-manual">手动补录</span>' : ''}
            </div>
            ${ownLabel ? `<span class="cover-chip cover-chip-muted">${escapeHtml(ownLabel)}</span>` : ''}
          </div>
          <div class="cover-bottom-bar">
            <span class="cover-meta-text">${escapeHtml(formatPlaytime(g.playtimeMinutes))}</span>
            ${pctVal !== null ? `<span class="cover-pct-badge${pctVal === 100 ? ' done' : ''}">${pctVal}%</span>` : ''}
          </div>
        </div>
        <div class="lib-card-body">
          <div class="lib-card-head">
            <h3 class="lib-card-title" title="${escapeHtml(g.altTitle && g.altTitle !== g.title ? `${g.title}（${g.altTitle}）` : g.title)}">${escapeHtml(g.title)}</h3>
            <div class="lib-meta-line">
              <span>${escapeHtml(lastPlayedText)}</span>
              <span>${escapeHtml(LIB_SOURCE_LABELS[g.source] || '')}</span>
            </div>
            ${langBadgesCard ? `<div class="lib-lang-row">${langBadgesCard}</div>` : ''}
          </div>
          ${progressHtml}
          ${g.notes ? `<p class="lib-notes">${escapeHtml(g.notes)}</p>` : ''}
          ${guideHtml}
          <div class="lib-card-foot">
            <select class="lib-status-select" data-status-id="${escapeHtml(g.id)}" data-status="${escapeHtml(g.status)}" aria-label="修改游玩状态">
              ${Object.entries(LIB_STATUS_LABELS).map(([k, lbl]) => `<option value="${k}"${g.status === k ? ' selected' : ''}>${escapeHtml(lbl)}</option>`).join('')}
            </select>
            <div class="provider-btns">
              ${g.platform === 'ps5' ? renderGeminiAskLinkHtml(buildPsGeminiAskPrompt({ title: g.title, altTitle: g.altTitle, devices: [subLabel], playtimeMinutes: g.playtimeMinutes, trophyProgress: g.trophyProgress, languages: g.languages })) : ''}
              <button type="button" class="lib-icon-edit" data-edit-lib="${escapeHtml(g.id)}" title="编辑信息" aria-label="编辑信息">${EDIT_ICON_SVG}</button>
              <button type="button" class="lib-card-enter" data-open-detail="${escapeHtml(g.id)}">详情 →</button>
            </div>
          </div>
        </div>
      `;

      const img = card.querySelector('.lib-cover img');
      if (img) {
        img.addEventListener('error', () => {
          const span = document.createElement('span');
          span.className = 'lib-cover-fallback';
          span.textContent = fallbackText;
          img.replaceWith(span);
        });
      }

      card.addEventListener('pointerenter', (e) => {
        if (e.pointerType === 'touch') return;
        setHomeAmbient(platformAmbientTheme(g.platform), coverSrc);
      });
      card.addEventListener('pointerleave', (e) => {
        if (e.pointerType === 'touch') return;
        scheduleHomeAmbientReset();
      });
      card.addEventListener('click', (e) => {
        if (e.target.closest('button, select, input, a')) return;
        openLibraryDetail(g.id);
      });
      card.addEventListener('keydown', (e) => {
        if ((e.key === 'Enter' || e.key === ' ') && e.target === card) {
          e.preventDefault();
          openLibraryDetail(g.id);
        }
      });

      const guideBtn = card.querySelector('[data-open-guide]');
      if (guideBtn) {
        guideBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (linkedGuide) openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide));
        });
      }

      bindStatusSelect(card.querySelector('[data-status-id]'), g);
      bindGeminiPromptLinks(card);

      const detBtn = card.querySelector('[data-open-detail]');
      if (detBtn) {
        detBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          openLibraryDetail(g.id);
        });
      }

      const editBtn = card.querySelector('[data-edit-lib]');
      if (editBtn) {
        editBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          openLibraryGameModal({ game: g });
        });
      }

      grid.appendChild(card);
    });
  }

  // =========================================================================
  // PlayStation Plus Monthly Games Showcase & Membership Catalog Browser
  // =========================================================================

  const PS_PLUS_ICON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M10.5 3h3v7.5H21v3h-7.5V21h-3v-7.5H3v-3h7.5V3z"/></svg>';
  const PS_REFRESH_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/></svg>';
  const PS_EXT_LINK_SVG = '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';
  const PS_LANG_SVG = '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>';
  const PS_VOICE_SVG = '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>';
  const PS_LANG_FILTER_OPTIONS = [
    { key: 'all', label: '全部语言' },
    { key: 'zh', label: '含中文' },
    { key: 'zh_hans', label: '简体中文' },
    { key: 'zh_hant', label: '繁体中文' },
    { key: 'zh_voice', label: '中文配音' },
    { key: 'no_zh', label: '无中文' },
  ];
  const PS_LOCALES_FALLBACK = [
    { code: 'zh-hans-hk', label: '港服（简中）', short: '港服' },
    { code: 'zh-hant-tw', label: '台服（繁中）', short: '台服' },
    { code: 'ja-jp', label: '日服', short: '日服' },
    { code: 'en-us', label: '美服', short: '美服' },
  ];
  const PS_TIER_META = {
    essential: { label: '一档会免', cls: 'ps-tier-essential' },
    extra: { label: '二档 · 游戏目录', cls: 'ps-tier-extra' },
    deluxe: { label: '三档 · 经典目录', cls: 'ps-tier-deluxe' },
    ubisoft: { label: 'Ubisoft+ 经典', cls: 'ps-tier-ubisoft' },
  };

  function getPsLocaleShort(code) {
    const pp = state.library.psPlus;
    const list = (pp.data && Array.isArray(pp.data.supportedLocales) && pp.data.supportedLocales.length)
      ? pp.data.supportedLocales
      : PS_LOCALES_FALLBACK;
    const hit = list.find((x) => x.code === code);
    return (hit && (hit.short || hit.label)) || '港服';
  }

  function matchesPsLanguageFilter(langs, filterKey) {
    if (!filterKey || filterKey === 'all') return true;
    if (!langs || !langs.known) return false;
    if (filterKey === 'zh') return !!langs.hasChinese;
    if (filterKey === 'zh_hans') return !!langs.hasZhHans;
    if (filterKey === 'zh_hant') return !!langs.hasZhHant;
    if (filterKey === 'zh_voice') return !!langs.hasChineseVoice;
    if (filterKey === 'no_zh') {
      return Array.isArray(langs.screen) && langs.screen.length > 0 && !langs.hasChinese;
    }
    return true;
  }

  function formatPsLanguageTooltip(langs) {
    if (!langs || !langs.known) return '';
    const parts = [];
    if (langs.locale) parts.push(`${getPsLocaleShort(langs.locale)}官方标注`);
    if (Array.isArray(langs.screenLabels) && langs.screenLabels.length) {
      parts.push(`屏幕语言：${langs.screenLabels.join('、')}`);
    }
    if (Array.isArray(langs.spokenLabels) && langs.spokenLabels.length) {
      parts.push(`语音：${langs.spokenLabels.join('、')}`);
    }
    return parts.join(' ｜ ');
  }

  function renderPsLanguageBadgesHtml(langs, { compact = false } = {}) {
    if (!langs || (!langs.badge && !langs.voiceBadge)) return '';
    const tip = formatPsLanguageTooltip(langs);
    const clsExtra = compact ? ' is-compact' : '';
    const pieces = [];
    if (langs.badge) {
      const tone = langs.hasChinese ? 'is-zh' : 'is-nozh';
      pieces.push(
        `<span class="ps-lang-chip ${tone}${clsExtra}" title="${escapeHtml(tip)}">${PS_LANG_SVG}<span>${escapeHtml(langs.badge)}</span></span>`
      );
    }
    if (langs.voiceBadge) {
      pieces.push(
        `<span class="ps-lang-chip is-voice${clsExtra}" title="${escapeHtml(tip)}">${PS_VOICE_SVG}<span>${escapeHtml(langs.voiceBadge)}</span></span>`
      );
    }
    return pieces.join('');
  }

  function stopPsLanguagePolls() {
    if (state.library.psPlus.langPollTimer) {
      clearTimeout(state.library.psPlus.langPollTimer);
      state.library.psPlus.langPollTimer = null;
    }
    if (state.library.psLangPollTimer) {
      clearTimeout(state.library.psLangPollTimer);
      state.library.psLangPollTimer = null;
    }
  }

  function applyPsPlusLanguagesMap(locale, langMap, syncMeta) {
    const pp = state.library.psPlus;
    if (!pp.data || pp.data.locale !== locale) return;
    pp.langSync = syncMeta;
    pp.data.languageSync = syncMeta;
    const map = (langMap && typeof langMap === 'object') ? langMap : {};
    const patchList = (arr) => {
      (arr || []).forEach((item) => {
        if (Object.prototype.hasOwnProperty.call(map, item.conceptId)) {
          item.languages = map[item.conceptId];
          if (item.ownedGameId) {
            const owned = state.library.games.find((g) => g.id === item.ownedGameId);
            if (owned && (!owned.languages || owned.languages.locale !== locale)) {
              owned.languages = map[item.conceptId];
            }
          }
        }
      });
    };
    patchList(pp.data.monthly);
    patchList(pp.data.catalog);

    if (state.library.platformFilter === 'ps5') {
      if (state.library.psSubView === 'catalog') {
        updatePsCatalogLangProgressUi();
        renderPsCatalogGridOnly();
      } else {
        renderPsMonthlyShelf();
        renderPsLibraryLangBar();
        renderLibraryGrid();
      }
    }
  }

  function updatePsCatalogLangProgressUi() {
    const pp = state.library.psPlus;
    const info = pp.langSync || (pp.data && pp.data.languageSync) || null;
    const refBtn = $('btn-ps-cat-lang-refresh');
    if (refBtn) {
      const runningNow = !!(info && info.running);
      refBtn.disabled = runningNow;
      refBtn.innerHTML = `<span class="${runningNow ? 'ps-spin' : ''}" style="display:inline-flex;vertical-align:middle;">${PS_REFRESH_SVG}</span><span>${runningNow ? '同步中' : '刷新语言'}</span>`;
    }
    const box = $('ps-catalog-lang-progress');
    if (!box) return;
    if (!info || !info.total) {
      box.classList.add('hidden');
      box.innerHTML = '';
      return;
    }
    const cached = Number(info.cached) || 0;
    const total = Number(info.total) || 0;
    const running = !!info.running;
    if (!running && cached >= total) {
      box.classList.add('hidden');
      box.innerHTML = '';
      return;
    }
    const pct = total > 0 ? Math.min(100, Math.round((cached / total) * 100)) : 0;
    const locShort = getPsLocaleShort(info.locale || pp.locale);
    box.classList.remove('hidden');
    box.innerHTML = `
      <div class="ps-lang-progress-head">
        <span class="ps-lang-progress-text">
          ${PS_LANG_SVG}
          <span>${running ? `正在后台补充${escapeHtml(locShort)}官方支持语言（字幕 / 语音）` : `${escapeHtml(locShort)}语言数据已同步 ${cached} / ${total} 款`}</span>
        </span>
        <span class="ps-lang-progress-right">
          <strong>${cached} / ${total}</strong>
          ${!running ? '<button type="button" class="mini-btn" id="btn-ps-cat-lang-resume">继续补充</button>' : ''}
        </span>
      </div>
      <div class="ps-lang-progress-track"><div class="ps-lang-progress-fill${running ? ' is-running' : ''}" style="width:${pct}%"></div></div>
    `;
    const resumeBtn = $('btn-ps-cat-lang-resume');
    if (resumeBtn) {
      resumeBtn.addEventListener('click', () => startPsPlusLanguageSync(pp.locale, false, { manual: true }));
    }
  }

  function schedulePsPlusLangPoll(locale, delayMs = 2800) {
    const pp = state.library.psPlus;
    if (pp.langPollTimer) clearTimeout(pp.langPollTimer);
    pp.langPollTimer = setTimeout(async () => {
      pp.langPollTimer = null;
      if (state.isOffline || pp.locale !== locale) return;
      if ($('view-library') && $('view-library').classList.contains('hidden')) return;
      try {
        const res = await apiFetch(`/api/library/ps-plus/languages?locale=${encodeURIComponent(locale)}`);
        if (!res.ok) return;
        const payload = await res.json();
        if (pp.locale !== locale) return;
        const syncMeta = {
          locale: payload.locale || locale,
          cached: Number(payload.cached) || 0,
          matched: Number(payload.matched ?? payload.cached) || 0,
          total: Number(payload.total) || 0,
          running: !!payload.running,
        };
        applyPsPlusLanguagesMap(locale, payload.languages, syncMeta);
        if (syncMeta.running) {
          schedulePsPlusLangPoll(locale);
        }
      } catch (_) {
        // Keep silent on transient poll hiccups
      }
    }, delayMs);
  }

  async function startPsPlusLanguageSync(locale, force = false, { manual = false } = {}) {
    const pp = state.library.psPlus;
    if (!locale || state.isOffline) return;
    if (!force && !manual && pp.langSyncRequested.has(locale) && !(pp.langSync && pp.langSync.running)) return;
    pp.langSyncRequested.add(locale);
    if (force && pp.langSync && pp.langSync.locale === locale) {
      pp.langSync = { ...pp.langSync, running: true };
      updatePsCatalogLangProgressUi();
    }
    try {
      const res = await apiFetch('/api/library/ps-plus/languages/sync', {
        method: 'POST',
        body: JSON.stringify({ locale, force }),
      });
      if (!res.ok) return;
      const payload = await res.json();
      if (pp.locale !== locale) return;
      const syncMeta = {
        locale: payload.locale || locale,
        cached: Number(payload.cached) || 0,
        matched: Number(payload.matched ?? payload.cached) || 0,
        total: Number(payload.total) || 0,
        running: !!payload.running,
      };
      pp.langSync = syncMeta;
      if (pp.data && pp.data.locale === locale) {
        pp.data.languageSync = syncMeta;
      }
      updatePsCatalogLangProgressUi();
      if (syncMeta.running) {
        schedulePsPlusLangPoll(locale);
      } else {
        const snapRes = await apiFetch(`/api/library/ps-plus/languages?locale=${encodeURIComponent(locale)}`);
        if (snapRes.ok) {
          const snap = await snapRes.json();
          if (pp.locale === locale) {
            applyPsPlusLanguagesMap(locale, snap.languages, {
              locale: snap.locale || locale,
              cached: Number(snap.cached) || 0,
              matched: Number(snap.matched ?? snap.cached) || 0,
              total: Number(snap.total) || 0,
              running: !!snap.running,
            });
          }
        }
      }
    } catch (_) {
      // Ignore background sync failures gracefully
    }
  }

  function applyPsLibraryLanguagesMap(locale, langMap, syncMeta) {
    state.library.psLangSync = syncMeta;
    const map = (langMap && typeof langMap === 'object') ? langMap : {};
    state.library.games.forEach((g) => {
      if (g.platform !== 'ps5') return;
      if (Object.prototype.hasOwnProperty.call(map, g.id)) {
        g.languages = map[g.id];
      } else if (g.languages && g.languages.locale && g.languages.locale !== locale) {
        g.languages = null;
      }
    });
    if (state.library.detailGame && state.library.detailGame.platform === 'ps5') {
      const gid = state.library.detailGame.id;
      if (Object.prototype.hasOwnProperty.call(map, gid)) {
        state.library.detailGame.languages = map[gid];
        renderLibraryDetailHero();
        renderLibraryDetailDossier();
      } else if (state.library.detailGame.languages && state.library.detailGame.languages.locale !== locale) {
        state.library.detailGame.languages = null;
        renderLibraryDetailHero();
        renderLibraryDetailDossier();
      }
    }
    if (state.library.platformFilter === 'ps5' && state.library.psSubView === 'owned') {
      renderPsLibraryLangBar();
      renderLibraryGrid();
    }
  }

  function schedulePsLibraryLangPoll(locale, delayMs = 2800) {
    if (state.library.psLangPollTimer) clearTimeout(state.library.psLangPollTimer);
    state.library.psLangPollTimer = setTimeout(async () => {
      state.library.psLangPollTimer = null;
      if (state.isOffline || state.library.psPlus.locale !== locale) return;
      const inLib = $('view-library') && !$('view-library').classList.contains('hidden');
      const inDetail = $('view-library-detail') && !$('view-library-detail').classList.contains('hidden');
      if (!inLib && !inDetail) return;
      try {
        const res = await apiFetch(`/api/library/ps-languages?locale=${encodeURIComponent(locale)}`);
        if (!res.ok) return;
        const payload = await res.json();
        if (state.library.psPlus.locale !== locale) return;
        const syncMeta = {
          locale: payload.locale || locale,
          cached: Number(payload.cached) || 0,
          matched: Number(payload.matched ?? payload.cached) || 0,
          total: Number(payload.total) || 0,
          running: !!payload.running,
        };
        applyPsLibraryLanguagesMap(locale, payload.languages, syncMeta);
        if (syncMeta.running) {
          schedulePsLibraryLangPoll(locale);
        }
      } catch (_) {
        // Silent retry avoidance
      }
    }, delayMs);
  }

  async function loadPsLibraryLanguages(locale, autoSyncMissing = true) {
    if (!locale || state.isOffline) return;
    try {
      const res = await apiFetch(`/api/library/ps-languages?locale=${encodeURIComponent(locale)}`);
      if (!res.ok) return;
      const payload = await res.json();
      if (state.library.psPlus.locale !== locale) return;
      const syncMeta = {
        locale: payload.locale || locale,
        cached: Number(payload.cached) || 0,
        matched: Number(payload.matched ?? payload.cached) || 0,
        total: Number(payload.total) || 0,
        running: !!payload.running,
      };
      applyPsLibraryLanguagesMap(locale, payload.languages, syncMeta);
      if (syncMeta.running) {
        schedulePsLibraryLangPoll(locale);
      } else if (autoSyncMissing && syncMeta.total > 0 && syncMeta.cached < syncMeta.total) {
        startPsLibraryLanguageSync(locale, { force: false });
      }
    } catch (_) {
      // Ignore network hiccup
    }
  }

  async function startPsLibraryLanguageSync(locale, { force = false, manual = false, gameIds = null, wait = false } = {}) {
    if (!locale || state.isOffline) return null;
    if (!force && !manual && !gameIds && state.library.psLangSyncRequested.has(locale) && !(state.library.psLangSync && state.library.psLangSync.running)) {
      return null;
    }
    if (!gameIds) state.library.psLangSyncRequested.add(locale);
    try {
      const body = { locale, force };
      if (Array.isArray(gameIds) && gameIds.length) {
        body.gameIds = gameIds;
        if (wait) body.wait = true;
      }
      const res = await apiFetch('/api/library/ps-languages/sync', {
        method: 'POST',
        body: JSON.stringify(body),
      });
      if (!res.ok) return null;
      const payload = await res.json();
      if (state.library.psPlus.locale !== locale) return payload;
      const syncMeta = {
        locale: payload.locale || locale,
        cached: Number(payload.cached) || 0,
        matched: Number(payload.matched ?? payload.cached) || 0,
        total: Number(payload.total) || 0,
        running: !!payload.running,
      };
      applyPsLibraryLanguagesMap(locale, payload.languages, syncMeta);
      if (syncMeta.running && !wait) {
        schedulePsLibraryLangPoll(locale);
      }
      return payload;
    } catch (_) {
      return null;
    }
  }

  async function refreshSinglePsGameLanguage(itemId, locale, force = false) {
    if (!itemId || !locale || state.isOffline) return;
    const reqId = ++state.library.detailLangReqSeq;
    if (
      state.library.detailGame &&
      state.library.detailGame.id === itemId &&
      state.library.detailGame.languages &&
      state.library.detailGame.languages.locale !== locale
    ) {
      state.library.detailGame.languages = null;
    }
    state.library.detailLangLoading = true;
    renderLibraryDetailHero();
    renderLibraryDetailDossier();
    try {
      await startPsLibraryLanguageSync(locale, { force, manual: true, gameIds: [itemId], wait: true });
    } finally {
      if (reqId === state.library.detailLangReqSeq && state.library.detailGameId === itemId) {
        state.library.detailLangLoading = false;
        renderLibraryDetailHero();
        renderLibraryDetailDossier();
      }
    }
  }

  function renderPsLibraryLangBar() {
    const bar = $('lib-ps-lang-bar');
    if (!bar) return;
    const show = state.library.platformFilter === 'ps5' && state.library.psSubView === 'owned';
    bar.classList.toggle('hidden', !show);
    if (!show) {
      bar.innerHTML = '';
      return;
    }
    const loc = state.library.psPlus.locale || 'zh-hans-hk';
    const locShort = getPsLocaleShort(loc);
    const info = state.library.psLangSync || { locale: loc, cached: 0, matched: 0, total: 0, running: false };
    const cached = Number(info.cached) || 0;
    const matched = Number(info.matched ?? info.cached) || 0;
    const total = Number(info.total) || 0;
    const running = !!info.running;
    const curFilter = state.library.psLangFilter || 'all';

    let statusHtml = '';
    if (total > 0) {
      if (running) {
        statusHtml = `<span class="ps-lang-status is-running">${PS_REFRESH_SVG}<span>正在补充${escapeHtml(locShort)}语言 ${cached}/${total}</span></span>`;
      } else {
        statusHtml = `<span class="ps-lang-status"><span>${escapeHtml(locShort)}已识别 ${matched}/${total}</span></span>`;
      }
    }

    bar.innerHTML = `
      <div class="ps-lang-bar-left">
        <span class="ps-lang-bar-label">${PS_LANG_SVG}<span>${escapeHtml(locShort)}语言</span></span>
        <div class="ps-chip-group ps-lang-chip-group" role="group" aria-label="按支持语言筛选 PS5 藏品">
          ${PS_LANG_FILTER_OPTIONS.map((opt) => (
            `<button type="button" class="ps-chip-btn${curFilter === opt.key ? ' active' : ''}" data-lib-ps-lang="${opt.key}">${escapeHtml(opt.label)}</button>`
          )).join('')}
        </div>
      </div>
      <div class="ps-lang-bar-right">
        ${statusHtml}
        <button type="button" class="mini-btn" id="btn-lib-ps-lang-refresh"${running ? ' disabled' : ''} title="刷新当前区服 PS5 藏品官方支持语言">
          <span class="${running ? 'ps-spin' : ''}" style="display:inline-flex;vertical-align:middle;">${PS_REFRESH_SVG}</span>
          <span>${running ? '同步中' : '刷新语言'}</span>
        </button>
      </div>
    `;

    bar.querySelectorAll('[data-lib-ps-lang]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.library.psLangFilter = btn.getAttribute('data-lib-ps-lang') || 'all';
        state.library.visibleLimit = state.library.pageSize;
        bar.querySelectorAll('[data-lib-ps-lang]').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-lib-ps-lang') === state.library.psLangFilter);
        });
        renderLibraryGrid();
      });
    });
    const refBtn = $('btn-lib-ps-lang-refresh');
    if (refBtn) {
      refBtn.addEventListener('click', () => {
        startPsLibraryLanguageSync(loc, { force: true, manual: true });
      });
    }
  }

  function normalizeLibTitleClient(raw) {
    return String(raw || '')
      .toLowerCase()
      .replace(/[™®©]/g, '')
      .replace(/\b(ps5|ps4|playstation\s*5|playstation\s*4)\b/g, ' ')
      .replace(/[^0-9a-z\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+/g, '');
  }

  function extractTitleIdClient(raw) {
    const m = String(raw || '').toUpperCase().match(/(?:^|[^0-9A-Z])((?:PPSA|CUSA|NPUB|NPEB|NPJB|PCSE|PCSH|PCSD|PCSB|PCSA|PCSG)\d{5})(?=$|[^0-9A-Z])/);
    return m ? m[1] : '';
  }

  function syncPsPlusOwnedMarkers() {
    const data = state.library.psPlus.data;
    if (!data) return;
    const psGames = state.library.games.filter((g) => !g.hidden && g.platform === 'ps5');
    const byTid = new Map();
    const byNorm = new Map();
    psGames.forEach((g) => {
      const tid = extractTitleIdClient(g.externalId);
      if (tid && !byTid.has(tid)) byTid.set(tid, g);
      [g.title, g.altTitle].forEach((t) => {
        const nt = normalizeLibTitleClient(t);
        if (nt && !byNorm.has(nt)) byNorm.set(nt, g);
      });
    });

    const applyList = (arr) => {
      let ownedCnt = 0;
      (arr || []).forEach((item) => {
        const tid = extractTitleIdClient(item.titleId || item.productId);
        let matched = (tid && byTid.get(tid)) || null;
        if (!matched) {
          for (const t of [item.name, item.nameEn]) {
            const nt = normalizeLibTitleClient(t);
            if (nt && byNorm.has(nt)) {
              matched = byNorm.get(nt);
              break;
            }
          }
        }
        if (matched) {
          item.ownedGameId = matched.id;
          item.ownedStatus = matched.status || '';
          item.ownedPlaytimeMinutes = Number(matched.playtimeMinutes) || 0;
          item.ownedTrophyProgress = matched.trophyProgress;
          if (matched.guideId && !item.guideId) item.guideId = matched.guideId;
          ownedCnt++;
        } else {
          item.ownedGameId = '';
          item.ownedStatus = '';
          item.ownedPlaytimeMinutes = 0;
          item.ownedTrophyProgress = null;
        }
      });
      return ownedCnt;
    };

    applyList(data.monthly);
    const ownedInCatalog = applyList(data.catalog);
    if (data.counts) {
      data.counts.ownedInCatalog = ownedInCatalog;
    }
  }

  async function loadPsPlusCatalog(forceRefresh = false) {
    const pp = state.library.psPlus;
    if (!forceRefresh && pp.data && pp.data.locale === pp.locale && !pp.error) {
      // Invalidate any stale in-flight request for another locale and sync UI
      pp.reqSeq++;
      pp.loading = false;
      pp.loadingLocale = '';
      renderPsPlusSections();
      return;
    }
    if (pp.loading && !forceRefresh && pp.loadingLocale === pp.locale) return;
    const reqId = ++pp.reqSeq;
    const reqLocale = pp.locale;
    pp.loading = true;
    pp.loadingLocale = reqLocale;
    pp.error = '';
    renderPsPlusSections();
    try {
      const qs = new URLSearchParams({ locale: reqLocale });
      if (forceRefresh) qs.set('refresh', '1');
      const res = await apiFetch(`/api/library/ps-plus?${qs.toString()}`);
      const payload = await res.json().catch(() => ({}));
      if (reqId !== pp.reqSeq) return;
      if (!res.ok) {
        throw new Error(payload.message || payload.error || `HTTP ${res.status}`);
      }
      if (payload.locale && payload.locale !== pp.locale) {
        pp.locale = payload.locale;
        localStorage.setItem('guide_ps_plus_locale', payload.locale);
      }
      pp.data = payload;
      pp.langSync = payload.languageSync || null;
      pp.error = '';
      syncPsPlusOwnedMarkers();
      const lsync = pp.langSync;
      if (!state.isOffline && lsync && lsync.total > 0) {
        if (lsync.running) {
          schedulePsPlusLangPoll(pp.locale);
        } else if (lsync.cached < lsync.total) {
          startPsPlusLanguageSync(pp.locale, false);
        }
      }
    } catch (err) {
      if (reqId !== pp.reqSeq) return;
      const offline = state.isOffline || (typeof navigator !== 'undefined' && navigator.onLine === false);
      pp.error = offline
        ? '当前处于离线模式，恢复网络后即可查看本月会免与 PSN 会员库。'
        : `加载 PlayStation Plus 目录失败：${err.message || '请稍后重试'}`;
    } finally {
      if (reqId === pp.reqSeq) {
        pp.loading = false;
        pp.loadingLocale = '';
        renderPsPlusSections();
      }
    }
  }

  function switchPsPlusLocale(nextLocale) {
    const pp = state.library.psPlus;
    if (!nextLocale || nextLocale === pp.locale) return;
    stopPsLanguagePolls();
    pp.locale = nextLocale;
    pp.genre = 'all';
    pp.visibleLimit = pp.pageSize;
    localStorage.setItem('guide_ps_plus_locale', nextLocale);
    loadPsPlusCatalog(false);
    loadPsLibraryLanguages(nextLocale, true);
  }

  function openPsPlusQuickAdd(item, isMonthly) {
    const data = state.library.psPlus.data;
    const monthLabel = (data && data.monthLabel) || '';
    const locLabel = (data && data.localeLabel) || '';
    const devices = Array.isArray(item.devices) ? item.devices : [];
    const subPlatform = devices.includes('PS5') ? 'PS5' : (devices[0] || 'PS5');
    const tierNote = isMonthly
      ? `PS Plus 本月会免${monthLabel ? `（${monthLabel}）` : ''}${locLabel ? ` · ${locLabel}` : ''}`
      : `PS Plus ${item.tierLabel || '会员库'}${locLabel ? ` · ${locLabel}` : ''}`;
    openLibraryGameModal({
      presetPlatform: 'ps5',
      prefill: {
        title: item.name || item.nameEn || '',
        subPlatform,
        ownership: 'subscription',
        status: 'backlog',
        coverUrl: item.imageUrl || '',
        guideId: item.guideId || '',
        notes: tierNote,
        psnConceptId: item.conceptId || '',
        psnProductId: item.productId || '',
      },
    });
  }

  function renderPsLocalePillsHtml() {
    const pp = state.library.psPlus;
    const locales = (pp.data && Array.isArray(pp.data.supportedLocales) && pp.data.supportedLocales.length)
      ? pp.data.supportedLocales
      : PS_LOCALES_FALLBACK;
    return `
      <div class="ps-locale-pills" role="group" aria-label="切换 PlayStation Store 区服">
        ${locales.map((loc) => `
          <button
            type="button"
            class="ps-locale-pill${pp.locale === loc.code ? ' active' : ''}"
            data-ps-locale="${escapeHtml(loc.code)}"
            title="${escapeHtml(loc.label)}"
          >${escapeHtml(loc.short || loc.label)}</button>
        `).join('')}
      </div>
    `;
  }

  function renderPsSubtabs() {
    const bar = $('lib-ps-subtabs');
    if (!bar) return;
    const isPs5 = state.library.platformFilter === 'ps5';
    bar.classList.toggle('hidden', !isPs5);
    if (!isPs5) {
      bar.innerHTML = '';
      return;
    }
    const stats = state.library.stats || { byPlatform: {} };
    const ownedPsCount = (stats.byPlatform && stats.byPlatform.ps5) || 0;
    const ppData = state.library.psPlus.data;
    const catalogCount = ppData && ppData.counts ? ppData.counts.catalogTotal : null;
    const sub = state.library.psSubView;

    bar.innerHTML = `
      <div class="ps-subtabs-group">
        <button type="button" role="tab" aria-selected="${sub === 'owned' ? 'true' : 'false'}" class="ps-subtab-btn${sub === 'owned' ? ' active' : ''}" data-ps-sub="owned">
          <span>我的 PS5 藏品</span>
          <span class="ps-subtab-count">${ownedPsCount}</span>
        </button>
        <button type="button" role="tab" aria-selected="${sub === 'catalog' ? 'true' : 'false'}" class="ps-subtab-btn${sub === 'catalog' ? ' active' : ''}" data-ps-sub="catalog">
          ${PS_PLUS_ICON_SVG}
          <span>PSN 会员库</span>
          ${catalogCount !== null ? `<span class="ps-subtab-count">${catalogCount}</span>` : ''}
        </button>
      </div>
      ${renderPsLocalePillsHtml()}
    `;

    bar.querySelectorAll('[data-ps-sub]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.library.psSubView = btn.getAttribute('data-ps-sub') || 'owned';
        state.library.psPlus.visibleLimit = state.library.psPlus.pageSize;
        renderPsPlusSections();
        renderLibraryGrid();
      });
    });
    bar.querySelectorAll('[data-ps-locale]').forEach((btn) => {
      btn.addEventListener('click', () => switchPsPlusLocale(btn.getAttribute('data-ps-locale')));
    });
  }

  function buildPsPlusCardElement(item, { isMonthly = false } = {}) {
    const card = document.createElement('article');
    card.className = 'ps-plus-card' + (isMonthly ? ' is-monthly' : '');
    const tierKey = isMonthly ? 'essential' : (item.primaryTier || 'extra');
    const tierMeta = PS_TIER_META[tierKey] || PS_TIER_META.extra;
    const devices = Array.isArray(item.devices) ? item.devices : [];
    const deviceText = devices.length ? devices.join(' / ') : 'PS5';
    const coverSrc = item.coverProxyUrl || item.imageUrl || '';
    const fallbackText = (item.name || '').trim().slice(0, 12);
    const linkedGuide = item.guideId ? getGame(item.guideId) : null;
    const genres = (item.genreLabels || []).slice(0, 2);
    const extraTags = [];
    if (!isMonthly && item.isMonthly) {
      extraTags.push('<span class="ps-tier-chip ps-tier-essential">本月会免</span>');
    }
    if (!isMonthly && item.isUbisoft && tierKey !== 'ubisoft') {
      extraTags.push('<span class="ps-tier-chip ps-tier-ubisoft">Ubisoft+</span>');
    }

    let guideHtml = '';
    if (linkedGuide) {
      const curVer = isVersioned(linkedGuide) ? getCurrentVersionObj(linkedGuide) : null;
      const comp = computeGameCompletion(linkedGuide, curVer ? curVer.id : null);
      guideHtml = `
        <button type="button" class="lib-guide-link" data-ps-guide="${escapeHtml(linkedGuide.id)}">
          <span>站内攻略 · ${escapeHtml(shortGameTitle(linkedGuide.meta.title))}</span>
          <span>${comp.pct}% →</span>
        </button>
      `;
    }

    const geminiPrompt = buildPsGeminiAskPrompt({
      title: item.name,
      altTitle: item.nameEn,
      devices,
      tierDesc: isMonthly ? 'PS Plus 本月会免' : `PS Plus ${tierMeta.label}`,
      playtimeMinutes: item.ownedPlaytimeMinutes || 0,
      trophyProgress: item.ownedGameId ? item.ownedTrophyProgress : null,
      languages: item.languages || null,
    });

    const actionHtml = item.ownedGameId
      ? `<button type="button" class="mini-btn mini-btn-primary" data-ps-owned="${escapeHtml(item.ownedGameId)}">藏馆档案 →</button>`
      : `<button type="button" class="mini-btn" data-ps-add="${escapeHtml(item.conceptId)}">+ 收录</button>`;

    const sortMode = state.library.psPlus.sort;
    const addedDate = item.addedDate || '';
    const relDate = item.releaseDate || '';
    let dateLabel = '';
    if (sortMode === 'release' && relDate) {
      dateLabel = `上架 ${relDate.slice(0, 7)}`;
    } else if (addedDate) {
      dateLabel = `入库 ${addedDate}`;
    } else if (relDate) {
      dateLabel = `上架 ${relDate.slice(0, 7)}`;
    }
    const dateTooltipParts = [];
    if (addedDate) dateTooltipParts.push(`进入会员库：${addedDate}`);
    if (relDate) dateTooltipParts.push(`商店上架/发售：${relDate}`);
    const dateTooltip = dateTooltipParts.join(' ｜ ');

    card.innerHTML = `
      <div class="ps-plus-cover">
        ${coverSrc
          ? `<img class="ps-plus-cover-bg" src="${escapeHtml(coverSrc)}" alt="" aria-hidden="true" loading="lazy" decoding="async" /><img class="ps-plus-cover-art" src="${escapeHtml(coverSrc)}" alt="${escapeHtml(item.name)}" loading="lazy" decoding="async" />`
          : `<span class="lib-cover-fallback">${escapeHtml(fallbackText)}</span>`}
        <div class="ps-plus-cover-top">
          <div class="lib-chip-row">
            <span class="ps-tier-chip ${tierMeta.cls}">${escapeHtml(tierMeta.label)}</span>
            ${extraTags.join('')}
          </div>
          ${item.ownedGameId ? '<span class="ps-owned-chip">已在藏馆</span>' : ''}
        </div>
        <div class="ps-plus-cover-bottom">
          <span class="ps-device-chip">${escapeHtml(deviceText)}</span>
          ${item.ownedGameId && item.ownedTrophyProgress !== null && item.ownedTrophyProgress !== undefined
            ? `<span class="cover-pct-badge${item.ownedTrophyProgress === 100 ? ' done' : ''}">${item.ownedTrophyProgress}%</span>`
            : ''}
        </div>
      </div>
      <div class="ps-plus-body">
        <h4 class="ps-plus-title" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</h4>
        ${item.nameEn ? `<p class="ps-plus-subtitle" title="${escapeHtml(item.nameEn)}">${escapeHtml(item.nameEn)}</p>` : ''}
        ${guideHtml}
        <div class="ps-plus-meta-row">
          ${renderPsLanguageBadgesHtml(item.languages)}
          ${genres.map((g) => `<span class="ps-genre-pill">${escapeHtml(g)}</span>`).join('')}
          ${dateLabel ? `<span class="ps-date-tag${addedDate && sortMode !== 'release' ? ' is-added' : ''}" title="${escapeHtml(dateTooltip)}">${escapeHtml(dateLabel)}</span>` : ''}
        </div>
        <div class="ps-plus-foot">
          <div class="ps-plus-foot-left">${actionHtml}</div>
          <div class="ps-plus-foot-right">
            ${renderGeminiAskLinkHtml(geminiPrompt)}
            ${item.storeUrl
              ? `<a class="ps-store-link" href="${escapeHtml(item.storeUrl)}" target="_blank" rel="noopener noreferrer">${isMonthly ? '商店领取' : 'PS Store'} ${PS_EXT_LINK_SVG}</a>`
              : ''}
          </div>
        </div>
      </div>
    `;

    const img = card.querySelector('.ps-plus-cover-art');
    if (img) {
      img.addEventListener('error', () => {
        const bg = card.querySelector('.ps-plus-cover-bg');
        if (bg) bg.remove();
        const span = document.createElement('span');
        span.className = 'lib-cover-fallback';
        span.textContent = fallbackText;
        img.replaceWith(span);
      });
    }
    const ownedBtn = card.querySelector('[data-ps-owned]');
    if (ownedBtn) {
      ownedBtn.addEventListener('click', () => openLibraryDetail(item.ownedGameId));
    }
    const addBtn = card.querySelector('[data-ps-add]');
    if (addBtn) {
      addBtn.addEventListener('click', () => openPsPlusQuickAdd(item, isMonthly));
    }
    const guideBtn = card.querySelector('[data-ps-guide]');
    if (guideBtn && linkedGuide) {
      guideBtn.addEventListener('click', () => openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide)));
    }
    bindGeminiPromptLinks(card);
    return card;
  }

  function buildPsPlusCompactRow(item) {
    const row = document.createElement('article');
    row.className = 'lib-compact-row';
    const isMonthly = !!item.isMonthly && (state.library.psPlus.tier === 'essential' || item.primaryTier === 'essential');
    const tierKey = isMonthly ? 'essential' : (item.primaryTier || 'extra');
    const tierMeta = PS_TIER_META[tierKey] || PS_TIER_META.extra;
    const devices = (item.devices || []).join('/') || 'PS5';
    const genres = (item.genreLabels || []).slice(0, 2).join(' · ');
    const linkedGuide = item.guideId ? getGame(item.guideId) : null;
    let guideChip = '';
    if (linkedGuide) {
      const curVer = isVersioned(linkedGuide) ? getCurrentVersionObj(linkedGuide) : null;
      const comp = computeGameCompletion(linkedGuide, curVer ? curVer.id : null);
      guideChip = `<button type="button" class="lib-compact-guide" data-ps-guide="${escapeHtml(linkedGuide.id)}">攻略 ${comp.pct}% →</button>`;
    }

    const compactGeminiPrompt = buildPsGeminiAskPrompt({
      title: item.name,
      altTitle: item.nameEn,
      devices: item.devices || [],
      tierDesc: isMonthly ? 'PS Plus 本月会免' : `PS Plus ${tierMeta.label}`,
      playtimeMinutes: item.ownedPlaytimeMinutes || 0,
      trophyProgress: item.ownedGameId ? item.ownedTrophyProgress : null,
      languages: item.languages || null,
    });

    row.innerHTML = `
      <div class="lib-compact-main">
        <div class="lib-compact-top">
          <span class="ps-tier-chip ${tierMeta.cls}">${escapeHtml(tierMeta.label)}</span>
          <span class="provider-tag">${escapeHtml(devices)}</span>
          ${item.ownedGameId ? '<span class="ps-owned-chip">已在藏馆</span>' : ''}
          ${renderPsLanguageBadgesHtml(item.languages, { compact: true })}
          <span class="lib-compact-title" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</span>
          ${guideChip}
        </div>
        <div class="lib-compact-sub">
          ${item.nameEn ? `<span>${escapeHtml(item.nameEn)}</span>` : ''}
          ${genres ? `<span>${escapeHtml(genres)}</span>` : ''}
          ${item.addedDate ? `<span>入库 ${escapeHtml(item.addedDate)}</span>` : ''}
          ${item.releaseDate ? `<span>上架 ${escapeHtml(item.releaseDate)}</span>` : ''}
        </div>
      </div>
      <div class="lib-compact-actions">
        ${item.ownedGameId
          ? `<button type="button" class="mini-btn mini-btn-primary" data-ps-owned="${escapeHtml(item.ownedGameId)}">藏馆档案 →</button>`
          : `<button type="button" class="mini-btn" data-ps-add="${escapeHtml(item.conceptId)}">+ 收录</button>`}
        ${renderGeminiAskLinkHtml(compactGeminiPrompt)}
        ${item.storeUrl
          ? `<a class="ps-store-link" href="${escapeHtml(item.storeUrl)}" target="_blank" rel="noopener noreferrer">PS Store ${PS_EXT_LINK_SVG}</a>`
          : ''}
      </div>
    `;

    const ownedBtn = row.querySelector('[data-ps-owned]');
    if (ownedBtn) ownedBtn.addEventListener('click', () => openLibraryDetail(item.ownedGameId));
    const addBtn = row.querySelector('[data-ps-add]');
    if (addBtn) addBtn.addEventListener('click', () => openPsPlusQuickAdd(item, isMonthly));
    const guideBtn = row.querySelector('[data-ps-guide]');
    if (guideBtn && linkedGuide) {
      guideBtn.addEventListener('click', () => openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide)));
    }
    bindGeminiPromptLinks(row);
    return row;
  }

  function renderPsMonthlyShelf() {
    const shelf = $('lib-ps-monthly-shelf');
    if (!shelf) return;
    const show = state.library.platformFilter === 'ps5' && state.library.psSubView === 'owned';
    shelf.classList.toggle('hidden', !show);
    if (!show) {
      shelf.innerHTML = '';
      return;
    }
    const pp = state.library.psPlus;
    const data = pp.data;
    const monthLabel = (data && data.monthLabel) || '本月';
    const counts = (data && data.counts) || {};
    const catalogCountText = counts.catalogTotal ? ` (${counts.catalogTotal} 款)` : '';

    let bodyHtml = '';
    if (pp.loading && (!data || data.locale !== pp.locale)) {
      bodyHtml = '<div class="ps-skeleton-grid"><div class="ps-skeleton-card"></div><div class="ps-skeleton-card"></div><div class="ps-skeleton-card"></div></div>';
    } else if (pp.error && (!data || data.locale !== pp.locale)) {
      bodyHtml = `
        <div class="lib-empty" style="padding:22px 16px;">
          <p>${escapeHtml(pp.error)}</p>
          <button type="button" class="secondary-btn" id="btn-ps-monthly-retry">重新加载</button>
        </div>
      `;
    } else if (data && Array.isArray(data.monthly) && data.monthly.length) {
      bodyHtml = '<div id="ps-monthly-cards" class="ps-monthly-grid"></div>';
    } else {
      bodyHtml = '<div class="lib-empty" style="padding:20px 16px;"><p>当前区服暂未拉取到本月会免名单，请稍后点击刷新。</p></div>';
    }

    shelf.innerHTML = `
      <div class="ps-monthly-head">
        <div>
          <div class="ps-monthly-title-row">
            <span class="ps-plus-emblem">${PS_PLUS_ICON_SVG}</span>
            <h3>本月 PS Plus 会免游戏</h3>
            <span class="ps-month-badge">${escapeHtml(monthLabel)}</span>
            ${data ? `<span class="provider-tag">${escapeHtml(data.localeLabel || pp.locale)}</span>` : ''}
          </div>
          <p class="ps-monthly-sub">
            PlayStation 官方实时名单 · 一档/二档/三档会员均可限期入库${data && data.fetchedAt ? ` · 更新于 ${escapeHtml(formatRelativeTime(data.fetchedAt))}` : ''}
          </p>
        </div>
        <div class="ps-monthly-actions">
          <button type="button" class="mini-btn" id="btn-ps-monthly-refresh"${pp.loading ? ' disabled' : ''} title="强制刷新官方会免与会员库">
            <span class="${pp.loading ? 'ps-spin' : ''}" style="display:inline-flex;vertical-align:middle;">${PS_REFRESH_SVG}</span>
            <span>${pp.loading ? '刷新中' : '刷新'}</span>
          </button>
          <button type="button" class="ps-catalog-cta" id="btn-ps-open-catalog">
            <span>浏览 PSN 会员库${escapeHtml(catalogCountText)} →</span>
          </button>
        </div>
      </div>
      ${data && data.stale && data.staleReason ? `<div class="ps-stale-note" style="margin-bottom:12px;">${escapeHtml(data.staleReason)}</div>` : ''}
      ${bodyHtml}
    `;

    const cardsWrap = $('ps-monthly-cards');
    if (cardsWrap && data && Array.isArray(data.monthly)) {
      data.monthly.forEach((item) => {
        cardsWrap.appendChild(buildPsPlusCardElement(item, { isMonthly: true }));
      });
    }
    if ($('btn-ps-monthly-refresh')) {
      $('btn-ps-monthly-refresh').addEventListener('click', () => loadPsPlusCatalog(true));
    }
    if ($('btn-ps-monthly-retry')) {
      $('btn-ps-monthly-retry').addEventListener('click', () => loadPsPlusCatalog(true));
    }
    if ($('btn-ps-open-catalog')) {
      $('btn-ps-open-catalog').addEventListener('click', () => {
        state.library.psSubView = 'catalog';
        state.library.psPlus.visibleLimit = state.library.psPlus.pageSize;
        renderPsPlusSections();
        renderLibraryGrid();
      });
    }
  }

  function getFilteredPsCatalogItems() {
    const pp = state.library.psPlus;
    const data = pp.data;
    if (!data) return [];
    let source = [];
    if (pp.tier === 'essential') {
      source = (data.monthly || []).slice();
    } else if (pp.tier === 'all') {
      // Combine monthly + catalog without duplicating by conceptId
      const seen = new Set();
      source = [];
      (data.monthly || []).forEach((g) => {
        seen.add(g.conceptId);
        source.push(g);
      });
      (data.catalog || []).forEach((g) => {
        if (!seen.has(g.conceptId)) source.push(g);
      });
    } else {
      source = (data.catalog || []).filter((g) => {
        const tiers = Array.isArray(g.tiers) ? g.tiers : [];
        if (pp.tier === 'ubisoft') return tiers.includes('ubisoft') || g.isUbisoft;
        return tiers.includes(pp.tier);
      });
    }

    const kw = (pp.search || '').trim().toLowerCase();
    const filtered = source.filter((g) => {
      if (pp.device !== 'all' && !(g.devices || []).includes(pp.device)) return false;
      if (pp.genre !== 'all' && !(g.genres || []).includes(pp.genre)) return false;
      if (pp.ownership === 'owned' && !g.ownedGameId) return false;
      if (pp.ownership === 'unowned' && g.ownedGameId) return false;
      if (pp.ownership === 'guided' && !g.guideId) return false;
      if (pp.language !== 'all' && !matchesPsLanguageFilter(g.languages, pp.language)) return false;
      if (kw) {
        const langKw = g.languages && g.languages.known
          ? `${g.languages.badge || ''} ${g.languages.voiceBadge || ''} ${(g.languages.screenLabels || []).join(' ')} ${(g.languages.spokenLabels || []).join(' ')}`
          : '';
        const hay = `${g.name || ''} ${g.nameEn || ''} ${(g.genreLabels || []).join(' ')} ${(g.devices || []).join(' ')} ${langKw}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });

    const tierRank = { essential: 0, extra: 1, deluxe: 2, ubisoft: 3 };
    filtered.sort((a, b) => {
      if (pp.sort === 'added') {
        const aCmp = String(b.addedDate || '').localeCompare(String(a.addedDate || ''));
        if (aCmp !== 0) return aCmp;
        const dCmp = String(b.releaseDate || '').localeCompare(String(a.releaseDate || ''));
        if (dCmp !== 0) return dCmp;
        const pCmp = ((b.devices || []).includes('PS5') ? 1 : 0) - ((a.devices || []).includes('PS5') ? 1 : 0);
        if (pCmp !== 0) return pCmp;
        return String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN');
      }
      if (pp.sort === 'title') {
        return String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN');
      }
      if (pp.sort === 'tier') {
        const ra = a.isMonthly ? 0 : (tierRank[a.primaryTier] ?? 9);
        const rb = b.isMonthly ? 0 : (tierRank[b.primaryTier] ?? 9);
        if (ra !== rb) return ra - rb;
        const aCmp = String(b.addedDate || '').localeCompare(String(a.addedDate || ''));
        if (aCmp !== 0) return aCmp;
        return String(b.releaseDate || '').localeCompare(String(a.releaseDate || ''));
      }
      // release: store release date desc, PS5 first, name asc
      const dCmp = String(b.releaseDate || '').localeCompare(String(a.releaseDate || ''));
      if (dCmp !== 0) return dCmp;
      const pCmp = ((b.devices || []).includes('PS5') ? 1 : 0) - ((a.devices || []).includes('PS5') ? 1 : 0);
      if (pCmp !== 0) return pCmp;
      return String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN');
    });
    return filtered;
  }

  function renderPsCatalogGridOnly() {
    const grid = $('ps-catalog-grid');
    const pag = $('ps-catalog-pagination');
    const countLabel = $('ps-catalog-result-count');
    if (!grid) return;

    const pp = state.library.psPlus;
    const isCompact = state.library.viewMode === 'compact';
    grid.className = 'lib-grid' + (isCompact ? ' is-compact' : '');

    const allItems = getFilteredPsCatalogItems();
    if (countLabel) {
      countLabel.textContent = `共匹配 ${allItems.length} 款会员库作品`;
    }
    if (!allItems.length) {
      grid.innerHTML = '<div class="lib-empty"><p>当前筛选条件下暂无匹配的 PSN 会员库游戏，可尝试清空搜索词或切换档位。</p></div>';
      if (pag) {
        pag.classList.add('hidden');
        pag.innerHTML = '';
      }
      return;
    }

    const limit = isCompact ? Math.max(pp.visibleLimit, 60) : pp.visibleLimit;
    const items = allItems.slice(0, limit);
    grid.innerHTML = '';
    items.forEach((item) => {
      const isMonthlyCard = pp.tier === 'essential' || (item.isMonthly && item.primaryTier === 'essential');
      grid.appendChild(isCompact ? buildPsPlusCompactRow(item) : buildPsPlusCardElement(item, { isMonthly: isMonthlyCard }));
    });

    if (pag) {
      if (allItems.length <= items.length) {
        pag.classList.add('hidden');
        pag.innerHTML = '';
      } else {
        const remaining = allItems.length - items.length;
        const nextBatch = Math.min(pp.pageSize, remaining);
        pag.classList.remove('hidden');
        pag.innerHTML = `
          <span>当前展示 <strong>${items.length}</strong> / ${allItems.length} 款（按需分页加载以节省图片流量）</span>
          <div class="lib-pagination-btns">
            <button id="btn-ps-cat-more" type="button" class="primary-btn">加载更多 (+${nextBatch})</button>
            <button id="btn-ps-cat-all" type="button" class="secondary-btn">展开全部 (${allItems.length})</button>
          </div>
        `;
        if ($('btn-ps-cat-more')) {
          $('btn-ps-cat-more').addEventListener('click', () => {
            pp.visibleLimit += pp.pageSize;
            renderPsCatalogGridOnly();
          });
        }
        if ($('btn-ps-cat-all')) {
          $('btn-ps-cat-all').addEventListener('click', () => {
            pp.visibleLimit = allItems.length;
            renderPsCatalogGridOnly();
          });
        }
      }
    }
  }

  function renderPsCatalogPanel() {
    const panel = $('lib-ps-catalog-panel');
    if (!panel) return;
    const show = state.library.platformFilter === 'ps5' && state.library.psSubView === 'catalog';
    panel.classList.toggle('hidden', !show);
    if (!show) {
      panel.innerHTML = '';
      return;
    }

    const pp = state.library.psPlus;
    const data = pp.data;

    if (pp.loading && (!data || data.locale !== pp.locale)) {
      panel.innerHTML = `
        <div class="ps-catalog-banner">
          <div class="ps-monthly-title-row">
            <span class="ps-plus-emblem">${PS_PLUS_ICON_SVG}</span>
            <h3>正在从 PlayStation 官方同步会员库目录...</h3>
          </div>
          <div class="ps-skeleton-grid"><div class="ps-skeleton-card"></div><div class="ps-skeleton-card"></div><div class="ps-skeleton-card"></div></div>
        </div>
      `;
      return;
    }
    if (pp.error && (!data || data.locale !== pp.locale)) {
      panel.innerHTML = `
        <div class="lib-empty">
          <h3>无法加载 PSN 会员库</h3>
          <p>${escapeHtml(pp.error)}</p>
          <button type="button" class="primary-btn" id="btn-ps-cat-retry">重新加载</button>
        </div>
      `;
      if ($('btn-ps-cat-retry')) {
        $('btn-ps-cat-retry').addEventListener('click', () => loadPsPlusCatalog(true));
      }
      return;
    }
    if (!data) {
      panel.innerHTML = '<div class="lib-empty"><p>正在准备 PSN 会员游戏库...</p></div>';
      return;
    }

    const counts = data.counts || {};
    const totalWithMonthly = (counts.catalogTotal || 0) + (data.monthly || []).filter(
      (m) => !(data.catalog || []).some((c) => c.conceptId === m.conceptId)
    ).length;
    const tierTabs = [
      { key: 'all', label: '全部会员库', count: totalWithMonthly },
      { key: 'essential', label: '本月会免', count: counts.monthly || 0 },
      { key: 'extra', label: '二档 · 游戏目录', count: counts.extra || 0 },
      { key: 'deluxe', label: '三档 · 经典目录', count: counts.deluxe || 0 },
      { key: 'ubisoft', label: 'Ubisoft+ 经典', count: counts.ubisoft || 0 },
    ];
    const genres = Array.isArray(data.genres) ? data.genres : [];
    const isCompact = state.library.viewMode === 'compact';

    panel.innerHTML = `
      <div class="ps-catalog-banner">
        <div class="ps-catalog-banner-top">
          <div>
            <div class="ps-monthly-title-row">
              <span class="ps-plus-emblem">${PS_PLUS_ICON_SVG}</span>
              <h3>PlayStation Plus 会员游戏库</h3>
              <span class="ps-month-badge">${escapeHtml(data.localeLabel || pp.locale)}</span>
            </div>
            <p class="ps-monthly-sub">
              同步自 PlayStation 官方目录，自动标注你已玩过的藏馆作品与站内攻略 · 上次同步 ${escapeHtml(formatRelativeTime(data.fetchedAt))}
            </p>
          </div>
          <div class="ps-monthly-actions">
            <button type="button" class="mini-btn" id="btn-ps-cat-refresh"${pp.loading ? ' disabled' : ''}>
              <span class="${pp.loading ? 'ps-spin' : ''}" style="display:inline-flex;vertical-align:middle;">${PS_REFRESH_SVG}</span>
              <span>${pp.loading ? '刷新中' : '刷新官方目录'}</span>
            </button>
            <button type="button" class="mini-btn" id="btn-ps-back-owned">← 返回我的 PS5 藏品</button>
          </div>
        </div>
        ${data.stale && data.staleReason ? `<div class="ps-stale-note">${escapeHtml(data.staleReason)}</div>` : ''}
        <div class="ps-catalog-stats">
          <div class="hero-stat">
            <span class="hero-stat-label">会员库总计</span>
            <div class="hero-stat-val">${counts.catalogTotal || 0}<span class="hero-stat-sub">款</span></div>
          </div>
          <div class="hero-stat">
            <span class="hero-stat-label">二档 · 游戏目录</span>
            <div class="hero-stat-val">${counts.extra || 0}<span class="hero-stat-sub">款</span></div>
          </div>
          <div class="hero-stat">
            <span class="hero-stat-label">三档 · 经典目录</span>
            <div class="hero-stat-val">${counts.deluxe || 0}<span class="hero-stat-sub">款</span></div>
          </div>
          <div class="hero-stat">
            <span class="hero-stat-label">已在我的藏馆</span>
            <div class="hero-stat-val">${counts.ownedInCatalog || 0}<span class="hero-stat-sub">款</span></div>
          </div>
        </div>
        <div class="ps-catalog-tier-tabs" role="tablist" aria-label="按会员档位筛选">
          ${tierTabs.map((t) => `
            <button
              type="button"
              role="tab"
              aria-selected="${pp.tier === t.key ? 'true' : 'false'}"
              class="filter-pill${pp.tier === t.key ? ' active' : ''}"
              data-ps-tier="${t.key}"
            >
              <span>${escapeHtml(t.label)}</span>
              <span class="filter-pill-count">${t.count}</span>
            </button>
          `).join('')}
        </div>
      </div>

      <div class="ps-catalog-controls">
        <div class="lib-search-wrap">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          <input id="ps-cat-search" class="lib-input lib-search" type="search" value="${escapeHtml(pp.search)}" placeholder="搜索中英文游戏名或类型（如 战神 / Persona / 角色扮演）..." aria-label="搜索 PSN 会员库" />
        </div>
        <div class="ps-chip-group" role="group" aria-label="按主机世代筛选">
          ${[
            { key: 'all', label: '全世代' },
            { key: 'PS5', label: 'PS5' },
            { key: 'PS4', label: 'PS4' },
          ].map((d) => `<button type="button" class="ps-chip-btn${pp.device === d.key ? ' active' : ''}" data-ps-device="${d.key}">${d.label}</button>`).join('')}
        </div>
        <div class="ps-chip-group" role="group" aria-label="按藏馆匹配状态筛选">
          ${[
            { key: 'all', label: '全部' },
            { key: 'unowned', label: '未入库' },
            { key: 'owned', label: '已在藏馆' },
            { key: 'guided', label: '有本站攻略' },
          ].map((o) => `<button type="button" class="ps-chip-btn${pp.ownership === o.key ? ' active' : ''}" data-ps-own="${o.key}">${o.label}</button>`).join('')}
        </div>
        <select id="ps-cat-genre" class="lib-select" aria-label="按游戏类型筛选">
          <option value="all"${pp.genre === 'all' ? ' selected' : ''}>全部类型</option>
          ${genres.map((g) => `<option value="${escapeHtml(g.key)}"${pp.genre === g.key ? ' selected' : ''}>${escapeHtml(g.label)} (${g.count})</option>`).join('')}
        </select>
        <select id="ps-cat-sort" class="lib-select" aria-label="排序方式">
          <option value="added"${pp.sort === 'added' ? ' selected' : ''}>最新入库</option>
          <option value="release"${pp.sort === 'release' ? ' selected' : ''}>商店上架日期</option>
          <option value="tier"${pp.sort === 'tier' ? ' selected' : ''}>按档位排序</option>
          <option value="title"${pp.sort === 'title' ? ' selected' : ''}>按名称排序</option>
        </select>
        <div class="lib-view-switch" role="group" aria-label="视图切换">
          <button type="button" class="lib-view-btn${!isCompact ? ' active' : ''}" data-ps-view="grid">画廊</button>
          <button type="button" class="lib-view-btn${isCompact ? ' active' : ''}" data-ps-view="compact">无图</button>
        </div>
      </div>

      <div class="ps-lang-filter-row">
        <div class="ps-lang-bar-left">
          <span class="ps-lang-bar-label">${PS_LANG_SVG}<span>${escapeHtml(getPsLocaleShort(pp.locale))}支持语言</span></span>
          <div class="ps-chip-group ps-lang-chip-group" role="group" aria-label="按官方支持语言筛选会员库">
            ${PS_LANG_FILTER_OPTIONS.map((opt) => (
              `<button type="button" class="ps-chip-btn${pp.language === opt.key ? ' active' : ''}" data-ps-lang="${opt.key}">${escapeHtml(opt.label)}</button>`
            )).join('')}
          </div>
        </div>
        <button type="button" class="mini-btn" id="btn-ps-cat-lang-refresh" title="强制重新同步当前区服官方支持语言">
          ${PS_REFRESH_SVG}
          <span>刷新语言</span>
        </button>
      </div>
      <div id="ps-catalog-lang-progress" class="ps-lang-progress hidden"></div>

      <div id="ps-catalog-result-count" class="ps-monthly-sub" style="padding:0 4px;"></div>
      <div id="ps-catalog-grid" class="lib-grid"></div>
      <div id="ps-catalog-pagination" class="lib-pagination hidden"></div>
    `;

    if ($('btn-ps-cat-refresh')) {
      $('btn-ps-cat-refresh').addEventListener('click', () => loadPsPlusCatalog(true));
    }
    if ($('btn-ps-back-owned')) {
      $('btn-ps-back-owned').addEventListener('click', () => {
        state.library.psSubView = 'owned';
        renderPsPlusSections();
        renderLibraryGrid();
      });
    }
    panel.querySelectorAll('[data-ps-tier]').forEach((btn) => {
      btn.addEventListener('click', () => {
        pp.tier = btn.getAttribute('data-ps-tier') || 'all';
        pp.visibleLimit = pp.pageSize;
        panel.querySelectorAll('[data-ps-tier]').forEach((b) => {
          const active = b.getAttribute('data-ps-tier') === pp.tier;
          b.classList.toggle('active', active);
          b.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        renderPsCatalogGridOnly();
      });
    });
    panel.querySelectorAll('[data-ps-device]').forEach((btn) => {
      btn.addEventListener('click', () => {
        pp.device = btn.getAttribute('data-ps-device') || 'all';
        pp.visibleLimit = pp.pageSize;
        panel.querySelectorAll('[data-ps-device]').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-ps-device') === pp.device);
        });
        renderPsCatalogGridOnly();
      });
    });
    panel.querySelectorAll('[data-ps-own]').forEach((btn) => {
      btn.addEventListener('click', () => {
        pp.ownership = btn.getAttribute('data-ps-own') || 'all';
        pp.visibleLimit = pp.pageSize;
        panel.querySelectorAll('[data-ps-own]').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-ps-own') === pp.ownership);
        });
        renderPsCatalogGridOnly();
      });
    });
    panel.querySelectorAll('[data-ps-lang]').forEach((btn) => {
      btn.addEventListener('click', () => {
        pp.language = btn.getAttribute('data-ps-lang') || 'all';
        pp.visibleLimit = pp.pageSize;
        panel.querySelectorAll('[data-ps-lang]').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-ps-lang') === pp.language);
        });
        renderPsCatalogGridOnly();
      });
    });
    if ($('btn-ps-cat-lang-refresh')) {
      $('btn-ps-cat-lang-refresh').addEventListener('click', () => {
        startPsPlusLanguageSync(pp.locale, true, { manual: true });
      });
    }
    if ($('ps-cat-search')) {
      $('ps-cat-search').addEventListener('input', (e) => {
        pp.search = e.target.value;
        pp.visibleLimit = pp.pageSize;
        renderPsCatalogGridOnly();
      });
    }
    if ($('ps-cat-genre')) {
      $('ps-cat-genre').addEventListener('change', (e) => {
        pp.genre = e.target.value || 'all';
        pp.visibleLimit = pp.pageSize;
        renderPsCatalogGridOnly();
      });
    }
    if ($('ps-cat-sort')) {
      $('ps-cat-sort').addEventListener('change', (e) => {
        pp.sort = e.target.value || 'added';
        pp.visibleLimit = pp.pageSize;
        renderPsCatalogGridOnly();
      });
    }
    panel.querySelectorAll('[data-ps-view]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const mode = btn.getAttribute('data-ps-view') === 'compact' ? 'compact' : 'grid';
        if (state.library.viewMode === mode) return;
        state.library.viewMode = mode;
        pp.visibleLimit = pp.pageSize;
        localStorage.setItem('guide_lib_view', mode);
        renderLibraryPlatformTabs();
        panel.querySelectorAll('[data-ps-view]').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-ps-view') === mode);
        });
        renderPsCatalogGridOnly();
      });
    });

    updatePsCatalogLangProgressUi();
    renderPsCatalogGridOnly();
  }

  function renderPsPlusSections() {
    const isPs5 = state.library.platformFilter === 'ps5';
    const isCatalogMode = isPs5 && state.library.psSubView === 'catalog';
    const controlsBar = $('lib-controls-bar');
    const ownedGrid = $('lib-games-grid');
    const ownedPag = $('lib-pagination');
    const aiFilterBanner = $('lib-ai-filter-banner');
    if (controlsBar) controlsBar.classList.toggle('hidden', isCatalogMode);
    if (ownedGrid) ownedGrid.classList.toggle('hidden', isCatalogMode);
    if (ownedPag && isCatalogMode) ownedPag.classList.add('hidden');
    if (aiFilterBanner) {
      if (isCatalogMode) {
        aiFilterBanner.classList.add('hidden');
      } else if (aiFilterBanner.innerHTML.trim()) {
        aiFilterBanner.classList.remove('hidden');
      }
    }

    if (isPs5) {
      syncPsPlusOwnedMarkers();
      const pp = state.library.psPlus;
      const curLoc = pp.locale || 'zh-hans-hk';
      if ((!pp.data || pp.data.locale !== curLoc) && !pp.loading && !pp.error) {
        loadPsPlusCatalog(false);
      } else if (pp.data && pp.data.locale === curLoc && !state.isOffline) {
        const psInfo = pp.langSync || pp.data.languageSync;
        if (psInfo && psInfo.running && !pp.langPollTimer) {
          schedulePsPlusLangPoll(curLoc, 200);
        }
      }
      const linfo = state.library.psLangSync;
      if (!state.isOffline && linfo && linfo.total > 0) {
        if (linfo.locale !== curLoc) {
          loadPsLibraryLanguages(curLoc, true);
        } else if (linfo.running && !state.library.psLangPollTimer) {
          schedulePsLibraryLangPoll(curLoc, 200);
        } else if (linfo.cached < linfo.total) {
          startPsLibraryLanguageSync(curLoc, { force: false });
        }
      }
    }
    renderPsSubtabs();
    renderPsLibraryLangBar();
    renderPsMonthlyShelf();
    renderPsCatalogPanel();
  }

  function renderLibraryView() {
    renderLibraryStats();
    renderLibraryHeroSpotlight();
    renderProvidersStrip();
    renderLibraryPlatformTabs();
    renderPsPlusSections();
    renderLibraryGrid();
  }

  // =========================================================================
  // Library Game Detail Page (PS5/PS4 Trophies & Steam Achievements)
  // =========================================================================

  const AWARD_GRADE_LABELS = {
    platinum: '白金',
    gold: '金杯',
    silver: '银杯',
    bronze: '铜杯',
    achievement: '成就',
  };
  const AWARD_COLOR_CLS = {
    platinum: 't-plat',
    gold: 't-gold',
    silver: 't-silver',
    bronze: 't-bronze',
    achievement: 't-steam',
  };

  function renderAwardArtHtml(item, isSpoiler, sizeClass = '') {
    const iconUrl = item.iconProxyUrl || '';
    const fallbackSvg = `<span class="${AWARD_COLOR_CLS[item.type] || 't-steam'}">${trophyIconSvg(item.type, sizeClass === 'mini' ? 16 : 24)}</span>`;
    if (sizeClass === 'mini') {
      const cls = `hl-mini-icon${isSpoiler ? ' is-spoiler' : (!item.earned ? ' is-locked' : '')}`;
      return `
        <div class="${cls}">
          ${iconUrl ? `<img src="${escapeHtml(iconUrl)}" alt="" loading="lazy" decoding="async" data-fallback-type="${escapeHtml(item.type)}" />` : fallbackSvg}
        </div>
      `;
    }
    const cornerSvg = `<span class="award-art-corner ${AWARD_COLOR_CLS[item.type] || 't-steam'}">${trophyIconSvg(item.type, 11)}</span>`;
    return `
      <div class="award-art-frame bezel-${escapeHtml(item.type)}${isSpoiler ? ' is-spoiler' : ''}">
        ${iconUrl ? `<img src="${escapeHtml(iconUrl)}" alt="${escapeHtml(isSpoiler ? '' : item.name)}" loading="lazy" decoding="async" data-fallback-type="${escapeHtml(item.type)}" />` : fallbackSvg}
        ${isSpoiler ? `<div class="award-art-lock">${LOCK_ICON_SVG}</div>` : cornerSvg}
      </div>
    `;
  }

  function bindAwardIconFallbacks(container) {
    if (!container) return;
    container.querySelectorAll('img[data-fallback-type]').forEach((img) => {
      img.addEventListener('error', () => {
        const t = img.getAttribute('data-fallback-type') || 'achievement';
        const isMini = !!img.closest('.hl-mini-icon');
        const span = document.createElement('span');
        span.className = AWARD_COLOR_CLS[t] || 't-steam';
        span.innerHTML = trophyIconSvg(t, isMini ? 16 : 24);
        img.replaceWith(span);
      });
    });
  }

  function renderLibraryDetailHero() {
    const hero = $('lib-detail-hero');
    const g = state.library.detailGame;
    if (!hero || !g) return;

    const platMeta = LIB_PLATFORMS[g.platform] || { badge: g.platform.toUpperCase() };
    const subLabel = g.subPlatform || platMeta.badge;
    const ownLabel = LIB_OWNERSHIP_LABELS[g.ownership] || '';
    const isManual = g.source === 'manual';
    const fallbackText = (g.title || '').trim().slice(0, 14);
    const coverSrc = g.coverProxyUrl || g.coverUrl || '';
    const linkedGuide = g.guideId ? getGame(g.guideId) : null;
    const dossier = state.library.detailDossier;
    const stInfo = (dossier && dossier.store) || null;
    const firstShot = stInfo && Array.isArray(stInfo.screenshots) && stInfo.screenshots[0]
      ? (stInfo.screenshots[0].fullProxyUrl || stInfo.screenshots[0].thumbProxyUrl || '')
      : '';
    const detailSceneUrl = firstShot || coverSrc;
    const detailWashUrl = coverSrc || firstShot;
    const detailTheme = (linkedGuide && linkedGuide.meta && linkedGuide.meta.theme)
      ? linkedGuide.meta.theme
      : platformAmbientTheme(g.platform);

    setHomeAmbient(detailTheme, detailWashUrl, {
      mode: 'detail',
      key: `lib:${g.id}`,
      sceneUrl: detailSceneUrl,
      extractPalette: !(linkedGuide && linkedGuide.meta && linkedGuide.meta.theme) && !!detailWashUrl,
    });

    const coverHtml = coverSrc
      ? `<img src="${escapeHtml(coverSrc)}" alt="${escapeHtml(g.title)}" decoding="async" fetchpriority="high" />`
      : `<span class="lib-cover-fallback">${escapeHtml(fallbackText)}</span>`;

    const awards = state.library.detailAwards;
    const sum = (awards && awards.summary) || {};
    const hasTotals = sum.total > 0;
    const pct = hasTotals
      ? Math.max(0, Math.min(100, Number(sum.progress) || 0))
      : (g.trophyProgress !== null && g.trophyProgress !== undefined ? Math.max(0, Math.min(100, Number(g.trophyProgress) || 0)) : 0);
    const hasPct = hasTotals || (g.trophyProgress !== null && g.trophyProgress !== undefined);
    const subCount = hasTotals
      ? `${sum.earned} / ${sum.total}`
      : (g.achievementsTotal ? `${g.achievementsEarned || 0} / ${g.achievementsTotal}` : (g.platform === 'ns' ? '无奖杯系统' : '点击同步'));

    let ringTrophiesHtml = '';
    const tObj = (sum && sum.trophies) || g.trophies;
    if (g.platform === 'ps5' && tObj && typeof tObj === 'object') {
      ringTrophiesHtml = `
        <div class="detail-ring-trophies">
          <span class="t-plat">${trophyIconSvg('platinum', 12)} ${tObj.platinum || 0}</span>
          <span class="t-gold">${trophyIconSvg('gold', 12)} ${tObj.gold || 0}</span>
          <span class="t-silver">${trophyIconSvg('silver', 12)} ${tObj.silver || 0}</span>
          <span class="t-bronze">${trophyIconSvg('bronze', 12)} ${tObj.bronze || 0}</span>
        </div>
      `;
    } else if (hasTotals && awards && awards.kind === 'steam') {
      const rareEarned = (awards.items || []).filter((x) => x.earned && x.rarityPct !== null && x.rarityPct !== undefined && x.rarityPct < 10).length;
      if (rareEarned > 0) {
        ringTrophiesHtml = `<div class="detail-ring-trophies"><span class="t-gold">✦ ${rareEarned} 项稀有成就</span></div>`;
      }
    }

    let guideHtml = '';
    if (linkedGuide) {
      const curVer = isVersioned(linkedGuide) ? getCurrentVersionObj(linkedGuide) : null;
      const comp = computeGameCompletion(linkedGuide, curVer ? curVer.id : null);
      guideHtml = `
        <button id="btn-detail-open-guide" type="button" class="detail-guide-cta">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>
          <span>翻开本站攻略：${escapeHtml(linkedGuide.meta.title)}</span>
          <span>${comp.pct}% →</span>
        </button>
      `;
    }

    const refreshBtn = $('btn-lib-detail-refresh');
    if (refreshBtn) {
      const canRefresh = (g.platform === 'steam' || g.platform === 'ps5') && g.source !== 'manual' && !!g.externalId;
      refreshBtn.classList.toggle('hidden', !canRefresh);
      refreshBtn.disabled = state.library.detailLoading;
      refreshBtn.textContent = state.library.detailLoading
        ? '拉取中...'
        : (g.platform === 'ps5' ? '刷新奖杯详情' : '刷新成就详情');
    }

    const bgStyle = coverSrc ? `style="background-image:url('${escapeHtml(coverSrc.replace(/'/g, '%27'))}')"` : '';
    const statusKeys = ['playing', 'backlog', 'completed', 'platinum', 'dropped'];

    const devLine = stInfo && stInfo.developers && stInfo.developers.length
      ? stInfo.developers.join(' / ')
      : '';
    const relDate = (stInfo && stInfo.releaseDate) || '';
    const metaScore = (stInfo && stInfo.metacriticScore) || null;

    hero.innerHTML = `
      <div class="detail-hero-bg" ${bgStyle}></div>
      <div class="detail-hero-scrim"></div>
      <div class="detail-hero-frame" aria-hidden="true"></div>
      <div class="detail-hero-inner">
        <div class="detail-poster-card" data-plat="${escapeHtml(g.platform)}">
          ${coverHtml}
        </div>
        <div class="detail-hero-center">
          <div class="detail-hero-chips">
            <span class="cover-chip">${escapeHtml(subLabel)}</span>
            <span class="cover-chip cover-chip-muted">${escapeHtml(LIB_SOURCE_LABELS[g.source] || g.source)}</span>
            ${ownLabel ? `<span class="cover-chip cover-chip-muted">${escapeHtml(ownLabel)}</span>` : ''}
            ${isManual ? '<span class="cover-chip lib-chip-manual">手动补录</span>' : ''}
            ${g.platform === 'ps5' ? renderPsLanguageBadgesHtml(g.languages) : ''}
            ${metaScore ? `<span class="cover-chip">MC ${metaScore}</span>` : ''}
            ${g.hidden ? '<span class="cover-chip cover-chip-muted">已隐藏</span>' : ''}
          </div>
          <h1>${escapeHtml(g.title)}</h1>
          ${g.altTitle && g.altTitle !== g.title ? `<p class="detail-hero-alttitle">${escapeHtml(g.altTitle)}</p>` : ''}
          <div class="detail-meta-strip">
            <span class="detail-meta-item">累计游玩 <strong>${escapeHtml(formatPlaytime(g.playtimeMinutes))}</strong></span>
            <span class="detail-meta-item">最近游玩 <strong>${escapeHtml(g.lastPlayedAt ? formatDateShort(g.lastPlayedAt) : '无记录')}</strong></span>
            ${devLine ? `<span class="detail-meta-item">开发商 <strong>${escapeHtml(devLine)}</strong></span>` : ''}
            ${relDate ? `<span class="detail-meta-item">发售 <strong>${escapeHtml(relDate)}</strong></span>` : ''}
          </div>
          <div class="detail-status-pills" role="group" aria-label="切换游玩状态">
            ${statusKeys.map((k) => (
              `<button type="button" class="detail-status-pill${g.status === k ? ' active' : ''}" data-st="${k}">${escapeHtml(LIB_STATUS_LABELS[k])}</button>`
            )).join('')}
          </div>
          ${guideHtml}
        </div>
        <div class="detail-hero-ring-col">
          <div class="detail-ring${hasPct && pct === 100 ? ' done' : ''}" style="--ring-pct:${hasPct ? pct : 0}">
            <div class="detail-ring-inner">
              <span class="detail-ring-pct">${hasPct ? `${pct}%` : '—'}</span>
              <span class="detail-ring-sub">${escapeHtml(subCount)}</span>
            </div>
          </div>
          ${ringTrophiesHtml}
        </div>
      </div>
    `;

    const img = hero.querySelector('.detail-poster-card img');
    if (img) {
      img.addEventListener('error', () => {
        const span = document.createElement('span');
        span.className = 'lib-cover-fallback';
        span.textContent = fallbackText;
        img.replaceWith(span);
      });
    }
    hero.querySelectorAll('.detail-status-pill').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const nextSt = btn.getAttribute('data-st');
        if (!nextSt || nextSt === g.status) return;
        const prevSt = g.status;
        g.status = nextSt;
        recomputeLocalLibraryStats();
        renderLibraryDetailHero();
        try {
          const res = await apiFetch(`/api/library/games/${encodeURIComponent(g.id)}`, {
            method: 'PATCH',
            body: JSON.stringify({ status: nextSt, psLocale: state.library.psPlus.locale }),
          });
          if (!res.ok) throw new Error('status_failed');
          const data = await res.json();
          if (data.game) Object.assign(g, data.game);
        } catch (_) {
          g.status = prevSt;
          recomputeLocalLibraryStats();
          renderLibraryDetailHero();
        }
      });
    });
    if ($('btn-detail-open-guide') && linkedGuide) {
      $('btn-detail-open-guide').addEventListener('click', () => {
        openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide));
      });
    }
  }

  const EXT_ICON_SVG = '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>';
  const SPARKLE_ICON_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2l2.2 6.5L20.7 10.7l-6.5 2.2L12 19.4l-2.2-6.5-6.5-2.2 6.5-2.2L12 2z"/></svg>';
  const SEARCH_MINI_SVG = '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>';

  function renderLibraryDetailDossier() {
    const wrap = $('lib-detail-dossier');
    const g = state.library.detailGame;
    const d = state.library.detailDossier;
    if (!wrap || !g) return;

    wrap.classList.remove('hidden');
    if (state.library.detailDossierLoading && !d) {
      wrap.innerHTML = `
        <div class="dossier-card"><div class="awards-empty">正在拉取作品档案与官方实机截图...</div></div>
        <div class="dossier-card dossier-card-ppx"><div class="awards-empty">正在检索 PowerPyx 白金攻略与路线图...</div></div>
      `;
      return;
    }

    const store = (d && d.store) || null;
    const ppx = (d && d.powerpyx) || null;
    const searchTitle = g.altTitle || g.title || '';
    const encTitle = encodeURIComponent(searchTitle);
    const encCnTitle = encodeURIComponent(g.title || searchTitle);

    // --- Left Card: Game Dossier + Official Filmstrip + Inline Adventure Journal + Quick Links ---
    const tags = [...((store && store.genres) || []), ...((store && store.categories) || [])].slice(0, 7);
    const shots = (store && Array.isArray(store.screenshots)) ? store.screenshots.slice(0, 4) : [];
    const metaParts = [];
    if (store && store.developers && store.developers.length) metaParts.push(`开发：${store.developers.join(' / ')}`);
    if (store && store.publishers && store.publishers.length) metaParts.push(`发行：${store.publishers.join(' / ')}`);
    if (store && store.releaseDate) metaParts.push(`发售：${store.releaseDate}`);
    if (store && store.recommendations) metaParts.push(`Steam 评测 ${Number(store.recommendations).toLocaleString()}+`);

    const mcHtml = (store && store.metacriticScore)
      ? `<a class="metacritic-badge${store.metacriticScore < 75 ? ' is-mid' : ''}" href="${escapeHtml(store.metacriticUrl || `https://www.metacritic.com/search/${encTitle}/`)}" target="_blank" rel="noopener noreferrer">Metacritic ${store.metacriticScore}</a>`
      : '';

    const extLinks = [
      { label: 'PowerPyx', url: (ppx && ppx.url) || `https://www.powerpyx.com/?s=${encTitle}` },
      ...(g.platform === 'ps5' ? [{ label: 'PSNProfiles', url: `https://psnprofiles.com/search/games?q=${encTitle}` }] : []),
      ...(g.platform === 'steam' && g.externalId ? [{ label: 'SteamDB', url: `https://steamdb.info/app/${encodeURIComponent(g.externalId)}/` }] : []),
      { label: 'HowLongToBeat', url: `https://howlongtobeat.com/?q=${encTitle}` },
      { label: 'B站全收集攻略', url: `https://search.bilibili.com/all?keyword=${encodeURIComponent(`${g.title} 白金 全收集攻略`)}` },
    ];

    let psLangSectionHtml = '';
    if (g.platform === 'ps5') {
      const curLoc = state.library.psPlus.locale || 'zh-hans-hk';
      const locShort = getPsLocaleShort(curLoc);
      const langs = g.languages;
      const isLangBusy = !!state.library.detailLangLoading;
      let langRowsHtml = '';
      if (isLangBusy && (!langs || !langs.known)) {
        langRowsHtml = '<p class="dossier-lang-empty">正在从 PlayStation Store 查询官方支持语言...</p>';
      } else if (langs && langs.known) {
        const scrLabels = Array.isArray(langs.screenLabels) ? langs.screenLabels : [];
        const spkLabels = Array.isArray(langs.spokenLabels) ? langs.spokenLabels : [];
        const renderTagList = (labels, isVoice = false) => {
          if (!labels.length) return '<span class="dossier-lang-none">商店未标注</span>';
          return labels.map((lbl) => {
            const isZh = lbl.includes('中文');
            const cls = isZh ? (isVoice ? 'dossier-lang-pill is-voice' : 'dossier-lang-pill is-zh') : 'dossier-lang-pill';
            return `<span class="${cls}">${escapeHtml(lbl)}</span>`;
          }).join('');
        };
        langRowsHtml = `
          <div class="dossier-lang-row">
            <span class="dossier-lang-key">屏幕语言</span>
            <div class="dossier-lang-vals">${renderTagList(scrLabels, false)}</div>
          </div>
          <div class="dossier-lang-row">
            <span class="dossier-lang-key">游戏语音</span>
            <div class="dossier-lang-vals">${renderTagList(spkLabels, true)}</div>
          </div>
        `;
      } else {
        langRowsHtml = `<p class="dossier-lang-empty">未在${escapeHtml(locShort)}商店匹配到语言标注（可能已下架或为其他区服专属版本），可切换区服或点击刷新重试。</p>`;
      }
      psLangSectionHtml = `
        <div class="dossier-lang-box">
          <div class="dossier-lang-head">
            <div class="dossier-lang-title">
              ${PS_LANG_SVG}
              <span>PlayStation 官方支持语言</span>
              ${langs && (langs.badge || langs.voiceBadge) ? renderPsLanguageBadgesHtml(langs, { compact: true }) : ''}
            </div>
            <div class="dossier-lang-actions">
              <div class="ps-locale-pills is-mini" role="group" aria-label="切换查询区服">
                ${PS_LOCALES_FALLBACK.map((loc) => (
                  `<button type="button" class="ps-locale-pill${curLoc === loc.code ? ' active' : ''}" data-detail-ps-locale="${escapeHtml(loc.code)}" title="${escapeHtml(loc.label)}"${isLangBusy ? ' disabled' : ''}>${escapeHtml(loc.short)}</button>`
                )).join('')}
              </div>
              <button id="btn-detail-refresh-lang" type="button" class="mini-btn"${isLangBusy ? ' disabled' : ''}>
                <span class="${isLangBusy ? 'ps-spin' : ''}" style="display:inline-flex;vertical-align:middle;">${PS_REFRESH_SVG}</span>
                <span>${isLangBusy ? '查询中' : '刷新'}</span>
              </button>
            </div>
          </div>
          ${langRowsHtml}
        </div>
      `;
    }

    const leftHtml = `
      <div class="dossier-card">
        <div class="dossier-card-head">
          <div class="dossier-card-title">
            <span class="dossier-emblem">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>
            </span>
            <h2>作品档案与手记</h2>
          </div>
          <div class="dossier-head-actions">
            ${mcHtml}
            ${store && store.translatedZh && !/[\u4e00-\u9fff]/.test(g.title || '') ? '<span class="ai-badge-done">中文档案</span>' : ''}
          </div>
        </div>
        ${store && store.shortDescription ? `<p class="dossier-desc">${escapeHtml(store.shortDescription)}</p>` : ''}
        ${metaParts.length ? `<div class="dossier-meta-bar">${metaParts.map((m) => `<span>${escapeHtml(m)}</span>`).join('')}</div>` : ''}
        ${tags.length ? `<div class="dossier-tags">${tags.map((t) => `<span class="provider-tag">${escapeHtml(t)}</span>`).join('')}</div>` : ''}
        ${psLangSectionHtml}
        ${shots.length ? `
          <div class="dossier-screenshots">
            ${shots.map((sc, i) => `
              <button type="button" class="shot-tile" data-shot-full="${escapeHtml(sc.fullProxyUrl || sc.thumbProxyUrl || '')}" data-shot-cap="${escapeHtml(`${g.title} · 实机画廊 ${i + 1}`)}" aria-label="放大查看实机截图 ${i + 1}">
                <img src="${escapeHtml(sc.thumbProxyUrl || '')}" alt="${escapeHtml(g.title)} 实机截图 ${i + 1}" loading="lazy" decoding="async" />
              </button>
            `).join('')}
          </div>
        ` : ''}
        <div class="dossier-journal">
          <div class="dossier-journal-head">
            <span>个人冒险手记（支持直接编辑保存）</span>
            <div class="dossier-head-actions">
              <span id="dossier-journal-status" class="dossier-journal-status"></span>
              <button id="btn-save-inline-notes" type="button" class="mini-btn">保存手记</button>
            </div>
          </div>
          <textarea id="dossier-inline-notes" maxlength="1000" placeholder="随手记下当前进度、卡关提示、周目计划或实体盘备注...">${escapeHtml(g.notes || '')}</textarea>
        </div>
        <div class="dossier-ext-links">
          ${extLinks.map((lk) => `<a class="ext-link-pill" href="${escapeHtml(lk.url)}" target="_blank" rel="noopener noreferrer"><span>${escapeHtml(lk.label)}</span>${EXT_ICON_SVG}</a>`).join('')}
        </div>
      </div>
    `;

    // --- Right Card: PowerPyx Platinum War Room ---
    let ppxBodyHtml = '';
    let ppxHeadActions = '';
    if (ppx && ppx.found) {
      const ov = ppx.overview || {};
      const missCnt = ppx.missableCount;
      const missCls = missCnt === 0 ? ' is-safe' : (typeof missCnt === 'number' && missCnt > 0 ? ' is-warn' : '');
      const missShort = missCnt === 0
        ? '0 个（放心推主线）'
        : (typeof missCnt === 'number' ? `${missCnt} 个（注意防漏）` : (ov.missableTrophies ? ov.missableTrophies.slice(0, 24) : '详见原文'));

      const onlineTxt = ov.onlineTrophies || '未标注';
      const glitchTxt = ov.glitchedTrophies ? `Bug: ${ov.glitchedTrophies}` : '';
      const onlineVal = glitchTxt ? `${onlineTxt} · ${glitchTxt}` : onlineTxt;

      const translatePill = ppx.translatedZh
        ? '<span class="ai-badge-done">✦ AI 已译</span>'
        : (d && d.needsTranslation
            ? `<button id="btn-translate-dossier" type="button" class="ai-pill-btn"${state.library.detailTranslatingDossier ? ' disabled' : ''}>${SPARKLE_ICON_SVG}<span>${state.library.detailTranslatingDossier ? 'AI 翻译中...' : 'AI 译为中文'}</span></button>`
            : '');

      ppxHeadActions = `
        ${translatePill}
        <a class="ext-link-pill" href="${escapeHtml(ppx.url)}" target="_blank" rel="noopener noreferrer"><span>PowerPyx 原文</span>${EXT_ICON_SVG}</a>
      `;

      const intelCells = [
        { label: '白金难度', val: ov.difficulty || '未标注', cls: '' },
        { label: '预计耗时', val: ov.timeToPlatinum || '未标注', cls: '' },
        { label: '可遗漏奖杯', val: missShort, cls: missCls },
        { label: '最少周目', val: ov.minPlaythroughs || '未标注', cls: '' },
        { label: '难度影响奖杯', val: ov.difficultyAffects || '未标注', cls: '' },
        { label: '联机 / Bug 杯', val: onlineVal, cls: '' },
      ];

      const showMissableDetail = ov.missableTrophies && (missCnt === null || missCnt > 0);
      const steps = Array.isArray(ppx.steps) ? ppx.steps : [];
      const relGuides = Array.isArray(ppx.relatedGuides) ? ppx.relatedGuides : [];

      ppxBodyHtml = `
        ${d && d.translateError ? `<div class="ppx-missable-box"><strong>AI 翻译提示：</strong>${escapeHtml(d.translateError)}</div>` : ''}
        <div class="ppx-intel-grid">
          ${intelCells.map((c) => `
            <div class="ppx-intel-cell${c.cls}">
              <span class="ppx-intel-label">${escapeHtml(c.label)}</span>
              <span class="ppx-intel-val">${escapeHtml(c.val)}</span>
            </div>
          `).join('')}
        </div>
        ${showMissableDetail ? `<div class="ppx-missable-box"><strong>可遗漏奖杯警示：</strong>${escapeHtml(ov.missableTrophies)}</div>` : ''}
        ${ov.freeRoam ? `<div class="dossier-meta-bar"><span><strong>通关后自由探索：</strong>${escapeHtml(ov.freeRoam)}</span></div>` : ''}
        <div class="ppx-roadmap-list">
          ${ppx.introduction ? `
            <details class="ppx-step"${!steps.length ? ' open' : ''}>
              <summary>白金攻略导语与防踩坑总览</summary>
              <div class="ppx-step-body">${escapeHtml(ppx.introduction)}</div>
            </details>
          ` : ''}
          ${steps.map((st, idx) => `
            <details class="ppx-step"${idx === 0 ? ' open' : ''}>
              <summary>${escapeHtml(st.title)}</summary>
              <div class="ppx-step-body">${escapeHtml(st.body)}</div>
            </details>
          `).join('')}
        </div>
        ${relGuides.length ? `
          <div class="ppx-related-strip">
            ${relGuides.map((rg) => `<a class="ext-link-pill" href="${escapeHtml(rg.url)}" target="_blank" rel="noopener noreferrer"><span>${escapeHtml(rg.title)}</span>${EXT_ICON_SVG}</a>`).join('')}
          </div>
        ` : ''}
      `;
    } else {
      ppxHeadActions = `<button id="btn-bind-ppx-url" type="button" class="mini-btn">手动绑定链接</button>`;
      ppxBodyHtml = `
        <div class="ppx-empty-box">
          <span>暂未在 PowerPyx 自动匹配到《${escapeHtml(g.title)}》的白金路线图（部分独立游戏、PC 独占或英文原名差异可能未命中）。</span>
          <div class="modal-actions">
            <a class="ext-link-pill" href="https://www.powerpyx.com/?s=${encTitle}" target="_blank" rel="noopener noreferrer"><span>去 PowerPyx 站内搜索</span>${EXT_ICON_SVG}</a>
            <button id="btn-bind-ppx-empty" type="button" class="mini-btn">粘贴 PowerPyx 链接绑定</button>
          </div>
        </div>
      `;
    }

    const rightHtml = `
      <div class="dossier-card dossier-card-ppx">
        <div class="dossier-card-head">
          <div class="dossier-card-title">
            <span class="dossier-emblem is-gold">${trophyIconSvg('platinum', 16)}</span>
            <h2>PowerPyx 白金攻略</h2>
          </div>
          <div class="dossier-head-actions">${ppxHeadActions}</div>
        </div>
        ${ppxBodyHtml}
      </div>
    `;

    wrap.innerHTML = leftHtml + rightHtml;

    // Bind screenshot lightbox
    wrap.querySelectorAll('.shot-tile').forEach((tile) => {
      tile.addEventListener('click', () => {
        const fullUrl = tile.getAttribute('data-shot-full');
        if (!fullUrl) return;
        $('lightbox-img').src = fullUrl;
        $('lightbox-caption').textContent = tile.getAttribute('data-shot-cap') || g.title;
        $('lightbox').classList.remove('hidden');
      });
    });

    // Bind inline notes save
    const saveNotesBtn = $('btn-save-inline-notes');
    const notesArea = $('dossier-inline-notes');
    if (saveNotesBtn && notesArea) {
      const doSaveNotes = async () => {
        const val = notesArea.value.trim();
        const stEl = $('dossier-journal-status');
        if (stEl) stEl.textContent = '保存中...';
        saveNotesBtn.disabled = true;
        try {
          const res = await apiFetch(`/api/library/games/${encodeURIComponent(g.id)}`, {
            method: 'PATCH',
            body: JSON.stringify({ notes: val, psLocale: state.library.psPlus.locale }),
          });
          if (!res.ok) throw new Error('save_failed');
          const data = await res.json();
          if (data.game) {
            Object.assign(g, data.game);
            const idx = state.library.games.findIndex((x) => x.id === g.id);
            if (idx >= 0) state.library.games[idx] = data.game;
          }
          if (stEl) stEl.textContent = '已云端保存';
          setTimeout(() => { if ($('dossier-journal-status')) $('dossier-journal-status').textContent = ''; }, 1800);
        } catch (_) {
          if (stEl) stEl.textContent = '保存失败';
        } finally {
          saveNotesBtn.disabled = false;
        }
      };
      saveNotesBtn.addEventListener('click', doSaveNotes);
    }

    // Bind AI translate dossier button
    const trBtn = $('btn-translate-dossier');
    if (trBtn) {
      trBtn.addEventListener('click', () => {
        if (d && !d.aiConfigured) {
          openLibrarySyncModal('ai');
          return;
        }
        loadLibraryDetailDossier(g.id, false, true);
      });
    }

    // Bind manual PowerPyx URL button
    ['btn-bind-ppx-url', 'btn-bind-ppx-empty'].forEach((bid) => {
      if ($(bid)) {
        $(bid).addEventListener('click', () => openLibraryGameModal({ game: g }));
      }
    });

    // Bind PlayStation Store language refresh & region switcher on detail view
    const refLangBtn = $('btn-detail-refresh-lang');
    if (refLangBtn) {
      refLangBtn.addEventListener('click', () => {
        refreshSinglePsGameLanguage(g.id, state.library.psPlus.locale || 'zh-hans-hk', true);
      });
    }
    wrap.querySelectorAll('[data-detail-ps-locale]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextLoc = btn.getAttribute('data-detail-ps-locale');
        if (!nextLoc || nextLoc === state.library.psPlus.locale) return;
        state.library.psPlus.locale = nextLoc;
        localStorage.setItem('guide_ps_plus_locale', nextLoc);
        refreshSinglePsGameLanguage(g.id, nextLoc, false);
      });
    });
  }

  async function loadLibraryDetailDossier(itemId, forceRefresh = false, forceTranslate = false) {
    if (forceTranslate) {
      state.library.detailTranslatingDossier = true;
      renderLibraryDetailDossier();
    } else {
      state.library.detailDossierLoading = true;
      renderLibraryDetailDossier();
    }
    try {
      const qs = new URLSearchParams();
      if (forceRefresh) qs.set('refresh', '1');
      if (forceTranslate) qs.set('translate', '1');
      const qstr = qs.toString() ? `?${qs.toString()}` : '';
      const res = await apiFetch(`/api/library/games/${encodeURIComponent(itemId)}/dossier${qstr}`);
      if (!res.ok) return;
      const data = await res.json();
      if (state.library.detailGameId !== itemId) return;
      state.library.detailDossier = data.dossier;
    } catch (_) {
      // Keep UI resilient
    } finally {
      state.library.detailDossierLoading = false;
      state.library.detailTranslatingDossier = false;
      if (state.library.detailGameId === itemId && state.library.detailGame) {
        renderLibraryDetailHero();
        renderLibraryDetailDossier();
      }
    }
  }

  function renderLibraryDetailHighlights() {
    const wrap = $('lib-detail-highlights');
    const g = state.library.detailGame;
    const awards = state.library.detailAwards;
    if (!wrap || !g) return;

    const allItems = (awards && awards.supported && Array.isArray(awards.items)) ? awards.items : [];
    if (!allItems.length) {
      wrap.classList.add('hidden');
      wrap.innerHTML = '';
      return;
    }

    const noun = g.platform === 'ps5' ? '奖杯' : '成就';
    const earned = allItems.filter((x) => x.earned);
    const locked = allItems.filter((x) => !x.earned);

    // 1. Rarest unlocked showcase (or crown jewel target if 0 unlocked)
    const rarestUnlocked = earned
      .filter((x) => x.rarityPct !== null && x.rarityPct !== undefined)
      .sort((a, b) => a.rarityPct - b.rarityPct)[0] || earned[0] || null;
    const crownTarget = !rarestUnlocked
      ? (allItems.find((x) => x.type === 'platinum') || allItems.slice().sort((a, b) => (a.rarityPct ?? 999) - (b.rarityPct ?? 999))[0])
      : null;
    const spotlightItem = rarestUnlocked || crownTarget;

    let card1Html = '';
    if (spotlightItem) {
      const isEarnedSpot = !!rarestUnlocked;
      const isSpoilerSpot = !isEarnedSpot && spotlightItem.hidden && !state.library.detailShowHidden && !state.library.revealedIds.has(spotlightItem.id);
      const badgeTxt = (spotlightItem.rarityPct !== null && spotlightItem.rarityPct !== undefined)
        ? `全球 ${Number(spotlightItem.rarityPct).toFixed(1)}%`
        : (isEarnedSpot ? '已达成' : '终极目标');
      card1Html = `
        <div class="hl-card hl-rarest">
          <div class="hl-head">
            <span class="hl-kicker"><span class="t-gold">${trophyIconSvg(isEarnedSpot ? spotlightItem.type : 'platinum', 14)}</span>${isEarnedSpot ? `最高光稀有${noun}` : `终极冲刺目标`}</span>
            <span class="hl-badge">${escapeHtml(badgeTxt)}</span>
          </div>
          <div class="hl-featured">
            ${renderAwardArtHtml(spotlightItem, isSpoilerSpot)}
            <div class="hl-featured-text">
              <span class="hl-featured-name">${escapeHtml(isSpoilerSpot ? `隐藏${noun}` : spotlightItem.name)}</span>
              <span class="hl-featured-desc">${escapeHtml(isSpoilerSpot ? '前往下方列表点击可揭晓条件' : (spotlightItem.description || '无详细说明'))}</span>
              ${isEarnedSpot && spotlightItem.earnedAt ? `<span class="hl-mini-sub">解锁于 ${escapeHtml(formatDateShort(spotlightItem.earnedAt))}</span>` : ''}
            </div>
          </div>
        </div>
      `;
    }

    // 2. Recent unlocks timeline (top 3 most recent)
    const recent3 = earned
      .filter((x) => x.earnedAt > 0)
      .sort((a, b) => b.earnedAt - a.earnedAt)
      .slice(0, 3);
    const card2Html = `
      <div class="hl-card">
        <div class="hl-head">
          <span class="hl-kicker">最近解锁足迹</span>
          <span class="hl-badge">${earned.length} / ${allItems.length}</span>
        </div>
        ${recent3.length ? `
          <div class="hl-mini-list">
            ${recent3.map((it) => `
              <div class="hl-mini-item">
                ${renderAwardArtHtml(it, false, 'mini')}
                <div class="hl-mini-body">
                  <span class="hl-mini-title" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</span>
                  <span class="hl-mini-sub">${escapeHtml(formatDateTimeShort(it.earnedAt))}</span>
                </div>
              </div>
            `).join('')}
          </div>
        ` : `<p class="hl-empty-note">尚未解锁任何${noun}，开始游玩后这里将记录你的最新解锁足迹。</p>`}
      </div>
    `;

    // 3. Easiest next targets (highest global earn rate among locked items)
    const nextTargets = locked
      .slice()
      .sort((a, b) => (b.rarityPct ?? -1) - (a.rarityPct ?? -1))
      .slice(0, 3);
    const card3Html = `
      <div class="hl-card">
        <div class="hl-head">
          <span class="hl-kicker">${locked.length ? '推荐优先冲刺' : '全收集已达成'}</span>
          <span class="hl-badge">${locked.length ? `剩余 ${locked.length} 项` : '100%'}</span>
        </div>
        ${nextTargets.length ? `
          <div class="hl-mini-list">
            ${nextTargets.map((it) => {
              const sp = it.hidden && !state.library.detailShowHidden && !state.library.revealedIds.has(it.id);
              const rTxt = (it.rarityPct !== null && it.rarityPct !== undefined) ? `全球 ${Number(it.rarityPct).toFixed(1)}% 达成` : '待解锁';
              return `
                <div class="hl-mini-item">
                  ${renderAwardArtHtml(it, sp, 'mini')}
                  <div class="hl-mini-body">
                    <span class="hl-mini-title" title="${escapeHtml(sp ? `隐藏${noun}` : it.name)}">${escapeHtml(sp ? `隐藏${noun}` : it.name)}</span>
                    <span class="hl-mini-sub">${escapeHtml(rTxt)}</span>
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        ` : `<p class="hl-empty-note">恭喜！你已经完成了这部作品的全部${noun}收集！</p>`}
      </div>
    `;

    wrap.classList.remove('hidden');
    wrap.innerHTML = card1Html + card2Html + card3Html;
    bindAwardIconFallbacks(wrap);
  }

  function renderLibraryDetailAwards() {
    const panel = $('lib-detail-awards');
    const g = state.library.detailGame;
    const awards = state.library.detailAwards;
    if (!panel || !g) return;

    const noun = g.platform === 'ps5' ? '奖杯' : '成就';
    if (state.library.detailLoading && !awards) {
      panel.innerHTML = `<div class="awards-empty">正在从 ${g.platform === 'ps5' ? 'PSN' : 'Steam'} 加载${noun}档案...</div>`;
      return;
    }
    if (!awards || !awards.supported) {
      panel.innerHTML = `
        <div class="awards-head">
          <div>
            <h2>奖杯与成就档案</h2>
            <div class="awards-sub">${escapeHtml((awards && awards.message) || '该平台或条目暂无在线奖杯/成就详情。')}</div>
          </div>
        </div>
      `;
      return;
    }

    const allItems = Array.isArray(awards.items) ? awards.items : [];
    const groups = Array.isArray(awards.groups) ? awards.groups : [];
    const groupMap = {};
    groups.forEach((gr) => { groupMap[gr.id] = gr.name; });
    const summary = awards.summary || { earned: 0, total: allItems.length, progress: 0 };
    const isPsn = awards.kind === 'psn';

    let breakdownHtml = '';
    if (isPsn && summary.trophies && summary.definedTrophies) {
      const e = summary.trophies;
      const d = summary.definedTrophies;
      breakdownHtml = `
        <div class="awards-breakdown">
          ${d.platinum ? `<span class="award-grade-pill is-plat"><span class="t-plat">${trophyIconSvg('platinum', 14)}</span>白金 ${e.platinum || 0}/${d.platinum}</span>` : ''}
          <span class="award-grade-pill is-gold"><span class="t-gold">${trophyIconSvg('gold', 14)}</span>金 ${e.gold || 0}/${d.gold || 0}</span>
          <span class="award-grade-pill"><span class="t-silver">${trophyIconSvg('silver', 14)}</span>银 ${e.silver || 0}/${d.silver || 0}</span>
          <span class="award-grade-pill"><span class="t-bronze">${trophyIconSvg('bronze', 14)}</span>铜 ${e.bronze || 0}/${d.bronze || 0}</span>
        </div>
      `;
    } else if (allItems.length) {
      const rareEarned = allItems.filter((x) => x.earned && x.rarityPct !== null && x.rarityPct !== undefined && x.rarityPct < 10).length;
      const rareTotal = allItems.filter((x) => x.rarityPct !== null && x.rarityPct !== undefined && x.rarityPct < 10).length;
      breakdownHtml = `
        <div class="awards-breakdown">
          <span class="award-grade-pill"><span class="t-steam">${trophyIconSvg('achievement', 14)}</span>已解锁 ${summary.earned || 0} / ${summary.total || 0}</span>
          ${rareTotal ? `<span class="award-grade-pill is-gold">稀有 (&lt;10%) ${rareEarned}/${rareTotal}</span>` : ''}
        </div>
      `;
    }

    const earnedCount = allItems.filter((x) => x.earned).length;
    const lockedCount = allItems.length - earnedCount;
    const lib = state.library;
    const kw = (lib.detailSearch || '').trim().toLowerCase();

    const filtered = allItems.filter((item) => {
      if (lib.detailFilter === 'earned' && !item.earned) return false;
      if (lib.detailFilter === 'locked' && item.earned) return false;
      if (isPsn && lib.detailGrade !== 'all' && item.type !== lib.detailGrade) return false;
      if (groups.length > 1 && lib.detailGroup !== 'all' && item.groupId !== lib.detailGroup) return false;
      if (window.GuideAI && window.GuideAI.matchesPlanCatFilter && !window.GuideAI.matchesPlanCatFilter(item.id)) return false;
      if (kw) {
        const hay = `${item.name || ''} ${item.description || ''}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });

    if (lib.detailSort === 'recent') {
      filtered.sort((a, b) => (b.earnedAt || 0) - (a.earnedAt || 0) || (b.earned ? 1 : 0) - (a.earned ? 1 : 0));
    } else if (lib.detailSort === 'rarest') {
      filtered.sort((a, b) => (a.rarityPct ?? 999) - (b.rarityPct ?? 999));
    } else if (lib.detailSort === 'common') {
      filtered.sort((a, b) => (b.rarityPct ?? -1) - (a.rarityPct ?? -1));
    }

    const visibleItems = filtered.slice(0, lib.detailLimit);
    const hasMore = filtered.length > visibleItems.length;
    const hasHiddenLocked = allItems.some((x) => x.hidden && !x.earned);
    const updatedNote = awards.fetchedAt
      ? `${awards.cached ? '本地缓存' : '已实时更新'} · ${formatRelativeTime(awards.fetchedAt)}`
      : '';

    const listHtml = !allItems.length
      ? `<div class="awards-empty">${escapeHtml(awards.message || `暂无${noun}记录。`)}</div>`
      : (!filtered.length
          ? '<div class="awards-empty">当前筛选条件下暂无匹配项。</div>'
          : `<div class="awards-grid">${visibleItems.map((item) => {
              const isHiddenMasked = item.hidden && !item.earned && !lib.detailShowHidden && !lib.revealedIds.has(item.id);
              const rarityVal = item.rarityPct !== null && item.rarityPct !== undefined ? Number(item.rarityPct) : null;
              const isUltraRare = rarityVal !== null && rarityVal < 10;
              const rarityBarPct = rarityVal !== null ? Math.max(4, Math.min(100, rarityVal)) : 0;
              const rarityLabel = rarityVal !== null
                ? `全球 ${rarityVal.toFixed(1)}%${rarityVal < 5 ? ' · 超稀有' : (rarityVal < 15 ? ' · 稀有' : '')}`
                : '';
              const grpTag = (groups.length > 1 && item.groupId && groupMap[item.groupId])
                ? `<span class="provider-tag">${escapeHtml(groupMap[item.groupId])}</span>`
                : '';
              const gradeTag = isPsn
                ? `<span class="provider-tag">${escapeHtml(AWARD_GRADE_LABELS[item.type] || item.type)}</span>`
                : '';
              const descHtml = isHiddenMasked
                ? `<button type="button" class="award-spoiler-btn" data-reveal-id="${escapeHtml(item.id)}">${LOCK_ICON_SVG}<span>隐藏${noun} · 点击揭晓解锁条件</span></button>`
                : `<p class="award-desc">${escapeHtml(item.description || '无详细说明')}</p>`;
              const rowExtras = (item.type === 'platinum' ? ' is-plat-row' : '') + (isUltraRare ? ' is-rare' : '');

              const cleanTitle = (g.title || '').trim();
              const cleanAltTitle = (g.altTitle || '').trim();
              const gameLabel = (cleanAltTitle && cleanAltTitle !== cleanTitle) ? `${cleanTitle}（${cleanAltTitle}）` : cleanTitle;
              const cleanName = (item.name || '').trim();
              const cleanOrigName = (item.origName || '').trim();
              const awardLabel = (cleanOrigName && cleanOrigName !== cleanName) ? `${cleanName}（${cleanOrigName}）` : cleanName;
              const lookupPrompt = `游戏《${gameLabel}》${noun}「${awardLabel}」怎么解锁？请用中文给出具体步骤、前置条件以及是否容易错过。`;
              const lookupUrl = `https://www.google.com/search?udm=50&q=${encodeURIComponent(lookupPrompt)}`;
              const geminiUrl = `https://gemini.google.com/app?prompt=${encodeURIComponent(lookupPrompt)}`;

              return `
                <article class="award-card ${item.earned ? 'earned' : 'locked'}${rowExtras}">
                  ${renderAwardArtHtml(item, isHiddenMasked)}
                  <div class="award-content">
                    <div class="award-top-row">
                      <div class="award-title-wrap">
                        <span class="award-name">${escapeHtml(isHiddenMasked ? `隐藏${noun}` : item.name)}</span>
                        ${gradeTag}
                        ${grpTag}
                        ${item.hidden ? '<span class="provider-tag">隐藏</span>' : ''}
                      </div>
                      <span class="award-status-tag${item.earned ? ' done' : ''}">${item.earned ? '已解锁' : '未解锁'}</span>
                    </div>
                    ${window.GuideAI ? window.GuideAI.renderAwardRiskBadges(item.id) : ''}
                    ${descHtml}
                    <div class="award-foot-row">
                      ${rarityLabel ? `
                        <div class="award-rarity-wrap${isUltraRare ? ' ultra-rare' : ''}" title="全球玩家达成率">
                          <span class="award-rarity-bar"><span class="award-rarity-fill" style="width:${rarityBarPct}%"></span></span>
                          <span class="award-rarity">${escapeHtml(rarityLabel)}</span>
                        </div>
                      ` : '<span></span>'}
                      <div class="dossier-head-actions">
                        ${window.GuideAI ? window.GuideAI.renderAwardCardAiButtons(item, isHiddenMasked) : ''}
                        ${!item.earned && !isHiddenMasked ? `<a class="award-lookup-btn" href="${escapeHtml(lookupUrl)}" target="_blank" rel="noopener noreferrer" title="用 Google AI 模式查询该${noun}解锁解法">${SEARCH_MINI_SVG}<span>查解法</span></a><a class="award-lookup-btn award-gemini-btn" href="${escapeHtml(geminiUrl)}" data-gemini-prompt="${escapeHtml(lookupPrompt)}" target="_blank" rel="noopener noreferrer" title="打开 Gemini 自动提问（桌面端配油猴脚本自动填入发送，未安装时已复制提示词）">${SPARKLE_ICON_SVG}<span>问 Gemini</span></a>` : ''}
                        ${item.earned && item.earnedAt ? `<span class="award-date">${escapeHtml(formatDateTimeShort(item.earnedAt))}</span>` : ''}
                      </div>
                    </div>
                    ${window.GuideAI ? window.GuideAI.renderAwardCardDrawer(item) : ''}
                  </div>
                </article>
              `;
            }).join('')}</div>${hasMore ? `
              <div class="awards-more-bar">
                <span>已显示 <strong>${visibleItems.length}</strong> / ${filtered.length} 项（按需加载图标更省流量）</span>
                <div class="lib-pagination-btns">
                  <button id="btn-aw-more" type="button" class="primary-btn">加载更多 (+${Math.min(30, filtered.length - visibleItems.length)})</button>
                  <button id="btn-aw-all" type="button" class="secondary-btn">展开全部 (${filtered.length})</button>
                </div>
              </div>
            ` : ''}`);

    const awTranslatePill = awards.translatedZh
      ? '<span class="ai-badge-done">✦ AI 已译</span>'
      : (awards.hasEnglish
          ? `<button id="btn-translate-awards" type="button" class="ai-pill-btn"${state.library.detailTranslatingAwards ? ' disabled' : ''}>${SPARKLE_ICON_SVG}<span>${state.library.detailTranslatingAwards ? 'AI 翻译中...' : `AI 翻译全部${noun}`}</span></button>`
          : '');

    panel.innerHTML = `
      <div class="awards-head">
        <div>
          <h2>${isPsn ? 'PlayStation 奖杯清单' : 'Steam 成就清单'}</h2>
          <div class="awards-sub">${escapeHtml(updatedNote)}${awards.error ? ` ｜ ${escapeHtml(awards.error)}` : ''}${awards.translateError ? ` ｜ 翻译提示：${escapeHtml(awards.translateError)}` : ''}</div>
        </div>
        <div class="dossier-head-actions">
          ${window.GuideAI && allItems.length ? window.GuideAI.renderPlanHeaderButton(g.id) : ''}
          ${awTranslatePill}
          ${breakdownHtml}
        </div>
      </div>
      ${window.GuideAI ? window.GuideAI.renderPlanShowcase() : ''}
      ${allItems.length ? `
        <div class="awards-toolbar">
          <div class="shelf-filters" role="tablist">
            <button type="button" class="filter-pill${lib.detailFilter === 'all' ? ' active' : ''}" data-aw-filter="all">全部 <span class="filter-pill-count">${allItems.length}</span></button>
            <button type="button" class="filter-pill${lib.detailFilter === 'locked' ? ' active' : ''}" data-aw-filter="locked">未解锁 <span class="filter-pill-count">${lockedCount}</span></button>
            <button type="button" class="filter-pill${lib.detailFilter === 'earned' ? ' active' : ''}" data-aw-filter="earned">已解锁 <span class="filter-pill-count">${earnedCount}</span></button>
          </div>
          <div class="awards-filters-right">
            <div class="lib-search-wrap">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
              <input id="aw-search" class="lib-input lib-search" type="search" value="${escapeHtml(lib.detailSearch)}" placeholder="搜索${noun}名称或条件..." />
            </div>
            ${isPsn ? `
              <select id="aw-grade" class="lib-select" aria-label="按奖杯等级筛选">
                <option value="all"${lib.detailGrade === 'all' ? ' selected' : ''}>全部等级</option>
                <option value="platinum"${lib.detailGrade === 'platinum' ? ' selected' : ''}>白金</option>
                <option value="gold"${lib.detailGrade === 'gold' ? ' selected' : ''}>金杯</option>
                <option value="silver"${lib.detailGrade === 'silver' ? ' selected' : ''}>银杯</option>
                <option value="bronze"${lib.detailGrade === 'bronze' ? ' selected' : ''}>铜杯</option>
              </select>
            ` : ''}
            ${groups.length > 1 ? `
              <select id="aw-group" class="lib-select" aria-label="按本体/DLC分组筛选">
                <option value="all"${lib.detailGroup === 'all' ? ' selected' : ''}>全部组别 (${groups.length})</option>
                ${groups.map((gr) => `<option value="${escapeHtml(gr.id)}"${lib.detailGroup === gr.id ? ' selected' : ''}>${escapeHtml(gr.name)}</option>`).join('')}
              </select>
            ` : ''}
            <select id="aw-sort" class="lib-select" aria-label="排序方式">
              <option value="default"${lib.detailSort === 'default' ? ' selected' : ''}>默认顺序</option>
              <option value="recent"${lib.detailSort === 'recent' ? ' selected' : ''}>最近解锁</option>
              <option value="rarest"${lib.detailSort === 'rarest' ? ' selected' : ''}>最稀有优先</option>
              <option value="common"${lib.detailSort === 'common' ? ' selected' : ''}>最常见优先</option>
            </select>
            ${hasHiddenLocked ? `
              <label class="check-inline"><input id="aw-show-hidden" type="checkbox"${lib.detailShowHidden ? ' checked' : ''} /><span>显示隐藏内容</span></label>
            ` : ''}
          </div>
        </div>
      ` : ''}
      ${listHtml}
    `;

    bindAwardIconFallbacks(panel);
    panel.querySelectorAll('[data-aw-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.library.detailFilter = btn.getAttribute('data-aw-filter') || 'all';
        state.library.detailLimit = 30;
        renderLibraryDetailAwards();
      });
    });
    const searchEl = $('aw-search');
    if (searchEl) {
      searchEl.addEventListener('input', (e) => {
        state.library.detailSearch = e.target.value;
        state.library.detailLimit = 30;
        const pos = e.target.selectionStart;
        renderLibraryDetailAwards();
        const nextEl = $('aw-search');
        if (nextEl) {
          nextEl.focus();
          if (typeof pos === 'number') nextEl.setSelectionRange(pos, pos);
        }
      });
    }
    if ($('aw-grade')) {
      $('aw-grade').addEventListener('change', (e) => {
        state.library.detailGrade = e.target.value;
        state.library.detailLimit = 30;
        renderLibraryDetailAwards();
      });
    }
    if ($('aw-group')) {
      $('aw-group').addEventListener('change', (e) => {
        state.library.detailGroup = e.target.value;
        state.library.detailLimit = 30;
        renderLibraryDetailAwards();
      });
    }
    if ($('aw-sort')) {
      $('aw-sort').addEventListener('change', (e) => {
        state.library.detailSort = e.target.value;
        state.library.detailLimit = 30;
        renderLibraryDetailAwards();
      });
    }
    if ($('aw-show-hidden')) {
      $('aw-show-hidden').addEventListener('change', (e) => {
        state.library.detailShowHidden = e.target.checked;
        renderLibraryDetailHighlights();
        renderLibraryDetailAwards();
      });
    }
    panel.querySelectorAll('[data-reveal-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.library.revealedIds.add(btn.getAttribute('data-reveal-id'));
        renderLibraryDetailHighlights();
        renderLibraryDetailAwards();
      });
    });
    if ($('btn-aw-more')) {
      $('btn-aw-more').addEventListener('click', () => {
        state.library.detailLimit += 30;
        renderLibraryDetailAwards();
      });
    }
    if ($('btn-aw-all')) {
      $('btn-aw-all').addEventListener('click', () => {
        state.library.detailLimit = filtered.length;
        renderLibraryDetailAwards();
      });
    }
    if ($('btn-translate-awards')) {
      $('btn-translate-awards').addEventListener('click', async () => {
        if (!awards.aiConfigured) {
          openLibrarySyncModal('ai');
          return;
        }
        state.library.detailTranslatingAwards = true;
        renderLibraryDetailAwards();
        await openLibraryDetail(g.id, false, true);
        state.library.detailTranslatingAwards = false;
        renderLibraryDetailAwards();
      });
    }
    panel.querySelectorAll('.award-gemini-btn[data-gemini-prompt]').forEach((link) => {
      link.addEventListener('click', () => {
        const promptText = link.getAttribute('data-gemini-prompt') || '';
        if (!promptText) return;
        const label = link.querySelector('span');
        const markCopied = () => {
          link.classList.add('copied');
          if (label) label.textContent = '已复制';
          clearTimeout(link._copyTimer);
          link._copyTimer = setTimeout(() => {
            link.classList.remove('copied');
            if (label) label.textContent = '问 Gemini';
          }, 1600);
        };
        const fallbackCopy = () => {
          const ta = document.createElement('textarea');
          ta.value = promptText;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          let copied = false;
          try { copied = document.execCommand('copy'); } catch (_) {}
          document.body.removeChild(ta);
          if (copied) markCopied();
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(promptText).then(markCopied, fallbackCopy);
        } else {
          fallbackCopy();
        }
      });
    });
    if (window.GuideAI && window.GuideAI.bindAwardsPanel) {
      window.GuideAI.bindAwardsPanel(panel, g.id);
    }
  }

  async function openLibraryDetail(itemId, forceRefresh = false, forceTranslateAwards = false) {
    if (!itemId) return;
    state.currentGameId = null;
    state.currentStageId = null;
    state.currentDossierSection = null;
    if (window.GuideDossier && window.GuideDossier.unbind) window.GuideDossier.unbind($('stage-article'));
    stopPolling();
    closeDrawer();

    const isSame = state.library.detailGameId === itemId;
    state.library.detailGameId = itemId;
    if (!isSame) {
      state.library.detailAwards = null;
      state.library.detailDossier = null;
      state.library.detailFilter = 'all';
      state.library.detailGrade = 'all';
      state.library.detailGroup = 'all';
      state.library.detailSort = 'default';
      state.library.detailSearch = '';
      state.library.detailShowHidden = false;
      state.library.detailLimit = 30;
      state.library.revealedIds = new Set();
    }
    const existing = state.library.games.find((g) => g.id === itemId);
    if (existing) state.library.detailGame = existing;

    $('view-home').classList.add('hidden');
    $('view-game').classList.add('hidden');
    $('view-game').removeAttribute('data-game-theme');
    $('view-game').removeAttribute('data-game-id');
    $('view-library').classList.add('hidden');
    setGlobalBackdropVisible(true);
    $('view-library-detail').classList.remove('hidden');
    $('btn-drawer').classList.add('hidden');
    updateTopNav('library');

    const targetHash = `#/library/${encodeURIComponent(itemId)}`;
    if (window.location.hash !== targetHash) {
      window.location.hash = targetHash;
    }

    state.library.detailLoading = true;
    if (state.library.detailGame) {
      renderLibraryDetailHero();
      renderLibraryDetailDossier();
      renderLibraryDetailHighlights();
      renderLibraryDetailAwards();
    } else {
      $('lib-detail-hero').innerHTML = '';
      if ($('lib-detail-dossier')) $('lib-detail-dossier').classList.add('hidden');
      if ($('lib-detail-highlights')) $('lib-detail-highlights').classList.add('hidden');
      $('lib-detail-awards').innerHTML = '<div class="awards-empty">正在加载游戏详情...</div>';
    }

    // Load dossier (PowerPyx + Steam Store + screenshots) in parallel without blocking awards
    if (!forceTranslateAwards) {
      loadLibraryDetailDossier(itemId, forceRefresh, false);
    }
    if (window.GuideAI && window.GuideAI.loadAwardsAiCache) {
      window.GuideAI.loadAwardsAiCache(itemId);
    }

    try {
      const qs = new URLSearchParams();
      if (forceRefresh) qs.set('refresh', '1');
      if (forceTranslateAwards) qs.set('translate', '1');
      if (state.library.psPlus.locale) qs.set('psLocale', state.library.psPlus.locale);
      const qstr = qs.toString() ? `?${qs.toString()}` : '';
      const url = `/api/library/games/${encodeURIComponent(itemId)}/detail${qstr}`;
      const res = await apiFetch(url);
      if (!res.ok) {
        $('lib-detail-awards').innerHTML = '<div class="awards-empty">未找到该游戏或加载失败。</div>';
        return;
      }
      const data = await res.json();
      if (state.library.detailGameId !== itemId) return;
      state.library.detailGame = data.game;
      state.library.detailAwards = data.awards;
      const idx = state.library.games.findIndex((g) => g.id === itemId);
      if (idx >= 0 && data.game) state.library.games[idx] = data.game;
      if (
        data.game &&
        data.game.platform === 'ps5' &&
        !data.game.languages &&
        !state.isOffline &&
        !forceTranslateAwards
      ) {
        refreshSinglePsGameLanguage(itemId, state.library.psPlus.locale || 'zh-hans-hk', false);
      }
    } catch (_) {
      if (state.library.detailGameId !== itemId) return;
      $('lib-detail-awards').innerHTML = '<div class="awards-empty">网络异常，请点击右上角「刷新」重试。</div>';
      return;
    } finally {
      state.library.detailLoading = false;
      if (state.library.detailGameId === itemId && state.library.detailGame) {
        renderLibraryDetailHero();
        renderLibraryDetailDossier();
        renderLibraryDetailHighlights();
        renderLibraryDetailAwards();
      }
    }
  }

  async function triggerLibrarySync(providers = null) {
    const targets = providers && providers.length ? providers : ['steam', 'ps5', 'ns'];
    targets.forEach((p) => state.library.syncingProviders.add(p));
    const syncAllBtn = $('btn-lib-sync-all');
    if (syncAllBtn) {
      syncAllBtn.disabled = true;
      const span = syncAllBtn.querySelector('span');
      if (span) span.textContent = '同步中...';
      else syncAllBtn.textContent = '同步中...';
    }
    showLibraryBanner('正在连接平台拉取最新游戏库，请稍候...');
    renderProvidersStrip();

    try {
      const syncBody = providers ? { providers } : {};
      syncBody.psLocale = state.library.psPlus.locale || 'zh-hans-hk';
      const res = await apiFetch('/api/library/sync', {
        method: 'POST',
        body: JSON.stringify(syncBody),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || '同步请求失败');
      state.library.psLangSyncRequested.clear();
      if (data.snapshot) applyLibrarySnapshot(data.snapshot);
      const results = data.results || {};
      const entries = Object.entries(results);
      if (!entries.length) {
        showLibraryBanner('尚未启用任何已配置的平台同步，请先打开「同步设置」填写凭证。', true);
      } else {
        const msgs = entries.map(([p, r]) => {
          const pname = (LIB_PLATFORMS[p] && LIB_PLATFORMS[p].badge) || p;
          return r.ok ? `${pname}：${r.message}` : `${pname} 失败：${r.error}`;
        });
        const anyErr = entries.some(([, r]) => !r.ok);
        showLibraryBanner(msgs.join(' ｜ '), anyErr);
      }
    } catch (err) {
      showLibraryBanner(`同步失败：${err.message}`, true);
    } finally {
      targets.forEach((p) => state.library.syncingProviders.delete(p));
      if (syncAllBtn) {
        syncAllBtn.disabled = false;
        const span = syncAllBtn.querySelector('span');
        if (span) span.textContent = '立即同步';
        else syncAllBtn.textContent = '立即同步';
      }
      renderLibraryView();
    }
  }

  // Manual Add / Edit Game Modal
  function populateGuideSelect(selectedGuideId = '') {
    const sel = $('lib-field-guide');
    if (!sel) return;
    sel.innerHTML = '<option value="">不关联攻略</option>' + state.games.map((g) => (
      `<option value="${escapeHtml(g.id)}"${g.id === selectedGuideId ? ' selected' : ''}>${escapeHtml(g.meta.title)}</option>`
    )).join('');
  }

  function openLibraryGameModal({ presetPlatform = 'ps5', game = null, prefill = null } = {}) {
    const isEdit = !!game;
    const isManual = !game || game.source === 'manual';
    const plat = game ? game.platform : (LIB_PLATFORMS[presetPlatform] ? presetPlatform : 'ps5');
    const pMeta = LIB_PLATFORMS[plat] || LIB_PLATFORMS.ps5;
    const pf = !isEdit && prefill && typeof prefill === 'object' ? prefill : {};

    $('lib-game-modal-title').textContent = isEdit
      ? (isManual ? '编辑手动补录游戏' : '编辑同步游戏信息')
      : (pf.title ? `收录 ${pMeta.badge} 会员库游戏` : `手动补录 ${pMeta.badge} 游戏`);
    $('lib-field-id').value = game ? game.id : '';
    $('lib-field-source').value = game ? game.source : 'manual';
    if ($('lib-field-psn-concept')) $('lib-field-psn-concept').value = game ? (game.psnConceptId || '') : (pf.psnConceptId || '');
    if ($('lib-field-psn-product')) $('lib-field-psn-product').value = game ? (game.psnProductId || '') : (pf.psnProductId || '');
    $('lib-field-platform').value = plat;
    $('lib-field-platform').disabled = isEdit && !isManual;
    $('lib-field-subplatform').value = game ? (game.subPlatform || '') : (pf.subPlatform || pMeta.defaultSub);
    $('lib-field-title').value = game ? (game.title || '') : (pf.title || '');
    $('lib-field-ownership').value = game ? (game.ownership || 'unknown') : (pf.ownership || pMeta.defaultOwnership);
    $('lib-field-status').value = game ? (game.status || 'backlog') : (pf.status || 'backlog');
    const hoursVal = game && game.playtimeMinutes ? String(Math.round((game.playtimeMinutes / 60) * 10) / 10) : '';
    $('lib-field-hours').value = hoursVal;
    $('lib-field-hours').dataset.initialHours = hoursVal;
    $('lib-field-cover').value = game ? (game.coverUrl || '') : (pf.coverUrl || '');
    if ($('lib-field-powerpyx')) $('lib-field-powerpyx').value = game ? (game.powerpyxUrl || '') : '';
    $('lib-field-notes').value = game ? (game.notes || '') : (pf.notes || '');
    populateGuideSelect(game ? (game.guideId || '') : (pf.guideId || ''));

    const noteEl = $('lib-edit-source-note');
    if (isEdit && !isManual) {
      noteEl.textContent = `来源：${LIB_SOURCE_LABELS[game.source] || game.source}。你修改的中文名、拥有形式、状态、关联攻略和备注会自动锁定，后续平台同步不会被覆盖。`;
      noteEl.classList.remove('hidden');
    } else {
      noteEl.classList.add('hidden');
    }

    const delBtn = $('btn-lib-game-delete');
    const unhideBtn = $('btn-lib-game-unhide');
    delBtn.classList.toggle('hidden', !isEdit);
    if (isEdit) {
      delBtn.textContent = isManual ? '删除此游戏' : (game.hidden ? '彻底删除' : '隐藏此游戏');
    }
    unhideBtn.classList.toggle('hidden', !(isEdit && !isManual && game.hidden));

    const statusEl = $('lib-game-form-status');
    statusEl.textContent = '';
    statusEl.className = 'backup-status';
    $('lib-game-modal').classList.remove('hidden');
    setTimeout(() => $('lib-field-title').focus(), 20);
  }

  function closeLibraryGameModal() {
    $('lib-game-modal').classList.add('hidden');
  }

  // Sync Settings Modal
  function switchCfgTab(tabKey) {
    state.library.activeCfgTab = tabKey;
    document.querySelectorAll('[data-cfg-tab]').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-cfg-tab') === tabKey);
    });
    document.querySelectorAll('[data-cfg-pane]').forEach((pane) => {
      pane.classList.toggle('hidden', pane.getAttribute('data-cfg-pane') !== tabKey);
    });
    if (tabKey === 'ai') {
      const prov = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
      maybeAutoFetchAiModels(prov);
    }
  }

  function populateSyncModal(cfg) {
    const c = cfg || {};
    const au = c.autoSync || {};
    const st = c.steam || {};
    const ps = c.ps5 || {};
    const ns = c.ns || {};

    $('cfg-autosync-enabled').checked = au.enabled !== false;
    $('cfg-autosync-interval').value = String(au.intervalHours || 6);

    $('cfg-steam-enabled').checked = !!st.enabled;
    $('cfg-steam-autosync').checked = st.autoSync !== false;
    $('cfg-steam-achievements').checked = st.syncAchievements !== false;
    $('cfg-steam-key').value = '';
    $('cfg-steam-clear-key').checked = false;
    $('cfg-steam-key-hint').textContent = st.hasApiKey ? `已保存 Key：${st.apiKeyMasked}（留空则保持不变）` : '尚未配置 Steam Web API Key';
    $('cfg-steam-id').value = st.steamId || '';
    $('cfg-steam-ach-limit').value = String(st.achievementLimit ?? 20);

    $('cfg-ps5-enabled').checked = !!ps.enabled;
    $('cfg-ps5-autosync').checked = ps.autoSync !== false;
    $('cfg-ps5-ps4').checked = ps.includePs4 !== false;
    $('cfg-ps5-npsso').value = '';
    $('cfg-ps5-clear-npsso').checked = false;
    $('cfg-ps5-npsso-hint').textContent = ps.hasNpsso ? `已保存 NPSSO：${ps.npssoMasked}（留空则保持不变）` : '尚未配置 PSN NPSSO';
    if (ps.hasRefreshToken && ps.refreshTokenExpiresAt) {
      const expMs = ps.refreshTokenExpiresAt * 1000;
      const expired = expMs < Date.now();
      $('cfg-ps5-token-info').textContent = expired
        ? `Refresh Token 已于 ${formatDateShort(expMs)} 过期，请更新 NPSSO`
        : `OAuth Refresh Token 有效至约 ${formatDateShort(expMs)}`;
    } else {
      $('cfg-ps5-token-info').textContent = '首次同步将自动把 NPSSO 换取为长期 Refresh Token';
    }

    $('cfg-ns-enabled').checked = !!ns.enabled;
    $('cfg-ns-autosync').checked = !!ns.autoSync;
    $('cfg-ns-username').value = ns.exophaseUsername || '';
    $('cfg-ns-playerid').value = ns.exophasePlayerId || '';
    $('cfg-ns-json-paste').value = '';

    const ai = c.aiMatch || {};
    if ($('cfg-ai-enabled')) {
      $('cfg-ai-enabled').checked = !!ai.enabled;
      $('cfg-ai-auto-on-sync').checked = ai.autoOnSync !== false;
      if ($('cfg-ai-auto-translate')) $('cfg-ai-auto-translate').checked = ai.autoTranslate !== false;
      const activeProv = ai.provider === 'openai' ? 'openai' : 'gemini';
      const rawProfiles = (ai.profiles && typeof ai.profiles === 'object') ? ai.profiles : {};
      const buildDraft = (prov) => {
        const defModel = prov === 'openai' ? 'gpt-4o-mini' : 'gemini-3.8-flash';
        const src = (rawProfiles[prov] && typeof rawProfiles[prov] === 'object')
          ? rawProfiles[prov]
          : (prov === activeProv ? ai : {});
        return {
          apiKey: '',
          keyRev: 0,
          clearApiKey: false,
          hasApiKey: !!src.hasApiKey,
          apiKeyMasked: src.apiKeyMasked || '',
          model: src.model || defModel,
          baseUrl: src.baseUrl || '',
        };
      };
      state.library.aiProviderDrafts = {
        gemini: buildDraft('gemini'),
        openai: buildDraft('openai'),
      };
      // Invalidate any stale model list cache whose key/baseUrl no longer matches latest server config
      ['gemini', 'openai'].forEach((p) => {
        const entry = state.library.aiModelsCache && state.library.aiModelsCache[p];
        if (!entry) return;
        const nextSig = getAiModelFetchSig(p, state.library.aiProviderDrafts[p]);
        if (entry.keySig !== nextSig || !hasUsableAiKeyInDraft(state.library.aiProviderDrafts[p])) {
          state.library.aiModelsReqSeq[p] = (state.library.aiModelsReqSeq[p] || 0) + 1;
          state.library.aiModelsCache[p] = null;
        }
      });
      setAiProviderPill(activeProv, false);
    }
  }

  function ensureAiProviderDrafts() {
    if (!state.library.aiProviderDrafts) {
      state.library.aiProviderDrafts = {
        gemini: { apiKey: '', keyRev: 0, clearApiKey: false, hasApiKey: false, apiKeyMasked: '', model: 'gemini-3.8-flash', baseUrl: '' },
        openai: { apiKey: '', keyRev: 0, clearApiKey: false, hasApiKey: false, apiKeyMasked: '', model: 'gpt-4o-mini', baseUrl: '' },
      };
    }
    return state.library.aiProviderDrafts;
  }

  function syncCurrentAiFormToDraft() {
    if (!$('cfg-ai-provider')) return;
    const cur = $('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini';
    const drafts = ensureAiProviderDrafts();
    const d = drafts[cur];
    if (!d) return;
    if ($('cfg-ai-key')) d.apiKey = $('cfg-ai-key').value.trim();
    if ($('cfg-ai-clear-key')) d.clearApiKey = $('cfg-ai-clear-key').checked;
    if ($('cfg-ai-model')) d.model = $('cfg-ai-model').value.trim();
    if ($('cfg-ai-baseurl')) d.baseUrl = $('cfg-ai-baseurl').value.trim();
  }

  function setAiProviderPill(provider, saveCurrent = true) {
    const next = provider === 'openai' ? 'openai' : 'gemini';
    const cur = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
    if (saveCurrent && cur === next) return;
    if (saveCurrent && cur !== next) {
      syncCurrentAiFormToDraft();
    }
    if ($('cfg-ai-provider')) $('cfg-ai-provider').value = next;
    document.querySelectorAll('[data-ai-provider]').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-ai-provider') === next);
    });
    const drafts = ensureAiProviderDrafts();
    const d = drafts[next];
    const isOpenAi = next === 'openai';
    const provLabel = isOpenAi ? 'OpenAI 兼容' : 'Gemini';

    if ($('cfg-ai-key')) $('cfg-ai-key').value = d.apiKey || '';
    if ($('cfg-ai-clear-key')) $('cfg-ai-clear-key').checked = !!d.clearApiKey;
    if ($('cfg-ai-clear-key-label')) {
      $('cfg-ai-clear-key-label').textContent = `清除已保存的 ${provLabel} Key`;
    }
    if ($('cfg-ai-key-hint')) {
      if (d.hasApiKey) {
        $('cfg-ai-key-hint').textContent = `已保存 ${provLabel} Key：${d.apiKeyMasked}（留空则保持不变）`;
      } else {
        $('cfg-ai-key-hint').textContent = isOpenAi
          ? '尚未保存 OpenAI 兼容 Key；填 Key 可解锁跨语种 AI 语义关联与翻译'
          : '尚未保存 Gemini Key；留空仍可使用内置 ID/别名自动关联';
      }
    }
    if ($('cfg-ai-model')) {
      $('cfg-ai-model').placeholder = isOpenAi ? '如 gpt-4o-mini、deepseek-chat' : '如 gemini-3.8-flash';
      $('cfg-ai-model').value = d.model || (isOpenAi ? 'gpt-4o-mini' : 'gemini-3.8-flash');
    }
    if ($('cfg-ai-baseurl')) {
      $('cfg-ai-baseurl').placeholder = isOpenAi ? '如 https://api.deepseek.com/v1' : '留空使用 Google 官方默认地址';
      $('cfg-ai-baseurl').value = d.baseUrl || '';
    }
    if ($('cfg-ai-baseurl-hint')) {
      $('cfg-ai-baseurl-hint').innerHTML = isOpenAi
        ? 'OpenAI 兼容填到 <code>/v1</code>（如 <code>https://api.deepseek.com/v1</code>）'
        : '留空默认走 Google 官方地址；使用中转网关时可填写自定义 Base URL';
    }
    renderAiModelPicker();
    if (state.library.activeCfgTab === 'ai' && $('lib-sync-modal') && !$('lib-sync-modal').classList.contains('hidden')) {
      maybeAutoFetchAiModels(next);
    }
  }

  function getAiModelFetchSig(prov, draft) {
    const d = draft || {};
    const hasTmpKey = !!(d.apiKey && d.apiKey.trim());
    const keyTag = hasTmpKey
      ? `tmp:${Number(d.keyRev) || 0}`
      : (d.clearApiKey ? 'cleared' : (d.hasApiKey ? `saved:${d.apiKeyMasked || '1'}` : 'none'));
    return `${prov}|${keyTag}|${(d.baseUrl || '').trim()}`;
  }

  function hasUsableAiKeyInDraft(draft) {
    if (!draft) return false;
    if ((draft.apiKey || '').trim()) return true;
    return !!draft.hasApiKey && !draft.clearApiKey;
  }

  function renderAiModelPickerChipsOnly(prov, cache) {
    const chipsBox = $('cfg-ai-model-chips');
    const warnBox = $('cfg-ai-model-mismatch');
    const moreBtn = $('btn-cfg-ai-models-more');
    const curModel = $('cfg-ai-model') ? $('cfg-ai-model').value.trim() : '';
    const models = (cache && Array.isArray(cache.models)) ? cache.models : [];

    if (warnBox) {
      const inList = !curModel || models.some((m) => m.id === curModel);
      warnBox.classList.toggle('hidden', inList || !models.length);
      if (!inList && models.length) {
        warnBox.textContent = `当前填写的「${curModel}」不在该接口可用模型列表中，请点击下方模型替换。`;
      }
    }
    if (!chipsBox) return;

    const kw = ((cache && cache.filter) || '').trim().toLowerCase();
    const filtered = kw
      ? models.filter((m) => m.id.toLowerCase().includes(kw) || (m.label || '').toLowerCase().includes(kw))
      : models;
    const limit = (cache && cache.expanded) ? filtered.length : 24;
    const shown = filtered.slice(0, limit);

    if (!shown.length) {
      chipsBox.innerHTML = '<span class="ai-model-empty">未找到匹配关键词的模型，可清空筛选词或直接手填模型名。</span>';
    } else {
      chipsBox.innerHTML = shown.map((m) => {
        const active = curModel && m.id === curModel;
        const tip = (m.label && m.label !== m.id) ? `${m.label} (${m.id})` : m.id;
        return `<button type="button" class="ai-model-chip${active ? ' active' : ''}" data-pick-ai-model="${escapeHtml(m.id)}" title="${escapeHtml(tip)}">${escapeHtml(m.id)}</button>`;
      }).join('');
      chipsBox.querySelectorAll('[data-pick-ai-model]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const picked = btn.getAttribute('data-pick-ai-model') || '';
          if (!picked || !$('cfg-ai-model')) return;
          $('cfg-ai-model').value = picked;
          syncCurrentAiFormToDraft();
          renderAiModelPickerChipsOnly(prov, cache);
        });
      });
    }

    if (moreBtn) {
      const hasMore = filtered.length > shown.length;
      moreBtn.classList.toggle('hidden', !hasMore);
      if (hasMore) {
        moreBtn.textContent = `展开全部 (${filtered.length})`;
      }
    }
  }

  function renderAiModelPicker() {
    const box = $('cfg-ai-model-picker');
    const fetchBtn = $('btn-cfg-ai-fetch-models');
    const prov = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
    const cache = state.library.aiModelsCache ? state.library.aiModelsCache[prov] : null;
    const loading = !!(cache && cache.loading);

    if (fetchBtn) {
      fetchBtn.disabled = loading;
      const icon = fetchBtn.querySelector('.ai-fetch-icon');
      const lbl = fetchBtn.querySelector('span');
      if (icon) icon.classList.toggle('ps-spin', loading);
      if (lbl) lbl.textContent = loading ? '拉取中...' : '拉取模型';
    }
    if (!box) return;
    const drafts = ensureAiProviderDrafts();
    const curDraft = drafts[prov];
    if (!cache || (!hasUsableAiKeyInDraft(curDraft) && !cache.error)) {
      box.classList.add('hidden');
      box.innerHTML = '';
      return;
    }

    const provLabel = prov === 'openai' ? 'OpenAI 兼容' : 'Gemini';
    box.classList.remove('hidden');

    if (loading) {
      box.innerHTML = `<div class="ai-model-picker-status">正在通过 ${escapeHtml(provLabel)} API Key 拉取可用模型列表...</div>`;
      return;
    }
    if (cache.error) {
      box.innerHTML = `<div class="ai-model-picker-status is-error">${escapeHtml(cache.error)}</div>`;
      return;
    }
    const models = Array.isArray(cache.models) ? cache.models : [];
    if (!models.length) {
      box.innerHTML = `<div class="ai-model-picker-status">${escapeHtml(provLabel)} 接口未返回可用文本模型，可直接在上方手动输入模型名称。</div>`;
      return;
    }

    box.innerHTML = `
      <div class="ai-model-picker-head">
        <span class="ai-model-picker-title">已拉取 ${escapeHtml(provLabel)} 可用模型（${models.length} 个，点击即选）</span>
        ${models.length > 8
          ? `<input id="cfg-ai-model-filter" class="lib-input ai-model-filter-input" type="search" value="${escapeHtml(cache.filter || '')}" placeholder="筛选模型（如 flash / gpt / deepseek）..." aria-label="筛选可用模型" />`
          : ''}
      </div>
      <div id="cfg-ai-model-mismatch" class="ai-model-mismatch hidden"></div>
      <div id="cfg-ai-model-chips" class="ai-model-chips"></div>
      <div class="ai-model-picker-foot">
        <button id="btn-cfg-ai-models-more" type="button" class="mini-btn hidden"></button>
      </div>
    `;

    const filterInput = $('cfg-ai-model-filter');
    if (filterInput) {
      filterInput.addEventListener('input', (e) => {
        cache.filter = e.target.value;
        cache.expanded = false;
        renderAiModelPickerChipsOnly(prov, cache);
      });
    }
    const moreBtn = $('btn-cfg-ai-models-more');
    if (moreBtn) {
      moreBtn.addEventListener('click', () => {
        cache.expanded = true;
        renderAiModelPickerChipsOnly(prov, cache);
      });
    }
    renderAiModelPickerChipsOnly(prov, cache);
  }

  function maybeAutoFetchAiModels(prov) {
    if (state.isOffline) return;
    const p = prov === 'openai' ? 'openai' : 'gemini';
    const drafts = ensureAiProviderDrafts();
    const d = drafts[p];
    if (!hasUsableAiKeyInDraft(d)) return;
    const sig = getAiModelFetchSig(p, d);
    const prev = state.library.aiModelsCache[p];
    // Skip auto-refetch once this exact (provider, key, baseUrl) signature has already been attempted
    if (prev && prev.keySig === sig) {
      return;
    }
    fetchAiModels(p, { force: false, silent: true });
  }

  async function fetchAiModels(provider, { force = false, silent = false } = {}) {
    syncCurrentAiFormToDraft();
    const p = provider === 'openai' ? 'openai' : 'gemini';
    const drafts = ensureAiProviderDrafts();
    const d = drafts[p];
    if (!hasUsableAiKeyInDraft(d)) {
      if (!silent) {
        state.library.aiModelsCache[p] = {
          keySig: '',
          models: [],
          loading: false,
          error: `请先填写或保存 ${p === 'openai' ? 'OpenAI 兼容' : 'Gemini'} 的 API Key 后再拉取模型列表。`,
          filter: '',
          expanded: false,
        };
        renderAiModelPicker();
      }
      return;
    }
    const sig = getAiModelFetchSig(p, d);
    const prev = state.library.aiModelsCache[p];
    if (!force && prev && prev.keySig === sig) {
      renderAiModelPicker();
      return;
    }

    const reqId = (state.library.aiModelsReqSeq[p] || 0) + 1;
    state.library.aiModelsReqSeq[p] = reqId;
    state.library.aiModelsCache[p] = {
      keySig: sig,
      models: (prev && prev.models) || [],
      loading: true,
      error: '',
      filter: '',
      expanded: false,
    };
    renderAiModelPicker();

    try {
      const reqBody = {
        provider: p,
        baseUrl: (d.baseUrl || '').trim(),
      };
      if ((d.apiKey || '').trim()) {
        reqBody.apiKey = d.apiKey.trim();
      }
      const res = await apiFetch('/api/library/ai/models', {
        method: 'POST',
        body: JSON.stringify(reqBody),
      });
      const data = await res.json().catch(() => ({}));
      if (reqId !== state.library.aiModelsReqSeq[p]) return;
      if (!res.ok) {
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      const models = Array.isArray(data.models) ? data.models : [];
      state.library.aiModelsCache[p] = {
        keySig: sig,
        models,
        loading: false,
        error: '',
        filter: '',
        expanded: false,
      };
      // Auto-select first returned model only when current model input is empty and provider is still active
      const curProv = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
      if (curProv === p && $('cfg-ai-model') && !$('cfg-ai-model').value.trim() && models.length) {
        $('cfg-ai-model').value = models[0].id;
        syncCurrentAiFormToDraft();
      }
    } catch (err) {
      if (reqId !== state.library.aiModelsReqSeq[p]) return;
      state.library.aiModelsCache[p] = {
        keySig: sig,
        models: [],
        loading: false,
        error: err.message || '拉取模型列表失败，请检查 API Key 或 Base URL。',
        filter: '',
        expanded: false,
      };
    } finally {
      if (reqId === state.library.aiModelsReqSeq[p]) {
        const curProv = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        const modalVisible = $('lib-sync-modal') && !$('lib-sync-modal').classList.contains('hidden');
        if (modalVisible && state.library.activeCfgTab === 'ai' && curProv === p) {
          renderAiModelPicker();
        }
      }
    }
  }

  async function openLibrarySyncModal(tab = 'steam') {
    const stEl = $('lib-sync-modal-status');
    stEl.textContent = '';
    stEl.className = 'backup-status';
    if (state.library.config) {
      populateSyncModal(state.library.config);
    }
    switchCfgTab(tab || 'steam');
    $('lib-sync-modal').classList.remove('hidden');
    try {
      const res = await apiFetch('/api/library/config');
      if (res.ok) {
        const data = await res.json();
        state.library.config = data.config;
        state.library.syncState = data.syncState || state.library.syncState;
        populateSyncModal(data.config);
      } else {
        populateSyncModal(state.library.config);
      }
    } catch (_) {
      populateSyncModal(state.library.config);
    }
  }

  function closeLibrarySyncModal() {
    $('lib-sync-modal').classList.add('hidden');
    state.library.aiProviderDrafts = null;
    ['gemini', 'openai'].forEach((p) => {
      state.library.aiModelsReqSeq[p] = (state.library.aiModelsReqSeq[p] || 0) + 1;
      const entry = state.library.aiModelsCache && state.library.aiModelsCache[p];
      if (entry && (entry.loading || entry.error || (entry.keySig || '').includes('|tmp:'))) {
        state.library.aiModelsCache[p] = null;
      }
    });
    if ($('cfg-ai-key')) $('cfg-ai-key').value = '';
    if ($('cfg-ai-clear-key')) $('cfg-ai-clear-key').checked = false;
  }

  function collectSyncConfigPayload() {
    const steamPayload = {
      enabled: $('cfg-steam-enabled').checked,
      autoSync: $('cfg-steam-autosync').checked,
      steamId: $('cfg-steam-id').value.trim(),
      syncAchievements: $('cfg-steam-achievements').checked,
      achievementLimit: Number($('cfg-steam-ach-limit').value) || 0,
      clearApiKey: $('cfg-steam-clear-key').checked,
    };
    const newSteamKey = $('cfg-steam-key').value.trim();
    if (newSteamKey) steamPayload.apiKey = newSteamKey;

    const ps5Payload = {
      enabled: $('cfg-ps5-enabled').checked,
      autoSync: $('cfg-ps5-autosync').checked,
      includePs4: $('cfg-ps5-ps4').checked,
      clearNpsso: $('cfg-ps5-clear-npsso').checked,
    };
    const newNpsso = $('cfg-ps5-npsso').value.trim();
    if (newNpsso) ps5Payload.npsso = newNpsso;

    const nsPayload = {
      enabled: $('cfg-ns-enabled').checked,
      autoSync: $('cfg-ns-autosync').checked,
      exophaseUsername: $('cfg-ns-username').value.trim(),
      exophasePlayerId: $('cfg-ns-playerid').value.trim(),
    };

    let aiPayload = null;
    if ($('cfg-ai-enabled')) {
      syncCurrentAiFormToDraft();
      const drafts = ensureAiProviderDrafts();
      const activeProv = $('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini';
      const buildProfilePayload = (prov) => {
        const d = drafts[prov] || {};
        const out = {
          model: (d.model || '').trim(),
          baseUrl: (d.baseUrl || '').trim(),
          clearApiKey: !!d.clearApiKey,
        };
        if (d.apiKey && d.apiKey.trim()) {
          out.apiKey = d.apiKey.trim();
        }
        return out;
      };
      aiPayload = {
        enabled: $('cfg-ai-enabled').checked,
        autoOnSync: $('cfg-ai-auto-on-sync').checked,
        autoTranslate: $('cfg-ai-auto-translate') ? $('cfg-ai-auto-translate').checked : true,
        provider: activeProv,
        profiles: {
          gemini: buildProfilePayload('gemini'),
          openai: buildProfilePayload('openai'),
        },
      };
    }

    return {
      autoSync: {
        enabled: $('cfg-autosync-enabled').checked,
        intervalHours: Number($('cfg-autosync-interval').value) || 6,
      },
      steam: steamPayload,
      ps5: ps5Payload,
      ns: nsPayload,
      ...(aiPayload ? { aiMatch: aiPayload } : {}),
    };
  }

  async function triggerAutoMatchGuides(fromModal = false) {
    const btn = $('btn-lib-auto-match');
    const stEl = fromModal ? $('lib-sync-modal-status') : null;
    if (btn) btn.disabled = true;
    if (stEl) {
      stEl.className = 'backup-status';
      stEl.textContent = '正在执行智能/AI 攻略自动关联...';
    } else {
      showLibraryBanner('正在扫描游戏库与站内攻略进行自动关联...');
    }
    try {
      const res = await apiFetch('/api/library/auto-match', {
        method: 'POST',
        body: JSON.stringify({ psLocale: state.library.psPlus.locale || 'zh-hans-hk' }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || '自动关联失败');
      if (data.snapshot) applyLibrarySnapshot(data.snapshot);
      renderLibraryView();
      const r = data.result || {};
      const msg = r.message || '自动关联完成。';
      const hasErr = !!r.aiError;
      if (stEl) {
        stEl.className = 'backup-status' + (hasErr ? ' is-error' : '');
        stEl.textContent = msg;
      }
      showLibraryBanner(msg, hasErr);
    } catch (err) {
      if (stEl) {
        stEl.className = 'backup-status is-error';
        stEl.textContent = `自动关联失败：${err.message}`;
      } else {
        showLibraryBanner(`自动关联失败：${err.message}`, true);
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function triggerLocalizeTitles(fromModal = false) {
    const btn = $('btn-lib-localize-titles');
    const stEl = fromModal ? $('lib-sync-modal-status') : null;
    const targetPlat = fromModal ? 'all' : (state.library.platformFilter || 'all');
    const platLabel = { all: '游戏库', ns: 'NS', ps5: 'PS5', steam: 'Steam' }[targetPlat] || targetPlat;
    if (btn) btn.disabled = true;
    const waitMsg = `正在使用 AI 将 ${platLabel} 外语游戏名规范为官方中文...`;
    if (stEl) {
      stEl.className = 'backup-status';
      stEl.textContent = waitMsg;
    } else {
      showLibraryBanner(waitMsg);
    }
    try {
      const res = await apiFetch('/api/library/localize-titles', {
        method: 'POST',
        body: JSON.stringify({ platform: targetPlat, limit: 70, psLocale: state.library.psPlus.locale || 'zh-hans-hk' }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'AI 中文译名失败');
      if (data.snapshot) applyLibrarySnapshot(data.snapshot);
      renderLibraryView();
      const msg = (data.result && data.result.message) || 'AI 中文译名完成。';
      if (stEl) {
        stEl.className = 'backup-status';
        stEl.textContent = msg;
      }
      showLibraryBanner(msg, false);
    } catch (err) {
      if (stEl) {
        stEl.className = 'backup-status is-error';
        stEl.textContent = `译名失败：${err.message}`;
      } else {
        showLibraryBanner(`译名失败：${err.message}`, true);
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function saveSyncConfig(andSyncProvider = null) {
    const stEl = $('lib-sync-modal-status');
    stEl.className = 'backup-status';
    stEl.textContent = andSyncProvider ? '正在保存配置并连接同步...' : '正在保存配置...';
    const payload = collectSyncConfigPayload();
    if (andSyncProvider && payload[andSyncProvider]) {
      payload[andSyncProvider].enabled = true;
    }
    try {
      const res = await apiFetch('/api/library/config', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || '保存失败');
      state.library.config = data.config;
      state.library.syncState = data.syncState || state.library.syncState;
      populateSyncModal(data.config);
      renderProvidersStrip();

      if (andSyncProvider) {
        const sres = await apiFetch('/api/library/sync', {
          method: 'POST',
          body: JSON.stringify({
            providers: [andSyncProvider],
            psLocale: state.library.psPlus.locale || 'zh-hans-hk',
          }),
        });
        const sdata = await sres.json();
        if (!sres.ok) throw new Error(sdata.error || '同步失败');
        state.library.psLangSyncRequested.clear();
        if (sdata.snapshot) {
          applyLibrarySnapshot(sdata.snapshot);
          populateSyncModal(sdata.snapshot.config);
          renderLibraryView();
        }
        const r = (sdata.results || {})[andSyncProvider];
        if (r && r.ok) {
          stEl.textContent = r.message;
          showLibraryBanner(r.message, false);
        } else {
          stEl.className = 'backup-status is-error';
          stEl.textContent = (r && r.error) || '同步失败';
        }
      } else {
        stEl.textContent = '配置已安全保存。';
      }
    } catch (err) {
      stEl.className = 'backup-status is-error';
      stEl.textContent = `操作失败：${err.message}`;
    }
  }

  function bindLibraryEvents() {
    if ($('nav-guides')) {
      $('nav-guides').addEventListener('click', () => {
        window.location.hash = '';
        renderHome();
      });
    }
    if ($('nav-library')) {
      $('nav-library').addEventListener('click', () => openLibrary());
    }
    if ($('btn-lib-sync-all')) {
      $('btn-lib-sync-all').addEventListener('click', () => triggerLibrarySync(null));
    }
    if ($('btn-lib-add-ps5')) {
      $('btn-lib-add-ps5').addEventListener('click', () => openLibraryGameModal({ presetPlatform: 'ps5' }));
    }
    if ($('btn-lib-add-ns')) {
      $('btn-lib-add-ns').addEventListener('click', () => openLibraryGameModal({ presetPlatform: 'ns' }));
    }
    if ($('btn-lib-auto-match')) {
      $('btn-lib-auto-match').addEventListener('click', () => triggerAutoMatchGuides(false));
    }
    if ($('btn-lib-localize-titles')) {
      $('btn-lib-localize-titles').addEventListener('click', () => triggerLocalizeTitles(false));
    }
    if ($('btn-lib-settings')) {
      $('btn-lib-settings').addEventListener('click', () => openLibrarySyncModal('steam'));
    }
    if ($('lib-search')) {
      $('lib-search').addEventListener('input', (e) => {
        state.library.search = e.target.value;
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryGrid();
      });
    }
    if ($('lib-status-filter')) {
      $('lib-status-filter').addEventListener('change', (e) => {
        state.library.statusFilter = e.target.value;
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryGrid();
      });
    }
    if ($('lib-source-filter')) {
      $('lib-source-filter').addEventListener('change', (e) => {
        state.library.sourceFilter = e.target.value;
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryGrid();
      });
    }
    if ($('lib-sort')) {
      $('lib-sort').addEventListener('change', (e) => {
        state.library.sort = e.target.value;
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryGrid();
      });
    }
    if ($('btn-lib-view-grid')) {
      $('btn-lib-view-grid').addEventListener('click', () => {
        if (state.library.viewMode === 'grid') return;
        state.library.viewMode = 'grid';
        state.library.visibleLimit = state.library.pageSize;
        localStorage.setItem('guide_lib_view', 'grid');
        renderLibraryPlatformTabs();
        renderLibraryGrid();
      });
    }
    if ($('btn-lib-view-compact')) {
      $('btn-lib-view-compact').addEventListener('click', () => {
        if (state.library.viewMode === 'compact') return;
        state.library.viewMode = 'compact';
        localStorage.setItem('guide_lib_view', 'compact');
        renderLibraryPlatformTabs();
        renderLibraryGrid();
      });
    }
    if ($('btn-lib-toggle-hidden')) {
      $('btn-lib-toggle-hidden').addEventListener('click', () => {
        state.library.showHidden = !state.library.showHidden;
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryPlatformTabs();
        renderLibraryGrid();
      });
    }

    if ($('btn-lib-detail-back')) {
      $('btn-lib-detail-back').addEventListener('click', () => openLibrary());
    }
    if ($('btn-lib-detail-refresh')) {
      $('btn-lib-detail-refresh').addEventListener('click', () => {
        if (state.library.detailGameId) openLibraryDetail(state.library.detailGameId, true);
      });
    }
    if ($('btn-lib-detail-edit')) {
      $('btn-lib-detail-edit').addEventListener('click', () => {
        if (state.library.detailGame) openLibraryGameModal({ game: state.library.detailGame });
      });
    }

    // Manual add/edit modal events
    if ($('lib-field-platform')) {
      $('lib-field-platform').addEventListener('change', (e) => {
        if ($('lib-field-id').value) return;
        const pMeta = LIB_PLATFORMS[e.target.value];
        if (pMeta) {
          $('lib-field-subplatform').value = pMeta.defaultSub;
          $('lib-field-ownership').value = pMeta.defaultOwnership;
        }
      });
    }
    if ($('lib-game-modal-close')) $('lib-game-modal-close').addEventListener('click', closeLibraryGameModal);
    if ($('btn-lib-game-cancel')) $('btn-lib-game-cancel').addEventListener('click', closeLibraryGameModal);
    if ($('lib-game-modal')) {
      $('lib-game-modal').addEventListener('click', (e) => {
        if (e.target === $('lib-game-modal')) closeLibraryGameModal();
      });
    }
    if ($('lib-game-form')) {
      $('lib-game-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const id = $('lib-field-id').value.trim();
        const hoursRaw = $('lib-field-hours').value.trim();
        const initialHours = $('lib-field-hours').dataset.initialHours || '';
        const payload = {
          platform: $('lib-field-platform').value,
          subPlatform: $('lib-field-subplatform').value.trim(),
          title: $('lib-field-title').value.trim(),
          ownership: $('lib-field-ownership').value,
          status: $('lib-field-status').value,
          guideId: $('lib-field-guide').value,
          coverUrl: $('lib-field-cover').value.trim(),
          powerpyxUrl: $('lib-field-powerpyx') ? $('lib-field-powerpyx').value.trim() : '',
          notes: $('lib-field-notes').value.trim(),
          psLocale: state.library.psPlus.locale || 'zh-hans-hk',
        };
        if (!id) {
          const cid = $('lib-field-psn-concept') ? $('lib-field-psn-concept').value.trim() : '';
          const pid = $('lib-field-psn-product') ? $('lib-field-psn-product').value.trim() : '';
          if (cid) payload.psnConceptId = cid;
          if (pid) payload.psnProductId = pid;
        }
        if (!id || hoursRaw !== initialHours) {
          payload.playtimeHours = hoursRaw === '' ? 0 : Number(hoursRaw);
        }
        const stEl = $('lib-game-form-status');
        stEl.className = 'backup-status';
        stEl.textContent = '正在保存...';
        try {
          const url = id ? `/api/library/games/${encodeURIComponent(id)}` : '/api/library/games';
          const method = id ? 'PATCH' : 'POST';
          const res = await apiFetch(url, { method, body: JSON.stringify(payload) });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || '保存失败');
          if (id) {
            const idx = state.library.games.findIndex((g) => g.id === id);
            if (idx >= 0) state.library.games[idx] = data.game;
            if (state.library.detailGameId === id) {
              const ppxChanged = (state.library.detailGame && state.library.detailGame.powerpyxUrl) !== data.game.powerpyxUrl;
              state.library.detailGame = data.game;
              renderLibraryDetailHero();
              if (ppxChanged) {
                loadLibraryDetailDossier(id, true, false);
              } else {
                renderLibraryDetailDossier();
              }
            }
          } else {
            state.library.games.unshift(data.game);
            if (data.game && data.game.platform === 'ps5') {
              const curLoc = state.library.psPlus.locale || 'zh-hans-hk';
              if (state.library.psLangSync && state.library.psLangSync.locale === curLoc) {
                state.library.psLangSync.total = (Number(state.library.psLangSync.total) || 0) + 1;
                if (data.game.languages) {
                  state.library.psLangSync.cached = (Number(state.library.psLangSync.cached) || 0) + 1;
                  if (data.game.languages.known) {
                    state.library.psLangSync.matched = (Number(state.library.psLangSync.matched) || 0) + 1;
                  }
                }
              }
              if (!data.game.languages && !state.isOffline) {
                startPsLibraryLanguageSync(curLoc, { manual: true, gameIds: [data.game.id] });
              }
            }
          }
          recomputeLocalLibraryStats();
          renderLibraryView();
          closeLibraryGameModal();
          showLibraryBanner(id ? `已更新「${data.game.title}」。` : `已手动补录「${data.game.title}」。`);
        } catch (err) {
          stEl.className = 'backup-status is-error';
          stEl.textContent = `保存失败：${err.message}`;
        }
      });
    }
    if ($('btn-lib-game-delete')) {
      $('btn-lib-game-delete').addEventListener('click', async () => {
        const id = $('lib-field-id').value.trim();
        const src = $('lib-field-source').value;
        if (!id) return;
        const target = state.library.games.find((g) => g.id === id);
        const isManual = src === 'manual';
        const isHard = isManual || (target && target.hidden);
        const confirmMsg = isManual
          ? '确认永久删除这条手动补录的游戏吗？'
          : (target && target.hidden
              ? '确认彻底删除这条记录吗？（下次同步若平台仍返回会再次出现）'
              : '确认隐藏这款同步游戏吗？隐藏后下次同步也不会再显示，可在「已隐藏」列表中随时恢复。');
        if (!window.confirm(confirmMsg)) return;
        try {
          const res = await apiFetch(`/api/library/games/${encodeURIComponent(id)}${isHard ? '?hard=1' : ''}`, {
            method: 'DELETE',
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || '操作失败');
          if (data.action === 'deleted') {
            state.library.games = state.library.games.filter((g) => g.id !== id);
            if (state.library.detailGameId === id) {
              closeLibraryGameModal();
              openLibrary();
              return;
            }
          } else if (target) {
            target.hidden = true;
            if (state.library.detailGameId === id) {
              state.library.detailGame = target;
              renderLibraryDetailHero();
            }
          }
          recomputeLocalLibraryStats();
          renderLibraryView();
          closeLibraryGameModal();
        } catch (err) {
          const stEl = $('lib-game-form-status');
          stEl.className = 'backup-status is-error';
          stEl.textContent = `操作失败：${err.message}`;
        }
      });
    }
    if ($('btn-lib-game-unhide')) {
      $('btn-lib-game-unhide').addEventListener('click', async () => {
        const id = $('lib-field-id').value.trim();
        if (!id) return;
        try {
          const res = await apiFetch(`/api/library/games/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            body: JSON.stringify({ hidden: false, psLocale: state.library.psPlus.locale || 'zh-hans-hk' }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || '操作失败');
          const idx = state.library.games.findIndex((g) => g.id === id);
          if (idx >= 0) state.library.games[idx] = data.game;
          recomputeLocalLibraryStats();
          renderLibraryView();
          closeLibraryGameModal();
        } catch (err) {
          const stEl = $('lib-game-form-status');
          stEl.className = 'backup-status is-error';
          stEl.textContent = `恢复失败：${err.message}`;
        }
      });
    }

    // Sync settings modal events
    document.querySelectorAll('[data-cfg-tab]').forEach((btn) => {
      btn.addEventListener('click', () => switchCfgTab(btn.getAttribute('data-cfg-tab')));
    });
    document.querySelectorAll('[data-save-sync]').forEach((btn) => {
      btn.addEventListener('click', () => saveSyncConfig(btn.getAttribute('data-save-sync')));
    });
    document.querySelectorAll('[data-ai-provider]').forEach((btn) => {
      btn.addEventListener('click', () => setAiProviderPill(btn.getAttribute('data-ai-provider'), true));
    });
    if ($('cfg-ai-key') && $('cfg-ai-enabled')) {
      $('cfg-ai-key').addEventListener('input', () => {
        const p = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        const d = ensureAiProviderDrafts()[p];
        if (d) d.keyRev = (Number(d.keyRev) || 0) + 1;
        if ($('cfg-ai-key').value.trim()) {
          $('cfg-ai-enabled').checked = true;
          if ($('cfg-ai-clear-key')) $('cfg-ai-clear-key').checked = false;
        }
        syncCurrentAiFormToDraft();
        if (!hasUsableAiKeyInDraft(d)) {
          state.library.aiModelsReqSeq[p] = (state.library.aiModelsReqSeq[p] || 0) + 1;
          state.library.aiModelsCache[p] = null;
          renderAiModelPicker();
        }
      });
      $('cfg-ai-key').addEventListener('blur', () => {
        syncCurrentAiFormToDraft();
        const p = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        const d = ensureAiProviderDrafts()[p];
        if (hasUsableAiKeyInDraft(d)) {
          maybeAutoFetchAiModels(p);
        }
      });
    }
    if ($('cfg-ai-baseurl')) {
      $('cfg-ai-baseurl').addEventListener('blur', () => {
        syncCurrentAiFormToDraft();
        const p = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        maybeAutoFetchAiModels(p);
      });
    }
    if ($('cfg-ai-model')) {
      $('cfg-ai-model').addEventListener('input', () => {
        syncCurrentAiFormToDraft();
        const p = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        const cache = state.library.aiModelsCache && state.library.aiModelsCache[p];
        if (cache && Array.isArray(cache.models) && cache.models.length) {
          renderAiModelPickerChipsOnly(p, cache);
        }
      });
    }
    if ($('btn-cfg-ai-fetch-models')) {
      $('btn-cfg-ai-fetch-models').addEventListener('click', () => {
        const p = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        fetchAiModels(p, { force: true, silent: false });
      });
    }
    if ($('cfg-ai-clear-key') && $('cfg-ai-key')) {
      $('cfg-ai-clear-key').addEventListener('change', () => {
        const p = $('cfg-ai-provider') ? ($('cfg-ai-provider').value === 'openai' ? 'openai' : 'gemini') : 'gemini';
        if ($('cfg-ai-clear-key').checked) {
          $('cfg-ai-key').value = '';
        }
        syncCurrentAiFormToDraft();
        const d = ensureAiProviderDrafts()[p];
        if (!hasUsableAiKeyInDraft(d)) {
          state.library.aiModelsReqSeq[p] = (state.library.aiModelsReqSeq[p] || 0) + 1;
          state.library.aiModelsCache[p] = null;
          renderAiModelPicker();
        }
      });
    }
    if ($('btn-save-and-automatch')) {
      $('btn-save-and-automatch').addEventListener('click', async () => {
        await saveSyncConfig(null);
        await triggerAutoMatchGuides(true);
      });
    }
    if ($('btn-save-and-localize')) {
      $('btn-save-and-localize').addEventListener('click', async () => {
        await saveSyncConfig(null);
        await triggerLocalizeTitles(true);
      });
    }
    if ($('btn-lib-cfg-save')) $('btn-lib-cfg-save').addEventListener('click', () => saveSyncConfig(null));
    if ($('btn-lib-cfg-cancel')) $('btn-lib-cfg-cancel').addEventListener('click', closeLibrarySyncModal);
    if ($('lib-sync-modal-close')) $('lib-sync-modal-close').addEventListener('click', closeLibrarySyncModal);
    if ($('lib-sync-modal')) {
      $('lib-sync-modal').addEventListener('click', (e) => {
        if (e.target === $('lib-sync-modal')) closeLibrarySyncModal();
      });
    }
    if ($('btn-import-exo-json')) {
      $('btn-import-exo-json').addEventListener('click', async () => {
        const rawText = $('cfg-ns-json-paste').value.trim();
        const stEl = $('lib-sync-modal-status');
        if (!rawText) {
          stEl.className = 'backup-status is-error';
          stEl.textContent = '请先粘贴 Exophase 接口返回的 JSON 内容。';
          return;
        }
        stEl.className = 'backup-status';
        stEl.textContent = '正在解析并导入 NS 游戏记录...';
        try {
          const res = await apiFetch('/api/library/import/exophase', {
            method: 'POST',
            body: JSON.stringify({ rawText, psLocale: state.library.psPlus.locale || 'zh-hans-hk' }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || '导入失败');
          if (data.snapshot) {
            applyLibrarySnapshot(data.snapshot);
            renderLibraryView();
          }
          $('cfg-ns-json-paste').value = '';
          stEl.textContent = (data.result && data.result.message) || '导入成功。';
          showLibraryBanner(stEl.textContent, false);
        } catch (err) {
          stEl.className = 'backup-status is-error';
          stEl.textContent = `导入失败：${err.message}`;
        }
      });
    }
  }

  // =========================================================================
  // Offline Walkthrough Pack Manager (iPhone / iPad PWA Airplane Mode)
  // =========================================================================

  function collectShellOfflineItems() {
    const items = [];
    const seen = new Set();
    const add = (url, key = null) => {
      if (!url) return;
      const clean = String(url).trim();
      const cacheKey = key || clean;
      if (!clean || seen.has(cacheKey)) return;
      seen.add(cacheKey);
      items.push({ url: clean, key: cacheKey, label: clean });
    };
    add('/', '/');
    document.querySelectorAll('link[rel="stylesheet"]').forEach((lnk) => add(lnk.getAttribute('href')));
    const aiScript = document.querySelector('script[src*="/static/ai.js"]');
    if (aiScript) add(aiScript.getAttribute('src'));
    const dosScript = document.querySelector('script[src*="/static/dossier.js"]');
    if (dosScript) add(dosScript.getAttribute('src'));
    const jsScript = document.querySelector('script[src*="/static/app.js"]');
    if (jsScript) add(jsScript.getAttribute('src'));
    const heroImg = document.querySelector('.hero-art-img');
    if (heroImg) add(heroImg.getAttribute('src'));
    const touchIcon = document.querySelector('link[rel="apple-touch-icon"]');
    if (touchIcon) add(touchIcon.getAttribute('href'));
    add('/static/icon-192.png');
    add('/manifest.webmanifest', '/manifest.webmanifest');
    add('/api/bootstrap', '/api/bootstrap');
    return items;
  }

  function collectGameOfflineItems(game) {
    const items = [];
    const seen = new Set();
    const add = (url, key = null) => {
      if (!url) return;
      const clean = String(url).trim();
      const cacheKey = key || clean;
      if (!clean || seen.has(cacheKey)) return;
      seen.add(cacheKey);
      items.push({ url: clean, key: cacheKey });
    };
    const coverUrl = getGameCoverUrl(game);
    if (coverUrl) add(coverUrl);
    if (game.meta && game.meta.dossier) {
      const dosPath = `/api/games/${encodeURIComponent(game.id)}/dossier`;
      add(dosPath, dosPath);
    }
    let mapCount = 0;
    if (game.dossierInfo && Array.isArray(game.dossierInfo.media)) {
      game.dossierInfo.media.forEach((m) => {
        if (m && m.file) add(mediaAssetUrl(game.id, m));
      });
    }
    (game.publishedStages || []).forEach((st) => {
      const stagePath = `/api/games/${encodeURIComponent(game.id)}/stages/${encodeURIComponent(st.id)}`;
      add(stagePath, stagePath);
      (st.maps || []).forEach((m) => {
        if (m && m.file) {
          add(mapAssetUrl(game.id, m));
          mapCount++;
        }
      });
      (st.floorMaps || []).forEach((fm) => {
        if (fm && fm.file) {
          add(mediaAssetUrl(game.id, fm));
          mapCount++;
        }
      });
    });
    return { items, mapCount };
  }

  async function cacheGamesOffline(targetGames) {
    if (state.offlineBusy) return;
    if (!('caches' in window)) {
      const stEl = $('offline-status');
      if (stEl) {
        stEl.className = 'backup-status is-error';
        stEl.textContent = '当前浏览器不支持离线缓存（请避免使用无痕/隐私浏览模式，建议使用 Safari 正常模式并添加到主屏幕）。';
      }
      return;
    }
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      const stEl = $('offline-status');
      if (stEl) {
        stEl.className = 'backup-status is-error';
        stEl.textContent = '当前处于离线状态，请恢复网络后再下载或更新离线包。';
      }
      return;
    }
    const list = (targetGames || []).filter(Boolean);
    if (!list.length) return;

    state.offlineBusy = true;
    const progWrap = $('offline-progress-wrap');
    const progText = $('offline-progress-text');
    const progPct = $('offline-progress-pct');
    const progBar = $('offline-progress-bar');
    const stEl = $('offline-status');
    const cacheAllBtn = $('btn-offline-cache-all');
    if (cacheAllBtn) cacheAllBtn.disabled = true;
    if (stEl) {
      stEl.className = 'backup-status';
      stEl.textContent = '正在准备离线环境与资源清单...';
    }
    if (progWrap) progWrap.classList.remove('hidden');

    try {
      await ensureServiceWorker();
      const cache = await caches.open(OFFLINE_CACHE_NAME);
      const shellItems = collectShellOfflineItems();
      const gamePacks = list.map((g) => ({ game: g, ...collectGameOfflineItems(g) }));
      const totalFiles = shellItems.length + gamePacks.reduce((s, p) => s + p.items.length, 0);
      let doneFiles = 0;

      const updateProg = (label) => {
        const pct = totalFiles ? Math.min(100, Math.round((doneFiles / totalFiles) * 100)) : 100;
        if (progText) progText.textContent = label;
        if (progPct) progPct.textContent = `${pct}%`;
        if (progBar) progBar.style.width = `${pct}%`;
      };

      const fetchAndStore = async (item) => {
        const resp = await fetch(item.url, { credentials: 'same-origin', cache: 'no-cache' });
        if (resp.status === 401 || resp.redirected) {
          throw new Error('登录状态已失效，请刷新重新登录后再缓存离线包。');
        }
        if (!resp.ok) {
          throw new Error(`资源下载失败 (${resp.status}): ${item.url}`);
        }
        const buf = await resp.arrayBuffer();
        const headers = new Headers();
        const ct = resp.headers.get('content-type');
        if (ct) headers.set('Content-Type', ct);
        const etag = resp.headers.get('etag');
        if (etag) headers.set('ETag', etag);
        const cleanResp = new Response(buf, { status: 200, statusText: 'OK', headers });
        await cache.put(item.key, cleanResp);
        return buf.byteLength;
      };

      const meta = getOfflineMeta();
      let shellBytes = 0;
      for (const item of shellItems) {
        updateProg(`正在缓存应用外壳与书架 (${doneFiles + 1}/${totalFiles})...`);
        shellBytes += await fetchAndStore(item);
        doneFiles++;
      }
      meta.shellCachedAt = Date.now();
      meta.shellBytes = shellBytes;

      for (const pack of gamePacks) {
        const g = pack.game;
        let gBytes = 0;
        const gName = shortGameTitle(g.meta.title);
        for (const item of pack.items) {
          updateProg(`正在缓存《${gName}》阶段与路线图 (${doneFiles + 1}/${totalFiles})...`);
          gBytes += await fetchAndStore(item);
          doneFiles++;
        }
        meta.games[g.id] = {
          cachedAt: Date.now(),
          stageIds: (g.publishedStages || []).map((s) => s.id),
          mapCount: pack.mapCount,
          fingerprint: computeGameOfflineFingerprint(g),
          bytes: gBytes,
        };
      }

      saveOfflineMeta(meta);
      await reportMobileOfflineStatus(true, getLocalCachedGameIds());
      saveBootstrapSnapshotLocal();
      updateProg(`全部 ${totalFiles} 项资源缓存完成！`);
      if (stEl) {
        stEl.className = 'backup-status';
        stEl.textContent = `离线包已就绪！共缓存 ${list.length} 部攻略的全部阶段图文与高清路线图（总计 ${formatBytesShort(getOfflineReadyCounts().bytes)}），飞机上断网即可直接阅读和打勾。`;
      }
      refreshSyncPill();
      renderHomeHeroMeta();
      renderHomeCards();
      if (state.currentGameId) renderSidebar();
    } catch (err) {
      if (stEl) {
        stEl.className = 'backup-status is-error';
        stEl.textContent = `离线缓存失败：${err.message || '请检查网络连接'}`;
      }
    } finally {
      state.offlineBusy = false;
      if (cacheAllBtn) cacheAllBtn.disabled = false;
      renderOfflineModal();
    }
  }

  async function clearAllOfflineData(keepOutbox = true) {
    try {
      if ('caches' in window) {
        const keys = await caches.keys();
        await Promise.all(keys.filter((k) => k.startsWith('guide-offline-')).map((k) => caches.delete(k)));
      }
      if ('serviceWorker' in navigator && navigator.serviceWorker.controller) {
        navigator.serviceWorker.controller.postMessage({ type: 'CLEAR_OFFLINE_CACHE' });
      }
    } catch (_) {}
    try {
      localStorage.removeItem(LS_OFFLINE_META);
      localStorage.removeItem(LS_BOOTSTRAP_CACHE);
      if (!keepOutbox) localStorage.removeItem(LS_OUTBOX);
    } catch (_) {}
    await reportMobileOfflineStatus(false, []);
    refreshSyncPill();
    renderHomeHeroMeta();
    renderHomeCards();
    if (state.currentGameId) renderSidebar();
  }

  function renderOfflineModal(focusGameId = null) {
    const summaryEl = $('offline-summary-box');
    const listEl = $('offline-games-list');
    const flushBtn = $('btn-offline-flush');
    const badgeEl = $('offline-mode-badge');
    const counts = getOfflineReadyCounts();
    const pending = getTotalPendingCount();
    const isStandalone = window.matchMedia && window.matchMedia('(display-mode: standalone)').matches
      || window.navigator.standalone === true;

    if (badgeEl) {
      badgeEl.textContent = isStandalone
        ? '独立应用模式 · iOS 离线持久化已生效'
        : (state.isOffline ? '当前处于飞行/离线模式' : '建议添加到主屏幕防系统清缓存');
    }

    if (summaryEl) {
      summaryEl.innerHTML = `
        <div class="offline-stat-tile${counts.ready > 0 ? ' is-ok' : ''}">
          <span>已就绪离线手札</span>
          <strong>${counts.ready} / ${counts.total} 部</strong>
        </div>
        <div class="offline-stat-tile">
          <span>离线包占用空间</span>
          <strong>${escapeHtml(formatBytesShort(counts.bytes))}</strong>
        </div>
        <div class="offline-stat-tile${pending > 0 ? ' is-warn' : ' is-ok'}">
          <span>待补传云端进度</span>
          <strong>${pending} 项</strong>
        </div>
      `;
    }

    if (flushBtn) {
      flushBtn.classList.toggle('hidden', pending === 0);
      flushBtn.disabled = state.offlineFlushing || state.isOffline;
    }

    if (listEl) {
      const games = state.games || [];
      const suppressOffStale = shouldSuppressOfflineStale();
      listEl.innerHTML = games.map((g) => {
        const st = getGameOfflineStatus(g);
        const showStale = st.status === 'stale' && !suppressOffStale;
        const mapsTotal = (g.publishedStages || []).reduce((sum, s) => sum + ((s.maps || []).length), 0);
        const badgeCls = st.status === 'ready' ? 'offline-badge is-ready' : (showStale ? 'offline-badge is-stale' : 'offline-badge');
        const badgeTxt = st.status === 'ready'
          ? '✓ 已离线就绪'
          : (showStale ? '有新内容可更新' : (st.status === 'stale' ? '已缓存' : '未缓存'));
        const detailMeta = st.entry
          ? `${(g.publishedStages || []).length} 阶段 · ${mapsTotal} 张路线图 · ${formatBytesShort(st.entry.bytes)} · 缓存于 ${formatRelativeTime(st.entry.cachedAt)}`
          : `${(g.publishedStages || []).length} 阶段 · ${mapsTotal} 张高清 WebP 路线图`;
        const btnLabel = st.status === 'ready' ? '重新缓存' : (showStale ? '更新离线包' : (st.status === 'stale' ? '重新缓存' : '下载离线包'));
        const primaryBtnCls = (st.status === 'none' || showStale) ? ' mini-btn-primary' : '';
        const isFocus = focusGameId && focusGameId === g.id;
        return `
          <div class="offline-game-row"${isFocus ? ' style="border-color:var(--primary);"' : ''}>
            <div class="offline-game-info">
              <div class="offline-game-title-row">
                <span class="offline-game-title">${escapeHtml(g.meta.title)}</span>
                <span class="${badgeCls}">${badgeTxt}</span>
              </div>
              <span class="offline-game-meta">${escapeHtml(detailMeta)}</span>
            </div>
            <button type="button" class="mini-btn${primaryBtnCls}" data-cache-game="${escapeHtml(g.id)}"${state.offlineBusy ? ' disabled' : ''}>${btnLabel}</button>
          </div>
        `;
      }).join('');

      listEl.querySelectorAll('[data-cache-game]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const gid = btn.getAttribute('data-cache-game');
          const g = getGame(gid);
          if (g) cacheGamesOffline([g]);
        });
      });
    }
  }

  function openOfflineModal(focusGameId = null) {
    const stEl = $('offline-status');
    const progWrap = $('offline-progress-wrap');
    if (stEl) {
      stEl.textContent = '';
      stEl.className = 'backup-status';
    }
    if (progWrap && !state.offlineBusy) progWrap.classList.add('hidden');
    renderOfflineModal(focusGameId);
    $('offline-modal').classList.remove('hidden');
  }

  function closeOfflineModal() {
    $('offline-modal').classList.add('hidden');
  }

  async function bootstrap() {
    initTheme();
    bindLibraryEvents();
    ensureServiceWorker();

    let data = null;
    try {
      const res = await apiFetch('/api/bootstrap');
      if (res.ok) {
        state.isOffline = res.headers.get('X-Offline-Cache') === '1'
          || (typeof navigator !== 'undefined' && navigator.onLine === false);
        data = await res.json();
      } else {
        throw new Error('bootstrap_failed');
      }
    } catch (err) {
      if (err && err.message === 'unauthorized') return;
      state.isOffline = true;
      data = readJsonLS(LS_BOOTSTRAP_CACHE, null);
    }

    if (!data || !Array.isArray(data.games)) {
      refreshSyncPill();
      $('games-grid').innerHTML = '<div class="shelf-empty">当前处于离线状态且本机尚未缓存离线包，请连接网络后刷新页面并点击「离线手札包」一键缓存。</div>';
      return;
    }

    state.games = data.games || [];
    state.mobileOffline = (data.mobileOffline && typeof data.mobileOffline === 'object')
      ? data.mobileOffline
      : { hasDownloaded: false, deviceCount: 0, gameIds: [], updatedAt: 0 };
    state.games.forEach((g) => applyOfflineOverlay(g));
    saveBootstrapSnapshotLocal();
    state.librarySummary = data.librarySummary || null;
    if (state.librarySummary && state.librarySummary.stats) {
      updateLibraryNavBadge(state.librarySummary.stats.total);
    }
    refreshSyncPill();

    if (!state.isOffline && isMobileClient()) {
      const cachedIds = getLocalCachedGameIds();
      let reportedRaw = null;
      try { reportedRaw = localStorage.getItem(LS_MOBILE_OFFLINE_REPORTED); } catch (_) {}
      if (cachedIds.length > 0) {
        const cachedSig = JSON.stringify(cachedIds);
        if (!hasMobileOfflinePack() || reportedRaw !== cachedSig) {
          reportMobileOfflineStatus(true, cachedIds);
        }
      } else if (reportedRaw) {
        reportMobileOfflineStatus(false, []);
      }
    }

    if (!state.isOffline && hasPendingOutbox()) {
      flushAllOfflineOutboxes();
    }

    if (window.location.hash === '#/library') {
      await openLibrary();
      return;
    }
    const libDetailMatch = window.location.hash.match(/^#\/library\/(.+)$/);
    if (libDetailMatch) {
      await openLibraryDetail(decodeURIComponent(libDetailMatch[1]));
      return;
    }
    const dossierHash = window.location.hash.match(/^#\/([a-z0-9_-]+)\/dossier(?:\/([a-z0-9_-]+))?$/);
    if (dossierHash && getGame(dossierHash[1])) {
      await openGame(dossierHash[1], null, dossierHash[2] || 'systems');
      return;
    }
    const hashMatch = window.location.hash.match(/^#\/([a-z0-9_-]+)\/([a-zA-Z0-9_-]+)$/);
    if (hashMatch && getGame(hashMatch[1])) {
      await openGame(hashMatch[1], hashMatch[2]);
    } else {
      renderHome();
    }
  }

  // Global UI events
  const shelfSearchInput = $('shelf-search');
  if (shelfSearchInput) {
    let shelfComposing = false;
    const applyShelfSearch = () => {
      const wasActive = hasActiveHomeFilters();
      state.homeSearch = shelfSearchInput.value;
      const clr = $('btn-shelf-search-clear');
      if (clr) clr.classList.toggle('hidden', !String(state.homeSearch || '').trim());
      if (wasActive !== hasActiveHomeFilters()) renderHomeFilters();
      renderHomeCards();
    };
    shelfSearchInput.addEventListener('compositionstart', () => { shelfComposing = true; });
    shelfSearchInput.addEventListener('compositionend', () => {
      shelfComposing = false;
      applyShelfSearch();
    });
    shelfSearchInput.addEventListener('input', () => {
      if (!shelfComposing) applyShelfSearch();
    });
  }
  const shelfSearchClear = $('btn-shelf-search-clear');
  if (shelfSearchClear) {
    shelfSearchClear.addEventListener('click', () => {
      state.homeSearch = '';
      if (shelfSearchInput) {
        shelfSearchInput.value = '';
        shelfSearchInput.focus();
      }
      shelfSearchClear.classList.add('hidden');
      renderHomeFilters();
      renderHomeCards();
    });
  }
  $('btn-home').addEventListener('click', () => {
    window.location.hash = '';
    renderHome();
  });
  $('btn-back-home').addEventListener('click', () => {
    closeDrawer();
    window.location.hash = '';
    renderHome();
  });
  $('btn-drawer').addEventListener('click', openDrawer);
  $('btn-close-drawer').addEventListener('click', closeDrawer);
  $('drawer-backdrop').addEventListener('click', closeDrawer);
  $('btn-theme').addEventListener('click', toggleTheme);

  $('btn-logout').addEventListener('click', async () => {
    const pending = getTotalPendingCount();
    if (pending > 0 && !window.confirm(`还有 ${pending} 项离线勾选尚未同步到云端，退出登录将清空本机离线数据，确认退出吗？`)) {
      return;
    }
    await clearAllOfflineData(false);
    await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' }).catch(() => {});
    window.location.replace('/login');
  });

  if ($('sync-pill')) {
    $('sync-pill').addEventListener('click', () => openOfflineModal(state.currentGameId));
  }
  if ($('offline-close')) $('offline-close').addEventListener('click', closeOfflineModal);
  if ($('btn-offline-close-foot')) $('btn-offline-close-foot').addEventListener('click', closeOfflineModal);
  if ($('offline-modal')) {
    $('offline-modal').addEventListener('click', (e) => {
      if (e.target === $('offline-modal')) closeOfflineModal();
    });
  }
  if ($('btn-offline-cache-all')) {
    $('btn-offline-cache-all').addEventListener('click', () => cacheGamesOffline(state.games));
  }
  if ($('btn-offline-flush')) {
    $('btn-offline-flush').addEventListener('click', async () => {
      const ok = await flushAllOfflineOutboxes();
      const stEl = $('offline-status');
      if (stEl) {
        stEl.className = 'backup-status' + (ok ? '' : ' is-error');
        stEl.textContent = ok ? '离线进度已全部补传同步至云端！' : '同步失败，请检查网络连接后再试。';
      }
    });
  }
  if ($('btn-offline-clear')) {
    $('btn-offline-clear').addEventListener('click', async () => {
      if (!window.confirm('确认清空本机缓存的攻略离线包吗？（尚未上传的离线勾选队列会继续保留，不会丢失）')) return;
      await clearAllOfflineData(true);
      const stEl = $('offline-status');
      if (stEl) {
        stEl.className = 'backup-status';
        stEl.textContent = '已清空本机离线包，可随时重新下载。';
      }
      renderOfflineModal();
    });
  }

  $('lightbox-close').addEventListener('click', () => $('lightbox').classList.add('hidden'));
  $('lightbox').addEventListener('click', (e) => {
    if (e.target === $('lightbox') || e.target.classList.contains('lightbox-stage')) {
      $('lightbox').classList.add('hidden');
    }
  });

  $('btn-backup').addEventListener('click', () => {
    $('backup-status').textContent = '';
    $('backup-modal').classList.remove('hidden');
  });
  $('backup-close').addEventListener('click', () => $('backup-modal').classList.add('hidden'));
  $('btn-do-export').addEventListener('click', async () => {
    const res = await apiFetch('/api/export');
    const data = await res.json();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `guides-progress-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    $('backup-status').textContent = '备份文件已下载。';
  });
  $('input-import').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const res = await apiFetch('/api/import', { method: 'POST', body: JSON.stringify(parsed) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || '导入失败');
      const libCount = data.libraryImported ? `、${data.libraryImported} 款游戏库记录` : '';
      $('backup-status').textContent = `已恢复 ${data.imported} 条进度${libCount}，正在刷新...`;
      setTimeout(() => window.location.reload(), 600);
    } catch (err) {
      $('backup-status').textContent = `导入失败：${err.message}`;
    } finally {
      e.target.value = '';
    }
  });

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      if (hasPendingOutbox()) {
        flushAllOfflineOutboxes();
      } else {
        pollRemote();
      }
    }
  });
  window.addEventListener('online', () => {
    state.isOffline = false;
    refreshSyncPill();
    if (hasPendingOutbox()) {
      flushAllOfflineOutboxes();
    } else {
      pollRemote();
    }
  });
  window.addEventListener('offline', () => {
    state.isOffline = true;
    refreshSyncPill();
  });

  window.addEventListener('hashchange', () => {
    const h = window.location.hash;
    if (h === '#/library') {
      if ($('view-library') && $('view-library').classList.contains('hidden')) {
        openLibrary();
      }
      return;
    }
    const libDetailMatch = h.match(/^#\/library\/(.+)$/);
    if (libDetailMatch) {
      const targetId = decodeURIComponent(libDetailMatch[1]);
      if (state.library.detailGameId !== targetId || ($('view-library-detail') && $('view-library-detail').classList.contains('hidden'))) {
        openLibraryDetail(targetId);
      }
      return;
    }
    const dh = h.match(/^#\/([a-z0-9_-]+)\/dossier(?:\/([a-z0-9_-]+))?$/);
    if (dh && getGame(dh[1])) {
      const targetSec = dh[2] || 'systems';
      if (state.currentGameId !== dh[1] || state.currentDossierSection !== targetSec) {
        openGame(dh[1], null, targetSec);
      }
      return;
    }
    const hm = h.match(/^#\/([a-z0-9_-]+)\/([a-zA-Z0-9_-]+)$/);
    if (hm && getGame(hm[1])) {
      if (state.currentGameId !== hm[1] || state.currentStageId !== hm[2] || state.currentDossierSection) {
        openGame(hm[1], hm[2]);
      }
      return;
    }
    if (!h || h === '#') {
      if ($('view-home') && $('view-home').classList.contains('hidden')) {
        renderHome();
      }
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if ($('lightbox') && !$('lightbox').classList.contains('hidden')) {
      $('lightbox').classList.add('hidden');
    } else if ($('lib-game-modal') && !$('lib-game-modal').classList.contains('hidden')) {
      closeLibraryGameModal();
    } else if ($('lib-sync-modal') && !$('lib-sync-modal').classList.contains('hidden')) {
      closeLibrarySyncModal();
    } else if ($('offline-modal') && !$('offline-modal').classList.contains('hidden')) {
      closeOfflineModal();
    } else if ($('ai-rec-modal') && !$('ai-rec-modal').classList.contains('hidden')) {
      $('ai-rec-modal').classList.add('hidden');
    } else if ($('ai-report-modal') && !$('ai-report-modal').classList.contains('hidden')) {
      $('ai-report-modal').classList.add('hidden');
    } else if ($('backup-modal') && !$('backup-modal').classList.contains('hidden')) {
      $('backup-modal').classList.add('hidden');
    }
  });

  if (window.GuideDossier && window.GuideDossier.init) {
    window.GuideDossier.init({
      escapeHtml,
      mediaUrl: (gid, file, hash) => {
        const base = `/content/${encodeURIComponent(gid)}/media/${encodeURIComponent(file)}`;
        return hash ? `${base}?v=${encodeURIComponent(hash)}` : base;
      },
      openStage: (gid, sid) => openStage(gid, sid),
      openSection: (gid, sec) => openDossier(gid, sec),
      openLightbox: (src, cap) => {
        $('lightbox-img').src = src;
        $('lightbox-caption').textContent = cap || '';
        $('lightbox').classList.remove('hidden');
      },
    });
  }

  if (window.GuideAI && window.GuideAI.init) {
    window.GuideAI.init({
      apiFetch,
      escapeHtml,
      openLibrarySettings: (tab) => openLibrarySyncModal(tab || 'ai'),
      openLibraryDetail: (gid) => openLibraryDetail(gid),
      rerenderLibrary: () => renderLibraryGrid(),
      rerenderAwards: () => renderLibraryDetailAwards(),
    });
  }

  bootstrap().catch(() => {});
})();
