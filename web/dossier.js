/* Game Dossier Hub (Multi-Format Encyclopedia, COOP Choices, Calendar/Quizzes, Character Gallery, Trophies & Spin-offs) */
(() => {
  'use strict';

  const ICON_SVG = {
    systems: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    coop: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M12 7l1.8 3.6 4 .6-2.9 2.8.7 4-3.6-1.9L8.4 18l.7-4-2.9-2.8 4-.6L12 7z"/></svg>',
    calendar: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>',
    characters: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="9" cy="12" r="1.5" fill="currentColor"/><circle cx="15" cy="12" r="1.5" fill="currentColor"/></svg>',
    trophies: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/></svg>',
    book: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    search: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
  };

  const VALID_SECTIONS = ['systems', 'coop', 'calendar', 'characters', 'trophies'];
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
    // Systems interactive state
    bpCount: 2,
    bpRank: 3,
    techActive: '',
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

  function renderSystemsSection(dossier) {
    const sys = dossier.systems || {};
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
                  ${(c.triggers || []).map((t) => `<span class="dos-elem-tag${t.includes('*') ? ' is-book' : ''}">${esc(t)}</span>`).join('')}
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
                    <tr class="${s.skill.includes('★') ? 'is-star' : ''}">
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
      if (ui.coopFilter === 'party' && sl.category !== 'party') return false;
      if (ui.coopFilter === 'town' && sl.category !== 'town') return false;
      if (ui.coopFilter === 'auto' && sl.category !== 'auto') return false;
      if (ui.coopFilter === 'pending' && isMax) return false;
      if (ui.coopFilter === 'warning' && !sl.warning) return false;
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
      return '<div class="dos-empty">没有符合当前筛选条件的协助人，试试清空搜索词或切换分类。</div>';
    }
    return `
      <div class="dos-coop-grid">
        ${list.map((sl) => {
          const isMax = !!(sl.maxCheckId && checked[sl.maxCheckId]);
          const isUnl = isMax || !!(sl.unlockCheckId && checked[sl.unlockCheckId]);
          const key = sl.arcana;
          const isOpen = ui.coopExpanded.has(key);
          const statusTxt = isMax ? '✓ 已 MAX' : (isUnl ? '已建联' : '待建联');
          const statusCls = isMax ? 'is-max' : (isUnl ? 'is-unlocked' : '');
          const catTxt = sl.category === 'party' ? '怪盗团' : (sl.category === 'auto' ? '剧情自动' : '城市协助');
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
    const filters = [
      { id: 'all', label: `全部 (${sls.length})` },
      { id: 'party', label: '怪盗团主力' },
      { id: 'town', label: '城市协助人' },
      { id: 'auto', label: '剧情自动' },
      { id: 'pending', label: '仅看未满级' },
      { id: 'warning', label: '生死红线' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-coop-search" type="search" class="lib-input" value="${esc(ui.coopSearch)}" placeholder="搜索角色、塔罗牌或能力（如：瞬杀、按摩、相性占卜、明智）..." />
          </div>
          <div class="dos-filter-row">
            ${filters.map((f) => `<button type="button" class="filter-pill${ui.coopFilter === f.id ? ' active' : ''}" data-coop-filter="${f.id}">${esc(f.label)}</button>`).join('')}
            <button type="button" class="ghost-action-btn dos-toggle-all-btn" id="dos-coop-toggle-all">${allOpen ? '全部收起' : '全部展开选项表'}</button>
          </div>
        </div>
        <p class="dos-tip-line">提示：选项编号 ①②③ 对应游戏内每次对话的顺位选项，记得携带对应阿尔卡纳人格面具并善用命运 R5「相性占卜」零耗补好感；状态徽章与本站进度实时双向同步。</p>
        <div id="dos-coop-results">${renderCoopCardsHtml(game, dossier)}</div>
      </section>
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
      return '<div class="dos-empty">没有匹配到相关问答或填字，试试输入更短的关键词（如「四色」「樱花」「源义经」）。</div>';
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
    const quizMonths = ['all', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月', '1月'];
    const kinds = [
      { id: 'all', label: `全部 (${(dossier.quizzes || []).length})` },
      { id: 'crossword', label: '38 简中填字' },
      { id: 'class', label: '日常课堂' },
      { id: 'exam', label: '4 次期中/期末' },
      { id: 'tv', label: '电视问答' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全年关键日程与宫殿/红线月历（4 月 – 2 月）</h2>
          <span class="dos-chip">10 个月度总览</span>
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
          <h2>全学年简中课堂、期中期末、38 道填字与电视问答速查</h2>
          <span class="dos-chip">2022 简中复刻版实核</span>
        </div>
        <div class="dos-toolbar">
          <div class="dos-search-box">
            ${ICON_SVG.search}
            <input id="dos-quiz-search" type="search" class="lib-input" value="${esc(ui.quizSearch)}" placeholder="输入日期、题面关键词或谜底瞬间检索（如：7/11、填字、普利策、源义经）..." />
          </div>
          <div class="dos-filter-row">
            ${kinds.map((k) => `<button type="button" class="filter-pill${ui.quizKind === k.id ? ' active' : ''}" data-quiz-kind="${k.id}">${esc(k.label)}</button>`).join('')}
          </div>
          <div class="dos-filter-row dos-month-row">
            ${quizMonths.map((mo) => `<button type="button" class="dos-seg-btn${ui.quizMonth === mo ? ' active' : ''}" data-quiz-month="${mo}">${mo === 'all' ? '全年' : esc(mo)}</button>`).join('')}
          </div>
        </div>
        <div id="dos-quiz-results">${renderQuizResultsHtml(dossier)}</div>
      </section>
    `;
  }

  /* ==================== 4. CHARACTER GALLERY ==================== */
  function renderCharactersSection(game, dossier) {
    const chars = dossier.characters || [];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>心灵怪盗团 & 天鹅绒房间 · 全 11 角色设定画廊</h2>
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
    `;
  }

  /* ==================== 5. 53 TROPHIES & SERIES ==================== */
  function renderTrophyListHtml(dossier) {
    const q = ui.trophySearch.trim().toLowerCase();
    const list = (dossier.trophies || []).filter((t) => {
      if (ui.trophyCat !== 'all' && t.cat !== ui.trophyCat) return false;
      if (ui.trophyGrade === 'high' && t.grade === 'bronze') return false;
      if (ui.trophyGrade === 'bronze' && t.grade !== 'bronze') return false;
      if (q) {
        const hay = `${t.name} ${t.desc} ${t.tip || ''}`.toLowerCase();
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
        ${list.map((t) => `
          <div class="dos-trophy-card is-${esc(t.grade)}">
            <div class="dos-trophy-icon">${trophyIconSvg(t.grade)}</div>
            <div class="dos-trophy-body">
              <div class="dos-trophy-top">
                <strong>${esc(t.name)}</strong>
                <span class="dos-grade-pill is-${esc(t.grade)}">${gradeZh[t.grade] || '奖杯'}</span>
                ${t.stage ? `<button type="button" class="mini-btn" data-dos-jump-stage="${esc(t.stage)}">阶段 ${esc(t.stage)}</button>` : ''}
              </div>
              <p class="dos-trophy-desc">${esc(t.desc)}</p>
              ${t.tip ? `<p class="dos-trophy-tip">避坑：${esc(t.tip)}</p>` : ''}
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  function renderTrophiesSection(dossier) {
    const sum = dossier.trophySummary || {};
    const spinoffs = dossier.spinoffs || [];
    const cats = [
      { id: 'all', label: `全部 (${(dossier.trophies || []).length})` },
      { id: 'story', label: '主线与殿堂' },
      { id: 'coop', label: '社群与五维' },
      { id: 'battle', label: '战斗与合体' },
      { id: 'daily', label: '东京日常彩蛋' },
    ];
    return `
      <section class="dos-card">
        <div class="dos-card-head">
          <h2>全 53 枚白金 / 成就完整图鉴与防漏指南</h2>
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
            <input id="dos-trophy-search" type="search" class="lib-input" value="${esc(ui.trophySearch)}" placeholder="搜索奖杯名或条件（如：猎杀者、彩票、女仆、印章、澡堂）..." />
          </div>
          <div class="dos-filter-row">
            ${cats.map((c) => `<button type="button" class="filter-pill${ui.trophyCat === c.id ? ' active' : ''}" data-trophy-cat="${c.id}">${esc(c.label)}</button>`).join('')}
            <button type="button" class="dos-seg-btn${ui.trophyGrade === 'high' ? ' active' : ''}" data-trophy-grade="high">仅白金/金/银</button>
          </div>
        </div>
        <div id="dos-trophy-results">${renderTrophyListHtml(dossier)}</div>
      </section>

      <section class="dos-card">
        <div class="dos-card-head">
          <h2>《女神异闻录 5》全系列衍生作品编年史（2016–2023）</h2>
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
    else if (sec === 'trophies') bodyHtml = renderTrophiesSection(dossier);
    else bodyHtml = renderSystemsSection(dossier);

    container.dataset.dosActive = '1';
    container.innerHTML = `${renderHeader(game, dossier, sec)}${bodyHtml}`;
    bind(container, game, dossier, sec);
  }

  function syncProgress(container, game, dossier, sectionId) {
    if (!container || !game || !dossier || container.dataset.dosActive !== '1') return;
    const pillsEl = container.querySelector('#dos-hero-pills');
    if (pillsEl) pillsEl.innerHTML = renderHeroPillsHtml(game, dossier);
    if (normalizeSection(game, sectionId) === 'coop') {
      const resEl = container.querySelector('#dos-coop-results');
      if (resEl) resEl.innerHTML = renderCoopCardsHtml(game, dossier);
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
          if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier);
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
          if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier);
        });
      });
      container.querySelectorAll('[data-trophy-grade]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const g = btn.getAttribute('data-trophy-grade') || 'all';
          ui.trophyGrade = ui.trophyGrade === g ? 'all' : g;
          btn.classList.toggle('active', ui.trophyGrade === g);
          const resEl = container.querySelector('#dos-trophy-results');
          if (resEl) resEl.innerHTML = renderTrophyListHtml(dossier);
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
