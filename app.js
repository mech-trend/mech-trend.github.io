/* Mech Trends — daily 2-min report + live feed renderer */
(function () {
  'use strict';

  const DATA = window.ME_TRENDS_DATA || { items: [], tracks: [] };
  const TRACK_FALLBACK = [
    'Aerospace',
    'Semiconductors',
    'Robotics',
    'Thermal & Energy',
    'Materials & Mfg',
    'Simulation & CAD'
  ];
  const TRACKS = (Array.isArray(DATA.tracks) && DATA.tracks.length ? DATA.tracks : TRACK_FALLBACK).slice();
  const ITEMS = (Array.isArray(DATA.items) ? DATA.items.slice() : []).sort(function (a, b) {
    return new Date(b.published) - new Date(a.published);
  });

  const TRACK_EMOJI = {
    'Aerospace': '🚀',
    'Semiconductors': '🔬',
    'Robotics': '🤖',
    'Thermal & Energy': '⚡',
    'Materials & Mfg': '🧱',
    'Simulation & CAD': '📐'
  };
  const FALLBACK_EMOJI = '🔧';

  const DIGESTS = (Array.isArray(window.ME_DIGESTS) ? window.ME_DIGESTS.slice() : []).sort(function (a, b) {
    const byDate = String(b.date || '').localeCompare(String(a.date || ''));
    if (byDate !== 0) return byDate;
    return (Number(b.issue) || 0) - (Number(a.issue) || 0);
  });

  const STORAGE_KEY = 'me-trends-saved-v1';
  const ISSUE_STORAGE_KEY = 'me-trends-saved-issues-v1';
  const PAGE_SIZE = 24;

  const state = {
    view: 'report',
    track: 'all',
    type: 'all',
    query: '',
    visible: PAGE_SIZE
  };

  let currentIssueKey = DIGESTS.length ? issueKey(DIGESTS[0]) : null;

  const saved = loadSet(STORAGE_KEY);
  const savedIssues = loadSet(ISSUE_STORAGE_KEY);

  const $ = function (id) { return document.getElementById(id); };
  const feed = $('feed');
  const emptyState = $('emptyState');
  const emptyTitle = $('emptyTitle');
  const emptyText = $('emptyText');
  const feedStatus = $('feedStatus');
  const moreBtn = $('moreBtn');
  const searchInput = $('searchInput');
  const trackChips = $('trackChips');
  const sourceList = $('sourceList');
  const totalCount = $('totalCount');
  const updatedStamp = $('updatedStamp');
  const footUpdated = $('footUpdated');
  const reportView = $('reportView');
  const feedView = $('feedView');
  const issuePill = $('issuePill');
  const issueArchive = $('issueArchive');
  const saveIssueBtn = $('saveIssueBtn');
  const saveIssueLabel = $('saveIssueLabel');
  const reportHeadline = $('reportHeadline');
  const reportIntro = $('reportIntro');
  const trendList = $('trendList');
  const reportFootMeta = $('reportFootMeta');
  const tabButtons = document.querySelectorAll('.tab-btn');

  /* ---------- helpers ---------- */

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function safeUrl(url) {
    return /^https?:\/\//i.test(url || '') ? url : '#';
  }

  function trackEmoji(track) {
    return TRACK_EMOJI[track] || FALLBACK_EMOJI;
  }

  function pad2(value) {
    const num = Number(value);
    if (isNaN(num)) return String(value == null ? '' : value);
    return num < 10 ? '0' + num : String(num);
  }

  function issueKey(digest) {
    return String(digest.issue != null ? digest.issue : digest.date);
  }

  function formatIssueDate(iso) {
    const parts = String(iso || '').split('-');
    if (parts.length !== 3) return String(iso || '');
    const date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    if (isNaN(date.getTime())) return String(iso || '');
    return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  }

  function issueLabel(digest) {
    return 'Issue #' + pad2(digest.issue) + ' · ' + formatIssueDate(digest.date);
  }

  function loadSet(key) {
    try {
      const raw = window.localStorage.getItem(key);
      const list = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(list)) return new Set();
      return new Set(list.filter(function (id) { return typeof id === 'string'; }));
    } catch (err) {
      return new Set();
    }
  }

  function persistSet(key, set) {
    try {
      window.localStorage.setItem(key, JSON.stringify(Array.from(set)));
    } catch (err) {
      /* private mode or storage blocked — bookmarks simply stay in memory */
    }
  }

  function formatRelative(iso) {
    const date = new Date(iso);
    if (isNaN(date.getTime())) return '';
    const now = new Date();
    const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const startDate = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const days = Math.round((startToday - startDate) / 86400000);
    if (days <= 0) return 'Today';
    if (days === 1) return 'Yesterday';
    if (days < 7) return days + 'd ago';
    const opts = date.getFullYear() === now.getFullYear()
      ? { month: 'short', day: 'numeric' }
      : { month: 'short', day: 'numeric', year: 'numeric' };
    return date.toLocaleDateString('en-US', opts);
  }

  function formatAbsolute(iso) {
    const date = new Date(iso);
    if (isNaN(date.getTime())) return '';
    return date.toLocaleString('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  }

  /* ---------- report view ---------- */

  function currentDigest() {
    if (!DIGESTS.length) return null;
    for (let i = 0; i < DIGESTS.length; i += 1) {
      if (issueKey(DIGESTS[i]) === currentIssueKey) return DIGESTS[i];
    }
    currentIssueKey = issueKey(DIGESTS[0]);
    return DIGESTS[0];
  }

  function trendCardHtml(trend, index) {
    const bullets = (Array.isArray(trend.bullets) ? trend.bullets : []).map(function (line) {
      return '<li>' + esc(line) + '</li>';
    }).join('');
    const sources = (Array.isArray(trend.sources) ? trend.sources : []).map(function (src) {
      return (
        '<a class="source-link" href="' + esc(safeUrl(src.url)) + '" target="_blank" rel="noopener noreferrer">' +
          '<span class="source-pub">' + esc(src.source || 'Source') + '</span>' +
          '<span class="source-title">' + esc(src.title || src.url) + '</span>' +
        '</a>'
      );
    }).join('');
    return (
      '<article class="trend-card">' +
        '<div class="trend-top">' +
          '<span class="track-pill"><span class="track-ico" aria-hidden="true">' + trackEmoji(trend.track) + '</span>' + esc(trend.track) + '</span>' +
          '<span class="trend-num" aria-hidden="true">' + pad2(index + 1) + '</span>' +
        '</div>' +
        '<h3 class="trend-title">' + esc(trend.title) + '</h3>' +
        '<ul class="trend-bullets">' + bullets + '</ul>' +
        '<div class="why-me">' +
          '<span class="why-label">Why it matters for ME</span>' +
          '<span class="why-text">' + esc(trend.whyMe) + '</span>' +
        '</div>' +
        '<div class="trend-sources">' +
          '<span class="sources-label">Sources</span>' +
          '<div class="source-links">' + sources + '</div>' +
        '</div>' +
      '</article>'
    );
  }

  function updateSaveIssueBtn(digest) {
    if (!saveIssueBtn) return;
    const isSaved = digest ? savedIssues.has(issueKey(digest)) : false;
    saveIssueBtn.hidden = !digest;
    saveIssueBtn.classList.toggle('is-saved', isSaved);
    saveIssueBtn.setAttribute('aria-pressed', isSaved ? 'true' : 'false');
    if (saveIssueLabel) saveIssueLabel.textContent = isSaved ? 'Saved' : 'Save issue';
  }

  function renderIssueArchive() {
    if (!issueArchive) return;
    issueArchive.innerHTML = '';
    DIGESTS.forEach(function (digest) {
      const key = issueKey(digest);
      const isActive = key === currentIssueKey;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'issue-chip' + (isActive ? ' is-active' : '');
      btn.textContent = issueLabel(digest);
      btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      btn.addEventListener('click', function () {
        if (currentIssueKey === key) return;
        currentIssueKey = key;
        renderReport();
      });
      issueArchive.appendChild(btn);
    });
  }

  function renderReport() {
    const digest = currentDigest();
    if (!digest) {
      if (issuePill) issuePill.textContent = 'No issues yet';
      if (reportHeadline) reportHeadline.textContent = 'No reports yet';
      if (reportIntro) reportIntro.textContent = 'The first daily brief will appear here soon.';
      if (trendList) trendList.innerHTML = '';
      if (reportFootMeta) reportFootMeta.textContent = '';
      updateSaveIssueBtn(null);
      renderIssueArchive();
      return;
    }
    const trends = Array.isArray(digest.trends) ? digest.trends : [];
    if (issuePill) issuePill.textContent = issueLabel(digest);
    if (reportHeadline) reportHeadline.textContent = digest.headline || issueLabel(digest);
    if (reportIntro) reportIntro.textContent = digest.intro || '';
    if (trendList) trendList.innerHTML = trends.map(trendCardHtml).join('');
    if (reportFootMeta) {
      reportFootMeta.textContent = issueLabel(digest) +
        (digest.readTime ? ' · ' + digest.readTime : '') +
        ' · ' + trends.length + (trends.length === 1 ? ' trend' : ' trends');
    }
    updateSaveIssueBtn(digest);
    renderIssueArchive();
  }

  /* ---------- feed view ---------- */

  function cardHtml(item) {
    const isSaved = saved.has(item.id);
    const excerpt = item.summary
      ? '<p class="card-excerpt">' + esc(item.summary) + '</p>'
      : '';
    const savedLabel = isSaved ? 'Remove from saved' : 'Save for later';
    return (
      '<article class="card" data-id="' + esc(item.id) + '">' +
        '<div class="card-meta">' +
          '<span class="pill"><span class="pill-ico" aria-hidden="true">' + trackEmoji(item.track) + '</span>' + esc(item.track) + '</span>' +
          '<span class="card-source">' + esc(item.source) + '</span>' +
          '<span class="meta-dot" aria-hidden="true">·</span>' +
          '<time class="card-date" datetime="' + esc(item.published) + '" title="' + esc(formatAbsolute(item.published)) + '">' + esc(formatRelative(item.published)) + '</time>' +
          '<button type="button" class="save-btn' + (isSaved ? ' is-saved' : '') + '" data-save="' + esc(item.id) + '" aria-label="' + savedLabel + '" aria-pressed="' + (isSaved ? 'true' : 'false') + '" title="' + savedLabel + '">' +
            '<span class="save-ico" aria-hidden="true">🔖</span>' +
          '</button>' +
        '</div>' +
        '<a class="card-link" href="' + esc(safeUrl(item.url)) + '" target="_blank" rel="noopener noreferrer">' +
          '<h2 class="card-title">' + esc(item.title) + '</h2>' +
          excerpt +
        '</a>' +
      '</article>'
    );
  }

  function buildChips() {
    if (!trackChips) return;
    trackChips.innerHTML = '';
    const defs = [{ key: 'all', label: 'All' }];
    TRACKS.forEach(function (track) { defs.push({ key: track, label: track }); });
    defs.push({ key: 'saved', label: 'Saved', saved: true });

    defs.forEach(function (def) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chip';
      btn.dataset.track = def.key;
      btn.setAttribute('aria-pressed', 'false');
      let icon = '';
      if (def.saved) {
        icon = '<span class="chip-ico" aria-hidden="true">🔖</span>';
      } else if (def.key !== 'all' && TRACK_EMOJI[def.key]) {
        icon = '<span class="chip-ico" aria-hidden="true">' + TRACK_EMOJI[def.key] + '</span>';
      }
      btn.innerHTML =
        icon +
        '<span>' + esc(def.label) + '</span>' +
        '<span class="chip-cnt" data-count="' + esc(def.key) + '">0</span>';
      btn.addEventListener('click', function () {
        state.track = def.key;
        state.visible = PAGE_SIZE;
        render();
      });
      trackChips.appendChild(btn);
    });
  }

  function updateChips(counts) {
    const buttons = trackChips.querySelectorAll('.chip');
    Array.prototype.forEach.call(buttons, function (btn) {
      const active = btn.dataset.track === state.track;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    const counters = trackChips.querySelectorAll('.chip-cnt');
    Array.prototype.forEach.call(counters, function (el) {
      const key = el.dataset.count;
      el.textContent = counts[key] != null ? counts[key] : 0;
    });
  }

  function render() {
    const query = state.query.trim().toLowerCase();
    const base = ITEMS.filter(function (item) {
      if (state.type !== 'all' && item.type !== state.type) return false;
      if (query) {
        const hay = ((item.title || '') + ' ' + (item.summary || '') + ' ' + (item.source || '') + ' ' + (item.track || '')).toLowerCase();
        if (hay.indexOf(query) === -1) return false;
      }
      return true;
    });

    const counts = { all: base.length, saved: 0 };
    TRACKS.forEach(function (track) { counts[track] = 0; });
    base.forEach(function (item) {
      if (counts[item.track] !== undefined) counts[item.track] += 1;
      if (saved.has(item.id)) counts.saved += 1;
    });
    updateChips(counts);

    let list;
    if (state.track === 'saved') {
      list = base.filter(function (item) { return saved.has(item.id); });
    } else if (state.track === 'all') {
      list = base;
    } else {
      list = base.filter(function (item) { return item.track === state.track; });
    }

    const shown = list.slice(0, state.visible);
    feed.innerHTML = shown.map(cardHtml).join('');

    if (list.length === 0) {
      emptyState.hidden = false;
      if (state.track === 'saved' && saved.size === 0) {
        emptyTitle.textContent = 'Nothing saved yet';
        emptyText.textContent = 'Tap the bookmark icon on any story to keep it here for later.';
      } else if (query) {
        emptyTitle.textContent = 'No matches';
        emptyText.textContent = 'No stories match “' + state.query.trim() + '” with these filters.';
      } else if (state.track === 'saved') {
        emptyTitle.textContent = 'No saved stories here';
        emptyText.textContent = 'Switch to All or clear the search to see the stories you saved.';
      } else {
        emptyTitle.textContent = 'No stories yet';
        emptyText.textContent = 'Check back after the next daily refresh at 08:00 KST.';
      }
    } else {
      emptyState.hidden = true;
    }

    let status = list.length + (list.length === 1 ? ' story' : ' stories');
    if (state.track === 'saved') {
      status = list.length + (list.length === 1 ? ' saved story' : ' saved stories');
    } else if (state.track !== 'all') {
      status += ' in ' + state.track;
    }
    if (query) status += ' for “' + state.query.trim() + '”';
    if (state.type === 'paper') status += ' · papers only';
    if (state.type === 'news') status += ' · news only';
    if (list.length > 0) status += ' · newest first';
    feedStatus.textContent = status;

    const remaining = list.length - shown.length;
    if (remaining > 0) {
      moreBtn.hidden = false;
      moreBtn.textContent = 'Show more (' + remaining + ' more)';
    } else {
      moreBtn.hidden = true;
    }
  }

  function initMeta() {
    totalCount.textContent = ITEMS.length + ' items';
    updatedStamp.textContent = DATA.updated_kst ? 'Updated ' + DATA.updated_kst : 'Updated –';
    footUpdated.textContent = DATA.updated_kst
      ? 'Last updated ' + DATA.updated_kst + ' · auto-refresh daily at 08:00 KST'
      : 'Auto-refresh daily at 08:00 KST';

    let sources = Array.isArray(DATA.sources) && DATA.sources.length ? DATA.sources : [];
    if (!sources.length) {
      const seen = {};
      ITEMS.forEach(function (item) {
        if (!seen[item.source]) {
          seen[item.source] = true;
          sources.push({ name: item.source, url: '#' });
        }
      });
    }
    sourceList.innerHTML = '<span class="foot-label">Sources.</span> ' + sources.map(function (src) {
      return '<a href="' + esc(safeUrl(src.url)) + '" target="_blank" rel="noopener noreferrer">' + esc(src.name) + '</a>';
    }).join(' · ');
  }

  /* ---------- view switching ---------- */

  function setView(view) {
    state.view = view === 'feed' ? 'feed' : 'report';
    Array.prototype.forEach.call(tabButtons, function (btn) {
      const active = btn.dataset.view === state.view;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    if (reportView) reportView.hidden = state.view !== 'report';
    if (feedView) feedView.hidden = state.view !== 'feed';
  }

  Array.prototype.forEach.call(tabButtons, function (btn) {
    btn.addEventListener('click', function () {
      setView(btn.dataset.view);
    });
  });

  /* ---------- events ---------- */

  if (saveIssueBtn) {
    saveIssueBtn.addEventListener('click', function () {
      const digest = currentDigest();
      if (!digest) return;
      const key = issueKey(digest);
      if (savedIssues.has(key)) savedIssues.delete(key);
      else savedIssues.add(key);
      persistSet(ISSUE_STORAGE_KEY, savedIssues);
      updateSaveIssueBtn(digest);
    });
  }

  feed.addEventListener('click', function (event) {
    const btn = event.target.closest ? event.target.closest('[data-save]') : null;
    if (!btn) return;
    event.preventDefault();
    const id = btn.getAttribute('data-save');
    if (saved.has(id)) saved.delete(id);
    else saved.add(id);
    persistSet(STORAGE_KEY, saved);
    render();
    if (state.track !== 'saved') {
      const again = feed.querySelector('[data-save="' + id + '"]');
      if (again) again.focus();
    }
  });

  if (searchInput) {
    searchInput.addEventListener('input', function () {
      state.query = searchInput.value || '';
      state.visible = PAGE_SIZE;
      render();
    });
  }

  const segButtons = document.querySelectorAll('.seg-btn');
  Array.prototype.forEach.call(segButtons, function (btn) {
    btn.addEventListener('click', function () {
      state.type = btn.dataset.type || 'all';
      Array.prototype.forEach.call(segButtons, function (other) {
        const active = other === btn;
        other.classList.toggle('active', active);
        other.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      state.visible = PAGE_SIZE;
      render();
    });
  });

  if (moreBtn) {
    moreBtn.addEventListener('click', function () {
      state.visible += PAGE_SIZE;
      render();
    });
  }

  /* ---------- boot ---------- */

  buildChips();
  initMeta();
  renderReport();
  setView('report');
  render();
})();
