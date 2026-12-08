(() => {
  "use strict";

  const PAGE_SIZE = 24;
  const NEW_THRESHOLD_MS = 3 * 60 * 60 * 1000;
  const READ_STORAGE_KEY = "anime_news_hub_read_ids_v1";
  const BOOKMARKS_STORAGE_KEY = "otaku_bookmarks_v1";
  const WATCHLIST_STORAGE_KEY = "otaku_watchlist_v1";

  const CATEGORY_LABELS = {
    anime: "أنمي",
    manga: "مانغا",
    manhwa: "مانهوا",
  };

  function buildPlaceholderSvg(label, accent, secondary) {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#0b1120"/><stop offset="55%" stop-color="#162032"/><stop offset="100%" stop-color="${secondary}"/></linearGradient></defs><rect width="800" height="450" fill="url(#g)"/><circle cx="680" cy="95" r="120" fill="${accent}" fill-opacity="0.12"/><circle cx="130" cy="370" r="150" fill="${accent}" fill-opacity="0.08"/><rect x="330" y="160" width="140" height="8" rx="4" fill="${accent}" fill-opacity="0.7"/><text x="400" y="235" text-anchor="middle" fill="#e2e8f0" font-family="sans-serif" font-size="42" font-weight="700" letter-spacing="4">${label}</text><text x="400" y="278" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="18" letter-spacing="2">OTAKU NEWS HUB</text></svg>`;
    return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
  }

  const CATEGORY_PLACEHOLDERS = {
    anime: buildPlaceholderSvg("ANIME", "#38bdf8", "#0c4a6e"),
    manga: buildPlaceholderSvg("MANGA", "#a855f7", "#3b0764"),
    manhwa: buildPlaceholderSvg("MANHWA", "#10b981", "#064e3b"),
  };

  const state = {
    articles: [],
    lastUpdated: null,
    selectedCategory: "all",
    selectedSource: "all",
    selectedGenre: "all",
    searchQuery: "",
    watchlistOnly: false,
    globalLang: "ar",
    cardLangOverrides: new Map(),
    visibleCount: PAGE_SIZE,
    readIds: loadReadIds(),
    bookmarks: loadBookmarks(),
    watchlist: loadWatchlist(),
    activeModalArticle: null,
    currentUser: null,
    fb: null,
  };

  const dom = {
    lastUpdated: document.getElementById("last-updated"),
    lastUpdatedText: document.getElementById("last-updated-text"),
    globalLangToggle: document.getElementById("global-lang-toggle"),
    globalLangLabel: document.getElementById("global-lang-label"),
    categoryTabs: document.getElementById("category-tabs"),
    countAll: document.getElementById("count-all"),
    countAnime: document.getElementById("count-anime"),
    countManga: document.getElementById("count-manga"),
    countManhwa: document.getElementById("count-manhwa"),
    countSaved: document.getElementById("count-saved"),
    countWatchlist: document.getElementById("count-watchlist"),
    searchInput: document.getElementById("search-input"),
    sourceFilter: document.getElementById("source-filter"),
    genreFilter: document.getElementById("genre-filter"),
    watchlistToggleBtn: document.getElementById("watchlist-toggle-btn"),
    watchlistDrawer: document.getElementById("watchlist-drawer"),
    watchlistForm: document.getElementById("watchlist-form"),
    watchlistInput: document.getElementById("watchlist-input"),
    watchlistFilterBtn: document.getElementById("watchlist-filter-btn"),
    watchlistTags: document.getElementById("watchlist-tags"),
    authLoginBtn: document.getElementById("auth-login-btn"),
    authUserChip: document.getElementById("auth-user-chip"),
    authUserAvatar: document.getElementById("auth-user-avatar"),
    authUserName: document.getElementById("auth-user-name"),
    authLogoutBtn: document.getElementById("auth-logout-btn"),
    statusBanner: document.getElementById("status-banner"),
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

  function isBookmarked(articleId) {
    return state.bookmarks.some((b) => b.id === articleId);
  }

  function toBookmarkRecord(article) {
    return {
      id: article.id,
      title_ar: article.title_ar || "",
      title_original: article.title_original || "",
      summary_ar: article.summary_ar || "",
      summary_original: article.summary_original || "",
      image: article.image || "",
      url: article.url || "",
      source: article.source || "",
      category: article.category || "anime",
      published_at: article.published_at || "",
      youtube_id: article.youtube_id || null,
      score: article.score ?? null,
      genres: Array.isArray(article.genres) ? article.genres : [],
    };
  }

  function updateBookmarkButtons(articleId) {
    const saved = isBookmarked(articleId);
    const cardBtn = dom.newsGrid.querySelector(
      `[data-article-id="${CSS.escape(articleId)}"] .btn-bookmark`
    );
    if (cardBtn) {
      cardBtn.classList.toggle("is-saved", saved);
      cardBtn.textContent = saved ? "✅ محفوظ" : "🔖 حفظ";
    }
    if (state.activeModalArticle && state.activeModalArticle.id === articleId) {
      dom.modalBookmarkBtn.classList.toggle("is-saved", saved);
      dom.modalBookmarkBtn.textContent = saved ? "✅ محفوظ" : "🔖 حفظ";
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

  function saveReadIds() {
    try {
      const items = Array.from(state.readIds).slice(-500);
      localStorage.setItem(READ_STORAGE_KEY, JSON.stringify(items));
    } catch {
      // Ignore storage quota or privacy mode errors
    }
  }

  function markAsRead(articleId) {
    if (!articleId || state.readIds.has(articleId)) return;
    state.readIds.add(articleId);
    saveReadIds();
    const cardEl = dom.newsGrid.querySelector(`[data-article-id="${CSS.escape(articleId)}"]`);
    if (cardEl) {
      cardEl.classList.add("is-read");
    }
  }

  function formatArabicRelativeTime(isoString) {
    if (!isoString) return "غير معروف";
    const timestamp = Date.parse(isoString);
    if (Number.isNaN(timestamp)) return "غير معروف";

    const diffMs = Date.now() - timestamp;
    if (diffMs < 0) return "الآن";

    const minutes = Math.floor(diffMs / 60000);
    if (minutes < 1) return "الآن";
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

  function getCardLang(articleId) {
    return state.cardLangOverrides.get(articleId) || state.globalLang;
  }

  function getFallbackImage(category) {
    return CATEGORY_PLACEHOLDERS[category] || CATEGORY_PLACEHOLDERS.anime;
  }

  function attachImageFallback(imgEl, category) {
    imgEl.dataset.fallbackApplied = "";
    imgEl.onerror = () => {
      if (imgEl.dataset.fallbackApplied === "1") return;
      imgEl.dataset.fallbackApplied = "1";
      imgEl.src = getFallbackImage(category);
    };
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
    const counts = { all: baseArticles.length, anime: 0, manga: 0, manhwa: 0 };
    for (const article of baseArticles) {
      if (counts[article.category] !== undefined) {
        counts[article.category] += 1;
      }
    }
    dom.countAll.textContent = String(counts.all);
    dom.countAnime.textContent = String(counts.anime);
    dom.countManga.textContent = String(counts.manga);
    dom.countManhwa.textContent = String(counts.manhwa);
    dom.countSaved.textContent = String(state.bookmarks.length);
  }

  function updateLastUpdatedDisplay() {
    if (!state.lastUpdated) {
      dom.lastUpdatedText.textContent = "غير متوفر";
      dom.lastUpdated.title = "";
      return;
    }
    dom.lastUpdatedText.textContent = formatArabicRelativeTime(state.lastUpdated);
    dom.lastUpdated.title = state.lastUpdated;
  }

  function applyCardLanguage(cardEl, article, lang) {
    const titleEl = cardEl.querySelector(".card-title");
    const summaryEl = cardEl.querySelector(".card-summary");
    const toggleBtn = cardEl.querySelector(".btn-card-lang");

    const showOriginal = lang === "original";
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

    toggleBtn.classList.toggle("is-original", showOriginal);
    toggleBtn.textContent = showOriginal ? "عرض بالعربية" : "عربي / الأصل";
  }

  function createArticleCard(article) {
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
    attachImageFallback(img, article.category);
    img.src = article.image || getFallbackImage(article.category);
    media.appendChild(img);

    const badges = document.createElement("div");
    badges.className = "card-badges";

    const categoryPill = document.createElement("span");
    const categoryKey = CATEGORY_LABELS[article.category] ? article.category : "anime";
    categoryPill.className = `category-pill category-${categoryKey}`;
    categoryPill.textContent = CATEGORY_LABELS[categoryKey];
    badges.appendChild(categoryPill);

    if (isNewArticle(article.published_at)) {
      const newBadge = document.createElement("span");
      newBadge.className = "new-badge";
      newBadge.textContent = "جديد";
      badges.appendChild(newBadge);
    }

    if (article.youtube_id) {
      const pvBadge = document.createElement("span");
      pvBadge.className = "pv-badge";
      pvBadge.textContent = "🎬 عرض تشويقي";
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

    const cardLangBtn = document.createElement("button");
    cardLangBtn.type = "button";
    cardLangBtn.className = "btn-card-lang";
    cardLangBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      const current = getCardLang(article.id);
      const next = current === "ar" ? "original" : "ar";
      state.cardLangOverrides.set(article.id, next);
      applyCardLanguage(card, article, next);
    });

    const bookmarkBtn = document.createElement("button");
    bookmarkBtn.type = "button";
    const saved = isBookmarked(article.id);
    bookmarkBtn.className = `btn-bookmark${saved ? " is-saved" : ""}`;
    bookmarkBtn.textContent = saved ? "✅ محفوظ" : "🔖 حفظ";
    bookmarkBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleBookmark(article);
    });

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn-copy-share";
    copyBtn.textContent = "📋 نسخ للنشر";
    copyBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      copySocialPost(article, copyBtn);
    });

    const sourceLink = document.createElement("a");
    sourceLink.className = "card-source-link";
    sourceLink.href = article.url || "#";
    sourceLink.target = "_blank";
    sourceLink.rel = "noopener noreferrer";
    sourceLink.textContent = "المصدر الأصلي ↗";
    sourceLink.addEventListener("click", (event) => {
      event.stopPropagation();
      markAsRead(article.id);
    });

    footer.append(cardLangBtn, bookmarkBtn, copyBtn, sourceLink);
    if (genresWrap) {
      body.append(meta, titleEl, summaryEl, genresWrap, footer);
    } else {
      body.append(meta, titleEl, summaryEl, footer);
    }
    card.append(media, body);

    applyCardLanguage(card, article, getCardLang(article.id));

    card.addEventListener("click", () => openModal(article));
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openModal(article);
      }
    });

    return card;
  }

  function render() {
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

    if (state.selectedCategory === "saved" && state.bookmarks.length === 0) {
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "لا توجد مقالات محفوظة بعد",
        "اضغط على زر (🔖 حفظ) في أي خبر لحفظه هنا والرجوع إليه لاحقاً."
      );
      return;
    }

    if (state.selectedCategory !== "saved" && state.articles.length === 0) {
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "لا توجد أخبار بعد",
        "قاعدة الأخبار فارغة حالياً. شغّل سكربت الجلب أو انتظر التحديث التلقائي القادم."
      );
      return;
    }

    if (filtered.length === 0) {
      dom.newsGrid.replaceChildren();
      dom.paginationWrap.classList.add("hidden");
      showStatusBanner(
        "لا توجد نتائج مطابقة",
        "جرّب تغيير التصنيف أو المصدر أو البحث بكلمات مختلفة."
      );
      return;
    }

    dom.statusBanner.classList.add("hidden");
    const visibleItems = filtered.slice(0, state.visibleCount);
    const fragment = document.createDocumentFragment();
    for (const article of visibleItems) {
      fragment.appendChild(createArticleCard(article));
    }
    dom.newsGrid.replaceChildren(fragment);

    const remaining = filtered.length - visibleItems.length;
    if (remaining > 0) {
      dom.paginationWrap.classList.remove("hidden");
      dom.remainingCount.textContent = `(${remaining})`;
    } else {
      dom.paginationWrap.classList.add("hidden");
    }
  }

  async function copySocialPost(article, btnEl) {
    const title = article.title_ar || article.title_original || "";
    const summary = article.summary_ar || article.summary_original || "";
    const shareUrl = `${window.location.origin}/?news=${encodeURIComponent(article.id)}`;
    const postText = `🔥 ${title}\n\n${summary}\n\n📰 اقرأ التفاصيل والمزيد عبر نبض الأوتاكو:\n${shareUrl}`;
    try {
      await navigator.clipboard.writeText(postText);
      const originalLabel = "📋 نسخ للنشر";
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

  function openModal(article) {
    state.activeModalArticle = article;
    markAsRead(article.id);

    const categoryKey = CATEGORY_LABELS[article.category] ? article.category : "anime";
    dom.modalCategory.className = `category-pill category-${categoryKey}`;
    dom.modalCategory.textContent = CATEGORY_LABELS[categoryKey];

    dom.modalNewBadge.classList.toggle("hidden", !isNewArticle(article.published_at));

    attachImageFallback(dom.modalImage, categoryKey);
    dom.modalImage.src = article.image || getFallbackImage(categoryKey);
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

    if (article.youtube_id) {
      dom.modalVideoFrame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(article.youtube_id)}`;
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

    dom.modalSourceLink.href = article.url || "#";
    updateBookmarkButtons(article.id);

    dom.modal.classList.remove("hidden");
    document.body.style.overflow = "hidden";
    dom.modalClose.focus();
  }

  function closeModal() {
    if (dom.modal.classList.contains("hidden")) return;
    dom.modalVideoFrame.src = "";
    dom.modalVideoWrap.classList.add("hidden");
    state.activeModalArticle = null;
    dom.modal.classList.add("hidden");
    document.body.style.overflow = "";
    if (new URLSearchParams(window.location.search).has("news")) {
      window.history.replaceState({}, "", window.location.pathname);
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
      render();

      const deepLinkId = new URLSearchParams(window.location.search).get("news");
      if (deepLinkId) {
        const targetArticle = state.articles.find((a) => a.id === deepLinkId);
        if (targetArticle) {
          openModal(targetArticle);
        }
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

  function bindEvents() {
    dom.categoryTabs.addEventListener("click", (event) => {
      const btn = event.target.closest(".tab-btn");
      if (!btn) return;
      const category = btn.dataset.category;
      if (!category || category === state.selectedCategory) return;

      state.selectedCategory = category;
      state.visibleCount = PAGE_SIZE;

      for (const tab of dom.categoryTabs.querySelectorAll(".tab-btn")) {
        tab.classList.toggle("active", tab === btn);
      }
      render();
    });

    dom.sourceFilter.addEventListener("change", () => {
      state.selectedSource = dom.sourceFilter.value;
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.genreFilter.addEventListener("change", () => {
      state.selectedGenre = dom.genreFilter.value;
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.modalCopyBtn.addEventListener("click", () => {
      if (state.activeModalArticle) {
        copySocialPost(state.activeModalArticle, dom.modalCopyBtn);
      }
    });

    dom.modalBookmarkBtn.addEventListener("click", () => {
      if (state.activeModalArticle) {
        toggleBookmark(state.activeModalArticle);
      }
    });

    dom.watchlistToggleBtn.addEventListener("click", () => {
      const isOpen = !dom.watchlistDrawer.classList.contains("hidden");
      dom.watchlistDrawer.classList.toggle("hidden", isOpen);
      dom.watchlistToggleBtn.setAttribute("aria-expanded", String(!isOpen));
    });

    dom.watchlistForm.addEventListener("submit", (event) => {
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

    dom.watchlistFilterBtn.addEventListener("click", () => {
      state.watchlistOnly = !state.watchlistOnly;
      dom.watchlistFilterBtn.setAttribute("aria-pressed", String(state.watchlistOnly));
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.authLoginBtn.addEventListener("click", handleGoogleSignIn);
    dom.authLogoutBtn.addEventListener("click", handleGoogleSignOut);

    dom.searchInput.addEventListener("input", () => {
      state.searchQuery = dom.searchInput.value;
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.globalLangToggle.addEventListener("click", () => {
      state.globalLang = state.globalLang === "ar" ? "original" : "ar";
      state.cardLangOverrides.clear();

      const isOriginal = state.globalLang === "original";
      dom.globalLangToggle.setAttribute("aria-pressed", String(isOriginal));
      dom.globalLangLabel.textContent = isOriginal
        ? "عرض الترجمة العربية"
        : "عرض النص الأصلي";

      const renderedCards = dom.newsGrid.querySelectorAll(".news-card");
      const articleMap = new Map(state.articles.map((a) => [a.id, a]));
      for (const cardEl of renderedCards) {
        const article = articleMap.get(cardEl.dataset.articleId);
        if (article) {
          applyCardLanguage(cardEl, article, state.globalLang);
        }
      }
    });

    dom.loadMoreBtn.addEventListener("click", () => {
      state.visibleCount += PAGE_SIZE;
      render();
    });

    dom.modalClose.addEventListener("click", closeModal);
    dom.modalBackdrop.addEventListener("click", closeModal);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeModal();
      }
    });

    setInterval(refreshRelativeTimes, 30000);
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
        updateAuthUI(user);
        if (user) {
          await mergeLocalAndCloudData(user);
        }
      });
      return state.fb;
    } catch {
      return null;
    }
  }

  function updateAuthUI(user) {
    if (user) {
      dom.authLoginBtn.classList.add("hidden");
      dom.authUserChip.classList.remove("hidden");
      dom.authUserName.textContent = user.displayName || user.email || "مستخدم";
      if (user.photoURL) {
        dom.authUserAvatar.src = user.photoURL;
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
      const kwSet = new Set([...state.watchlist, ...cloudWatchlist].map((k) => String(k).trim()).filter(Boolean));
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
    } catch {
      // Ignore Firestore sync errors when offline
    }
  }

  async function syncUserDataToFirestore() {
    if (!state.fb || !state.currentUser) return;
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
    } catch {
      // Ignore Firestore sync errors
    }
  }

  async function handleGoogleSignIn() {
    const fb = await initFirebase();
    if (!fb) return;
    try {
      const provider = new fb.authMod.GoogleAuthProvider();
      await fb.authMod.signInWithPopup(fb.auth, provider);
    } catch {
      // Ignore user-cancelled popup
    }
  }

  async function handleGoogleSignOut() {
    if (!state.fb) return;
    try {
      await state.fb.authMod.signOut(state.fb.auth);
    } catch {
      // Ignore sign-out errors
    }
  }

  renderWatchlistTags();
  bindEvents();
  initFirebase();
  loadNews();
})();
