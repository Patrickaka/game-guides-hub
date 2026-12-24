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

  function countGameMaps(game) {
    return (game.publishedStages || []).reduce((sum, st) => sum + ((st.maps && st.maps.length) || 0), 0);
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
      const mapsCount = countGameMaps(game);
      const cardTheme = game.meta.theme || (versioned ? 'rose' : 'emerald');

      const card = document.createElement('article');
      card.className = 'game-card';
      card.setAttribute('data-card-theme', cardTheme);
      card.setAttribute('tabindex', '0');
      card.setAttribute('role', 'button');
      card.setAttribute('aria-label', `打开 ${game.meta.title}`);
      card.style.animationDelay = `${Math.min(idx * 70, 280)}ms`;

      let topLeftChip = `<span class="cover-chip">✦ ${escapeHtml(game.meta.version || '全收集')} 全收集流程</span>`;
      let bottomMeta = `已绘 ${mapsCount} 张水彩路线图`;
      let progressLeftText = `已上线 ${game.publishedStages.length} / ${(game.meta.stagePlan || []).length} 阶段`;
      let footLeftText = game.lastStage ? `继续第 ${game.lastStage} 阶段` : '从第 01 阶段开始';
      let enterLabel = game.lastStage ? '继续阅读' : '翻开手札';

      if (versioned && curVer) {
        const curPlan = (game.meta.stagePlan || []).filter((e) => e.version === curVer.id);
        const curPubCount = curPlan.filter((e) => game.publishedStages.some((s) => s.id === e.id)).length;
        const archivedCount = (game.meta.versions || []).filter((v) => v.status === 'archived').length;
        topLeftChip = `<span class="cover-chip cover-chip-live">${escapeHtml(curVer.label)} · 进行中</span>`;
        bottomMeta = curVer.period
          ? `${curVer.period} · ${mapsCount} 张概览图`
          : `已绘 ${mapsCount} 张手账概览图`;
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

  // Render Home Shelf
  function renderHome() {
    state.currentGameId = null;
    state.currentStageId = null;
    stopPolling();
    $('view-home').classList.remove('hidden');
    $('view-game').classList.add('hidden');
    $('btn-drawer').classList.add('hidden');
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
    $('view-game').classList.remove('hidden');
    $('btn-drawer').classList.remove('hidden');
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

  async function bootstrap() {
    initTheme();
    const res = await apiFetch('/api/bootstrap');
    const data = await res.json();
    state.games = data.games || [];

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

  const openBackupModal = () => {
    $('backup-status').textContent = '';
    $('backup-modal').classList.remove('hidden');
  };
  $('btn-backup').addEventListener('click', openBackupModal);
  const btnFooterBackup = $('btn-footer-backup');
  if (btnFooterBackup) btnFooterBackup.addEventListener('click', openBackupModal);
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
      $('backup-status').textContent = `已恢复 ${data.imported} 条进度，正在刷新...`;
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

  bootstrap().catch(() => {});
})();
