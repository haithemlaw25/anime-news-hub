(() => {
  "use strict";

  const PAGE_SIZE = 24;
  const NEW_THRESHOLD_MS = 3 * 60 * 60 * 1000;
  const READ_STORAGE_KEY = "anime_news_hub_read_ids_v1";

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
    searchQuery: "",
    globalLang: "ar",
    cardLangOverrides: new Map(),
    visibleCount: PAGE_SIZE,
    readIds: loadReadIds(),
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
    searchInput: document.getElementById("search-input"),
    sourceFilter: document.getElementById("source-filter"),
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
    modalTime: document.getElementById("modal-time"),
    modalTitleAr: document.getElementById("modal-title-ar"),
    modalSummaryAr: document.getElementById("modal-summary-ar"),
    modalTitleOriginal: document.getElementById("modal-title-original"),
    modalSummaryOriginal: document.getElementById("modal-summary-original"),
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

  function getBaseFilteredArticles() {
    const query = state.searchQuery.trim().toLowerCase();
    return state.articles.filter((article) => {
      if (state.selectedSource !== "all" && article.source !== state.selectedSource) {
        return false;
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

    meta.append(sourceBadge, timeText);

    const titleEl = document.createElement("h2");
    titleEl.className = "card-title";

    const summaryEl = document.createElement("p");
    summaryEl.className = "card-summary";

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

    footer.append(cardLangBtn, sourceLink);
    body.append(meta, titleEl, summaryEl, footer);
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

    const filtered =
      state.selectedCategory === "all"
        ? baseFiltered
        : baseFiltered.filter((a) => a.category === state.selectedCategory);

    if (state.articles.length === 0) {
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

  function openModal(article) {
    markAsRead(article.id);

    const categoryKey = CATEGORY_LABELS[article.category] ? article.category : "anime";
    dom.modalCategory.className = `category-pill category-${categoryKey}`;
    dom.modalCategory.textContent = CATEGORY_LABELS[categoryKey];

    dom.modalNewBadge.classList.toggle("hidden", !isNewArticle(article.published_at));

    attachImageFallback(dom.modalImage, categoryKey);
    dom.modalImage.src = article.image || getFallbackImage(categoryKey);
    dom.modalImage.alt = article.title_ar || article.title_original || "صورة الخبر";

    dom.modalSource.textContent = article.source || "مصدر";
    dom.modalTime.textContent = formatArabicRelativeTime(article.published_at);
    dom.modalTime.title = article.published_at || "";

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

    dom.modal.classList.remove("hidden");
    document.body.style.overflow = "hidden";
    dom.modalClose.focus();
  }

  function closeModal() {
    if (dom.modal.classList.contains("hidden")) return;
    dom.modal.classList.add("hidden");
    document.body.style.overflow = "";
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
      const response = await fetch(`./data/news.json?v=${Date.now()}`, {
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
      render();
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

  bindEvents();
  loadNews();
})();
