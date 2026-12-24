(() => {
  const state = {
    games: [],
    currentGameId: null,
    currentStageId: null,
    currentStageData: null,
    homeFilter: 'all',
    ambientResetTimer: null,
    pendingUpdates: new Map(),
    flushTimer: null,
    pollTimer: null,
    activeMapIdx: 0,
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
      visibleLimit: 24,
      pageSize: 24,
      viewMode: localStorage.getItem('guide_lib_view') === 'compact' ? 'compact' : 'grid',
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

  // Sync pill indicator
  function setSyncPill(mode, text) {
    const el = $('sync-pill');
    el.className = 'sync-pill' + (mode ? ' ' + mode : '');
    el.textContent = text;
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

  function setHomeAmbient(theme, coverUrl) {
    const backdrop = $('home-backdrop');
    const wash = $('backdrop-cover-wash');
    if (!backdrop) return;
    if (state.ambientResetTimer) {
      clearTimeout(state.ambientResetTimer);
      state.ambientResetTimer = null;
    }
    backdrop.setAttribute('data-ambient-theme', theme || 'default');
    if (wash) {
      if (coverUrl) {
        wash.style.backgroundImage = `url("${coverUrl.replace(/"/g, '%22')}")`;
        wash.classList.add('active');
      } else {
        wash.classList.remove('active');
      }
    }
  }

  function scheduleHomeAmbientReset() {
    if (state.ambientResetTimer) clearTimeout(state.ambientResetTimer);
    state.ambientResetTimer = setTimeout(() => {
      setHomeAmbient('default', '');
    }, 180);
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
      const recent = games
        .slice()
        .sort((a, b) => (b.lastUpdated || 0) - (a.lastUpdated || 0))[0];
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

      actionsEl.innerHTML = `
        <button id="btn-hero-resume" type="button" class="hero-cta">
          <span>${escapeHtml(ctaText)}</span>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
        </button>
        <span class="hero-cta-note">${escapeHtml(noteText)}</span>
      `;
      const resumeBtn = $('btn-hero-resume');
      if (resumeBtn) {
        resumeBtn.addEventListener('click', () => openGame(targetGame.id, targetStageId));
      }
    }
  }

  function renderHomeFilters() {
    const wrap = $('shelf-filters');
    if (!wrap) return;
    const allCount = state.games.length;
    const storyCount = state.games.filter((g) => !isVersioned(g)).length;
    const verCount = state.games.filter((g) => isVersioned(g)).length;
    const tabs = [
      { key: 'all', label: '全部手札', count: allCount },
      { key: 'story', label: '全收集流程', count: storyCount },
      { key: 'versioned', label: '版本专题', count: verCount },
    ];
    wrap.innerHTML = tabs.map((t) => `
      <button
        type="button"
        role="tab"
        aria-selected="${state.homeFilter === t.key ? 'true' : 'false'}"
        class="filter-pill${state.homeFilter === t.key ? ' active' : ''}"
        data-filter="${t.key}"
      >
        <span>${escapeHtml(t.label)}</span>
        <span class="filter-pill-count">${t.count}</span>
      </button>
    `).join('');
    wrap.querySelectorAll('[data-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = btn.getAttribute('data-filter') || 'all';
        if (next === state.homeFilter) return;
        state.homeFilter = next;
        setHomeAmbient('default', '');
        renderHomeFilters();
        renderHomeCards();
      });
    });
  }

  function renderHomeCards() {
    const grid = $('games-grid');
    grid.innerHTML = '';

    const filtered = state.games.filter((g) => {
      if (state.homeFilter === 'story') return !isVersioned(g);
      if (state.homeFilter === 'versioned') return isVersioned(g);
      return true;
    });

    if (!filtered.length) {
      grid.innerHTML = '<div class="shelf-empty">当前分类下暂无收录手札，可切换「全部手札」查看。</div>';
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

      let topLeftChip = `<span class="cover-chip">✦ ${escapeHtml(game.meta.version || '全收集')} 全收集流程</span>`;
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
      const coverImgHtml = coverUrl
        ? `<img src="${escapeHtml(coverUrl)}" alt="${escapeHtml(game.meta.title)} 封面插画" width="1344" height="756" decoding="async" />`
        : '';

      card.innerHTML = `
        <div class="game-cover">
          ${coverImgHtml}
          <div class="cover-top-bar">
            ${topLeftChip}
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
      card.addEventListener('pointerenter', (e) => {
        if (e.pointerType === 'touch') return;
        setHomeAmbient(cardTheme, coverUrl);
      });
      card.addEventListener('pointerleave', (e) => {
        if (e.pointerType === 'touch') return;
        scheduleHomeAmbientReset();
      });
      card.addEventListener('focus', () => setHomeAmbient(cardTheme, coverUrl));
      card.addEventListener('blur', scheduleHomeAmbientReset);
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

  // Render Home Shelf
  function renderHome() {
    state.currentGameId = null;
    state.currentStageId = null;
    stopPolling();
    $('view-home').classList.remove('hidden');
    $('view-game').classList.add('hidden');
    if ($('view-library')) $('view-library').classList.add('hidden');
    $('btn-drawer').classList.add('hidden');
    updateTopNav('guides');
    setHomeAmbient('default', '');
    renderHomeHeroMeta();
    renderHomeFilters();
    renderHomeCards();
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

    $('sidebar-game-info').innerHTML = `
      <h2>${escapeHtml(game.meta.title)}</h2>
      <p>${escapeHtml(subText)}</p>
      <div class="progress-track" style="margin-bottom:12px;">
        <div class="progress-fill${comp.pct === 100 && comp.total > 0 ? ' done' : ''}" style="width:${comp.pct}%"></div>
      </div>
    `;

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
      btn.className = 'stage-item' + (entry.id === state.currentStageId ? ' active' : '') + (!pub ? ' planned' : '');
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
        </div>
        <div class="map-caption">
          <span id="map-caption-text">${escapeHtml(activeMap.caption || '')}</span>
          <span>点击图片可全屏放大</span>
        </div>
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

    const nextHtml = nextPreview ? `
      <section class="next-card">
        <div>
          <div class="stage-kicker">${versioned ? '下一专题' : `下一阶段 · ${escapeHtml(nextPreview.id)}`}</div>
          <h3>${escapeHtml(nextPreview.title)}</h3>
          <p>${escapeHtml(nextPreview.summary)}</p>
        </div>
        ${nextPublished
          ? `<button id="btn-go-next" type="button" class="primary-btn">${versioned ? `前往：${escapeHtml(nextPublished.title)} →` : `前往第 ${escapeHtml(nextPublished.id)} 阶段 →`}</button>`
          : `<span class="stage-pill">待审核发布</span>`}
      </section>
    ` : '';

    const heroKicker = stage.kicker || (versioned
      ? `${stage.version ? stage.version + ' 版本专题' : '版本专题'}${stage.estimatedTime ? ' · ' + stage.estimatedTime : ''}`
      : `第 ${stage.id} 阶段 · ${stage.estimatedTime || ''}`);
    const endNoteLabel = stage.endNoteLabel || (versioned ? '本专题完成目标：' : '阶段结束位置：');
    const checklistTitle = stage.checklistTitle || (versioned
      ? `${stage.title} · 总检查`
      : `第 ${stage.id} 阶段 · 总检查`);

    const article = $('stage-article');
    article.innerHTML = `
      <section class="stage-hero">
        <div class="stage-kicker">${escapeHtml(heroKicker)}</div>
        <h1>${escapeHtml(stage.title)}</h1>
        ${stage.subtitle ? `<p style="margin:0;color:var(--muted);font-size:14px;">${escapeHtml(stage.subtitle)}</p>` : ''}
        <div class="overview-grid">${overviewHtml}</div>
        ${stage.endPoint ? `<p class="stage-end-note"><strong>${escapeHtml(endNoteLabel)}</strong>${escapeHtml(stage.endPoint)}</p>` : ''}
      </section>

      ${mapsHtml}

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

    // Bind map tabs (swap in place without rebuilding the article DOM) & lightbox
    const tabBtns = article.querySelectorAll('[data-map-idx]');
    tabBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.getAttribute('data-map-idx'));
        if (idx === state.activeMapIdx || !maps[idx]) return;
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
      });
    });
    const mapFrame = $('map-frame');
    if (mapFrame && maps.length) {
      mapFrame.addEventListener('click', () => {
        const m = maps[state.activeMapIdx];
        if (!m) return;
        $('lightbox-img').src = mapAssetUrl(game.id, m);
        $('lightbox-caption').textContent = `${m.title}${m.caption ? ' — ' + m.caption : ''}`;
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
  }

  function applyLocalToggle(game, updates) {
    if (!game.checked) game.checked = {};
    updates.forEach(({ id, checked }) => {
      if (checked) game.checked[id] = true;
      else delete game.checked[id];
      state.pendingUpdates.set(id, checked);
    });
    syncDomCheckboxes(game);
    renderSidebar();
    scheduleFlush(game.id);
  }

  function scheduleFlush(gameId) {
    setSyncPill('syncing', '同步中...');
    if (state.flushTimer) clearTimeout(state.flushTimer);
    state.flushTimer = setTimeout(() => flushUpdates(gameId), 220);
  }

  async function flushUpdates(gameId) {
    const game = getGame(gameId);
    if (!game || state.pendingUpdates.size === 0) return;
    const batch = Array.from(state.pendingUpdates.entries()).map(([id, checked]) => ({ id, checked }));
    state.pendingUpdates.clear();
    try {
      const res = await apiFetch(`/api/progress/${encodeURIComponent(gameId)}`, {
        method: 'POST',
        body: JSON.stringify({ items: batch, lastStage: state.currentStageId }),
      });
      if (!res.ok) throw new Error('sync_failed');
      const data = await res.json();
      game.lastUpdated = data.lastUpdated;
      game.lastStage = state.currentStageId;
      setSyncPill('', '已云端同步');
    } catch (_) {
      batch.forEach(({ id, checked }) => state.pendingUpdates.set(id, checked));
      setSyncPill('error', '离线待同步');
    }
  }

  async function pollRemote() {
    if (!state.currentGameId || state.pendingUpdates.size > 0) return;
    const game = getGame(state.currentGameId);
    if (!game) return;
    try {
      const res = await apiFetch(`/api/progress/${encodeURIComponent(game.id)}?since=${game.lastUpdated || 0}`);
      if (!res.ok) return;
      const data = await res.json();
      if (data.changed) {
        game.checked = data.checked || {};
        game.lastUpdated = data.lastUpdated || 0;
        if (data.lastStage) game.lastStage = data.lastStage;
        syncDomCheckboxes(game);
        renderSidebar();
      }
      setSyncPill('', '已云端同步');
    } catch (_) {
      setSyncPill('error', '网络离线');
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

  async function openGame(gameId, stageId) {
    state.currentGameId = gameId;
    $('view-home').classList.add('hidden');
    if ($('view-library')) $('view-library').classList.add('hidden');
    $('view-game').classList.remove('hidden');
    $('btn-drawer').classList.remove('hidden');
    updateTopNav('guides');
    const game = getGame(gameId);
    const sid = stageId || (game && game.publishedStages[0] ? game.publishedStages[0].id : null);
    if (sid) {
      await openStage(gameId, sid);
    } else {
      renderSidebar();
      $('stage-article').innerHTML = '<div class="prose"><p>该游戏尚未发布阶段内容。</p></div>';
    }
    startPolling();
  }

  async function openStage(gameId, stageId) {
    state.currentStageId = stageId;
    state.activeMapIdx = 0;
    window.location.hash = `#/${gameId}/${stageId}`;
    const game = getGame(gameId);
    if (game) game.lastStage = stageId;
    renderSidebar();
    $('stage-article').innerHTML = '<div class="prose"><p style="color:var(--muted)">正在加载攻略内容...</p></div>';
    const res = await apiFetch(`/api/games/${encodeURIComponent(gameId)}/stages/${encodeURIComponent(stageId)}`);
    if (!res.ok) {
      $('stage-article').innerHTML = '<div class="prose"><p>加载失败，请刷新重试。</p></div>';
      return;
    }
    const data = await res.json();
    state.currentStageData = data.stage;
    if (game) {
      game.checked = data.checked || {};
      game.lastUpdated = data.lastUpdated || 0;
    }
    renderSidebar();
    renderStageArticle();
    // Record last visited stage silently
    apiFetch(`/api/progress/${encodeURIComponent(gameId)}`, {
      method: 'POST',
      body: JSON.stringify({ items: [], lastStage: stageId }),
    }).catch(() => {});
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
    const res = await apiFetch('/api/library?includeHidden=1');
    if (!res.ok) throw new Error('load_library_failed');
    const snap = await res.json();
    applyLibrarySnapshot(snap);
    renderLibraryView();
  }

  async function openLibrary() {
    state.currentGameId = null;
    state.currentStageId = null;
    stopPolling();
    closeDrawer();
    $('view-home').classList.add('hidden');
    $('view-game').classList.add('hidden');
    $('view-library').classList.remove('hidden');
    $('btn-drawer').classList.add('hidden');
    updateTopNav('library');
    if (window.location.hash !== '#/library') {
      window.location.hash = '#/library';
    }
    if (!state.library.loaded) {
      $('lib-games-grid').innerHTML = '<div class="lib-empty"><p>正在加载多平台游戏库...</p></div>';
    } else {
      renderLibraryView();
    }
    try {
      await loadLibrary();
    } catch (_) {
      showLibraryBanner('加载游戏库失败，请刷新重试。', true);
    }
  }

  function renderLibraryStats() {
    const el = $('lib-stats');
    if (!el) return;
    const stats = state.library.stats || { total: 0, manual: 0, totalMinutes: 0, byStatus: {} };
    const totalHours = Math.round(((stats.totalMinutes || 0) / 60) * 10) / 10;
    const playing = (stats.byStatus && stats.byStatus.playing) || 0;
    const finished = ((stats.byStatus && stats.byStatus.completed) || 0) + ((stats.byStatus && stats.byStatus.platinum) || 0);
    el.innerHTML = `
      <div class="lib-stat-card">
        <span class="lib-stat-label">库内游戏总数</span>
        <div class="lib-stat-val">${stats.total || 0}<span class="lib-stat-sub">款（手动 ${stats.manual || 0}）</span></div>
      </div>
      <div class="lib-stat-card">
        <span class="lib-stat-label">累计游玩时长</span>
        <div class="lib-stat-val">${totalHours}<span class="lib-stat-sub">小时</span></div>
      </div>
      <div class="lib-stat-card">
        <span class="lib-stat-label">正在游玩</span>
        <div class="lib-stat-val">${playing}<span class="lib-stat-sub">款</span></div>
      </div>
      <div class="lib-stat-card">
        <span class="lib-stat-label">通关 / 白金</span>
        <div class="lib-stat-val">${finished}<span class="lib-stat-sub">款</span></div>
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
      { key: 'steam', name: 'Steam 官方 API', badge: 'Steam', allowManual: false },
      { key: 'ps5', name: 'PS5 / PSN（支持补录）', badge: 'PS5', allowManual: true },
      { key: 'ns', name: 'NS / Exophase（支持补录）', badge: 'NS', allowManual: true },
    ];

    strip.innerHTML = defs.map((d) => {
      const pcfg = cfg[d.key] || {};
      const pst = sState[d.key] || {};
      const count = (stats.byPlatform && stats.byPlatform[d.key]) || 0;
      const isSyncing = state.library.syncingProviders.has(d.key) || pst.status === 'syncing';
      const configured = !!pcfg.configured;
      const autoOn = globalAuto && !!pcfg.enabled && !!pcfg.autoSync && configured;

      let metaClass = 'provider-meta';
      let metaText = '尚未配置同步凭证，点击「设置」即可启用。';
      if (isSyncing) {
        metaText = '正在拉取最新游戏与游玩记录...';
      } else if (pst.status === 'error' && pst.message) {
        metaClass += ' is-error';
        metaText = pst.message;
      } else if (pst.lastSuccessAt) {
        metaClass += ' is-ok';
        metaText = `${pst.message || '同步完成'} · ${formatRelativeTime(pst.lastSuccessAt)}`;
      } else if (configured) {
        metaText = '已配置凭证，点击「同步」拉取游戏库。';
      }

      const tagHtml = autoOn
        ? `<span class="provider-tag auto">自动同步 · 每${cfg.autoSync.intervalHours || 6}h</span>`
        : `<span class="provider-tag">${configured ? '手动按需同步' : '未配置'}</span>`;

      return `
        <div class="provider-card">
          <div class="provider-head">
            <div class="provider-title-wrap">
              <span class="provider-badge plat-${d.key}">${escapeHtml(d.badge)}</span>
              <span class="provider-name">${escapeHtml(d.name)}</span>
            </div>
            <span class="provider-count">${count} 款</span>
          </div>
          <div class="${metaClass}">${escapeHtml(metaText)}</div>
          <div class="provider-foot">
            ${tagHtml}
            <div class="provider-btns">
              ${d.allowManual ? `<button type="button" class="mini-btn" data-quick-add="${d.key}">+ 补录</button>` : ''}
              <button type="button" class="mini-btn" data-open-cfg="${d.key}">设置</button>
              <button type="button" class="mini-btn mini-btn-primary" data-sync-one="${d.key}"${isSyncing ? ' disabled' : ''}>${isSyncing ? '同步中...' : '同步'}</button>
            </div>
          </div>
        </div>
      `;
    }).join('');

    strip.querySelectorAll('[data-open-cfg]').forEach((btn) => {
      btn.addEventListener('click', () => openLibrarySyncModal(btn.getAttribute('data-open-cfg')));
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
        state.library.platformFilter = btn.getAttribute('data-lib-plat') || 'all';
        state.library.visibleLimit = state.library.pageSize;
        renderLibraryPlatformTabs();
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
      if (lib.statusFilter !== 'all' && g.status !== lib.statusFilter) return false;
      if (lib.sourceFilter === 'manual' && g.source !== 'manual') return false;
      if (lib.sourceFilter === 'synced' && g.source === 'manual') return false;
      if (lib.sourceFilter === 'physical' && g.ownership !== 'physical') return false;
      if (lib.sourceFilter === 'guided' && !g.guideId) return false;
      if (kw) {
        const hay = `${g.title || ''} ${g.notes || ''} ${g.subPlatform || ''}`.toLowerCase();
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
          body: JSON.stringify({ status: nextStatus }),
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
    items.forEach((g) => {
      const platMeta = LIB_PLATFORMS[g.platform] || { badge: g.platform.toUpperCase() };
      const subLabel = g.subPlatform || platMeta.badge;
      const ownLabel = LIB_OWNERSHIP_LABELS[g.ownership] || '';
      const isManual = g.source === 'manual';
      const lastPlayedText = g.lastPlayedAt ? `最近游玩 ${formatDateShort(g.lastPlayedAt)}` : (LIB_SOURCE_LABELS[g.source] || '');
      const linkedGuide = g.guideId ? getGame(g.guideId) : null;

      if (isCompact) {
        const row = document.createElement('article');
        row.className = 'lib-compact-row' + (g.hidden ? ' is-hidden-item' : '');
        let achSummary = '';
        if (g.trophyProgress !== null && g.trophyProgress !== undefined) {
          if (g.trophies && typeof g.trophies === 'object') {
            achSummary = `🏆${g.trophies.platinum || 0} · ${g.trophyProgress}%`;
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
          guideChip = `<button type="button" class="lib-compact-guide" data-open-guide="${escapeHtml(linkedGuide.id)}">📖 攻略 ${comp.pct}% →</button>`;
        }
        row.innerHTML = `
          <div class="lib-compact-main">
            <div class="lib-compact-top">
              <span class="provider-badge plat-${escapeHtml(g.platform)}">${escapeHtml(subLabel)}</span>
              ${isManual ? '<span class="provider-tag">手动补录</span>' : ''}
              ${ownLabel ? `<span class="provider-tag">${escapeHtml(ownLabel)}</span>` : ''}
              <span class="lib-compact-title" title="${escapeHtml(g.title)}">${escapeHtml(g.title)}</span>
              ${guideChip}
            </div>
            <div class="lib-compact-sub">
              <span>${escapeHtml(lastPlayedText)}</span>
              ${g.notes ? `<span>备注：${escapeHtml(g.notes)}</span>` : ''}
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
            <button type="button" class="mini-btn" data-edit-lib="${escapeHtml(g.id)}">编辑</button>
          </div>
        `;
        const guideBtn = row.querySelector('[data-open-guide]');
        if (guideBtn) {
          guideBtn.addEventListener('click', () => {
            if (linkedGuide) openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide));
          });
        }
        bindStatusSelect(row.querySelector('[data-status-id]'), g);
        const editBtn = row.querySelector('[data-edit-lib]');
        if (editBtn) editBtn.addEventListener('click', () => openLibraryGameModal({ game: g }));
        grid.appendChild(row);
        return;
      }

      const card = document.createElement('article');
      card.className = 'lib-card' + (g.hidden ? ' is-hidden-item' : '');
      const fallbackText = (g.title || '').trim().slice(0, 12);
      const coverSrc = g.coverProxyUrl || g.coverUrl || '';

      const coverHtml = coverSrc
        ? `<img src="${escapeHtml(coverSrc)}" alt="${escapeHtml(g.title)}" loading="lazy" decoding="async" />`
        : `<span class="lib-cover-fallback">${escapeHtml(fallbackText)}</span>`;

      let progressHtml = '';
      if (g.trophyProgress !== null && g.trophyProgress !== undefined) {
        const pct = Math.max(0, Math.min(100, Number(g.trophyProgress) || 0));
        let detail = '';
        if (g.trophies && typeof g.trophies === 'object') {
          const t = g.trophies;
          detail = `<span class="lib-trophy-pills">🏆${t.platinum || 0} 🥇${t.gold || 0} 🥈${t.silver || 0} 🥉${t.bronze || 0}</span>`;
        } else if (g.achievementsTotal) {
          detail = `<span>成就 ${g.achievementsEarned || 0}/${g.achievementsTotal}</span>`;
        }
        progressHtml = `
          <div class="lib-trophy-row">
            <div class="lib-trophy-head">
              ${detail || '<span>奖杯 / 成就</span>'}
              <strong>${pct}%</strong>
            </div>
            <div class="progress-track"><div class="progress-fill${pct === 100 ? ' done' : ''}" style="width:${pct}%"></div></div>
          </div>
        `;
      }

      let guideHtml = '';
      if (linkedGuide) {
        const curVer = isVersioned(linkedGuide) ? getCurrentVersionObj(linkedGuide) : null;
        const comp = computeGameCompletion(linkedGuide, curVer ? curVer.id : null);
        guideHtml = `
          <button type="button" class="lib-guide-link" data-open-guide="${escapeHtml(linkedGuide.id)}">
            <span>📖 攻略：${escapeHtml(shortGameTitle(linkedGuide.meta.title))}</span>
            <span>${comp.pct}% →</span>
          </button>
        `;
      }

      card.innerHTML = `
        <div class="lib-cover" data-plat="${escapeHtml(g.platform)}">
          ${coverHtml}
          <div class="lib-cover-top">
            <div class="lib-chip-row">
              <span class="provider-badge plat-${escapeHtml(g.platform)}">${escapeHtml(subLabel)}</span>
              ${isManual ? '<span class="lib-chip lib-chip-manual">手动补录</span>' : ''}
              ${ownLabel ? `<span class="lib-chip">${escapeHtml(ownLabel)}</span>` : ''}
            </div>
          </div>
          <div class="lib-cover-bottom">
            <span class="lib-playtime-badge">${escapeHtml(formatPlaytime(g.playtimeMinutes))}</span>
          </div>
        </div>
        <div class="lib-card-body">
          <h3 class="lib-card-title" title="${escapeHtml(g.title)}">${escapeHtml(g.title)}</h3>
          <div class="lib-meta-line">
            <span>${escapeHtml(lastPlayedText)}</span>
            <span>${escapeHtml(LIB_SOURCE_LABELS[g.source] || '')}</span>
          </div>
          ${progressHtml}
          ${g.notes ? `<p class="lib-notes">${escapeHtml(g.notes)}</p>` : ''}
          ${guideHtml}
          <div class="lib-card-foot">
            <select class="lib-status-select" data-status-id="${escapeHtml(g.id)}" data-status="${escapeHtml(g.status)}" aria-label="修改游玩状态">
              ${Object.entries(LIB_STATUS_LABELS).map(([k, lbl]) => `<option value="${k}"${g.status === k ? ' selected' : ''}>${escapeHtml(lbl)}</option>`).join('')}
            </select>
            <button type="button" class="mini-btn" data-edit-lib="${escapeHtml(g.id)}">编辑</button>
          </div>
        </div>
      `;

      // Graceful cover image fallback if server reports unavailable
      const img = card.querySelector('.lib-cover img');
      if (img) {
        img.addEventListener('error', () => {
          const span = document.createElement('span');
          span.className = 'lib-cover-fallback';
          span.textContent = fallbackText;
          img.replaceWith(span);
        });
      }

      const guideBtn = card.querySelector('[data-open-guide]');
      if (guideBtn) {
        guideBtn.addEventListener('click', () => {
          if (linkedGuide) openGame(linkedGuide.id, getDefaultTargetStage(linkedGuide));
        });
      }

      bindStatusSelect(card.querySelector('[data-status-id]'), g);

      const editBtn = card.querySelector('[data-edit-lib]');
      if (editBtn) {
        editBtn.addEventListener('click', () => openLibraryGameModal({ game: g }));
      }

      grid.appendChild(card);
    });
  }

  function renderLibraryView() {
    renderLibraryStats();
    renderProvidersStrip();
    renderLibraryPlatformTabs();
    renderLibraryGrid();
  }

  async function triggerLibrarySync(providers = null) {
    const targets = providers && providers.length ? providers : ['steam', 'ps5', 'ns'];
    targets.forEach((p) => state.library.syncingProviders.add(p));
    const syncAllBtn = $('btn-lib-sync-all');
    if (syncAllBtn) {
      syncAllBtn.disabled = true;
      syncAllBtn.textContent = '同步中...';
    }
    showLibraryBanner('正在连接平台拉取最新游戏库，请稍候...');
    renderProvidersStrip();

    try {
      const res = await apiFetch('/api/library/sync', {
        method: 'POST',
        body: JSON.stringify(providers ? { providers } : {}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || '同步请求失败');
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
        syncAllBtn.textContent = '立即同步全部';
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

  function openLibraryGameModal({ presetPlatform = 'ps5', game = null } = {}) {
    const isEdit = !!game;
    const isManual = !game || game.source === 'manual';
    const plat = game ? game.platform : (LIB_PLATFORMS[presetPlatform] ? presetPlatform : 'ps5');
    const pMeta = LIB_PLATFORMS[plat] || LIB_PLATFORMS.ps5;

    $('lib-game-modal-title').textContent = isEdit
      ? (isManual ? '编辑手动补录游戏' : '编辑同步游戏信息')
      : `手动补录 ${pMeta.badge} 游戏`;
    $('lib-field-id').value = game ? game.id : '';
    $('lib-field-source').value = game ? game.source : 'manual';
    $('lib-field-platform').value = plat;
    $('lib-field-platform').disabled = isEdit && !isManual;
    $('lib-field-subplatform').value = game ? (game.subPlatform || '') : pMeta.defaultSub;
    $('lib-field-title').value = game ? (game.title || '') : '';
    $('lib-field-ownership').value = game ? (game.ownership || 'unknown') : pMeta.defaultOwnership;
    $('lib-field-status').value = game ? (game.status || 'backlog') : 'backlog';
    const hoursVal = game && game.playtimeMinutes ? String(Math.round((game.playtimeMinutes / 60) * 10) / 10) : '';
    $('lib-field-hours').value = hoursVal;
    $('lib-field-hours').dataset.initialHours = hoursVal;
    $('lib-field-cover').value = game ? (game.coverUrl || '') : '';
    $('lib-field-notes').value = game ? (game.notes || '') : '';
    populateGuideSelect(game ? (game.guideId || '') : '');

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
  }

  async function openLibrarySyncModal(tab = 'steam') {
    const stEl = $('lib-sync-modal-status');
    stEl.textContent = '';
    stEl.className = 'backup-status';
    switchCfgTab(tab || 'steam');
    $('lib-sync-modal').classList.remove('hidden');
    try {
      const res = await apiFetch('/api/library/config');
      if (res.ok) {
        const data = await res.json();
        state.library.config = data.config;
        state.library.syncState = data.syncState || state.library.syncState;
        populateSyncModal(data.config);
      }
    } catch (_) {
      populateSyncModal(state.library.config);
    }
  }

  function closeLibrarySyncModal() {
    $('lib-sync-modal').classList.add('hidden');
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

    return {
      autoSync: {
        enabled: $('cfg-autosync-enabled').checked,
        intervalHours: Number($('cfg-autosync-interval').value) || 6,
      },
      steam: steamPayload,
      ps5: ps5Payload,
      ns: nsPayload,
    };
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
          body: JSON.stringify({ providers: [andSyncProvider] }),
        });
        const sdata = await sres.json();
        if (!sres.ok) throw new Error(sdata.error || '同步失败');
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
          notes: $('lib-field-notes').value.trim(),
        };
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
          } else {
            state.library.games.unshift(data.game);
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
          } else if (target) {
            target.hidden = true;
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
            body: JSON.stringify({ hidden: false }),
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
            body: JSON.stringify({ rawText }),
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

  async function bootstrap() {
    initTheme();
    bindLibraryEvents();
    const res = await apiFetch('/api/bootstrap');
    const data = await res.json();
    state.games = data.games || [];
    state.librarySummary = data.librarySummary || null;
    if (state.librarySummary && state.librarySummary.stats) {
      updateLibraryNavBadge(state.librarySummary.stats.total);
    }

    if (window.location.hash === '#/library') {
      await openLibrary();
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
    await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' });
    window.location.replace('/login');
  });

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
      if (state.pendingUpdates.size > 0 && state.currentGameId) {
        flushUpdates(state.currentGameId);
      } else {
        pollRemote();
      }
    }
  });
  window.addEventListener('online', () => {
    if (state.pendingUpdates.size > 0 && state.currentGameId) {
      flushUpdates(state.currentGameId);
    }
  });

  window.addEventListener('hashchange', () => {
    const h = window.location.hash;
    if (h === '#/library') {
      if ($('view-library') && $('view-library').classList.contains('hidden')) {
        openLibrary();
      }
      return;
    }
    const hm = h.match(/^#\/([a-z0-9_-]+)\/([a-zA-Z0-9_-]+)$/);
    if (hm && getGame(hm[1])) {
      if (state.currentGameId !== hm[1] || state.currentStageId !== hm[2]) {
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
    } else if ($('backup-modal') && !$('backup-modal').classList.contains('hidden')) {
      $('backup-modal').classList.add('hidden');
    }
  });

  bootstrap().catch(() => {});
})();
