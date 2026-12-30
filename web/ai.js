(() => {
  'use strict';

  const ICON_SPARK = '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2l2.1 6.4L20.5 10.5l-6.4 2.1L12 19l-2.1-6.4L3.5 10.5l6.4-2.1L12 2z"/></svg>';
  const ICON_MIC = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>';
  const ICON_MAP = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6"/><line x1="8" y1="2" x2="8" y2="18"/><line x1="16" y1="6" x2="16" y2="22"/></svg>';
  const ICON_IMG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>';
  const ICON_NEWS = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="14" y2="17"/></svg>';
  const ICON_SHIELD = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>';
  const ICON_GLOBE = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>';
  const ICON_INFO = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>';

  const CAT_LABELS = {
    missable: '易错过',
    multi_playthrough: '需多周目',
    online: '联机',
    collectible: '收集',
    difficulty: '难度',
    story: '流程必得',
    grind: '刷取',
  };

  const aiState = {
    configured: null,
    // Guide companion state
    guideKey: '',
    activeGuidePanel: null, // 'ask' | 'audit' | 'draft' | null
    askQuestion: '',
    askUseSearch: true,
    askImages: [], // [{mimeType, dataB64, previewUrl}]
    askLoading: false,
    askResult: null,
    askError: '',
    auditLoading: false,
    auditResult: null,
    auditError: '',
    draftLoading: false,
    draftResult: null,
    draftError: '',
    ttsLoading: false,
    ttsPlaying: false,
    ttsInfo: null,
    ttsAudio: null,
    // Library detail awards AI cache (scoped by detailGameId)
    detailGameId: null,
    plan: null,
    planLoading: false,
    planError: '',
    planCatFilter: 'all',
    lookups: {}, // awardId -> result
    lookupOpen: {}, // awardId -> bool
    lookupLoading: {}, // awardId -> bool
    lookupErrors: {}, // awardId -> str
    hints: {}, // awardId -> {level, hints, sources}
    hintOpen: {}, // awardId -> bool
    hintLoading: {}, // awardId -> bool
    hintErrors: {}, // awardId -> str
    cachedHintIds: new Set(),
    // Semantic filter state
    semanticQuery: '',
    semanticSummary: '',
    semanticIds: null, // Set<string> | null
    semanticLoading: false,
    semanticError: '',
    // Modals
    recScenario: 'quick45',
    recLoading: false,
    recResult: null,
    recError: '',
    reportPeriod: 'month',
    reportLoading: false,
    reportResult: null,
    reportError: '',
  };

  let deps = {
    apiFetch: null,
    escapeHtml: (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
    openLibrarySettings: () => {},
    openLibraryDetail: () => {},
    rerenderLibrary: () => {},
    rerenderAwards: () => {},
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => deps.escapeHtml(s);

  function safeUrl(u) {
    const s = String(u || '').trim();
    return /^https?:\/\//i.test(s) ? s : '';
  }

  function renderRichText(text) {
    const lines = String(text || '').replace(/\r/g, '').split('\n');
    const out = [];
    let listTag = null;
    const closeList = () => {
      if (listTag) {
        out.push(`</${listTag}>`);
        listTag = null;
      }
    };
    const inline = (s) => esc(s)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) {
        closeList();
        continue;
      }
      const ul = line.match(/^[-*•]\s+(.*)$/);
      const ol = line.match(/^\d+[.)、]\s*(.*)$/);
      if (ul) {
        if (listTag !== 'ul') {
          closeList();
          listTag = 'ul';
          out.push('<ul>');
        }
        out.push(`<li>${inline(ul[1])}</li>`);
      } else if (ol) {
        if (listTag !== 'ol') {
          closeList();
          listTag = 'ol';
          out.push('<ol>');
        }
        out.push(`<li>${inline(ol[1])}</li>`);
      } else {
        closeList();
        out.push(`<p>${inline(line)}</p>`);
      }
    }
    closeList();
    return `<div class="ai-rich-text">${out.join('') || '<p>暂无内容。</p>'}</div>`;
  }

  function renderSources(sources) {
    if (!Array.isArray(sources) || !sources.length) return '';
    const chips = sources.map((s) => {
      const u = safeUrl(s && s.url);
      if (!u) return '';
      const t = String(s.title || u).trim().slice(0, 48);
      return `<a class="ai-source-link" href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
    }).filter(Boolean);
    if (!chips.length) return '';
    return `<div class="ai-sources-row"><span class="ai-sources-label">参考来源：</span>${chips.join('')}</div>`;
  }

  function renderAskSearchBadge(res) {
    if (!res) return '';
    const status = String(res.searchStatus || '');
    const queries = Array.isArray(res.searchQueries) ? res.searchQueries.filter(Boolean).slice(0, 3) : [];
    const note = String(res.searchNote || '').trim();
    if (status === 'grounded') {
      const qHtml = queries.length
        ? `<span class="ai-verify-queries" title="${esc(queries.join('；'))}">检索：${esc(queries.join(' · '))}</span>`
        : '';
      return `<div class="ai-verify-bar"><span class="ai-verify-pill is-grounded">${ICON_GLOBE}<span>已联网交叉核实</span></span>${qHtml}</div>`;
    }
    if (status === 'off') {
      return `<div class="ai-verify-bar"><span class="ai-verify-pill is-muted">${ICON_INFO}<span>已关闭联网核实（仅基于本页攻略与进度）</span></span></div>`;
    }
    if (status === 'not_triggered' || status === 'provider_unsupported' || status === 'relay_fallback') {
      const text = note || '本次未额外发起外部搜索';
      return `<div class="ai-verify-bar"><span class="ai-verify-pill is-warn">${ICON_INFO}<span>${esc(text)}</span></span></div>`;
    }
    return '';
  }

  function renderErrorBox(msg) {
    const text = String(msg || '请求失败，请稍后重试。');
    const needKey = /API Key|未配置/.test(text);
    return `<div class="ai-error-box"><span>${esc(text)}</span>${needKey ? '<button type="button" class="ai-inline-link-btn" data-ai-open-cfg="1">去配置 AI Key</button>' : ''}</div>`;
  }

  function bindConfigButtons(root) {
    if (!root) return;
    root.querySelectorAll('[data-ai-open-cfg]').forEach((btn) => {
      btn.addEventListener('click', () => deps.openLibrarySettings('ai'));
    });
  }

  async function postJson(path, body) {
    const fetcher = deps.apiFetch || fetch;
    const resp = await fetcher(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    let data = {};
    try { data = await resp.json(); } catch (_) {}
    if (!resp.ok) {
      throw new Error(data.error || `请求失败（HTTP ${resp.status}）`);
    }
    return data;
  }

  async function getJson(path) {
    const fetcher = deps.apiFetch || fetch;
    const resp = await fetcher(path, { method: 'GET' });
    let data = {};
    try { data = await resp.json(); } catch (_) {}
    if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }

  function stopTts() {
    if (aiState.ttsAudio) {
      try {
        aiState.ttsAudio.pause();
        aiState.ttsAudio.src = '';
      } catch (_) {}
      aiState.ttsAudio = null;
    }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch (_) {}
    }
    aiState.ttsPlaying = false;
  }

  async function compressImageFile(file) {
    const rawUrl = await new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(fr.result);
      fr.onerror = () => reject(new Error('读取图片失败'));
      fr.readAsDataURL(file);
    });
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const maxDim = 1280;
        let w = img.naturalWidth || img.width;
        let h = img.naturalHeight || img.height;
        if (w > maxDim || h > maxDim) {
          const ratio = Math.min(maxDim / w, maxDim / h);
          w = Math.max(1, Math.round(w * ratio));
          h = Math.max(1, Math.round(h * ratio));
        }
        const canvas = document.createElement('canvas');
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, w, h);
        const outUrl = canvas.toDataURL('image/jpeg', 0.84);
        const base64 = outUrl.split(';base64,')[1] || '';
        resolve({ mimeType: 'image/jpeg', dataB64: base64, previewUrl: outUrl });
      };
      img.onerror = () => {
        const parts = String(rawUrl || '').split(';base64,');
        const mime = (file.type === 'image/png' || file.type === 'image/webp') ? file.type : 'image/jpeg';
        resolve({ mimeType: mime, dataB64: parts[1] || '', previewUrl: String(rawUrl || '') });
      };
      img.src = String(rawUrl || '');
    });
  }

  // =========================================================================
  // 1, 7, 8, 9. Guide Reader AI Bar (Companion Q&A + Screenshot + TTS + Audit + Draft)
  // =========================================================================
  function mountGuideTools(article, game, stage) {
    if (!article || !game || !stage) return;
    const key = `${game.id}:${stage.id}`;
    if (aiState.guideKey !== key) {
      stopTts();
      aiState.guideKey = key;
      aiState.activeGuidePanel = null;
      aiState.askQuestion = '';
      aiState.askImages = [];
      aiState.askLoading = false;
      aiState.askResult = null;
      aiState.askError = '';
      aiState.auditResult = null;
      aiState.auditError = '';
      aiState.draftResult = null;
      aiState.draftError = '';
      aiState.ttsInfo = null;
    }

    const existing = $('guide-ai-mount');
    if (existing) existing.remove();

    const mount = document.createElement('div');
    mount.id = 'guide-ai-mount';
    const anchor = article.querySelector('.stage-hero') || article.firstElementChild;
    if (anchor && anchor.nextSibling) {
      anchor.parentNode.insertBefore(mount, anchor.nextSibling);
    } else {
      article.prepend(mount);
    }
    renderGuideTools(mount, game, stage);
  }

  function renderGuideTools(mount, game, stage) {
    const isVersioned = !!(game.meta && game.meta.mode === 'versioned');
    const hasMaps = Array.isArray(stage.maps) && stage.maps.length > 0;
    const active = aiState.activeGuidePanel;

    const ttsBtnLabel = aiState.ttsLoading
      ? '合成语音中...'
      : (aiState.ttsPlaying ? '停止播报' : '播报下一步');

    let panelHtml = '';
    if (active === 'ask') {
      const thumbs = aiState.askImages.map((im, i) => `
        <div class="guide-ai-thumb">
          <img src="${esc(im.previewUrl)}" alt="已上传截图" />
          <button type="button" class="guide-ai-thumb-rm" data-ai-rm-img="${i}" aria-label="移除图片">✕</button>
        </div>
      `).join('');
      const jumpChips = (aiState.askResult && Array.isArray(aiState.askResult.suggestedIds) && aiState.askResult.suggestedIds.length)
        ? `<div class="guide-ai-suggest-row">${aiState.askResult.suggestedIds.map((id) => {
            const it = (stage.checklist || []).find((x) => x.id === id);
            const lbl = it ? it.label : id;
            return `<button type="button" class="guide-ai-jump-chip" data-ai-jump-id="${esc(id)}">定位：${esc(lbl.slice(0, 26))}</button>`;
          }).join('')}</div>`
        : '';

      panelHtml = `
        <section class="guide-ai-panel">
          <div class="guide-ai-panel-head">
            <h3>${ICON_SPARK}<span>伴游问答（已关联本阶段真实进度）</span></h3>
            <button type="button" class="icon-btn" data-ai-close-panel="1" aria-label="收起">✕</button>
          </div>
          <div class="guide-ai-quick-row">
            <button type="button" class="guide-ai-quick-pill" data-ai-quick="本阶段有哪些一旦错过就绝版的收集品或支线？">哪些漏了就绝版？</button>
            <button type="button" class="guide-ai-quick-pill" data-ai-quick="按我当前未勾选的进度，接下来 30 分钟先清哪几条最顺路？">30 分钟顺路建议</button>
            <button type="button" class="guide-ai-quick-pill" data-ai-quick="请用不剧透的方式提醒本阶段最容易卡关或踩坑的地方。">易卡关避坑提示</button>
            <button type="button" class="guide-ai-quick-pill" data-ai-quick="请联网核对本阶段是否有重制版改动、外网攻略差异或最容易漏掉的细节。">联网核对勘误 / 差异</button>
          </div>
          <div class="guide-ai-composer">
            <textarea id="ai-guide-input" class="guide-ai-textarea" placeholder="直接问卡关点、版本差异或漏掉的收集品怎么补，或上传截图（Ctrl+Enter 发送）...">${esc(aiState.askQuestion)}</textarea>
            ${thumbs ? `<div class="guide-ai-thumb-strip">${thumbs}</div>` : ''}
            <div class="guide-ai-compose-foot">
              <div class="guide-ai-attach-group">
                <label class="ai-chip-btn is-secondary" style="cursor:pointer;">
                  ${ICON_IMG}<span>传卡关截图（${aiState.askImages.length}/2）</span>
                  <input id="ai-guide-file" type="file" accept="image/png,image/jpeg,image/webp" multiple hidden />
                </label>
                <button type="button" id="ai-guide-search-toggle" class="ai-chip-btn is-secondary${aiState.askUseSearch ? ' active' : ''}" title="${aiState.askUseSearch ? '默认开启：发送后将调用 Google 搜索核对站外攻略并补充细节' : '已关闭：仅依据本页攻略正文与当前进度回答'}">联网核实：${aiState.askUseSearch ? '开' : '关'}</button>
              </div>
              <button type="button" id="ai-guide-send" class="ai-chip-btn"${aiState.askLoading ? ' disabled' : ''}>${ICON_SPARK}<span>${aiState.askLoading ? (aiState.askUseSearch ? '联网核实中...' : '思考中...') : '发送提问'}</span></button>
            </div>
          </div>
          ${aiState.askError ? `<div style="margin-top:10px;">${renderErrorBox(aiState.askError)}</div>` : ''}
          ${aiState.askResult ? `
            <div class="guide-ai-answer">
              ${renderAskSearchBadge(aiState.askResult)}
              ${renderRichText(aiState.askResult.answer)}
              ${jumpChips}
              ${renderSources(aiState.askResult.sources)}
            </div>
          ` : ''}
        </section>
      `;
    } else if (active === 'audit') {
      const res = aiState.auditResult;
      const issuesHtml = res && Array.isArray(res.issues)
        ? (res.issues.length
            ? `<div class="ai-audit-list">${res.issues.map((it) => `
                <div class="ai-audit-item sev-${esc(it.severity || 'warn')}">
                  <strong>${esc(it.mapFile || '路线图')} · ${esc(it.summary || '')}</strong>
                  ${it.suggestion ? `<div style="color:var(--muted);margin-top:2px;">建议：${esc(it.suggestion)}</div>` : ''}
                </div>
              `).join('')}</div>`
            : '<div class="ai-notice-box" style="margin-top:10px;">未发现明显漏标、跳号或图文冲突。</div>')
        : '';

      panelHtml = `
        <section class="guide-ai-panel">
          <div class="guide-ai-panel-head">
            <h3>${ICON_MAP}<span>路线图视觉交叉自检</span></h3>
            <div class="dossier-head-actions">
              <button type="button" id="ai-audit-run" class="ai-chip-btn"${aiState.auditLoading ? ' disabled' : ''}>${aiState.auditLoading ? '核对中...' : (res ? '重新核对' : '开始核对')}</button>
              <button type="button" class="icon-btn" data-ai-close-panel="1" aria-label="收起">✕</button>
            </div>
          </div>
          <p class="ai-plan-summary" style="margin-bottom:8px;">把本阶段 ${stage.maps ? stage.maps.length : 0} 张 .webp 路线图与清单/正文一起交给 Gemini 视觉比对，检查序号漏标、错位及错别字。</p>
          ${aiState.auditError ? renderErrorBox(aiState.auditError) : ''}
          ${res ? `
            <div class="guide-ai-answer">
              <div class="ai-award-drawer-head">
                <span class="ai-audit-score-pill${res.score < 85 ? ' warn' : ''}">质检评分 ${res.score} / 100</span>
                <span style="font-size:11.5px;color:var(--muted);">已核对：${esc((res.mapsChecked || []).join('、'))}</span>
              </div>
              <div class="ai-rich-text"><p>${esc(res.summary || '')}</p></div>
              ${issuesHtml}
            </div>
          ` : ''}
        </section>
      `;
    } else if (active === 'draft') {
      const res = aiState.draftResult;
      panelHtml = `
        <section class="guide-ai-panel">
          <div class="guide-ai-panel-head">
            <h3>${ICON_NEWS}<span>新版本情报草稿助手</span></h3>
            <div class="dossier-head-actions">
              <button type="button" id="ai-draft-run" class="ai-chip-btn"${aiState.draftLoading ? ' disabled' : ''}>${aiState.draftLoading ? '联网检索中...' : (res ? '重新生成' : '联网拉取草稿')}</button>
              <button type="button" class="icon-btn" data-ai-close-panel="1" aria-label="收起">✕</button>
            </div>
          </div>
          <p class="ai-plan-summary" style="margin-bottom:8px;">联网汇总最新限时活动、截止日期、图纸与兑换码草稿（仅作待复核参考，不会自动改动线上攻略文件）。</p>
          ${aiState.draftError ? renderErrorBox(aiState.draftError) : ''}
          ${res ? `
            <div class="guide-ai-answer">
              <div class="ai-notice-box" style="margin-bottom:10px;">${esc(res.disclaimer || '')}</div>
              <div class="ai-award-drawer-head">
                <strong>${esc(res.title || '')}</strong>
                <button type="button" id="ai-draft-copy" class="ai-chip-btn is-secondary">复制草稿 JSON</button>
              </div>
              ${renderRichText(res.markdown || '')}
              ${Array.isArray(res.checklistDraft) && res.checklistDraft.length ? `<pre class="ai-draft-pre">${esc(JSON.stringify(res.checklistDraft, null, 2))}</pre>` : ''}
              ${renderSources(res.sources)}
            </div>
          ` : ''}
        </section>
      `;
    }

    const ttsBarHtml = aiState.ttsInfo ? `
      <div class="ai-tts-bar">
        <span class="ai-tts-script">${esc(aiState.ttsInfo.script)}${aiState.ttsInfo.fallbackReason ? ` <span style="color:var(--muted);">（${esc(aiState.ttsInfo.fallbackReason)}）</span>` : ''}</span>
        <button type="button" id="ai-tts-stop" class="ai-inline-link-btn">${aiState.ttsPlaying ? '停止' : '关闭'}</button>
      </div>
    ` : '';

    mount.innerHTML = `
      <div class="guide-ai-bar" role="region" aria-label="Gemini 伴游工具">
        <span class="guide-ai-bar-label">${ICON_SPARK}<span>Gemini 伴游</span></span>
        <button type="button" class="ai-chip-btn${active === 'ask' ? ' active' : ''}" data-ai-toggle="ask">${ICON_SPARK}<span>伴游问答 / 截图</span></button>
        <button type="button" id="ai-btn-tts" class="ai-chip-btn is-secondary${aiState.ttsPlaying ? ' active' : ''}"${aiState.ttsLoading ? ' disabled' : ''}>${ICON_MIC}<span>${ttsBtnLabel}</span></button>
        ${hasMaps ? `<button type="button" class="ai-chip-btn is-secondary${active === 'audit' ? ' active' : ''}" data-ai-toggle="audit">${ICON_MAP}<span>核对路线图</span></button>` : ''}
        ${isVersioned ? `<button type="button" class="ai-chip-btn is-secondary${active === 'draft' ? ' active' : ''}" data-ai-toggle="draft">${ICON_NEWS}<span>新版本情报草稿</span></button>` : ''}
      </div>
      ${ttsBarHtml}
      ${panelHtml}
    `;

    bindConfigButtons(mount);

    mount.querySelectorAll('[data-ai-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = btn.getAttribute('data-ai-toggle');
        aiState.activeGuidePanel = aiState.activeGuidePanel === target ? null : target;
        renderGuideTools(mount, game, stage);
        if (aiState.activeGuidePanel === 'audit' && !aiState.auditResult && !aiState.auditLoading) {
          // Wait for explicit click so user never accidentally burns image tokens
        }
      });
    });

    mount.querySelectorAll('[data-ai-close-panel]').forEach((btn) => {
      btn.addEventListener('click', () => {
        aiState.activeGuidePanel = null;
        renderGuideTools(mount, game, stage);
      });
    });

    const ttsBtn = $('ai-btn-tts');
    if (ttsBtn) {
      ttsBtn.addEventListener('click', async () => {
        if (aiState.ttsPlaying) {
          stopTts();
          aiState.ttsInfo = null;
          renderGuideTools(mount, game, stage);
          return;
        }
        aiState.ttsLoading = true;
        renderGuideTools(mount, game, stage);
        try {
          const res = await postJson('/api/ai/guide/tts', { gameId: game.id, stageId: stage.id });
          aiState.ttsLoading = false;
          aiState.ttsInfo = { script: res.script || '', fallbackReason: res.fallbackReason || '' };
          if (res.mode === 'gemini_tts' && res.audioB64) {
            stopTts();
            const audio = new Audio(`data:${res.mimeType || 'audio/wav'};base64,${res.audioB64}`);
            aiState.ttsAudio = audio;
            aiState.ttsPlaying = true;
            audio.onended = () => {
              aiState.ttsPlaying = false;
              renderGuideTools(mount, game, stage);
            };
            audio.onerror = () => {
              aiState.ttsPlaying = false;
              renderGuideTools(mount, game, stage);
            };
            audio.play().catch(() => {
              aiState.ttsPlaying = false;
              renderGuideTools(mount, game, stage);
            });
          } else if (typeof window !== 'undefined' && window.speechSynthesis && res.script) {
            stopTts();
            const utter = new SpeechSynthesisUtterance(res.script);
            utter.lang = 'zh-CN';
            utter.rate = 1.02;
            aiState.ttsPlaying = true;
            utter.onend = () => {
              aiState.ttsPlaying = false;
              renderGuideTools(mount, game, stage);
            };
            utter.onerror = () => {
              aiState.ttsPlaying = false;
              renderGuideTools(mount, game, stage);
            };
            window.speechSynthesis.speak(utter);
          }
        } catch (err) {
          aiState.ttsLoading = false;
          aiState.ttsInfo = { script: err.message || '播报失败。', fallbackReason: '' };
        }
        renderGuideTools(mount, game, stage);
      });
    }

    if ($('ai-tts-stop')) {
      $('ai-tts-stop').addEventListener('click', () => {
        stopTts();
        aiState.ttsInfo = null;
        renderGuideTools(mount, game, stage);
      });
    }

    // Companion Q&A bindings
    const inputEl = $('ai-guide-input');
    if (inputEl) {
      inputEl.addEventListener('input', (e) => {
        aiState.askQuestion = e.target.value;
      });
      inputEl.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !aiState.askLoading) {
          e.preventDefault();
          const sendBtn = $('ai-guide-send');
          if (sendBtn) sendBtn.click();
        }
      });
    }
    mount.querySelectorAll('[data-ai-quick]').forEach((btn) => {
      btn.addEventListener('click', () => {
        aiState.askQuestion = btn.getAttribute('data-ai-quick') || '';
        const box = $('ai-guide-input');
        if (box) box.value = aiState.askQuestion;
      });
    });
    const fileEl = $('ai-guide-file');
    if (fileEl) {
      fileEl.addEventListener('change', async (e) => {
        const files = Array.from(e.target.files || []).slice(0, 2 - aiState.askImages.length);
        for (const f of files) {
          try {
            const compressed = await compressImageFile(f);
            aiState.askImages.push(compressed);
          } catch (_) {}
        }
        renderGuideTools(mount, game, stage);
      });
    }
    mount.querySelectorAll('[data-ai-rm-img]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.getAttribute('data-ai-rm-img'));
        aiState.askImages.splice(idx, 1);
        renderGuideTools(mount, game, stage);
      });
    });
    if ($('ai-guide-search-toggle')) {
      $('ai-guide-search-toggle').addEventListener('click', () => {
        aiState.askUseSearch = !aiState.askUseSearch;
        renderGuideTools(mount, game, stage);
      });
    }
    if ($('ai-guide-send')) {
      $('ai-guide-send').addEventListener('click', async () => {
        const reqKey = aiState.guideKey;
        aiState.askLoading = true;
        aiState.askError = '';
        renderGuideTools(mount, game, stage);
        try {
          const res = await postJson('/api/ai/guide/ask', {
            gameId: game.id,
            stageId: stage.id,
            question: aiState.askQuestion,
            useSearch: aiState.askUseSearch,
            images: aiState.askImages.map((im) => ({ mimeType: im.mimeType, dataB64: im.dataB64 })),
          });
          if (aiState.guideKey !== reqKey) return;
          aiState.askResult = res;
        } catch (err) {
          if (aiState.guideKey !== reqKey) return;
          aiState.askError = err.message;
        } finally {
          if (aiState.guideKey !== reqKey) return;
          aiState.askLoading = false;
          renderGuideTools(mount, game, stage);
        }
      });
    }
    mount.querySelectorAll('[data-ai-jump-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('data-ai-jump-id');
        const target = Array.from(document.querySelectorAll('[data-sync-id]')).find((el) => el.getAttribute('data-sync-id') === id);
        if (target) {
          target.scrollIntoView({ behavior: 'smooth', block: 'center' });
          target.classList.add('ai-flash-highlight');
          setTimeout(() => target.classList.remove('ai-flash-highlight'), 1400);
        }
      });
    });

    // Map Audit
    if ($('ai-audit-run')) {
      $('ai-audit-run').addEventListener('click', async () => {
        aiState.auditLoading = true;
        aiState.auditError = '';
        renderGuideTools(mount, game, stage);
        try {
          aiState.auditResult = await postJson('/api/ai/guide/audit-maps', { gameId: game.id, stageId: stage.id });
        } catch (err) {
          aiState.auditError = err.message;
        } finally {
          aiState.auditLoading = false;
          renderGuideTools(mount, game, stage);
        }
      });
    }

    // Version Draft
    if ($('ai-draft-run')) {
      $('ai-draft-run').addEventListener('click', async () => {
        aiState.draftLoading = true;
        aiState.draftError = '';
        renderGuideTools(mount, game, stage);
        try {
          aiState.draftResult = await postJson('/api/ai/guide/draft-version', {
            gameId: game.id,
            versionHint: (game.meta && game.meta.currentVersion) || '',
            force: !!aiState.draftResult,
          });
        } catch (err) {
          aiState.draftError = err.message;
        } finally {
          aiState.draftLoading = false;
          renderGuideTools(mount, game, stage);
        }
      });
    }
    if ($('ai-draft-copy') && aiState.draftResult) {
      $('ai-draft-copy').addEventListener('click', () => {
        const txt = JSON.stringify(aiState.draftResult, null, 2);
        const btn = $('ai-draft-copy');
        const done = () => {
          btn.textContent = '已复制 JSON';
          setTimeout(() => { btn.textContent = '复制草稿 JSON'; }, 1600);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(txt).then(done, () => {});
        }
      });
    }
  }

  // =========================================================================
  // 2, 3, 4. Library Detail Awards AI (Plan + Grounded Lookup + 3-Level Hints)
  // =========================================================================
  async function loadAwardsAiCache(gameId) {
    if (!gameId) return;
    if (aiState.detailGameId !== gameId) {
      aiState.detailGameId = gameId;
      aiState.plan = null;
      aiState.planError = '';
      aiState.planCatFilter = 'all';
      aiState.lookups = {};
      aiState.lookupOpen = {};
      aiState.lookupLoading = {};
      aiState.lookupErrors = {};
      aiState.hints = {};
      aiState.hintOpen = {};
      aiState.hintLoading = {};
      aiState.hintErrors = {};
      aiState.cachedHintIds = new Set();
    }
    try {
      const data = await getJson(`/api/ai/awards/cache?gameId=${encodeURIComponent(gameId)}`);
      if (aiState.detailGameId !== gameId) return;
      if (data.plan) aiState.plan = data.plan;
      if (data.lookups && typeof data.lookups === 'object') {
        aiState.lookups = { ...data.lookups, ...aiState.lookups };
      }
      if (Array.isArray(data.cachedHintIds)) {
        aiState.cachedHintIds = new Set(data.cachedHintIds);
      }
      deps.rerenderAwards();
    } catch (_) {}
  }

  function getPlanTagsForAward(awardId) {
    if (!aiState.plan || !aiState.plan.tags) return null;
    return aiState.plan.tags[awardId] || null;
  }

  function renderPlanHeaderButton(gameId) {
    const label = aiState.planLoading
      ? '体检中...'
      : (aiState.plan ? '更新补杯体检' : 'AI 补杯体检');
    return `<button id="btn-ai-plan" type="button" class="ai-chip-btn"${aiState.planLoading ? ' disabled' : ''}>${ICON_SHIELD}<span>${label}</span></button>`;
  }

  function renderPlanShowcase() {
    if (!aiState.plan && !aiState.planError && !aiState.planLoading) return '';
    if (aiState.planError) {
      return `<div style="margin:12px 0;">${renderErrorBox(aiState.planError)}</div>`;
    }
    if (aiState.planLoading && !aiState.plan) {
      return `<div class="ai-plan-card"><div class="ai-loading-pulse">${ICON_SPARK}<span>Gemini 正在联网体检全部未解锁奖杯/成就并规划路线...</span></div></div>`;
    }
    const plan = aiState.plan;
    const catCounts = {};
    Object.values(plan.tags || {}).forEach((t) => {
      (t.categories || []).forEach((c) => {
        catCounts[c] = (catCounts[c] || 0) + 1;
      });
    });
    const catKeys = Object.keys(catCounts);
    const catBar = catKeys.length ? `
      <div class="ai-plan-cats">
        <button type="button" class="filter-pill${aiState.planCatFilter === 'all' ? ' active' : ''}" data-ai-plan-cat="all">全部标记</button>
        ${catKeys.map((k) => `<button type="button" class="filter-pill${aiState.planCatFilter === k ? ' active' : ''}" data-ai-plan-cat="${esc(k)}">${esc(CAT_LABELS[k] || k)} <span class="filter-pill-count">${catCounts[k]}</span></button>`).join('')}
      </div>
    ` : '';
    const stepsHtml = Array.isArray(plan.roadmap) && plan.roadmap.length
      ? `<div class="ai-plan-steps">${plan.roadmap.map((s) => `
          <div class="ai-plan-step">
            <div class="ai-plan-step-title">${esc(s.phase || '推进阶段')}</div>
            <div class="ai-plan-step-body">${esc(s.advice || '')}</div>
          </div>
        `).join('')}</div>`
      : '';
    return `
      <section class="ai-plan-card">
        <div class="ai-plan-head">
          <div class="ai-plan-title">${ICON_SHIELD}<span>补杯体检与剩余路线</span>${plan.estimatedRemainingHours ? `<span class="provider-tag">预计 ${esc(plan.estimatedRemainingHours)}</span>` : ''}${plan.stale ? '<span class="ai-risk-badge cat-difficulty">有新解锁可更新</span>' : ''}</div>
          <button type="button" class="ai-chip-btn is-secondary" id="btn-ai-plan-clear-cat" style="${aiState.planCatFilter === 'all' ? 'display:none;' : ''}">清除风险筛选</button>
        </div>
        <p class="ai-plan-summary">${esc(plan.summary || '')}</p>
        ${catBar}
        ${stepsHtml}
        ${renderSources(plan.sources)}
      </section>
    `;
  }

  function renderAwardRiskBadges(awardId) {
    const info = getPlanTagsForAward(awardId);
    if (!info || !Array.isArray(info.categories) || !info.categories.length) return '';
    return `<div class="ai-risk-badges" title="${esc(info.note || '')}">${info.categories.map((c) => `<span class="ai-risk-badge cat-${esc(c)}">${esc(CAT_LABELS[c] || c)}</span>`).join('')}</div>`;
  }

  function renderAwardCardAiButtons(item, isHiddenMasked) {
    if (item.earned) return '';
    const parts = [];
    if (isHiddenMasked) {
      const open = !!aiState.hintOpen[item.id];
      const lbl = aiState.hintLoading[item.id] ? '生成中...' : (open ? '收起提示' : (aiState.cachedHintIds.has(item.id) ? '查看提示' : '给点提示'));
      parts.push(`<button type="button" class="award-lookup-btn ai-inline-btn" data-ai-hint-id="${esc(item.id)}">${ICON_SPARK}<span>${lbl}</span></button>`);
    } else {
      const open = !!aiState.lookupOpen[item.id];
      const lbl = aiState.lookupLoading[item.id] ? '查询中...' : (open ? '收起速查' : (aiState.lookups[item.id] ? '速查已存' : '站内速查'));
      parts.push(`<button type="button" class="award-lookup-btn ai-inline-btn" data-ai-lookup-id="${esc(item.id)}">${ICON_SPARK}<span>${lbl}</span></button>`);
    }
    return parts.join('');
  }

  function renderAwardCardDrawer(item) {
    const id = item.id;
    const chunks = [];

    if (aiState.hintOpen[id]) {
      const err = aiState.hintErrors[id];
      const loading = aiState.hintLoading[id];
      const h = aiState.hints[id];
      let body = '';
      if (loading && !h) {
        body = `<div class="ai-loading-pulse">${ICON_SPARK}<span>正在生成防剧透渐进提示...</span></div>`;
      } else if (err) {
        body = renderErrorBox(err);
      } else if (h) {
        const tiers = [];
        if (h.hints && h.hints.level1) tiers.push(`<div class="ai-hint-tier"><strong>第 1 级 · 大致阶段 / 区域</strong>${esc(h.hints.level1)}</div>`);
        if (h.hints && h.hints.level2) tiers.push(`<div class="ai-hint-tier"><strong>第 2 级 · 触发方向</strong>${esc(h.hints.level2)}</div>`);
        if (h.hints && h.hints.level3) tiers.push(`<div class="ai-hint-tier"><strong>第 3 级 · 完整解法</strong>${esc(h.hints.level3)}</div>`);
        const nextBtn = h.level < 3
          ? `<button type="button" class="ai-chip-btn" style="margin-top:8px;" data-ai-hint-next="${esc(id)}" data-ai-hint-lv="${h.level + 1}"${loading ? ' disabled' : ''}>${loading ? '解锁中...' : (h.level === 1 ? '再给一点提示（第 2 级）' : '查看完整步骤（第 3 级）')}</button>`
          : '';
        body = `${tiers.join('')}${nextBtn}${h.level >= 3 ? renderSources(h.sources) : ''}`;
      }
      chunks.push(`<div class="ai-award-drawer"><div class="ai-award-drawer-head"><strong>防剧透渐进提示</strong><button type="button" class="ai-inline-link-btn" data-ai-hint-close="${esc(id)}">收起</button></div>${body}</div>`);
    }

    if (aiState.lookupOpen[id]) {
      const err = aiState.lookupErrors[id];
      const loading = aiState.lookupLoading[id];
      const data = aiState.lookups[id];
      let body = '';
      if (loading && !data) {
        body = `<div class="ai-loading-pulse">${ICON_SPARK}<span>正在联网核实解锁条件...</span></div>`;
      } else if (err) {
        body = renderErrorBox(err);
      } else if (data) {
        const pills = [
          data.missable ? '<span class="ai-risk-badge cat-missable">易错过</span>' : '<span class="ai-risk-badge cat-story">不易错过</span>',
          data.difficulty ? `<span class="ai-risk-badge">${esc(data.difficulty)}</span>` : '',
          data.estimatedTime ? `<span class="ai-risk-badge">${esc(data.estimatedTime)}</span>` : '',
          data.cached ? '<span class="ai-risk-badge">已缓存</span>' : '',
        ].filter(Boolean).join('');
        const pre = Array.isArray(data.prerequisites) && data.prerequisites.length
          ? `<div style="margin-top:5px;color:var(--muted);"><strong>前置：</strong>${esc(data.prerequisites.join('；'))}</div>`
          : '';
        const steps = Array.isArray(data.steps) && data.steps.length
          ? `<ol class="ai-award-steps">${data.steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol>`
          : '';
        const tips = data.tips ? `<div style="margin-top:6px;color:var(--muted);"><strong>提示：</strong>${esc(data.tips)}</div>` : '';
        body = `
          <div class="ai-award-drawer-head">
            <div class="ai-award-meta-pills">${pills}</div>
            <button type="button" class="ai-inline-link-btn" data-ai-lookup-refresh="${esc(id)}">联网重查</button>
          </div>
          ${data.missableNote ? `<div style="color:var(--text);">${esc(data.missableNote)}</div>` : ''}
          ${pre}
          ${steps}
          ${tips}
          ${renderSources(data.sources)}
        `;
      }
      chunks.push(`<div class="ai-award-drawer">${body}</div>`);
    }

    return chunks.join('');
  }

  function matchesPlanCatFilter(awardId) {
    if (!aiState.plan || aiState.planCatFilter === 'all') return true;
    const info = getPlanTagsForAward(awardId);
    return !!(info && Array.isArray(info.categories) && info.categories.includes(aiState.planCatFilter));
  }

  function bindAwardsPanel(panel, gameId) {
    if (!panel || !gameId) return;
    bindConfigButtons(panel);

    const planBtn = $('btn-ai-plan');
    if (planBtn) {
      planBtn.addEventListener('click', async () => {
        aiState.planLoading = true;
        aiState.planError = '';
        deps.rerenderAwards();
        try {
          const res = await postJson('/api/ai/awards/plan', { gameId, force: !!aiState.plan });
          aiState.plan = res;
          aiState.planCatFilter = 'all';
        } catch (err) {
          aiState.planError = err.message;
        } finally {
          aiState.planLoading = false;
          deps.rerenderAwards();
        }
      });
    }

    panel.querySelectorAll('[data-ai-plan-cat]').forEach((btn) => {
      btn.addEventListener('click', () => {
        aiState.planCatFilter = btn.getAttribute('data-ai-plan-cat') || 'all';
        deps.rerenderAwards();
      });
    });
    if ($('btn-ai-plan-clear-cat')) {
      $('btn-ai-plan-clear-cat').addEventListener('click', () => {
        aiState.planCatFilter = 'all';
        deps.rerenderAwards();
      });
    }

    // Lookup handlers
    const runLookup = async (awardId, force) => {
      aiState.lookupOpen[awardId] = true;
      aiState.lookupLoading[awardId] = true;
      aiState.lookupErrors[awardId] = '';
      deps.rerenderAwards();
      try {
        const res = await postJson('/api/ai/awards/lookup', { gameId, awardId, force: !!force });
        aiState.lookups[awardId] = res;
      } catch (err) {
        aiState.lookupErrors[awardId] = err.message;
      } finally {
        aiState.lookupLoading[awardId] = false;
        deps.rerenderAwards();
      }
    };

    panel.querySelectorAll('[data-ai-lookup-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const awardId = btn.getAttribute('data-ai-lookup-id');
        if (aiState.lookupOpen[awardId]) {
          aiState.lookupOpen[awardId] = false;
          deps.rerenderAwards();
        } else if (aiState.lookups[awardId]) {
          aiState.lookupOpen[awardId] = true;
          deps.rerenderAwards();
        } else {
          runLookup(awardId, false);
        }
      });
    });
    panel.querySelectorAll('[data-ai-lookup-refresh]').forEach((btn) => {
      btn.addEventListener('click', () => runLookup(btn.getAttribute('data-ai-lookup-refresh'), true));
    });

    // Progressive hint handlers
    const runHint = async (awardId, level) => {
      aiState.hintOpen[awardId] = true;
      aiState.hintLoading[awardId] = true;
      aiState.hintErrors[awardId] = '';
      deps.rerenderAwards();
      try {
        const res = await postJson('/api/ai/awards/hint', { gameId, awardId, level });
        aiState.hints[awardId] = res;
        aiState.cachedHintIds.add(awardId);
      } catch (err) {
        aiState.hintErrors[awardId] = err.message;
      } finally {
        aiState.hintLoading[awardId] = false;
        deps.rerenderAwards();
      }
    };

    panel.querySelectorAll('[data-ai-hint-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const awardId = btn.getAttribute('data-ai-hint-id');
        if (aiState.hintOpen[awardId]) {
          aiState.hintOpen[awardId] = false;
          deps.rerenderAwards();
        } else if (aiState.hints[awardId]) {
          aiState.hintOpen[awardId] = true;
          deps.rerenderAwards();
        } else {
          runHint(awardId, 1);
        }
      });
    });
    panel.querySelectorAll('[data-ai-hint-next]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const awardId = btn.getAttribute('data-ai-hint-next');
        const lv = Number(btn.getAttribute('data-ai-hint-lv') || 2);
        runHint(awardId, lv);
      });
    });
    panel.querySelectorAll('[data-ai-hint-close]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const awardId = btn.getAttribute('data-ai-hint-close');
        aiState.hintOpen[awardId] = false;
        deps.rerenderAwards();
      });
    });
  }

  // =========================================================================
  // 5, 6. Library Semantic Filter, Tonight's Pick Modal, Play Report Modal
  // =========================================================================
  function getSemanticFilterIds() {
    return aiState.semanticIds;
  }

  function renderSemanticBanner() {
    const el = $('lib-ai-filter-banner');
    if (!el) return;
    if (!aiState.semanticIds && !aiState.semanticError && !aiState.semanticLoading) {
      el.classList.add('hidden');
      el.innerHTML = '';
      return;
    }
    el.classList.remove('hidden');
    if (aiState.semanticLoading) {
      el.innerHTML = `<span class="ai-loading-pulse" style="padding:0;">${ICON_SPARK}<span>Gemini 正在语义筛选藏馆...</span></span>`;
      return;
    }
    if (aiState.semanticError) {
      el.innerHTML = renderErrorBox(aiState.semanticError);
      bindConfigButtons(el);
      return;
    }
    el.innerHTML = `
      <span>${ICON_SPARK} <strong>AI 筛选：</strong>「${esc(aiState.semanticQuery)}」— ${esc(aiState.semanticSummary)}（匹配 ${aiState.semanticIds.size} 款）</span>
      <button type="button" id="btn-lib-ai-clear" class="ai-inline-link-btn">清除 AI 筛选</button>
    `;
    if ($('btn-lib-ai-clear')) {
      $('btn-lib-ai-clear').addEventListener('click', () => {
        aiState.semanticIds = null;
        aiState.semanticQuery = '';
        aiState.semanticSummary = '';
        aiState.semanticError = '';
        renderSemanticBanner();
        deps.rerenderLibrary();
      });
    }
  }

  async function runSemanticFilter() {
    const input = $('lib-search');
    const q = input ? input.value.trim() : '';
    if (!q) {
      aiState.semanticError = '请先在搜索框输入自然语言条件，例如「PS5 上 20 小时内能白金的 RPG」。';
      aiState.semanticIds = null;
      renderSemanticBanner();
      return;
    }
    aiState.semanticLoading = true;
    aiState.semanticError = '';
    aiState.semanticQuery = q;
    renderSemanticBanner();
    try {
      const res = await postJson('/api/ai/library/semantic-filter', { query: q });
      aiState.semanticIds = new Set(res.gameIds || []);
      aiState.semanticSummary = res.summary || '';
    } catch (err) {
      aiState.semanticError = err.message;
      aiState.semanticIds = null;
    } finally {
      aiState.semanticLoading = false;
      renderSemanticBanner();
      deps.rerenderLibrary();
    }
  }

  function renderRecommendModalBody() {
    const body = $('ai-rec-body');
    if (!body) return;
    let out = '';
    if (aiState.recLoading) {
      out = `<div class="ai-loading-pulse">${ICON_SPARK}<span>Gemini 正在根据你的真实时长、进度与白金难度挑选...</span></div>`;
    } else if (aiState.recError) {
      out = renderErrorBox(aiState.recError);
    } else if (aiState.recResult) {
      const r = aiState.recResult;
      out = `
        <div class="ai-report-hero" style="margin-top:12px;">
          <h4>${esc(r.headline || '为你挑选的今晚片单')}</h4>
        </div>
        <div class="ai-picks-grid">
          ${(r.picks || []).map((p) => `
            <button type="button" class="ai-pick-card" data-ai-pick-game="${esc(p.gameId)}">
              <div class="ai-pick-title">${esc(p.title)}</div>
              <div class="ai-pick-meta">
                <span class="provider-tag">${esc(String(p.platform || '').toUpperCase())}</span>
                ${p.estimatedSession ? `<span>建议时长：${esc(p.estimatedSession)}</span>` : ''}
              </div>
              <p class="ai-pick-reason">${esc(p.reason || '')}</p>
              <div class="ai-pick-action">今晚第一步：${esc(p.nextAction || '打开游戏继续推进')} →</div>
            </button>
          `).join('')}
        </div>
      `;
    }
    body.innerHTML = out;
    bindConfigButtons(body);
    body.querySelectorAll('[data-ai-pick-game]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const gid = btn.getAttribute('data-ai-pick-game');
        $('ai-rec-modal').classList.add('hidden');
        deps.openLibraryDetail(gid);
      });
    });
  }

  async function runRecommend() {
    const customEl = $('ai-rec-custom');
    const customQuery = customEl ? customEl.value.trim() : '';
    aiState.recLoading = true;
    aiState.recError = '';
    renderRecommendModalBody();
    try {
      aiState.recResult = await postJson('/api/ai/library/recommend', {
        scenario: aiState.recScenario,
        query: customQuery,
      });
    } catch (err) {
      aiState.recError = err.message;
    } finally {
      aiState.recLoading = false;
      renderRecommendModalBody();
    }
  }

  function renderReportModalBody() {
    const body = $('ai-report-body');
    if (!body) return;
    if (aiState.reportLoading && !aiState.reportResult) {
      body.innerHTML = `<div class="ai-loading-pulse">${ICON_SPARK}<span>正在汇总精确数据并撰写游玩战报...</span></div>`;
      return;
    }
    if (aiState.reportError && !aiState.reportResult) {
      body.innerHTML = renderErrorBox(aiState.reportError);
      bindConfigButtons(body);
      return;
    }
    if (!aiState.reportResult) {
      body.innerHTML = '';
      return;
    }
    const { stats, ai, notice } = aiState.reportResult;
    const platSummary = Object.entries(stats.platformCounts || {}).map(([k, v]) => `${k.toUpperCase()} ${v}`).join(' · ') || '暂无';
    const heroHtml = ai ? `
      <div class="ai-report-hero">
        <h4>${esc(ai.title || '藏馆游玩战报')}</h4>
        <p>${esc(ai.comment || '')}</p>
        ${Array.isArray(ai.topGoals) && ai.topGoals.length ? `<ol class="ai-goal-list">${ai.topGoals.map((g) => `<li>${esc(g)}</li>`).join('')}</ol>` : ''}
      </div>
    ` : (notice ? `<div class="ai-notice-box" style="margin-bottom:12px;"><span>${esc(notice)}</span><button type="button" class="ai-inline-link-btn" data-ai-open-cfg="1">去配置 AI Key</button></div>` : '');

    const rarestHtml = (stats.rarestAwards || []).length
      ? stats.rarestAwards.map((r) => `<li><span><strong>${esc(r.awardName)}</strong><br><small>${esc(r.gameTitle)}</small></span><span class="provider-tag">${r.rarityPct.toFixed(1)}%</span></li>`).join('')
      : '<li><span>本周期暂无带稀有度记录的解锁项</span></li>';
    const backlogHtml = (stats.staleBacklog || []).length
      ? stats.staleBacklog.map((b) => `<li><span><strong>${esc(b.title)}</strong><br><small>${b.progressPct !== null ? `已完成 ${b.progressPct}%` : '已开玩'}</small></span><button type="button" class="ai-inline-link-btn" data-ai-report-game="${esc(b.gameId)}">查看</button></li>`).join('')
      : '<li><span>暂未发现长期吃灰但有进度的游戏</span></li>';

    body.innerHTML = `
      ${heroHtml}
      <div class="ai-report-kpi-grid">
        <div class="ai-report-kpi"><strong>${stats.totalGames}</strong><span>藏馆总游戏（${esc(platSummary)}）</span></div>
        <div class="ai-report-kpi"><strong>${stats.totalHours}h</strong><span>累计记录时长</span></div>
        <div class="ai-report-kpi"><strong>${stats.unlockedCount}</strong><span>${esc(stats.periodLabel)}解锁奖杯/成就</span></div>
        <div class="ai-report-kpi"><strong>${stats.platinumCount}</strong><span>已白金 / 100%</span></div>
      </div>
      <div class="ai-report-cols">
        <div class="ai-report-box">
          <h5>最稀有解锁 Top 3</h5>
          <ul class="ai-report-list">${rarestHtml}</ul>
          ${stats.peakDay ? `<div style="margin-top:8px;font-size:11.5px;color:var(--muted);">最高产日期：<strong>${esc(stats.peakDay)}</strong>（${stats.peakDayCount} 项）</div>` : ''}
        </div>
        <div class="ai-report-box">
          <h5>待清清单（有进度久未碰）</h5>
          <ul class="ai-report-list">${backlogHtml}</ul>
        </div>
      </div>
    `;
    bindConfigButtons(body);
    body.querySelectorAll('[data-ai-report-game]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const gid = btn.getAttribute('data-ai-report-game');
        $('ai-report-modal').classList.add('hidden');
        deps.openLibraryDetail(gid);
      });
    });
  }

  async function loadReport(force = false) {
    aiState.reportLoading = true;
    aiState.reportError = '';
    renderReportModalBody();
    try {
      aiState.reportResult = await postJson('/api/ai/library/report', {
        period: aiState.reportPeriod,
        force: !!force,
      });
    } catch (err) {
      aiState.reportError = err.message;
    } finally {
      aiState.reportLoading = false;
      renderReportModalBody();
    }
  }

  function init(options) {
    deps = { ...deps, ...(options || {}) };

    // Semantic filter trigger
    if ($('btn-lib-ai-filter')) {
      $('btn-lib-ai-filter').addEventListener('click', runSemanticFilter);
    }

    // Recommend modal
    if ($('btn-lib-ai-recommend')) {
      $('btn-lib-ai-recommend').addEventListener('click', () => {
        $('ai-rec-modal').classList.remove('hidden');
        renderRecommendModalBody();
      });
    }
    if ($('ai-rec-close')) {
      $('ai-rec-close').addEventListener('click', () => $('ai-rec-modal').classList.add('hidden'));
    }
    if ($('ai-rec-modal')) {
      $('ai-rec-modal').addEventListener('click', (e) => {
        if (e.target === $('ai-rec-modal')) $('ai-rec-modal').classList.add('hidden');
      });
    }
    document.querySelectorAll('[data-ai-scenario]').forEach((btn) => {
      btn.addEventListener('click', () => {
        aiState.recScenario = btn.getAttribute('data-ai-scenario') || 'quick45';
        document.querySelectorAll('[data-ai-scenario]').forEach((b) => b.classList.toggle('active', b === btn));
      });
    });
    if ($('btn-ai-rec-run')) {
      $('btn-ai-rec-run').addEventListener('click', runRecommend);
    }

    // Play Report modal
    if ($('btn-lib-ai-report')) {
      $('btn-lib-ai-report').addEventListener('click', () => {
        $('ai-report-modal').classList.remove('hidden');
        loadReport(false);
      });
    }
    if ($('ai-report-close')) {
      $('ai-report-close').addEventListener('click', () => $('ai-report-modal').classList.add('hidden'));
    }
    if ($('ai-report-modal')) {
      $('ai-report-modal').addEventListener('click', (e) => {
        if (e.target === $('ai-report-modal')) $('ai-report-modal').classList.add('hidden');
      });
    }
    document.querySelectorAll('[data-ai-period]').forEach((btn) => {
      btn.addEventListener('click', () => {
        aiState.reportPeriod = btn.getAttribute('data-ai-period') || 'month';
        document.querySelectorAll('[data-ai-period]').forEach((b) => b.classList.toggle('active', b === btn));
        loadReport(false);
      });
    });
    if ($('btn-ai-report-refresh')) {
      $('btn-ai-report-refresh').addEventListener('click', () => loadReport(true));
    }
  }

  window.GuideAI = {
    init,
    mountGuideTools,
    loadAwardsAiCache,
    renderPlanHeaderButton,
    renderPlanShowcase,
    renderAwardRiskBadges,
    renderAwardCardAiButtons,
    renderAwardCardDrawer,
    matchesPlanCatFilter,
    bindAwardsPanel,
    getSemanticFilterIds,
    stopTts,
  };
})();
