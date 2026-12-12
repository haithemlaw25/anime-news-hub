var showOriginal = false;
(() => {
  "use strict";

  const PAGE_SIZE = 24;
  const NEW_THRESHOLD_MS = 3 * 60 * 60 * 1000;
  const READ_STORAGE_KEY = "anime_news_hub_read_ids_v1";
  const BOOKMARKS_STORAGE_KEY = "otaku_bookmarks_v1";
  const WATCHLIST_STORAGE_KEY = "otaku_watchlist_v1";

  const CATEGORY_LABELS = {
    ar: {
      anime: "أنمي",
      manga: "مانغا",
      manhwa: "مانهوا",
      donghua: "دونغهوا",
      novel: "روايات",
      "light-novel": "روايات خفيفة",
      "web-novel": "روايات ويب",
    },
    original: {
      anime: "Anime",
      manga: "Manga",
      manhwa: "Manhwa",
      donghua: "Donghua",
      novel: "Novels",
      "light-novel": "Light Novels",
      "web-novel": "Web Novels",
    },
  };

  function getCategoryLabel(category, lang = state.globalLang) {
    const map = CATEGORY_LABELS[lang] || CATEGORY_LABELS.ar;
    return map[category] || map.anime;
  }

  function buildPlaceholderSvg(label, accent, secondary) {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#0b1120"/><stop offset="55%" stop-color="#162032"/><stop offset="100%" stop-color="${secondary}"/></linearGradient></defs><rect width="800" height="450" fill="url(#g)"/><circle cx="680" cy="95" r="120" fill="${accent}" fill-opacity="0.12"/><circle cx="130" cy="370" r="150" fill="${accent}" fill-opacity="0.08"/><rect x="330" y="160" width="140" height="8" rx="4" fill="${accent}" fill-opacity="0.7"/><text x="400" y="235" text-anchor="middle" fill="#e2e8f0" font-family="sans-serif" font-size="42" font-weight="700" letter-spacing="4">${label}</text><text x="400" y="278" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="18" letter-spacing="2">OTAKU NEWS HUB</text></svg>`;
    return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
  }

  const CATEGORY_PLACEHOLDERS = {
    anime: buildPlaceholderSvg("ANIME", "#38bdf8", "#0c4a6e"),
    manga: buildPlaceholderSvg("MANGA", "#10b981", "#064e3b"),
    manhwa: buildPlaceholderSvg("MANHWA", "#ec4899", "#4c1d95"),
    donghua: buildPlaceholderSvg("DONGHUA", "#8b5cf6", "#4c1d95"),
    novel: buildPlaceholderSvg("NOVEL", "#f59e0b", "#92400e"),
    "light-novel": buildPlaceholderSvg("LIGHT NOVEL", "#14b8a6", "#166534"),
    "web-novel": buildPlaceholderSvg("WEB NOVEL", "#06b6d4", "#197462"),
  };

  const state = {
    articles: [],
    lastUpdated: null,
    selectedCategory: "all",
    selectedSource: "all",
    selectedGenre: "all",
    searchQuery: "",
    watchlistOnly: false,
    showNSFW: false,
    globalLang: "ar",
    visibleCount: PAGE_SIZE,
    readIds: loadReadIds(),
    bookmarks: loadBookmarks(),
    watchlist: loadWatchlist(),
    activeModalArticle: null,
    currentUser: null,
    fb: null,
    deferredInstallPrompt: null,
    theme: loadTheme(),
  };

  function loadTheme() {
    try {
      const saved = localStorage.getItem("anime_news_theme");
      if (saved === "dark" || saved === "light" || saved === "auto") {
        return saved;
      }
    } catch {
      // Ignore storage errors
    }
    return "auto";
  }

  function saveTheme(theme) {
    try {
      localStorage.setItem("anime_news_theme", theme);
    } catch {
      // Ignore storage errors
    }
  }

  function applyTheme(theme) {
    const html = document.documentElement;
    if (theme === "auto") {
      const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
      html.setAttribute("data-theme", prefersDark ? "dark" : "light");
    } else {
      html.setAttribute("data-theme", theme);
    }
    updateThemeIcons(theme);
  }

  function updateThemeIcons(theme) {
    const lightIcon = document.getElementById("theme-icon-light");
    const darkIcon = document.getElementById("theme-icon-dark");
    const autoIcon = document.getElementById("theme-icon-auto");
    if (lightIcon && darkIcon && autoIcon) {
      lightIcon.classList.toggle("hidden", theme !== "light");
      darkIcon.classList.toggle("hidden", theme !== "dark");
      autoIcon.classList.toggle("hidden", theme !== "auto");
    }
  }

  const dom = {
    brandHomeBtn: document.getElementById("brand-home-btn"),
    brandTitle: document.getElementById("brand-title"),
    brandSubtitle: document.getElementById("brand-subtitle"),
    filtersBtnLabel: document.getElementById("filters-btn-label"),
    settingsBtnLabel: document.getElementById("settings-btn-label"),
    loadMoreLabel: document.getElementById("load-more-label"),
    lastUpdated: document.getElementById("last-updated"),
    lastUpdatedText: document.getElementById("last-updated-text"),
    headerLastUpdated: document.getElementById("header-last-updated"),
    headerLastUpdatedText: document.getElementById("header-last-updated-text"),
    globalLangToggle: document.getElementById("global-lang-toggle"),
    globalLangLabel: document.getElementById("global-lang-label"),
    headerLangBtn: document.getElementById("header-lang-btn"),
    headerLangLabel: document.getElementById("header-lang-label"),
    nsfwToggle: document.getElementById("nsfw-toggle"),
    nsfwLabel: document.getElementById("nsfw-label"),
    nsfwToggleToolbar: document.getElementById("nsfw-toggle-toolbar"),
    nsfwToggleToolbarLabel: document.getElementById("nsfw-toggle-toolbar-label"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),
    categoryDropdownTrigger: document.getElementById("category-dropdown-trigger"),
    categoryDropdownMenu: document.getElementById("category-dropdown-menu"),
    categoryDropdownLabel: document.getElementById("category-dropdown-label"),
    categoryTabs: document.getElementById("category-tabs"),
    countAll: document.getElementById("count-all"),
    countAnime: document.getElementById("count-anime"),
    countManga: document.getElementById("count-manga"),
    countManhwa: document.getElementById("count-manhwa"),
    countDonghua: document.getElementById("count-donghua"),
    countNovel: document.getElementById("count-novel"),
    countLightNovel: document.getElementById("count-light-novel"),
    countWebNovel: document.getElementById("count-web-novel"),
    countSaved: document.getElementById("count-saved"),
    countWatchlist: document.getElementById("count-watchlist"),
    searchBarPanel: document.getElementById("search-bar-panel"),
    searchToggleBtn: document.getElementById("search-toggle-btn"),
    searchInput: document.getElementById("search-input"),
    filtersToggleBtn: document.getElementById("filters-toggle-btn"),
    filtersPanel: document.getElementById("filters-panel"),
    filtersCloseBtn: document.getElementById("filters-close-btn"),
    activeFiltersCount: document.getElementById("active-filters-count"),
    sourceFilter: document.getElementById("source-filter"),
    genreFilter: document.getElementById("genre-filter"),
    watchlistFilterBtn: document.getElementById("watchlist-filter-btn"),
    settingsWatchlistFilterBtn: document.getElementById("settings-watchlist-filter-btn"),
    watchlistForm: document.getElementById("watchlist-form"),
    watchlistInput: document.getElementById("watchlist-input"),
    watchlistTags: document.getElementById("watchlist-tags"),
    settingsToggleBtn: document.getElementById("settings-toggle-btn"),
    settingsModal: document.getElementById("settings-modal"),
    settingsBackdrop: document.getElementById("settings-backdrop"),
    settingsClose: document.getElementById("settings-close"),
    pwaInstallBtn: document.getElementById("pwa-install-btn"),
    authLoginBtn: document.getElementById("auth-login-btn"),
    authUserChip: document.getElementById("auth-user-chip"),
    authUserAvatar: document.getElementById("auth-user-avatar"),
    authUserName: document.getElementById("auth-user-name"),
    syncStatusBadge: document.getElementById("sync-status-badge"),
    authErrorMsg: document.getElementById("auth-error-msg"),
    authLogoutBtn: document.getElementById("auth-logout-btn"),
    statusBanner: document.getElementById("status-banner"),
    heroSpotlight: document.getElementById("hero-spotlight"),
    trailersSection: document.getElementById("trailers-section"),
    trailersSectionTitle: document.getElementById("trailers-section-title"),
    trailersGrid: document.getElementById("trailers-grid"),
    mangaManhwaSection: document.getElementById("manga-manhwa-section"),
    mangaManhwaSectionTitle: document.getElementById("manga-manhwa-section-title"),
    mangaManhwaGrid: document.getElementById("manga-manhwa-grid"),
    latestSectionHeader: document.getElementById("latest-section-header"),
    latestSectionTitle: document.getElementById("latest-section-title"),
    newsGrid: document.getElementById("news-grid"),
    paginationWrap: document.getElementById("pagination-wrap"),
    loadMoreBtn: document.getElementById("load-more-btn"),
    remainingCount: document.getElementById("remaining-count"),
    modal: document.getElementById("article-modal"),
    modalBackdrop: document.getElementById("modal-backdrop"),
    modalClose: document.getElementById("modal-close"),
    modalImage: document.getElementById("modal-image"),
    modalCategory: document.getElementById("modal-category"),
    modalNewBadge: document.getElementById("modal-new-badge"),
    modalSource: document.getElementById("modal-source"),
    modalScore: document.getElementById("modal-score"),
    modalTime: document.getElementById("modal-time"),
    modalGenres: document.getElementById("modal-genres"),
    modalVideoWrap: document.getElementById("modal-video-wrap"),
    modalVideoFrame: document.getElementById("modal-video-frame"),
    modalTitleAr: document.getElementById("modal-title-ar"),
    modalSummaryAr: document.getElementById("modal-summary-ar"),
    modalTitleOriginal: document.getElementById("modal-title-original"),
    modalSummaryOriginal: document.getElementById("modal-summary-original"),
    modalCopyBtn: document.getElementById("modal-copy-btn"),
    modalBookmarkBtn: document.getElementById("modal-bookmark-btn"),
    modalSourceLink: document.getElementById("modal-source-link"),
  };

  function loadReadIds() {
    try {
      const raw = localStorage.getItem(READ_STORAGE_KEY);
      if (!raw) return new Set();
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? new Set(parsed) : new Set();
    } catch {
      return new Set();
    }
  }

  function saveReadIds() {
    try {
      const items = Array.from(state.readIds).slice(-500);
      localStorage.setItem(READ_STORAGE_KEY, JSON.stringify(items));
    } catch {
      // Ignore storage errors
    }
  }

  function loadBookmarks() {
    try {
      const raw = localStorage.getItem(BOOKMARKS_STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter((b) => b && b.id) : [];
    } catch {
      return [];
    }
  }

  function saveBookmarks() {
    try {
      localStorage.setItem(BOOKMARKS_STORAGE_KEY, JSON.stringify(state.bookmarks));
    } catch {
      // Ignore storage errors
    }
  }

  function loadWatchlist() {
    try {
      const raw = localStorage.getItem(WATCHLIST_STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter((k) => typeof k === "string" && k.trim()) : [];
    } catch {
      return [];
    }
  }

  function saveWatchlist() {
    try {
      localStorage.setItem(WATCHLIST_STORAGE_KEY, JSON.stringify(state.watchlist));
    } catch {
      // Ignore storage errors
    }
  }

  function sanitizeHttpUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== "string") return "#";
    try {
      const parsed = new URL(rawUrl.trim(), window.location.origin);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") {
        return parsed.href;
      }
    } catch {
      // Invalid URL
    }
    return "#";
  }

  function isValidYouTubeId(id) {
    return typeof id === "string" && /^[A-Za-z0-9_-]{11}$/.test(id.trim());
  }

  function safeCssEscape(value) {
    if (window.CSS && typeof window.CSS.escape === "function") {
      return window.CSS.escape(value);
    }
    return String(value).replace(/["\\]/g, "\\$&");
  }

  function markAsRead(articleId) {
    if (!articleId || state.readIds.has(articleId)) return;
    state.readIds.add(articleId);
    saveReadIds();
    const cardEl = dom.newsGrid.querySelector(`[data-article-id="${safeCssEscape(articleId)}"]`);
    if (cardEl) {
      cardEl.classList.add("is-read");
    }
  }

  function isBookmarked(articleId) {
    return state.bookmarks.some((b) => b.id === articleId);
  }

  function toBookmarkRecord(article) {
    const safeUrl = sanitizeHttpUrl(article.url);
    return {
      id: article.id,
      title_ar: article.title_ar || "",
      title_original: article.title_original || "",
      summary_ar: article.summary_ar || "",
      summary_original: article.summary_original || "",
      image: article.image || "",
      url: safeUrl === "#" ? "" : safeUrl,
      source: article.source || "",
      category: article.category || "anime",
      published_at: article.published_at || "",
      youtube_id: isValidYouTubeId(article.youtube_id) ? article.youtube_id.trim() : null,
      score: article.score ?? null,
      genres: Array.isArray(article.genres) ? article.genres : [],
    };
  }

  function updateBookmarkButtons(articleId) {
    const saved = isBookmarked(articleId);
    const cardBtn = dom.newsGrid.querySelector(
      `[data-article-id="${safeCssEscape(articleId)}"] .btn-bookmark`
    );
    if (cardBtn) {
      cardBtn.classList.toggle("is-saved", saved);
      cardBtn.innerHTML = saved
      ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> محفوظ`
      : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> حفظ`;
    }
    if (state.activeModalArticle && state.activeModalArticle.id === articleId) {
      dom.modalBookmarkBtn.classList.toggle("is-saved", saved);
      dom.modalBookmarkBtn.innerHTML = saved
      ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> محفوظ`
      : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> حفظ`;
    }
  }

  function toggleBookmark(article) {
    if (!article || !article.id) return;
    if (isBookmarked(article.id)) {
      state.bookmarks = state.bookmarks.filter((b) => b.id !== article.id);
    } else {
      state.bookmarks = [toBookmarkRecord(article), ...state.bookmarks];
    }
    saveBookmarks();
    dom.countSaved.textContent = String(state.bookmarks.length);
    updateBookmarkButtons(article.id);
    if (state.selectedCategory === "saved") {
      render();
    }
    syncUserDataToFirestore();
  }

  function updateWatchlistFilterUI() {
    const active = state.watchlistOnly;
    dom.watchlistFilterBtn.setAttribute("aria-pressed", String(active));
    dom.settingsWatchlistFilterBtn.setAttribute("aria-pressed", String(active));
    updateActiveFiltersBadge();
  }

  function updateActiveFiltersBadge() {
    let count = 0;
    if (state.selectedSource !== "all") count += 1;
    if (state.selectedGenre !== "all") count += 1;
    if (state.watchlistOnly) count += 1;
    dom.activeFiltersCount.textContent = String(count);
    dom.activeFiltersCount.classList.toggle("hidden", count === 0);
  }

  function renderWatchlistTags() {
    dom.countWatchlist.textContent = String(state.watchlist.length);
    dom.watchlistTags.replaceChildren();
    if (state.watchlist.length === 0) {
      const emptyHint = document.createElement("span");
      emptyHint.style.fontSize = "0.78rem";
      emptyHint.style.color = "var(--text-muted)";
      emptyHint.textContent = "لا توجد كلمات متابعة بعد. أضف اسم أنمي أو مانغا لتصفية الأخبار.";
      dom.watchlistTags.appendChild(emptyHint);
      return;
    }
    for (const kw of state.watchlist) {
      const tag = document.createElement("span");
      tag.className = "watchlist-tag";
      const label = document.createElement("span");
      label.textContent = kw;
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.setAttribute("aria-label", `حذف ${kw}`);
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", () => {
        state.watchlist = state.watchlist.filter((item) => item !== kw);
        saveWatchlist();
        renderWatchlistTags();
        if (state.watchlistOnly) render();
        syncUserDataToFirestore();
      });
      tag.append(label, removeBtn);
      dom.watchlistTags.appendChild(tag);
    }
  }

  function formatArabicRelativeTime(isoString) {
    const isEn = state.globalLang === "original";
    if (!isoString) return isEn ? "Unknown" : "غير معروف";
    const timestamp = Date.parse(isoString);
    if (Number.isNaN(timestamp)) return isEn ? "Unknown" : "غير معروف";

    const diffMs = Date.now() - timestamp;
    if (diffMs < 0) return isEn ? "Just now" : "الآن";

    const minutes = Math.floor(diffMs / 60000);
    if (minutes < 1) return isEn ? "Just now" : "الآن";
    if (isEn) {
      if (minutes < 60) return `${minutes}m ago`;
      const hours = Math.floor(minutes / 60);
      if (hours < 24) return `${hours}h ago`;
      const days = Math.floor(hours / 24);
      return `${days}d ago`;
    }
    if (minutes === 1) return "منذ دقيقة";
    if (minutes === 2) return "منذ دقيقتين";
    if (minutes <= 10) return `منذ ${minutes} دقائق`;
    if (minutes < 60) return `منذ ${minutes} دقيقة`;

    const hours = Math.floor(minutes / 60);
    if (hours === 1) return "منذ ساعة";
    if (hours === 2) return "منذ ساعتين";
    if (hours <= 10) return `منذ ${hours} ساعات`;
    if (hours < 24) return `منذ ${hours} ساعة`;

    const days = Math.floor(hours / 24);
    if (days === 1) return "منذ يوم";
    if (days === 2) return "منذ يومين";
    if (days <= 10) return `منذ ${days} أيام`;
    return `منذ ${days} يوم`;
  }

  function isNewArticle(isoString) {
    const timestamp = Date.parse(isoString);
    if (Number.isNaN(timestamp)) return false;
    const age = Date.now() - timestamp;
    return age >= 0 && age < NEW_THRESHOLD_MS;
  }

  function getFallbackImage(category) {
    return CATEGORY_PLACEHOLDERS[category] || CATEGORY_PLACEHOLDERS.anime;
  }

  function createSkeletonCard() {
    const card = document.createElement("div");
    card.className = "skeleton-card";
    card.setAttribute("aria-hidden", "true");
    card.innerHTML = `
      <div class="skeleton-box skeleton-media"></div>
      <div class="skeleton-body">
        <div class="skeleton-box skeleton-line short"></div>
        <div class="skeleton-box skeleton-line title"></div>
        <div class="skeleton-box skeleton-line"></div>
        <div class="skeleton-box skeleton-line medium"></div>
      </div>
    `;
    return card;
  }

  function renderProgressiveGrid(items, startIndex = 0) {
    const gridItems = items.slice(startIndex);
    const visibleItems = gridItems.slice(0, state.visibleCount);
    const fragment = document.createDocumentFragment();

    // Render skeletons first for items beyond the initial batch
    const initialBatchSize = Math.min(PAGE_SIZE, visibleItems.length);
    const remainingAfterInitial = visibleItems.length - initialBatchSize;

    // Create placeholders for all items that will be visible
    for (let i = 0; i < visibleItems.length; i++) {
      const placeholder = document.createElement("div");
      placeholder.dataset.articleId = visibleItems[i].id;
      placeholder.dataset.rendered = "false";
      fragment.appendChild(placeholder);
    }

    dom.newsGrid.replaceChildren(fragment);

    // Render initial batch immediately
    const initialItems = visibleItems.slice(0, initialBatchSize);
    let renderedCount = 0;

    function renderBatch() {
      const batch = visibleItems.slice(renderedCount, renderedCount + PAGE_SIZE);
      for (const article of batch) {
        const placeholder = dom.newsGrid.querySelector(`[data-article-id="${safeCssEscape(article.id)}"][data-rendered="false"]`);
        if (placeholder) {
          const card = createArticleCard(article);
          placeholder.replaceWith(card);
          renderedCount++;
        }
      }

      if (renderedCount < visibleItems.length) {
        // Use requestIdleCallback or setTimeout for progressive rendering
        if (window.requestIdleCallback) {
          requestIdleCallback(renderBatch);
        } else {
          setTimeout(renderBatch, 0);
        }
      }
    }

    // Start rendering after initial paint
    if (window.requestIdleCallback) {
      requestIdleCallback(renderBatch);
    } else {
      setTimeout(renderBatch, 0);
    }

    // Show Load More button if there are more items
    const remaining = gridItems.length - visibleItems.length;
    if (remaining > 0) {
      dom.paginationWrap.classList.remove("hidden");
      dom.remainingCount.textContent = `(${remaining})`;
    } else {
      dom.paginationWrap.classList.add("hidden");
    }
  }

  function isGoogleImageUrl(url) {
    if (!url) return false;
    const lower = url.toLowerCase();
    return lower.includes("googleusercontent.com") ||
           lower.includes("gstatic.com") ||
           lower.includes("news.google");
  }

  // Client-side Google image guard: any blocked/gaunt image URL falls back to the
  // category SVG cover before it ever hits the network, plus onerror fallback.
  function setImageSource(imgEl, url, category) {
    imgEl.dataset.fallbackApplied = "";
    const source = url && !isGoogleImageUrl(url) ? url : getFallbackImage(category);
    imgEl.onerror = () => {
      if (imgEl.dataset.fallbackApplied === "1") return;
      imgEl.dataset.fallbackApplied = "1";
      imgEl.src = getFallbackImage(category);
    };
    imgEl.src = source;
  }

  function renderSkeletons(count = 8) {
    dom.statusBanner.classList.add("hidden");
    dom.paginationWrap.classList.add("hidden");
    const fragment = document.createDocumentFragment();
    for (let i = 0; i < count; i += 1) {
      const card = document.createElement("div");
      card.className = "skeleton-card";
      card.setAttribute("aria-hidden", "true");
      card.innerHTML = `
        <div class="skeleton-box skeleton-media"></div>
        <div class="skeleton-body">
          <div class="skeleton-box skeleton-line short"></div>
          <div class="skeleton-box skeleton-line title"></div>
          <div class="skeleton-box skeleton-line"></div>
          <div class="skeleton-box skeleton-line medium"></div>
        </div>
      `;
      fragment.appendChild(card);
    }
    dom.newsGrid.replaceChildren(fragment);
  }

  function showStatusBanner(title, message, { isError = false, showRetry = false } = {}) {
    dom.statusBanner.className = `status-banner${isError ? " is-error" : ""}`;
    dom.statusBanner.replaceChildren();

    const heading = document.createElement("h2");
    heading.textContent = title;
    const text = document.createElement("p");
    text.textContent = message;

    dom.statusBanner.append(heading, text);

    if (showRetry) {
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "btn-retry";
      retryBtn.textContent = "إعادة المحاولة";
      retryBtn.addEventListener("click", loadNews);
      dom.statusBanner.appendChild(retryBtn);
    }
  }

  function populateSourceFilter(articles) {
    const previous = state.selectedSource;
    const sources = Array.from(
      new Set(articles.map((a) => a.source).filter(Boolean))
    ).sort((a, b) => a.localeCompare(b));

    dom.sourceFilter.replaceChildren();
    const allOption = document.createElement("option");
    allOption.value = "all";
    allOption.textContent = "كل المصادر";
    dom.sourceFilter.appendChild(allOption);

    for (const source of sources) {
      const option = document.createElement("option");
      option.value = source;
      option.textContent = source;
      dom.sourceFilter.appendChild(option);
    }

    if (sources.includes(previous)) {
      dom.sourceFilter.value = previous;
    } else {
      state.selectedSource = "all";
      dom.sourceFilter.value = "all";
    }
  }

  function populateGenreFilter(articles) {
    const previous = state.selectedGenre;
    const genreSet = new Set();
    for (const article of articles) {
      if (Array.isArray(article.genres)) {
        for (const g of article.genres) {
          if (g) genreSet.add(g);
        }
      }
    }
    const genres = Array.from(genreSet).sort((a, b) => a.localeCompare(b));

    dom.genreFilter.replaceChildren();
    const allOption = document.createElement("option");
    allOption.value = "all";
    allOption.textContent = "كل التصنيفات";
    dom.genreFilter.appendChild(allOption);

    for (const genre of genres) {
      const option = document.createElement("option");
      option.value = genre;
      option.textContent = genre;
      dom.genreFilter.appendChild(option);
    }

    if (genres.includes(previous)) {
      dom.genreFilter.value = previous;
    } else {
      state.selectedGenre = "all";
      dom.genreFilter.value = "all";
    }
  }

  function getBaseFilteredArticles(sourceList = state.articles) {
    const query = state.searchQuery.trim().toLowerCase();
    const watchlistLower = state.watchlist.map((k) => k.toLowerCase());
    return sourceList.filter((article) => {
      if (state.selectedSource !== "all" && article.source !== state.selectedSource) {
        return false;
      }
      if (state.selectedGenre !== "all") {
        const genres = Array.isArray(article.genres) ? article.genres : [];
        if (!genres.includes(state.selectedGenre)) {
          return false;
        }
      }
      if (!state.showNSFW && article.isNSFW) {
        return false;
      }
      if (state.watchlistOnly && watchlistLower.length > 0) {
        const titleText = `${article.title_original || ""} ${article.title_ar || ""}`.toLowerCase();
        if (!watchlistLower.some((kw) => titleText.includes(kw))) {
          return false;
        }
      }
      if (!query) return true;
      const haystack = [
        article.title_ar,
        article.title_original,
        article.summary_ar,
        article.summary_original,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });
  }

  function updateCategoryCounts(baseArticles) {
    const counts = {
      all: baseArticles.length,
      anime: 0,
      manga: 0,
      manhwa: 0,
      donghua: 0,
      novel: 0,
      "light-novel": 0,
      "web-novel": 0,
    };
    for (const article of baseArticles) {
      if (counts[article.category] !== undefined) {
        counts[article.category] += 1;
      }
    }
    dom.countAll.textContent = String(counts.all);
    dom.countAnime.textContent = String(counts.anime);
    dom.countManga.textContent = String(counts.manga);
    dom.countManhwa.textContent = String(counts.manhwa);
    dom.countDonghua.textContent = String(counts.donghua);
    dom.countNovel.textContent = String(counts.novel);
    dom.countLightNovel.textContent = String(counts["light-novel"]);
    dom.countWebNovel.textContent = String(counts["web-novel"]);
    dom.countSaved.textContent = String(state.bookmarks.length);

    for (const cat of ["anime", "manga", "manhwa", "donghua", "novel", "light-novel", "web-novel"]) {
      const tab = dom.categoryTabs?.querySelector(`[data-category="${cat}"]`);
      if (tab) {
        const isEmpty = counts[cat] === 0 && state.selectedCategory !== cat;
        tab.classList.toggle("hidden", isEmpty);
      }
    }
  }

  function updateLastUpdatedDisplay() {
    if (!state.lastUpdated) {
      const text = "غير متوفر";
      if (dom.lastUpdatedText) dom.lastUpdatedText.textContent = text;
      if (dom.headerLastUpdatedText) dom.headerLastUpdatedText.textContent = text;
      if (dom.lastUpdated) dom.lastUpdated.title = "";
      if (dom.headerLastUpdated) dom.headerLastUpdated.title = "";
      return;
    }
    const formatted = formatArabicRelativeTime(state.lastUpdated);
    if (dom.lastUpdatedText) dom.lastUpdatedText.textContent = formatted;
    if (dom.headerLastUpdatedText) dom.headerLastUpdatedText.textContent = formatted;
    if (dom.lastUpdated) dom.lastUpdated.title = state.lastUpdated;
    if (dom.headerLastUpdated) dom.headerLastUpdated.title = state.lastUpdated;
  }

  function applyCardLanguage(cardEl, article, lang) {
    const titleEl = cardEl.querySelector(".card-title");
    const summaryEl = cardEl.querySelector(".card-summary");

    showOriginal = lang === "original";
    const titleText = showOriginal
      ? article.title_original || article.title_ar || ""
      : article.title_ar || article.title_original || "";
    const summaryText = showOriginal
      ? article.summary_original || article.summary_ar || ""
      : article.summary_ar || article.summary_original || "";

    titleEl.textContent = titleText;
    titleEl.dir = "auto";

    summaryEl.textContent = summaryText || "لا يوجد ملخص متاح لهذا الخبر.";
    summaryEl.dir = "auto";
  }

  function createArticleCard(article) {
    const isEn = state.globalLang === "original";
    const card = document.createElement("article");
    card.className = "news-card";
    card.dataset.articleId = article.id;
    card.tabIndex = 0;
    if (state.readIds.has(article.id)) {
      card.classList.add("is-read");
    }

    const media = document.createElement("div");
    media.className = "card-media";

    const img = document.createElement("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.alt = article.title_ar || article.title_original || "صورة الخبر";
    setImageSource(img, article.image, article.category);
    media.appendChild(img);

    const badges = document.createElement("div");
    badges.className = "card-badges";

    const categoryPill = document.createElement("span");
    const categoryKey = ["anime", "manga", "manhwa"].includes(article.category)
      ? article.category
      : "anime";
    categoryPill.className = `category-pill category-${categoryKey}`;
    categoryPill.textContent = getCategoryLabel(categoryKey);
    badges.appendChild(categoryPill);

    if (isNewArticle(article.published_at)) {
      const newBadge = document.createElement("span");
      newBadge.className = "new-badge";
      newBadge.textContent = state.globalLang === "original" ? "New" : "جديد";
      badges.appendChild(newBadge);
    }

    if (isValidYouTubeId(article.youtube_id)) {
      const pvBadge = document.createElement("span");
      pvBadge.className = "pv-badge";
      pvBadge.textContent = state.globalLang === "original" ? "Trailer" : "عرض تشويقي";
      badges.appendChild(pvBadge);
    }
    media.appendChild(badges);

    const body = document.createElement("div");
    body.className = "card-body";

    const meta = document.createElement("div");
    meta.className = "card-meta";

    const sourceBadge = document.createElement("span");
    sourceBadge.className = "source-badge";
    sourceBadge.textContent = article.source || "مصدر";

    const timeText = document.createElement("span");
    timeText.className = "time-text";
    timeText.dataset.publishedAt = article.published_at || "";
    timeText.textContent = formatArabicRelativeTime(article.published_at);
    timeText.title = article.published_at || "";

    meta.append(sourceBadge);
    if (article.score !== null && article.score !== undefined) {
      const scoreBadge = document.createElement("span");
      scoreBadge.className = "score-badge";
      scoreBadge.textContent = `★ ${article.score}%`;
      meta.appendChild(scoreBadge);
    }
    meta.appendChild(timeText);

    const titleEl = document.createElement("h2");
    titleEl.className = "card-title";

    const summaryEl = document.createElement("p");
    summaryEl.className = "card-summary";

    // Only show "Show more" button if summary exceeds 130 chars
    const summaryText = showOriginal
      ? article.summary_original || article.summary_ar || ""
      : article.summary_ar || article.summary_original || "";
    const showToggle = summaryText.length > 130;
    let summaryToggleBtn = null;

    if (showToggle) {
      // Summary expand/collapse toggle
      summaryToggleBtn = document.createElement("button");
      summaryToggleBtn.type = "button";
      summaryToggleBtn.className = "card-summary-toggle";
      summaryToggleBtn.innerHTML = isEn
        ? `Show more <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`
        : `عرض المزيد <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`;
      summaryToggleBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        const isExpanded = summaryEl.classList.toggle("expanded");
        summaryToggleBtn.classList.toggle("expanded", isExpanded);
        summaryToggleBtn.innerHTML = isEn
          ? (isExpanded
              ? `Show less <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`
              : `Show more <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`)
          : (isExpanded
              ? `عرض أقل <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`
              : `عرض المزيد <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`);
      });
    }

    const genresList = Array.isArray(article.genres) ? article.genres.slice(0, 3) : [];
    let genresWrap = null;
    if (genresList.length > 0) {
      genresWrap = document.createElement("div");
      genresWrap.className = "genre-list";
      for (const genre of genresList) {
        const pill = document.createElement("span");
        pill.className = "genre-pill";
        pill.textContent = genre;
        genresWrap.appendChild(pill);
      }
    }

    const footer = document.createElement("div");
    footer.className = "card-footer";

    const bookmarkBtn = document.createElement("button");
    bookmarkBtn.type = "button";
    const saved = isBookmarked(article.id);
    bookmarkBtn.className = `btn-bookmark${saved ? " is-saved" : ""}`;
    bookmarkBtn.innerHTML = saved
      ? isEn
        ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> Saved`
        : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> محفوظ`
      : isEn
        ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> Save`
        : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg> حفظ`;
    bookmarkBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleBookmark(article);
    });

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn-copy-share";
    copyBtn.innerHTML = isEn
      ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg> Share`
      : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg> مشاركة`;
    copyBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      copySocialPost(article, copyBtn);
    });

    const readFullBtn = document.createElement("a");
    readFullBtn.className = "btn-read-full";
    readFullBtn.href = sanitizeHttpUrl(article.url);
    readFullBtn.target = "_blank";
    readFullBtn.rel = "noopener noreferrer";
    readFullBtn.innerHTML = isEn
      ? `Read Full News <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>`
      : `قراءة الخبر الكامل <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>`;

    footer.append(bookmarkBtn, copyBtn, readFullBtn);
    if (genresWrap) {
      if (showToggle) {
        body.append(meta, titleEl, summaryEl, summaryToggleBtn, genresWrap, footer);
      } else {
        body.append(meta, titleEl, summaryEl, genresWrap, footer);
      }
    } else {
      if (showToggle) {
        body.append(meta, titleEl, summaryEl, summaryToggleBtn, footer);
      } else {
        body.append(meta, titleEl, summaryEl, footer);
      }
    }
    card.append(media, body);

    applyCardLanguage(card, article, state.globalLang);

    card.addEventListener("click", () => openModal(article, true));
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openModal(article, true);
      }
    });

    return card;
  }

  function syncCategoryTabUI() {
    if (!dom.categoryTabs) return;
    for (const tab of dom.categoryTabs.querySelectorAll(".tab-btn")) {
      tab.classList.toggle("active", tab.dataset.category === state.selectedCategory);
    }
  }

  function renderHeroSpotlight(items) {
    if (!items || items.length === 0) {
      dom.heroSpotlight.classList.add("hidden");
      dom.heroSpotlight.replaceChildren();
      return 0;
    }

    const heroArticle = items[0];
    const sideArticles = items.slice(1, 4);

    const mainCard = document.createElement("article");
    mainCard.className = "hero-main-card";
    mainCard.tabIndex = 0;

    const media = document.createElement("div");
    media.className = "card-media";
    const img = document.createElement("img");
    img.loading = "eager";
    img.decoding = "async";
    img.alt =
      state.globalLang === "original"
        ? heroArticle.title_original || heroArticle.title_ar || "Featured article"
        : heroArticle.title_ar || heroArticle.title_original || "خبر بارز";
    setImageSource(img, heroArticle.image, heroArticle.category);
    media.appendChild(img);

    const badges = document.createElement("div");
    badges.className = "card-badges";
    const catKey = ["anime", "manga", "manhwa"].includes(heroArticle.category)
      ? heroArticle.category
      : "anime";
    const catPill = document.createElement("span");
    catPill.className = `category-pill category-${catKey}`;
    catPill.textContent = getCategoryLabel(catKey);
    badges.appendChild(catPill);

    if (isValidYouTubeId(heroArticle.youtube_id)) {
      const pv = document.createElement("span");
      pv.className = "pv-badge";
      pv.textContent = state.globalLang === "original" ? "Trailer" : "عرض تشويقي";
      badges.appendChild(pv);
    }
    media.appendChild(badges);

    const body = document.createElement("div");
    body.className = "card-body";
    const meta = document.createElement("div");
    meta.className = "card-meta";
    const src = document.createElement("span");
    src.className = "source-badge";
    src.textContent = heroArticle.source || "مصدر";
    const tm = document.createElement("span");
    tm.className = "time-text";
    tm.textContent = formatArabicRelativeTime(heroArticle.published_at);
    meta.append(src, tm);

    const title = document.createElement("h2");
    title.className = "card-title";
    title.dir = "auto";
    title.textContent =
      state.globalLang === "original"
        ? heroArticle.title_original || heroArticle.title_ar || ""
        : heroArticle.title_ar || heroArticle.title_original || "";

    const summary = document.createElement("p");
    summary.className = "card-summary";
    summary.dir = "auto";
    summary.textContent =
      state.globalLang === "original"
        ? heroArticle.summary_original || heroArticle.summary_ar || ""
        : heroArticle.summary_ar || heroArticle.summary_original || "";

    body.append(meta, title, summary);
    mainCard.append(media, body);
    mainCard.addEventListener("click", () => openModal(heroArticle, true));
    mainCard.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openModal(heroArticle, true);
      }
    });

    dom.heroSpotlight.replaceChildren(mainCard);

    if (sideArticles.length > 0) {
      const sideList = document.createElement("div");
      sideList.className = "hero-side-list";
      for (const art of sideArticles) {
        const sideCard = document.createElement("article");
        sideCard.className = "hero-side-card";
        sideCard.tabIndex = 0;

        const thumb = document.createElement("div");
        thumb.className = "hero-side-thumb";
        const sImg = document.createElement("img");
        sImg.loading = "lazy";
        sImg.alt =
          state.globalLang === "original"
            ? art.title_original || art.title_ar || "Spotlight"
            : art.title_ar || art.title_original || "خبر";
        setImageSource(sImg, art.image, art.category);
        thumb.appendChild(sImg);

        const info = document.createElement("div");
        info.className = "hero-side-info";
        const sTitle = document.createElement("h3");
        sTitle.dir = "auto";
        sTitle.textContent =
          state.globalLang === "original"
            ? art.title_original || art.title_ar || ""
            : art.title_ar || art.title_original || "";

        const sMeta = document.createElement("div");
        sMeta.className = "hero-side-meta";
        const sCat = document.createElement("span");
        const cKey = ["anime", "manga", "manhwa"].includes(art.category) ? art.category : "anime";
        sCat.textContent = getCategoryLabel(cKey);
        const sTime = document.createElement("span");
        sTime.textContent = formatArabicRelativeTime(art.published_at);
        sMeta.append(sCat, "•", sTime);

        info.append(sTitle, sMeta);
        sideCard.append(thumb, info);
        sideCard.addEventListener("click", () => openModal(art, true));
        sideCard.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            openModal(art, true);
          }
        });
        sideList.appendChild(sideCard);
      }
      dom.heroSpotlight.appendChild(sideList);
    }

    dom.heroSpotlight.classList.remove("hidden");
    return 1 + sideArticles.length;
  }

  function renderEditorialSection(sectionEl, gridEl, items) {
    if (!items || items.length === 0) {
      sectionEl.classList.add("hidden");
      gridEl.replaceChildren();
      return;
    }
    const frag = document.createDocumentFragment();
    for (const art of items) {
      frag.appendChild(createArticleCard(art));
    }
    gridEl.replaceChildren(frag);
    sectionEl.classList.remove("hidden");
  }

  function render() {
    syncCategoryTabUI();
    updateActiveFiltersBadge();

    const baseFiltered = getBaseFilteredArticles();
    updateCategoryCounts(baseFiltered);

    let filtered;
    if (state.selectedCategory === "saved") {
      filtered = getBaseFilteredArticles(state.bookmarks);
    } else if (state.selectedCategory === "all") {
      filtered = baseFiltered;
    } else {
      filtered = baseFiltered.filter((a) => a.category === state.selectedCategory);
    }

    const isDefaultHomeView =
      state.selectedCategory === "all" &&
      state.selectedSource === "all" &&
      state.selectedGenre === "all" &&
      !state.watchlistOnly &&
      !state.searchQuery.trim();

    if (state.selectedCategory === "saved" && state.bookmarks.length === 0) {
      dom.heroSpotlight.classList.add("hidden");
      dom.trailersSection.classList.add("hidden");
      dom.mangaManhwaSection.classList.add("hidden");
      dom.latestSectionHeader.classList.add("hidden");
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "لا توجد مقالات محفوظة بعد",
        "اضغط على زر (حفظ) في أي خبر لحفظه هنا والرجوع إليه لاحقاً."
      );
      return;
    }

    if (state.selectedCategory !== "saved" && state.articles.length === 0) {
      dom.heroSpotlight.classList.add("hidden");
      dom.trailersSection.classList.add("hidden");
      dom.mangaManhwaSection.classList.add("hidden");
      dom.latestSectionHeader.classList.add("hidden");
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "لا توجد أخبار بعد",
        "قاعدة الأخبار فارغة حالياً. شغّل سكربت الجلب أو انتظر التحديث التلقائي القادم."
      );
      return;
    }

    if (filtered.length === 0) {
      dom.heroSpotlight.classList.add("hidden");
      dom.trailersSection.classList.add("hidden");
      dom.mangaManhwaSection.classList.add("hidden");
      dom.latestSectionHeader.classList.add("hidden");
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "لا توجد نتائج مطابقة",
        "جرّب تغيير التصنيف أو المصدر أو البحث بكلمات مختلفة."
      );
      return;
    }

    dom.statusBanner.classList.add("hidden");

    let gridStartIndex = 0;
    if (isDefaultHomeView) {
      gridStartIndex = renderHeroSpotlight(filtered);
      const trailerItems = filtered
        .slice(gridStartIndex)
        .filter((a) => isValidYouTubeId(a.youtube_id))
        .slice(0, 4);
      const mangaManhwaItems = filtered
        .slice(gridStartIndex)
        .filter((a) => a.category === "manga" || a.category === "manhwa")
        .slice(0, 4);

      renderEditorialSection(dom.trailersSection, dom.trailersGrid, trailerItems);
      renderEditorialSection(dom.mangaManhwaSection, dom.mangaManhwaGrid, mangaManhwaItems);
      dom.latestSectionHeader.classList.remove("hidden");
    } else {
      dom.heroSpotlight.classList.add("hidden");
      dom.heroSpotlight.replaceChildren();
      dom.trailersSection.classList.add("hidden");
      dom.trailersGrid.replaceChildren();
      dom.mangaManhwaSection.classList.add("hidden");
      dom.mangaManhwaGrid.replaceChildren();
      dom.latestSectionHeader.classList.add("hidden");
    }

    const gridItems = filtered.slice(gridStartIndex);
    renderProgressiveGrid(gridItems);
  }

  async function copySocialPost(article, btnEl) {
    const title = article.title_ar || article.title_original || "";
    const summary = article.summary_ar || article.summary_original || "";
    const shareUrl = `${window.location.origin}/?news=${encodeURIComponent(article.id)}`;
    const postText = `${title}\n\n${summary}\n\nاقرأ التفاصيل والمزيد عبر نبض الأوتاكو:\n${shareUrl}`;
    try {
      await navigator.clipboard.writeText(postText);
      const originalLabel = "مشاركة";
      btnEl.textContent = "✓ تم النسخ";
      btnEl.classList.add("is-copied");
      setTimeout(() => {
        btnEl.textContent = originalLabel;
        btnEl.classList.remove("is-copied");
      }, 2000);
    } catch {
      // Ignore clipboard permission errors
    }
  }

  function openModal(article, pushHistory = true) {
    state.activeModalArticle = article;
    markAsRead(article.id);

    const categoryKey = ["anime", "manga", "manhwa"].includes(article.category)
      ? article.category
      : "anime";
    dom.modalCategory.className = `category-pill category-${categoryKey}`;
    dom.modalCategory.textContent = getCategoryLabel(categoryKey);

    dom.modalNewBadge.classList.toggle("hidden", !isNewArticle(article.published_at));

    setImageSource(dom.modalImage, article.image, categoryKey);
    dom.modalImage.alt = article.title_ar || article.title_original || "صورة الخبر";

    dom.modalSource.textContent = article.source || "مصدر";
    if (article.score !== null && article.score !== undefined) {
      dom.modalScore.textContent = `★ ${article.score}%`;
      dom.modalScore.classList.remove("hidden");
    } else {
      dom.modalScore.classList.add("hidden");
    }
    dom.modalTime.textContent = formatArabicRelativeTime(article.published_at);
    dom.modalTime.title = article.published_at || "";

    const modalGenres = Array.isArray(article.genres) ? article.genres.slice(0, 3) : [];
    dom.modalGenres.replaceChildren();
    if (modalGenres.length > 0) {
      for (const genre of modalGenres) {
        const pill = document.createElement("span");
        pill.className = "genre-pill";
        pill.textContent = genre;
        dom.modalGenres.appendChild(pill);
      }
      dom.modalGenres.classList.remove("hidden");
    } else {
      dom.modalGenres.classList.add("hidden");
    }

    if (isValidYouTubeId(article.youtube_id)) {
      dom.modalVideoFrame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(article.youtube_id.trim())}`;
      dom.modalVideoWrap.classList.remove("hidden");
    } else {
      dom.modalVideoFrame.src = "";
      dom.modalVideoWrap.classList.add("hidden");
    }

    dom.modalTitleAr.textContent = article.title_ar || article.title_original || "";
    dom.modalTitleAr.dir = "auto";
    dom.modalSummaryAr.textContent =
      article.summary_ar || article.summary_original || "لا يوجد ملخص متاح.";
    dom.modalSummaryAr.dir = "auto";

    dom.modalTitleOriginal.textContent = article.title_original || "";
    dom.modalTitleOriginal.dir = "auto";
    dom.modalSummaryOriginal.textContent =
      article.summary_original || "No summary available.";
    dom.modalSummaryOriginal.dir = "auto";

    dom.modalSourceLink.href = sanitizeHttpUrl(article.url);
    updateBookmarkButtons(article.id);

    dom.modal.classList.remove("hidden");
    document.body.style.overflow = "hidden";

    if (pushHistory) {
      const targetUrl = `${window.location.pathname}?news=${encodeURIComponent(article.id)}`;
      window.history.pushState({ view: "article", articleId: article.id }, "", targetUrl);
    }
    dom.modalClose.focus();
  }

  function closeModalDirect() {
    if (dom.modal.classList.contains("hidden")) return;
    dom.modalVideoFrame.src = "";
    dom.modalVideoWrap.classList.add("hidden");
    state.activeModalArticle = null;
    dom.modal.classList.add("hidden");
    document.body.style.overflow = "";
    if (new URLSearchParams(window.location.search).has("news")) {
      window.history.replaceState({ view: "home" }, "", window.location.pathname);
    }
  }

  function requestCloseModal() {
    const hadArticleState = window.history.state && window.history.state.view === "article";
    closeModalDirect();
    if (hadArticleState) {
      window.history.back();
    }
  }

  function openSettingsModal(pushHistory = true) {
    dom.settingsModal.classList.remove("hidden");
    dom.settingsToggleBtn.setAttribute("aria-expanded", "true");
    document.body.style.overflow = "hidden";
    if (pushHistory) {
      window.history.pushState({ view: "settings" }, "", window.location.href);
    }
    dom.settingsClose.focus();
  }

  function closeSettingsModalDirect() {
    if (dom.settingsModal.classList.contains("hidden")) return;
    dom.settingsModal.classList.add("hidden");
    dom.settingsToggleBtn.setAttribute("aria-expanded", "false");
    document.body.style.overflow = "";
  }

  function requestCloseSettingsModal() {
    const hadSettingsState = window.history.state && window.history.state.view === "settings";
    closeSettingsModalDirect();
    if (hadSettingsState) {
      window.history.back();
    }
  }

  function setFiltersPanelOpen(open, pushHistory = true) {
    dom.filtersPanel.classList.toggle("hidden", !open);
    if (dom.filtersToggleBtn) dom.filtersToggleBtn.setAttribute("aria-expanded", String(open));
    if (open && pushHistory) {
      window.history.pushState({ view: "filters" }, "", window.location.href);
    }
  }

  function requestCloseFiltersPanel() {
    const hadFiltersState = window.history.state && window.history.state.view === "filters";
    setFiltersPanelOpen(false, false);
    if (hadFiltersState) {
      window.history.back();
    }
  }

  function setMobileSearchOpen(open, pushHistory = true) {
    dom.searchBarPanel.classList.toggle("is-open", open);
    dom.searchToggleBtn.setAttribute("aria-expanded", String(open));
    if (open) {
      if (pushHistory && window.innerWidth < 769) {
        window.history.pushState({ view: "search" }, "", window.location.href);
      }
      dom.searchInput.focus();
    }
  }

  function refreshRelativeTimes() {
    updateLastUpdatedDisplay();
    const timeEls = dom.newsGrid.querySelectorAll(".time-text[data-published-at]");
    for (const el of timeEls) {
      const ts = el.dataset.publishedAt;
      if (ts) {
        el.textContent = formatArabicRelativeTime(ts);
      }
    }
  }

  async function loadNews() {
    renderSkeletons();
    try {
      const response = await fetch(`./data/news.json?t=${Date.now()}`, {
        cache: "no-store",
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();
      if (!data || !Array.isArray(data.articles)) {
        throw new Error("Invalid news.json format");
      }

      state.articles = data.articles;
      state.lastUpdated = data.last_updated || null;
      state.visibleCount = PAGE_SIZE;

      updateLastUpdatedDisplay();
      populateSourceFilter(state.articles);
      populateGenreFilter(state.articles);

      const urlParams = new URLSearchParams(window.location.search);
      const searchParam = urlParams.get("q");
      if (searchParam) {
        state.searchQuery = searchParam;
        dom.searchInput.value = searchParam;
      }

      render();

      const deepLinkId = urlParams.get("news");
      if (deepLinkId) {
        const targetArticle = state.articles.find((a) => a.id === deepLinkId);
        if (targetArticle) {
          window.history.replaceState({ view: "home" }, "", window.location.pathname);
          openModal(targetArticle, true);
        }
      } else if (!window.history.state) {
        window.history.replaceState({ view: "home" }, "", window.location.href);
      }
    } catch (error) {
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "تعذّر تحميل الأخبار",
        `حدث خطأ أثناء الاتصال بملف الأخبار (${error.message}).`,
        { isError: true, showRetry: true }
      );
    }
  }

  function resetToHome() {
    state.selectedCategory = "all";
    state.searchQuery = "";
    dom.searchInput.value = "";
    setMobileSearchOpen(false, false);

    state.selectedSource = "all";
    dom.sourceFilter.value = "all";
    state.selectedGenre = "all";
    dom.genreFilter.value = "all";

    state.watchlistOnly = false;
    updateWatchlistFilterUI();
    state.visibleCount = PAGE_SIZE;

    closeModalDirect();
    closeSettingsModalDirect();
    setFiltersPanelOpen(false, false);

    window.history.replaceState({ view: "home" }, "", window.location.pathname);
    render();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function bindEvents() {
    dom.brandHomeBtn?.addEventListener("click", resetToHome);
    dom.brandHomeBtn?.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        resetToHome();
      }
    });

    // Glassmorphic Category Dropdown
    if (dom.categoryDropdownTrigger) {
      dom.categoryDropdownTrigger.addEventListener("click", (e) => {
        e.stopPropagation();
        const isOpen = !dom.categoryDropdownMenu.classList.contains("hidden");
        dom.categoryDropdownMenu.classList.toggle("hidden", isOpen);
        dom.categoryDropdownTrigger.setAttribute("aria-expanded", String(!isOpen));
      });

      // Close dropdown when clicking outside
      document.addEventListener("click", (e) => {
        if (!dom.categoryDropdownTrigger.contains(e.target) && dom.categoryDropdownMenu && !dom.categoryDropdownMenu.contains(e.target)) {
          dom.categoryDropdownMenu.classList.add("hidden");
          dom.categoryDropdownTrigger.setAttribute("aria-expanded", "false");
        }
      });

      // Close on Escape key
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && dom.categoryDropdownMenu && !dom.categoryDropdownMenu.classList.contains("hidden")) {
          dom.categoryDropdownMenu.classList.add("hidden");
          dom.categoryDropdownTrigger.setAttribute("aria-expanded", "false");
        }
      });

      // Handle category selection from dropdown
      dom.categoryDropdownMenu?.addEventListener("click", (e) => {
        const option = e.target.closest(".category-dropdown-option");
        if (!option) return;
        const category = option.dataset.category;
        if (!category) return;

        state.selectedCategory = category;
        state.visibleCount = PAGE_SIZE;

        // Update active class in dropdown options
        for (const opt of dom.categoryDropdownMenu.querySelectorAll(".category-dropdown-option")) {
          opt.classList.toggle("active", opt.dataset.category === category);
        }

        // Update trigger label
        const isOriginal = state.globalLang === "original";
        const catLabels = isOriginal
          ? { all: "All", anime: "Anime", manga: "Manga", manhwa: "Manhwa", donghua: "Donghua", novel: "Novels", "light-novel": "Light Novels", "web-novel": "Web Novels", saved: "Saved" }
          : { all: "الكل", anime: "أنمي", manga: "مانغا", manhwa: "مانهوا", donghua: "دونغهوا", novel: "روايات", "light-novel": "روايات خفيفة", "web-novel": "روايات ويب", saved: "المحفوظات" };
        if (dom.categoryDropdownLabel) dom.categoryDropdownLabel.textContent = catLabels[category] || category;

        // Close dropdown
        dom.categoryDropdownMenu.classList.add("hidden");
        dom.categoryDropdownTrigger.setAttribute("aria-expanded", "false");

        if (category !== "all") {
          window.history.pushState({ view: "category", category }, "", window.location.href);
        }
        render();
      });
    }

    // Keep old category tabs working if present
    if (dom.categoryTabs) {
      dom.categoryTabs.addEventListener("click", (event) => {
        const btn = event.target.closest(".tab-btn");
        if (!btn) return;
        const category = btn.dataset.category;
        if (!category || category === state.selectedCategory) return;

        state.selectedCategory = category;
        state.visibleCount = PAGE_SIZE;
        if (category !== "all") {
          window.history.pushState({ view: "category", category }, "", window.location.href);
        }
        render();
      });
    }

    dom.sourceFilter?.addEventListener("change", () => {
      state.selectedSource = dom.sourceFilter.value;
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.genreFilter?.addEventListener("change", () => {
      state.selectedGenre = dom.genreFilter.value;
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.searchInput?.addEventListener("input", () => {
      state.searchQuery = dom.searchInput.value;
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.searchToggleBtn?.addEventListener("click", () => {
      const isOpen = dom.searchBarPanel.classList.contains("is-open");
      if (isOpen && window.history.state && window.history.state.view === "search") {
        window.history.back();
      } else {
        setMobileSearchOpen(!isOpen, true);
      }
    });

    dom.filtersToggleBtn?.addEventListener("click", () => {
      const isOpen = !dom.filtersPanel.classList.contains("hidden");
      if (isOpen) {
        requestCloseFiltersPanel();
      } else {
        setFiltersPanelOpen(true, true);
      }
    });

    dom.filtersCloseBtn?.addEventListener("click", requestCloseFiltersPanel);

    dom.settingsToggleBtn?.addEventListener("click", () => {
      if (dom.settingsModal.classList.contains("hidden")) {
        openSettingsModal(true);
      } else {
        requestCloseSettingsModal();
      }
    });

    dom.settingsClose?.addEventListener("click", requestCloseSettingsModal);
    dom.settingsBackdrop?.addEventListener("click", requestCloseSettingsModal);

    const toggleGlobalLanguage = () => {
      state.globalLang = state.globalLang === "ar" ? "original" : "ar";
      const isOriginal = state.globalLang === "original";

      document.documentElement.dir = isOriginal ? "ltr" : "rtl";
      document.documentElement.lang = isOriginal ? "en" : "ar";

      if (dom.brandTitle) dom.brandTitle.textContent = isOriginal ? "Otaku News" : "نبض الأوتاكو";
      if (dom.brandSubtitle) dom.brandSubtitle.textContent = isOriginal
        ? "Anime, Manga & Manhwa News"
        : "أخبار الأنمي والمانغا والمانهوا";
      if (dom.filtersBtnLabel) dom.filtersBtnLabel.textContent = isOriginal ? "Filters" : "الفلاتر";
      if (dom.settingsBtnLabel) dom.settingsBtnLabel.textContent = isOriginal ? "Settings" : "الإعدادات";
      if (dom.loadMoreLabel) dom.loadMoreLabel.textContent = isOriginal ? "Load more" : "عرض المزيد";

      const tabLabels = isOriginal
        ? {
            all: "All",
            anime: "Anime",
            manga: "Manga",
            manhwa: "Manhwa",
            donghua: "Donghua",
            novel: "Novels",
            "light-novel": "Light Novels",
            "web-novel": "Web Novels",
            saved: "Saved",
          }
        : {
            all: "الكل",
            anime: "أنمي",
            manga: "مانغا",
            manhwa: "مانهوا",
            donghua: "دونغهوا",
            novel: "روايات",
            "light-novel": "روايات خفيفة",
            "web-novel": "روايات ويب",
            saved: "المحفوظات",
          };
      if (dom.categoryTabs) {
        for (const tab of dom.categoryTabs.querySelectorAll(".tab-btn")) {
          const labelEl = tab.querySelector(".tab-label");
          const cat = tab.dataset.category;
          if (labelEl && tabLabels[cat]) {
            labelEl.textContent = tabLabels[cat];
          }
        }
      }

      if (dom.globalLangToggle) {
        dom.globalLangToggle.setAttribute("aria-pressed", String(isOriginal));
        if (dom.globalLangLabel) dom.globalLangLabel.textContent = isOriginal
          ? "Enabled (Original)"
          : "Disabled (Arabic)";
      }
      if (dom.headerLangBtn) {
        dom.headerLangBtn.setAttribute("aria-pressed", String(isOriginal));
        if (dom.headerLangLabel) dom.headerLangLabel.textContent = isOriginal ? "AR" : "EN";
      }
      if (dom.nsfwLabel) dom.nsfwLabel.textContent = state.showNSFW
        ? (isOriginal ? "Show" : "إظهار")
        : (isOriginal ? "Hide" : "إخفاء");

      if (dom.trailersSectionTitle) dom.trailersSectionTitle.innerHTML = isOriginal
        ? `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle; margin-inline-end: 0.4rem;"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg> Latest Trailers`
        : `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle; margin-inline-end: 0.4rem;"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg> أحدث العروض التشويقية`;
      if (dom.mangaManhwaSectionTitle) dom.mangaManhwaSectionTitle.innerHTML = isOriginal
        ? `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle; margin-inline-end: 0.4rem;"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg> Manga & Manhwa Highlights`
        : `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle; margin-inline-end: 0.4rem;"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg> مختارات المانغا والمانهوا`;
      if (dom.latestSectionTitle) dom.latestSectionTitle.innerHTML = isOriginal
        ? `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle; margin-inline-end: 0.4rem;"><path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-2 2zm0 0h16"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/><polyline points="10 9 9 9 8 9"/></svg> Latest News`
        : `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle; margin-inline-end: 0.4rem;"><path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-2 2zm0 0h16"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/><polyline points="10 9 9 9 8 9"/></svg> أحدث الأخبار`;
      if (dom.searchInput) dom.searchInput.placeholder = isOriginal
        ? "Search anime, manga, or manhwa..."
        : "ابحث بالعربية أو الإنجليزية...";

      render();
    };

    dom.globalLangToggle?.addEventListener("click", toggleGlobalLanguage);
    dom.headerLangBtn?.addEventListener("click", toggleGlobalLanguage);

    const cycleTheme = () => {
      const themes = ["auto", "light", "dark"];
      const currentIndex = themes.indexOf(state.theme);
      const nextIndex = (currentIndex + 1) % themes.length;
      state.theme = themes[nextIndex];
      saveTheme(state.theme);
      applyTheme(state.theme);
    };
    if (dom.themeToggleBtn) {
      dom.themeToggleBtn.addEventListener("click", cycleTheme);
    }

    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
      if (state.theme === "auto") {
        applyTheme("auto");
      }
    });

    dom.loadMoreBtn?.addEventListener("click", () => {
      state.visibleCount += PAGE_SIZE;
      render();
    });

    dom.modalClose?.addEventListener("click", requestCloseModal);
    dom.modalBackdrop?.addEventListener("click", requestCloseModal);

    dom.modalCopyBtn?.addEventListener("click", () => {
      if (state.activeModalArticle) {
        copySocialPost(state.activeModalArticle, dom.modalCopyBtn);
      }
    });

    dom.modalBookmarkBtn?.addEventListener("click", () => {
      if (state.activeModalArticle) {
        toggleBookmark(state.activeModalArticle);
      }
    });

    const toggleWatchlistFilter = () => {
      state.watchlistOnly = !state.watchlistOnly;
      updateWatchlistFilterUI();
      state.visibleCount = PAGE_SIZE;
      if (state.watchlistOnly) {
        window.history.pushState({ view: "watchlist" }, "", window.location.href);
      }
      render();
    };

    dom.watchlistFilterBtn?.addEventListener("click", toggleWatchlistFilter);
    dom.settingsWatchlistFilterBtn?.addEventListener("click", toggleWatchlistFilter);

    dom.watchlistForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      const kw = dom.watchlistInput.value.trim();
      if (!kw) return;
      if (!state.watchlist.some((item) => item.toLowerCase() === kw.toLowerCase())) {
        state.watchlist = [...state.watchlist, kw];
        saveWatchlist();
        renderWatchlistTags();
        if (state.watchlistOnly) render();
        syncUserDataToFirestore();
      }
      dom.watchlistInput.value = "";
    });

    dom.authLoginBtn?.addEventListener("click", handleGoogleSignIn);
    dom.authLogoutBtn?.addEventListener("click", handleGoogleSignOut);

    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      state.deferredInstallPrompt = event;
      dom.pwaInstallBtn?.classList.remove("hidden");
    });

    dom.pwaInstallBtn?.addEventListener("click", async () => {
      if (!state.deferredInstallPrompt) return;
      state.deferredInstallPrompt.prompt();
      await state.deferredInstallPrompt.userChoice;
      state.deferredInstallPrompt = null;
      dom.pwaInstallBtn.classList.add("hidden");
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (dom.modal && !dom.modal.classList.contains("hidden")) {
          requestCloseModal();
        } else if (dom.settingsModal && !dom.settingsModal.classList.contains("hidden")) {
          requestCloseSettingsModal();
        }
      }
    });

    window.addEventListener("popstate", (event) => {
      const s = event.state || { view: "home" };

      if (s.view !== "article" && dom.modal && !dom.modal.classList.contains("hidden")) {
        closeModalDirect();
      }
      if (s.view !== "settings" && dom.settingsModal && !dom.settingsModal.classList.contains("hidden")) {
        closeSettingsModalDirect();
      }
      if (s.view !== "filters" && dom.filtersPanel && !dom.filtersPanel.classList.contains("hidden")) {
        setFiltersPanelOpen(false, false);
      }
      if (s.view !== "search" && dom.searchBarPanel && dom.searchBarPanel.classList.contains("is-open")) {
        setMobileSearchOpen(false, false);
      }

      if (s.view === "article" && s.articleId) {
        const target = [...state.articles, ...state.bookmarks].find((a) => a.id === s.articleId);
        if (target) openModal(target, false);
        return;
      }
      if (s.view === "settings") {
        openSettingsModal(false);
        return;
      }
      if (s.view === "filters") {
        setFiltersPanelOpen(true, false);
        return;
      }
      if (s.view === "search") {
        setMobileSearchOpen(true, false);
        return;
      }
      if (s.view === "category" && s.category) {
        state.selectedCategory = s.category;
        render();
        return;
      }
      if (s.view === "watchlist") {
        state.watchlistOnly = true;
        updateWatchlistFilterUI();
        render();
        return;
      }

      if (state.selectedCategory !== "all" || state.watchlistOnly) {
        state.selectedCategory = "all";
        state.watchlistOnly = false;
        updateWatchlistFilterUI();
        render();
      }
    });

    setInterval(refreshRelativeTimes, 30000);
  }

  function setAuthError(message) {
    if (!dom.authErrorMsg) return;
    if (message) {
      dom.authErrorMsg.textContent = message;
      dom.authErrorMsg.classList.remove("hidden");
    } else {
      dom.authErrorMsg.textContent = "";
      dom.authErrorMsg.classList.add("hidden");
    }
  }

  function setSyncStatus(text, isError = false) {
    if (!dom.syncStatusBadge) return;
    dom.syncStatusBadge.textContent = text;
    dom.syncStatusBadge.classList.toggle("is-error", isError);
  }

  async function initFirebase() {
    if (state.fb || !window.FIREBASE_CONFIG) return state.fb;
    try {
      const [appMod, authMod, fsMod] = await Promise.all([
        import("https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js"),
        import("https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js"),
        import("https://www.gstatic.com/firebasejs/10.14.1/firebase-firestore.js"),
      ]);
      const app = appMod.initializeApp(window.FIREBASE_CONFIG);
      const auth = authMod.getAuth(app);
      const db = fsMod.getFirestore(app);
      state.fb = { auth, db, authMod, fsMod };

      authMod.onAuthStateChanged(auth, async (user) => {
        state.currentUser = user || null;
        setAuthError("");
        updateAuthUI(user);
        if (user) {
          await mergeLocalAndCloudData(user);
        }
      });
      return state.fb;
    } catch {
      setAuthError("تعذّر تحميل خدمة Firebase. يعمل التطبيق في الوضع المحلي.");
      return null;
    }
  }

  function updateAuthUI(user) {
    if (user) {
      dom.authLoginBtn.classList.add("hidden");
      dom.authUserChip.classList.remove("hidden");
      dom.authUserName.textContent = user.displayName || user.email || "مستخدم";
      if (user.photoURL) {
        dom.authUserAvatar.src = sanitizeHttpUrl(user.photoURL);
        dom.authUserAvatar.classList.remove("hidden");
      } else {
        dom.authUserAvatar.classList.add("hidden");
      }
    } else {
      dom.authLoginBtn.classList.remove("hidden");
      dom.authUserChip.classList.add("hidden");
    }
  }

  async function mergeLocalAndCloudData(user) {
    if (!state.fb || !user) return;
    setSyncStatus("جاري المزامنة...");
    try {
      const { db, fsMod } = state.fb;
      const userRef = fsMod.doc(db, "users", user.uid);
      const snap = await fsMod.getDoc(userRef);
      const cloudData = snap.exists() ? snap.data() : {};

      const cloudBookmarks = Array.isArray(cloudData.bookmarks) ? cloudData.bookmarks : [];
      const mergedMap = new Map();
      for (const b of [...state.bookmarks, ...cloudBookmarks]) {
        if (b && b.id && !mergedMap.has(b.id)) {
          mergedMap.set(b.id, toBookmarkRecord(b));
        }
      }
      state.bookmarks = Array.from(mergedMap.values());

      const cloudWatchlist = Array.isArray(cloudData.watchlist) ? cloudData.watchlist : [];
      const kwSet = new Set(
        [...state.watchlist, ...cloudWatchlist].map((k) => String(k).trim()).filter(Boolean)
      );
      state.watchlist = Array.from(kwSet);

      saveBookmarks();
      saveWatchlist();
      renderWatchlistTags();
      render();

      await fsMod.setDoc(
        userRef,
        {
          bookmarks: state.bookmarks,
          watchlist: state.watchlist,
          updatedAt: new Date().toISOString(),
        },
        { merge: true }
      );
      setSyncStatus("متزامن مع السحابة");
    } catch {
      setSyncStatus("تعذرت المزامنة (محفوظ محلياً)", true);
    }
  }

  async function syncUserDataToFirestore() {
    if (!state.fb || !state.currentUser) return;
    setSyncStatus("جاري المزامنة...");
    try {
      const { db, fsMod } = state.fb;
      const userRef = fsMod.doc(db, "users", state.currentUser.uid);
      await fsMod.setDoc(
        userRef,
        {
          bookmarks: state.bookmarks,
          watchlist: state.watchlist,
          updatedAt: new Date().toISOString(),
        },
        { merge: true }
      );
      setSyncStatus("متزامن مع السحابة");
    } catch {
      setSyncStatus("تعذرت المزامنة (محفوظ محلياً)", true);
    }
  }

  async function handleGoogleSignIn() {
    setAuthError("");
    const fb = await initFirebase();
    if (!fb) {
      setAuthError("تعذّر الاتصال بخدمة تسجيل الدخول حالياً.");
      return;
    }
    try {
      const provider = new fb.authMod.GoogleAuthProvider();
      await fb.authMod.signInWithPopup(fb.auth, provider);
    } catch (err) {
      const code = err && err.code ? String(err.code) : "";
      if (code === "auth/popup-closed-by-user") return;
      if (code === "auth/popup-blocked") {
        setAuthError("المتصفح منع النافذة المنبثقة. يرجى السماح بالنوافذ المنبثقة ثم المحاولة مجدداً.");
      } else {
        setAuthError("فشل تسجيل الدخول بغوغل. يرجى المحاولة لاحقاً.");
      }
    }
  }

  async function handleGoogleSignOut() {
    if (!state.fb) return;
    setAuthError("");
    try {
      await state.fb.authMod.signOut(state.fb.auth);
    } catch {
      setAuthError("تعذّر تسجيل الخروج. حاول مرة أخرى.");
    }
  }

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    });
  }

  applyTheme(state.theme);
  renderWatchlistTags();
  updateWatchlistFilterUI();
  initNSFW();
  function initNSFW() {
    try {
      const saved = localStorage.getItem("anime_news_show_nsfw");
      if (saved !== null) {
        state.showNSFW = saved === "true";
      }
    } catch {
      state.showNSFW = false;
    }
    dom.nsfwToggle.setAttribute("aria-pressed", String(state.showNSFW));
    const isOriginal = state.globalLang === "original";
    dom.nsfwLabel.textContent = state.showNSFW
      ? (isOriginal ? "Show" : "إظهار")
      : (isOriginal ? "Hide" : "إخفاء");

    dom.nsfwToggle.addEventListener("click", () => {
      state.showNSFW = !state.showNSFW;
      localStorage.setItem("anime_news_show_nsfw", String(state.showNSFW));
      dom.nsfwToggle.setAttribute("aria-pressed", String(state.showNSFW));
      const isOriginalNow = state.globalLang === "original";
      dom.nsfwLabel.textContent = state.showNSFW
        ? (isOriginalNow ? "Show" : "إظهار")
        : (isOriginalNow ? "Hide" : "إخفاء");
      state.visibleCount = PAGE_SIZE;
      render();
    });
  }

  bindEvents();
  initFirebase();
  loadNews();
})();
