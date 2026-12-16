(() => {
  'use strict';

  const STORAGE_KEYS = {
    lang: 'otaku_pulse_lang',
    theme: 'otaku_pulse_theme',
    nsfw: 'otaku_pulse_nsfw',
  };

  const PAGE_SIZE = 24;
  const SUMMARY_LIMIT = 140;
  const CATEGORIES = ['all', 'anime', 'manga', 'manhwa', 'donghua', 'novel'];

  const CATEGORY_LABELS = {
    anime: { ar: 'أنمي', en: 'Anime' },
    manga: { ar: 'مانغا', en: 'Manga' },
    manhwa: { ar: 'مانهوا', en: 'Manhwa' },
    donghua: { ar: 'دونغهوا', en: 'Donghua' },
    novel: { ar: 'روايات', en: 'Novels' },
  };

  const GENRE_LABELS = {
    'Action': { ar: 'أكشن', en: 'Action' },
    'Romance': { ar: 'رومانسي', en: 'Romance' },
    'Fantasy': { ar: 'فانتازيا', en: 'Fantasy' },
    'Mystery': { ar: 'غموض', en: 'Mystery' },
    'Drama': { ar: 'دراما', en: 'Drama' },
    'Adventure': { ar: 'مغامرة', en: 'Adventure' },
    'Sci-Fi': { ar: 'خيال علمي', en: 'Sci-Fi' },
    'Comedy': { ar: 'كوميديا', en: 'Comedy' },
    'Horror': { ar: 'رعب', en: 'Horror' },
    'Slice of Life': { ar: 'شريحة من الحياة', en: 'Slice of Life' },
    'Supernatural': { ar: 'خارق للطبيعة', en: 'Supernatural' },
    'Psychological': { ar: 'نفسي', en: 'Psychological' },
    'Sports': { ar: 'رياضة', en: 'Sports' },
    'Isekai': { ar: 'إيسيكاي', en: 'Isekai' },
  };

  const I18N = {
    ar: {
      skip_to_content: 'تخطي إلى المحتوى',
      last_updated: 'آخر تحديث',
      syncing_fast: 'جاري تحميل الموجز السريع...',
      syncing_bg: 'جاري مزامنة الموجز الكامل...',
      sync_complete: 'الموجز محدث',
      sync_error: 'تعذر تحديث الموجز',
      search_label: 'ابحث في الأخبار',
      search_placeholder: 'ابحث عن أنمي، مانغا، استوديو...',
      clear_search: 'مسح البحث',
      close_search: 'إغلاق',
      filters_aria: 'تصفية الأخبار',
      categories_aria: 'التصنيفات الرئيسية',
      genres_aria: 'تصفية حسب النوع',
      reset_filters: 'إعادة ضبط',
      archive_prompt: 'تم البحث في الأرشيف الشهري لعرض نتائج أقدم.',
      archive_searching: 'جاري البحث في الأرشيف الشهري...',
      archive_loaded: 'تم تحميل نتائج إضافية من الأرشيف الشهري',
      search_archive: 'تحميل نتائج الأرشيف',
      empty_title: 'لا توجد نتائج مطابقة',
      empty_desc: 'جرّب تعديل كلمات البحث أو إزالة بعض الفلاتر لعرض المزيد من الأخبار.',
      load_more: 'تحميل المزيد',
      settings_title: 'الإعدادات',
      close_settings: 'إغلاق الإعدادات',
      setting_language: 'اللغة',
      setting_theme: 'المظهر',
      theme_auto: 'تلقائي',
      theme_dark: 'داكن',
      theme_light: 'فاتح',
      setting_nsfw: 'محتوى +18',
      nsfw_blur: 'طمس المحتوى للبالغين (Blur 18+)',
      nsfw_show: 'إظهار الكل (Show All)',
      setting_stats: 'إحصائيات التغذية المباشرة',
      stat_loaded: 'الأخبار المحملة',
      stat_months: 'أشهر الأرشيف',
      stat_sync: 'آخر مزامنة',
      close_modal: 'إغلاق المقال',
      read_original: 'قراءة الخبر من المصدر',
      brand_full: 'نبض الأوتاكو — Otaku Pulse',
      footer_tagline: 'أخبار الأنمي والمانغا والمانهوا لحظة بلحظة',
      footer_note: 'جميع الحقوق محفوظة لمصادر الأخبار الأصلية',
      read_more: 'اضغط لعرض المزيد',
      show_less: 'عرض أقل',
      full_article: 'قراءة الخبر الكامل',
      nsfw_badge: '+18 محتوى للبالغين',
      nsfw_tap: 'اضغط للإظهار',
      no_summary: 'لا يتوفر ملخص إضافي لهذا الخبر.',
    },
    en: {
      skip_to_content: 'Skip to content',
      last_updated: 'Last Updated',
      syncing_fast: 'Loading fast feed...',
      syncing_bg: 'Syncing full feed...',
      sync_complete: 'Feed synced',
      sync_error: 'Sync failed',
      search_label: 'Search news',
      search_placeholder: 'Search anime, manga, studio...',
      clear_search: 'Clear search',
      close_search: 'Close',
      filters_aria: 'Filter news',
      categories_aria: 'Primary categories',
      genres_aria: 'Filter by genre',
      reset_filters: 'Reset Filters',
      archive_prompt: 'Searched monthly archive for older matching stories.',
      archive_searching: 'Searching monthly archive...',
      archive_loaded: 'Loaded additional matches from monthly archive',
      search_archive: 'Load Archive Results',
      empty_title: 'No matching articles',
      empty_desc: 'Try adjusting your search query or clearing active filters.',
      load_more: 'Load More',
      settings_title: 'Settings',
      close_settings: 'Close settings',
      setting_language: 'Language',
      setting_theme: 'Theme',
      theme_auto: 'System Auto',
      theme_dark: 'Dark',
      theme_light: 'Light',
      setting_nsfw: '18+ Content Filter',
      nsfw_blur: 'Blur 18+',
      nsfw_show: 'Show All',
      setting_stats: 'Live Feed Stats',
      stat_loaded: 'Loaded Articles',
      stat_months: 'Archived Months',
      stat_sync: 'Last Feed Sync',
      close_modal: 'Close article',
      read_original: 'Read Original Source',
      brand_full: 'Otaku Pulse — نبض الأوتاكو',
      footer_tagline: 'Real-time anime, manga, manhwa, donghua & novel news',
      footer_note: 'All rights reserved to original news sources',
      read_more: 'Read more',
      show_less: 'Show less',
      full_article: 'Full Article',
      nsfw_badge: '18+ Mature',
      nsfw_tap: 'Tap to reveal',
      no_summary: 'No additional summary available for this article.',
    },
  };

  const state = {
    lang: readStorage(STORAGE_KEYS.lang, 'ar', ['ar', 'en']),
    themeMode: readStorage(STORAGE_KEYS.theme, 'auto', ['auto', 'dark', 'light']),
    nsfwMode: readStorage(STORAGE_KEYS.nsfw, 'blur', ['blur', 'show']),
    category: 'all',
    genres: new Set(),
    query: '',
    visibleCount: PAGE_SIZE,
    articles: [],
    articleMap: new Map(),
    lastUpdated: null,
    archiveIndex: null,
    archiveIndexPromise: null,
    loadedMonths: new Set(),
    pendingArchiveMonths: [],
    archiveBannerMessage: '',
    expandedIds: new Set(),
    revealedNsfwIds: new Set(),
  };

  const dom = {};
  const systemDarkQuery = window.matchMedia('(prefers-color-scheme: dark)');

  function readStorage(key, fallback, allowed) {
    try {
      const value = localStorage.getItem(key);
      return allowed.includes(value) ? value : fallback;
    } catch {
      return fallback;
    }
  }

  function writeStorage(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {
      // Ignore storage quota or private browsing errors
    }
  }

  function t(key) {
    return (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
  }

  function cacheDom() {
    dom.html = document.documentElement;
    dom.body = document.body;
    dom.themeMeta = document.querySelector('meta[name="theme-color"]');

    dom.searchToggle = document.getElementById('search-toggle');
    dom.searchPanel = document.getElementById('search-panel');
    dom.searchInput = document.getElementById('search-input');
    dom.searchClear = document.getElementById('search-clear');
    dom.searchClose = document.getElementById('search-close');

    dom.settingsToggle = document.getElementById('settings-toggle');
    dom.settingsModal = document.getElementById('settingsModal');
    dom.settingsClose = document.getElementById('settings-close');

    dom.lastUpdatedTime = document.getElementById('last-updated-time');
    dom.feedSyncState = document.getElementById('feed-sync-state');

    dom.categoryTabs = document.getElementById('category-tabs');
    dom.genrePills = document.getElementById('genre-pills');
    dom.resetFilters = document.getElementById('reset-filters');

    dom.archiveBanner = document.getElementById('archive-banner');
    dom.archiveBannerText = document.getElementById('archive-banner-text');
    dom.archiveSearchBtn = document.getElementById('archive-search-btn');

    dom.skeletonGrid = document.getElementById('skeleton-grid');
    dom.newsGrid = document.getElementById('news-grid');
    dom.emptyState = document.getElementById('empty-state');
    dom.emptyResetBtn = document.getElementById('empty-reset-btn');
    dom.paginationWrap = document.getElementById('pagination-wrap');
    dom.loadMoreBtn = document.getElementById('load-more-btn');
    dom.loadMoreCount = document.getElementById('load-more-count');

    dom.articleModal = document.getElementById('article-modal');
    dom.modalClose = document.getElementById('modal-close');
    dom.modalSource = document.getElementById('modal-source');
    dom.modalTime = document.getElementById('modal-time');
    dom.modalPosterWrap = document.getElementById('modal-poster-wrap');
    dom.modalPoster = document.getElementById('modal-poster');
    dom.modalTitle = document.getElementById('modal-title');
    dom.modalTags = document.getElementById('modal-tags');
    dom.modalSummary = document.getElementById('modal-summary');
    dom.modalExternalLink = document.getElementById('modal-external-link');

    dom.statLoadedCount = document.getElementById('stat-loaded-count');
    dom.statArchiveMonths = document.getElementById('stat-archive-months');
    dom.statLastSync = document.getElementById('stat-last-sync');
  }

  function applyTheme() {
    const resolved = state.themeMode === 'auto'
      ? (systemDarkQuery.matches ? 'dark' : 'light')
      : state.themeMode;

    dom.html.setAttribute('data-theme', resolved);
    dom.html.setAttribute('data-theme-mode', state.themeMode);

    if (dom.themeMeta) {
      dom.themeMeta.setAttribute('content', resolved === 'dark' ? '#0B0D12' : '#F8F9FA');
    }

    document.querySelectorAll('[data-setting-theme]').forEach((btn) => {
      const active = btn.dataset.settingTheme === state.themeMode;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function applyNsfw() {
    const isBlur = state.nsfwMode === 'blur';
    dom.body.setAttribute('data-nsfw-blur', isBlur ? 'on' : 'off');

    document.querySelectorAll('[data-setting-nsfw]').forEach((btn) => {
      const active = btn.dataset.settingNsfw === state.nsfwMode;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function applyLanguage() {
    dom.html.lang = state.lang;
    dom.html.dir = state.lang === 'ar' ? 'rtl' : 'ltr';

    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.dataset.i18n;
      if (key) el.textContent = t(key);
    });

    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      const key = el.dataset.i18nPlaceholder;
      if (key) el.setAttribute('placeholder', t(key));
    });

    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      const key = el.dataset.i18nAria;
      if (key) el.setAttribute('aria-label', t(key));
    });

    document.querySelectorAll('[data-ar][data-en]').forEach((el) => {
      el.textContent = state.lang === 'ar' ? el.dataset.ar : el.dataset.en;
    });

    document.querySelectorAll('[data-setting-lang]').forEach((btn) => {
      const active = btn.dataset.settingLang === state.lang;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });

    updateLastUpdatedUI();
    updateStatsUI();
  }

  function formatRelativeTime(isoString) {
    if (!isoString) return '';
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return '';

    const diffMs = Date.now() - date.getTime();
    const diffMin = Math.max(1, Math.floor(diffMs / 60000));
    const diffHours = Math.floor(diffMin / 60);
    const diffDays = Math.floor(diffHours / 24);

    if (state.lang === 'ar') {
      if (diffMin < 60) {
        if (diffMin === 1) return 'منذ دقيقة';
        if (diffMin === 2) return 'منذ دقيقتين';
        if (diffMin <= 10) return `منذ ${diffMin} دقائق`;
        return `منذ ${diffMin} دقيقة`;
      }
      if (diffHours < 24) {
        if (diffHours === 1) return 'منذ ساعة';
        if (diffHours === 2) return 'منذ ساعتين';
        if (diffHours <= 10) return `منذ ${diffHours} ساعات`;
        return `منذ ${diffHours} ساعة`;
      }
      if (diffDays < 30) {
        if (diffDays === 1) return 'منذ يوم';
        if (diffDays === 2) return 'منذ يومين';
        if (diffDays <= 10) return `منذ ${diffDays} أيام`;
        return `منذ ${diffDays} يومًا`;
      }
      return date.toLocaleDateString('ar-EG', { year: 'numeric', month: 'short', day: 'numeric' });
    }

    if (diffMin < 60) return `${diffMin}m ago`;
    if (diffHours < 24) return `${diffHours}h ago`;
    if (diffDays < 30) return `${diffDays}d ago`;
    return date.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
  }

  function formatAbsoluteTime(isoString) {
    if (!isoString) return '--';
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return '--';
    const locale = state.lang === 'ar' ? 'ar-EG' : 'en-US';
    return date.toLocaleString(locale, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function updateLastUpdatedUI() {
    if (!state.lastUpdated) return;
    dom.lastUpdatedTime.setAttribute('datetime', state.lastUpdated);
    dom.lastUpdatedTime.textContent = formatRelativeTime(state.lastUpdated) || formatAbsoluteTime(state.lastUpdated);
  }

  function updateStatsUI() {
    if (dom.statLoadedCount) {
      dom.statLoadedCount.textContent = String(state.articles.length);
    }
    if (dom.statArchiveMonths) {
      const monthsCount = state.archiveIndex && Array.isArray(state.archiveIndex.months)
        ? state.archiveIndex.months.length
        : '--';
      dom.statArchiveMonths.textContent = String(monthsCount);
    }
    if (dom.statLastSync) {
      dom.statLastSync.textContent = formatAbsoluteTime(state.lastUpdated);
    }
  }

  function mergeArticles(incoming) {
    if (!Array.isArray(incoming) || incoming.length === 0) return false;
    let changed = false;

    for (const item of incoming) {
      if (!item || !item.id) continue;
      if (!state.articleMap.has(item.id)) {
        state.articleMap.set(item.id, item);
        changed = true;
      } else {
        const existing = state.articleMap.get(item.id);
        if (!existing.summary && item.summary) {
          state.articleMap.set(item.id, item);
          changed = true;
        }
      }
    }

    if (changed) {
      state.articles = Array.from(state.articleMap.values()).sort((a, b) => {
        return new Date(b.published_at || 0).getTime() - new Date(a.published_at || 0).getTime();
      });
    }

    return changed;
  }

  function updateCategoryCounts() {
    const counts = { all: state.articles.length, anime: 0, manga: 0, manhwa: 0, donghua: 0, novel: 0 };

    for (const article of state.articles) {
      const cat = article.category;
      if (cat && Object.prototype.hasOwnProperty.call(counts, cat)) {
        counts[cat] += 1;
      }
    }

    for (const cat of CATEGORIES) {
      const el = document.getElementById(`count-${cat}`);
      if (el) el.textContent = String(counts[cat]);
    }
  }

  function getArticleTitle(article) {
    if (state.lang === 'ar') return article.title_ar || article.title || '';
    return article.title || article.title_ar || '';
  }

  function getArticleSummary(article) {
    if (state.lang === 'ar') return article.summary_ar || article.summary || '';
    return article.summary || article.summary_ar || '';
  }

  function getCategoryLabel(category) {
    const entry = CATEGORY_LABELS[category];
    if (!entry) return category || '';
    return state.lang === 'ar' ? entry.ar : entry.en;
  }

  function getGenreLabel(genre) {
    const entry = GENRE_LABELS[genre];
    if (!entry) return genre;
    return state.lang === 'ar' ? entry.ar : entry.en;
  }

  function matchesQuery(article, q) {
    if (!q) return true;
    const haystack = [
      article.title,
      article.title_ar,
      article.summary,
      article.summary_ar,
      article.source,
      article.category,
      Array.isArray(article.genres) ? article.genres.join(' ') : '',
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();

    return haystack.includes(q);
  }

  function getFilteredArticles() {
    const q = state.query.trim().toLowerCase();
    return state.articles.filter((article) => {
      if (state.category !== 'all' && article.category !== state.category) {
        return false;
      }
      if (state.genres.size > 0) {
        const articleGenres = Array.isArray(article.genres) ? article.genres : [];
        for (const g of state.genres) {
          if (!articleGenres.includes(g)) return false;
        }
      }
      if (q && !matchesQuery(article, q)) {
        return false;
      }
      return true;
    });
  }

  function updateResetButtonVisibility() {
    const hasFilters = state.category !== 'all' || state.genres.size > 0 || state.query.trim() !== '';
    dom.resetFilters.hidden = !hasFilters;
  }

  function createNewsCard(article) {
    const card = document.createElement('article');
    card.className = 'news-card';
    card.dataset.id = article.id;

    const isNsfw = Boolean(article.is_adult);
    if (isNsfw) {
      card.classList.add('is-nsfw');
      if (state.revealedNsfwIds.has(article.id)) {
        card.classList.add('is-revealed');
      }
    }

    // Poster 16:10
    const poster = document.createElement('div');
    poster.className = 'card-poster';

    const img = document.createElement('img');
    img.loading = 'lazy';
    img.decoding = 'async';
    img.alt = getArticleTitle(article);
    if (article.image) {
      img.src = article.image;
    } else {
      poster.classList.add('is-img-error');
    }
    img.addEventListener('error', () => {
      poster.classList.add('is-img-error');
    });

    const fallbackLabel = document.createElement('span');
    fallbackLabel.className = 'card-poster-fallback-label';
    fallbackLabel.textContent = getCategoryLabel(article.category) || 'OTAKU PULSE';

    poster.append(img, fallbackLabel);

    if (isNsfw) {
      const overlay = document.createElement('button');
      overlay.type = 'button';
      overlay.className = 'nsfw-overlay';
      overlay.setAttribute('aria-label', `${t('nsfw_badge')} - ${t('nsfw_tap')}`);

      const pill = document.createElement('span');
      pill.className = 'nsfw-pill';
      pill.textContent = t('nsfw_badge');

      const hint = document.createElement('span');
      hint.className = 'nsfw-tap-hint';
      hint.textContent = t('nsfw_tap');

      overlay.append(pill, hint);
      overlay.addEventListener('click', (e) => {
        e.stopPropagation();
        state.revealedNsfwIds.add(article.id);
        card.classList.add('is-revealed');
      });
      poster.appendChild(overlay);
    }

    // Card Body
    const body = document.createElement('div');
    body.className = 'card-body';

    const meta = document.createElement('div');
    meta.className = 'card-meta';

    const catBadge = document.createElement('span');
    catBadge.className = 'card-category';
    catBadge.textContent = getCategoryLabel(article.category);

    const timeEl = document.createElement('time');
    timeEl.className = 'card-time';
    timeEl.dateTime = article.published_at || '';
    timeEl.textContent = formatRelativeTime(article.published_at);

    meta.append(catBadge, timeEl);

    const titleEl = document.createElement('h3');
    titleEl.className = 'card-title';
    titleEl.textContent = getArticleTitle(article);

    // Expandable Summary
    const fullSummary = getArticleSummary(article).trim();
    const excerptWrap = document.createElement('div');
    excerptWrap.className = 'card-excerpt-wrap';

    const excerptEl = document.createElement('p');
    excerptEl.className = 'card-excerpt';

    const isLong = fullSummary.length > SUMMARY_LIMIT;
    const isExpanded = state.expandedIds.has(article.id);
    const shortSummary = isLong
      ? `${fullSummary.slice(0, SUMMARY_LIMIT).trimEnd()}...`
      : fullSummary;

    excerptEl.textContent = isExpanded || !isLong ? fullSummary : shortSummary;
    excerptWrap.appendChild(excerptEl);

    if (isLong) {
      const expandBtn = document.createElement('button');
      expandBtn.type = 'button';
      expandBtn.className = 'card-expand-btn';
      expandBtn.setAttribute('aria-expanded', String(isExpanded));
      expandBtn.textContent = isExpanded ? t('show_less') : t('read_more');

      expandBtn.addEventListener('click', () => {
        const nowExpanded = !state.expandedIds.has(article.id);
        if (nowExpanded) {
          state.expandedIds.add(article.id);
        } else {
          state.expandedIds.delete(article.id);
        }
        excerptEl.textContent = nowExpanded ? fullSummary : shortSummary;
        expandBtn.textContent = nowExpanded ? t('show_less') : t('read_more');
        expandBtn.setAttribute('aria-expanded', String(nowExpanded));
      });

      excerptWrap.appendChild(expandBtn);
    }

    // Footer: Source + Full Article button
    const footer = document.createElement('div');
    footer.className = 'card-footer';

    const sourceEl = document.createElement('span');
    sourceEl.className = 'card-source';
    sourceEl.textContent = article.source || '';

    const readBtn = document.createElement('button');
    readBtn.type = 'button';
    readBtn.className = 'card-read-btn';
    readBtn.textContent = t('full_article');
    readBtn.addEventListener('click', () => openArticleModal(article));

    footer.append(sourceEl, readBtn);

    body.append(meta, titleEl, excerptWrap, footer);
    card.append(poster, body);
    return card;
  }

  function render() {
    updateResetButtonVisibility();

    const filtered = getFilteredArticles();
    const total = filtered.length;
    const toShow = filtered.slice(0, state.visibleCount);

    dom.skeletonGrid.hidden = true;

    if (total === 0) {
      dom.newsGrid.hidden = true;
      dom.newsGrid.innerHTML = '';
      dom.emptyState.hidden = false;
      dom.paginationWrap.hidden = true;
      return;
    }

    dom.emptyState.hidden = true;
    dom.newsGrid.hidden = false;

    const fragment = document.createDocumentFragment();
    for (const article of toShow) {
      fragment.appendChild(createNewsCard(article));
    }
    dom.newsGrid.replaceChildren(fragment);

    if (total > state.visibleCount) {
      dom.paginationWrap.hidden = false;
      dom.loadMoreCount.textContent = `(${toShow.length} / ${total})`;
    } else {
      dom.paginationWrap.hidden = true;
    }
  }

  function openArticleModal(article) {
    dom.modalSource.textContent = article.source || getCategoryLabel(article.category);
    dom.modalTime.dateTime = article.published_at || '';
    dom.modalTime.textContent = formatAbsoluteTime(article.published_at);
    dom.modalTitle.textContent = getArticleTitle(article);

    if (article.image) {
      dom.modalPosterWrap.hidden = false;
      dom.modalPoster.src = article.image;
      dom.modalPoster.alt = getArticleTitle(article);
      dom.modalPoster.onerror = () => {
        dom.modalPosterWrap.hidden = true;
      };
    } else {
      dom.modalPosterWrap.hidden = true;
      dom.modalPoster.src = '';
    }

    // Tags: Category + localized Genres
    const tagsFrag = document.createDocumentFragment();
    if (article.category) {
      const catTag = document.createElement('span');
      catTag.className = 'modal-tag';
      catTag.textContent = getCategoryLabel(article.category);
      tagsFrag.appendChild(catTag);
    }
    if (Array.isArray(article.genres)) {
      for (const genre of article.genres) {
        const tag = document.createElement('span');
        tag.className = 'modal-tag';
        tag.textContent = getGenreLabel(genre);
        tagsFrag.appendChild(tag);
      }
    }
    dom.modalTags.replaceChildren(tagsFrag);

    const summaryText = getArticleSummary(article).trim() || t('no_summary');
    const summaryParagraphs = summaryText.split(/\n+/).filter(Boolean);
    const pFrag = document.createDocumentFragment();
    for (const para of summaryParagraphs) {
      const p = document.createElement('p');
      p.textContent = para;
      pFrag.appendChild(p);
    }
    dom.modalSummary.replaceChildren(pFrag);

    if (article.url) {
      dom.modalExternalLink.href = article.url;
      dom.modalExternalLink.hidden = false;
    } else {
      dom.modalExternalLink.hidden = true;
    }

    if (typeof dom.articleModal.showModal === 'function') {
      dom.articleModal.showModal();
    } else {
      dom.articleModal.setAttribute('open', '');
    }
  }

  function closeModal(dialog) {
    if (!dialog) return;
    if (typeof dialog.close === 'function' && dialog.open) {
      dialog.close();
    } else {
      dialog.removeAttribute('open');
    }
  }

  async function ensureArchiveIndex() {
    if (state.archiveIndex) return state.archiveIndex;
    if (state.archiveIndexPromise) return state.archiveIndexPromise;

    state.archiveIndexPromise = fetch('data/archive-index.json')
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => {
        state.archiveIndex = data;
        updateStatsUI();
        return data;
      })
      .catch(() => null);

    return state.archiveIndexPromise;
  }

  async function searchArchiveOnDemand(rawQuery) {
    const q = rawQuery.trim().toLowerCase();
    if (!q) {
      dom.archiveBanner.hidden = true;
      return;
    }

    dom.archiveBanner.hidden = false;
    dom.archiveSearchBtn.hidden = true;
    dom.archiveBannerText.textContent = t('archive_searching');

    const index = await ensureArchiveIndex();
    if (!index || !Array.isArray(index.articles)) {
      dom.archiveBanner.hidden = true;
      return;
    }

    // Re-check if query changed while awaiting
    if (state.query.trim().toLowerCase() !== q) return;

    const matchingMonths = new Set();
    for (const entry of index.articles) {
      if (!entry || !entry.month) continue;
      if (state.loadedMonths.has(entry.month)) continue;
      if (state.articleMap.has(entry.id)) continue;

      const text = [
        entry.title,
        entry.title_ar,
        entry.category,
        Array.isArray(entry.genres) ? entry.genres.join(' ') : '',
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();

      if (text.includes(q)) {
        matchingMonths.add(entry.month);
      }
    }

    if (matchingMonths.size === 0) {
      dom.archiveBanner.hidden = true;
      return;
    }

    const monthsToFetch = Array.from(matchingMonths);
    const results = await Promise.allSettled(
      monthsToFetch.map((month) =>
        fetch(`data/archive/${month}.json`).then((res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res.json().then((data) => ({ month, data }));
        })
      )
    );

    if (state.query.trim().toLowerCase() !== q) return;

    let added = false;
    for (const res of results) {
      if (res.status === 'fulfilled' && res.value && res.value.data) {
        state.loadedMonths.add(res.value.month);
        if (mergeArticles(res.value.data.articles)) {
          added = true;
        }
      }
    }

    if (added) {
      updateCategoryCounts();
      updateStatsUI();
      render();
      dom.archiveBanner.hidden = false;
      dom.archiveBannerText.textContent = `${t('archive_loaded')} (${monthsToFetch.join(', ')})`;
    } else {
      dom.archiveBanner.hidden = true;
    }
  }

  function openSearchPanel() {
    dom.searchPanel.hidden = false;
    dom.searchToggle.setAttribute('aria-expanded', 'true');
    requestAnimationFrame(() => {
      dom.searchInput.focus();
    });
  }

  function closeSearchPanel() {
    dom.searchPanel.hidden = true;
    dom.searchToggle.setAttribute('aria-expanded', 'false');
    dom.searchToggle.focus();
  }

  function resetAllFilters() {
    state.category = 'all';
    state.genres.clear();
    state.query = '';
    state.visibleCount = PAGE_SIZE;

    dom.searchInput.value = '';
    dom.searchClear.hidden = true;
    dom.archiveBanner.hidden = true;

    dom.categoryTabs.querySelectorAll('.cat-tab').forEach((tab) => {
      const isAll = tab.dataset.category === 'all';
      tab.classList.toggle('is-active', isAll);
      tab.setAttribute('aria-selected', String(isAll));
    });

    dom.genrePills.querySelectorAll('.genre-pill').forEach((pill) => {
      pill.classList.remove('is-active');
      pill.setAttribute('aria-pressed', 'false');
    });

    render();
  }

  function bindEvents() {
    // Expandable Search Bar
    dom.searchToggle.addEventListener('click', () => {
      if (dom.searchPanel.hidden) {
        openSearchPanel();
      } else {
        closeSearchPanel();
      }
    });

    dom.searchClose.addEventListener('click', closeSearchPanel);

    dom.searchClear.addEventListener('click', () => {
      dom.searchInput.value = '';
      dom.searchClear.hidden = true;
      state.query = '';
      state.visibleCount = PAGE_SIZE;
      dom.archiveBanner.hidden = true;
      render();
      dom.searchInput.focus();
    });

    let searchTimer = null;
    dom.searchInput.addEventListener('input', (e) => {
      const value = e.target.value;
      dom.searchClear.hidden = value.length === 0;

      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.query = value;
        state.visibleCount = PAGE_SIZE;
        render();
        searchArchiveOnDemand(value);
      }, 250);
    });

    // Settings Modal
    dom.settingsToggle.addEventListener('click', () => {
      ensureArchiveIndex();
      updateStatsUI();
      if (typeof dom.settingsModal.showModal === 'function') {
        dom.settingsModal.showModal();
      } else {
        dom.settingsModal.setAttribute('open', '');
      }
    });

    dom.settingsClose.addEventListener('click', () => closeModal(dom.settingsModal));
    dom.modalClose.addEventListener('click', () => closeModal(dom.articleModal));

    // Backdrop tap-to-close for both <dialog> modals
    [dom.settingsModal, dom.articleModal].forEach((dialog) => {
      dialog.addEventListener('click', (e) => {
        if (e.target === dialog) {
          closeModal(dialog);
        }
      });
    });

    // Settings Controls
    document.querySelectorAll('[data-setting-lang]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextLang = btn.dataset.settingLang;
        if (nextLang === state.lang) return;
        state.lang = nextLang;
        writeStorage(STORAGE_KEYS.lang, nextLang);
        applyLanguage();
        render();
      });
    });

    document.querySelectorAll('[data-setting-theme]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextTheme = btn.dataset.settingTheme;
        if (nextTheme === state.themeMode) return;
        state.themeMode = nextTheme;
        writeStorage(STORAGE_KEYS.theme, nextTheme);
        applyTheme();
      });
    });

    document.querySelectorAll('[data-setting-nsfw]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextNsfw = btn.dataset.settingNsfw;
        if (nextNsfw === state.nsfwMode) return;
        state.nsfwMode = nextNsfw;
        writeStorage(STORAGE_KEYS.nsfw, nextNsfw);
        applyNsfw();
      });
    });

    // Live OS theme sync when in Auto mode
    if (typeof systemDarkQuery.addEventListener === 'function') {
      systemDarkQuery.addEventListener('change', () => {
        if (state.themeMode === 'auto') {
          applyTheme();
        }
      });
    }

    // Category Tabs
    dom.categoryTabs.addEventListener('click', (e) => {
      const tab = e.target.closest('.cat-tab');
      if (!tab) return;
      const cat = tab.dataset.category;
      if (!cat || cat === state.category) return;

      state.category = cat;
      state.visibleCount = PAGE_SIZE;

      dom.categoryTabs.querySelectorAll('.cat-tab').forEach((btn) => {
        const active = btn === tab;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-selected', String(active));
      });

      render();
    });

    // Genre Pills
    dom.genrePills.addEventListener('click', (e) => {
      const pill = e.target.closest('.genre-pill');
      if (!pill) return;
      const genre = pill.dataset.genre;
      if (!genre) return;

      if (state.genres.has(genre)) {
        state.genres.delete(genre);
        pill.classList.remove('is-active');
        pill.setAttribute('aria-pressed', 'false');
      } else {
        state.genres.add(genre);
        pill.classList.add('is-active');
        pill.setAttribute('aria-pressed', 'true');
      }

      state.visibleCount = PAGE_SIZE;
      render();
    });

    // Reset Filters
    dom.resetFilters.addEventListener('click', resetAllFilters);
    dom.emptyResetBtn.addEventListener('click', resetAllFilters);

    // Load More Pagination
    dom.loadMoreBtn.addEventListener('click', () => {
      state.visibleCount += PAGE_SIZE;
      render();
    });
  }

  async function loadProgressiveFeed() {
    dom.feedSyncState.textContent = t('syncing_fast');

    // Stage 1: Immediate latest.json render
    try {
      const latestRes = await fetch('data/latest.json');
      if (latestRes.ok) {
        const latestData = await latestRes.json();
        if (latestData.last_updated) {
          state.lastUpdated = latestData.last_updated;
        }
        mergeArticles(latestData.articles);
        updateCategoryCounts();
        updateLastUpdatedUI();
        updateStatsUI();
        render();
      }
    } catch {
      // Proceed to full feed fallback
    }

    // Stage 2: Silent background fetch of feed.json
    dom.feedSyncState.textContent = t('syncing_bg');
    try {
      const feedRes = await fetch('data/feed.json');
      if (!feedRes.ok) throw new Error(`HTTP ${feedRes.status}`);
      const feedData = await feedRes.json();

      if (feedData.last_updated) {
        state.lastUpdated = feedData.last_updated;
      }

      const changed = mergeArticles(feedData.articles);
      updateCategoryCounts();
      updateLastUpdatedUI();
      updateStatsUI();

      if (changed || dom.skeletonGrid.hidden === false) {
        render();
      }

      dom.feedSyncState.textContent = t('sync_complete');
    } catch {
      dom.feedSyncState.textContent = state.articles.length > 0 ? t('sync_complete') : t('sync_error');
      if (state.articles.length === 0) {
        render();
      }
    }
  }

  function init() {
    cacheDom();
    applyTheme();
    applyNsfw();
    applyLanguage();
    bindEvents();
    loadProgressiveFeed();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
