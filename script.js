/* ============================================================
   EXECUTIVE BRIEFING SUMMARIZER — CLIENT LOGIC
   Industrial Edition v2.0
   ============================================================ */

// ─── DOM ELEMENTS ────────────────────────────────────────────
const apiKeyInput         = document.getElementById('apiKeyInput');
const toggleKeyVisibility = document.getElementById('toggleKeyVisibility');
const generateBtn         = document.getElementById('generateBtn');
const tabLatestBtn        = document.getElementById('tabLatestBtn');
const tabHomepageBtn      = document.getElementById('tabHomepageBtn');
const tabReaderBtn        = document.getElementById('tabReaderBtn');
const tabMarkdownBtn      = document.getElementById('tabMarkdownBtn');
const tabArticlesBtn      = document.getElementById('tabArticlesBtn');
const tabWorldCupBtn      = document.getElementById('tabWorldCupBtn');
const stateEmpty          = document.getElementById('stateEmpty');
const stateLoading        = document.getElementById('stateLoading');
const loadingStatusText   = document.getElementById('loadingStatusText');
const viewLatest          = document.getElementById('viewLatest');
const latestContent       = document.getElementById('latestContent');
const viewHomepage        = document.getElementById('viewHomepage');
const homepageContent     = document.getElementById('homepageContent');
const viewReader          = document.getElementById('viewReader');
const viewMarkdown        = document.getElementById('viewMarkdown');
const viewArticles        = document.getElementById('viewArticles');
const viewWorldCup        = document.getElementById('viewWorldCup');
const markdownTextarea    = document.getElementById('markdownTextarea');
const articlesCountVal    = document.getElementById('articlesCountVal');
const articlesList        = document.getElementById('articlesList');
const worldCupSchedule    = document.getElementById('worldCupSchedule');
const worldCupLoader      = document.getElementById('worldCupLoader');
const copyMarkdownBtn     = document.getElementById('copyMarkdownBtn');
const feedSourcesList     = document.getElementById('feedSourcesList');
const sidebarAdditional   = document.getElementById('sidebarAdditional');
const readerContent       = document.getElementById('readerContent');
const readerSubtabs       = document.getElementById('readerSubtabs');
const imageModal          = document.getElementById('imageModal');
const modalCloseBtn       = document.getElementById('modalCloseBtn');
const modalImage          = document.getElementById('modalImage');
const wikiDykCard         = document.getElementById('wikiDykCard');
const wikiDykText         = document.getElementById('wikiDykText');
const wikiDykLink         = document.getElementById('wikiDykLink');
const wikiOtdCard         = document.getElementById('wikiOtdCard');
const wikiOtdText         = document.getElementById('wikiOtdText');
const wikiOtdLink         = document.getElementById('wikiOtdLink');

// ─── APP STATE ────────────────────────────────────────────────
let apiKey          = '';
let showApiKey      = false;
let activeTab       = 'latest';
let currentBriefing = null;
let activeCategory  = localStorage.getItem('readerCategory') || 'global';

function scrollToTop() {
  const main = document.getElementById('mainContent');
  if (main) {
    main.scrollTop = 0;
  }
  window.scrollTo(0, 0);
  document.documentElement.scrollTop = 0;
  document.body.scrollTop = 0;
}


// ─── INITIALIZATION ───────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  // Load saved API key from localStorage
  const savedKey = localStorage.getItem('GEMINI_API_KEY');
  if (savedKey) {
    const isInvalid = savedKey.includes(' ') || savedKey.includes('\u2022') || savedKey.startsWith('Live Briefing');
    if (isInvalid) {
      localStorage.removeItem('GEMINI_API_KEY');
    } else {
      apiKey = savedKey;
      if (apiKeyInput) apiKeyInput.value = savedKey;
    }
  }

  checkServerConfig();
  fetchSources();

  const urlParams = new URLSearchParams(window.location.search);
  const paramTab = urlParams.get('tab');
  if (paramTab) {
    activeTab = paramTab;
  } else {
    activeTab = 'latest';
  }

  switchTab(activeTab);
  scrollToTop();

  if (activeTab === 'latest') {
    loadLatest1Hour();
    // Also warm global in background
    fetch(`/api/latest-brief?category=global`)
      .then(r => r.ok ? r.json() : null)
      .then(gBrief => {
        if (gBrief && Array.isArray(gBrief.stories) && gBrief.stories.length > 0) {
          window._globalStories = gBrief.stories;
          window._allStories = gBrief.stories;
          if (articlesCountVal) articlesCountVal.textContent = gBrief.articlesCount || gBrief.stories.length;
          renderArticlesList();
          renderRightSidebarArticles(gBrief.stories);
        }
      }).catch(() => {});
  } else {
    loadLatestBrief(activeTab === 'homepage' ? 'homepage' : 'global').then((hasData) => {
      if (!hasData) {
        switchTab('latest');
        loadLatest1Hour();
      } else {
        // Pre-warm full 24h global stories in background for instant category browsing and complete feed
        fetch(`/api/latest-brief?category=global`)
          .then(r => r.ok ? r.json() : null)
          .then(gBrief => {
            if (gBrief && Array.isArray(gBrief.stories) && gBrief.stories.length > 0) {
              window._globalStories = gBrief.stories;
              window._allStories = gBrief.stories;
              if (articlesCountVal) articlesCountVal.textContent = gBrief.articlesCount || gBrief.stories.length;
              renderArticlesList();
              renderRightSidebarArticles(gBrief.stories);
              if (activeTab === 'reader' && readerContent) {
                switchReaderCategory(activeCategory);
              }
            }
          })
          .catch(() => {});
      }
    });
  }

  fetchWikiIntel();
  initPushNotifications();

  // ─── GENERATE / REFRESH BUTTON ──────────────────────────────
  generateBtn.addEventListener('click', async () => {
    scrollToTop();
    setLoadingState(true, 'Refreshing live feeds...');
    try {
      // Trigger live refresh on the backend across all feeds
      try {
        const refreshController = new AbortController();
        const refreshTimeout = setTimeout(() => refreshController.abort(), 60000);
        await fetch('/api/refresh-latest', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: refreshController.signal
        });
        clearTimeout(refreshTimeout);
      } catch (e) {
        console.warn('Background refresh request completed or timed out:', e);
      }

      // Invalidate category cache
      categoryBriefCache = {};

      if (activeTab === 'latest') {
        await loadLatest1Hour(false);
        showToast('Latest feed refreshed.', 'success');
      } else if (activeTab === 'homepage') {
        const ok = await loadLatestBrief('homepage');
        if (ok) showToast('Home feed refreshed with latest news.', 'success');
      } else if (activeTab === 'reader') {
        await switchReaderCategory(activeCategory);
        showToast(`${activeCategory.toUpperCase()} feed refreshed.`, 'success');
      } else {
        window.location.reload();
      }

      // Also refresh global stories so Filtered Feed and View All counts update
      fetch(`/api/latest-brief?category=global`)
        .then(r => r.ok ? r.json() : null)
        .then(gBrief => {
          if (gBrief && Array.isArray(gBrief.stories) && gBrief.stories.length > 0) {
            window._globalStories = gBrief.stories;
            window._allStories = gBrief.stories;
            if (articlesCountVal) articlesCountVal.textContent = gBrief.articlesCount || gBrief.stories.length;
            renderArticlesList();
            renderRightSidebarArticles(gBrief.stories);
          }
        }).catch(() => {});
    } catch (err) {
      console.error('Refresh failed:', err);
      showToast('Refresh encountered an issue. Loaded cached feed.', 'info');
    } finally {
      setLoadingState(false);
      scrollToTop();
    }
  });


  // ─── THEME TOGGLE ───────────────────────────────────────────
  const themeToggleBtn = document.getElementById('themeToggleBtn');
  const themeIcon = document.getElementById('themeIcon');
  if (themeToggleBtn) {
    themeToggleBtn.addEventListener('click', () => {
      const isDark = document.documentElement.classList.contains('dark');
      if (isDark) {
        document.documentElement.classList.remove('dark');
        localStorage.setItem('theme', 'light');
        if (themeIcon) themeIcon.textContent = 'dark_mode';
        document.body.style.backgroundColor = '#f7f3ee';
        document.body.style.color = '#2d2a26';
        const metaTheme = document.getElementById('themeColorMeta');
        if (metaTheme) metaTheme.setAttribute('content', '#f7f3ee');
      } else {
        document.documentElement.classList.add('dark');
        localStorage.setItem('theme', 'dark');
        if (themeIcon) themeIcon.textContent = 'light_mode';
        document.body.style.backgroundColor = '#1e1e1e';
        document.body.style.color = '#f4f4f5';
        const metaTheme = document.getElementById('themeColorMeta');
        if (metaTheme) metaTheme.setAttribute('content', '#1e1e1e');
      }
    });
  }
  const currentTheme = localStorage.getItem('theme') || 'dark';
  if (themeIcon) themeIcon.textContent = currentTheme === 'dark' ? 'light_mode' : 'dark_mode';

  // ─── MOBILE SIDEBAR TOGGLE ──────────────────────────────────
  const mobileSidebarToggle = document.getElementById('mobileSidebarToggle');
  if (mobileSidebarToggle) {
    mobileSidebarToggle.addEventListener('click', () => {
      const sidebar = document.getElementById('leftSidebar');
      const overlay = document.getElementById('mobileSidebarOverlay');
      if (sidebar) sidebar.classList.toggle('mobile-open');
      if (overlay) overlay.classList.toggle('hidden');
      // Close right sidebar if open
      const rightSidebar = document.getElementById('rightSidebar');
      const rightOverlay = document.getElementById('mobileRightSidebarOverlay');
      if (rightSidebar) rightSidebar.classList.remove('mobile-open');
      if (rightOverlay) rightOverlay.classList.add('hidden');
    });
  }

  // ─── MOBILE RIGHT SIDEBAR TOGGLE ────────────────────────────
  const mobileRightSidebarToggle = document.getElementById('mobileRightSidebarToggle');
  if (mobileRightSidebarToggle) {
    mobileRightSidebarToggle.addEventListener('click', () => {
      const sidebar = document.getElementById('rightSidebar');
      const overlay = document.getElementById('mobileRightSidebarOverlay');
      if (sidebar) sidebar.classList.toggle('mobile-open');
      if (overlay) overlay.classList.toggle('hidden');
      // Close left sidebar if open
      const leftSidebar = document.getElementById('leftSidebar');
      const leftOverlay = document.getElementById('mobileSidebarOverlay');
      if (leftSidebar) leftSidebar.classList.remove('mobile-open');
      if (leftOverlay) leftOverlay.classList.add('hidden');
    });
  }

  // ─── LEFT SIDEBAR MAIN NAV BUTTONS ──────────────────────────
  document.querySelectorAll('.sidebar-nav-btn').forEach(btn => {
    const tab = btn.getAttribute('data-tab');
    if (tab) {
      btn.classList.toggle('active', tab === activeTab);
      btn.addEventListener('click', () => {
        // If clicking Home or Latest, clear category active highlights
        if (tab === 'homepage' || tab === 'latest') {
          const readerSubtabs = document.getElementById('readerSubtabs');
          if (readerSubtabs) {
            readerSubtabs.querySelectorAll('.sidebar-cat-btn').forEach(b => b.classList.remove('active'));
          }
        }
        if (tab === 'latest') {
          loadLatest1Hour();
        } else if (tab === 'homepage') {
          if (!currentBriefing || currentBriefing.category !== 'homepage') {
            loadLatestBrief('homepage');
          }
        }
        switchTab(tab);
        closeMobileSidebar();
      });
    }
  });

  // ─── LEFT SIDEBAR CATEGORY SUB-BUTTONS ──────────────────────
  const readerSubtabs = document.getElementById('readerSubtabs');
  if (readerSubtabs) {
    readerSubtabs.querySelectorAll('.sidebar-cat-btn').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.category === activeCategory && activeTab === 'reader');
    });

    readerSubtabs.addEventListener('click', (e) => {
      const btn = e.target.closest('.sidebar-cat-btn');
      if (!btn) return;
      const cat = btn.dataset.category;
      
      // Highlight category, un-highlight Home
      readerSubtabs.querySelectorAll('.sidebar-cat-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.querySelectorAll('.sidebar-nav-btn').forEach(b => b.classList.remove('active'));

      activeCategory = cat;
      localStorage.setItem('readerCategory', cat);
      
      // Force panel to show Reader View
      switchTab('reader');
      switchReaderCategory(cat);
      closeMobileSidebar();
    });
  }

  // Right sidebar: "View All" filtered feed button
  const tabArticlesBtn2 = document.getElementById('tabArticlesBtn');
  if (tabArticlesBtn2) {
    tabArticlesBtn2.addEventListener('click', () => {
      switchTab('articles');
      renderArticlesList();
      closeMobileRightSidebar();
    });
  }

  // Articles View category filter sub-nav click handler
  const articlesFilterNav = document.getElementById('articlesFilterNav');
  if (articlesFilterNav) {
    articlesFilterNav.addEventListener('click', (e) => {
      const btn = e.target.closest('.art-filter-tab-btn');
      if (!btn) return;
      const cat = btn.dataset.category;
      
      // Update local storage and global state
      activeCategory = cat;
      localStorage.setItem('readerCategory', cat);
      
      // Highlight correct sub-nav button
      articlesFilterNav.querySelectorAll('.art-filter-tab-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.category === cat);
        b.classList.toggle('font-semibold', b.dataset.category === cat);
      });
      
      // Sync left sidebar highlights
      const readerSubtabs = document.getElementById('readerSubtabs');
      if (readerSubtabs) {
        readerSubtabs.querySelectorAll('.sidebar-cat-btn').forEach(b => {
          b.classList.toggle('active', b.dataset.category === cat);
        });
        document.querySelectorAll('.sidebar-nav-btn').forEach(b => b.classList.remove('active'));
      }
      
      // Switch and fetch full category stories
      switchReaderCategory(cat);
    });
  }

  // Right sidebar: "Full View" world cup button
  document.querySelectorAll('.sidebar-wc-expand-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      switchTab('worldcup');
      closeMobileRightSidebar();
    });
  });

  // World Cup tab filter buttons
  document.querySelectorAll('.wc-filter-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      setWorldCupFilter(btn.dataset.filter);
    });
  });

  // ─── IMAGE MODAL ────────────────────────────────────────────
  if (modalCloseBtn) modalCloseBtn.addEventListener('click', closeImageModal);
  if (imageModal) imageModal.addEventListener('click', (e) => {
    if (e.target === imageModal) closeImageModal();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && imageModal && imageModal.classList.contains('open')) closeImageModal();
  });
  if (viewReader) viewReader.addEventListener('click', (e) => {
    const img = e.target.closest('.briefing-image');
    if (img) openImageModal(img.src, img.alt);
  });

});


// Check if server already has the Gemini API Key in its environment
async function checkServerConfig() {
  if (!apiKeyInput) return;
  try {
    const res = await fetch('/api/config');
    if (res.ok) {
      const data = await res.json();
      if (data.apiKeyConfigured) {
        apiKeyInput.disabled = true;
        apiKeyInput.placeholder = "Configured on Server";
        apiKeyInput.value = "••••••••••••••••";
        apiKeyInput.style.opacity = "0.7";
        toggleKeyVisibility.style.display = "none";
      }
    }
  } catch (err) {
    console.error('Failed to check server config:', err);
  }
}


// ─── GROUNDED CLOCK ───────────────────────────────────────────
// ─── FETCH SOURCES ───────────────────────────────────────────
async function fetchSources() {
  if (!feedSourcesList) return;
  try {
    const res = await fetch('/api/sources');
    if (!res.ok) return;
    const sources = await res.json();
    feedSourcesList.innerHTML = sources.map(src => `
      <div class="sources-sidebar-item">
        <span class="sources-sidebar-dot">●</span>
        <a href="${src.siteUrl}" target="_blank" rel="noopener noreferrer">${src.name}</a>
      </div>
    `).join('');
  } catch (err) {
    console.error('Failed to load sources:', err);
  }
}



// ─── FETCH WIKIPEDIA FACTS ──────────────────────────────────
async function fetchWikiIntel() {
  if (!wikiDykText || !wikiOtdText) return;
  const fallbackDyk = 'Wikipedia is a free, collaborative encyclopedia written by volunteers worldwide.';
  const fallbackOtd = 'On this day in history — explore Wikipedia to discover what happened today.';
  const wikiUrl = 'https://en.wikipedia.org/wiki/Main_Page';

  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const res = await fetch(
        'https://en.wikipedia.org/w/api.php?action=parse&page=Main_Page&prop=text&format=json&origin=*'
      );
      if (!res.ok) throw new Error('Wiki fetch failed');
      const data = await res.json();
      const html = data.parse.text['*'];

      const parser = new DOMParser();
      const doc = parser.parseFromString(html, 'text/html');

      const dykList = doc.querySelector('#mp-dyk ul');
      const dykItems = dykList ? [...dykList.querySelectorAll('li')].filter(li => li.querySelector('a')) : [];
      if (dykItems.length > 0) {
        const pick = dykItems[Math.floor(Math.random() * dykItems.length)];
        wikiDykText.textContent = pick.textContent.trim();
        const link = pick.querySelector('a');
        wikiDykLink.href = 'https://en.wikipedia.org' + link.getAttribute('href');
      } else {
        wikiDykText.textContent = fallbackDyk;
        wikiDykLink.href = wikiUrl;
      }
      wikiDykCard.style.display = 'flex';

      const otdList = doc.querySelector('#mp-otd ul');
      const otdItems = otdList ? [...otdList.querySelectorAll('li')].filter(li => li.querySelector('a')) : [];
      if (otdItems.length > 0) {
        const pick = otdItems[Math.floor(Math.random() * otdItems.length)];
        wikiOtdText.textContent = pick.textContent.trim();
        const link = pick.querySelector('a');
        wikiOtdLink.href = 'https://en.wikipedia.org' + link.getAttribute('href');
      } else {
        wikiOtdText.textContent = fallbackOtd;
        wikiOtdLink.href = wikiUrl;
      }
      wikiOtdCard.style.display = 'flex';
      return;
    } catch (err) {
      console.error('Wiki sidebar facts attempt ' + (attempt + 1) + ' failed:', err);
    }
  }

  // Fallback: show cards with generic content
  wikiDykText.textContent = fallbackDyk;
  wikiDykLink.href = wikiUrl;
  wikiDykCard.style.display = 'flex';
  wikiOtdText.textContent = fallbackOtd;
  wikiOtdLink.href = wikiUrl;
  wikiOtdCard.style.display = 'flex';
}

function isBriefStale(brief) {
  if (!brief || !brief.timestamp) return true;
  const ts = Date.parse(brief.timestamp);
  if (Number.isNaN(ts)) return true;
  return (Date.now() - ts) > 2 * 60 * 60 * 1000;
}

async function refreshIfStaleInBackground(brief) {
  if (!isBriefStale(brief) || window._bgRefreshInFlight) return;
  window._bgRefreshInFlight = true;
  try {
    const res = await fetch('/api/refresh-latest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });
    if (res.ok) {
      const payload = await res.json();
      if (payload && payload.success) {
        categoryBriefCache = {};
        if (activeTab === 'latest') await loadLatest1Hour(false);
        else if (activeTab === 'homepage') await loadLatestBrief('homepage');
        else if (activeTab === 'reader') await switchReaderCategory(activeCategory);
      }
    }
  } catch (err) {
    console.warn('Background staleness refresh skipped:', err);
  } finally {
    window._bgRefreshInFlight = false;
  }
}
// ─── LOAD LATEST BRIEF ────────────────────────────────────────
async function loadLatestBrief(category) {
  setLoadingState(true, 'Loading latest briefing...');
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 25000);
    const res = await fetch(`/api/latest-brief?category=${category}`, {
      signal: controller.signal
    });
    clearTimeout(timeout);
    if (!res.ok) throw new Error('Briefing not found');

    const brief = await res.json();
    if (!brief || !brief.stories || brief.stories.length === 0) {
      return false;
    }

    currentBriefing = brief;
    renderBriefing(brief);
    switchTab(activeTab);
    refreshIfStaleInBackground(brief);
    return true;
  } catch (err) {
    console.error('Error loading latest brief:', err);
    return false;
  } finally {
    setLoadingState(false);
  }
}

// ─── GENERATE NEW BRIEF ───────────────────────────────────────
async function triggerBriefingGeneration() {
  const generationTime = new Date().toISOString();

  setLoadingState(true);

  // Fetch fresh Wikipedia sidebar facts
  fetchWikiIntel();

  try {

    // Sanitize API key
    const sanitizedKey = apiKey.replace(/[^\x00-\xff]/g, '').trim();

    const fetchHeaders = { 'Content-Type': 'application/json' };
    const isValidKey = sanitizedKey && !sanitizedKey.includes(' ') && !sanitizedKey.includes('\u2022') && !sanitizedKey.startsWith('Live Briefing');
    if (isValidKey) {
      fetchHeaders['x-api-key'] = sanitizedKey;
    }

    const res = await fetch('/api/generate-brief', {
      method: 'POST',
      headers: fetchHeaders,
      body: JSON.stringify({
        groundedTime: generationTime,
        category: activeTab === 'homepage' ? 'homepage' : 'global'
      })
    });

      if (!res.ok) {
      const errData = await res.json();
      throw new Error(errData.error || 'Briefing compilation failed');
    }

    const brief = await res.json();
    currentBriefing = brief;

    renderBriefing(brief);
    switchTab(activeTab);
    showToast('Briefing generated successfully.', 'success');
  } catch (err) {
    console.error('Generation failed:', err);
    showToast('Failed to generate briefing: ' + err.message, 'error');
  } finally {
    setLoadingState(false);
  }
}

// ─── RENDER BRIEFING ─────────────────────────────────────────────
function renderBriefing(brief) {
  if (homepageContent) {
    homepageContent.innerHTML = renderHomepageView(brief);
  }
  if (readerContent) {
    readerContent.innerHTML = renderReaderView(brief);
  }
  if (!window._globalStories || window._globalStories.length === 0) {
    if (brief.category === 'global') {
      window._globalStories = brief.stories || [];
    }
  }
  const totalCount = (window._globalStories && window._globalStories.length > 0)
    ? window._globalStories.length
    : (brief.articlesCount || (brief.stories ? brief.stories.length : 0));
  if (articlesCountVal) articlesCountVal.textContent = totalCount;

  window._allStories = (window._globalStories && window._globalStories.length > 0)
    ? window._globalStories
    : (brief.stories || []);
  renderArticlesList();
  renderRightSidebarArticles(window._allStories);
}

// ─── RIGHT SIDEBAR HELPERS ────────────────────────────────────────
function renderRightSidebarArticles(stories) {
  const container = document.getElementById('rightSidebarArticles');
  if (!container) return;
  if (stories.length === 0) {
    container.innerHTML = '<div class="text-xs font-mono" style="color: var(--color-dark-gray);">No articles yet.</div>';
    return;
  }
  // Show primary source for top 15 stories to prevent DOM lag
  container.innerHTML = stories.slice(0, 15).map(story => {
    const primary = story.primary_source || {};
    return `
      <a href="${escapeHtml(primary.url)}" target="_blank" rel="noopener noreferrer" class="right-sidebar-article block">
        <div class="right-sidebar-article-title">${escapeHtml(story.primary_headline)}</div>
        <div class="right-sidebar-article-meta">${escapeHtml(primary.source_name)} ${story.source_count > 1 ? `+${story.source_count - 1} more` : ''}</div>
      </a>
    `;
  }).join('');
}

async function initWorldCupRightSidebar() {
  const container = document.getElementById('rightSidebarWC');
  if (!container) return;
  try {
    const res = await fetch('/api/world-cup');
    if (!res.ok) throw new Error('WC fetch failed');
    const data = await res.json();
    const matches = data.matches || [];
    
    if (matches.length === 0) {
      container.innerHTML = '<div class="text-xs font-mono" style="color: var(--color-dark-gray);">No matches scheduled.</div>';
      return;
    }
    
    // Find the next upcoming/scheduled match
    const now = new Date();
    let nextMatch = matches.find(m => {
      const matchDate = new Date(m.date);
      return matchDate >= now && (m.status === 'Scheduled' || m.status === 'Future');
    });
    
    // Fallback if all matches are past/finished
    if (!nextMatch) {
      nextMatch = matches[matches.length - 1];
    }
    
    const home = escapeHtml(nextMatch.team1);
    const away = escapeHtml(nextMatch.team2);
    
    const matchDateObj = new Date(nextMatch.date);
    const dateLabel = matchDateObj.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
    const timeLabel = matchDateObj.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
    
    container.innerHTML = `
      <div class="wc-mini-match">
        <div class="wc-mini-teams" style="text-align:left;">${home}</div>
        <div class="wc-mini-score">vs</div>
        <div class="wc-mini-teams" style="text-align:right;">${away}</div>
        <div class="wc-mini-status" style="grid-column: 1 / -1;">${dateLabel} \u00b7 ${timeLabel} \u00b7 ${escapeHtml(nextMatch.venue || 'FIFA WC 2026')}</div>
      </div>
    `;
  } catch (e) {
    container.innerHTML = '<div class="text-xs font-mono" style="color: var(--color-dark-gray);">Match data unavailable.</div>';
  }
}

// ─── LOADING STATE CONTROLLER ─────────────────────────────────
function setLoadingState(isLoading, statusText = '') {
  if (isLoading) {
    if (stateEmpty) stateEmpty.style.display   = 'none';
    if (viewLatest) viewLatest.style.display   = 'none';
    if (viewHomepage) viewHomepage.style.display = 'none';
    if (viewReader) viewReader.style.display   = 'none';

    if (viewArticles) viewArticles.style.display = 'none';
    if (viewWorldCup) viewWorldCup.style.display = 'none';
    if (stateLoading) stateLoading.style.display = 'flex';
    if (statusText && loadingStatusText) loadingStatusText.textContent = statusText;
    if (generateBtn) generateBtn.disabled = true;
    const refreshIcon = document.getElementById('refreshIcon');
    if (refreshIcon) refreshIcon.style.animation = 'spin 1s linear infinite';
  } else {
    if (stateLoading) stateLoading.style.display = 'none';
    if (generateBtn) generateBtn.disabled = false;
    const refreshIcon = document.getElementById('refreshIcon');
    if (refreshIcon) refreshIcon.style.animation = '';

    if (currentBriefing || activeTab === 'latest') {
      switchTab(activeTab);
    } else {
      if (stateEmpty) stateEmpty.style.display = 'flex';
    }
  }
}

// ─── LATEST 1-HOUR FEED ───────────────────────────────────────
async function loadLatest1Hour(refreshLive = false) {
  setLoadingState(true, refreshLive ? 'Fetching live breaking news...' : 'Loading last hour breaking news...');
  try {
    let data = null;
    if (refreshLive) {
      try {
        const refreshController = new AbortController();
        const refreshTimeout = setTimeout(() => refreshController.abort(), 12000);
        const refreshRes = await fetch('/api/refresh-latest', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: refreshController.signal
        });
        clearTimeout(refreshTimeout);
        if (refreshRes.ok) {
          const resJson = await refreshRes.json();
          if (resJson && Array.isArray(resJson.stories) && resJson.stories.length > 0) {
            data = resJson;
          }
        }
      } catch (err) {
        console.warn('Live refresh timed out or failed, falling back to cached brief:', err);
      }
    }

    if (!data || !data.stories) {
      const cacheController = new AbortController();
      const cacheTimeout = setTimeout(() => cacheController.abort(), 25000);
      const res = await fetch(`/api/latest-brief?category=1hour`, {
        signal: cacheController.signal
      });
      clearTimeout(cacheTimeout);
      if (!res.ok) throw new Error('Could not fetch 1-hour feed');
      data = await res.json();
    }

    if (data && data.stories) {
      window._latest1HourData = data;
      currentBriefing = data;
      renderLatestView(data);
      refreshIfStaleInBackground(data);
      // Also update right sidebar with fresh stories
      if (data.stories.length > 0) {
        renderRightSidebarArticles(data.stories);
      }
    }
  } catch (e) {
    console.error('Error fetching 1-hour feed:', e);
    if (latestContent && (!window._latest1HourData || !window._latest1HourData.stories)) {
      latestContent.innerHTML = `
        <div class="empty-state p-12 text-center space-y-3">
          <p class="font-headline-sm text-sm font-semibold">Could not load 1-hour feed.</p>
          <p class="text-xs text-[var(--color-dark-gray)]">Please try refreshing or check back in a few minutes.</p>
        </div>`;
    }
  } finally {
    setLoadingState(false);
  }
}

function renderLatestView(brief) {
  if (!latestContent) return;
  const allStories = (brief && Array.isArray(brief.stories)) ? [...brief.stories] : [];
  if (allStories.length === 0) {
    latestContent.innerHTML = `
      <div class="empty-state p-12 text-center space-y-3">
        <p class="font-headline-sm text-sm font-semibold">No breaking stories in the past 60 minutes.</p>
        <p class="text-xs text-[var(--color-dark-gray)]">Feeds are scanned continuously across all categories. Check back shortly or view the Home tab.</p>
      </div>`;
    return;
  }

  // Filter and rank based on importance, popularity (source count), and relevancy
  allStories.sort((a, b) => {
    const scA = a.source_count || (a.sources ? a.sources.length : 1);
    const scB = b.source_count || (b.sources ? b.sources.length : 1);
    if (scB !== scA) return scB - scA;
    return (b.combined_score || 0) - (a.combined_score || 0);
  });

  // Strictly display the most important 20 articles
  const top20Stories = allStories.slice(0, 20);

  let html = '<div class="space-y-0">';
  for (const story of top20Stories) {
    html += renderStoryCard(story, false);
  }
  html += '</div>';
  latestContent.innerHTML = html;
}

// ─── TAB SWITCHING ─────────────────────────────────────────────
function switchTab(tabName) {
  activeTab = tabName;
  localStorage.setItem('wcActiveTab', tabName);

  // Update sidebar-nav-btn active states
  document.querySelectorAll('.sidebar-nav-btn').forEach(btn => {
    const isActive = btn.getAttribute('data-tab') === tabName;
    btn.classList.toggle('active', isActive);
  });

  // Show/hide content panes
  if (viewLatest)   viewLatest.style.display   = (tabName === 'latest')   ? 'block' : 'none';
  if (viewHomepage) viewHomepage.style.display = (tabName === 'homepage' && currentBriefing) ? 'block' : 'none';
  if (viewReader)   viewReader.style.display   = (tabName === 'reader'   && currentBriefing) ? 'block' : 'none';

  if (viewArticles) viewArticles.style.display = (tabName === 'articles' && currentBriefing) ? 'block' : 'none';
  if (viewWorldCup) viewWorldCup.style.display = (tabName === 'worldcup') ? 'flex' : 'none';

  if (!currentBriefing && tabName !== 'latest') {
    if (stateEmpty) stateEmpty.style.display = 'flex';
  } else if (stateEmpty) {
    stateEmpty.style.display = 'none';
  }

  scrollToTop();
}


function updateLoadingStatus(text) {
  loadingStatusText.textContent = text;
}


const CATEGORY_LABELS = {
  'Finance': 'Business, Markets & Economy',
  'Technology': 'Technology & Innovation',
  'Geopolitics': 'Geopolitics & World News',
  'Science': 'Science, Health & Environment',
  'Sports': 'Sports',
  'Culture': 'Culture, Entertainment & Arts',
  'Society': 'Lifestyle & Society'
};

const CATEGORY_ORDER = ['Finance', 'Technology', 'Geopolitics', 'Science', 'Sports', 'Culture', 'Society'];


function renderStoryCard(story, numbered, num) {
  const primary = story.primary_source || {};
  const primaryUrl = primary.url || '';
  const primaryName = primary.source_name || '';
  const pubDate = parseDate(primary.published_at);
  const relTime = pubDate ? formatRelativeTime(pubDate) : '';
  const exactTime = pubDate ? pubDate.toLocaleString(undefined, {
    hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short'
  }) : '';
  const timeDisplay = relTime ? `${relTime} (${exactTime})` : exactTime;
  const extraCount = story.total_count - 1;
  const brief = story.brief || story.summary || '';

  const sourcesHtml = extraCount > 0 ? renderSourcesList(story.sources, primaryUrl) : '';

  const numberHtml = numbered
    ? `<span class="font-headline-md font-bold text-base flex-shrink-0" style="color: var(--color-orange);">${num}.</span>`
    : '';

  const containerClass = numbered ? 'flex items-start gap-3' : '';

  return `
    <article class="group space-y-2 py-3.5 border-b border-[var(--color-border-heavy)] ${containerClass}" style="border-color: var(--color-border-heavy);">
      ${numberHtml}
      <div class="space-y-1.5 flex-1">
        <h2 class="font-headline-md text-base font-semibold leading-snug text-primary-container transition-colors">
          <a href="${escapeHtml(primaryUrl)}" target="_blank" rel="noopener noreferrer" class="headline-link hover:text-[var(--color-orange)] transition-colors">${escapeHtml(story.primary_headline)}</a>
        </h2>
        <div class="flex items-center gap-2">
          <span class="source-badge">${escapeHtml(primaryName)}</span>
          ${extraCount > 0 ? `<span class="font-label-data text-[10px] text-[var(--color-dark-gray)] font-mono">+${extraCount} other source${extraCount > 1 ? 's' : ''}</span>` : ''}
          ${timeDisplay ? `<span class="font-label-data text-[10px] text-[var(--color-dark-gray)] font-mono" title="${exactTime}">${escapeHtml(timeDisplay)}</span>` : ''}
        </div>
        ${brief ? renderExcerpt(brief, 'font-body-md leading-relaxed text-xs mt-1.5 opacity-90 text-[var(--color-black)] dark:text-[#e4e4e7]') : ''}
        ${sourcesHtml}
      </div>
    </article>
  `;
}

// ─── HOMEPAGE VIEW ────────────────────────────────────────────
function renderHomepageView(brief) {
  const allStories = brief.stories || [];

  if (!allStories || allStories.length === 0) {
    return '<div class="empty-state" style="min-height: 120px; padding: 2rem 0;"><div class="empty-state-text">No articles available. Click Refresh Feed.</div></div>';
  }

  // Ensure homepage only showcases the top 20 most popular stories
  const top20Stories = allStories.slice(0, 20);

  let html = '<div class="space-y-0">';
  for (const story of top20Stories) {
    html += renderStoryCard(story, false);
  }
  html += '</div>';
  return html;
}

function renderHomepageStory(story, numbered, num) {
  return renderStoryCard(story, numbered, num);
}

function renderSourcesList(sources, excludeUrl) {
  const others = sources.filter(s => s.url !== excludeUrl);
  if (others.length === 0) return '';

  return `
    <button class="reader-cluster-toggle mt-2 border-none pt-0" style="border:none !important; padding-top:0 !important;" onclick="toggleSublist(this)">Also reported by ▶</button>
    <div class="reader-cluster-sublist">` +
    others.map(s => {
      const pubDate = parseDate(s.published_at);
      const timeStr = pubDate ? pubDate.toLocaleString('en-IN', { hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short' }) : '';
      return `
        <div class="reader-cluster-subitem">
          <a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer" class="reader-cluster-sublink">${escapeHtml(s.headline)}</a>
          <span class="badge badge-source">${escapeHtml(s.source_name)}</span>
          <span class="reader-cluster-subtime">${timeStr}</span>
        </div>
      `;
    }).join('') + `</div>`;
}

// ─── RENDER EXCERPT (executive paragraph summary) ────────────
function renderExcerpt(text, cssClass, cssStyle) {
  if (!text) return '';
  const cleanText = text.replace(/^•\s*/gm, '').trim();
  const paras = cleanText.split(/\n\n+/).map(p => p.trim()).filter(Boolean);
  if (paras.length === 0) return '';
  return paras.map(p =>
    `<p class="${cssClass}" style="${cssStyle}">${escapeHtml(p)}</p>`
  ).join('\n');
}

function storyMatchesCategory(story, category) {
  if (category === 'global') return true;
  return (story.category || '').toLowerCase() === category.toLowerCase();
}

// ─── READER VIEW ─────────────────────────────────────────────
function renderReaderView(brief) {
  const stories = brief.stories || [];

  if (!stories || stories.length === 0) {
    return '<div class="empty-state" style="min-height: 120px; padding: 2rem 0;"><div class="empty-state-text">No articles available for this category.</div></div>';
  }

  const filtered = stories.filter(s => storyMatchesCategory(s, activeCategory));

  if (filtered.length === 0) {
    return '<div class="empty-state" style="min-height: 120px; padding: 2rem 0;"><div class="empty-state-text">No articles available for this category.</div></div>';
  }

  // Sort by importance
  filtered.sort((a, b) => {
    const scA = a.source_count || (a.sources ? a.sources.length : 1);
    const scB = b.source_count || (b.sources ? b.sources.length : 1);
    if (scB !== scA) return scB - scA;
    return (b.combined_score || 0) - (a.combined_score || 0);
  });

  // Top 20 for category views; all for global/all section
  const displayStories = (activeCategory === 'global') ? filtered : filtered.slice(0, 20);

  let html = '<div class="space-y-0">';
  for (const story of displayStories) {
    html += renderStoryCard(story, false);
  }
  html += '</div>';
  return html;
}

let categoryBriefCache = {};

async function switchReaderCategory(category) {
  scrollToTop();
  activeCategory = category;
  localStorage.setItem('readerCategory', category);
  // Sync mobile subtab if it exists
  const syncMobileSubtab = (cat) => {
    const subNav = document.getElementById('articlesFilterNav');
    if (subNav) {
      subNav.querySelectorAll('.art-filter-tab-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.category === cat);
        b.classList.toggle('font-semibold', b.dataset.category === cat);
      });
    }
  };
  syncMobileSubtab(category);

  const catKey = category.toLowerCase();

  // 1. If already cached in categoryBriefCache with sufficient stories, display immediately
  if (categoryBriefCache[catKey] && categoryBriefCache[catKey].stories && (categoryBriefCache[catKey].stories.length >= 15 || catKey === 'culture')) {
    const cached = categoryBriefCache[catKey];
    if (readerContent) readerContent.innerHTML = renderReaderView(cached);
    renderArticlesList();
    scrollToTop();
    return;
  }

  // 2. If 24h global stories exist in memory and is full dataset (> 50 stories), filter and display immediately
  if (window._globalStories && window._globalStories.length > 50) {
    const isGlobal = (catKey === 'global');
    let catStories = isGlobal ? [...window._globalStories] : window._globalStories.filter(s => storyMatchesCategory(s, category));
    
    // Sort by importance
    catStories.sort((a, b) => {
      const scA = a.source_count || (a.sources ? a.sources.length : 1);
      const scB = b.source_count || (b.sources ? b.sources.length : 1);
      if (scB !== scA) return scB - scA;
      return (b.combined_score || 0) - (a.combined_score || 0);
    });

    const displayStories = isGlobal ? catStories : catStories.slice(0, 20);

    const catBrief = {
      id: 'latest',
      articlesCount: displayStories.length,
      stories: displayStories
    };
    categoryBriefCache[catKey] = catBrief;
    if (readerContent) readerContent.innerHTML = renderReaderView(catBrief);
    renderArticlesList();
    scrollToTop();
    return;
  }

  // Show clean loading state while fetching full category feed from server
  if (readerContent) {
    readerContent.innerHTML = `
      <div class="p-8 text-center space-y-3">
        <div class="font-mono text-xs uppercase tracking-widest text-[var(--color-orange)] animate-pulse">Loading ${escapeHtml(category)} Intelligence...</div>
      </div>
    `;
    scrollToTop();
  }

  // 3. Asynchronously fetch category feed from server
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 25000);
    const res = await fetch(`/api/latest-brief?category=${catKey}`, {
      signal: controller.signal
    });
    clearTimeout(timeout);
    if (res.ok) {
      const catBrief = await res.json();
      if (catBrief && Array.isArray(catBrief.stories) && catBrief.stories.length > 0) {
        if (catKey !== 'global' && catBrief.stories.length > 20) {
          catBrief.stories.sort((a, b) => {
            const scA = a.source_count || (a.sources ? a.sources.length : 1);
            const scB = b.source_count || (b.sources ? b.sources.length : 1);
            if (scB !== scA) return scB - scA;
            return (b.combined_score || 0) - (a.combined_score || 0);
          });
          catBrief.stories = catBrief.stories.slice(0, 20);
          catBrief.articlesCount = catBrief.stories.length;
        }
        categoryBriefCache[catKey] = catBrief;
        if (activeCategory === category) {
          if (readerContent) readerContent.innerHTML = renderReaderView(catBrief);
          renderArticlesList();
          scrollToTop();
        }
        return;
      }
    }
  } catch (e) {
    console.error('Error fetching category brief:', e);
    if (readerContent && activeCategory === category) {
      readerContent.innerHTML = `
        <div class="empty-state p-12 text-center space-y-3">
          <p class="font-headline-sm text-sm font-semibold">Feed temporarily unavailable.</p>
          <p class="text-xs text-[var(--color-dark-gray)]">Please tap refresh in a moment to reload.</p>
        </div>`;
    }
  }
}

function renderArticlesList() {
  const stories = (window._globalStories && window._globalStories.length > 0)
    ? window._globalStories
    : (window._allStories || []);
  if (stories.length === 0) {
    articlesList.innerHTML = `
      <div class="empty-state" style="min-height: 120px; padding: 2rem 0;">
        <div class="empty-state-text">No articles available.</div>
      </div>
    `;
    return;
  }

  const filtered = stories.filter(s => storyMatchesCategory(s, activeCategory));
  if (filtered.length === 0) {
    articlesList.innerHTML = `
      <div class="empty-state" style="min-height: 120px; padding: 2rem 0;">
        <div class="empty-state-text">No articles available for this category.</div>
      </div>
    `;
    return;
  }

  const grouped = {};
  for (const story of filtered) {
    const cat = story.category;
    if (!grouped[cat]) grouped[cat] = [];
    grouped[cat].push(story);
  }

  const categoryLabels = {
    'Finance': 'Business, Markets & Economy',
    'Technology': 'Technology & Innovation',
    'Geopolitics': 'Geopolitics & World News',
    'Science': 'Science, Health & Environment',
    'Sports': 'Sports',
    'Culture': 'Culture, Entertainment & Arts',
    'Society': 'Lifestyle & Society'
  };
  const categoriesList = ['Finance', 'Technology', 'Geopolitics', 'Science', 'Sports', 'Culture', 'Society'];

  let html = '';
  for (const cat of categoriesList) {
    const storiesInCat = grouped[cat];
    if (!storiesInCat || storiesInCat.length === 0) continue;

    const primary = storiesInCat[0].primary_source || {};
    html += `
      <div class="category-group space-y-4 my-6">
        <h3 class="font-label-caps text-sm uppercase tracking-widest font-bold pb-2 border-b border-[var(--color-border-heavy)]" style="color: var(--color-orange); border-color: var(--color-border-heavy);">${categoryLabels[cat]}</h3>
        <div class="space-y-3">
          ${storiesInCat.map(story => {
            const p = story.primary_source || {};
            const pubDate = parseDate(p.published_at);
            const timeStr = pubDate ? pubDate.toLocaleString('en-IN', {
              hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short'
            }) : '';
            return `
              <div class="group flex items-center justify-between py-2.5 border-b border-[var(--color-border-heavy)] last:border-0 gap-4" style="border-color: var(--color-border-heavy);">
                <a href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer" class="headline-link text-sm font-normal text-[var(--color-black)] group-hover:text-[var(--color-orange)] transition-colors flex-grow">${escapeHtml(story.primary_headline)}</a>
                <div class="flex items-center gap-3 flex-shrink-0">
                  <span class="font-label-data text-[10px] text-[var(--color-dark-gray)] font-mono">${timeStr}</span>
                  <span class="source-badge">${escapeHtml(p.source_name)}</span>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    `;
  }

  articlesList.innerHTML = html;
}

// ─── MARKDOWN PARSER ──────────────────────────────────────────
// Handles:
//   - Live Briefing for: ...            => timestamp bar
//   - # Header                          => h1
//   - ### Header                        => h3
//   - - bullet line                     => <li> in <ul>
//   -   indented continuation lines     => appended to current <li>
//   - **bold**, *italic*, [text](url)   => inline formatting
//   - blank lines                       => close any open <ul>
//
function parseMarkdownToHtml(markdown) {
  if (!markdown) return '';
  const lines = markdown.split('\n');
  let html = '';
  let inList = false;
  let pendingLi = null;   // accumulates multi-line list item content

  function flushLi() {
    if (pendingLi !== null) {
      html += `<li>${pendingLi}</li>`;
      pendingLi = null;
    }
  }

  function flushList() {
    flushLi();
    if (inList) {
      html += '</ul>';
      inList = false;
    }
  }

  function parseInline(text) {
    // Bold: **text**
    let out = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    // Italic: *text*
    out = out.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '<em>$1</em>');
    // Markdown links: [text](url)
    out = out.replace(
      /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer" class="briefing-link">$1</a>'
    );
    // Markdown images: ![alt](url)
    out = out.replace(
      /!\[([^\]]*)\]\((https?:\/\/[^)\s]+)\)/g,
      '<img src="$2" alt="$1" class="briefing-image" loading="lazy">'
    );
    return out;
  }

  const plainHeaders = ["The Headline", "Today's Top Stories", "Category Breakdown", "Quick Hits"];
  const subcategoriesList = [
    "Business, Markets & Economy",
    "Technology & Innovation",
    "Geopolitics & World News",
    "Domestic Politics & Governance",
    "Science, Health & Environment",
    "Sports",
    "Culture, Entertainment & Arts",
    "Lifestyle & Society"
  ];

  for (let i = 0; i < lines.length; i++) {
    const raw     = lines[i];
    const trimmed = raw.trim();

    // ── Timestamp line ────────────────────────────────────────
    if (trimmed.startsWith('Live Briefing for:') || trimmed.startsWith('Briefing generated:')) {
      flushList();
      html += `<div class="briefing-timestamp">${escapeHtml(trimmed)}</div>`;

    // ── Plain Headers ─────────────────────────────────────────
    } else if (plainHeaders.includes(trimmed)) {
      flushList();
      html += `<h2>${escapeHtml(trimmed)}</h2>`;

    // ── Subcategories ─────────────────────────────────────────
    } else if (subcategoriesList.includes(trimmed)) {
      flushList();
      html += `<h3>${escapeHtml(trimmed)}</h3>`;

    // ── H1 ────────────────────────────────────────────────────
    } else if (trimmed.startsWith('# ')) {
      flushList();
      html += `<h1>${parseInline(escapeHtml(trimmed.substring(2)))}</h1>`;

    // ── H2 ────────────────────────────────────────────────────
    } else if (trimmed.startsWith('## ')) {
      flushList();
      html += `<h2>${parseInline(escapeHtml(trimmed.substring(3)))}</h2>`;

    // ── H3 ────────────────────────────────────────────────────
    } else if (trimmed.startsWith('### ')) {
      flushList();
      html += `<h3>${parseInline(escapeHtml(trimmed.substring(4)))}</h3>`;

    // ── List item start: "- " or "* " ─────────────────────────
    } else if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
      if (!inList) { html += '<ul>'; inList = true; }
      flushLi();
      pendingLi = parseInline(escapeHtml(trimmed.substring(2)));

    // ── Continuation / indented line (appended to current li) ──
    } else if (raw.match(/^\s{2,}/) && trimmed !== '' && inList && pendingLi !== null) {
      // Append with a line break so alignment stays consistent
      pendingLi += '<br>' + parseInline(escapeHtml(trimmed));

    // ── Blank line ────────────────────────────────────────────
    } else if (trimmed === '') {
      flushList();

    // ── Plain paragraph ───────────────────────────────────────
    } else {
      // Check if it's a Top Story Title (the next non-empty line has "Why it matters:")
      let isTopStoryTitle = false;
      for (let j = i + 1; j < lines.length; j++) {
        const nextTrimmed = lines[j].trim();
        if (nextTrimmed === '') continue;
        if (nextTrimmed.includes('Why it matters:')) {
          isTopStoryTitle = true;
        }
        break;
      }

      flushList();
      if (isTopStoryTitle) {
        html += `<h4 class="font-bold text-lg mt-6" style="color: var(--color-orange);">${parseInline(escapeHtml(trimmed))}</h4>`;
      } else {
        html += `<p>${parseInline(escapeHtml(trimmed))}</p>`;
      }
    }
  }

  flushList();
  return html;
}

// ─── UTILITIES ────────────────────────────────────────────────
function toggleSublist(btn) {
  const list = btn.nextElementSibling;
  if (list) {
    list.classList.toggle('open');
    btn.classList.toggle('open');
    btn.textContent = btn.classList.contains('open') ? 'Other sources \u25BC' : 'Other sources \u25B6';
  }
}

function closeMobileSidebar() {
  const sidebar = document.getElementById('leftSidebar');
  const overlay = document.getElementById('mobileSidebarOverlay');
  if (sidebar) sidebar.classList.remove('mobile-open');
  if (overlay) overlay.classList.add('hidden');
}

function closeMobileRightSidebar() {
  const sidebar = document.getElementById('rightSidebar');
  const overlay = document.getElementById('mobileRightSidebarOverlay');
  if (sidebar) sidebar.classList.remove('mobile-open');
  if (overlay) overlay.classList.add('hidden');
}

function escapeHtml(text) {
  if (!text) return '';
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function parseDate(str) {
  if (!str) return null;
  try {
    let s = String(str).trim();
    // Normalize timezone abbreviations that cause Invalid Date in browsers
    s = s.replace(/\bBST\b/g, '+0100')
         .replace(/\bEDT\b/g, '-0400')
         .replace(/\bEST\b/g, '-0500')
         .replace(/\bCDT\b/g, '-0500')
         .replace(/\bCST\b/g, '-0600')
         .replace(/\bPDT\b/g, '-0700')
         .replace(/\bPST\b/g, '-0800')
         .replace(/\bIST\b/g, '+0530');
    const d = new Date(s);
    return isNaN(d.getTime()) ? null : d;
  } catch { return null; }
}

function formatRelativeTime(date) {
  if (!date || isNaN(date.getTime())) return '';
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSec < 60) return 'Just now';
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  return `${diffDays}d ago`;
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

// ─── WORLD CUP TAB ──────────────────────────────────────────────
let cachedWorldCupData = null;
let worldCupActiveFilter = localStorage.getItem('wcFilter') || 'all';

function setWorldCupFilter(filter) {
  worldCupActiveFilter = filter;
  localStorage.setItem('wcFilter', filter);
  document.querySelectorAll('.wc-filter-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.filter === filter);
  });
  if (cachedWorldCupData) {
    renderWorldCupSchedule(filter);
  } else {
    fetchWorldCupSchedule();
  }
}

async function fetchWorldCupSchedule() {
  worldCupLoader.style.display = 'block';
  worldCupLoader.textContent = 'Loading match schedule...';
  worldCupSchedule.innerHTML = '';

  try {
    const res = await fetch('/api/world-cup');
    if (!res.ok) throw new Error('Failed to fetch');
    const data = await res.json();
    cachedWorldCupData = data;
    setWorldCupFilter(worldCupActiveFilter);
  } catch (err) {
    console.error('World Cup schedule fetch failed:', err);
    worldCupLoader.style.display = 'block';
    worldCupLoader.textContent = 'Failed to load match schedule. Please try again.';
  }
}

function renderWorldCupSchedule(filter) {
  const data = cachedWorldCupData;
  if (!data || !data.matches || data.matches.length === 0) {
    worldCupLoader.style.display = 'block';
    worldCupLoader.textContent = 'No match data available at this time.';
    return;
  }

  worldCupLoader.style.display = 'none';

  if (filter === 'argentina') {
    renderArgentinaTimeline(data);
    return;
  }

  renderAllMatches(data);
}

function renderAllMatches(data) {
  const now = new Date();
  const todayStr = now.toISOString().slice(0, 10);

  // Group matches by date
  const groups = {};
  for (const m of data.matches) {
    const d = new Date(m.date);
    const dateStr = d.toISOString().slice(0, 10);
    if (!groups[dateStr]) groups[dateStr] = { date: d, matches: [] };
    groups[dateStr].matches.push(m);
  }

  const sortedDates = Object.keys(groups).sort();
  const pastDates = sortedDates.filter(d => d < todayStr);
  const futureDates = sortedDates.filter(d => d >= todayStr);

  let html = '';

  // Previous matches toggle
  if (pastDates.length > 0) {
    const pastCount = pastDates.reduce((sum, d) => sum + groups[d].matches.length, 0);
    html += `
      <button class="wc-prev-toggle" onclick="togglePrevMatches(this)">
        <span class="arrow">&#9654;</span> PREVIOUS MATCHES (${pastCount})
      </button>
      <div class="wc-prev-list">
        ${pastDates.map(dateStr => {
          const g = groups[dateStr];
          const d = g.date;
          const dayLabel = d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
          return g.matches.map(m => {
            const isFinished = m.status === 'Full Time' || m.status === 'Finished';
            const isLive = !isFinished && m.status !== 'Scheduled' && m.score1 !== '' && m.score2 !== '';
            const score = (isLive || isFinished) ? `${m.score1}-${m.score2}` : '–';
            const statusLabel = isLive && m.displayClock ? m.displayClock : (isFinished ? 'Full Time' : '');
            return `
              <div class="wc-prev-row">
                <span class="wc-prev-date">${dayLabel}</span>
                <span class="wc-prev-teams">${escapeHtml(m.team1)} vs ${escapeHtml(m.team2)}</span>
                <span class="wc-prev-score">${score}</span>
                <span class="wc-prev-status ${isLive ? 'live' : ''}">${statusLabel ? escapeHtml(statusLabel) : ''}</span>
              </div>
            `;
          }).join('');
        }).join('')}
      </div>
    `;
  }

  // Future dates horizontal scroll
  html += `<div class="world-cup-schedule-inner">`;
  html += futureDates.map(dateStr => {
    const g = groups[dateStr];
    const d = g.date;
    const dayName = d.toLocaleDateString('en-IN', { weekday: 'short' });
    const monthDay = d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });

    let badge = '';
    if (dateStr === todayStr) {
      badge = '<span class="wc-date-badge today">TODAY</span>';
    } else {
      const tomorrowUTC = new Date(now);
      tomorrowUTC.setUTCDate(tomorrowUTC.getUTCDate() + 1);
      const tomorrowStr = tomorrowUTC.toISOString().slice(0, 10);
      if (dateStr === tomorrowStr) badge = '<span class="wc-date-badge">TOMORROW</span>';
    }

    return `
      <div class="wc-date-group">
        <div class="wc-date-header">${dayName}, ${monthDay} ${badge}</div>
        ${g.matches.map(m => {
          const matchTime = new Date(m.date).toLocaleTimeString('en-IN', {
            hour: '2-digit', minute: '2-digit', hour12: true
          });

          let scoreClass = 'wc-score scheduled';
          let scoreDisplay = matchTime;
          const isFinished = m.status === 'Full Time' || m.status === 'Finished';
          const isLive = !isFinished && m.status !== 'Scheduled' && m.score1 !== '' && m.score2 !== '';
          if (isLive) {
            scoreClass = 'wc-score live';
            scoreDisplay = `${m.score1} - ${m.score2}`;
          } else if (isFinished) {
            scoreClass = 'wc-score';
            scoreDisplay = `${m.score1} - ${m.score2}`;
          }

          const clockDisplay = isLive && m.displayClock ? escapeHtml(m.displayClock) : '';
          const statusDisplay = clockDisplay ? clockDisplay : (isFinished ? 'Full Time' : '');

          return `
            <div class="wc-match-card">
              <div class="wc-team home">${escapeHtml(m.team1)}</div>
              <div class="${scoreClass}">${scoreDisplay}</div>
              <div class="wc-team away">${escapeHtml(m.team2)}</div>
              <div class="wc-match-meta">
                ${m.group ? `<span>${escapeHtml(m.group)}</span>` : ''}
                ${m.venue ? `<span>${escapeHtml(m.venue)}</span>` : ''}
                ${statusDisplay ? `<span>${statusDisplay}</span>` : ''}
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }).join('');
  html += `</div>`;

  worldCupSchedule.innerHTML = html;
}

function renderArgentinaTimeline(data) {
  const now = new Date();
  const todayStr = now.toISOString().slice(0, 10);

  const filtered = data.matches.filter(m =>
    m.team1.toLowerCase().includes('argentina') ||
    m.team2.toLowerCase().includes('argentina')
  );

  if (filtered.length === 0) {
    worldCupSchedule.innerHTML = '<div class="world-cup-loader" style="display:block">No Argentina matches found in the schedule.</div>';
    return;
  }

  filtered.sort((a, b) => a.date.localeCompare(b.date));

  worldCupSchedule.innerHTML = `
    <div class="wc-argentina-list">
      <div class="wc-arg-header" aria-hidden="true"></div>
      ${filtered.map(m => {
        const d = new Date(m.date);
        const dayLabel = d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
        const matchTime = d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true });

        let scoreClass = 'wc-arg-score scheduled';
        let scoreDisplay = matchTime;
        const isFinished = m.status === 'Full Time' || m.status === 'Finished';
        const isLive = !isFinished && m.status !== 'Scheduled' && m.score1 !== '' && m.score2 !== '';
        if (isLive) {
          scoreClass = 'wc-arg-score live';
          scoreDisplay = `${m.score1} - ${m.score2}`;
        } else if (isFinished) {
          scoreClass = 'wc-arg-score';
          scoreDisplay = `${m.score1} - ${m.score2}`;
        }

        const clockDisplay = isLive && m.displayClock ? escapeHtml(m.displayClock) : '';
        const statusDisplay = clockDisplay ? clockDisplay : (isFinished ? 'Full Time' : '');
        const metaDisplay = statusDisplay ? `${statusDisplay}${m.venue ? ` &middot; ${escapeHtml(m.venue)}` : ''}` : (m.venue ? escapeHtml(m.venue) : '');

        const isArgTeam1 = m.team1.toLowerCase().includes('argentina');
        const teamsDisplay = isArgTeam1
          ? `<span class="highlight">${escapeHtml(m.team1)}</span> vs ${escapeHtml(m.team2)}`
          : `${escapeHtml(m.team1)} vs <span class="highlight">${escapeHtml(m.team2)}</span>`;

        return `
          <div class="wc-arg-row">
            <div class="wc-arg-date">${dayLabel}</div>
            <div class="wc-arg-teams">${teamsDisplay}</div>
            <div class="${scoreClass}">${scoreDisplay}</div>
            <div class="wc-arg-meta">${metaDisplay}</div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

function togglePrevMatches(btn) {
  btn.classList.toggle('open');
  const list = btn.nextElementSibling;
  if (list) list.classList.toggle('open');
}

// ─── IMAGE MODAL ──────────────────────────────────────────────
function openImageModal(src, alt) {
  modalImage.src = src;
  modalImage.alt = alt || '';
  imageModal.classList.add('open');
  document.body.style.overflow = 'hidden';
}

function closeImageModal() {
  imageModal.classList.remove('open');
  document.body.style.overflow = '';
  modalImage.src = '';
}

// ─── TOAST NOTIFICATIONS ──────────────────────────────────────
function showToast(message, type = 'info') {
  const existing = document.getElementById('toastNotification');
  if (existing) existing.remove();

  const colors = {
    success: { border: '#22c55e' },
    error:   { border: '#ef4444' },
    info:    { border: '#F25623' },
  };
  const c = colors[type] || colors.info;

  const toast = document.createElement('div');
  toast.id = 'toastNotification';
  toast.style.cssText = `
    position: fixed;
    bottom: 1.5rem;
    right: 1.5rem;
    background: #171717;
    border: 3px solid ${c.border};
    color: #FFFFFF;
    font-family: 'Inter', sans-serif;
    font-size: 0.75rem;
    font-weight: 600;
    padding: 0.75rem 1.25rem;
    border-radius: 3px;
    z-index: 9999;
    max-width: 380px;
    animation: toast-in 0.2s ease;
  `;
  toast.textContent = message;
  document.body.appendChild(toast);

  setTimeout(() => {
    toast.style.animation = 'toast-out 0.2s ease forwards';
    setTimeout(() => toast.remove(), 250);
  }, 3000);
}

// Toast keyframes
const toastStyle = document.createElement('style');
toastStyle.textContent = `
  @keyframes toast-in  { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
  @keyframes toast-out { from { opacity: 1; } to { opacity: 0; transform: translateY(10px); } }
  .briefing-link {
    color: var(--color-orange, #F25623);
    text-decoration: underline;
    text-decoration-color: rgba(242,86,35,0.4);
    text-underline-offset: 2px;
    font-weight: 600;
    transition: color 0.15s ease;
  }
  .briefing-link:hover { color: #c43e14; }
`;
document.head.appendChild(toastStyle);

// ─── PUSH NOTIFICATIONS ───────────────────────────────────────
function urlB64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

async function initPushNotifications() {
  const notifBtn = document.getElementById('notifToggleBtn');
  const notifIcon = document.getElementById('notifIcon');
  if (!notifBtn || !('serviceWorker' in navigator) || !('PushManager' in window)) {
    if (notifBtn) notifBtn.style.display = 'none';
    return;
  }

  let swReg = null;
  try {
    swReg = await navigator.serviceWorker.register('/sw.js');
  } catch (err) {
    console.error('Service Worker registration failed:', err);
    return;
  }

  async function updateNotifState() {
    try {
      const sub = await swReg.pushManager.getSubscription();
      if (sub) {
        if (notifIcon) {
          notifIcon.textContent = 'notifications_active';
          notifIcon.style.color = 'var(--color-orange)';
        }
        notifBtn.title = 'Hourly Alerts: Enabled (click to turn off)';
      } else {
        if (notifIcon) {
          notifIcon.textContent = 'notifications';
          notifIcon.style.color = 'var(--color-dark-gray)';
        }
        notifBtn.title = 'Toggle Hourly News Alerts';
      }
    } catch (e) {
      console.error('Error checking push subscription:', e);
    }
  }

  await updateNotifState();

  notifBtn.addEventListener('click', async () => {
    if (Notification.permission === 'denied') {
      showToast('Notifications are blocked in your browser settings. Please allow notifications for this site.', 'error');
      return;
    }

    try {
      const existingSub = await swReg.pushManager.getSubscription();
      if (existingSub) {
        await existingSub.unsubscribe();
        await fetch('/api/unsubscribe', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ endpoint: existingSub.endpoint })
        });
        showToast('Hourly news alerts disabled.', 'info');
      } else {
        const perm = await Notification.requestPermission();
        if (perm !== 'granted') {
          showToast('Notification permission was not granted.', 'error');
          return;
        }
        const keyRes = await fetch('/api/vapid-public-key');
        if (!keyRes.ok) throw new Error('Could not retrieve push keys');
        const { publicKey } = await keyRes.json();
        if (!publicKey) throw new Error('VAPID public key empty');

        const newSub = await swReg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlB64ToUint8Array(publicKey)
        });

        await fetch('/api/subscribe', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ subscription: newSub.toJSON() })
        });

        // Show immediate test notification to confirm it works on user's device
        try {
          await swReg.showNotification('News Intel · Alerts Activated', {
            body: 'Hourly breaking news updates are now active! You will receive updates every hour.',
            icon: '/intel-badge.png',
            badge: 'https://img.icons8.com/material-outlined/72/ff5500/news.png',
            tag: 'welcome-notification',
            data: { url: '/?tab=latest' }
          });
        } catch (_nErr) {}

        showToast('Hourly alerts enabled. You will receive updates every hour.', 'success');
      }
      await updateNotifState();
    } catch (err) {
      console.error('Error toggling push notifications:', err);
      showToast('Push alert setup failed: ' + err.message, 'error');
    }
  });
}
