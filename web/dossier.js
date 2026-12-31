/* Game Dossier Hub (Multi-Format Encyclopedia, COOP Choices, Calendar/Quizzes, Character Gallery, Trophies & Spin-offs) */
(() => {
  'use strict';

  const ICON_SVG = {
    systems: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    coop: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M12 7l1.8 3.6 4 .6-2.9 2.8.7 4-3.6-1.9L8.4 18l.7-4-2.9-2.8 4-.6L12 7z"/></svg>',
    calendar: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>',
    characters: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="9" cy="12" r="1.5" fill="currentColor"/><circle cx="15" cy="12" r="1.5" fill="currentColor"/></svg>',
    trophies: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/></svg>',
    galaxies: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8"/><ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(-24 12 12)"/><circle cx="12" cy="12" r="2" fill="currentColor"/></svg>',
    hub: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21 3 6"/><line x1="9" y1="3" x2="9" y2="18"/><line x1="15" y1="6" x2="15" y2="21"/></svg>',
    book: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    search: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
  };

  const VALID_SECTIONS = ['systems', 'coop', 'calendar', 'characters', 'trophies', 'galaxies', 'hub'];
  const VALID_GRADES = new Set(['platinum', 'gold', 'silver', 'bronze']);

  function defaultEscapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function trophyIconSvg(grade) {
    const safeGrade = VALID_GRADES.has(grade) ? grade : 'bronze';
    return `<svg class="dos-trophy-svg is-${safeGrade}" width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M19 5h-2V3H7v2H5c-1.1 0-2 .9-2 2v1c0 2.55 1.92 4.63 4.39 4.94A5.01 5.01 0 0 0 11 15.9V19H7v2h10v-2h-4v-3.1a5.01 5.01 0 0 0 3.61-2.96C19.08 12.63 21 10.55 21 8V7c0-1.1-.9-2-2-2zM5 8V7h2v3.82C5.84 10.4 5 9.3 5 8zm14 0c0 1.3-.84 2.4-2 2.82V7h2v1z"/></svg>`;
  }

  let ctx = {
    escapeHtml: defaultEscapeHtml,
    mediaUrl: (gid, file, hash) => `/content/${encodeURIComponent(gid)}/media/${encodeURIComponent(file)}${hash ? '?v=' + encodeURIComponent(hash) : ''}`,
    openStage: () => {},
    openSection: () => {},
    openLightbox: () => {},
  };

  const ui = {
    gameId: '',
    // Systems interactive state (P5R + P3R)
    bpCount: 2,
    bpRank: 3,
    techActive: '',
    bossGroup: 'all',
    bossSearch: '',
    reqCat: 'all',
    reqSearch: '',
    // COOP state
    coopFilter: 'all',
    coopSearch: '',
    coopExpanded: new Set(),
    // Calendar & Quiz state
    calMonth: 'all',
    quizKind: 'all',
    quizMonth: 'all',
    quizSearch: '',
    // Trophies state
    trophyCat: 'all',
    trophyGrade: 'all',
    trophySearch: '',
    // Astro Bot state
    abPowerCat: 'all',
    abPowerSearch: '',
    abGalaxy: 'all',
    abLevelFilter: 'all',
    abLevelSearch: '',
  };

  function esc(s) {
    return ctx.escapeHtml(s == null ? '' : String(s));
  }

  function ensureScope(gameId) {
    if (ui.gameId !== gameId) {
      ui.gameId = gameId;
      ui.bpCount = 2;
      ui.bpRank = 3;
      ui.techActive = '';
      ui.bossGroup = 'all';
      ui.bossSearch = '';
      ui.reqCat = 'all';
      ui.reqSearch = '';
      ui.coopFilter = 'all';
      ui.coopSearch = '';
      ui.coopExpanded = new Set();
      ui.calMonth = 'all';
      ui.quizKind = 'all';
      ui.quizMonth = 'all';
      ui.quizSearch = '';
      ui.trophyCat = 'all';
      ui.trophyGrade = 'all';
      ui.trophySearch = '';
      ui.abPowerCat = 'all';
      ui.abPowerSearch = '';
      ui.abGalaxy = 'all';
      ui.abLevelFilter = 'all';
      ui.abLevelSearch = '';
    }
  }

  function getIcon(id) {
    return Object.prototype.hasOwnProperty.call(ICON_SVG, id) ? ICON_SVG[id] : ICON_SVG.book;
  }

  function normalizeSection(game, sectionId) {
    const rawSections = (game && game.meta && game.meta.dossier && Array.isArray(game.meta.dossier.sections))
      ? game.meta.dossier.sections.map((s) => s && s.id).filter((id) => VALID_SECTIONS.includes(id))
      : VALID_SECTIONS;
    const allowed = rawSections.length ? rawSections : VALID_SECTIONS;
    return allowed.includes(sectionId) ? sectionId : allowed[0];
  }

  function renderHeroPillsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    if (dossier && dossier.systems && dossier.systems.kind === 'astro-bot') {
      const all = (game && game.allChecklist) || [];
      let botsDone = 0;
      let puzzlesDone = 0;
      let warpsDone = 0;
      all.forEach((it) => {
        if (!it || !it.id || !checked[it.id]) return;
        const val = Number(it.metricValue || 1);
        if (it.metric === 'bots') botsDone += val;
        else if (it.metric === 'puzzles') puzzlesDone += val;
        else if (it.metric === 'warps') warpsDone += val;
      });
      const trophiesTotal = (dossier.trophies || []).length;
      return `
        <span class="dos-stat-pill is-accent"><strong>${botsDone}/301</strong><span>本篇机器人</span></span>
        <span class="dos-stat-pill"><strong>${puzzlesDone}/120</strong><span>母舰拼图</span></span>
        <span class="dos-stat-pill"><strong>${warpsDone}/10</strong><span>失落旋涡</span></span>
        <span class="dos-stat-pill"><strong>${trophiesTotal}</strong><span>全奖杯图鉴</span></span>
      `;
    }
    const sls = dossier.socialLinks || [];
    const slMax = sls.filter((s) => s.maxCheckId && checked[s.maxCheckId]).length;
    const slUnl = sls.filter((s) => (s.unlockCheckId && checked[s.unlockCheckId]) || (s.maxCheckId && checked[s.maxCheckId])).length;
    return `
      <span class="dos-stat-pill"><strong>${slUnl}/${sls.length}</strong><span>社群建联</span></span>
      <span class="dos-stat-pill is-accent"><strong>${slMax}/${sls.length}</strong><span>社群 MAX</span></span>
      <span class="dos-stat-pill"><strong>${(dossier.trophies || []).length}</strong><span>白金奖杯</span></span>
    `;
  }

  function renderHeader(game, dossier, activeSection) {
    const sections = (game && game.meta && game.meta.dossier && game.meta.dossier.sections) || [];
    return `
      <section class="dos-hero">
        <div class="dos-hero-top">
          <div>
            <div class="stage-kicker">终极档案 · 专题馆</div>
            <h1>${esc(dossier.title || '游戏终极档案')}</h1>
            <p class="dos-hero-sub">${esc(dossier.subtitle || '')}</p>
          </div>
          <div class="dos-hero-pills" id="dos-hero-pills">${renderHeroPillsHtml(game, dossier)}</div>
        </div>
        <nav class="dos-nav-bar" role="tablist" aria-label="切换终极档案专题">
          ${sections.map((sec) => `
            <button type="button" role="tab" aria-selected="${sec.id === activeSection ? 'true' : 'false'}" class="dos-nav-btn${sec.id === activeSection ? ' active' : ''}" data-dos-nav="${esc(sec.id)}">
              ${getIcon(sec.id)}
              <span>${esc(sec.label)}</span>
              ${sec.badge ? `<span class="dos-nav-badge">${esc(sec.badge)}</span>` : ''}
            </button>
          `).join('')}
        </nav>
      </section>
    `;
  }

  /* ==================== 1. SYSTEMS & COMBAT ==================== */
  function renderBatonCalcResult() {
    const a = ui.bpCount;
    const b = ui.bpRank;
    const mult = 1.5 + 0.25 * (a - 1) + 0.25 * (b - 1);
    const recover = b === 1 ? '仅提升伤害（小）' : (b === 2 ? '伤害提升（中）+ 回复 HP（小）' : '伤害提升（大）+ 回复 HP（中）+ 回复 SP（小）');
    return `
      <div class="dos-bp-result">
        <div class="dos-bp-mult">×${mult.toFixed(2)}</div>
        <div class="dos-bp-meta">
          <strong>第 ${a} 次换手 · 换手 Lv.${b}</strong>
          <span>${esc(recover)}</span>
          <code>公式：1 × [1.5 + 0.25×(${a}-1) + 0.25×(${b}-1)]</code>
        </div>
      </div>
    `;
  }

  function renderP3RBossTableHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.bossSearch.trim().toLowerCase();
    const list = (sys.bossWeaknesses || []).filter((b) => {
      if (ui.bossGroup !== 'all' && b.group !== ui.bossGroup) return false;
      if (q) {
        const hay = `${b.loc} ${b.name} ${b.weak} ${b.resist} ${b.tip}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">未找到匹配的 Boss 或守门怪，试试换个楼层/名称关键词。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table">
          <thead><tr><th>位置 / 日期</th><th>敌人名称</th><th>弱点</th><th>耐性 / 无效 / 反射 / 吸收</th><th>实战避坑要点</th></tr></thead>
          <tbody>
            ${list.map((b) => `
              <tr class="${b.group === 'story' || String(b.resist).includes('反') || String(b.resist).includes('吸') ? 'is-star' : ''}">
                <td><strong>${esc(b.loc)}</strong></td>
                <td><strong>${esc(b.name)}</strong></td>
                <td class="dos-choice-cell">${esc(b.weak)}</td>
                <td>${esc(b.resist)}</td>
                <td class="dos-muted-cell">${esc(b.tip)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderP3RRequestTableHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.reqSearch.trim().toLowerCase();
    const list = (sys.elizabethRequests || []).filter((r) => {
      if (ui.reqCat !== 'all' && r.cat !== ui.reqCat) return false;
      if (q) {
        const hay = `${r.no} ${r.name} ${r.deadline} ${r.how} ${r.reward}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">未找到匹配的伊丽莎白委托。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table">
          <thead><tr><th>编号</th><th>委托名称</th><th>期限</th><th>获取 / 完成方法</th><th>奖励与解锁</th></tr></thead>
          <tbody>
            ${list.map((r) => `
              <tr class="${r.cat === 'missable' || String(r.name).includes('★') ? 'is-star' : ''}">
                <td><strong>${esc(r.no)}</strong></td>
                <td><strong>${esc(r.name)}</strong></td>
                <td><span class="dos-mini-pill">${esc(r.deadline)}</span></td>
                <td>${esc(r.how)}</td>
                <td class="dos-muted-cell">${esc(r.reward)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderP3RSystemsSection(dossier) {
    const sys = dossier.systems || {};
    const party = sys.theurgyParty || [];
    const spells = sys.fusionSpells || [];
    const dorms = sys.dormTraits || [];
    const tvs = sys.tvShopping || [];
    const ngPlus = sys.ngPlus || [];
    const bossGroups = [
      { id: 'all', label: `全部 (${(sys.bossWeaknesses || []).length})` },
      { id: 'story', label: '满月与剧情 Boss' },
      { id: 'thebel', label: '台伯勒' },
      { id: 'arqa', label: '阿尔卡' },
      { id: 'yabbashah', label: '亚巴扎' },
      { id: 'tziah', label: '茨伊阿' },
      { id: 'harabah', label: '哈拉瓦' },
      { id: 'adamah', label: '亚达玛' },
    ];
    const reqCats = [
      { id: 'all', label: `全部精选 (${(sys.elizabethRequests || []).length})` },
      { id: 'missable', label: '16 项限时/绝版' },
      { id: 'fusion', label: '合体解禁链' },
      { id: 'city', label: '高收益日常' },
      { id: 'outing', label: '伊丽莎白外出' },
      { id: 'boss', label: '终盘强敌' },
    ];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-theurgy">神通法与合体大招</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-boss-table">全 55 Boss 弱点耐性表</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-elizabeth">伊丽莎白 101 委托核心</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-dorm-tv">宿舍特性 · 32 期电视购物 · 继承</button>
      </div>

      <section id="dos-sec-theurgy" class="dos-card">
        <div class="dos-card-head">
          <h2>S.E.E.S. 全员神通法（Theurgy）& 主角 7 大合体神通法</h2>
          <span class="dos-chip">6/13 晚解禁</span>
        </div>
        <p class="dos-tip-line">${esc(sys.theurgyNote || '')}</p>
        <div class="dos-split-2">
          <div class="dos-subpanel">
            <h3>全 10 名成员充能个性与进化神通法</h3>
            <div class="dos-table-wrap">
              <table class="dos-table dos-table-tight">
                <thead><tr><th>角色</th><th>加速充能个性</th><th>初始 → 二觉神通法</th></tr></thead>
                <tbody>
                  ${party.map((p) => `
                    <tr class="${String(p.name).includes('荒垣') ? 'is-star' : ''}">
                      <td><strong>${esc(p.name)}</strong></td>
                      <td>${esc(p.trait)}</td>
                      <td class="dos-muted-cell">${esc(p.skill1)}${p.skill2 && p.skill2 !== '（无二觉）' ? ` → ${esc(p.skill2)}` : ''}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
          <div class="dos-subpanel">
            <h3>主角全 7 种合体神通法（全书登录过素材即解锁）</h3>
            <div class="dos-compact-list">
              ${spells.map((sp) => `
                <div class="dos-compact-row is-stack">
                  <div class="dos-shop-top" style="width:100%;margin-bottom:2px;">
                    <strong>${esc(sp.name)}</strong>
                    <span class="dos-mini-pill">${esc(sp.personas)}</span>
                  </div>
                  <span class="dos-muted" style="margin:0;">${esc(sp.effect)}</span>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      </section>

      <section id="dos-sec-boss-table" class="dos-card">
        <div class="dos-card-head">
          <h2>全满月剧情 Boss & 六大区块塔尔塔罗斯守卫弱点/反吸总表</h2>
          <span class="dos-chip">防反射/防吸收回血必查</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-boss-search" type="search" class="lib-input" value="${esc(ui.bossSearch)}" placeholder="搜楼层、Boss 名或弱点/反弹（如：136F、命运、212F、光反、弱火）..." />
          </div>
          <div class="dos-filter-row">
            ${bossGroups.map((g) => `<button type="button" class="filter-pill${ui.bossGroup === g.id ? ' active' : ''}" data-boss-group="${g.id}">${esc(g.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-boss-results">${renderP3RBossTableHtml(dossier)}</div>
      </section>

      <section id="dos-sec-elizabeth" class="dos-card">
        <div class="dos-card-head">
          <h2>伊丽莎白 101 项委托 · 全部 16 项限时/绝版与核心解禁链</h2>
          <span class="dos-chip">5/10 晚开放 · 80 项拿银杯</span>
        </div>
        <p class="dos-tip-line">${esc(sys.elizabethSummary || '')}</p>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-req-search" type="search" class="lib-input" value="${esc(ui.reqSearch)}" placeholder="搜索委托编号、物品或截止日期（如：#40、安全鞋、关东煮、10/2、路西法）..." />
          </div>
          <div class="dos-filter-row">
            ${reqCats.map((c) => `<button type="button" class="filter-pill${ui.reqCat === c.id ? ' active' : ''}" data-req-cat="${c.id}">${esc(c.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-req-results">${renderP3RRequestTableHtml(dossier)}</div>
      </section>

      <section id="dos-sec-dorm-tv" class="dos-card">
        <div class="dos-card-head">
          <h2>宿舍双阶段特性（3+3 升级）、全 32 期电视购物与二周目继承</h2>
          <span class="dos-chip">7/12 必买超级安全鞋</span>
        </div>
        <div class="dos-split-2">
          <div class="dos-subpanel">
            <h3>全 9 名队友宿舍活动特性（6/16 起开放）</h3>
            <p class="dos-muted">陪同一位同伴完成活动 A 满 3 次解锁 Lv.1 特性，再完成活动 B 满 3 次升级为 Lv.2 高级特性！</p>
            <div class="dos-compact-list">
              ${dorms.map((d) => `
                <div class="dos-compact-row is-stack">
                  <div class="dos-shop-top" style="width:100%;margin-bottom:2px;">
                    <strong>${esc(d.name)}</strong>
                    <span class="dos-mini-pill">${esc(d.acts)}</span>
                  </div>
                  <span class="dos-muted" style="margin:0;">${esc(d.effect)}</span>
                </div>
              `).join('')}
            </div>
          </div>
          <div class="dos-subpanel">
            <h3>全学年 32 期周日电视购物一览（★为必买/高性价比）</h3>
            <div class="dos-table-wrap" style="max-height:560px;overflow-y:auto;">
              <table class="dos-table dos-table-tight">
                <thead><tr><th>日期</th><th>商品组合</th><th>价格</th><th>实用备注</th></tr></thead>
                <tbody>
                  ${tvs.map((t) => `
                    <tr class="${String(t.note).includes('★') || String(t.items).includes('★') ? 'is-star' : ''}">
                      <td><strong>${esc(t.date)}</strong></td>
                      <td>${esc(t.items)}</td>
                      <td>${esc(t.price)}</td>
                      <td class="dos-muted-cell">${esc(t.note)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <div class="dos-ngplus-box" style="margin-top:16px;">
          <h3>通关后二周目（NG+）继承规则</h3>
          <ul>${ngPlus.map((line) => `<li>${esc(line)}</li>`).join('')}</ul>
        </div>
      </section>
    `;
  }

  /* ==================== ASTRO BOT SYSTEMS & ENCYCLOPEDIA ==================== */
  function renderAstroPowerupsHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.abPowerSearch.trim().toLowerCase();
    const list = (sys.powerups || []).filter((p) => {
      if (ui.abPowerCat !== 'all' && p.cat !== ui.abPowerCat) return false;
      if (q) {
        const hay = `${p.name} ${p.en || ''} ${p.controls || ''} ${p.levels || ''} ${p.tip || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到相关强化装备或机关道具，试试清空搜索词或切换分类。</div>';
    return `
      <div class="dos-shop-grid">
        ${list.map((p) => `
          <article class="dos-shop-card">
            <div class="dos-shop-top">
              <strong>${esc(p.name)}</strong>
              <span class="dos-mini-pill">${esc(p.controls || '')}</span>
            </div>
            ${p.en ? `<div class="dos-level-en" style="margin-bottom:4px;">${esc(p.en)} · ${esc(p.levels || '')}</div>` : ''}
            <p>${esc(p.tip || '')}</p>
          </article>
        `).join('')}
      </div>
    `;
  }

  function renderAstroSystemsSection(dossier) {
    const sys = dossier.systems || {};
    const powerCats = [
      { id: 'all', label: `全部 (${(sys.powerups || []).length})` },
      { id: 'backpack', label: '常驻背包装备' },
      { id: 'collab', label: '联名专属武器' },
      { id: 'scene', label: '场景互动机关' },
    ];
    const bosses = sys.bosses || [];
    const gmSteps = sys.greatMasterSteps || [];
    const economy = sys.economyNotes || [];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-ab-powerups">全强化装备与防坑</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-ab-bosses">星系 Boss 与五大母舰零件归属</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-ab-master">大师挑战（301）全 8 段手把手</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-ab-economy">332+14 全账目与 169 扭蛋</button>
      </div>

      <section id="dos-ab-powerups" class="dos-card">
        <div class="dos-card-head">
          <h2>全 ${(sys.powerups || []).length} 种强化装备、联名武器与高频易混机关速查</h2>
          <span class="dos-chip">按键与实机避坑</span>
        </div>
        <p class="dos-tip-line">${esc(sys.powerupsNote || '')}</p>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-ab-power-search" type="search" class="lib-input" value="${esc(ui.abPowerSearch)}" placeholder="搜索装备名、关卡或按键（如：火箭狗、吸尘器、利维坦、铜钹、沙漏）..." />
          </div>
          <div class="dos-filter-row">
            ${powerCats.map((c) => `<button type="button" class="filter-pill${ui.abPowerCat === c.id ? ' active' : ''}" data-ab-power-cat="${esc(c.id)}">${esc(c.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-ab-power-results">${renderAstroPowerupsHtml(dossier)}</div>
      </section>

      <section id="dos-ab-bosses" class="dos-card">
        <div class="dos-card-head">
          <h2>主线星系 Boss、五大母舰零件真实归属 & 终局轮盘 5 装备全解</h2>
          <span class="dos-chip">五大零件全出自联名关底！</span>
        </div>
        <p class="dos-tip-line">${esc(sys.bossesNote || '')}</p>
        <div class="dos-table-wrap">
          <table class="dos-table">
            <thead><tr><th>星系 / 关卡</th><th>Boss 名称与门槛</th><th>装备与实机多阶段破法</th><th>真正奖励与母舰零件归属</th></tr></thead>
            <tbody>
              ${bosses.map((b) => `
                <tr class="${b.star ? 'is-star' : ''}">
                  <td>
                    <strong>${esc(b.galaxy)}</strong>
                    ${b.stage ? `<div style="margin-top:4px;"><button type="button" class="mini-btn" data-dos-jump-stage="${esc(b.stage)}">阶段 ${esc(b.stage)} →</button></div>` : ''}
                  </td>
                  <td><strong>${esc(b.name)}</strong><div class="dos-muted-cell">${esc(b.req || '')}</div></td>
                  <td>${esc(b.strategy)}</td>
                  <td class="dos-choice-cell">${esc(b.reward)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </section>

      <section id="dos-ab-master" class="dos-card">
        <div class="dos-card-head">
          <h2>终极无检查点「大师挑战」（第 301 只 · 洋葱大师）全 8 段手把手攻略</h2>
          <span class="dos-chip">300 人垂直人墙登月球</span>
        </div>
        <p class="dos-tip-line">${esc(sys.greatMasterNote || '')}</p>
        <div class="dos-step-grid">
          ${gmSteps.map((st) => `
            <article class="dos-step-card${st.star ? ' is-star' : ''}">
              <div class="dos-step-head">
                <strong>${esc(st.title)}</strong>
                ${st.badge ? `<span class="dos-warn-tag">${esc(st.badge)}</span>` : ''}
              </div>
              <p>${esc(st.detail)}</p>
            </article>
          `).join('')}
        </div>
      </section>

      <section id="dos-ab-economy" class="dos-card">
        <div class="dos-card-head">
          <h2>全图鉴 332 机器人 + 14 彩蛋 VIP 总账、169 扭蛋与寻宝小鸟机制</h2>
          <span class="dos-chip">0 永久错过</span>
        </div>
        <div class="dos-ngplus-box">
          <h3>关键全局规则速览</h3>
          <ul>${economy.map((line) => `<li>${esc(line)}</li>`).join('')}</ul>
        </div>
      </section>
    `;
  }

  function renderAstroLevelsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.abLevelSearch.trim().toLowerCase();
    const list = (dossier.levels || []).filter((lv) => {
      if (ui.abGalaxy !== 'all' && lv.galaxyId !== ui.abGalaxy) return false;
      if (ui.abLevelFilter === 'warp' && !lv.warp) return false;
      if (ui.abLevelFilter === 'trophy' && !lv.trophy) return false;
      if (ui.abLevelFilter === 'pending') {
        const mainDone = !!(lv.checkId && checked[lv.checkId]);
        const warpDone = !lv.warpCheckId || !!checked[lv.warpCheckId];
        if (mainDone && warpDone) return false;
      }
      if (q) {
        const hay = `${lv.galaxy} ${lv.name} ${lv.en || ''} ${lv.powerup || ''} ${(lv.vips || []).join(' ')} ${lv.warp || ''} ${lv.trophy || ''} ${lv.note || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到关卡或 VIP 角色，试试输入作品名（如：战神、血源、古惑狼、2B、克劳德、但丁）。</div>';
    return `
      <div class="dos-level-grid">
        ${list.map((lv) => {
          const isDone = !!(lv.checkId && checked[lv.checkId]);
          const warpDone = !!(lv.warpCheckId && checked[lv.warpCheckId]);
          return `
            <article class="dos-level-card${isDone ? ' is-done' : ''}">
              <div class="dos-level-top">
                <div class="dos-level-title-block">
                  <div class="dos-level-title-row">
                    <span class="dos-mini-pill">${esc(lv.galaxy)}</span>
                    <h3>${esc(lv.name)}</h3>
                    ${isDone ? '<span class="dos-status-pill is-max">✓ 已清</span>' : ''}
                  </div>
                  ${lv.en ? `<span class="dos-level-en">${esc(lv.en)}</span>` : ''}
                </div>
                ${lv.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(lv.stage)}">阶段 ${esc(lv.stage)} →</button>` : ''}
              </div>
              <div class="dos-level-meta">
                ${lv.counts ? `<span class="dos-elem-tag">${esc(lv.counts)}</span>` : ''}
                ${lv.powerup ? `<span class="dos-mini-pill">装备：${esc(lv.powerup)}</span>` : ''}
                ${lv.trophy ? `<span class="dos-warn-tag">奖杯：${esc(lv.trophy)}</span>` : ''}
              </div>
              ${(lv.vips && lv.vips.length) ? `
                <div class="dos-vip-row">
                  ${lv.vips.map((v) => `<span class="dos-vip-tag">${esc(v)}</span>`).join('')}
                </div>
              ` : ''}
              ${lv.note ? `<p class="dos-level-note">${esc(lv.note)}</p>` : ''}
              ${lv.warp ? `<div class="dos-warp-callout"><strong>失落旋涡${warpDone ? '（✓ 已开）' : ''}：</strong>${esc(lv.warp)}</div>` : ''}
            </article>
          `;
        }).join('')}
      </div>
    `;
  }

  function renderGalaxiesSection(game, dossier) {
    const levels = dossier.levels || [];
    const galaxies = Array.isArray(dossier.galaxyFilters) && dossier.galaxyFilters.length
      ? dossier.galaxyFilters
      : [{ id: 'all', label: `全部星系 (${levels.length})` }];
    const quickFilters = [
      { id: 'all', label: '不限类型' },
      { id: 'warp', label: '含 10 处失落旋涡' },
      { id: 'trophy', label: '含专属关卡奖杯' },
      { id: 'pending', label: '仅看未勾选' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全星系 ${levels.length} 座关卡、VIP 传奇角色与 10 处失落旋涡总索引</h2>
          <span class="dos-chip">支持搜作品/角色/旋涡 · 进度实时同步</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-ab-level-search" type="search" class="lib-input" value="${esc(ui.abLevelSearch)}" placeholder="搜关卡名、VIP 角色或出处（如：但丁、奎托斯、劳拉、2B、萨菲罗斯、乌鸦、旋涡）..." />
          </div>
          <div class="dos-filter-row">
            ${galaxies.map((g) => `<button type="button" class="filter-pill${ui.abGalaxy === g.id ? ' active' : ''}" data-ab-galaxy="${esc(g.id)}">${esc(g.label)}</button>`).join('')}
          </div>
          <div class="dos-filter-row">
            ${quickFilters.map((f) => `<button type="button" class="dos-seg-btn${ui.abLevelFilter === f.id ? ' active' : ''}" data-ab-level-filter="${esc(f.id)}">${esc(f.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-ab-level-results">${renderAstroLevelsHtml(game, dossier)}</div>
      </section>
    `;
  }

  function renderHubSection(game, dossier) {
    const hubMaps = dossier.hubMaps || [];
    const hubPuzzles = dossier.hubPuzzles || [];
    const hubEggs = dossier.hubEggs || [];
    const facilities = dossier.hubFacilities || [];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-hub-maps">四大遗迹实机俯瞰图（A–J）</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-hub-puzzles">全 11 块基地拼图防漏表</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-hub-eggs">全 14 枚蛋中 VIP（含 200/250 人）</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-hub-facilities">5 大设施拼图门槛</button>
      </div>

      <section id="dos-hub-maps" class="dos-card">
        <div class="dos-card-head">
          <h2>飞船坠落点 · 四大遗迹实机俯瞰坐标图（A–J 逐点对照）</h2>
          <span class="dos-chip">点击俯瞰图全屏放大</span>
        </div>
        <p class="dos-tip-line">${esc(dossier.hubTip || '飞船坠落点常规计数为 30 机器人 + 11 拼图（最高仅需 120 机器人，另含 1 块保龄球扭蛋隐藏拼图）；四处遗迹与探奇公园共另藏 14 枚蛋中动物/特殊 VIP（含 150/200/250 人回访点），不计入 30/30 与 300 门槛计数。')}</p>
        ${hubMaps.map((hm) => {
          const imgUrl = ctx.mediaUrl(game.id, hm.file, hm.hash);
          return `
            <article class="dos-hub-zone-card">
              <div class="dos-hub-map-col">
                <button type="button" class="dos-hub-map-btn" data-dos-zoom-src="${esc(imgUrl)}" data-dos-zoom-cap="${esc(`${hm.title} · ${hm.subtitle || ''}`)}">
                  <img src="${esc(imgUrl)}" alt="${esc(hm.title)} 实机俯瞰坐标图" loading="lazy" decoding="async" />
                </button>
                <div class="dos-hub-map-cap">${esc(hm.entry || '')}</div>
              </div>
              <div class="dos-hub-table-col">
                <div class="dos-hub-zone-head">
                  <div>
                    <h3>${esc(hm.title)}</h3>
                    <span class="dos-level-en">${esc(hm.subtitle || '')}</span>
                  </div>
                  ${hm.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(hm.stage)}">阶段 ${esc(hm.stage)} →</button>` : ''}
                </div>
                <div class="dos-table-wrap">
                  <table class="dos-table dos-table-tight">
                    <thead><tr><th>坐标</th><th>门槛</th><th>产出类型</th><th>实机点位与拿法</th></tr></thead>
                    <tbody>
                      ${(hm.points || []).map((pt) => `
                        <tr class="${pt.star ? 'is-star' : ''}">
                          <td><strong>${esc(pt.code)}</strong></td>
                          <td><span class="dos-mini-pill">${esc(pt.req || '无')}</span></td>
                          <td class="dos-choice-cell">${esc(pt.reward)}</td>
                          <td>${esc(pt.how)}</td>
                        </tr>
                      `).join('')}
                    </tbody>
                  </table>
                </div>
              </div>
            </article>
          `;
        }).join('')}
      </section>

      <section id="dos-hub-puzzles" class="dos-card">
        <div class="dos-card-head">
          <h2>飞船坠落点 · 全 11 块基地拼图防漏专表（卡 119/120 必查！）</h2>
          <span class="dos-chip">头号盲点：保龄球扭蛋全倒</span>
        </div>
        <div class="dos-table-wrap">
          <table class="dos-table dos-table-tight">
            <thead><tr><th>编号</th><th>所在区域</th><th>门槛 / 前置</th><th>实机拿法</th></tr></thead>
            <tbody>
              ${hubPuzzles.map((pz) => `
                <tr class="${pz.star ? 'is-star' : ''}">
                  <td><strong>${esc(pz.no)}</strong></td>
                  <td><strong>${esc(pz.area)}</strong></td>
                  <td><span class="dos-mini-pill">${esc(pz.req)}</span></td>
                  <td>${esc(pz.how)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </section>

      <section id="dos-hub-eggs" class="dos-card">
        <div class="dos-card-head">
          <h2>飞船坠落点 · 全 14 枚蛋中动物 / 特殊 VIP 清单</h2>
          <span class="dos-chip">不计入 30/30 与 300 门槛</span>
        </div>
        <div class="dos-table-wrap">
          <table class="dos-table dos-table-tight">
            <thead><tr><th>区域与点位</th><th>所需人数</th><th>VIP 名称与出处</th><th>破蛋拿法</th></tr></thead>
            <tbody>
              ${hubEggs.map((eg) => `
                <tr class="${eg.star ? 'is-star' : ''}">
                  <td><strong>${esc(eg.loc)}</strong></td>
                  <td><span class="dos-mini-pill">${esc(eg.req)}</span></td>
                  <td class="dos-choice-cell">${esc(eg.name)}</td>
                  <td>${esc(eg.how)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </section>

      <section id="dos-hub-facilities" class="dos-card">
        <div class="dos-card-head">
          <h2>基地拼图设施解锁与奖杯里程碑</h2>
          <span class="dos-chip">16 → 120 拼图</span>
        </div>
        <div class="dos-shop-grid">
          ${facilities.map((fc) => `
            <article class="dos-shop-card">
              <div class="dos-shop-top">
                <strong>${esc(fc.name)}</strong>
                <span class="dos-mini-pill">${esc(fc.req)}</span>
              </div>
              <p>${esc(fc.note)}</p>
            </article>
          `).join('')}
        </div>
      </section>
    `;
  }

  function renderSystemsSection(dossier) {
    const sys = dossier.systems || {};
    if (sys.kind === 'p3r') return renderP3RSystemsSection(dossier);
    if (sys.kind === 'astro-bot') return renderAstroSystemsSection(dossier);
    const combos = sys.technicalCombos || [];
    const ranks = sys.technicalRanks || [];
    const outings = sys.specialOutings || [];
    const recipes = sys.twinsRecipes || [];
    const jazzDaily = sys.jazzDaily || [];
    const jazzSun = sys.jazzSundaySkills || [];
    const shops = sys.kichijojiShops || [];
    const stamps = sys.joseStamps || [];
    const bosses = sys.hiddenBosses || [];
    const ngPlus = sys.ngPlus || [];

    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-combat">换手与 TECHNICAL</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-jazz">吉祥寺与爵士俱乐部</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-velvet">双子合成与特别刑务</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-sec-bosses">三大隐藏 Boss 与继承</button>
      </div>

      <section id="dos-sec-combat" class="dos-card">
        <div class="dos-card-head">
          <h2>战斗双核心：换手倍率计算器 & TECHNICAL 异常连携</h2>
          <span class="dos-chip">实战必看</span>
        </div>

        <div class="dos-split-2">
          <div class="dos-subpanel">
            <h3>换手（Baton Pass）实时倍率计算</h3>
            <p class="dos-muted">每次击倒弱点触发 1 MORE 后可连续换手最多 3 次，在吉祥寺玩飞镖（读《跟职业选手学飞镖技巧》压 0 分）可快速把同伴换手升至 Lv.3。</p>
            <div class="dos-bp-controls">
              <div class="dos-bp-row">
                <span>连续换手次数</span>
                <div class="dos-pill-group">
                  ${[1, 2, 3].map((n) => `<button type="button" class="dos-seg-btn${ui.bpCount === n ? ' active' : ''}" data-bp-count="${n}">第 ${n} 次</button>`).join('')}
                </div>
              </div>
              <div class="dos-bp-row">
                <span>接棒同伴等级</span>
                <div class="dos-pill-group">
                  ${[1, 2, 3].map((n) => `<button type="button" class="dos-seg-btn${ui.bpRank === n ? ' active' : ''}" data-bp-rank="${n}">Lv.${n}</button>`).join('')}
                </div>
              </div>
            </div>
            <div id="dos-bp-out">${renderBatonCalcResult()}</div>
          </div>

          <div class="dos-subpanel">
            <h3>TECHNICAL 等级成长（吉祥寺台球）</h3>
            <p class="dos-muted">${esc(sys.technicalNote || '')}</p>
            <div class="dos-rank-strip">
              ${ranks.map((r, i) => `
                <div class="dos-rank-tile${i === 3 ? ' is-peak' : ''}">
                  <strong>${esc(r.rank)}</strong>
                  <span>${esc(r.effect)}</span>
                </div>
              `).join('')}
            </div>
          </div>
        </div>

        <h3 class="dos-subhead">12 种异常状态 → TECHNICAL 触发属性速查</h3>
        <div class="dos-tech-grid">
          ${combos.map((c) => `
            <div class="dos-tech-card${ui.techActive === c.status ? ' active' : ''}" data-tech-status="${esc(c.status)}">
              <div class="dos-tech-top">
                <strong class="dos-tech-name">${esc(c.status)}</strong>
                <div class="dos-tech-triggers">
                  ${(c.triggers || []).map((t) => `<span class="dos-elem-tag${String(t || '').includes('*') ? ' is-book' : ''}">${esc(t)}</span>`).join('')}
                </div>
              </div>
              <p>${esc(c.effect)}</p>
            </div>
          `).join('')}
        </div>
      </section>

      <section id="dos-sec-jazz" class="dos-card">
        <div class="dos-card-head">
          <h2>吉祥寺设施、约瑟印章与爵士俱乐部周日神技</h2>
          <span class="dos-chip">正义 R4 解锁爵士</span>
        </div>

        <div class="dos-split-2">
          <div class="dos-subpanel">
            <h3>爵士俱乐部每日鸡尾酒属性</h3>
            <p class="dos-muted">入场 3,000 日元，指定同伴好感 +1 并永久强化其人格面具属性；<strong>歌手驻唱日强化幅度翻倍（×2）</strong>！</p>
            <div class="dos-compact-list">
              ${jazzDaily.map((d) => `
                <div class="dos-compact-row">
                  <span class="dos-day-badge">${esc(d.day)}</span>
                  <span>${esc(d.effect)}</span>
                </div>
              `).join('')}
            </div>

            <h3 style="margin-top:18px;">印象空间 · 约瑟认知变化（印章 PT）</h3>
            <div class="dos-compact-list">
              ${stamps.map((s) => `
                <div class="dos-compact-row is-stack">
                  <strong>${esc(s.type)} · ${esc(s.range)}</strong>
                  <span class="dos-muted">${esc(s.cost)}</span>
                </div>
              `).join('')}
            </div>
          </div>

          <div class="dos-subpanel">
            <h3>周日同伴限定神技完整排期（别错过 9/4、9/25、12/4、1/22！）</h3>
            <div class="dos-table-wrap">
              <table class="dos-table">
                <thead><tr><th>日期</th><th>习得技能</th><th>推荐与可学对象</th></tr></thead>
                <tbody>
                  ${jazzSun.map((s) => `
                    <tr class="${String(s.skill || '').includes('★') ? 'is-star' : ''}">
                      <td><strong>${esc(s.date)}</strong></td>
                      <td><strong>${esc(s.skill)}</strong></td>
                      <td>${esc(s.who)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <h3 class="dos-subhead">吉祥寺核心功能店铺一览</h3>
        <div class="dos-shop-grid">
          ${shops.map((sh) => `
            <div class="dos-shop-card">
              <div class="dos-shop-top">
                <strong>${esc(sh.name)}</strong>
                <span class="dos-mini-pill">${esc(sh.time)}</span>
              </div>
              <p>${esc(sh.note)}</p>
            </div>
          `).join('')}
        </div>
      </section>

      <section id="dos-sec-velvet" class="dos-card">
        <div class="dos-card-head">
          <h2>天鹅绒房间 · 双子力量 R0→R10 精确合成表 & 13 次特别刑务</h2>
          <span class="dos-chip">12/22 前冲满力量</span>
        </div>

        <div class="dos-table-wrap">
          <table class="dos-table">
            <thead><tr><th>阶级</th><th>指定面具与技能</th><th>P5R 实核合成路线</th><th>素材获取处</th></tr></thead>
            <tbody>
              ${recipes.map((r) => `
                <tr>
                  <td><strong>${esc(r.rank)}</strong></td>
                  <td><strong>${esc(r.target)}</strong></td>
                  <td>${esc(r.recipe)}</td>
                  <td class="dos-muted-cell">${esc(r.source)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>

        <h3 class="dos-subhead">双子「特别刑务」全部 13 次出游时间与技能卡奖励（记得先找祐介复制！）</h3>
        <div class="dos-outing-grid">
          ${outings.map((o) => `
            <div class="dos-outing-card${o.no >= 12 ? ' is-star' : ''}">
              <span class="dos-outing-no">#${esc(String(o.no ?? '').padStart(2, '0'))}</span>
              <div class="dos-outing-body">
                <strong>${esc(o.place)}</strong>
                <span class="dos-muted">${esc(o.date)}</span>
                <span class="dos-reward-tag">${esc(o.reward)}</span>
              </div>
            </div>
          `).join('')}
        </div>
      </section>

      <section id="dos-sec-bosses" class="dos-card">
        <div class="dos-card-head">
          <h2>三大隐藏 Boss 终极战术 & 二周目继承清单</h2>
          <span class="dos-chip">不计入白金奖杯</span>
        </div>

        <div class="dos-boss-grid">
          ${bosses.map((b) => `
            <article class="dos-boss-card">
              <div class="dos-boss-top">
                <h3>${esc(b.name)}</h3>
                <span class="dos-boss-badge">${esc(b.badge)}</span>
              </div>
              <div class="dos-boss-unlock"><strong>触发条件：</strong>${esc(b.unlock)}</div>
              <p>${esc(b.strategy)}</p>
            </article>
          `).join('')}
        </div>

        <div class="dos-ngplus-box">
          <h3>通关后二周目（NG+）继承清单</h3>
          <ul>
            ${ngPlus.map((line) => `<li>${esc(line)}</li>`).join('')}
          </ul>
        </div>
      </section>
    `;
  }

  /* ==================== 2. 23 CONFIDANTS ==================== */
  function getFilteredCoops(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.coopSearch.trim().toLowerCase();
    return (dossier.socialLinks || []).filter((sl) => {
      const isMax = !!(sl.maxCheckId && checked[sl.maxCheckId]);
      if (ui.coopFilter === 'pending') {
        if (isMax) return false;
      } else if (ui.coopFilter === 'warning') {
        if (!sl.warning) return false;
      } else if (ui.coopFilter !== 'all' && sl.category !== ui.coopFilter) {
        return false;
      }
      if (q) {
        const hay = `${sl.roman} ${sl.arcana} ${sl.name} ${sl.unlock} ${sl.highlight} ${sl.warning || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderCoopCardsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const list = getFilteredCoops(game, dossier);
    if (!list.length) {
      return '<div class="dos-empty">没有符合当前筛选条件的社群 / 协助人，试试清空搜索词或切换分类。</div>';
    }
    const catLabelMap = { party: '怪盗团', school: '校内社群', town: '城市协助', night: '夜间专属', auto: '剧情自动' };
    (dossier.coopCategories || []).forEach((c) => {
      if (c && c.id && c.label && !['all', 'pending', 'warning'].includes(c.id)) {
        catLabelMap[c.id] = c.label;
      }
    });
    return `
      <div class="dos-coop-grid">
        ${list.map((sl) => {
          const isMax = !!(sl.maxCheckId && checked[sl.maxCheckId]);
          const isUnl = isMax || !!(sl.unlockCheckId && checked[sl.unlockCheckId]);
          const key = sl.arcana;
          const isOpen = ui.coopExpanded.has(key);
          const statusTxt = isMax ? '✓ 已 MAX' : (isUnl ? '已建联' : '待建联');
          const statusCls = isMax ? 'is-max' : (isUnl ? 'is-unlocked' : '');
          const catTxt = catLabelMap[sl.category] || '城镇社群';
          return `
            <article class="dos-coop-card${isMax ? ' is-max' : ''}${isOpen ? ' is-open' : ''}" data-coop-key="${esc(key)}">
              <div class="dos-coop-head">
                <div class="dos-arcana-seal">
                  <span class="dos-arcana-roman">${esc(sl.roman)}</span>
                  <span class="dos-arcana-name">${esc(sl.arcana)}</span>
                </div>
                <div class="dos-coop-title">
                  <div class="dos-coop-name-row">
                    <h3>${esc(sl.name)}</h3>
                    <span class="dos-mini-pill">${esc(catTxt)}</span>
                    <span class="dos-status-pill ${statusCls}">${statusTxt}</span>
                  </div>
                  <p class="dos-coop-unlock">${esc(sl.unlock)}</p>
                </div>
              </div>
              <div class="dos-coop-perk">${esc(sl.highlight)}</div>
              ${sl.warning ? `<div class="dos-coop-warn">${esc(sl.warning)}</div>` : ''}
              <div class="dos-coop-actions">
                <button type="button" class="dos-expand-btn" data-coop-toggle="${esc(key)}" aria-expanded="${isOpen ? 'true' : 'false'}">
                  <span>${isOpen ? '收起逐级最佳选项表' : `展开 Rank 1–10 最佳选项（${(sl.ranks || []).length} 阶）`}</span>
                  <span class="dos-chevron">${isOpen ? '▴' : '▾'}</span>
                </button>
                <div class="dos-jump-group">
                  ${sl.unlockStage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(sl.unlockStage)}">S${esc(sl.unlockStage)} 建联</button>` : ''}
                  ${sl.maxStage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(sl.maxStage)}">S${esc(sl.maxStage)} 满级</button>` : ''}
                </div>
              </div>
              ${isOpen ? `
                <div class="dos-coop-table-wrap">
                  <table class="dos-table dos-table-tight">
                    <thead><tr><th>等级</th><th>最佳选择支编号（按对话先后）</th><th>解锁能力 / 效果</th></tr></thead>
                    <tbody>
                      ${(sl.ranks || []).map((rk) => `
                        <tr class="${String(rk.choices).includes('恋人') || String(rk.choices).includes('三觉') || String(rk.choices).includes('遵守约定') ? 'is-star' : ''}">
                          <td><strong>R${esc(rk.r)}</strong></td>
                          <td class="dos-choice-cell">${esc(rk.choices)}</td>
                          <td>${esc(rk.effect)}</td>
                        </tr>
                      `).join('')}
                    </tbody>
                  </table>
                </div>
              ` : ''}
            </article>
          `;
        }).join('')}
      </div>
    `;
  }

  function renderCoopSection(game, dossier) {
    const sls = dossier.socialLinks || [];
    const allOpen = sls.length > 0 && ui.coopExpanded.size >= sls.length;
    const filters = Array.isArray(dossier.coopCategories) && dossier.coopCategories.length
      ? dossier.coopCategories
      : [
          { id: 'all', label: `全部 (${sls.length})` },
          { id: 'party', label: '怪盗团主力' },
          { id: 'town', label: '城市协助人' },
          { id: 'auto', label: '剧情自动' },
          { id: 'pending', label: '仅看未满级' },
          { id: 'warning', label: '生死红线' },
        ];
    const tipText = dossier.coopTip || '提示：选项编号 ①②③ 对应游戏内每次对话的顺位选项，记得携带对应阿尔卡纳人格面具并善用命运 R5「相性占卜」零耗补好感；状态徽章与本站进度实时双向同步。';
    const linked = dossier.linkedEpisodes || [];
    const missing = dossier.missingPersons || [];
    return `
      <section class="dos-card">
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-coop-search" type="search" class="lib-input" value="${esc(ui.coopSearch)}" placeholder="搜索角色、塔罗牌或解锁条件..." />
          </div>
          <div class="dos-filter-row">
            ${filters.map((f) => `<button type="button" class="filter-pill${ui.coopFilter === f.id ? ' active' : ''}" data-coop-filter="${esc(f.id)}">${esc(f.label)}</button>`).join('')}
            <button type="button" class="ghost-action-btn dos-toggle-all-btn" id="dos-coop-toggle-all">${allOpen ? '全部收起' : '全部展开选项表'}</button>
          </div>
        </div>
        <p class="dos-tip-line">${esc(tipText)}</p>
        <div id="dos-coop-results">${renderCoopCardsHtml(game, dossier)}</div>
      </section>
      ${linked.length ? `
        <section class="dos-card">
          <div class="dos-card-head">
            <h2>全 6 位同伴联动剧情（Link Episodes）死线总览</h2>
            <span class="dos-chip">解锁专属满级面具</span>
          </div>
          <div class="dos-boss-grid">
            ${linked.map((le) => `
              <article class="dos-boss-card">
                <div class="dos-boss-top">
                  <h3>${esc(le.name)}</h3>
                  <span class="dos-boss-badge">${esc(le.persona)}</span>
                </div>
                <div class="dos-boss-unlock">${esc(le.windows)}</div>
                ${le.warning ? `<div class="dos-coop-warn">${esc(le.warning)}</div>` : ''}
                ${le.stage ? `<div style="margin-top:auto;"><button type="button" class="mini-btn" data-dos-jump-stage="${esc(le.stage)}">查看阶段 ${esc(le.stage)} →</button></div>` : ''}
              </article>
            `).join('')}
          </div>
        </section>
      ` : ''}
      ${missing.length ? `
        <section class="dos-card">
          <div class="dos-card-head">
            <h2>全 20 名塔尔塔罗斯失踪者官中名、楼层与实机截止表</h2>
            <span class="dos-chip">文吉 / 舞子逾期断社群！</span>
          </div>
          <div class="dos-table-wrap">
            <table class="dos-table dos-table-tight">
              <thead><tr><th>官中姓名</th><th>公告日</th><th>最后可救夜</th><th>楼层</th><th>派出所奖励</th><th>警告 / 备注</th></tr></thead>
              <tbody>
                ${missing.map((mp) => `
                  <tr class="${mp.warn ? 'is-star' : ''}">
                    <td><strong>${esc(mp.name)}</strong></td>
                    <td>${esc(mp.appear)}</td>
                    <td><strong>${esc(mp.deadline)}</strong></td>
                    <td>${esc(mp.floor)}</td>
                    <td>${esc(mp.reward)}</td>
                    <td class="dos-muted-cell">${esc(mp.warn || '—')}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
      ` : ''}
    `;
  }

  /* ==================== 3. CALENDAR & QUIZZES ==================== */
  function renderQuizResultsHtml(dossier) {
    const q = ui.quizSearch.trim().toLowerCase();
    const list = (dossier.quizzes || []).filter((it) => {
      if (ui.quizKind !== 'all' && it.kind !== ui.quizKind) return false;
      if (ui.quizMonth !== 'all' && it.month !== ui.quizMonth) return false;
      if (q) {
        const hay = `${it.month} ${it.date} ${it.question} ${it.answer} ${it.examLabel || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) {
      const isP3R = dossier.systems && dossier.systems.kind === 'p3r';
      const emptyHint = dossier.quizEmptyHint || (isP3R
        ? '没有匹配到相关课堂或考试题，试试输入更短的关键词（如「鲤鱼旗」「阿涅西」「马德里」「孤注一掷」）。'
        : '没有匹配到相关问答或填字，试试输入更短的关键词（如「四色」「樱花」「源义经」）。');
      return `<div class="dos-empty">${esc(emptyHint)}</div>`;
    }
    const kindLabel = { class: '课堂', exam: '考试', crossword: '简中填字', tv: '电视问答' };
    return `
      <div class="dos-quiz-grid">
        ${list.map((it) => `
          <div class="dos-quiz-card is-${esc(it.kind)}">
            <div class="dos-quiz-top">
              <span class="dos-quiz-date">${esc(it.date)}</span>
              <span class="dos-quiz-kind is-${esc(it.kind)}">${esc(it.examLabel || kindLabel[it.kind] || '问答')}</span>
              ${it.stage ? `<button type="button" class="mini-btn dos-quiz-jump" data-dos-jump-stage="${esc(it.stage)}">阶段 ${esc(it.stage)}</button>` : ''}
            </div>
            <div class="dos-quiz-q">${esc(it.question)}</div>
            <div class="dos-quiz-a">${esc(it.answer)}</div>
          </div>
        `).join('')}
      </div>
    `;
  }

  function renderCalendarSection(dossier) {
    const months = dossier.calendarMonths || [];
    const quizzes = dossier.quizzes || [];
    const monthSet = [];
    quizzes.forEach((q) => {
      if (q.month && !monthSet.includes(q.month)) monthSet.push(q.month);
    });
    const quizMonths = ['all', ...monthSet];
    const kindDefs = [
      { id: 'crossword', label: '38 简中填字' },
      { id: 'class', label: '日常课堂' },
      { id: 'exam', label: '4 次期中/期末' },
      { id: 'tv', label: '电视问答' },
    ];
    const kinds = [
      { id: 'all', label: `全部 (${quizzes.length})` },
      ...kindDefs.filter((kd) => quizzes.some((q) => q.kind === kd.id)),
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>${esc(dossier.calendarTitle || '全年关键日程与宫殿/红线月历（4 月 – 2 月）')}</h2>
          <span class="dos-chip">${months.length} 个月度总览</span>
        </div>
        <div class="dos-cal-grid">
          ${months.map((m) => `
            <article class="dos-cal-card">
              <div class="dos-cal-head">
                <span class="dos-cal-month">${esc(m.month)}</span>
                <span class="dos-cal-palace">${esc(m.palace)}</span>
                <button type="button" class="mini-btn" data-dos-jump-stage="${esc(m.stage)}">阶段 ${esc(m.stage)} →</button>
              </div>
              <ul class="dos-cal-list">
                ${(m.highlights || []).map((h) => `<li>${esc(h)}</li>`).join('')}
              </ul>
            </article>
          `).join('')}
        </div>
      </section>

      <section class="dos-card">
        <div class="dos-card-head">
          <h2>${esc(dossier.quizTitle || '全学年简中课堂、期中期末、38 道填字与电视问答速查')}</h2>
          <span class="dos-chip">${esc(dossier.quizBadge || '2022 简中复刻版实核')}</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-quiz-search" type="search" class="lib-input" value="${esc(ui.quizSearch)}" placeholder="输入日期、题面关键词或答案瞬间检索..." />
          </div>
          <div class="dos-filter-row">
            ${kinds.map((k) => `<button type="button" class="filter-pill${ui.quizKind === k.id ? ' active' : ''}" data-quiz-kind="${k.id}">${esc(k.label)}</button>`).join('')}
          </div>
          <div class="dos-filter-row dos-month-row">
            ${quizMonths.map((mo) => `<button type="button" class="dos-seg-btn${ui.quizMonth === mo ? ' active' : ''}" data-quiz-month="${esc(mo)}">${mo === 'all' ? '全年' : esc(mo)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-quiz-results">${renderQuizResultsHtml(dossier)}</div>
      </section>
    `;
  }

  /* ==================== 4. CHARACTER GALLERY (+ OPTIONAL TWILIGHT FRAGMENT SHEETS) ==================== */
  function renderCharactersSection(game, dossier) {
    const chars = dossier.characters || [];
    const sheets = dossier.twilightSheets || [];
    const checked = (game && game.checked) || {};
    const tfList = (game && game.meta && game.meta.companion && game.meta.companion.twilightFragments) || [];
    const tfDone = tfList.filter((tf) => tf.checkId && checked[tf.checkId]).length;
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全 ${chars.length} 角色设定与专属人格面具画廊</h2>
          <span class="dos-chip">点击立绘可全屏欣赏</span>
        </div>
        <div class="dos-char-grid">
          ${chars.map((c) => {
            const imgUrl = ctx.mediaUrl(game.id, c.portrait, c.portraitHash);
            return `
              <article class="dos-char-card">
                <button type="button" class="dos-char-art-btn" data-dos-zoom-src="${esc(imgUrl)}" data-dos-zoom-cap="${esc(`${c.name}（${c.codename}）· ${c.persona}`)}">
                  <img src="${esc(imgUrl)}" alt="${esc(c.name)} 官方立绘" width="560" height="420" loading="lazy" decoding="async" />
                  <span class="dos-codename-badge">${esc(c.codename)}</span>
                </button>
                <div class="dos-char-body">
                  <div class="dos-char-title-row">
                    <h3>${esc(c.name)}</h3>
                    <span class="dos-mini-pill">${esc(c.arcana)}</span>
                    <span class="dos-char-cv">CV：${esc(c.cv)}</span>
                  </div>
                  <div class="dos-char-role">${esc(c.role)}</div>
                  <p class="dos-char-bio">${esc(c.bio)}</p>
                  <div class="dos-persona-box">
                    <div class="dos-persona-head">
                      <span>专属人格面具</span>
                      <strong>${esc(c.persona)}</strong>
                    </div>
                    <p>${esc(c.personaLore)}</p>
                  </div>
                </div>
              </article>
            `;
          }).join('')}
        </div>
      </section>
      ${sheets.length ? `
        <section class="dos-card">
          <div class="dos-card-head">
            <h2>现实世界 17 枚黄昏碎片实机红圈定位图鉴</h2>
            <span class="dos-chip" id="dos-tf-progress">${tfList.length ? `已收 ${tfDone}/${tfList.length} 枚 · 点击放大` : '点击图片全屏放大'}</span>
          </div>
          <div class="dos-tf-sheets">
            ${sheets.map((sh) => {
              const sUrl = ctx.mediaUrl(game.id, sh.file, sh.hash);
              return `
                <article class="dos-tf-sheet-card">
                  <div class="dos-tf-sheet-head">
                    <strong>${esc(sh.title)}</strong>
                    <span class="dos-muted" style="margin:0;">${esc(sh.caption || '')}</span>
                  </div>
                  <button type="button" class="dos-tf-sheet-btn" data-dos-zoom-src="${esc(sUrl)}" data-dos-zoom-cap="${esc(sh.title)}">
                    <img src="${esc(sUrl)}" alt="${esc(sh.title)}" loading="lazy" decoding="async" />
                  </button>
                </article>
              `;
            }).join('')}
          </div>
        </section>
      ` : ''}
    `;
  }

  /* ==================== 5. TROPHIES & SERIES ==================== */
  function renderTrophyListHtml(dossier, game) {
    const checked = (game && game.checked) || {};
    const q = ui.trophySearch.trim().toLowerCase();
    const list = (dossier.trophies || []).filter((t) => {
      if (ui.trophyCat !== 'all' && t.cat !== ui.trophyCat) return false;
      if (ui.trophyGrade === 'high' && t.grade === 'bronze') return false;
      if (ui.trophyGrade === 'bronze' && t.grade !== 'bronze') return false;
      if (q) {
        const hay = `${t.name} ${t.en || ''} ${t.desc} ${t.tip || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) {
      return '<div class="dos-empty">没有符合条件的奖杯记录。</div>';
    }
    const gradeZh = { platinum: '白金', gold: '金杯', silver: '银杯', bronze: '铜杯' };
    return `
      <div class="dos-trophy-grid">
        ${list.map((t) => {
          const isDone = !!(t.checkId && checked[t.checkId]);
          return `
            <div class="dos-trophy-card is-${esc(t.grade)}${isDone ? ' is-done' : ''}">
              <div class="dos-trophy-icon">${trophyIconSvg(t.grade)}</div>
              <div class="dos-trophy-body">
                <div class="dos-trophy-top">
                  <strong>${esc(t.name)}</strong>
                  <span class="dos-grade-pill is-${esc(t.grade)}">${gradeZh[t.grade] || '奖杯'}</span>
                  ${isDone ? '<span class="dos-status-pill is-max">✓ 已达成</span>' : ''}
                  ${t.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(t.stage)}">阶段 ${esc(t.stage)}</button>` : ''}
                </div>
                ${t.en ? `<div class="dos-level-en" style="margin-bottom:3px;">${esc(t.en)}</div>` : ''}
                <p class="dos-trophy-desc">${esc(t.desc)}</p>
                ${t.tip ? `<p class="dos-trophy-tip">避坑：${esc(t.tip)}</p>` : ''}
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  function renderTrophiesSection(dossier, game) {
    const sum = dossier.trophySummary || {};
    const spinoffs = dossier.spinoffs || [];
    const isP3R = dossier.systems && dossier.systems.kind === 'p3r';
    const isAstro = dossier.systems && dossier.systems.kind === 'astro-bot';
    const cats = Array.isArray(dossier.trophyCategories) && dossier.trophyCategories.length
      ? dossier.trophyCategories
      : (isP3R
        ? [
            { id: 'all', label: `全部 (${(dossier.trophies || []).length})` },
            { id: 'story', label: '主线与满月' },
            { id: 'coop', label: '社群与三围' },
            { id: 'battle', label: '战斗与塔内' },
            { id: 'daily', label: '港湾日常与彩蛋' },
          ]
        : [
            { id: 'all', label: `全部 (${(dossier.trophies || []).length})` },
            { id: 'story', label: '主线与殿堂' },
            { id: 'coop', label: '社群与五维' },
            { id: 'battle', label: '战斗与合体' },
            { id: 'daily', label: '东京日常彩蛋' },
          ]);
    const trophyPlaceholder = dossier.trophySearchPlaceholder || (isP3R
      ? '搜索奖杯名或条件（如：猎杀者、神通法、蒙纳多、碎片、宿舍、社群）...'
      : (isAstro
        ? '搜索奖杯名、英文名或条件（如：乌鸦、金蛋、拌线、雷神、扭蛋、险恶虚空）...'
        : '搜索奖杯名或条件（如：猎杀者、彩票、女仆、印章、澡堂）...'));
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>${esc(dossier.trophyHeading || `全 ${(dossier.trophies || []).length} 枚白金 / 成就完整图鉴与防漏指南`)}</h2>
          <span class="dos-chip">${esc(sum.playthroughs || '1 周目白金')}</span>
        </div>

        <div class="dos-trophy-summary">
          <div class="dos-ts-tile is-platinum">${trophyIconSvg('platinum')}<strong>${esc(sum.platinum ?? 1)}</strong><span>白金</span></div>
          <div class="dos-ts-tile is-gold">${trophyIconSvg('gold')}<strong>${esc(sum.gold ?? 1)}</strong><span>金杯</span></div>
          <div class="dos-ts-tile is-silver">${trophyIconSvg('silver')}<strong>${esc(sum.silver ?? 7)}</strong><span>银杯</span></div>
          <div class="dos-ts-tile is-bronze">${trophyIconSvg('bronze')}<strong>${esc(sum.bronze ?? 44)}</strong><span>铜杯</span></div>
          <div class="dos-ts-tile"><strong>${esc(sum.difficulty || '5/10')}</strong><span>白金难度</span></div>
          <div class="dos-ts-tile"><strong>${esc(sum.hours || '80–100 小时')}</strong><span>参考耗时</span></div>
        </div>

        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-trophy-search" type="search" class="lib-input" value="${esc(ui.trophySearch)}" placeholder="${esc(trophyPlaceholder)}" />
          </div>
          <div class="dos-filter-row">
            ${cats.map((c) => `<button type="button" class="filter-pill${ui.trophyCat === c.id ? ' active' : ''}" data-trophy-cat="${esc(c.id)}">${esc(c.label)}</button>`).join('')}
            <button type="button" class="dos-seg-btn${ui.trophyGrade === 'high' ? ' active' : ''}" data-trophy-grade="high">仅白金/金/银</button>
          </div>
        </div>
        <div id="dos-trophy-results">${renderTrophyListHtml(dossier, game)}</div>
      </section>

      <section class="dos-card">
        <div class="dos-card-head">
          <h2>${esc(dossier.spinoffsTitle || '《女神异闻录 5》全系列衍生作品编年史（2016–2023）')}</h2>
          <span class="dos-chip">${spinoffs.length} 部作品</span>
        </div>
        <div class="dos-spinoff-grid">
          ${spinoffs.map((sp) => `
            <article class="dos-spinoff-card">
              <div class="dos-spinoff-top">
                <span class="dos-spinoff-date">${esc(sp.date)}</span>
                <span class="dos-mini-pill">${esc(sp.tag || '')}</span>
              </div>
              <h3>${esc(sp.title)}</h3>
              <div class="dos-spinoff-plat">${esc(sp.platform)}</div>
              <p>${esc(sp.summary)}</p>
            </article>
          `).join('')}
        </div>
      </section>
    `;
  }

  /* ==================== MAIN RENDER & BIND ==================== */
  function unbind(container) {
    if (!container) return;
    if (container._dosClickHandler) {
      container.removeEventListener('click', container._dosClickHandler);
      container._dosClickHandler = null;
    }
    delete container.dataset.dosActive;
    delete container.dataset.dosGame;
  }

  function render(container, game, dossier, sectionId) {
    if (!container || !game || !dossier) return;
    ensureScope(game.id);
    const sec = normalizeSection(game, sectionId);
    let bodyHtml = '';
    if (sec === 'systems') bodyHtml = renderSystemsSection(dossier);
    else if (sec === 'coop') bodyHtml = renderCoopSection(game, dossier);
    else if (sec === 'calendar') bodyHtml = renderCalendarSection(dossier);
    else if (sec === 'characters') bodyHtml = renderCharactersSection(game, dossier);
    else if (sec === 'galaxies') bodyHtml = renderGalaxiesSection(game, dossier);
    else if (sec === 'hub') bodyHtml = renderHubSection(game, dossier);
    else if (sec === 'trophies') bodyHtml = renderTrophiesSection(dossier, game);
    else bodyHtml = renderSystemsSection(dossier);

    container.dataset.dosActive = '1';
    container.dataset.dosGame = game.id;
    container.innerHTML = `${renderHeader(game, dossier, sec)}${bodyHtml}`;
    bind(container, game, dossier, sec);
  }

  function syncProgress(container, game, dossier, sectionId) {
    if (!container || !game || !dossier || container.dataset.dosActive !== '1') return;
    if (container.dataset.dosGame !== game.id || ui.gameId !== game.id) return;
    const pillsEl = container.querySelector('#dos-hero-pills');
    if (pillsEl) pillsEl.innerHTML = renderHeroPillsHtml(game, dossier);
    const norm = normalizeSection(game, sectionId);
    if (norm === 'coop') {
      const resEl = container.querySelector('#dos-coop-results');
      if (resEl) resEl.innerHTML = renderCoopCardsHtml(game, dossier);
    } else if (norm === 'galaxies') {
      const resEl = container.querySelector('#dos-ab-level-results');
      if (resEl) resEl.innerHTML = renderAstroLevelsHtml(game, dossier);
    } else if (norm === 'trophies') {
      const resEl = container.querySelector('#dos-trophy-results');
      if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier, game);
    } else if (norm === 'characters') {
      const tfEl = container.querySelector('#dos-tf-progress');
      const tfList = (game && game.meta && game.meta.companion && game.meta.companion.twilightFragments) || [];
      if (tfEl && tfList.length) {
        const checked = (game && game.checked) || {};
        const tfDone = tfList.filter((tf) => tf.checkId && checked[tf.checkId]).length;
        tfEl.textContent = `已收 ${tfDone}/${tfList.length} 枚 · 点击放大`;
      }
    }
  }

  function bind(container, game, dossier, sec) {
    // Top section tabs
    container.querySelectorAll('[data-dos-nav]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = btn.getAttribute('data-dos-nav');
        if (next && next !== sec) ctx.openSection(game.id, next);
      });
    });

    // Anchor scroll pills
    container.querySelectorAll('[data-dos-scroll]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const sel = btn.getAttribute('data-dos-scroll');
        const target = sel ? container.querySelector(sel) : null;
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });

    // Delegated click handler (deduplicated per container so repeated renders never stack listeners)
    if (container._dosClickHandler) {
      container.removeEventListener('click', container._dosClickHandler);
    }
    container._dosClickHandler = (e) => {
      if (container.dataset.dosActive !== '1') return;
      const target = e && e.target;
      if (!target || typeof target.closest !== 'function') return;
      const jumpBtn = target.closest('[data-dos-jump-stage]');
      if (jumpBtn) {
        const sid = jumpBtn.getAttribute('data-dos-jump-stage');
        if (sid) {
          ctx.openStage(game.id, sid);
          window.scrollTo({ top: 0, behavior: 'smooth' });
        }
        return;
      }
      const zoomBtn = target.closest('[data-dos-zoom-src]');
      if (zoomBtn) {
        ctx.openLightbox(zoomBtn.getAttribute('data-dos-zoom-src'), zoomBtn.getAttribute('data-dos-zoom-cap') || '');
        return;
      }
      const coopBtn = target.closest('[data-coop-toggle]');
      if (coopBtn) {
        const key = coopBtn.getAttribute('data-coop-toggle');
        if (key) {
          if (ui.coopExpanded.has(key)) ui.coopExpanded.delete(key);
          else ui.coopExpanded.add(key);
          const resEl = container.querySelector('#dos-coop-results');
          if (resEl) resEl.innerHTML = renderCoopCardsHtml(game, dossier);
          const allBtn = container.querySelector('#dos-coop-toggle-all');
          if (allBtn) allBtn.textContent = ui.coopExpanded.size >= (dossier.socialLinks || []).length ? '全部收起' : '全部展开选项表';
        }
      }
    };
    container.addEventListener('click', container._dosClickHandler);

    if (sec === 'systems') {
      container.querySelectorAll('[data-bp-count]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.bpCount = Number(btn.getAttribute('data-bp-count')) || 1;
          container.querySelectorAll('[data-bp-count]').forEach((b) => b.classList.toggle('active', Number(b.getAttribute('data-bp-count')) === ui.bpCount));
          const out = container.querySelector('#dos-bp-out');
          if (out) out.innerHTML = renderBatonCalcResult();
        });
      });
      container.querySelectorAll('[data-bp-rank]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.bpRank = Number(btn.getAttribute('data-bp-rank')) || 1;
          container.querySelectorAll('[data-bp-rank]').forEach((b) => b.classList.toggle('active', Number(b.getAttribute('data-bp-rank')) === ui.bpRank));
          const out = container.querySelector('#dos-bp-out');
          if (out) out.innerHTML = renderBatonCalcResult();
        });
      });
      container.querySelectorAll('[data-tech-status]').forEach((card) => {
        card.addEventListener('click', () => {
          const st = card.getAttribute('data-tech-status') || '';
          ui.techActive = ui.techActive === st ? '' : st;
          container.querySelectorAll('[data-tech-status]').forEach((c) => c.classList.toggle('active', c.getAttribute('data-tech-status') === ui.techActive));
        });
      });
      // P3R Boss Weaknesses search & group filter
      const bossInp = container.querySelector('#dos-boss-search');
      if (bossInp) {
        let comp = false;
        const apply = () => {
          ui.bossSearch = bossInp.value;
          const resEl = container.querySelector('#dos-boss-results');
          if (resEl) resEl.innerHTML = renderP3RBossTableHtml(dossier);
        };
        bossInp.addEventListener('compositionstart', () => { comp = true; });
        bossInp.addEventListener('compositionend', () => { comp = false; apply(); });
        bossInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-boss-group]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.bossGroup = btn.getAttribute('data-boss-group') || 'all';
          container.querySelectorAll('[data-boss-group]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-boss-group') === ui.bossGroup));
          const resEl = container.querySelector('#dos-boss-results');
          if (resEl) resEl.innerHTML = renderP3RBossTableHtml(dossier);
        });
      });
      // P3R Elizabeth Requests search & category filter
      const reqInp = container.querySelector('#dos-req-search');
      if (reqInp) {
        let comp = false;
        const apply = () => {
          ui.reqSearch = reqInp.value;
          const resEl = container.querySelector('#dos-req-results');
          if (resEl) resEl.innerHTML = renderP3RRequestTableHtml(dossier);
        };
        reqInp.addEventListener('compositionstart', () => { comp = true; });
        reqInp.addEventListener('compositionend', () => { comp = false; apply(); });
        reqInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-req-cat]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.reqCat = btn.getAttribute('data-req-cat') || 'all';
          container.querySelectorAll('[data-req-cat]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-req-cat') === ui.reqCat));
          const resEl = container.querySelector('#dos-req-results');
          if (resEl) resEl.innerHTML = renderP3RRequestTableHtml(dossier);
        });
      });
      // Astro Bot Powerups search & category filter
      const abPowInp = container.querySelector('#dos-ab-power-search');
      if (abPowInp) {
        let comp = false;
        const apply = () => {
          ui.abPowerSearch = abPowInp.value;
          const resEl = container.querySelector('#dos-ab-power-results');
          if (resEl) resEl.innerHTML = renderAstroPowerupsHtml(dossier);
        };
        abPowInp.addEventListener('compositionstart', () => { comp = true; });
        abPowInp.addEventListener('compositionend', () => { comp = false; apply(); });
        abPowInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-ab-power-cat]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.abPowerCat = btn.getAttribute('data-ab-power-cat') || 'all';
          container.querySelectorAll('[data-ab-power-cat]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-ab-power-cat') === ui.abPowerCat));
          const resEl = container.querySelector('#dos-ab-power-results');
          if (resEl) resEl.innerHTML = renderAstroPowerupsHtml(dossier);
        });
      });
    }

    if (sec === 'galaxies') {
      const inp = container.querySelector('#dos-ab-level-search');
      if (inp) {
        let comp = false;
        const apply = () => {
          ui.abLevelSearch = inp.value;
          const resEl = container.querySelector('#dos-ab-level-results');
          if (resEl) resEl.innerHTML = renderAstroLevelsHtml(game, dossier);
        };
        inp.addEventListener('compositionstart', () => { comp = true; });
        inp.addEventListener('compositionend', () => { comp = false; apply(); });
        inp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-ab-galaxy]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.abGalaxy = btn.getAttribute('data-ab-galaxy') || 'all';
          container.querySelectorAll('[data-ab-galaxy]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-ab-galaxy') === ui.abGalaxy));
          const resEl = container.querySelector('#dos-ab-level-results');
          if (resEl) resEl.innerHTML = renderAstroLevelsHtml(game, dossier);
        });
      });
      container.querySelectorAll('[data-ab-level-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.abLevelFilter = btn.getAttribute('data-ab-level-filter') || 'all';
          container.querySelectorAll('[data-ab-level-filter]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-ab-level-filter') === ui.abLevelFilter));
          const resEl = container.querySelector('#dos-ab-level-results');
          if (resEl) resEl.innerHTML = renderAstroLevelsHtml(game, dossier);
        });
      });
    }

    if (sec === 'coop') {
      const inp = container.querySelector('#dos-coop-search');
      if (inp) {
        let comp = false;
        const apply = () => {
          ui.coopSearch = inp.value;
          const resEl = container.querySelector('#dos-coop-results');
          if (resEl) resEl.innerHTML = renderCoopCardsHtml(game, dossier);
        };
        inp.addEventListener('compositionstart', () => { comp = true; });
        inp.addEventListener('compositionend', () => { comp = false; apply(); });
        inp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-coop-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.coopFilter = btn.getAttribute('data-coop-filter') || 'all';
          container.querySelectorAll('[data-coop-filter]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-coop-filter') === ui.coopFilter));
          const resEl = container.querySelector('#dos-coop-results');
          if (resEl) resEl.innerHTML = renderCoopCardsHtml(game, dossier);
        });
      });
      const allBtn = container.querySelector('#dos-coop-toggle-all');
      if (allBtn) {
        allBtn.addEventListener('click', () => {
          const sls = dossier.socialLinks || [];
          if (ui.coopExpanded.size >= sls.length) {
            ui.coopExpanded.clear();
            allBtn.textContent = '全部展开选项表';
          } else {
            sls.forEach((s) => ui.coopExpanded.add(s.arcana));
            allBtn.textContent = '全部收起';
          }
          const resEl = container.querySelector('#dos-coop-results');
          if (resEl) resEl.innerHTML = renderCoopCardsHtml(game, dossier);
        });
      }
    }

    if (sec === 'calendar') {
      const inp = container.querySelector('#dos-quiz-search');
      if (inp) {
        let comp = false;
        const apply = () => {
          ui.quizSearch = inp.value;
          const resEl = container.querySelector('#dos-quiz-results');
          if (resEl) resEl.innerHTML = renderQuizResultsHtml(dossier);
        };
        inp.addEventListener('compositionstart', () => { comp = true; });
        inp.addEventListener('compositionend', () => { comp = false; apply(); });
        inp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-quiz-kind]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.quizKind = btn.getAttribute('data-quiz-kind') || 'all';
          container.querySelectorAll('[data-quiz-kind]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-quiz-kind') === ui.quizKind));
          const resEl = container.querySelector('#dos-quiz-results');
          if (resEl) resEl.innerHTML = renderQuizResultsHtml(dossier);
        });
      });
      container.querySelectorAll('[data-quiz-month]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.quizMonth = btn.getAttribute('data-quiz-month') || 'all';
          container.querySelectorAll('[data-quiz-month]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-quiz-month') === ui.quizMonth));
          const resEl = container.querySelector('#dos-quiz-results');
          if (resEl) resEl.innerHTML = renderQuizResultsHtml(dossier);
        });
      });
    }

    if (sec === 'trophies') {
      const inp = container.querySelector('#dos-trophy-search');
      if (inp) {
        let comp = false;
        const apply = () => {
          ui.trophySearch = inp.value;
          const resEl = container.querySelector('#dos-trophy-results');
          if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier, game);
        };
        inp.addEventListener('compositionstart', () => { comp = true; });
        inp.addEventListener('compositionend', () => { comp = false; apply(); });
        inp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-trophy-cat]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.trophyCat = btn.getAttribute('data-trophy-cat') || 'all';
          container.querySelectorAll('[data-trophy-cat]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-trophy-cat') === ui.trophyCat));
          const resEl = container.querySelector('#dos-trophy-results');
          if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier, game);
        });
      });
      container.querySelectorAll('[data-trophy-grade]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const g = btn.getAttribute('data-trophy-grade') || 'all';
          ui.trophyGrade = ui.trophyGrade === g ? 'all' : g;
          btn.classList.toggle('active', ui.trophyGrade === g);
          const resEl = container.querySelector('#dos-trophy-results');
          if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier, game);
        });
      });
    }
  }

  window.GuideDossier = {
    init(hooks) {
      ctx = Object.assign(ctx, hooks || {});
    },
    getIcon,
    normalizeSection,
    render,
    syncProgress,
    unbind,
  };
})();
