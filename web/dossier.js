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
    collectibles: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>',
    armory: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    substories: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    lockers: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="7.5" cy="15.5" r="4.5"/><path d="M11 12l9-9"/><path d="M17 6l3 3"/><path d="M14 9l2 2"/></svg>',
    weapons: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 17.5L3 6V3h3l11.5 11.5"/><path d="M13 19l6-6"/><path d="M16 16l4 4"/><path d="M19 21l2-2"/></svg>',
    skills: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><line x1="9" y1="7" x2="16" y2="7"/><line x1="9" y1="11" x2="16" y2="11"/></svg>',
    book: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    search: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
  };

  const VALID_SECTIONS = ['systems', 'coop', 'calendar', 'characters', 'trophies', 'galaxies', 'hub', 'collectibles', 'armory', 'substories', 'lockers', 'weapons', 'skills'];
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
    // DQ7R state
    dqVocTier: 'all',
    dqVocSearch: '',
    dqBossGroup: 'all',
    dqBossSearch: '',
    dqTabEra: 'all',
    dqTabSearch: '',
    dqMedalFilter: 'all',
    dqMedalSearch: '',
    dqArmCat: 'all',
    dqArmSearch: '',
    // YK3 state
    ykBossGroup: 'all',
    ykBossSearch: '',
    ykSubFilter: 'all',
    ykSubSearch: '',
    ykLkCity: 'all',
    ykLkFilter: 'all',
    ykLkSearch: '',
    // Nioh 3 state
    n3BossGroup: 'all',
    n3BossSearch: '',
    n3WepStyle: 'all',
    n3WepSearch: '',
    n3SkillCat: 'all',
    n3SkillSearch: '',
    n3MythEra: 'all',
    n3MythSearch: '',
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
      ui.dqVocTier = 'all';
      ui.dqVocSearch = '';
      ui.dqBossGroup = 'all';
      ui.dqBossSearch = '';
      ui.dqTabEra = 'all';
      ui.dqTabSearch = '';
      ui.dqMedalFilter = 'all';
      ui.dqMedalSearch = '';
      ui.dqArmCat = 'all';
      ui.dqArmSearch = '';
      ui.ykBossGroup = 'all';
      ui.ykBossSearch = '';
      ui.ykSubFilter = 'all';
      ui.ykSubSearch = '';
      ui.ykLkCity = 'all';
      ui.ykLkFilter = 'all';
      ui.ykLkSearch = '';
      ui.n3BossGroup = 'all';
      ui.n3BossSearch = '';
      ui.n3WepStyle = 'all';
      ui.n3WepSearch = '';
      ui.n3SkillCat = 'all';
      ui.n3SkillSearch = '';
      ui.n3MythEra = 'all';
      ui.n3MythSearch = '';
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
    if (dossier && dossier.systems && dossier.systems.kind === 'nioh3') {
      const all = (game && game.allChecklist) || [];
      let mDone = 0;
      let myDone = 0;
      let regDone = 0;
      let trDone = 0;
      all.forEach((it) => {
        if (!it || !it.id || !checked[it.id]) return;
        const val = Number(it.metricValue || 1);
        if (it.metric === 'mainStages') mDone += val;
        else if (it.metric === 'myths') myDone += val;
        else if (it.metric === 'regions') regDone += val;
        else if (it.metric === 'trophies') trDone += val;
      });
      return `
        <span class="dos-stat-pill is-accent"><strong>${mDone}/21</strong><span>主线大关</span></span>
        <span class="dos-stat-pill"><strong>${myDone}/38</strong><span>全奇谭</span></span>
        <span class="dos-stat-pill"><strong>${regDone}/30</strong><span>探索满级</span></span>
        <span class="dos-stat-pill"><strong>${trDone}/51</strong><span>白金奖杯</span></span>
      `;
    }
    if (dossier && dossier.systems && dossier.systems.kind === 'yk3') {
      const all = (game && game.allChecklist) || [];
      let chDone = 0;
      let subDone = 0;
      let lkDone = 0;
      let trDone = 0;
      all.forEach((it) => {
        if (!it || !it.id || !checked[it.id]) return;
        const val = Number(it.metricValue || 1);
        if (it.metric === 'chapters') chDone += val;
        else if (it.metric === 'substories') subDone += val;
        else if (it.metric === 'lockers') lkDone += val;
        else if (it.metric === 'trophies') trDone += val;
      });
      return `
        <span class="dos-stat-pill is-accent"><strong>${chDone}/15</strong><span>主线与外传</span></span>
        <span class="dos-stat-pill"><strong>${subDone}/32</strong><span>支线与双亚门</span></span>
        <span class="dos-stat-pill"><strong>${lkDone}/100</strong><span>双城钥匙</span></span>
        <span class="dos-stat-pill"><strong>${trDone}/62</strong><span>全白金奖杯</span></span>
      `;
    }
    if (dossier && dossier.systems && dossier.systems.kind === 'dq7r') {
      const all = (game && game.allChecklist) || [];
      let tabDone = 0;
      let medDone = 0;
      let heartDone = 0;
      all.forEach((it) => {
        if (!it || !it.id || !checked[it.id]) return;
        const val = Number(it.metricValue || 1);
        if (it.metric === 'tablets') tabDone += val;
        else if (it.metric === 'medals') medDone += val;
        else if (it.metric === 'hearts') heartDone += val;
      });
      const trophiesTotal = (dossier.trophies || []).length;
      return `
        <span class="dos-stat-pill is-accent"><strong>${tabDone}/71</strong><span>神秘石板</span></span>
        <span class="dos-stat-pill"><strong>${medDone}/100</strong><span>小徽章</span></span>
        <span class="dos-stat-pill"><strong>${heartDone}/41</strong><span>怪物之心</span></span>
        <span class="dos-stat-pill"><strong>${trophiesTotal}</strong><span>全白金奖杯</span></span>
      `;
    }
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

  /* ==================== DQ7R SYSTEMS, COLLECTIBLES & ARMORY ==================== */
  function renderDq7rVocationsHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.dqVocSearch.trim().toLowerCase();
    const list = (sys.vocations || []).filter((v) => {
      if (ui.dqVocTier !== 'all' && v.tier !== ui.dqVocTier) return false;
      if (q) {
        const hay = `${v.name} ${v.tierLabel || ''} ${v.unlock || ''} ${v.burst || ''} ${v.effect || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到对应职业或潜能爆发，试试清空关键词或切换阶位。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>职业名称</th><th>阶位</th><th>转职解锁条件</th><th>潜能爆发</th><th>潜能效果</th></tr></thead>
          <tbody>
            ${list.map((v) => `
              <tr class="${v.tier === 'ultimate' ? 'is-star' : ''}">
                <td><strong>${esc(v.name)}</strong></td>
                <td><span class="dos-mini-pill">${esc(v.tierLabel || v.tier)}</span></td>
                <td class="dos-muted-cell">${esc(v.unlock || '初始解锁')}</td>
                <td class="dos-choice-cell"><strong>${esc(v.burst)}</strong></td>
                <td>${esc(v.effect)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderDq7rBossesHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.dqBossSearch.trim().toLowerCase();
    const list = (sys.bosses || []).filter((b) => {
      if (ui.dqBossGroup !== 'all' && b.group !== ui.dqBossGroup) return false;
      if (q) {
        const hay = `${b.name} ${b.loc || ''} ${b.weak || ''} ${b.reward || ''} ${b.tip || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到 Boss 或强敌记录。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table">
          <thead><tr><th>出场章节 / 地点</th><th>首领 / 强敌</th><th>弱点与推荐技能</th><th>核心威胁与机制对策</th></tr></thead>
          <tbody>
            ${list.map((b) => `
              <tr class="${b.star ? 'is-star' : ''}">
                <td>
                  <strong>${esc(b.loc || '')}</strong>
                  ${b.stage ? `<div style="margin-top:4px;"><button type="button" class="mini-btn" data-dos-jump-stage="${esc(b.stage)}">阶段 ${esc(b.stage)} →</button></div>` : ''}
                </td>
                <td><strong>${esc(b.name)}</strong>${b.reward ? `<div class="dos-muted-cell">${esc(b.reward)}</div>` : ''}</td>
                <td class="dos-choice-cell">${esc(b.weak || '无明显单一弱点')}</td>
                <td>${esc(b.tip || '')}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderDq7rSystemsSection(dossier) {
    const sys = dossier.systems || {};
    const tiers = [
      { id: 'all', label: `全部 (${(sys.vocations || []).length})` },
      { id: 'starter', label: '6 初始职业' },
      { id: 'basic', label: '10 基本职业' },
      { id: 'advanced', label: '7 高阶职业' },
      { id: 'ultimate', label: '3 终极职业' },
    ];
    const bossGroups = [
      { id: 'all', label: `全部 (${(sys.bosses || []).length})` },
      { id: 'story', label: '主线关键 Boss' },
      { id: 'field', label: '强力怪物（怪物之心）' },
      { id: 'postgame', label: '通关后神/四精灵/修罗之道' },
    ];
    const builds = sys.partyBuilds || [];
    const lucky = sys.luckyPanel || {};
    const errata = sys.errata || [];
    const grind = sys.grindTips || [];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-voc">26 职业与潜能爆发</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-builds">5 主力毕业兼职与刷级</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-lucky">好运对对碰 14 限定</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-boss">全核心 Boss 与修罗之道</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-errata">UCG 纸媒勘误清单</button>
      </div>

      <section id="dos-dq-voc" class="dos-card">
        <div class="dos-card-head">
          <h2>全 26 职业潜能爆发 & 7 高阶 / 3 终极职业转职解锁总表</h2>
          <span class="dos-chip">双职兼职 · 删除怪物职业</span>
        </div>
        <p class="dos-tip-line">${esc(sys.vocationsNote || '')}</p>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-dq-voc-search" type="search" class="lib-input" value="${esc(ui.dqVocSearch)}" placeholder="搜职业名、潜能爆发名或效果（如：分身、魔力暴走、神之手、勇者）..." />
          </div>
          <div class="dos-filter-row">
            ${tiers.map((t) => `<button type="button" class="filter-pill${ui.dqVocTier === t.id ? ' active' : ''}" data-dq-voc-tier="${esc(t.id)}">${esc(t.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-dq-voc-results">${renderDq7rVocationsHtml(dossier)}</div>
      </section>

      <section id="dos-dq-builds" class="dos-card">
        <div class="dos-card-head">
          <h2>5 位主力队友终盘双职兼职推荐 & 高效刷级/刷熟练指南</h2>
          <span class="dos-chip">基法离队种子全额返还</span>
        </div>
        <div class="dos-shop-grid">
          ${builds.map((b) => `
            <article class="dos-shop-card">
              <div class="dos-shop-top">
                <strong>${esc(b.name)}</strong>
                <span class="dos-mini-pill">${esc(b.combo)}</span>
              </div>
              ${b.alt ? `<div class="dos-level-en" style="margin-bottom:4px;">次选：${esc(b.alt)}</div>` : ''}
              <p>${esc(b.desc)}</p>
            </article>
          `).join('')}
        </div>
        ${grind.length ? `
          <div class="dos-ngplus-box" style="margin-top:16px;">
            <h3>难度自定义、刷级圣地与载具探索机制</h3>
            <ul>${grind.map((g) => `<li>${esc(g)}</li>`).join('')}</ul>
          </div>
        ` : ''}
      </section>

      <section id="dos-dq-lucky" class="dos-card">
        <div class="dos-card-head">
          <h2>驿站井底「好运对对碰」14 件限定装备 & 升星止损策略</h2>
          <span class="dos-chip">每日 3 轮 · 睡宿刷新</span>
        </div>
        <p class="dos-tip-line">${esc(lucky.summary || '')}</p>
        <div class="dos-table-wrap">
          <table class="dos-table dos-table-tight">
            <thead><tr><th>装备类型</th><th>普通（2星等）</th><th>4 星直出限定</th><th>第 4 轮宝箱限定</th></tr></thead>
            <tbody>
              ${(lucky.rows || []).map((r) => `
                <tr>
                  <td><strong>${esc(r.slot)}</strong></td>
                  <td>${esc(r.star2 || '—')}</td>
                  <td class="dos-choice-cell">${esc(r.star4 || '—')}</td>
                  <td><strong>${esc(r.chest || '—')}</strong></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
        ${(lucky.tips || []).length ? `
          <div class="dos-ngplus-box" style="margin-top:14px;">
            <h3>升星策略与金属史莱姆牌法则</h3>
            <ul>${lucky.tips.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>
          </div>
        ` : ''}
      </section>

      <section id="dos-dq-boss" class="dos-card">
        <div class="dos-card-head">
          <h2>全作核心 Boss、野外强敌 & 斗技场「修罗之道」破法总表</h2>
          <span class="dos-chip">含四形态魔王 · 神 · 四精灵 · 修罗四关</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-dq-boss-search" type="search" class="lib-input" value="${esc(ui.dqBossSearch)}" placeholder="搜 Boss/强敌名、地点或弱点（如：火焰巨人、塞特、欧尔格、修罗、尼福拉姆）..." />
          </div>
          <div class="dos-filter-row">
            ${bossGroups.map((g) => `<button type="button" class="filter-pill${ui.dqBossGroup === g.id ? ' active' : ''}" data-dq-boss-group="${esc(g.id)}">${esc(g.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-dq-boss-results">${renderDq7rBossesHtml(dossier)}</div>
      </section>

      ${errata.length ? `
        <section id="dos-dq-errata" class="dos-card">
          <div class="dos-card-head">
            <h2>UCG 2026 春季攻略专辑 · 实机交叉核验勘误录</h2>
            <span class="dos-chip">已全部修正入站 · 共 ${errata.length} 项</span>
          </div>
          <div class="dos-table-wrap">
            <table class="dos-table dos-table-tight">
              <thead><tr><th>位置</th><th>纸媒原印问题</th><th>实机核验修正结论</th></tr></thead>
              <tbody>
                ${errata.map((e) => `
                  <tr>
                    <td><strong>${esc(e.where)}</strong></td>
                    <td class="dos-muted-cell">${esc(e.issue)}</td>
                    <td class="dos-choice-cell">${esc(e.fix)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
      ` : ''}
    `;
  }

  function renderDq7rTabletsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.dqTabSearch.trim().toLowerCase();
    const list = (dossier.tablets || []).filter((t) => {
      const done = !!(t.checkId && checked[t.checkId]);
      if (ui.dqTabEra === 'pending' && done) return false;
      if ((ui.dqTabEra === '过去' || ui.dqTabEra === '现代') && t.era !== ui.dqTabEra) return false;
      if (['黄', '红', '绿', '蓝', '灰', '深蓝', '黑', '银', '金'].includes(ui.dqTabEra) && t.color !== ui.dqTabEra) return false;
      if (q) {
        const hay = `${t.no} ${t.era} ${t.color || ''} ${t.loc} ${t.how} ${t.stage || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到神奇石板记录。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>战历序号</th><th>时代</th><th>色系</th><th>地点与获取方法</th><th>进度与跳转</th></tr></thead>
          <tbody>
            ${list.map((t) => {
              const done = !!(t.checkId && checked[t.checkId]);
              return `
                <tr class="${done ? 'is-star' : ''}">
                  <td><strong>#${esc(t.no)}</strong></td>
                  <td><span class="dos-mini-pill">${esc(t.era)}</span></td>
                  <td><span class="dos-elem-tag">${esc(t.color || '石板')}</span></td>
                  <td><strong>${esc(t.loc)}</strong> — ${esc(t.how)}</td>
                  <td>
                    ${done ? '<span class="dos-status-pill is-max">✓ 已收</span> ' : ''}
                    ${t.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(t.stage)}">阶段 ${esc(t.stage)} →</button>` : ''}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderDq7rMedalsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.dqMedalSearch.trim().toLowerCase();
    const list = (dossier.medals || []).filter((m) => {
      const done = !!(m.checkId && checked[m.checkId]);
      if (ui.dqMedalFilter === 'pending' && done) return false;
      if (ui.dqMedalFilter === 'key' && !m.keyReq) return false;
      if ((ui.dqMedalFilter === '过去' || ui.dqMedalFilter === '现代') && m.era !== ui.dqMedalFilter) return false;
      if (q) {
        const hay = `${m.no} ${m.flowNo || ''} ${m.era} ${m.loc} ${m.how} ${m.keyReq || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到小徽章记录。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>笔记序号</th><th>流程序</th><th>时代</th><th>地点与精确拿法</th><th>进度与跳转</th></tr></thead>
          <tbody>
            ${list.map((m) => {
              const done = !!(m.checkId && checked[m.checkId]);
              return `
                <tr class="${done ? 'is-star' : ''}">
                  <td><strong>#${esc(m.no)}</strong></td>
                  <td class="dos-muted-cell">${esc(m.flowNo || '')}</td>
                  <td><span class="dos-mini-pill">${esc(m.era)}</span></td>
                  <td><strong>${esc(m.loc)}</strong> — ${esc(m.how)}${m.keyReq ? ` <span class="dos-warn-tag">需${esc(m.keyReq)}</span>` : ''}</td>
                  <td>
                    ${done ? '<span class="dos-status-pill is-max">✓ 已收</span> ' : ''}
                    ${m.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(m.stage)}">阶段 ${esc(m.stage)} →</button>` : ''}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderDq7rMedalRewardsRowsHtml(medDone, dossier) {
    const rewards = dossier.medalRewards || [];
    return rewards.map((r) => {
      const reached = medDone >= Number(r.count || 0);
      return `
        <tr class="${reached || r.star ? 'is-star' : ''}">
          <td><strong>${esc(r.count)} 枚</strong></td>
          <td class="dos-choice-cell"><strong>${esc(r.reward)}</strong>${r.note ? ` <span class="dos-muted-cell">(${esc(r.note)})</span>` : ''}</td>
          <td class="dos-muted-cell">${Number(r.count) <= 50 ? '古兰艾斯塔德城 1F 右侧 / 徽章王城堡' : '徽章王的城堡（魔法地毯解锁）'}</td>
          <td>${reached ? '<span class="dos-status-pill is-max">✓ 可兑换</span>' : '<span class="dos-mini-pill">待累计</span>'}</td>
        </tr>
      `;
    }).join('');
  }

  function renderCollectiblesSection(game, dossier) {
    const checked = (game && game.checked) || {};
    const all = (game && game.allChecklist) || [];
    let medDone = 0;
    all.forEach((it) => {
      if (it && it.id && checked[it.id] && it.metric === 'medals') medDone += Number(it.metricValue || 1);
    });
    const tabFilters = [
      { id: 'all', label: `全部 (${(dossier.tablets || []).length})` },
      { id: '过去', label: '过去时空' },
      { id: '现代', label: '现代时空' },
      { id: '黄', label: '黄' },
      { id: '红', label: '红' },
      { id: '绿', label: '绿' },
      { id: '蓝', label: '蓝' },
      { id: '灰', label: '灰' },
      { id: '深蓝', label: '深蓝' },
      { id: '黑', label: '黑' },
      { id: '银', label: '银' },
      { id: '金', label: '金' },
      { id: 'pending', label: '仅看未收' },
    ];
    const medFilters = [
      { id: 'all', label: '全部 (100枚)' },
      { id: '过去', label: '过去时空' },
      { id: '现代', label: '现代时空' },
      { id: 'key', label: '需各类钥匙' },
      { id: 'pending', label: '仅看未收' },
    ];
    const rewards = dossier.medalRewards || [];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-tablets">全 71 块神奇石板</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-medals">全 100 枚小徽章</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-dq-rewards">19 档小徽章兑换奖励</button>
      </div>

      <section id="dos-dq-tablets" class="dos-card">
        <div class="dos-card-head">
          <h2>全 71 块神奇石板碎片总表（按战历石板清单排序）</h2>
          <span class="dos-chip">与各阶段总检查实时同步</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-dq-tab-search" type="search" class="lib-input" value="${esc(ui.dqTabSearch)}" placeholder="搜战历序号、地点或获取方式（如：东方塔、井底、斗技场、50枚）..." />
          </div>
          <div class="dos-filter-row">
            ${tabFilters.map((f) => `<button type="button" class="filter-pill${ui.dqTabEra === f.id ? ' active' : ''}" data-dq-tab-era="${esc(f.id)}">${esc(f.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-dq-tab-results">${renderDq7rTabletsHtml(game, dossier)}</div>
      </section>

      <section id="dos-dq-medals" class="dos-card">
        <div class="dos-card-head">
          <h2>全 100 枚小徽章定位总表（按战历小徽章笔记 1–100 排序）</h2>
          <span class="dos-chip">已修正流程序 #38 与 #85 错印</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-dq-med-search" type="search" class="lib-input" value="${esc(ui.dqMedalSearch)}" placeholder="搜笔记序号、流程序、地点或钥匙要求（如：墓碑、死地、最后的钥匙、#94）..." />
          </div>
          <div class="dos-filter-row">
            ${medFilters.map((f) => `<button type="button" class="filter-pill${ui.dqMedalFilter === f.id ? ' active' : ''}" data-dq-med-filter="${esc(f.id)}">${esc(f.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-dq-med-results">${renderDq7rMedalsHtml(game, dossier)}</div>
      </section>

      <section id="dos-dq-rewards" class="dos-card">
        <div class="dos-card-head">
          <h2>小徽章全 19 档兑换奖励一览（5–50 枚城堡前台 / 55–100 枚徽章王城堡）</h2>
          <span class="dos-chip" id="dos-dq-medal-tier-chip">当前已勾选 ${medDone}/100 枚</span>
        </div>
        <div class="dos-table-wrap">
          <table class="dos-table dos-table-tight">
            <thead><tr><th>累计枚数</th><th>兑换奖励</th><th>兑换地点</th><th>达成状态</th></tr></thead>
            <tbody id="dos-dq-rewards-body">${renderDq7rMedalRewardsRowsHtml(medDone, dossier)}</tbody>
          </table>
        </div>
      </section>
    `;
  }

  function renderDq7rArmoryHtml(dossier) {
    const q = ui.dqArmSearch.trim().toLowerCase();
    const list = (dossier.armory || []).filter((it) => {
      if (ui.dqArmCat === 'lucky') {
        if (!String(it.loc || '').includes('驿站')) return false;
      } else if (ui.dqArmCat === 'arena') {
        if (!String(it.loc || '').includes('斗技场')) return false;
      } else if (ui.dqArmCat === 'medal') {
        if (!String(it.loc || '').includes('徽章王')) return false;
      } else if (ui.dqArmCat !== 'all' && it.cat !== ui.dqArmCat) {
        return false;
      }
      if (q) {
        const hay = `${it.no} ${it.name} ${it.catLabel || ''} ${it.loc || ''} ${it.drop || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到装备或怪物之心，试试切换部位或换个关键词。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>部位 / 序</th><th>装备 / 饰品名称</th><th>主要获取场所（驿站多出自好运对对碰）</th><th>会掉落的怪物</th></tr></thead>
          <tbody>
            ${list.map((it) => `
              <tr class="${it.cat === 'heart' || String(it.loc || '').includes('斗技场') ? 'is-star' : ''}">
                <td><span class="dos-mini-pill">${esc(it.catLabel)} #${esc(it.no)}</span></td>
                <td><strong>${esc(it.name)}</strong></td>
                <td>${esc(it.loc || '—')}</td>
                <td class="dos-muted-cell">${esc(it.drop || '—')}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderArmorySection(dossier) {
    const items = dossier.armory || [];
    const cats = [
      { id: 'all', label: `全部 (${items.length})` },
      { id: 'weapon', label: '武器 (111)' },
      { id: 'shield', label: '盾牌 (24)' },
      { id: 'helmet', label: '头盔 (33)' },
      { id: 'armor', label: '防具 (69)' },
      { id: 'accessory', label: '饰品 (33)' },
      { id: 'heart', label: '怪物之心 (41)' },
      { id: 'lucky', label: '驿站对对碰' },
      { id: 'arena', label: '斗技场限定' },
      { id: 'medal', label: '小徽章兑换' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全 ${items.length} 件装备、饰品与 41 枚怪物之心完整图鉴（道具收藏家白金必备）</h2>
          <span class="dos-chip">按游戏内战历顺序 · 已修正奇迹之剑等错印</span>
        </div>
        <p class="dos-tip-line">白金奖杯「道具收藏家」要求集齐武器、盾牌、头盔、防具、饰品与重要道具。建议通关后优先在驿站刷齐「好运对对碰」限定件（避免重复刷普通装备），再补齐斗技场与怪物专属掉落。</p>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-dq-arm-search" type="search" class="lib-input" value="${esc(ui.dqArmSearch)}" placeholder="搜装备名、怪物之心、获取地点或掉落怪（如：流浪金属、风之帽子、伊兹莱尔、神之心）..." />
          </div>
          <div class="dos-filter-row">
            ${cats.map((c) => `<button type="button" class="filter-pill${ui.dqArmCat === c.id ? ' active' : ''}" data-dq-arm-cat="${esc(c.id)}">${esc(c.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-dq-arm-results">${renderDq7rArmoryHtml(dossier)}</div>
      </section>
    `;
  }

  /* ==================== YK3 SYSTEMS, SUBSTORIES & LOCKERS ==================== */
  function renderYk3BossesHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.ykBossSearch.trim().toLowerCase();
    const list = (sys.bosses || []).filter((b) => {
      if (ui.ykBossGroup !== 'all' && b.group !== ui.ykBossGroup) return false;
      if (q) {
        const hay = `${b.name} ${b.loc || ''} ${b.weak || ''} ${b.tip || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到 Boss 或试炼记录，试试换个章节或招式关键词。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table">
          <thead><tr><th>出场章节 / 地点</th><th>Boss / 终极试炼</th><th>核心破招要点</th><th>实机多阶段对策详解</th></tr></thead>
          <tbody>
            ${list.map((b) => `
              <tr class="${b.star ? 'is-star' : ''}">
                <td>
                  <strong>${esc(b.loc || '')}</strong>
                  ${b.stage ? `<div style="margin-top:4px;"><button type="button" class="mini-btn" data-dos-jump-stage="${esc(b.stage)}">阶段 ${esc(b.stage)} →</button></div>` : ''}
                </td>
                <td><strong>${esc(b.name)}</strong></td>
                <td class="dos-choice-cell">${esc(b.weak || '')}</td>
                <td>${esc(b.tip || '')}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderYk3SystemsSection(game, dossier) {
    const sys = dossier.systems || {};
    const styles = sys.styles || [];
    const statuses = sys.statusEffects || [];
    const modes = sys.sideModes || [];
    const loadouts = sys.loadouts || [];
    const recruits = sys.specialRecruits || [];
    const errata = sys.errata || [];
    const tacticalSheets = (dossier.twilightSheets || []).filter((s) => !String(s.file || '').includes('lockers') && !String(s.file || '').includes('high-keys'));
    const bossGroups = [
      { id: 'all', label: `全部 (${(sys.bosses || []).length})` },
      { id: 'story', label: '本篇主线 Boss' },
      { id: 'amon', label: '双亚门终战' },
      { id: 'darkties', label: '外传 Dark Ties & 生存战' },
    ];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-yk-combat">双主角战斗风格与异常</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-yk-modes">四大核心玩法与苦瓜暴富</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-yk-loadouts">毕业手机配装与通关队友</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-yk-boss">全 13 场 Boss 与双亚门</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-yk-tactical">战术实机图解</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-yk-errata">UCG 勘误录</button>
      </div>

      <section id="dos-yk-combat" class="dos-card">
        <div class="dos-card-head">
          <h2>双主角战斗风格（堂岛之龙·极 / 琉球 8 武器 / 暗觉醒）& 9 种异常状态</h2>
          <span class="dos-chip">琉球持盾可防刀枪弹反亚门</span>
        </div>
        <div class="dos-shop-grid">
          ${styles.map((st) => `
            <article class="dos-shop-card">
              <div class="dos-shop-top">
                <strong>${esc(st.name)}</strong>
                <span class="dos-mini-pill">${esc(st.tag || '')}</span>
              </div>
              <p>${esc(st.desc || '')}</p>
            </article>
          `).join('')}
        </div>
        <h3 class="dos-subhead">全 9 种异常状态效果速查</h3>
        <div class="dos-shop-grid">
          ${statuses.map((ef) => `
            <article class="dos-shop-card">
              <div class="dos-shop-top"><strong>${esc(ef.name)}</strong></div>
              <p>${esc(ef.effect)}</p>
            </article>
          `).join('')}
        </div>
      </section>

      <section id="dos-yk-modes" class="dos-card">
        <div class="dos-card-head">
          <h2>不良之龙 · 牵牛花 3 阶段暴富 · 神田重塑 · 地狱生存战 800% 核心策略</h2>
          <span class="dos-chip">0 错过 · 30–50 小时白金核心循环</span>
        </div>
        <div class="dos-split-2">
          ${modes.map((m) => `
            <article class="dos-boss-card">
              <div class="dos-boss-top">
                <h3>${esc(m.name)}</h3>
                <span class="dos-boss-badge">${esc(m.badge || '')}</span>
              </div>
              <p>${esc(m.desc || '')}</p>
            </article>
          `).join('')}
        </div>
      </section>

      <section id="dos-yk-loadouts" class="dos-card">
        <div class="dos-card-head">
          <h2>亚门 / 不良之龙毕业手机 5 件套 & 双线通关限定 9 名特殊队友</h2>
          <span class="dos-chip">通外传立赠 4 名强援反哺本篇</span>
        </div>
        <div class="dos-split-2">
          <div class="dos-subpanel">
            <h3>两套实战推荐手机自定义配装</h3>
            ${loadouts.map((ld) => `
              <div class="dos-ngplus-box" style="margin-bottom:12px;">
                <h3>${esc(ld.mode)}</h3>
                <ul>${(ld.items || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
              </div>
            `).join('')}
          </div>
          <div class="dos-subpanel">
            <h3>不良之龙 · 9 名通关特殊角色加入条件</h3>
            <div class="dos-table-wrap">
              <table class="dos-table dos-table-tight">
                <thead><tr><th>特殊队友名称</th><th>解锁加入条件</th></tr></thead>
                <tbody>
                  ${recruits.map((r) => `
                    <tr class="${String(r.how).includes('外传') ? 'is-star' : ''}">
                      <td><strong>${esc(r.name)}</strong></td>
                      <td class="dos-choice-cell">${esc(r.how)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <section id="dos-yk-boss" class="dos-card">
        <div class="dos-card-head">
          <h2>全本篇主线 Boss、双亚门终战 & 外传 Dark Ties / 地狱生存战破法总表</h2>
          <span class="dos-chip">含宾馆 502→507→606→601 与峰打断回血</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-yk-boss-search" type="search" class="lib-input" value="${esc(ui.ykBossSearch)}" placeholder="搜 Boss 名、招式或地点（如：真岛、神田、刘家龙、峰义孝、亚门、碇新平、800%）..." />
          </div>
          <div class="dos-filter-row">
            ${bossGroups.map((g) => `<button type="button" class="filter-pill${ui.ykBossGroup === g.id ? ' active' : ''}" data-yk-boss-group="${esc(g.id)}">${esc(g.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-yk-boss-results">${renderYk3BossesHtml(dossier)}</div>
      </section>

      ${tacticalSheets.length ? `
        <section id="dos-yk-tactical" class="dos-card">
          <div class="dos-card-head">
            <h2>实机战术路线与生存战 HUD 图解（点击全屏放大）</h2>
            <span class="dos-chip">共 ${tacticalSheets.length} 张</span>
          </div>
          <div class="dos-tf-sheets">
            ${tacticalSheets.map((sh) => {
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

      ${errata.length ? `
        <section id="dos-yk-errata" class="dos-card">
          <div class="dos-card-head">
            <h2>UCG 2026 春季攻略专辑 · 实机交叉核验勘误录</h2>
            <span class="dos-chip">已全部修正入站 · 共 ${errata.length} 项</span>
          </div>
          <div class="dos-table-wrap">
            <table class="dos-table dos-table-tight">
              <thead><tr><th>位置</th><th>纸媒原印问题</th><th>实机核验修正结论</th></tr></thead>
              <tbody>
                ${errata.map((e) => `
                  <tr>
                    <td><strong>${esc(e.where)}</strong></td>
                    <td class="dos-muted-cell">${esc(e.issue)}</td>
                    <td class="dos-choice-cell">${esc(e.fix)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
      ` : ''}
    `;
  }

  function renderYk3SubstoriesHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.ykSubSearch.trim().toLowerCase();
    const list = (dossier.substories || []).filter((s) => {
      const done = !!(s.checkId && checked[s.checkId]);
      if (ui.ykSubFilter === 'pending' && done) return false;
      if (ui.ykSubFilter === 'recruit' && !s.recruit) return false;
      if ((ui.ykSubFilter === '琉球街' || ui.ykSubFilter === '神室町') && s.area !== ui.ykSubFilter) return false;
      if (q) {
        const hay = `${s.no} ${s.name} ${s.unlock} ${s.area} ${s.loc} ${s.tip} ${s.recruit || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到支线剧情记录，试试输入关键词（如：冲绳面条、冲浪者、阿现、龙宫城、韩流、亚门）。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>编号</th><th>支线名称</th><th>最早触发 / 区域</th><th>触发地点</th><th>关键选项、奖励与不良之龙招募</th><th>进度</th></tr></thead>
          <tbody>
            ${list.map((s) => {
              const done = !!(s.checkId && checked[s.checkId]);
              return `
                <tr class="${done || s.no === 31 || s.recruit ? 'is-star' : ''}">
                  <td><strong>#${esc(String(s.no).padStart(2, '0'))}</strong></td>
                  <td><strong>${esc(s.name)}</strong>${s.recruit ? `<div style="margin-top:4px;"><span class="dos-warn-tag">招募：${esc(s.recruit)}</span></div>` : ''}</td>
                  <td><span class="dos-mini-pill">${esc(s.area)}</span><div class="dos-muted-cell" style="margin-top:3px;">${esc(s.unlock)}</div></td>
                  <td>${esc(s.loc)}</td>
                  <td>${esc(s.tip)}</td>
                  <td>
                    ${done ? '<span class="dos-status-pill is-max">✓ 已清</span> ' : ''}
                    ${s.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(s.stage)}">阶段 ${esc(s.stage)} →</button>` : ''}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderSubstoriesSection(game, dossier) {
    const checked = (game && game.checked) || {};
    const subs = dossier.substories || [];
    const doneCnt = subs.filter((s) => s.checkId && checked[s.checkId]).length;
    const trioDone = !!checked.yk3_amon_trio;
    const filters = [
      { id: 'all', label: `全部 (${subs.length})` },
      { id: '琉球街', label: '琉球街' },
      { id: '神室町', label: '神室町' },
      { id: 'recruit', label: '招募不良之龙同伴' },
      { id: 'pending', label: '仅看未完成' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>本篇全 31 个支线剧情 & 亚门双战总索引（含不良之龙招募）</h2>
          <span class="dos-chip" id="dos-yk-sub-chip">支线 ${doneCnt}/${subs.length} · 暴走团亚门三兄弟 ${trioDone ? '✓ 已击破' : '待挑战'}</span>
        </div>
        <p class="dos-tip-line">所有 31 支线均无永久错过窗口，通关漫游模式均可补清；完成支线 #9、#12、#13、#14、#18、#26、#27、#28、#29、#30 可直接招募多名强力不良之龙队友。银杯《超越孽缘》需同时击败本篇支线 #31「亚门丈」与不良之龙终战「亚门三兄弟」。</p>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-yk-sub-search" type="search" class="lib-input" value="${esc(ui.ykSubSearch)}" placeholder="搜支线编号、名称、地点、选项或招募队友（如：冲浪者、阿现、韩流、一辉、亚门）..." />
          </div>
          <div class="dos-filter-row">
            ${filters.map((f) => `<button type="button" class="filter-pill${ui.ykSubFilter === f.id ? ' active' : ''}" data-yk-sub-filter="${esc(f.id)}">${esc(f.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-yk-sub-results">${renderYk3SubstoriesHtml(game, dossier)}</div>
      </section>
    `;
  }

  function renderYk3LockersHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.ykLkSearch.trim().toLowerCase();
    const list = (dossier.lockers || []).filter((l) => {
      const done = !!(l.checkId && checked[l.checkId]);
      if (ui.ykLkCity !== 'all' && l.cityKey !== ui.ykLkCity) return false;
      if (ui.ykLkFilter === 'high' && !l.isHigh) return false;
      if (ui.ykLkFilter === 'indoor' && (!l.special || l.isHigh)) return false;
      if (ui.ykLkFilter === 'pending' && done) return false;
      if (q) {
        const hay = `${l.code} ${l.city} ${l.loc} ${l.special || ''} ${l.reward}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到寄存箱钥匙记录，试试输入编号（如 F4、F5、B1）或奖励名（如 真岛像、雪月花）。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>编号</th><th>区域</th><th>实机详细坐标</th><th>特殊条件</th><th>箱内奖励</th><th>分组进度</th></tr></thead>
          <tbody>
            ${list.map((l) => {
              const done = !!(l.checkId && checked[l.checkId]);
              const isStar = l.code === 'F5' && l.cityKey === 'kamurocho' || (l.code === 'F4' && l.cityKey === 'ryukyu');
              return `
                <tr class="${done || isStar ? 'is-star' : ''}">
                  <td><strong>${esc(l.code)}</strong></td>
                  <td><span class="dos-mini-pill">${esc(l.city)}</span></td>
                  <td>${esc(l.loc)}</td>
                  <td>${l.special ? `<span class="${l.isHigh ? 'dos-warn-tag' : 'dos-elem-tag'}">${esc(l.special)}</span>` : '<span class="dos-muted-cell">地面直拾</span>'}</td>
                  <td class="dos-choice-cell">${esc(l.reward)}</td>
                  <td>
                    ${done ? '<span class="dos-status-pill is-max">✓ 组已收</span> ' : ''}
                    ${l.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(l.stage)}">阶段 ${esc(l.stage)} →</button>` : ''}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderLockersSection(game, dossier) {
    const checked = (game && game.checked) || {};
    const all = (game && game.allChecklist) || [];
    let lkDone = 0;
    all.forEach((it) => {
      if (it && it.id && checked[it.id] && it.metric === 'lockers') lkDone += Number(it.metricValue || 1);
    });
    const lockerSheets = (dossier.twilightSheets || []).filter((s) => String(s.file || '').includes('lockers') || String(s.file || '').includes('high-keys'));
    const cityFilters = [
      { id: 'all', label: '双城全部 (100 把)' },
      { id: 'ryukyu', label: '琉球街 (50 把)' },
      { id: 'kamurocho', label: '神室町 (50 把)' },
    ];
    const typeFilters = [
      { id: 'all', label: '全部位置' },
      { id: 'high', label: '20 处高空「x5」（L2+R2）' },
      { id: 'indoor', label: '室内 / 屋顶' },
      { id: 'pending', label: '仅看未勾选分组' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>琉球街 & 神室町全 100 把寄存箱钥匙大地图与 20 处高空瞄准合集</h2>
          <span class="dos-chip" id="dos-yk-lk-chip">当前已勾选 ${lkDone}/100 把 · 点击全屏放大</span>
        </div>
        <p class="dos-tip-line">已直接修正原杂志 P140 琉球地图的 A4/E4 重复与漏标 F4 错印！规律：所有尾号为 5 的钥匙（A5–J5，每城 10 把共 20 把）均位于屋檐/招牌高处，必须长按 L2（Xbox LT）开启搜寻模式并用 R2（RT）通讯吸附；神室町 F5 产出亚门战毕业挂饰「真岛像」务必优先拿下！</p>
        <div class="dos-tf-sheets">
          ${lockerSheets.map((sh) => {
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

      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全 100 把寄存箱钥匙文字坐标、特殊条件与箱内奖励速查表</h2>
          <span class="dos-chip">已修正 B1《神室雪月花》错印</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-yk-lk-search" type="search" class="lib-input" value="${esc(ui.ykLkSearch)}" placeholder="搜钥匙编号、地标或奖励（如：F4、F5、真岛像、雪月花、美丽酒馆、击球中心）..." />
          </div>
          <div class="dos-filter-row">
            ${cityFilters.map((c) => `<button type="button" class="filter-pill${ui.ykLkCity === c.id ? ' active' : ''}" data-yk-lk-city="${esc(c.id)}">${esc(c.label)}</button>`).join('')}
          </div>
          <div class="dos-filter-row">
            ${typeFilters.map((f) => `<button type="button" class="dos-seg-btn${ui.ykLkFilter === f.id ? ' active' : ''}" data-yk-lk-filter="${esc(f.id)}">${esc(f.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-yk-lk-results">${renderYk3LockersHtml(game, dossier)}</div>
      </section>
    `;
  }

  /* ==================== NIOH 3 SYSTEMS, 14 WEAPONS, 121 SKILLS & 38 MYTHS ==================== */
  function renderNioh3BossesHtml(dossier) {
    const sys = dossier.systems || {};
    const q = ui.n3BossSearch.trim().toLowerCase();
    const list = (sys.bosses || []).filter((b) => {
      if (ui.n3BossGroup !== 'all' && b.group !== ui.n3BossGroup) return false;
      if (q) {
        const hay = `${b.name} ${b.loc || ''} ${b.weak || ''} ${b.tip || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到 BOSS 记录，试试搜索时代名、Boss 名或属性词（如：武田、冲田、源赖朝、比留呼、血刀修罗）。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table">
          <thead><tr><th>时代 / 关卡</th><th>BOSS 名称</th><th>核心弱点与破招思路</th><th>实机多阶段对策详解</th></tr></thead>
          <tbody>
            ${list.map((b) => `
              <tr class="${b.star ? 'is-star' : ''}">
                <td>
                  <strong>${esc(b.loc || '')}</strong>
                  ${b.stage ? `<div style="margin-top:4px;"><button type="button" class="mini-btn" data-dos-jump-stage="${esc(b.stage)}">阶段 ${esc(b.stage)} →</button></div>` : ''}
                </td>
                <td><strong>${esc(b.name)}</strong></td>
                <td class="dos-choice-cell">${esc(b.weak || '')}</td>
                <td>${esc(b.tip || '')}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderNioh3SystemsSection(dossier) {
    const sys = dossier.systems || {};
    const styles = sys.styles || [];
    const pillars = sys.pillars || [];
    const errata = sys.errata || [];
    const bossGroups = [
      { id: 'all', label: `全部 (${(sys.bosses || []).length})` },
      { id: 'sengoku', label: '1572 战国' },
      { id: 'heian', label: '1190 平安 & 247 古代' },
      { id: 'bakumatsu', label: '1864 幕末' },
      { id: 'edo', label: '1622 江户终战 & 血刀修罗' },
    ];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-styles">武士 × 忍者双风格</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-pillars">探索度·阴阳箱·铁匠铺</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-boss">全 19 核心 BOSS 与血刀修罗</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-errata">UCG 勘误录</button>
      </div>

      <section id="dos-n3-styles" class="dos-card">
        <div class="dos-card-head">
          <h2>武士风格 × 忍者风格核心机制与双风格大招反击总览</h2>
          <span class="dos-chip">R2 转心破红光 · 1.03.03 基准</span>
        </div>
        <div class="dos-shop-grid">
          ${styles.map((st) => `
            <article class="dos-shop-card">
              <div class="dos-shop-top">
                <strong>${esc(st.name)}</strong>
                <span class="dos-mini-pill">${esc(st.tag || '')}</span>
              </div>
              <p>${esc(st.desc || '')}</p>
            </article>
          `).join('')}
        </div>
      </section>

      <section id="dos-n3-pillars" class="dos-card">
        <div class="dos-card-head">
          <h2>探索度 Lv4、阴阳箱魂核、四大庇佑、铁匠铺 170/+15 与血刀修罗</h2>
          <span class="dos-chip">L3 免费无限洗点 · R3 一键吃灵石</span>
        </div>
        <div class="dos-split-2">
          ${pillars.map((p) => `
            <article class="dos-boss-card">
              <div class="dos-boss-top">
                <h3>${esc(p.name)}</h3>
                <span class="dos-boss-badge">${esc(p.badge || '')}</span>
              </div>
              <p>${esc(p.desc || '')}</p>
            </article>
          `).join('')}
        </div>
      </section>

      <section id="dos-n3-boss" class="dos-card">
        <div class="dos-card-head">
          <h2>全五大时代主线 BOSS、冲田总司 & 野外动态血刀修罗破法总表</h2>
          <span class="dos-chip">含忍者踩踏逃课与涂佛红光假动作提醒</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-n3-boss-search" type="search" class="lib-input" value="${esc(ui.n3BossSearch)}" placeholder="搜 BOSS 名、招式或属性忌讳（如：蛇骨婆、武田信玄、源赖朝、涂佛、冲田、比留呼）..." />
          </div>
          <div class="dos-filter-row">
            ${bossGroups.map((g) => `<button type="button" class="filter-pill${ui.n3BossGroup === g.id ? ' active' : ''}" data-n3-boss-group="${esc(g.id)}">${esc(g.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-n3-boss-results">${renderNioh3BossesHtml(dossier)}</div>
      </section>

      ${errata.length ? `
        <section id="dos-n3-errata" class="dos-card">
          <div class="dos-card-head">
            <h2>UCG 2026 春季攻略专辑 · 实机交叉核验勘误录</h2>
            <span class="dos-chip">已全部修正入站 · 共 ${errata.length} 项</span>
          </div>
          <div class="dos-table-wrap">
            <table class="dos-table dos-table-tight">
              <thead><tr><th>位置</th><th>纸媒原印问题</th><th>实机核验修正结论</th></tr></thead>
              <tbody>
                ${errata.map((e) => `
                  <tr>
                    <td><strong>${esc(e.where)}</strong></td>
                    <td class="dos-muted-cell">${esc(e.issue)}</td>
                    <td class="dos-choice-cell">${esc(e.fix)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
      ` : ''}
    `;
  }

  function renderNioh3WeaponsHtml(dossier) {
    const q = ui.n3WepSearch.trim().toLowerCase();
    const list = (dossier.weapons || []).filter((w) => {
      if (ui.n3WepStyle !== 'all' && w.style !== ui.n3WepStyle) return false;
      if (q) {
        const hay = `${w.name} ${w.styleLabel} ${w.stats} ${w.desc} ${w.skills} ${w.combo}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到对应武器或武技，试试输入武技名（如：无想剑、飞天剑、雪月花、连绵、鬼舞、番鹰）。</div>';
    return `
      <div class="dos-split-2">
        ${list.map((w) => `
          <article class="dos-boss-card">
            <div class="dos-boss-top">
              <h3>${esc(w.name)}</h3>
              <span class="dos-boss-badge">${esc(w.styleLabel)} · ${esc(w.stats)}</span>
            </div>
            <p style="margin:0;">${esc(w.desc)}</p>
            <div class="dos-boss-unlock"><strong>重点武技：</strong>${esc(w.skills)}</div>
            <div class="dos-warp-callout"><strong>推荐连招 / 立回：</strong>${esc(w.combo)}</div>
          </article>
        `).join('')}
      </div>
    `;
  }

  function renderWeaponsSection(dossier) {
    const list = dossier.weapons || [];
    const styles = [
      { id: 'all', label: `全部 14 种武器 (${list.length})` },
      { id: 'samurai', label: '武士风格（7 种）' },
      { id: 'ninja', label: '忍者风格（7 种）' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全 14 种武器心得：补正属性、重点武技与琢技/立回连招循环</h2>
          <span class="dos-chip">手甲须通关战国篇解锁 · 地狱武技 900 爱用度习得</span>
        </div>
        <p class="dos-tip-line">本作武士与忍者各有 7 种完全独立的近战武器与防具配置（装备界面按 R2 切换）。武士武器围绕「残心 / 流转 / 冬月 / 琢技 3 招循环」输出；忍者武器强烈建议将负重压在 30% 以下（A 敏），围绕「200% 背击 / 霞分身 / 识破 / 充能忍术」游击打空精。</p>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-n3-wep-search" type="search" class="lib-input" value="${esc(ui.n3WepSearch)}" placeholder="搜武器名、补正属性、武技或推荐套装（如：无想剑、飞天剑、手甲、旋棍、鬼舞、幻惑吞牛）..." />
          </div>
          <div class="dos-filter-row">
            ${styles.map((s) => `<button type="button" class="filter-pill${ui.n3WepStyle === s.id ? ' active' : ''}" data-n3-wep-style="${esc(s.id)}">${esc(s.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-n3-wep-results">${renderNioh3WeaponsHtml(dossier)}</div>
      </section>
    `;
  }

  function renderNioh3SkillsHtml(dossier) {
    const q = ui.n3SkillSearch.trim().toLowerCase();
    const list = (dossier.skills || []).filter((s) => {
      if (ui.n3SkillCat !== 'all' && s.cat !== ui.n3SkillCat) return false;
      if (q) {
        const hay = `${s.no} ${s.catLabel} ${s.name} ${s.how}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到对应技能记录，试试搜地点或技能名（如：流水、残心、妖姿洞、祇园、商人）。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>序号</th><th>流派分类</th><th>技能名称</th><th>实机入手途径（已修正附表多处错印）</th></tr></thead>
          <tbody>
            ${list.map((s) => `
              <tr>
                <td><strong>#${esc(String(s.no).padStart(3, '0'))}</strong></td>
                <td><span class="dos-mini-pill">${esc(s.catLabel)}</span></td>
                <td class="dos-choice-cell"><strong>${esc(s.name)}</strong></td>
                <td>${esc(s.how)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderNioh3MythsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const q = ui.n3MythSearch.trim().toLowerCase();
    const list = (dossier.myths || []).filter((m) => {
      const done = !!(m.checkId && checked[m.checkId]);
      if (ui.n3MythEra === 'pending' && done) return false;
      if (['sengoku', 'heian', 'bakumatsu'].includes(ui.n3MythEra) && m.eraKey !== ui.n3MythEra) return false;
      if (q) {
        const hay = `${m.no} ${m.era} ${m.name} ${m.loc} ${m.req} ${m.reward} ${m.tip}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (!list.length) return '<div class="dos-empty">没有匹配到奇谭支线记录。</div>';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>编号</th><th>时代 / 奇谭名</th><th>接取与前置</th><th>奖励与核心攻略要点</th><th>进度</th></tr></thead>
          <tbody>
            ${list.map((m) => {
              const done = !!(m.checkId && checked[m.checkId]);
              return `
                <tr class="${done ? 'is-star' : ''}">
                  <td><strong>#${esc(String(m.no).padStart(2, '0'))}</strong></td>
                  <td><span class="dos-mini-pill">${esc(m.era)}</span> <strong>${esc(m.name)}</strong></td>
                  <td>${esc(m.loc)}<div class="dos-muted-cell" style="margin-top:2px;">前置：${esc(m.req)}</div></td>
                  <td><div class="dos-choice-cell" style="margin-bottom:2px;">奖励：${esc(m.reward)}</div>${esc(m.tip)}</td>
                  <td>
                    ${done ? '<span class="dos-status-pill is-max">✓ 已清</span> ' : ''}
                    ${m.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(m.stage)}">阶段 ${esc(m.stage)} →</button>` : ''}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderNioh3RegionsHtml(game, dossier) {
    const checked = (game && game.checked) || {};
    const list = dossier.regions || [];
    if (!list.length) return '';
    return `
      <div class="dos-table-wrap">
        <table class="dos-table dos-table-tight">
          <thead><tr><th>时代</th><th>区域名称</th><th>核心收集品与关键强敌速览</th><th>探索满级进度</th></tr></thead>
          <tbody>
            ${list.map((r) => {
              const done = !!(r.checkId && checked[r.checkId]);
              return `
                <tr class="${done ? 'is-star' : ''}">
                  <td><span class="dos-mini-pill">${esc(r.era)}</span></td>
                  <td><strong>${esc(r.name)}</strong></td>
                  <td>${esc(r.summary)}</td>
                  <td>
                    ${done ? '<span class="dos-status-pill is-max">✓ Lv4</span> ' : ''}
                    ${r.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(r.stage)}">阶段 ${esc(r.stage)} →</button>` : ''}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderSkillsSection(game, dossier) {
    const checked = (game && game.checked) || {};
    const myths = dossier.myths || [];
    const myDone = myths.filter((m) => m.checkId && checked[m.checkId]).length;
    const regions = dossier.regions || [];
    const regDone = regions.filter((r) => r.checkId && checked[r.checkId]).length;
    const sheets = dossier.twilightSheets || [];
    const skillCats = [
      { id: 'all', label: `全部 (${(dossier.skills || []).length})` },
      { id: 'common', label: '共通 (42)' },
      { id: 'samurai', label: '武士 (39)' },
      { id: 'ninja', label: '忍者 (40)' },
    ];
    const mythEras = [
      { id: 'all', label: `全部 (${myths.length})` },
      { id: 'sengoku', label: '1572 战国 (15)' },
      { id: 'heian', label: '1190 平安 (12)' },
      { id: 'bakumatsu', label: '1864 幕末 (11)' },
      { id: 'pending', label: '仅看未完成' },
    ];
    return `
      <div class="dos-anchor-strip">
        <span class="stage-toc-label">专题速跳</span>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-skills">全 121 项技能入手总表</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-myths">全 38 项奇谭支线（金杯）</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-regions">30 开放区域探索总表</button>
        <button type="button" class="stage-toc-pill" data-dos-scroll="#dos-n3-maps">全 9 张时代实机地图集</button>
      </div>

      <section id="dos-n3-skills" class="dos-card">
        <div class="dos-card-head">
          <h2>全 121 项被动技能入手总表（共通 42 · 武士 39 · 忍者 40）</h2>
          <span class="dos-chip">神社「管理技能」按 COST 装配</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-n3-skill-search" type="search" class="lib-input" value="${esc(ui.n3SkillSearch)}" placeholder="搜技能名或地点（如：流水、克刚、残心、识破、滨松、祇园、商人）..." />
          </div>
          <div class="dos-filter-row">
            ${skillCats.map((c) => `<button type="button" class="filter-pill${ui.n3SkillCat === c.id ? ' active' : ''}" data-n3-skill-cat="${esc(c.id)}">${esc(c.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-n3-skill-results">${renderNioh3SkillsHtml(dossier)}</div>
      </section>

      <section id="dos-n3-myths" class="dos-card">
        <div class="dos-card-head">
          <h2>全三大时代 38 项大地图奇谭总索引（对应金杯《回应万民之声者》）</h2>
          <span class="dos-chip" id="dos-n3-myth-chip">奇谭进度 ${myDone}/${myths.length} · 与流程实时同步</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-n3-myth-search" type="search" class="lib-input" value="${esc(ui.n3MythSearch)}" placeholder="搜奇谭名、NPC、解锁高手或奖励（如：铁匠、大太法师、龙麻吕、风魔、巴御前、冲田）..." />
          </div>
          <div class="dos-filter-row">
            ${mythEras.map((e) => `<button type="button" class="filter-pill${ui.n3MythEra === e.id ? ' active' : ''}" data-n3-myth-era="${esc(e.id)}">${esc(e.label)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-n3-myth-results">${renderNioh3MythsHtml(game, dossier)}</div>
      </section>

      ${regions.length ? `
        <section id="dos-n3-regions" class="dos-card">
          <div class="dos-card-head">
            <h2>三大时代全 30 座开放区域探索度 Lv4 总表</h2>
            <span class="dos-chip" id="dos-n3-reg-chip">已满级 ${regDone}/${regions.length} 区 · 实时同步</span>
          </div>
          <div id="dos-n3-reg-results">${renderNioh3RegionsHtml(game, dossier)}</div>
        </section>
      ` : ''}

      ${sheets.length ? `
        <section id="dos-n3-maps" class="dos-card">
          <div class="dos-card-head">
            <h2>全五大时代 30 开放区域 & 2 座线性迷宫实机地图集（点击全屏放大）</h2>
            <span class="dos-chip">共 ${sheets.length} 张高清图集 · 已纳入离线包</span>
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

  function renderSystemsSection(game, dossier) {
    const sys = dossier.systems || {};
    if (sys.kind === 'p3r') return renderP3RSystemsSection(dossier);
    if (sys.kind === 'astro-bot') return renderAstroSystemsSection(dossier);
    if (sys.kind === 'dq7r') return renderDq7rSystemsSection(dossier);
    if (sys.kind === 'yk3') return renderYk3SystemsSection(game, dossier);
    if (sys.kind === 'nioh3') return renderNioh3SystemsSection(dossier);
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

  /* ==================== 4. CHARACTER GALLERY (+ OPTIONAL VISUAL SHEETS) ==================== */
  function renderCharactersSection(game, dossier) {
    const chars = dossier.characters || [];
    const sheets = dossier.twilightSheets || [];
    const checked = (game && game.checked) || {};
    const tfList = (game && game.meta && game.meta.companion && game.meta.companion.twilightFragments) || [];
    const tfDone = tfList.filter((tf) => tf.checkId && checked[tf.checkId]).length;
    const charsTitle = dossier.charactersTitle || `全 ${chars.length} 角色设定与专属人格面具画廊`;
    const subBoxLabel = dossier.characterSubLabel || '专属人格面具';
    const sheetsTitle = dossier.sheetsTitle || '现实世界 17 枚黄昏碎片实机红圈定位图鉴';
    const sheetsChip = dossier.sheetsBadge || (tfList.length ? `已收 ${tfDone}/${tfList.length} 枚 · 点击放大` : '点击图片全屏放大');
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>${esc(charsTitle)}</h2>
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
                    ${c.cv ? `<span class="dos-char-cv">CV：${esc(c.cv)}</span>` : ''}
                  </div>
                  <div class="dos-char-role">${esc(c.role)}</div>
                  <p class="dos-char-bio">${esc(c.bio)}</p>
                  <div class="dos-persona-box">
                    <div class="dos-persona-head">
                      <span>${esc(c.subLabel || subBoxLabel)}</span>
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
            <h2>${esc(sheetsTitle)}</h2>
            <span class="dos-chip" id="dos-tf-progress">${esc(sheetsChip)}</span>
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

      ${spinoffs.length ? `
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
      ` : ''}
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
    if (sec === 'systems') bodyHtml = renderSystemsSection(game, dossier);
    else if (sec === 'coop') bodyHtml = renderCoopSection(game, dossier);
    else if (sec === 'calendar') bodyHtml = renderCalendarSection(dossier);
    else if (sec === 'characters') bodyHtml = renderCharactersSection(game, dossier);
    else if (sec === 'galaxies') bodyHtml = renderGalaxiesSection(game, dossier);
    else if (sec === 'hub') bodyHtml = renderHubSection(game, dossier);
    else if (sec === 'collectibles') bodyHtml = renderCollectiblesSection(game, dossier);
    else if (sec === 'armory') bodyHtml = renderArmorySection(dossier);
    else if (sec === 'substories') bodyHtml = renderSubstoriesSection(game, dossier);
    else if (sec === 'lockers') bodyHtml = renderLockersSection(game, dossier);
    else if (sec === 'weapons') bodyHtml = renderWeaponsSection(dossier);
    else if (sec === 'skills') bodyHtml = renderSkillsSection(game, dossier);
    else if (sec === 'trophies') bodyHtml = renderTrophiesSection(dossier, game);
    else bodyHtml = renderSystemsSection(game, dossier);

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
    } else if (norm === 'collectibles') {
      const tEl = container.querySelector('#dos-dq-tab-results');
      if (tEl) tEl.innerHTML = renderDq7rTabletsHtml(game, dossier);
      const mEl = container.querySelector('#dos-dq-med-results');
      if (mEl) mEl.innerHTML = renderDq7rMedalsHtml(game, dossier);
      const rChip = container.querySelector('#dos-dq-medal-tier-chip');
      const rBody = container.querySelector('#dos-dq-rewards-body');
      if (rChip || rBody) {
        const checked = (game && game.checked) || {};
        let medDone = 0;
        ((game && game.allChecklist) || []).forEach((it) => {
          if (it && it.id && checked[it.id] && it.metric === 'medals') medDone += Number(it.metricValue || 1);
        });
        if (rChip) rChip.textContent = `当前已勾选 ${medDone}/100 枚`;
        if (rBody) rBody.innerHTML = renderDq7rMedalRewardsRowsHtml(medDone, dossier);
      }
    } else if (norm === 'substories') {
      const subEl = container.querySelector('#dos-yk-sub-results');
      if (subEl) subEl.innerHTML = renderYk3SubstoriesHtml(game, dossier);
      const chipEl = container.querySelector('#dos-yk-sub-chip');
      if (chipEl) {
        const checked = (game && game.checked) || {};
        const subs = dossier.substories || [];
        const doneCnt = subs.filter((s) => s.checkId && checked[s.checkId]).length;
        chipEl.textContent = `支线 ${doneCnt}/${subs.length} · 暴走团亚门三兄弟 ${checked.yk3_amon_trio ? '✓ 已击破' : '待挑战'}`;
      }
    } else if (norm === 'lockers') {
      const lkEl = container.querySelector('#dos-yk-lk-results');
      if (lkEl) lkEl.innerHTML = renderYk3LockersHtml(game, dossier);
      const chipEl = container.querySelector('#dos-yk-lk-chip');
      if (chipEl) {
        const checked = (game && game.checked) || {};
        let lkDone = 0;
        ((game && game.allChecklist) || []).forEach((it) => {
          if (it && it.id && checked[it.id] && it.metric === 'lockers') lkDone += Number(it.metricValue || 1);
        });
        chipEl.textContent = `当前已勾选 ${lkDone}/100 把 · 点击全屏放大`;
      }
    } else if (norm === 'skills') {
      const myEl = container.querySelector('#dos-n3-myth-results');
      if (myEl) myEl.innerHTML = renderNioh3MythsHtml(game, dossier);
      const chipEl = container.querySelector('#dos-n3-myth-chip');
      if (chipEl) {
        const checked = (game && game.checked) || {};
        const myths = dossier.myths || [];
        const myDone = myths.filter((m) => m.checkId && checked[m.checkId]).length;
        chipEl.textContent = `奇谭进度 ${myDone}/${myths.length} · 与流程实时同步`;
      }
      const regEl = container.querySelector('#dos-n3-reg-results');
      if (regEl) regEl.innerHTML = renderNioh3RegionsHtml(game, dossier);
      const regChip = container.querySelector('#dos-n3-reg-chip');
      if (regChip) {
        const checked = (game && game.checked) || {};
        const regions = dossier.regions || [];
        const regDone = regions.filter((r) => r.checkId && checked[r.checkId]).length;
        regChip.textContent = `已满级 ${regDone}/${regions.length} 区 · 实时同步`;
      }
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
      // DQ7R Vocations & Bosses search / filters
      const dqVocInp = container.querySelector('#dos-dq-voc-search');
      if (dqVocInp) {
        let comp = false;
        const apply = () => {
          ui.dqVocSearch = dqVocInp.value;
          const resEl = container.querySelector('#dos-dq-voc-results');
          if (resEl) resEl.innerHTML = renderDq7rVocationsHtml(dossier);
        };
        dqVocInp.addEventListener('compositionstart', () => { comp = true; });
        dqVocInp.addEventListener('compositionend', () => { comp = false; apply(); });
        dqVocInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-dq-voc-tier]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.dqVocTier = btn.getAttribute('data-dq-voc-tier') || 'all';
          container.querySelectorAll('[data-dq-voc-tier]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-dq-voc-tier') === ui.dqVocTier));
          const resEl = container.querySelector('#dos-dq-voc-results');
          if (resEl) resEl.innerHTML = renderDq7rVocationsHtml(dossier);
        });
      });
      const dqBossInp = container.querySelector('#dos-dq-boss-search');
      if (dqBossInp) {
        let comp = false;
        const apply = () => {
          ui.dqBossSearch = dqBossInp.value;
          const resEl = container.querySelector('#dos-dq-boss-results');
          if (resEl) resEl.innerHTML = renderDq7rBossesHtml(dossier);
        };
        dqBossInp.addEventListener('compositionstart', () => { comp = true; });
        dqBossInp.addEventListener('compositionend', () => { comp = false; apply(); });
        dqBossInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-dq-boss-group]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.dqBossGroup = btn.getAttribute('data-dq-boss-group') || 'all';
          container.querySelectorAll('[data-dq-boss-group]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-dq-boss-group') === ui.dqBossGroup));
          const resEl = container.querySelector('#dos-dq-boss-results');
          if (resEl) resEl.innerHTML = renderDq7rBossesHtml(dossier);
        });
      });
      // YK3 Bosses search & group filter
      const ykBossInp = container.querySelector('#dos-yk-boss-search');
      if (ykBossInp) {
        let comp = false;
        const apply = () => {
          ui.ykBossSearch = ykBossInp.value;
          const resEl = container.querySelector('#dos-yk-boss-results');
          if (resEl) resEl.innerHTML = renderYk3BossesHtml(dossier);
        };
        ykBossInp.addEventListener('compositionstart', () => { comp = true; });
        ykBossInp.addEventListener('compositionend', () => { comp = false; apply(); });
        ykBossInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-yk-boss-group]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.ykBossGroup = btn.getAttribute('data-yk-boss-group') || 'all';
          container.querySelectorAll('[data-yk-boss-group]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-yk-boss-group') === ui.ykBossGroup));
          const resEl = container.querySelector('#dos-yk-boss-results');
          if (resEl) resEl.innerHTML = renderYk3BossesHtml(dossier);
        });
      });
      // Nioh 3 Bosses search & group filter
      const n3BossInp = container.querySelector('#dos-n3-boss-search');
      if (n3BossInp) {
        let comp = false;
        const apply = () => {
          ui.n3BossSearch = n3BossInp.value;
          const resEl = container.querySelector('#dos-n3-boss-results');
          if (resEl) resEl.innerHTML = renderNioh3BossesHtml(dossier);
        };
        n3BossInp.addEventListener('compositionstart', () => { comp = true; });
        n3BossInp.addEventListener('compositionend', () => { comp = false; apply(); });
        n3BossInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-n3-boss-group]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.n3BossGroup = btn.getAttribute('data-n3-boss-group') || 'all';
          container.querySelectorAll('[data-n3-boss-group]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-n3-boss-group') === ui.n3BossGroup));
          const resEl = container.querySelector('#dos-n3-boss-results');
          if (resEl) resEl.innerHTML = renderNioh3BossesHtml(dossier);
        });
      });
    }

    if (sec === 'weapons') {
      const wepInp = container.querySelector('#dos-n3-wep-search');
      if (wepInp) {
        let comp = false;
        const apply = () => {
          ui.n3WepSearch = wepInp.value;
          const resEl = container.querySelector('#dos-n3-wep-results');
          if (resEl) resEl.innerHTML = renderNioh3WeaponsHtml(dossier);
        };
        wepInp.addEventListener('compositionstart', () => { comp = true; });
        wepInp.addEventListener('compositionend', () => { comp = false; apply(); });
        wepInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-n3-wep-style]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.n3WepStyle = btn.getAttribute('data-n3-wep-style') || 'all';
          container.querySelectorAll('[data-n3-wep-style]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-n3-wep-style') === ui.n3WepStyle));
          const resEl = container.querySelector('#dos-n3-wep-results');
          if (resEl) resEl.innerHTML = renderNioh3WeaponsHtml(dossier);
        });
      });
    }

    if (sec === 'skills') {
      const skInp = container.querySelector('#dos-n3-skill-search');
      if (skInp) {
        let comp = false;
        const apply = () => {
          ui.n3SkillSearch = skInp.value;
          const resEl = container.querySelector('#dos-n3-skill-results');
          if (resEl) resEl.innerHTML = renderNioh3SkillsHtml(dossier);
        };
        skInp.addEventListener('compositionstart', () => { comp = true; });
        skInp.addEventListener('compositionend', () => { comp = false; apply(); });
        skInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-n3-skill-cat]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.n3SkillCat = btn.getAttribute('data-n3-skill-cat') || 'all';
          container.querySelectorAll('[data-n3-skill-cat]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-n3-skill-cat') === ui.n3SkillCat));
          const resEl = container.querySelector('#dos-n3-skill-results');
          if (resEl) resEl.innerHTML = renderNioh3SkillsHtml(dossier);
        });
      });
      const myInp = container.querySelector('#dos-n3-myth-search');
      if (myInp) {
        let comp = false;
        const apply = () => {
          ui.n3MythSearch = myInp.value;
          const resEl = container.querySelector('#dos-n3-myth-results');
          if (resEl) resEl.innerHTML = renderNioh3MythsHtml(game, dossier);
        };
        myInp.addEventListener('compositionstart', () => { comp = true; });
        myInp.addEventListener('compositionend', () => { comp = false; apply(); });
        myInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-n3-myth-era]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.n3MythEra = btn.getAttribute('data-n3-myth-era') || 'all';
          container.querySelectorAll('[data-n3-myth-era]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-n3-myth-era') === ui.n3MythEra));
          const resEl = container.querySelector('#dos-n3-myth-results');
          if (resEl) resEl.innerHTML = renderNioh3MythsHtml(game, dossier);
        });
      });
    }

    if (sec === 'substories') {
      const subInp = container.querySelector('#dos-yk-sub-search');
      if (subInp) {
        let comp = false;
        const apply = () => {
          ui.ykSubSearch = subInp.value;
          const resEl = container.querySelector('#dos-yk-sub-results');
          if (resEl) resEl.innerHTML = renderYk3SubstoriesHtml(game, dossier);
        };
        subInp.addEventListener('compositionstart', () => { comp = true; });
        subInp.addEventListener('compositionend', () => { comp = false; apply(); });
        subInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-yk-sub-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.ykSubFilter = btn.getAttribute('data-yk-sub-filter') || 'all';
          container.querySelectorAll('[data-yk-sub-filter]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-yk-sub-filter') === ui.ykSubFilter));
          const resEl = container.querySelector('#dos-yk-sub-results');
          if (resEl) resEl.innerHTML = renderYk3SubstoriesHtml(game, dossier);
        });
      });
    }

    if (sec === 'lockers') {
      const lkInp = container.querySelector('#dos-yk-lk-search');
      if (lkInp) {
        let comp = false;
        const apply = () => {
          ui.ykLkSearch = lkInp.value;
          const resEl = container.querySelector('#dos-yk-lk-results');
          if (resEl) resEl.innerHTML = renderYk3LockersHtml(game, dossier);
        };
        lkInp.addEventListener('compositionstart', () => { comp = true; });
        lkInp.addEventListener('compositionend', () => { comp = false; apply(); });
        lkInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-yk-lk-city]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.ykLkCity = btn.getAttribute('data-yk-lk-city') || 'all';
          container.querySelectorAll('[data-yk-lk-city]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-yk-lk-city') === ui.ykLkCity));
          const resEl = container.querySelector('#dos-yk-lk-results');
          if (resEl) resEl.innerHTML = renderYk3LockersHtml(game, dossier);
        });
      });
      container.querySelectorAll('[data-yk-lk-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.ykLkFilter = btn.getAttribute('data-yk-lk-filter') || 'all';
          container.querySelectorAll('[data-yk-lk-filter]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-yk-lk-filter') === ui.ykLkFilter));
          const resEl = container.querySelector('#dos-yk-lk-results');
          if (resEl) resEl.innerHTML = renderYk3LockersHtml(game, dossier);
        });
      });
    }

    if (sec === 'collectibles') {
      const tabInp = container.querySelector('#dos-dq-tab-search');
      if (tabInp) {
        let comp = false;
        const apply = () => {
          ui.dqTabSearch = tabInp.value;
          const resEl = container.querySelector('#dos-dq-tab-results');
          if (resEl) resEl.innerHTML = renderDq7rTabletsHtml(game, dossier);
        };
        tabInp.addEventListener('compositionstart', () => { comp = true; });
        tabInp.addEventListener('compositionend', () => { comp = false; apply(); });
        tabInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-dq-tab-era]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.dqTabEra = btn.getAttribute('data-dq-tab-era') || 'all';
          container.querySelectorAll('[data-dq-tab-era]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-dq-tab-era') === ui.dqTabEra));
          const resEl = container.querySelector('#dos-dq-tab-results');
          if (resEl) resEl.innerHTML = renderDq7rTabletsHtml(game, dossier);
        });
      });
      const medInp = container.querySelector('#dos-dq-med-search');
      if (medInp) {
        let comp = false;
        const apply = () => {
          ui.dqMedalSearch = medInp.value;
          const resEl = container.querySelector('#dos-dq-med-results');
          if (resEl) resEl.innerHTML = renderDq7rMedalsHtml(game, dossier);
        };
        medInp.addEventListener('compositionstart', () => { comp = true; });
        medInp.addEventListener('compositionend', () => { comp = false; apply(); });
        medInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-dq-med-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.dqMedalFilter = btn.getAttribute('data-dq-med-filter') || 'all';
          container.querySelectorAll('[data-dq-med-filter]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-dq-med-filter') === ui.dqMedalFilter));
          const resEl = container.querySelector('#dos-dq-med-results');
          if (resEl) resEl.innerHTML = renderDq7rMedalsHtml(game, dossier);
        });
      });
    }

    if (sec === 'armory') {
      const armInp = container.querySelector('#dos-dq-arm-search');
      if (armInp) {
        let comp = false;
        const apply = () => {
          ui.dqArmSearch = armInp.value;
          const resEl = container.querySelector('#dos-dq-arm-results');
          if (resEl) resEl.innerHTML = renderDq7rArmoryHtml(dossier);
        };
        armInp.addEventListener('compositionstart', () => { comp = true; });
        armInp.addEventListener('compositionend', () => { comp = false; apply(); });
        armInp.addEventListener('input', () => { if (!comp) apply(); });
      }
      container.querySelectorAll('[data-dq-arm-cat]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ui.dqArmCat = btn.getAttribute('data-dq-arm-cat') || 'all';
          container.querySelectorAll('[data-dq-arm-cat]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-dq-arm-cat') === ui.dqArmCat));
          const resEl = container.querySelector('#dos-dq-arm-results');
          if (resEl) resEl.innerHTML = renderDq7rArmoryHtml(dossier);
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
