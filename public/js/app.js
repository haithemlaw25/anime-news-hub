(() => {
  'use strict';

  const STORAGE_KEYS = {
    lang: 'otaku_pulse_lang',
    theme: 'otaku_pulse_theme',
    nsfw: 'otaku_pulse_nsfw',
    bookmarks: 'otaku_bookmarks_v1',
  };

  const PAGE_SIZE = 24;
  const HOME_PREVIEW_COUNT = 4;
  const HOME_SECTION_ORDER = ['anime', 'manhwa', 'manga', 'donghua', 'novel'];
  const CATEGORIES = ['all', 'anime', 'manhwa', 'manga', 'donghua', 'novel'];
  const NOVEL_CATEGORY_ALIASES = new Set(['novel', 'light_novel', 'web_novel']);

  function articleMatchesCategory(article, categorySlug) {
    if (!categorySlug || categorySlug === 'all') return true;
    if (!article) return false;
    const target = String(categorySlug).trim().toLowerCase();
    const primary = String(article.category || '').trim().toLowerCase();
    const list = Array.isArray(article.categories)
      ? article.categories.map((c) => String(c || '').trim().toLowerCase())
      : [];
    if (target === 'novel') {
      return NOVEL_CATEGORY_ALIASES.has(primary) || list.some((c) => NOVEL_CATEGORY_ALIASES.has(c));
    }
    return primary === target || list.includes(target);
  }

  function readCategoryFromUrl() {
    try {
      const slug = (new URLSearchParams(window.location.search).get('category') || '').trim().toLowerCase();
      return HOME_SECTION_ORDER.includes(slug) ? slug : 'all';
    } catch {
      return 'all';
    }
  }

  function buildCategoryUrl(slug) {
    const url = new URL(window.location.href);
    if (!slug || slug === 'all') {
      url.searchParams.delete('category');
    } else {
      url.searchParams.set('category', slug);
    }
    return url.pathname + url.search + url.hash;
  }

  function createCategoryIcon(categorySlug) {
    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('class', 'icon home-section-svg');
    svg.setAttribute('width', '20');
    svg.setAttribute('height', '20');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.85');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');

    const paths = {
      anime: ['M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z', 'm10 9 5 3-5 3V9z'],
      manhwa: ['M6 3h12a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z', 'M8 7h8', 'M8 11h8', 'M8 15h5'],
      manga: ['M2 5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v15a2 2 0 0 0-2-2H4a2 2 0 0 1-2-2V5z', 'M22 5a2 2 0 0 0-2-2h-6a2 2 0 0 0-2 2v15a2 2 0 0 1 2-2h6a2 2 0 0 0 2-2V5z'],
      donghua: ['M12 2 15.09 8.26 22 9.27l-5 4.87L18.18 21 12 17.77 5.82 21 7 14.14 2 9.27l6.91-1.01L12 2z'],
      novel: ['M4 19.5A2.5 2.5 0 0 1 6.5 17H20', 'M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z'],
    };
    const dList = paths[categorySlug] || paths.anime;
    for (const d of dList) {
      const p = document.createElementNS(svgNS, 'path');
      p.setAttribute('d', d);
      svg.appendChild(p);
    }
    return svg;
  }

  function createArrowIcon(dir) {
    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('class', 'icon dir-arrow-icon');
    svg.setAttribute('width', '16');
    svg.setAttribute('height', '16');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    const p = document.createElementNS(svgNS, 'path');
    p.setAttribute('d', dir === 'back' ? 'M19 12H5m7 7-7-7 7-7' : 'm9 18 6-6-6-6');
    svg.appendChild(p);
    return svg;
  }

  function isPlainPrimaryClick(event) {
    return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
  }

  const CATEGORY_LABELS = {
    all: { ar: 'كل الأعمال', en: 'All Works' },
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
    'Ecchi': { ar: 'إيتشي', en: 'Ecchi' },
    'Mahou Shoujo': { ar: 'فتيات سحريات', en: 'Mahou Shoujo' },
    'Mecha': { ar: 'ميكا', en: 'Mecha' },
    'Music': { ar: 'موسيقى', en: 'Music' },
    'Thriller': { ar: 'إثارة', en: 'Thriller' },
    'Shounen': { ar: 'شونين', en: 'Shounen' },
    'Shoujo': { ar: 'شوجو', en: 'Shoujo' },
    'Seinen': { ar: 'سينين', en: 'Seinen' },
    'Josei': { ar: 'جوسي', en: 'Josei' },
  };

  const FILTER_SYNONYMS = {
    'mahou shoujo': 'Mahou Shoujo',
    'mahou shojo': 'Mahou Shoujo',
    'magical girl': 'Mahou Shoujo',
    'magical girls': 'Mahou Shoujo',
    'mecha': 'Mecha',
    'music': 'Music',
    'thriller': 'Thriller',
    'shounen': 'Shounen',
    'shonen': 'Shounen',
    'shoujo': 'Shoujo',
    'shojo': 'Shoujo',
    'seinen': 'Seinen',
    'josei': 'Josei',
    'sci fi': 'Sci-Fi',
    'sci-fi': 'Sci-Fi',
    'slice of life': 'Slice of Life',
  };

  const GENRE_FALLBACK_PATTERNS = {
    'Mahou Shoujo': /\b(?:mahou\s+shoujo|magical\s+girls?|precure|pretty\s+cure|sailor\s+moon|madoka\s+magica|cardcaptor\s+sakura)\b|فتيات\s*سحريات|فتاة\s*سحرية/i,
    'Mecha': /\b(?:mecha|gundam|mobile\s+suit|evangelion|code\s+geass|macross|gurren\s+lagann|giant\s+robot)\b|ميكا/i,
    'Music': /\b(?:music\s+video|music\s+project|anime\s+music|theme\s+song|opening\s+theme|ending\s+theme|soundtrack|original\s+soundtrack|tribute\s+album|concert|idol\s+group)\b|موسيقى|مقطع\s*موسيقي|أغنية\s*الشارة/i,
    'Thriller': /\b(?:thriller|psychological\s+thriller|survival\s+game|mind\s+game|cat-and-mouse)\b|إثارة|تشويق/i,
    'Shounen': /\b(?:shounen|shonen|shonen\s+jump|weekly\s+shonen|black\s+clover|blue\s+box|kagurabachi|sakamoto\s+days|dandadan|jujutsu\s+kaisen|demon\s+slayer|my\s+hero\s+academia|chainsaw\s+man|one\s+piece|bleach|naruto|dragon\s+ball|hunter\s+x\s+hunter|dr\.?\s*stone)\b|شونين/i,
    'Shoujo': /\b(?:shoujo|shojo|fruits\s+basket|kimi\s+ni\s+todoke|skip\s+beat|cardcaptor\s+sakura|sailor\s+moon|ouran\s+high\s+school)\b|شوجو/i,
    'Seinen': /\b(?:seinen|berserk|vinland\s+saga|vagabond|kingdom|dorohedoro|golden\s+kamuy|made\s+in\s+abyss|kaguya-sama|oshi\s+no\s+ko|tokyo\s+ghoul|bocchi\s+the\s+rock|frieren)\b|سينين/i,
    'Josei': /\b(?:josei|chihayafuru|nodame\s+cantabile|paradise\s+kiss|honey\s+and\s+clover|kuragehime|princess\s+jellyfish)\b|جوسي/i,
  };

  function normalizeFilterToken(value) {
    const raw = String(value || '').trim().toLowerCase().replace(/[_]+/g, ' ').replace(/\s+/g, ' ');
    return FILTER_SYNONYMS[raw] || raw;
  }

  function articleMatchesGenreFilter(article, targetFilter) {
    if (!article || !targetFilter || targetFilter === 'all') return true;
    const targetLower = String(targetFilter).trim().toLowerCase();
    const targetCanon = FILTER_SYNONYMS[targetLower] || targetFilter;
    const wi = article.work_info && typeof article.work_info === 'object' ? article.work_info : null;
    const candidates = [
      ...(Array.isArray(article.genres) ? article.genres : []),
      ...(Array.isArray(article.demographics) ? article.demographics : []),
      ...(Array.isArray(article.tags) ? article.tags : []),
      ...(Array.isArray(wi?.genres) ? wi.genres : []),
      ...(Array.isArray(wi?.demographics) ? wi.demographics : []),
      ...(Array.isArray(wi?.tags) ? wi.tags : []),
    ];
    for (const c of candidates) {
      const label = typeof c === 'object' && c ? (c.name || '') : c;
      if (!label) continue;
      const norm = normalizeFilterToken(label);
      if (norm === targetCanon || String(label).trim().toLowerCase() === targetLower) {
        return true;
      }
    }
    const fallbackRe = GENRE_FALLBACK_PATTERNS[targetCanon];
    if (fallbackRe) {
      const text = [
        article.title,
        article.summary,
        article.title_ar,
        article.summary_ar,
        wi?.title_en,
        wi?.title_romaji,
      ].filter(Boolean).join(' ');
      if (fallbackRe.test(text)) return true;
    }
    return false;
  }

  const WORK_STATUS_LABELS = {
    RELEASING: { ar: 'يُعرض حالياً', en: 'Releasing' },
    FINISHED: { ar: 'مكتمل', en: 'Finished' },
    NOT_YET_RELEASED: { ar: 'قادم قريباً', en: 'Not Yet Released' },
    CANCELLED: { ar: 'ملغى', en: 'Cancelled' },
    HIATUS: { ar: 'متوقف مؤقتاً', en: 'Hiatus' },
  };

  const WORK_FORMAT_LABELS = {
    TV: { ar: 'أنمي تلفزيوني', en: 'TV Series' },
    TV_SHORT: { ar: 'مسلسل قصير', en: 'TV Short' },
    MOVIE: { ar: 'فيلم', en: 'Movie' },
    SPECIAL: { ar: 'حلقة خاصة', en: 'Special' },
    OVA: { ar: 'حلقة خاصة', en: 'OVA' },
    ONA: { ar: 'حلقة خاصة', en: 'ONA' },
    MUSIC: { ar: 'موسيقي', en: 'Music' },
    MANGA: { ar: 'مانغا', en: 'Manga' },
    MANHWA: { ar: 'مانهوا', en: 'Manhwa' },
    MANHUA: { ar: 'مانها', en: 'Manhua' },
    NOVEL: { ar: 'رواية خفيفة', en: 'Light Novel' },
    ONE_SHOT: { ar: 'ون شوت', en: 'One-shot' },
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
      toggle_search: 'تبديل البحث السريع',
      theme_toggle: 'تبديل المظهر',
      search_placeholder: 'ابحث عن أنمي، مانغا، استوديو...',
      clear_search: 'مسح البحث',
      close_search: 'إغلاق',
      filters_aria: 'تصفية الأخبار',
      categories_aria: 'التصنيفات الرئيسية',
      genres_aria: 'تصفية حسب النوع',
      sources_aria: 'تصفية حسب المصدر',
      content_kind_aria: 'تصفية حسب نوع المحتوى',
      all_content_kinds: 'كل أنواع المحتوى',
      content_news: 'أخبار',
      content_review: 'مراجعات',
      content_schedule: 'مواعيد وجداول',
      content_tracker: 'متابعة الإصدارات',
      content_merch: 'منتجات وفعاليات',
      content_ranking: 'تصنيفات وترتيبات',
      content_discussion: 'نقاشات',
      related_story_badge: 'خبر مرتبط لنفس العمل',
      all_genres: 'كل التصنيفات',
      all_sources: 'كل المصادر',
      reset_filters: 'إعادة ضبط',
      bookmark_add: 'حفظ الخبر',
      bookmark_remove: 'إزالة من المحفوظات',
      share_article: 'مشاركة الخبر',
      link_copied: 'تم نسخ رابط الخبر',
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
      theme_auto: 'تلقائي',
      setting_nsfw: 'محتوى +18',
      nsfw_hide: 'إخفاء',
      nsfw_blur: 'تغبيش',
      nsfw_show: 'إظهار',
      nsfw_reveal_btn: 'إظهار المحتوى / Reveal',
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
      work_info_title: 'بطاقة العمل الرسمية',
      work_synopsis_title: 'نبذة عن العمل',
      work_format: 'النوع',
      work_episodes: 'الحلقات',
      work_chapters: 'الفصول',
      work_studio: 'الاستوديو',
      work_author: 'المؤلف',
      work_view_anilist: 'عرض في AniList',
      work_view_mal: 'عرض في MyAnimeList',
      work_watch_trailer: 'مشاهدة العرض الدعائي',
      work_play_trailer: 'تشغيل العرض الدعائي',
      work_watch_on_youtube: 'مشاهدة مباشرة على YouTube',
      setting_account: 'الحساب والمزامنة',
      auth_sync_hint: 'سجّل الدخول لمزامنة محفوظاتك سحابياً عبر أجهزتك.',
      google_sign_in: 'تسجيل الدخول بحساب Google',
      sign_out: 'تسجيل الخروج',
      signed_in_toast: 'تم تسجيل الدخول ومزامنة المحفوظات',
      signed_out_toast: 'تم تسجيل الخروج',
      auth_error_toast: 'تعذر تسجيل الدخول، يرجى المحاولة مرة أخرى',
      saved_articles_nav: 'الأخبار المحفوظة',
      saved_page_title: 'الأخبار المحفوظة',
      back_to_feed: 'العودة للرئيسية',
      clear_all_saved: 'مسح الكل',
      saved_search_placeholder: 'ابحث في المحفوظات...',
      saved_empty_title: 'لا توجد أخبار محفوظة بعد',
      saved_empty_desc: 'احفظ الأخبار التي تهمك للرجوع إليها في أي وقت، ومزامنتها عبر حسابك.',
      saved_search_empty_title: 'لا توجد نتائج في المحفوظات',
      saved_search_empty_desc: 'جرّب كلمة بحث أخرى أو امسح مربع البحث.',
      saved_cleared_toast: 'تم مسح جميع الأخبار المحفوظة',
      refresh_feed: 'تحديث الأخبار الآن',
      refreshing_feed: 'جاري التحديث...',
      feed_refreshed: 'تم تحديث الأخبار بنجاح',
    },
    en: {
      skip_to_content: 'Skip to content',
      last_updated: 'Last Updated',
      syncing_fast: 'Loading fast feed...',
      syncing_bg: 'Syncing full feed...',
      sync_complete: 'Feed synced',
      sync_error: 'Sync failed',
      search_label: 'Search news',
      toggle_search: 'Toggle quick search',
      theme_toggle: 'Toggle color theme',
      search_placeholder: 'Search anime, manga, studio...',
      clear_search: 'Clear search',
      close_search: 'Close',
      filters_aria: 'Filter news',
      categories_aria: 'Primary categories',
      genres_aria: 'Filter by genre',
      sources_aria: 'Filter by source',
      content_kind_aria: 'Filter by content type',
      all_content_kinds: 'All Content Types',
      content_news: 'News',
      content_review: 'Reviews',
      content_schedule: 'Schedules',
      content_tracker: 'Release Trackers',
      content_merch: 'Merch & Events',
      content_ranking: 'Rankings',
      content_discussion: 'Discussions',
      related_story_badge: 'Related story for this work',
      all_genres: 'All Genres',
      all_sources: 'All Sources',
      reset_filters: 'Reset Filters',
      bookmark_add: 'Save article',
      bookmark_remove: 'Remove bookmark',
      share_article: 'Share article',
      link_copied: 'Link copied',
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
      theme_auto: 'System Auto',
      setting_nsfw: '18+ Content Filter',
      nsfw_hide: 'Hide 18+',
      nsfw_blur: 'Blur 18+',
      nsfw_show: 'Show All',
      nsfw_reveal_btn: 'إظهار المحتوى / Reveal',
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
      work_info_title: 'Official Work Info',
      work_synopsis_title: 'Synopsis',
      work_format: 'Format',
      work_episodes: 'Episodes',
      work_chapters: 'Chapters',
      work_studio: 'Studio',
      work_author: 'Author',
      work_view_anilist: 'View on AniList',
      work_view_mal: 'View on MyAnimeList',
      work_watch_trailer: 'Watch Trailer',
      work_play_trailer: 'Play Trailer',
      work_watch_on_youtube: 'Watch directly on YouTube',
      setting_account: 'Account & Sync',
      auth_sync_hint: 'Sign in to sync your saved articles across devices.',
      google_sign_in: 'Sign in with Google',
      sign_out: 'Sign Out',
      signed_in_toast: 'Signed in & bookmarks synced',
      signed_out_toast: 'Signed out',
      auth_error_toast: 'Sign-in failed. Please try again.',
      saved_articles_nav: 'Saved Articles',
      saved_page_title: 'Saved Articles',
      back_to_feed: 'Back to Feed',
      clear_all_saved: 'Clear All',
      saved_search_placeholder: 'Search saved articles...',
      saved_empty_title: 'No saved articles yet',
      saved_empty_desc: 'Bookmark stories you want to revisit anytime and sync them with your account.',
      saved_search_empty_title: 'No matching saved articles',
      saved_search_empty_desc: 'Try a different keyword or clear the search box.',
      saved_cleared_toast: 'All saved articles cleared',
      refresh_feed: 'Refresh Feed',
      refreshing_feed: 'Refreshing...',
      feed_refreshed: 'Feed refreshed',
    },
  };

  const state = {
    lang: readStorage(STORAGE_KEYS.lang, 'ar', ['ar', 'en']),
    themeMode: readStorage(STORAGE_KEYS.theme, 'auto', ['auto', 'dark', 'light']),
    nsfwMode: readStorage(STORAGE_KEYS.nsfw, 'hide', ['hide', 'blur', 'show']),
    category: 'all',
    contentKind: 'news',
    genre: 'all',
    source: 'all',
    query: '',
    visibleCount: PAGE_SIZE,
    articles: [],
    articleMap: new Map(),
    bookmarks: readBookmarks(),
    activeModalArticle: null,
    activeModalArticleId: null,
    workMetaRequestId: 0,
    workMetaAbortController: null,
    deepLinkId: null,
    deepLinkHandled: false,
    toastTimer: null,
    lastUpdated: null,
    archiveIndex: null,
    archiveIndexPromise: null,
    loadedMonths: new Set(),
    pendingArchiveMonths: [],
    archiveBannerMessage: '',
    expandedIds: new Set(),
    revealedNsfwIds: new Set(),
    viewMode: 'feed',
    savedQuery: '',
    user: null,
    auth: null,
    db: null,
    firebaseInitPromise: null,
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

  function readBookmarks() {
    const map = new Map();
    try {
      const raw = localStorage.getItem(STORAGE_KEYS.bookmarks);
      if (!raw) return map;
      const parsed = JSON.parse(raw);
      const list = Array.isArray(parsed) ? parsed : Object.values(parsed || {});
      for (const item of list) {
        if (item && item.id) {
          map.set(item.id, item);
        }
      }
    } catch {
      // Ignore corrupted bookmark storage
    }
    return map;
  }

  function writeBookmarks() {
    try {
      localStorage.setItem(STORAGE_KEYS.bookmarks, JSON.stringify(Array.from(state.bookmarks.values())));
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

    dom.filterCategory = document.getElementById('filter-category');
    dom.filterGenre = document.getElementById('filter-genre');
    dom.filterSource = document.getElementById('filter-source');
    dom.resetFilters = document.getElementById('reset-filters');

    dom.archiveBanner = document.getElementById('archive-banner');
    dom.archiveBannerText = document.getElementById('archive-banner-text');
    dom.archiveSearchBtn = document.getElementById('archive-search-btn');

    dom.skeletonGrid = document.getElementById('skeleton-grid');
    dom.homeSections = document.getElementById('home-sections');
    dom.categoryViewHeader = document.getElementById('category-view-header');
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
    dom.modalBookmarkBtn = document.getElementById('modal-bookmark-btn');
    dom.modalShareBtn = document.getElementById('modal-share-btn');
    dom.workInfoCard = document.getElementById('work-info-card');
    dom.workInfoSkeleton = document.getElementById('work-info-skeleton');
    dom.workInfoContent = document.getElementById('work-info-content');
    dom.workInfoEyebrow = document.getElementById('work-info-eyebrow');
    dom.workStatusBadge = document.getElementById('work-status-badge');
    dom.workScoreBadge = document.getElementById('work-score-badge');
    dom.workScoreValue = document.getElementById('work-score-value');
    dom.workScoreSource = document.getElementById('work-score-source');
    dom.workPosterWrap = document.getElementById('work-poster-wrap');
    dom.workPoster = document.getElementById('work-poster');
    dom.workTitleMain = document.getElementById('work-title-main');
    dom.workTitleSub = document.getElementById('work-title-sub');
    dom.workFacts = document.getElementById('work-facts');
    dom.workGenres = document.getElementById('work-genres');
    dom.workAnilistLink = document.getElementById('work-anilist-link');
    dom.workMalLink = document.getElementById('work-mal-link');
    dom.workTrailerWrap = document.getElementById('work-trailer-wrap');
    dom.workTrailerPlayer = document.getElementById('work-trailer-player');
    dom.workTrailerFallback = document.getElementById('work-trailer-fallback');
    dom.toastNotification = document.getElementById('toast-notification');

    dom.statLoadedCount = document.getElementById('stat-loaded-count');
    dom.statArchiveMonths = document.getElementById('stat-archive-months');
    dom.statLastSync = document.getElementById('stat-last-sync');

    dom.filterBar = document.getElementById('filter-bar');
    dom.feedView = document.getElementById('feed-view');

    dom.savedView = document.getElementById('saved-view');
    dom.savedBackBtn = document.getElementById('saved-back-btn');
    dom.savedTotalCount = document.getElementById('saved-total-count');
    dom.savedClearAllBtn = document.getElementById('saved-clear-all-btn');
    dom.savedSearchInput = document.getElementById('saved-search-input');
    dom.savedSearchClear = document.getElementById('saved-search-clear');
    dom.savedGrid = document.getElementById('saved-grid');
    dom.savedEmptyState = document.getElementById('saved-empty-state');
    dom.savedEmptyTitle = document.getElementById('saved-empty-title');
    dom.savedEmptyDesc = document.getElementById('saved-empty-desc');
    dom.savedEmptyBackBtn = document.getElementById('saved-empty-back-btn');

    dom.authSignedOut = document.getElementById('auth-signed-out');
    dom.authSignedIn = document.getElementById('auth-signed-in');
    dom.googleSigninBtn = document.getElementById('google-signin-btn');
    dom.googleSignoutBtn = document.getElementById('google-signout-btn');
    dom.authAvatar = document.getElementById('auth-avatar');
    dom.authAvatarFallback = document.getElementById('auth-avatar-fallback');
    dom.authName = document.getElementById('auth-name');
    dom.authEmail = document.getElementById('auth-email');

    dom.openSavedPageBtn = document.getElementById('open-saved-page-btn');
    dom.settingsSavedCount = document.getElementById('settings-saved-count');
    dom.refreshFeedBtn = document.getElementById('refresh-feed-btn');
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
    dom.body.setAttribute('data-nsfw-mode', state.nsfwMode);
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

    populateCategoryOptions();
    populateGenreOptions();
    populateSourceOptions();
    updateLastUpdatedUI();
    updateStatsUI();
    updateSavedCountUI();
    if (state.viewMode === 'saved') {
      renderSavedView();
    }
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
    populateCategoryOptions();
    populateContentKindOptions();
  }

  function populateCategoryOptions() {
    if (!dom.filterCategory) return;
    const baseArticles = state.articles.filter(
      (a) => a && (state.nsfwMode !== 'hide' || !isAdultArticle(a))
    );
    const counts = { all: baseArticles.length, anime: 0, manga: 0, manhwa: 0, donghua: 0, novel: 0 };

    for (const cat of HOME_SECTION_ORDER) {
      counts[cat] = baseArticles.filter((a) => articleMatchesCategory(a, cat)).length;
    }

    const frag = document.createDocumentFragment();
    for (const cat of CATEGORIES) {
      const opt = document.createElement('option');
      opt.value = cat;
      opt.textContent = `${getCategoryLabel(cat)} (${counts[cat]})`;
      frag.appendChild(opt);
    }
    dom.filterCategory.replaceChildren(frag);
    dom.filterCategory.value = CATEGORIES.includes(state.category) ? state.category : 'all';
    for (const cat of CATEGORIES) {
      const badge = document.getElementById(`otaku-cat-count-${cat}`);
      if (badge) badge.textContent = String(counts[cat]);
    }
    document.querySelectorAll('[data-sb-category]').forEach((el) => {
      el.classList.toggle('is-active', el.dataset.sbCategory === state.category);
    });
  }

  function populateContentKindOptions() {
    const kinds = ['news', 'review', 'schedule', 'tracker', 'merch', 'ranking', 'discussion'];
    const counts = { all: state.articles.length };
    for (const kind of kinds) counts[kind] = 0;
    for (const article of state.articles) {
      const kind = article.content_kind || 'news';
      if (Object.prototype.hasOwnProperty.call(counts, kind)) counts[kind] += 1;
    }
    const allBadge = document.getElementById('otaku-kind-count-all');
    if (allBadge) allBadge.textContent = String(counts.all);
    for (const kind of kinds) {
      const badge = document.getElementById('otaku-kind-count-' + kind);
      if (badge) badge.textContent = String(counts[kind]);
    }
    document.querySelectorAll('[data-sb-content-kind]').forEach((button) => {
      button.classList.toggle('is-active', button.dataset.sbContentKind === state.contentKind);
    });
  }

  function populateGenreOptions() {
    if (!dom.filterGenre) return;
    const genreCounts = new Map();
    const visibleArticles = state.articles.filter(
      (a) => a && (state.nsfwMode !== 'hide' || !isAdultArticle(a))
    );
    for (const genre of Object.keys(GENRE_LABELS)) {
      let count = 0;
      for (const a of visibleArticles) {
        if (articleMatchesGenreFilter(a, genre)) count += 1;
      }
      genreCounts.set(genre, count);
    }

    const frag = document.createDocumentFragment();

    const allOpt = document.createElement('option');
    allOpt.value = 'all';
    allOpt.textContent = t('all_genres');
    frag.appendChild(allOpt);

    for (const genre of Object.keys(GENRE_LABELS)) {
      const count = genreCounts.get(genre) || 0;
      const opt = document.createElement('option');
      opt.value = genre;
      opt.textContent = `${getGenreLabel(genre)} (${count})`;
      if (count === 0) opt.dataset.empty = 'true';
      frag.appendChild(opt);
    }

    dom.filterGenre.replaceChildren(frag);

    const sbGenres = document.getElementById('otakuSubGenres');
    if (sbGenres) {
      const sbFrag = document.createDocumentFragment();
      const makeGenreBtn = (val, label, count) => {
        const li = document.createElement('li');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'otaku-sub-link'
          + (state.genre === val ? ' is-active' : '')
          + (typeof count === 'number' && count === 0 ? ' is-empty' : '');
        btn.dataset.sbGenre = val;
        const nameSpan = document.createElement('span');
        nameSpan.textContent = label;
        btn.appendChild(nameSpan);
        if (typeof count === 'number') {
          const cSpan = document.createElement('span');
          cSpan.className = 'otaku-sub-count';
          cSpan.textContent = String(count);
          btn.appendChild(cSpan);
        }
        btn.addEventListener('click', () => {
          state.genre = val;
          state.visibleCount = PAGE_SIZE;
          if (dom.filterGenre) dom.filterGenre.value = val;
          if (state.viewMode === 'saved') closeSavedView();
          else render();
          sbGenres.querySelectorAll('[data-sb-genre]').forEach((el) => {
            el.classList.toggle('is-active', el.dataset.sbGenre === val);
          });
          if (window.innerWidth < 1024) document.getElementById('otakuSidebarClose')?.click();
        });
        li.appendChild(btn);
        return li;
      };
      sbFrag.appendChild(makeGenreBtn('all', t('all_genres')));
      for (const genre of Object.keys(GENRE_LABELS)) {
        sbFrag.appendChild(makeGenreBtn(genre, getGenreLabel(genre), genreCounts.get(genre) || 0));
      }
      sbGenres.replaceChildren(sbFrag);
    }
    dom.filterGenre.value = state.genre === 'all' || Object.prototype.hasOwnProperty.call(GENRE_LABELS, state.genre)
      ? state.genre
      : 'all';
  }

  function isAdultArticle(article) {
    if (!article) return false;
    if (article.is_adult === true || article.work_info?.is_adult === true) return true;
    const genres = [
      ...(Array.isArray(article.genres) ? article.genres : []),
      ...(Array.isArray(article.work_info?.genres) ? article.work_info.genres : []),
    ];
    return genres.some((g) => {
      const lower = String(g || '').toLowerCase();
      return lower === 'ecchi' || lower === 'hentai' || lower === 'erotica';
    });
  }

  function populateSourceOptions() {
    if (!dom.filterSource) return;
    const sourceCounts = new Map();
    for (const a of state.articles) {
      if (!a || !a.source) continue;
      if (state.nsfwMode === 'hide' && isAdultArticle(a)) continue;
      const src = String(a.source).trim();
      if (!src) continue;
      sourceCounts.set(src, (sourceCounts.get(src) || 0) + 1);
    }

    const sortedSources = Array.from(sourceCounts.entries())
      .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0]));

    const frag = document.createDocumentFragment();
    const allOpt = document.createElement('option');
    allOpt.value = 'all';
    allOpt.textContent = t('all_sources');
    frag.appendChild(allOpt);

    for (const [src, count] of sortedSources) {
      const opt = document.createElement('option');
      opt.value = src;
      opt.textContent = `${src} (${count})`;
      frag.appendChild(opt);
    }

    dom.filterSource.replaceChildren(frag);
    dom.filterSource.value = state.source === 'all' || sourceCounts.has(state.source) ? state.source : 'all';
    const sbSources = document.getElementById('otakuSubSources');
    if (sbSources) {
      const sbFrag = document.createDocumentFragment();
      const makeSrcBtn = (val, label, count) => {
        const li = document.createElement('li');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'otaku-sub-link' + (state.source === val ? ' is-active' : '');
        btn.dataset.sbSource = val;
        const nameSpan = document.createElement('span');
        nameSpan.textContent = label;
        btn.appendChild(nameSpan);
        if (typeof count === 'number') {
          const cSpan = document.createElement('span');
          cSpan.className = 'otaku-sub-count';
          cSpan.textContent = String(count);
          btn.appendChild(cSpan);
        }
        btn.addEventListener('click', () => {
          state.source = val;
          state.visibleCount = PAGE_SIZE;
          if (dom.filterSource) dom.filterSource.value = val;
          if (state.viewMode === 'saved') closeSavedView();
          else render();
          sbSources.querySelectorAll('[data-sb-source]').forEach((el) => {
            el.classList.toggle('is-active', el.dataset.sbSource === val);
          });
          if (window.innerWidth < 1024) document.getElementById('otakuSidebarClose')?.click();
        });
        li.appendChild(btn);
        return li;
      };
      sbFrag.appendChild(makeSrcBtn('all', t('all_sources')));
      for (const [src, count] of sortedSources) {
        sbFrag.appendChild(makeSrcBtn(src, src, count));
      }
      sbSources.replaceChildren(sbFrag);
    }
  }

  function getArticleTitle(article) {
    if (state.lang === 'ar') return article.title_ar || article.title || '';
    return article.title || article.title_ar || '';
  }

  function getArticleSummary(article) {
    if (state.lang === 'ar') return article.summary_ar || article.summary_original || article.summary || '';
    return article.summary_original || article.summary || article.summary_ar || '';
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

  function normalizeSearchText(value) {
    if (!value) return '';
    return String(value)
      .toLowerCase()
      .replace(/[\u064B-\u065F\u0670\u0640]/g, '')
      .replace(/[أإآٱ]/g, 'ا')
      .replace(/ة/g, 'ه')
      .replace(/ى/g, 'ي')
      .replace(/ؤ/g, 'و')
      .replace(/ئ/g, 'ي')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function matchesQuery(article, q) {
    const normQ = normalizeSearchText(q);
    if (!normQ) return true;
    const wi = article.work_info && typeof article.work_info === 'object' ? article.work_info : null;
    const haystack = normalizeSearchText([
      article.title,
      article.title_ar,
      article.summary,
      article.summary_original,
      article.summary_ar,
      article.source,
      article.category,
      Array.isArray(article.genres) ? article.genres.join(' ') : '',
      wi ? wi.title_en : '',
      wi ? wi.title_romaji : '',
      wi ? wi.title_native : '',
    ]
      .filter(Boolean)
      .join(' '));

    return haystack.includes(normQ);
  }

  function getFilteredArticles() {
    const q = normalizeSearchText(state.query);
    return state.articles.filter((article) => {
      if (state.nsfwMode === 'hide' && isAdultArticle(article)) {
        return false;
      }
      if (state.category !== 'all' && !articleMatchesCategory(article, state.category)) {
        return false;
      }
      if (state.contentKind !== 'all' && (article.content_kind || 'news') !== state.contentKind) {
        return false;
      }
      if (state.genre !== 'all' && !articleMatchesGenreFilter(article, state.genre)) {
        return false;
      }
      if (state.source !== 'all' && article.source !== state.source) {
        return false;
      }
      if (q && !matchesQuery(article, q)) {
        return false;
      }
      return true;
    });
  }

  function updateResetButtonVisibility() {
    const hasFilters = state.category !== 'all'
      || state.contentKind !== 'news'
      || state.genre !== 'all'
      || state.source !== 'all'
      || state.query.trim() !== '';
    dom.resetFilters.hidden = !hasFilters;
  }

  function createSvgIcon(type) {
    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('class', 'icon');
    svg.setAttribute('width', '18');
    svg.setAttribute('height', '18');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.75');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');

    if (type === 'bookmark') {
      const path = document.createElementNS(svgNS, 'path');
      path.setAttribute('d', 'm19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z');
      svg.appendChild(path);
    } else if (type === 'eye') {
      const path = document.createElementNS(svgNS, 'path');
      path.setAttribute('d', 'M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0');
      const circle = document.createElementNS(svgNS, 'circle');
      circle.setAttribute('cx', '12');
      circle.setAttribute('cy', '12');
      circle.setAttribute('r', '3');
      svg.append(path, circle);
    } else if (type === 'share') {
      const c1 = document.createElementNS(svgNS, 'circle');
      c1.setAttribute('cx', '18');
      c1.setAttribute('cy', '5');
      c1.setAttribute('r', '3');
      const c2 = document.createElementNS(svgNS, 'circle');
      c2.setAttribute('cx', '6');
      c2.setAttribute('cy', '12');
      c2.setAttribute('r', '3');
      const c3 = document.createElementNS(svgNS, 'circle');
      c3.setAttribute('cx', '18');
      c3.setAttribute('cy', '19');
      c3.setAttribute('r', '3');
      const l1 = document.createElementNS(svgNS, 'line');
      l1.setAttribute('x1', '8.59');
      l1.setAttribute('y1', '13.51');
      l1.setAttribute('x2', '15.42');
      l1.setAttribute('y2', '17.49');
      const l2 = document.createElementNS(svgNS, 'line');
      l2.setAttribute('x1', '15.41');
      l2.setAttribute('y1', '6.51');
      l2.setAttribute('x2', '8.59');
      l2.setAttribute('y2', '10.49');
      svg.append(c1, c2, c3, l1, l2);
    }

    return svg;
  }

  function applyBookmarkButtonState(btn, isSaved) {
    if (!btn) return;
    btn.classList.toggle('is-bookmarked', isSaved);
    btn.setAttribute('aria-pressed', String(isSaved));
    btn.setAttribute('aria-label', isSaved ? t('bookmark_remove') : t('bookmark_add'));
  }

  function syncBookmarkButtons(articleId) {
    const isSaved = state.bookmarks.has(articleId);
    document.querySelectorAll('.card-bookmark-btn[data-article-id]').forEach((btn) => {
      if (btn.dataset.articleId === articleId) {
        applyBookmarkButtonState(btn, isSaved);
      }
    });
    if (state.activeModalArticle && state.activeModalArticle.id === articleId) {
      applyBookmarkButtonState(dom.modalBookmarkBtn, isSaved);
    }
  }

  function updateSavedCountUI() {
    const count = String(state.bookmarks.size);
    if (dom.settingsSavedCount) {
      dom.settingsSavedCount.textContent = count;
    }
    if (dom.savedTotalCount) {
      dom.savedTotalCount.textContent = count;
    }
  }

  function toggleBookmark(article) {
    if (!article || !article.id) return;
    if (state.bookmarks.has(article.id)) {
      state.bookmarks.delete(article.id);
      deleteBookmarkFromFirestore(article.id);
    } else {
      const payload = {
        id: article.id,
        title: article.title || '',
        title_ar: article.title_ar || '',
        summary: article.summary || '',
        summary_ar: article.summary_ar || '',
        url: article.url || '',
        source: article.source || '',
        category: article.category || '',
        genres: Array.isArray(article.genres) ? article.genres : [],
        image: article.image || '',
        published_at: article.published_at || '',
        is_adult: isAdultArticle(article),
        work_info: article.work_info || null,
        saved_at: new Date().toISOString(),
      };
      state.bookmarks.set(article.id, payload);
      pushBookmarkToFirestore(article.id, payload);
    }
    writeBookmarks();
    updateSavedCountUI();
    syncBookmarkButtons(article.id);
    if (state.viewMode === 'saved') {
      renderSavedView();
    }
  }

  function showToast(message) {
    if (!dom.toastNotification) return;
    clearTimeout(state.toastTimer);
    dom.toastNotification.textContent = message;
    dom.toastNotification.hidden = false;
    requestAnimationFrame(() => {
      dom.toastNotification.classList.add('is-visible');
    });
    state.toastTimer = setTimeout(() => {
      dom.toastNotification.classList.remove('is-visible');
      setTimeout(() => {
        if (!dom.toastNotification.classList.contains('is-visible')) {
          dom.toastNotification.hidden = true;
        }
      }, 220);
    }, 2400);
  }

  async function copyToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
  }

  function buildArticleShareUrl(article) {
    const url = new URL(window.location.href);
    if (article && article.id) {
      url.searchParams.set('id', article.id);
    }
    url.hash = '';
    return url.toString();
  }

  function syncUrlArticleId(articleId) {
    try {
      const url = new URL(window.location.href);
      const current = url.searchParams.get('id');
      if (articleId) {
        if (current === articleId) return;
        url.searchParams.set('id', articleId);
      } else {
        if (!url.searchParams.has('id')) return;
        url.searchParams.delete('id');
      }
      window.history.replaceState(null, '', url.toString());
    } catch {
      // Ignore history API errors in restricted contexts
    }
  }

  async function shareArticle(article) {
    if (!article) return;
    const title = getArticleTitle(article);
    const url = buildArticleShareUrl(article);
    const text = article.source ? `${title} — ${article.source}` : title;

    if (typeof navigator.share === 'function') {
      try {
        await navigator.share({ title, text, url });
        return;
      } catch (err) {
        if (err && err.name === 'AbortError') return;
      }
    }

    try {
      await copyToClipboard(url);
      showToast(t('link_copied'));
    } catch {
      // Ignore clipboard failures in restricted contexts
    }
  }

  function sanitizeUrl(value, options = {}) {
    if (typeof value !== 'string') return '';
    const raw = value.trim();
    if (!raw || /[\u0000-\u001f\u007f\\]/.test(raw) || raw.startsWith('//')) return '';

    const allowRelative = options.allowRelative === true;
    if (/^https?:\/\//i.test(raw)) {
      try {
        const parsed = new URL(raw);
        if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) return '';
        if (options.allowedDomain) {
          const domain = String(options.allowedDomain).toLowerCase();
          const hostname = parsed.hostname.toLowerCase();
          if (hostname !== domain && !hostname.endsWith('.' + domain)) return '';
        }
        return parsed.href;
      } catch (_) {
        return '';
      }
    }

    if (allowRelative && raw.startsWith('/') && !raw.startsWith('//')) {
      try {
        const parsed = new URL(raw, window.location.origin);
        if (parsed.origin !== window.location.origin) return '';
        return parsed.pathname + parsed.search + parsed.hash;
      } catch (_) {
        return '';
      }
    }
    return '';
  }

  function createNewsCard(article, priorityIndex = Number.POSITIVE_INFINITY) {
    const card = document.createElement('article');
    card.className = 'news-card';
    card.dataset.id = article.id;
    card.dataset.contentKind = article.content_kind || 'news';
    if (article.related_story_id) card.dataset.relatedStoryId = article.related_story_id;

    const isNsfw = isAdultArticle(article);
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
    img.loading = priorityIndex < 2 ? 'eager' : 'lazy';
    img.decoding = 'async';
    img.fetchPriority = priorityIndex === 0 ? 'high' : 'auto';
    img.alt = getArticleTitle(article);
    const safeImageUrl = sanitizeUrl(article.image);
    if (safeImageUrl) {
      img.src = safeImageUrl;
    } else {
      img.hidden = true;
      poster.classList.add('is-img-error');
    }
    img.addEventListener('error', () => {
      img.hidden = true;
      poster.classList.add('is-img-error');
    });

    const fallbackLabel = document.createElement('span');
    fallbackLabel.className = 'card-poster-fallback-label';
    fallbackLabel.textContent = getCategoryLabel(article.category) || 'OTAKU PULSE';

    poster.append(img, fallbackLabel);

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

    meta.append(catBadge);
    if ((article.content_kind || 'news') !== 'news') {
      const kindBadge = document.createElement('span');
      kindBadge.className = 'card-kind-badge';
      const kindKey = {
        review: 'content_review', schedule: 'content_schedule', tracker: 'content_tracker',
        merch: 'content_merch', ranking: 'content_ranking', discussion: 'content_discussion',
      }[article.content_kind] || 'content_news';
      kindBadge.textContent = t(kindKey);
      meta.appendChild(kindBadge);
    }
    if (article.related_story_id) {
      const relatedBadge = document.createElement('span');
      relatedBadge.className = 'card-related-story';
      relatedBadge.textContent = t('related_story_badge');
      meta.appendChild(relatedBadge);
    }
    meta.appendChild(timeEl);

    const titleEl = document.createElement('h3');
    titleEl.className = 'card-title';
    titleEl.dir = 'auto';
    titleEl.textContent = getArticleTitle(article);

    // Footer: Source + Actions (Bookmark, Share, Full Article)
    const footer = document.createElement('div');
    footer.className = 'card-footer';

    const sourceEl = document.createElement('span');
    sourceEl.className = 'card-source';
    sourceEl.textContent = article.source || '';

    const actionsWrap = document.createElement('div');
    actionsWrap.className = 'card-footer-actions';

    const bookmarkBtn = document.createElement('button');
    bookmarkBtn.type = 'button';
    bookmarkBtn.className = 'card-action-btn card-bookmark-btn';
    bookmarkBtn.dataset.articleId = article.id;
    bookmarkBtn.appendChild(createSvgIcon('bookmark'));
    applyBookmarkButtonState(bookmarkBtn, state.bookmarks.has(article.id));
    bookmarkBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleBookmark(article);
    });

    const shareBtn = document.createElement('button');
    shareBtn.type = 'button';
    shareBtn.className = 'card-action-btn card-share-btn';
    shareBtn.setAttribute('aria-label', t('share_article'));
    shareBtn.appendChild(createSvgIcon('share'));
    shareBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      shareArticle(article);
    });

    const readBtn = document.createElement('button');
    readBtn.type = 'button';
    readBtn.className = 'card-read-btn';
    readBtn.textContent = t('full_article');
    readBtn.addEventListener('click', () => openArticleModal(article));

    actionsWrap.append(bookmarkBtn, shareBtn, readBtn);
    footer.append(sourceEl, actionsWrap);

    body.append(meta, titleEl, footer);
    card.append(poster, body);

    card.addEventListener('click', (e) => {
      if (e.target.closest('button, a, .nsfw-overlay')) return;
      openArticleModal(article);
    });

    if (isNsfw) {
      const overlay = document.createElement('div');
      overlay.className = 'nsfw-overlay';

      const pill = document.createElement('span');
      pill.className = 'nsfw-pill';
      pill.textContent = t('nsfw_badge');

      const revealBtn = document.createElement('button');
      revealBtn.type = 'button';
      revealBtn.className = 'nsfw-reveal-btn';
      revealBtn.setAttribute('aria-label', `${t('nsfw_badge')} - ${t('nsfw_reveal_btn')}`);

      const revealLabel = document.createElement('span');
      revealLabel.textContent = t('nsfw_reveal_btn');
      revealBtn.append(createSvgIcon('eye'), revealLabel);

      const revealCard = (e) => {
        e.stopPropagation();
        state.revealedNsfwIds.add(article.id);
        card.classList.add('is-revealed');
      };
      revealBtn.addEventListener('click', revealCard);
      overlay.addEventListener('click', revealCard);

      overlay.append(pill, revealBtn);
      card.appendChild(overlay);
    }

    return card;
  }

  function isDefaultHomeView() {
    return state.category === 'all'
      && state.genre === 'all'
      && state.source === 'all'
      && state.query.trim() === '';
  }

  function navigateToCategory(slug, options = {}) {
    const next = HOME_SECTION_ORDER.includes(slug) ? slug : 'all';
    const shouldPush = options.push !== false;
    state.category = next;
    state.visibleCount = PAGE_SIZE;
    if (shouldPush) {
      const targetUrl = buildCategoryUrl(next);
      if (targetUrl !== window.location.pathname + window.location.search + window.location.hash) {
        window.history.pushState({ category: next }, '', targetUrl);
      }
    }
    if (dom.filterCategory) dom.filterCategory.value = next;
    document.querySelectorAll('[data-sb-category]').forEach((el) => {
      el.classList.toggle('is-active', el.dataset.sbCategory === next);
    });
    if (state.viewMode === 'saved') {
      closeSavedView();
    } else {
      render();
    }
    if (options.scroll !== false) {
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }

  function renderCategoryViewHeader(total) {
    if (!dom.categoryViewHeader) return;
    if (state.category === 'all') {
      dom.categoryViewHeader.hidden = true;
      dom.categoryViewHeader.replaceChildren();
      return;
    }

    const backLink = document.createElement('a');
    backLink.href = buildCategoryUrl('all');
    backLink.className = 'category-back-link';
    backLink.appendChild(createArrowIcon('back'));
    const backText = document.createElement('span');
    backText.textContent = state.lang === 'ar' ? 'الرئيسية' : 'Home';
    backLink.appendChild(backText);
    backLink.addEventListener('click', (e) => {
      if (isPlainPrimaryClick(e)) {
        e.preventDefault();
        navigateToCategory('all');
      }
    });

    const titleGroup = document.createElement('div');
    titleGroup.className = 'category-view-title-group';
    const iconWrap = document.createElement('span');
    iconWrap.className = 'home-section-icon';
    iconWrap.appendChild(createCategoryIcon(state.category));
    const heading = document.createElement('h1');
    heading.className = 'category-view-title';
    heading.textContent = getCategoryLabel(state.category);
    const countBadge = document.createElement('span');
    countBadge.className = 'home-section-count';
    countBadge.textContent = String(total);
    titleGroup.append(iconWrap, heading, countBadge);

    dom.categoryViewHeader.replaceChildren(backLink, titleGroup);
    dom.categoryViewHeader.hidden = false;
  }

  function renderHomeSections() {
    if (!dom.homeSections) return;
    const baseFiltered = getFilteredArticles();
    const frag = document.createDocumentFragment();
    let totalShownSections = 0;

    for (const slug of HOME_SECTION_ORDER) {
      const catArticles = baseFiltered.filter((a) => articleMatchesCategory(a, slug));
      totalShownSections += 1;

      const section = document.createElement('section');
      section.className = 'home-section';
      section.dataset.homeCategory = slug;

      const header = document.createElement('div');
      header.className = 'home-section-header';

      const titleGroup = document.createElement('div');
      titleGroup.className = 'home-section-title-group';
      const iconWrap = document.createElement('span');
      iconWrap.className = 'home-section-icon';
      iconWrap.appendChild(createCategoryIcon(slug));
      const h2 = document.createElement('h2');
      h2.className = 'home-section-title';
      h2.textContent = getCategoryLabel(slug);
      const countBadge = document.createElement('span');
      countBadge.className = 'home-section-count';
      countBadge.textContent = String(catArticles.length);
      titleGroup.append(iconWrap, h2, countBadge);

      const viewAll = document.createElement('a');
      viewAll.href = buildCategoryUrl(slug);
      viewAll.className = 'home-section-view-all';
      const labelSpan = document.createElement('span');
      labelSpan.textContent = state.lang === 'ar' ? 'عرض الكل' : 'View All';
      viewAll.append(labelSpan, createArrowIcon('forward'));
      viewAll.addEventListener('click', (e) => {
        if (isPlainPrimaryClick(e)) {
          e.preventDefault();
          navigateToCategory(slug);
        }
      });

      header.append(titleGroup, viewAll);
      section.appendChild(header);

      const preview = catArticles.slice(0, HOME_PREVIEW_COUNT);
      if (preview.length > 0) {
        const grid = document.createElement('div');
        grid.className = 'news-grid home-section-grid';
        preview.forEach((article, idx) => {
          grid.appendChild(createNewsCard(article, idx));
        });
        section.appendChild(grid);
      } else {
        const emptyLine = document.createElement('p');
        emptyLine.className = 'home-section-empty';
        emptyLine.textContent = state.lang === 'ar'
          ? 'لا توجد أخبار متاحة في هذا القسم حالياً.'
          : 'No articles available in this category right now.';
        section.appendChild(emptyLine);
      }

      frag.appendChild(section);
    }

    dom.homeSections.replaceChildren(frag);
    dom.homeSections.hidden = totalShownSections === 0;
  }

  function render() {
    updateResetButtonVisibility();

    const filtered = getFilteredArticles();
    const total = filtered.length;

    dom.skeletonGrid.hidden = true;

    if (isDefaultHomeView() && dom.homeSections) {
      dom.newsGrid.hidden = true;
      dom.newsGrid.innerHTML = '';
      dom.paginationWrap.hidden = true;
      dom.emptyState.hidden = true;
      renderCategoryViewHeader(0);
      renderHomeSections();
      return;
    }

    if (dom.homeSections) {
      dom.homeSections.hidden = true;
      dom.homeSections.replaceChildren();
    }

    renderCategoryViewHeader(total);

    if (total === 0) {
      dom.newsGrid.hidden = true;
      dom.newsGrid.innerHTML = '';
      dom.emptyState.hidden = false;
      dom.paginationWrap.hidden = true;
      return;
    }

    const toShow = filtered.slice(0, state.visibleCount);
    dom.emptyState.hidden = true;
    dom.newsGrid.hidden = false;

    const fragment = document.createDocumentFragment();
    toShow.forEach((article, index) => {
      fragment.appendChild(createNewsCard(article, index));
    });
    dom.newsGrid.replaceChildren(fragment);

    if (total > state.visibleCount) {
      dom.paginationWrap.hidden = false;
      dom.loadMoreCount.textContent = `(${toShow.length} / ${total})`;
    } else {
      dom.paginationWrap.hidden = true;
    }
  }

  const WORK_META_CACHE_PREFIX = 'otaku_work_meta_v2:';
  const ANILIST_GRAPHQL_URL = 'https://graphql.anilist.co';
  const JIKAN_API_URL = 'https://api.jikan.moe/v4';

  const ANILIST_MEDIA_QUERY = `
    query ($id: Int, $idMal: Int, $search: String, $type: MediaType) {
      Media(id: $id, idMal: $idMal, search: $search, type: $type, sort: SEARCH_MATCH) {
        id
        idMal
        type
        format
        status
        episodes
        chapters
        averageScore
        siteUrl
        genres
        title {
          romaji
          english
          native
        }
        coverImage {
          extraLarge
          large
        }
        trailer {
          id
          site
        }
        studios(isMain: true) {
          nodes {
            name
          }
        }
        staff(perPage: 4, sort: RELEVANCE) {
          edges {
            role
            node {
              name {
                full
              }
            }
          }
        }
      }
    }
  `;

  function getWorkMediaType(category) {
    if (category === 'anime' || category === 'donghua') return 'ANIME';
    if (category === 'manga' || category === 'manhwa' || category === 'novel') return 'MANGA';
    return null;
  }

  function extractCleanWorkTitle(rawTitle) {
    if (!rawTitle || typeof rawTitle !== 'string') return '';

    let cleaned = rawTitle
      .replace(/^(?:New\s+(?:Light\s+Novel|Web\s+Novel|Anime|Manga|Manhwa|Donghua|Novel)\s+(?:Announcement|Release|Adaptation|Series|Season)|Announcement|Interview|Review|Feature|Report|News|Editorial|Spotlight)\s*:\s*/i, '')
      .replace(/\s+(?:-|–|—|\|)\s+(?:Crunchyroll(?:\s+News)?|Anime News Network|ANN|MyAnimeList|MAL|AniList|ComicBook|Polygon|IGN|Kotaku|Siliconera|Gematsu|Natalie).*$/i, '')
      .replace(/[“”"‘’']/g, '');

    // Strip episode/chapter/season/announcement suffixes
    const suffixPatterns = [
      /\s*(?:-|–|—|:|\()\s*(?:Season\s+\d+|Part\s+\d+|Cour\s+\d+|\d+(?:st|nd|rd|th)\s+Season|Final\s+Season|Episode\s+\d+|Ep\.?\s*\d+|Chapter\s+\d+|Ch\.?\s*\d+|Vol\.?\s*\d+).*$/i,
      /\s+(?:Season\s+\d+|Part\s+\d+|Cour\s+\d+|\d+(?:st|nd|rd|th)\s+Season|Final\s+Season)\b.*$/i,
      /\s+(?:TV\s+)?(?:Anime|Manga|Manhwa|Novel|Film|Movie|OVA|ONA)\s+(?:Adaptation\s+)?(?:Announced|Revealed|Confirmed|Scheduled|Set\s+for|Gets|Launches|Premieres|Debuts).*$/i,
      /\s+(?:Official\s+)?(?:Main\s+)?(?:Teaser\s+)?(?:Trailer|PV\s*\d*|Promo\s+Video|Key\s+Visual|Visual|Poster|Cast|Staff|Opening|Ending|Theme\s+Song|Premiere|Release\s+Date)\b.*$/i,
      /\s+(?:Gets|Reveals|Announces|Confirms|Launches|Debuts|Premieres)\s+(?:New|Anime|Manga|Season|Part|Teaser|Trailer|PV|Visual|Key|Cast|Staff|Release|Adaptation|Film|Movie|OVA|ONA|Game|Hiatus|End).*$/i,
      /\s+(?:Ranks\s+#\d+|Announced|Revealed|Confirmed|Delayed|Postponed|Resumes|Returns|Ends|Concludes|Enters\s+Final\s+Arc|Goes\s+on\s+Hiatus|Streams|Streaming|Licensed)\b.*$/i,
      /\s+(?:for|in)\s+(?:Spring|Summer|Fall|Autumn|Winter)\s+\d{4}\b.*$/i,
    ];

    for (const pattern of suffixPatterns) {
      cleaned = cleaned.replace(pattern, '');
    }

    cleaned = cleaned.replace(/[\s:\-–—,|/]+$/g, '').trim();

    if (cleaned.length < 2 || cleaned.length > 120) return '';

    const genericIndustryPattern = /^(?:crunchyroll|funimation|kodansha|shueisha|kadokawa|toho|netflix|disney|hidive|anime expo|comiket|box office|weekly sales|top \d+|poll|ranking|awards?|obituary)$/i;
    if (genericIndustryPattern.test(cleaned)) return '';

    return cleaned;
  }

  function extractWorkTarget(article) {
    if (!article) return null;
    const rawEnglishTitle = article.title || article.title_ar || '';
    const query = extractCleanWorkTitle(rawEnglishTitle);
    const isAdult = isAdultArticle(article);

    const anilistMatch = typeof article.url === 'string'
      ? article.url.match(/https?:\/\/(?:www\.)?anilist\.co\/(anime|manga)\/(\d+)/i)
      : null;

    if (anilistMatch) {
      return {
        anilistId: Number(anilistMatch[2]),
        malId: null,
        mediaType: anilistMatch[1].toUpperCase(),
        query,
        isAdult,
      };
    }

    const malMatch = typeof article.url === 'string'
      ? article.url.match(/https?:\/\/(?:www\.)?myanimelist\.net\/(anime|manga)\/(\d+)/i)
      : null;

    if (malMatch) {
      return {
        anilistId: null,
        malId: Number(malMatch[2]),
        mediaType: malMatch[1].toUpperCase(),
        query,
        isAdult,
      };
    }

    if (!query) return null;

    return {
      anilistId: null,
      malId: null,
      mediaType: getWorkMediaType(article.category),
      query,
      isAdult,
    };
  }

  function isTitleRelevant(query, candidates) {
    if (!query) return true;
    const normalize = (str) => String(str || '')
      .toLowerCase()
      .replace(/[^a-z0-9\s]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();

    const qNorm = normalize(query);
    if (!qNorm) return false;
    const qTokens = qNorm.split(' ').filter((tok) => tok.length > 1);

    return candidates.some((cand) => {
      const cNorm = normalize(cand);
      if (!cNorm) return false;
      if (cNorm.includes(qNorm) || qNorm.includes(cNorm)) return true;
      if (qTokens.length === 0) return false;
      const matched = qTokens.filter((tok) => cNorm.includes(tok)).length;
      return matched / qTokens.length >= 0.5;
    });
  }

  function readWorkMetaCache(cacheKey) {
    try {
      const raw = sessionStorage.getItem(WORK_META_CACHE_PREFIX + cacheKey);
      if (!raw) return undefined;
      return JSON.parse(raw);
    } catch {
      return undefined;
    }
  }

  function writeWorkMetaCache(cacheKey, value) {
    try {
      sessionStorage.setItem(WORK_META_CACHE_PREFIX + cacheKey, JSON.stringify(value));
    } catch {
      // Ignore sessionStorage quota or private mode errors
    }
  }

  function normalizeAniListMedia(media, query) {
    if (!media) return null;
    const titles = [media.title?.english, media.title?.romaji, media.title?.native].filter(Boolean);
    if (query && !isTitleRelevant(query, titles)) return null;

    const titleMain = media.title?.english || media.title?.romaji || media.title?.native || '';
    const titleSub = media.title?.romaji && media.title.romaji !== titleMain
      ? media.title.romaji
      : (media.title?.native && media.title.native !== titleMain ? media.title.native : '');

    let creator = '';
    let creatorKind = 'studio';
    if (media.type === 'ANIME' && media.studios?.nodes?.length) {
      creator = media.studios.nodes[0].name;
      creatorKind = 'studio';
    } else if (media.staff?.edges?.length) {
      const authorEdge = media.staff.edges.find((e) => /story|art|original creator/i.test(e.role || ''))
        || media.staff.edges[0];
      if (authorEdge?.node?.name?.full) {
        creator = authorEdge.node.name.full;
        creatorKind = 'author';
      }
    }

    const trailerUrl = media.trailer?.site === 'youtube' && media.trailer?.id
      ? `https://www.youtube.com/watch?v=${encodeURIComponent(media.trailer.id)}`
      : null;

    const malPath = media.type === 'MANGA' ? 'manga' : 'anime';

    return {
      sourceName: 'AniList',
      mediaType: media.type,
      cover: media.coverImage?.extraLarge || media.coverImage?.large || '',
      titleMain,
      titleSub,
      format: media.format || '',
      episodes: media.episodes || null,
      chapters: media.chapters || null,
      creator,
      creatorKind,
      genres: Array.isArray(media.genres) ? media.genres.slice(0, 6) : [],
      score: typeof media.averageScore === 'number' && media.averageScore > 0
        ? (media.averageScore / 10).toFixed(1)
        : null,
      status: media.status || '',
      anilistUrl: media.siteUrl || null,
      malUrl: media.idMal ? `https://myanimelist.net/${malPath}/${media.idMal}` : null,
      trailerUrl,
    };
  }

  function mapJikanStatus(status) {
    const s = String(status || '').toLowerCase();
    if (s.includes('currently') || s.includes('publishing')) return 'RELEASING';
    if (s.includes('finished') || s.includes('complete')) return 'FINISHED';
    if (s.includes('not yet')) return 'NOT_YET_RELEASED';
    if (s.includes('hiatus')) return 'HIATUS';
    if (s.includes('discontinued')) return 'CANCELLED';
    return '';
  }

  function normalizeJikanMedia(item, jikanType, query) {
    if (!item) return null;
    const titles = [item.title_english, item.title, item.title_japanese].filter(Boolean);
    if (query && !isTitleRelevant(query, titles)) return null;

    const titleMain = item.title_english || item.title || '';
    const titleSub = item.title_japanese && item.title_japanese !== titleMain
      ? item.title_japanese
      : (item.title && item.title !== titleMain ? item.title : '');

    const isAnime = jikanType === 'anime';
    const creator = isAnime
      ? (item.studios?.[0]?.name || '')
      : (item.authors?.[0]?.name || '');

    const trailerUrl = item.trailer?.youtube_id
      ? `https://www.youtube.com/watch?v=${encodeURIComponent(item.trailer.youtube_id)}`
      : null;

    return {
      sourceName: 'MyAnimeList',
      mediaType: isAnime ? 'ANIME' : 'MANGA',
      cover: item.images?.jpg?.large_image_url || item.images?.jpg?.image_url || '',
      titleMain,
      titleSub,
      format: item.type ? String(item.type).toUpperCase().replace(/\s+/g, '_') : '',
      episodes: isAnime ? (item.episodes || null) : null,
      chapters: !isAnime ? (item.chapters || null) : null,
      creator,
      creatorKind: isAnime ? 'studio' : 'author',
      genres: Array.isArray(item.genres) ? item.genres.map((g) => g.name).filter(Boolean).slice(0, 6) : [],
      score: typeof item.score === 'number' && item.score > 0 ? item.score.toFixed(1) : null,
      status: mapJikanStatus(item.status),
      anilistUrl: null,
      malUrl: item.url || null,
      trailerUrl,
    };
  }

  async function fetchAniListMetadata(target, signal) {
    let variables;
    if (target.anilistId) {
      variables = { id: target.anilistId };
    } else if (target.malId) {
      variables = { idMal: target.malId, ...(target.mediaType ? { type: target.mediaType } : {}) };
    } else {
      variables = { search: target.query, ...(target.mediaType ? { type: target.mediaType } : {}) };
    }

    const res = await fetch(ANILIST_GRAPHQL_URL, {
      method: 'POST',
      signal,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        query: ANILIST_MEDIA_QUERY,
        variables,
      }),
    });

    if (!res.ok) throw new Error(`AniList HTTP ${res.status}`);
    const payload = await res.json();
    const media = payload?.data?.Media;
    const skipRelevance = Boolean(target.anilistId || target.malId);
    return normalizeAniListMedia(media, skipRelevance ? '' : target.query);
  }

  async function fetchJikanMetadata(target, signal) {
    const jikanType = target.mediaType === 'MANGA' ? 'manga' : 'anime';
    if (target.malId) {
      const url = `${JIKAN_API_URL}/${jikanType}/${target.malId}`;
      const res = await fetch(url, { signal, headers: { Accept: 'application/json' } });
      if (!res.ok) throw new Error(`Jikan HTTP ${res.status}`);
      const payload = await res.json();
      return normalizeJikanMedia(payload?.data || null, jikanType, '');
    }

    if (!target.query) return null;
    const sfwParam = target.isAdult ? '' : '&sfw=true';
    const url = `${JIKAN_API_URL}/${jikanType}?q=${encodeURIComponent(target.query)}&limit=1${sfwParam}`;
    const res = await fetch(url, { signal, headers: { Accept: 'application/json' } });
    if (!res.ok) throw new Error(`Jikan HTTP ${res.status}`);
    const payload = await res.json();
    const item = Array.isArray(payload?.data) ? payload.data[0] : null;
    return normalizeJikanMedia(item, jikanType, target.query);
  }

  function getLocalizedWorkFormat(format) {
    if (!format) return '';
    const entry = WORK_FORMAT_LABELS[format];
    if (entry) return entry[state.lang] || entry.en;
    return format.replace(/_/g, ' ');
  }

  function getLocalizedWorkStatus(status) {
    if (!status) return '';
    const entry = WORK_STATUS_LABELS[status];
    if (!entry) return '';
    return state.lang === 'ar' ? entry.ar : entry.en;
  }

  function normalizeCompareText(str) {
    return String(str || '')
      .replace(/<[^>]*>/g, ' ')
      .replace(/[\u200B-\u200F\u202A-\u202E\u2066-\u2069]/g, '')
      .replace(/\s+/g, ' ')
      .replace(/[\s.…،,;:!?]+$/g, '')
      .trim()
      .toLowerCase();
  }

  function isDuplicateSummary(summaryText, workInfo) {
    if (!summaryText || !workInfo || typeof workInfo !== 'object') return false;
    const normSum = normalizeCompareText(summaryText);
    if (!normSum) return false;

    const candidates = [workInfo.description_ar, workInfo.description]
      .map(normalizeCompareText)
      .filter(Boolean);

    return candidates.some((normDesc) => {
      if (normSum === normDesc) return true;
      const shorter = normSum.length <= normDesc.length ? normSum : normDesc;
      const longer = normSum.length <= normDesc.length ? normDesc : normSum;
      if (shorter.length >= 40 && longer.includes(shorter)) {
        return shorter.length / longer.length >= 0.85;
      }
      return false;
    });
  }

  function extractYouTubeId(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string') return null;
    const trimmed = rawUrl.trim();
    if (!trimmed) return null;
    const idPattern = /^[A-Za-z0-9_-]{11}$/;
    if (idPattern.test(trimmed)) return trimmed;

    try {
      const parsed = new URL(trimmed);
      const host = parsed.hostname.replace(/^www\./i, '').toLowerCase();
      let candidate = '';
      if (host === 'youtu.be') {
        candidate = parsed.pathname.split('/').filter(Boolean)[0] || '';
      } else if (host === 'youtube.com' || host === 'm.youtube.com' || host === 'youtube-nocookie.com') {
        if (parsed.pathname === '/watch') {
          candidate = parsed.searchParams.get('v') || '';
        } else {
          const match = parsed.pathname.match(/^\/(?:embed|shorts|v|live)\/([A-Za-z0-9_-]{11})(?:[/?#]|$)/);
          candidate = match ? match[1] : '';
        }
      }
      return idPattern.test(candidate) ? candidate : null;
    } catch {
      return null;
    }
  }

  function resetTrailerPlayer() {
    if (dom.workTrailerPlayer) {
      dom.workTrailerPlayer.replaceChildren();
      delete dom.workTrailerPlayer.dataset.videoId;
      dom.workTrailerPlayer.classList.remove('is-playing');
    }
    if (dom.workTrailerWrap) {
      dom.workTrailerWrap.hidden = true;
    }
    if (dom.workTrailerFallback) {
      dom.workTrailerFallback.removeAttribute('href');
      dom.workTrailerFallback.textContent = '';
    }
  }

  function createPlaySvgIcon() {
    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('class', 'lite-youtube-play-icon');
    svg.setAttribute('width', '26');
    svg.setAttribute('height', '26');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'currentColor');
    svg.setAttribute('aria-hidden', 'true');
    const poly = document.createElementNS(svgNS, 'polygon');
    poly.setAttribute('points', '7 4 20 12 7 20 7 4');
    svg.appendChild(poly);
    return svg;
  }

  function renderLiteYouTubeThumbnail(videoId, titleText) {
    if (!dom.workTrailerPlayer || !videoId) return;
    dom.workTrailerPlayer.classList.remove('is-playing');
    dom.workTrailerPlayer.dataset.videoId = videoId;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lite-youtube-trigger';
    btn.setAttribute('aria-label', `${t('work_play_trailer')}${titleText ? `: ${titleText}` : ''}`);

    const img = document.createElement('img');
    img.src = `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`;
    img.alt = titleText || t('work_watch_trailer');
    img.loading = 'lazy';
    img.decoding = 'async';

    const playBadge = document.createElement('span');
    playBadge.className = 'lite-youtube-play';
    playBadge.setAttribute('aria-hidden', 'true');
    playBadge.appendChild(createPlaySvgIcon());

    btn.append(img, playBadge);
    btn.addEventListener('click', () => {
      if (!dom.workTrailerPlayer) return;
      const iframe = document.createElement('iframe');
      iframe.src = `https://www.youtube-nocookie.com/embed/${videoId}?autoplay=1&rel=0`;
      iframe.title = titleText || t('work_watch_trailer');
      iframe.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
      iframe.setAttribute('allow', 'autoplay; encrypted-media; picture-in-picture; fullscreen');
      iframe.setAttribute('allowfullscreen', '');
      dom.workTrailerPlayer.classList.add('is-playing');
      dom.workTrailerPlayer.replaceChildren(iframe);
    });

    dom.workTrailerPlayer.replaceChildren(btn);
  }

  function renderWorkTrailer(meta) {
    if (!dom.workTrailerWrap || !dom.workTrailerPlayer) return;
    const videoId = meta && meta.trailerVerified !== false ? extractYouTubeId(meta.trailerUrl) : null;
    if (!videoId) {
      resetTrailerPlayer();
      return;
    }

    dom.workTrailerWrap.hidden = false;
    renderLiteYouTubeThumbnail(videoId, meta.titleMain || '');
    if (dom.workTrailerFallback) {
      dom.workTrailerFallback.href = `https://www.youtube.com/watch?v=${videoId}`;
      dom.workTrailerFallback.textContent = t('work_watch_on_youtube');
    }
  }

  function formatValidScore(val) {
    if (val === null || val === undefined || val === '') return null;
    const num = Number(val);
    if (!Number.isFinite(num) || num <= 0) return null;
    const normalized = num > 10 ? num / 10 : num;
    return normalized.toFixed(1);
  }

  function normalizePrelinkedWorkInfo(article) {
    const wi = article && article.work_info;
    if (!wi || typeof wi !== 'object') return null;

    const titleMain = wi.title_en || wi.title_romaji || wi.title_native || '';
    const titleSub = wi.title_romaji && wi.title_romaji !== titleMain
      ? wi.title_romaji
      : (wi.title_native && wi.title_native !== titleMain ? wi.title_native : '');

    const format = wi.format ? String(wi.format).toUpperCase() : '';
    const isManga = format === 'MANGA'
      || format === 'MANHWA'
      || format === 'MANHUA'
      || format === 'ONE_SHOT'
      || format === 'NOVEL'
      || article.category === 'manga'
      || article.category === 'manhwa'
      || article.category === 'novel';

    let malScore = formatValidScore(wi.mal_score);
    let anilistScore = formatValidScore(wi.anilist_score);
    const imdbScore = formatValidScore(wi.imdb_score);

    if (!malScore && !anilistScore) {
      const legacyScore = formatValidScore(wi.score);
      if (legacyScore) {
        if ((wi.mal_url || wi.mal_id) && !(wi.anilist_url || wi.anilist_id)) {
          malScore = legacyScore;
        } else {
          anilistScore = legacyScore;
        }
      }
    }

    const rawDescAr = typeof wi.description_ar === 'string' ? wi.description_ar.trim() : '';
    const rawDescEn = typeof wi.description === 'string' ? wi.description.trim() : '';
    const description = state.lang === 'ar'
      ? (rawDescAr || rawDescEn)
      : (rawDescEn || rawDescAr);

    const sourceName = (wi.anilist_url || wi.anilist_id)
      ? 'AniList'
      : ((wi.mal_url || wi.mal_id) ? 'MyAnimeList' : 'AniList');

    return {
      sourceName,
      mediaType: isManga ? 'MANGA' : 'ANIME',
      cover: wi.cover_image || '',
      titleMain,
      titleSub,
      format,
      episodes: wi.episodes || null,
      chapters: wi.chapters || null,
      creator: wi.studio_or_author || '',
      creatorKind: isManga ? 'author' : 'studio',
      genres: Array.isArray(wi.genres) ? wi.genres.slice(0, 6) : [],
      malScore,
      anilistScore,
      imdbScore,
      score: malScore || anilistScore || imdbScore || null,
      description,
      descriptionAr: rawDescAr,
      descriptionEn: rawDescEn,
      status: wi.status || '',
      statusVerified: wi.status_verified,
      anilistUrl: wi.anilist_url || null,
      malUrl: wi.mal_url || null,
      trailerUrl: wi.trailer_url || null,
      trailerVerified: wi.trailer_verified,
    };
  }

  function renderWorkScorePills(meta) {
    if (!dom.workScoreBadge) return;
    const badgesContainer = dom.workScoreBadge.parentElement;
    if (!badgesContainer) return;

    badgesContainer.querySelectorAll('.work-score-badge-extra').forEach((el) => el.remove());

    const pills = [];
    if (meta.malScore) pills.push({ score: meta.malScore, source: 'MAL', primary: true });
    if (meta.anilistScore) pills.push({ score: meta.anilistScore, source: 'AniList', primary: !meta.malScore });
    if (meta.imdbScore) pills.push({ score: meta.imdbScore, source: 'IMDb', primary: !meta.malScore && !meta.anilistScore });

    if (pills.length === 0 && meta.score) {
      pills.push({ score: meta.score, source: meta.sourceName || 'Score', primary: true });
    }

    if (pills.length === 0) {
      dom.workScoreBadge.hidden = true;
      dom.workScoreBadge.classList.remove('work-score-secondary');
      return;
    }

    const first = pills[0];
    dom.workScoreBadge.hidden = false;
    dom.workScoreBadge.classList.toggle('work-score-secondary', !first.primary);
    dom.workScoreValue.textContent = `${first.score} / 10`;
    dom.workScoreSource.textContent = first.source;

    for (let i = 1; i < pills.length; i++) {
      const p = pills[i];
      const badge = document.createElement('span');
      badge.className = 'work-score-badge work-score-badge-extra work-score-secondary';

      const valSpan = document.createElement('span');
      valSpan.className = 'work-score-value';
      valSpan.textContent = `${p.score} / 10`;

      const srcSpan = document.createElement('span');
      srcSpan.className = 'work-score-source';
      srcSpan.textContent = p.source;

      badge.append(valSpan, srcSpan);
      badgesContainer.appendChild(badge);
    }
  }

  function renderWorkMetadata(meta) {
    if (!meta || !dom.workInfoCard) {
      if (dom.workInfoCard) {
        dom.workInfoCard.hidden = true;
        dom.workInfoCard.style.display = 'none';
      }
      return;
    }

    dom.workInfoCard.hidden = false;
    dom.workInfoCard.style.display = 'block';
    dom.workInfoSkeleton.hidden = true;
    dom.workInfoContent.hidden = false;

    dom.workInfoEyebrow.textContent = t('work_info_title');

    const statusText = getLocalizedWorkStatus(meta.status);
    if (statusText && meta.statusVerified !== false) {
      dom.workStatusBadge.hidden = false;
      dom.workStatusBadge.dataset.status = meta.status;
      dom.workStatusBadge.textContent = statusText;
    } else {
      dom.workStatusBadge.hidden = true;
    }

    renderWorkScorePills(meta);

    const safeWorkCoverUrl = sanitizeUrl(meta.cover);
    if (safeWorkCoverUrl) {
      dom.workPosterWrap.hidden = false;
      dom.workPoster.onerror = () => {
        dom.workPosterWrap.hidden = true;
        dom.workPoster.removeAttribute('src');
      };
      dom.workPoster.src = safeWorkCoverUrl;
      dom.workPoster.alt = meta.titleMain;
    } else {
      dom.workPosterWrap.hidden = true;
      dom.workPoster.removeAttribute('src');
    }

    dom.workTitleMain.dir = 'auto';
    dom.workTitleMain.textContent = meta.titleMain;
    if (meta.titleSub) {
      dom.workTitleSub.hidden = false;
      dom.workTitleSub.dir = 'auto';
      dom.workTitleSub.textContent = meta.titleSub;
    } else {
      dom.workTitleSub.hidden = true;
    }

    const factsFrag = document.createDocumentFragment();
    const facts = [];
    const formatLabel = getLocalizedWorkFormat(meta.format);
    if (formatLabel) facts.push([t('work_format'), formatLabel]);
    if (meta.episodes) facts.push([t('work_episodes'), String(meta.episodes)]);
    if (meta.chapters) facts.push([t('work_chapters'), String(meta.chapters)]);
    if (meta.creator) {
      facts.push([t(meta.creatorKind === 'author' ? 'work_author' : 'work_studio'), meta.creator]);
    }

    for (const [label, val] of facts) {
      const item = document.createElement('div');
      item.className = 'work-fact-item';
      const dt = document.createElement('dt');
      dt.textContent = label;
      const dd = document.createElement('dd');
      dd.textContent = val;
      item.append(dt, dd);
      factsFrag.appendChild(item);
    }
    dom.workFacts.replaceChildren(factsFrag);
    dom.workFacts.hidden = facts.length === 0;

    const genresFrag = document.createDocumentFragment();
    const genresList = meta.genres || [];
    for (const genre of genresList) {
      const tag = document.createElement('span');
      tag.className = 'work-genre-tag';
      tag.textContent = getGenreLabel(genre);
      genresFrag.appendChild(tag);
    }
    dom.workGenres.replaceChildren(genresFrag);
    dom.workGenres.hidden = genresList.length === 0;

    const safeAnilistUrl = sanitizeUrl(meta.anilistUrl, { allowedDomain: 'anilist.co' });
    if (safeAnilistUrl) {
      dom.workAnilistLink.hidden = false;
      dom.workAnilistLink.href = safeAnilistUrl;
      dom.workAnilistLink.textContent = t('work_view_anilist');
    } else {
      dom.workAnilistLink.removeAttribute('href');
      dom.workAnilistLink.hidden = true;
    }

    const safeMalUrl = sanitizeUrl(meta.malUrl, { allowedDomain: 'myanimelist.net' });
    if (safeMalUrl) {
      dom.workMalLink.hidden = false;
      dom.workMalLink.href = safeMalUrl;
      dom.workMalLink.textContent = t('work_view_mal');
    } else {
      dom.workMalLink.removeAttribute('href');
      dom.workMalLink.hidden = true;
    }

    const actionsWrap = dom.workAnilistLink?.parentElement;
    if (actionsWrap) {
      actionsWrap.hidden = !safeAnilistUrl && !safeMalUrl;
    }

    renderWorkTrailer(meta);

    let synopsisWrap = document.getElementById('work-synopsis-wrap');
    if (!synopsisWrap) {
      synopsisWrap = document.createElement('div');
      synopsisWrap.id = 'work-synopsis-wrap';
      synopsisWrap.className = 'work-synopsis';

      const synopsisHeading = document.createElement('h4');
      synopsisHeading.className = 'work-synopsis-title';

      const synopsisText = document.createElement('p');
      synopsisText.className = 'work-synopsis-text';
      synopsisText.dir = 'auto';

      synopsisWrap.append(synopsisHeading, synopsisText);
      dom.workInfoContent.appendChild(synopsisWrap);
    }

    if (meta.description) {
      synopsisWrap.hidden = false;
      synopsisWrap.querySelector('.work-synopsis-title').textContent = t('work_synopsis_title');
      const synopsisEl = synopsisWrap.querySelector('.work-synopsis-text');
      synopsisEl.dir = 'auto';
      synopsisEl.textContent = meta.description;
    } else {
      synopsisWrap.hidden = true;
      synopsisWrap.querySelector('.work-synopsis-text').textContent = '';
    }
  }

  async function loadWorkMetadata(article) {
    if (state.workMetaAbortController) {
      state.workMetaAbortController.abort();
      state.workMetaAbortController = null;
    }

    const requestId = ++state.workMetaRequestId;
    const targetArticleId = article && article.id ? article.id : null;
    const target = extractWorkTarget(article);

    if (!target || !dom.workInfoCard) {
      if (dom.workInfoCard) {
        dom.workInfoCard.hidden = true;
        dom.workInfoCard.style.display = 'none';
      }
      return;
    }

    const cacheKey = target.anilistId
      ? `id:${target.anilistId}`
      : (target.malId
        ? `mal:${target.mediaType || 'ALL'}:${target.malId}`
        : `${target.mediaType || 'ALL'}:${target.query.toLowerCase()}`);

    const cached = readWorkMetaCache(cacheKey);
    if (cached !== undefined) {
      if (requestId === state.workMetaRequestId && state.activeModalArticleId === targetArticleId) {
        renderWorkMetadata(cached);
        if (cached && Array.isArray(cached.genres) && cached.genres.length > 0) {
          renderModalTags(article, cached.genres);
        }
      }
      return;
    }

    const controller = new AbortController();
    state.workMetaAbortController = controller;

    dom.workInfoCard.hidden = false;
    dom.workInfoCard.style.display = 'block';
    dom.workInfoSkeleton.hidden = false;
    dom.workInfoContent.hidden = true;

    let result = null;
    try {
      result = await fetchAniListMetadata(target, controller.signal);
    } catch {
      if (controller.signal.aborted) return;
      result = null;
    }

    if (controller.signal.aborted || requestId !== state.workMetaRequestId || state.activeModalArticleId !== targetArticleId) {
      return;
    }

    if (!result && (target.query || target.malId)) {
      try {
        result = await fetchJikanMetadata(target, controller.signal);
      } catch {
        if (controller.signal.aborted) return;
        result = null;
      }
    }

    if (controller.signal.aborted || requestId !== state.workMetaRequestId || state.activeModalArticleId !== targetArticleId) {
      return;
    }

    if (result) {
      writeWorkMetaCache(cacheKey, result);
    }

    if (state.workMetaAbortController === controller) {
      state.workMetaAbortController = null;
    }

    renderWorkMetadata(result);
    if (result && Array.isArray(result.genres) && result.genres.length > 0) {
      renderModalTags(article, result.genres);
    }
  }

  function renderModalTags(article, genresOverride) {
    if (!dom.modalTags || !article) return;
    const tagsFrag = document.createDocumentFragment();
    if (article.category) {
      const catTag = document.createElement('span');
      catTag.className = 'modal-tag';
      catTag.textContent = getCategoryLabel(article.category);
      tagsFrag.appendChild(catTag);
    }
    const genres = Array.isArray(genresOverride)
      ? genresOverride
      : (Array.isArray(article.work_info?.genres) && article.work_info.genres.length > 0
        ? article.work_info.genres
        : (Array.isArray(article.genres) ? article.genres : []));
    for (const genre of genres) {
      const tag = document.createElement('span');
      tag.className = 'modal-tag';
      tag.textContent = getGenreLabel(genre);
      tagsFrag.appendChild(tag);
    }
    dom.modalTags.replaceChildren(tagsFrag);
  }

  function openArticleModal(article) {
    if (state.workMetaAbortController) {
      state.workMetaAbortController.abort();
      state.workMetaAbortController = null;
    }
    resetTrailerPlayer();
    state.activeModalArticle = article;
    state.activeModalArticleId = article && article.id ? article.id : null;
    syncUrlArticleId(article.id);
    dom.modalSource.textContent = article.source || getCategoryLabel(article.category);
    dom.modalTime.dateTime = article.published_at || '';
    dom.modalTime.textContent = formatAbsoluteTime(article.published_at);
    dom.modalTitle.dir = 'auto';
    dom.modalTitle.textContent = getArticleTitle(article);
    applyBookmarkButtonState(dom.modalBookmarkBtn, state.bookmarks.has(article.id));
    if (dom.modalShareBtn) {
      dom.modalShareBtn.setAttribute('aria-label', t('share_article'));
    }

    const workCover = (article.work_info && article.work_info.cover_image) ? String(article.work_info.cover_image).trim() : '';
    const sameAsWorkCover = Boolean(article.image && workCover && String(article.image).trim() === workCover);
    const safeModalImageUrl = sanitizeUrl(article.image);
    if (safeModalImageUrl && !sameAsWorkCover) {
      dom.modalPosterWrap.hidden = false;
      dom.modalPoster.src = safeModalImageUrl;
      dom.modalPoster.alt = getArticleTitle(article);
      dom.modalPoster.onerror = () => {
        dom.modalPosterWrap.hidden = true;
        dom.modalPoster.removeAttribute('src');
      };
    } else {
      dom.modalPosterWrap.hidden = true;
      dom.modalPoster.removeAttribute('src');
    }

    // Tags: Category + localized Genres (synced with work_info.genres when present)
    renderModalTags(article);

    const prelinkedMeta = normalizePrelinkedWorkInfo(article);
    const rawSummary = getArticleSummary(article).trim();
    const hideDuplicateSummary = Boolean(
      prelinkedMeta
      && prelinkedMeta.description
      && rawSummary
      && isDuplicateSummary(rawSummary, article.work_info)
    );

    if (!rawSummary || hideDuplicateSummary) {
      dom.modalSummary.hidden = true;
      dom.modalSummary.replaceChildren();
    } else {
      dom.modalSummary.hidden = false;
      dom.modalSummary.dir = 'auto';
      const summaryText = rawSummary;
      const summaryParagraphs = summaryText.split(/\n+/).filter(Boolean);
      const pFrag = document.createDocumentFragment();
      for (const para of summaryParagraphs) {
        const p = document.createElement('p');
        p.dir = 'auto';
        p.textContent = para;
        pFrag.appendChild(p);
      }
      dom.modalSummary.replaceChildren(pFrag);
    }

    const safeExternalUrl = sanitizeUrl(article.url);
    if (safeExternalUrl) {
      dom.modalExternalLink.href = safeExternalUrl;
      dom.modalExternalLink.hidden = false;
    } else {
      dom.modalExternalLink.removeAttribute('href');
      dom.modalExternalLink.hidden = true;
    }

    state.workMetaRequestId += 1;
    renderWorkMetadata(prelinkedMeta);

    if (typeof dom.articleModal.showModal === 'function') {
      if (!dom.articleModal.open) {
        dom.articleModal.showModal();
      }
    } else {
      dom.articleModal.setAttribute('open', '');
    }
  }

  function closeModal(dialog) {
    if (!dialog) return;
    if (dialog === dom.articleModal) {
      resetTrailerPlayer();
    }
    if (typeof dialog.close === 'function' && dialog.open) {
      dialog.close();
    } else {
      dialog.removeAttribute('open');
      if (dialog === dom.articleModal) {
        if (state.workMetaAbortController) {
          state.workMetaAbortController.abort();
          state.workMetaAbortController = null;
        }
        state.activeModalArticle = null;
        state.activeModalArticleId = null;
        state.workMetaRequestId += 1;
        syncUrlArticleId(null);
      }
    }
  }

  async function ensureArchiveIndex() {
    if (state.archiveIndex) return state.archiveIndex;
    if (state.archiveIndexPromise) return state.archiveIndexPromise;

    state.archiveIndexPromise = fetch('data/archive-index.json', { cache: 'no-cache' })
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
      populateGenreOptions();
      populateSourceOptions();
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
    state.contentKind = 'news';
    state.genre = 'all';
    state.source = 'all';
    state.query = '';
    state.visibleCount = PAGE_SIZE;

    dom.searchInput.value = '';
    dom.searchClear.hidden = true;
    dom.archiveBanner.hidden = true;

    if (dom.filterCategory) dom.filterCategory.value = 'all';
    if (dom.filterGenre) dom.filterGenre.value = 'all';
    if (dom.filterSource) dom.filterSource.value = 'all';
    const cleanUrl = buildCategoryUrl('all');
    if (cleanUrl !== window.location.pathname + window.location.search + window.location.hash) {
      window.history.pushState({ category: 'all' }, '', cleanUrl);
    }
    populateCategoryOptions();
    populateContentKindOptions();

    render();
  }

  /* ========================================================================
     Dedicated Full-Screen Saved Articles Page (#saved)
     ======================================================================== */

  function getSavedArticlesList() {
    const q = state.savedQuery.trim().toLowerCase();
    const list = Array.from(state.bookmarks.values())
      .map((item) => state.articleMap.get(item.id) || item)
      .filter((article) => !(state.nsfwMode === 'hide' && isAdultArticle(article)))
      .sort((a, b) => {
        const ta = new Date(a.saved_at || a.published_at || 0).getTime();
        const tb = new Date(b.saved_at || b.published_at || 0).getTime();
        return tb - ta;
      });

    if (!q) return list;
    return list.filter((article) => matchesQuery(article, q));
  }

  function renderSavedView() {
    if (!dom.savedView || !dom.savedGrid) return;
    updateSavedCountUI();

    const totalSaved = state.bookmarks.size;
    if (dom.savedClearAllBtn) {
      dom.savedClearAllBtn.hidden = totalSaved === 0;
    }

    const filtered = getSavedArticlesList();
    if (filtered.length === 0) {
      dom.savedGrid.hidden = true;
      dom.savedGrid.innerHTML = '';
      if (dom.savedEmptyState) {
        dom.savedEmptyState.hidden = false;
        const isSearching = totalSaved > 0 && state.savedQuery.trim() !== '';
        if (dom.savedEmptyTitle) {
          dom.savedEmptyTitle.textContent = isSearching ? t('saved_search_empty_title') : t('saved_empty_title');
        }
        if (dom.savedEmptyDesc) {
          dom.savedEmptyDesc.textContent = isSearching ? t('saved_search_empty_desc') : t('saved_empty_desc');
        }
      }
      return;
    }

    if (dom.savedEmptyState) dom.savedEmptyState.hidden = true;
    dom.savedGrid.hidden = false;

    const frag = document.createDocumentFragment();
    filtered.forEach((article, index) => {
      frag.appendChild(createNewsCard(article, index));
    });
    dom.savedGrid.replaceChildren(frag);
  }

  function openSavedView({ updateHash = true } = {}) {
    state.viewMode = 'saved';
    if (dom.filterBar) dom.filterBar.hidden = true;
    if (dom.feedView) dom.feedView.hidden = true;
    if (dom.savedView) dom.savedView.hidden = false;

    if (updateHash && window.location.hash !== '#saved') {
      try {
        window.history.pushState({ view: 'saved' }, '', `${window.location.pathname}${window.location.search}#saved`);
      } catch {
        window.location.hash = 'saved';
      }
    }

    renderSavedView();
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  function closeSavedView({ updateHash = true } = {}) {
    state.viewMode = 'feed';
    if (dom.savedView) dom.savedView.hidden = true;
    if (dom.filterBar) dom.filterBar.hidden = false;
    if (dom.feedView) dom.feedView.hidden = false;

    if (updateHash && window.location.hash === '#saved') {
      try {
        window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
      } catch {
        window.location.hash = '';
      }
    }

    render();
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  function handleHashRouting() {
    if (window.location.hash === '#saved') {
      if (state.viewMode !== 'saved') {
        openSavedView({ updateHash: false });
      }
    } else if (state.viewMode === 'saved') {
      closeSavedView({ updateHash: false });
    }
  }

  async function clearAllBookmarks() {
    if (state.bookmarks.size === 0) return;
    const ids = Array.from(state.bookmarks.keys());
    state.bookmarks.clear();
    writeBookmarks();
    updateSavedCountUI();

    for (const id of ids) {
      syncBookmarkButtons(id);
    }

    if (state.viewMode === 'saved') {
      renderSavedView();
    }
    showToast(t('saved_cleared_toast'));

    if (state.user && state.db) {
      try {
        const colRef = state.db.collection('users').doc(state.user.uid).collection('bookmarks');
        const snap = await colRef.get();
        if (!snap.empty) {
          const batch = state.db.batch();
          snap.docs.forEach((doc) => batch.delete(doc.ref));
          await batch.commit();
        }
      } catch (error) {
        console.warn('[Firestore] Bookmark cleanup failed:', error);
      }
    }
  }

  /* ========================================================================
     Non-Blocking Firebase Auth & Bidirectional Firestore Bookmark Sync
     ======================================================================== */

  function loadExternalScript(src) {
    return new Promise((resolve, reject) => {
      const safeSrc = sanitizeUrl(src);
      if (!safeSrc) {
        reject(new Error('Rejected external script URL'));
        return;
      }
      let parsedSrc;
      try {
        parsedSrc = new URL(safeSrc);
      } catch (_) {
        reject(new Error('Rejected external script URL'));
        return;
      }
      if (
        parsedSrc.protocol !== 'https:' ||
        parsedSrc.hostname !== 'www.gstatic.com' ||
        (parsedSrc.port && parsedSrc.port !== '443') ||
        parsedSrc.username ||
        parsedSrc.password ||
        parsedSrc.search ||
        parsedSrc.hash ||
        !/^\/firebasejs\/\d+\.\d+\.\d+\/firebase-(?:app|auth|firestore)-compat\.js$/.test(parsedSrc.pathname)
      ) {
        reject(new Error('Rejected external script URL'));
        return;
      }
      const scriptUrl = parsedSrc.href;
      const existing = document.querySelector(`script[src="${scriptUrl}"]`);
      if (existing) {
        if (existing.dataset.loaded === 'true') {
          resolve();
        } else {
          existing.addEventListener('load', () => resolve(), { once: true });
          existing.addEventListener('error', () => reject(new Error(`Failed to load ${src}`)), { once: true });
        }
        return;
      }
      const script = document.createElement('script');
      script.src = scriptUrl;
      script.async = true;
      script.addEventListener('load', () => {
        script.dataset.loaded = 'true';
        resolve();
      }, { once: true });
      script.addEventListener('error', () => reject(new Error(`Failed to load ${src}`)), { once: true });
      document.head.appendChild(script);
    });
  }

  if (window.__OTAKU_SECURITY_TEST_MODE__ === true) {
    Object.defineProperty(window, '__OTAKU_SECURITY_TEST_API__', {
      configurable: false,
      enumerable: false,
      value: Object.freeze({ sanitizeUrl, loadExternalScript }),
    });
  }

  function updateAuthUI() {
    if (!dom.authSignedOut || !dom.authSignedIn) return;
    const user = state.user;
    if (!user) {
      dom.authSignedOut.hidden = false;
      dom.authSignedIn.hidden = true;
      return;
    }

    dom.authSignedOut.hidden = true;
    dom.authSignedIn.hidden = false;

    const displayName = user.displayName || user.email || 'User';
    if (dom.authName) dom.authName.textContent = displayName;
    if (dom.authEmail) dom.authEmail.textContent = user.email || '';

    const safePhotoUrl = sanitizeUrl(user.photoURL);
    if (safePhotoUrl && dom.authAvatar) {
      dom.authAvatar.src = safePhotoUrl;
      dom.authAvatar.alt = displayName;
      dom.authAvatar.hidden = false;
      if (dom.authAvatarFallback) dom.authAvatarFallback.hidden = true;
      dom.authAvatar.onerror = () => {
        dom.authAvatar.hidden = true;
        if (dom.authAvatarFallback) {
          dom.authAvatarFallback.hidden = false;
          dom.authAvatarFallback.textContent = displayName.charAt(0).toUpperCase();
        }
      };
    } else {
      if (dom.authAvatar) dom.authAvatar.hidden = true;
      if (dom.authAvatarFallback) {
        dom.authAvatarFallback.hidden = false;
        dom.authAvatarFallback.textContent = displayName.charAt(0).toUpperCase();
      }
    }
  }

  async function syncBookmarksWithFirestore(uid) {
    if (!uid || !state.db) return;
    try {
      const colRef = state.db.collection('users').doc(uid).collection('bookmarks');
      const snap = await colRef.get();
      const remoteMap = new Map();
      snap.forEach((doc) => {
        const data = doc.data();
        if (data && (data.id || doc.id)) {
          const item = { ...data, id: data.id || doc.id };
          remoteMap.set(item.id, item);
        }
      });

      let localChanged = false;
      const toUpload = [];

      // Merge remote into local
      for (const [id, remoteItem] of remoteMap.entries()) {
        if (!state.bookmarks.has(id)) {
          state.bookmarks.set(id, remoteItem);
          localChanged = true;
        }
      }

      // Queue local-only items to upload to Firestore
      for (const [id, localItem] of state.bookmarks.entries()) {
        if (!remoteMap.has(id)) {
          toUpload.push([id, localItem]);
        }
      }

      if (toUpload.length > 0) {
        const batch = state.db.batch();
        for (const [id, item] of toUpload) {
          batch.set(colRef.doc(id), item, { merge: true });
        }
        await batch.commit();
      }

      if (localChanged) {
        writeBookmarks();
        updateSavedCountUI();
        for (const id of remoteMap.keys()) {
          syncBookmarkButtons(id);
        }
        if (state.viewMode === 'saved') {
          renderSavedView();
        }
      }
    } catch (error) {
      console.warn('[Firestore] Bookmark sync failed:', error);
    }
  }

  async function pushBookmarkToFirestore(articleId, payload) {
    if (!state.user || !state.db || !articleId) return;
    try {
      await state.db
        .collection('users')
        .doc(state.user.uid)
        .collection('bookmarks')
        .doc(articleId)
        .set(payload, { merge: true });
    } catch (error) {
      console.warn('[Firestore] Bookmark write failed:', error);
    }
  }

  async function deleteBookmarkFromFirestore(articleId) {
    if (!state.user || !state.db || !articleId) return;
    try {
      await state.db
        .collection('users')
        .doc(state.user.uid)
        .collection('bookmarks')
        .doc(articleId)
        .delete();
    } catch (error) {
      console.warn('[Firestore] Bookmark delete failed:', error);
    }
  }

  function initFirebaseNonBlocking() {
    if (state.firebaseInitPromise) return state.firebaseInitPromise;

    state.firebaseInitPromise = (async () => {
      const config = window.FIREBASE_CONFIG || window.firebaseConfig;
      if (!config || !config.apiKey) return false;

      try {
        const base = 'https://www.gstatic.com/firebasejs/10.14.1';
        await loadExternalScript(`${base}/firebase-app-compat.js`);
        await Promise.all([
          loadExternalScript(`${base}/firebase-auth-compat.js`),
          loadExternalScript(`${base}/firebase-firestore-compat.js`),
        ]);

        if (!window.firebase) return false;
        if (!window.firebase.apps.length) {
          window.firebase.initializeApp(config);
        }

        state.auth = window.firebase.auth();
        state.db = window.firebase.firestore();

        state.auth.getRedirectResult().catch(() => null);
        state.auth.onAuthStateChanged((user) => {
          const prevUid = state.user ? state.user.uid : null;
          state.user = user || null;
          updateAuthUI();
          if (user && user.uid !== prevUid) {
            syncBookmarksWithFirestore(user.uid);
          }
        });

        return true;
      } catch {
        return false;
      }
    })();

    return state.firebaseInitPromise;
  }

  async function handleGoogleSignIn() {
    if (!dom.googleSigninBtn) return;
    dom.googleSigninBtn.disabled = true;
    try {
      const ready = await initFirebaseNonBlocking();
      if (!ready || !state.auth || !window.firebase?.auth?.GoogleAuthProvider) {
        showToast(t('auth_error_toast'));
        return;
      }

      const provider = new window.firebase.auth.GoogleAuthProvider();
      try {
        await state.auth.signInWithPopup(provider);
        showToast(t('signed_in_toast'));
      } catch (err) {
        const code = err && err.code ? String(err.code) : '';
        if (
          code === 'auth/popup-blocked' ||
          code === 'auth/operation-not-supported-in-this-web-view' ||
          code === 'auth/cancelled-popup-request'
        ) {
          await state.auth.signInWithRedirect(provider);
        } else if (code !== 'auth/popup-closed-by-user') {
          showToast(t('auth_error_toast'));
        }
      }
    } catch {
      showToast(t('auth_error_toast'));
    } finally {
      dom.googleSigninBtn.disabled = false;
    }
  }

  async function handleGoogleSignOut() {
    if (!state.auth) return;
    try {
      await state.auth.signOut();
      showToast(t('signed_out_toast'));
    } catch {
      showToast(t('auth_error_toast'));
    }
  }

  async function refreshFeedNow() {
    if (!dom.refreshFeedBtn || dom.refreshFeedBtn.disabled) return;
    dom.refreshFeedBtn.disabled = true;
    dom.refreshFeedBtn.classList.add('is-refreshing');
    const labelSpan = dom.refreshFeedBtn.querySelector('span[data-i18n="refresh_feed"]');
    if (labelSpan) labelSpan.textContent = t('refreshing_feed');
    dom.feedSyncState.textContent = t('syncing_bg');

    let anySuccess = false;

    try {
      const [latestRes, feedRes] = await Promise.allSettled([
        fetch('data/latest.json', { cache: 'no-cache' }),
        fetch('data/feed.json', { cache: 'no-cache' }),
      ]);

      for (const res of [latestRes, feedRes]) {
        if (res.status === 'fulfilled' && res.value.ok) {
          const data = await res.value.json();
          if (data.last_updated) {
            state.lastUpdated = data.last_updated;
          }
          mergeArticles(data.articles);
          anySuccess = true;
        }
      }

      if (anySuccess) {
        updateCategoryCounts();
        populateGenreOptions();
      populateSourceOptions();
        updateLastUpdatedUI();
        updateStatsUI();
        if (state.viewMode === 'saved') {
          renderSavedView();
        } else {
          render();
        }
        dom.feedSyncState.textContent = t('sync_complete');
        showToast(t('feed_refreshed'));
      } else {
        dom.feedSyncState.textContent = t('sync_error');
        showToast(t('sync_error'));
      }
    } catch {
      dom.feedSyncState.textContent = t('sync_error');
      showToast(t('sync_error'));
    } finally {
      dom.refreshFeedBtn.disabled = false;
      dom.refreshFeedBtn.classList.remove('is-refreshing');
      if (labelSpan) labelSpan.textContent = t('refresh_feed');
    }
  }

  function bindEvents() {
    // Expandable Search Bar
    if (dom.searchToggle && dom.searchPanel) {
      dom.searchToggle.addEventListener('click', () => {
        if (dom.searchPanel.hidden) {
          openSearchPanel();
        } else {
          closeSearchPanel();
        }
      });
    }

    dom.searchClose?.addEventListener('click', closeSearchPanel);


    const ozInput = document.getElementById('oz-search-input');
    const ozToggle = document.getElementById('oz-search-toggle');
    if (ozInput && ozToggle) {
      let ozSearchTimer = null;
      const updateOzPlaceholder = () => {
        const isRtl = document.documentElement.dir === 'rtl' || document.documentElement.lang === 'ar';
        ozInput.placeholder = isRtl ? 'ابحث عن خبر...' : 'Search news...';
      };
      updateOzPlaceholder();
      new MutationObserver(updateOzPlaceholder).observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['dir', 'lang'],
      });

      const applyOzSearch = (rawValue, immediate = false) => {
        const value = rawValue || '';
        if (dom.searchInput) dom.searchInput.value = value;
        if (dom.searchClear) dom.searchClear.hidden = value.length === 0;
        clearTimeout(ozSearchTimer);
        const run = () => {
          state.query = value.trim();
          state.visibleCount = PAGE_SIZE;
          if (!state.query && dom.archiveBanner) dom.archiveBanner.hidden = true;
          render();
          if (typeof searchArchiveOnDemand === 'function') searchArchiveOnDemand(state.query);
        };
        if (immediate) run();
        else ozSearchTimer = setTimeout(run, 250);
      };

      ozInput.addEventListener('input', () => applyOzSearch(ozInput.value));
      ozToggle.addEventListener('change', () => {
        if (!ozToggle.checked) {
          setTimeout(() => ozInput.focus(), 180);
        } else if (ozInput.value || state.query) {
          ozInput.value = '';
          applyOzSearch('', true);
        }
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !ozToggle.checked) {
          ozToggle.checked = true;
          ozInput.blur();
          ozToggle.focus();
        }
      });
      const ozSearchBox = document.getElementById('oz-search-box');
      document.addEventListener('click', (e) => {
        if (!ozToggle.checked && ozSearchBox && !ozSearchBox.contains(e.target)) {
          ozToggle.checked = true;
          ozInput.blur();
        }
      });
    }
    dom.searchClear?.addEventListener('click', () => {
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
    dom.modalClose.addEventListener('click', () => closeModal(dom.articleModal));

    // Backdrop tap-to-close for both <dialog> modals
    [dom.articleModal].filter(Boolean).forEach((dialog) => {
      dialog.addEventListener('click', (e) => {
        if (e.target === dialog) {
          closeModal(dialog);
        }
      });
    });

    dom.articleModal.addEventListener('close', () => {
      resetTrailerPlayer();
      if (state.workMetaAbortController) {
        state.workMetaAbortController.abort();
        state.workMetaAbortController = null;
      }
      state.activeModalArticle = null;
      state.activeModalArticleId = null;
      state.workMetaRequestId += 1;
      syncUrlArticleId(null);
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
        populateCategoryOptions();
        populateGenreOptions();
      populateSourceOptions();
        state.visibleCount = PAGE_SIZE;
        render();
        if (state.viewMode === 'saved') {
          renderSavedView();
        }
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

    // 3-Dropdown Filter Controls
    dom.filterCategory.addEventListener('change', (e) => {
      navigateToCategory(e.target.value || 'all');
    });

    window.addEventListener('popstate', () => {
      const cat = readCategoryFromUrl();
      if (cat !== state.category) {
        state.category = cat;
        state.visibleCount = PAGE_SIZE;
        if (dom.filterCategory) dom.filterCategory.value = cat;
        document.querySelectorAll('[data-sb-category]').forEach((el) => {
          el.classList.toggle('is-active', el.dataset.sbCategory === cat);
        });
        if (state.viewMode === 'saved') closeSavedView();
        else render();
        window.scrollTo({ top: 0, behavior: 'auto' });
      }
    });

    dom.filterGenre.addEventListener('change', (e) => {
      state.genre = e.target.value || 'all';
      state.visibleCount = PAGE_SIZE;
      render();
    });

    dom.filterSource.addEventListener('change', (e) => {
      state.source = e.target.value || 'all';
      state.visibleCount = PAGE_SIZE;
      render();
    });

    // Modal Bookmark & Share
    dom.modalBookmarkBtn.addEventListener('click', () => {
      if (state.activeModalArticle) {
        toggleBookmark(state.activeModalArticle);
      }
    });

    dom.modalShareBtn.addEventListener('click', () => {
      if (state.activeModalArticle) {
        shareArticle(state.activeModalArticle);
      }
    });

    // Reset Filters
    dom.resetFilters.addEventListener('click', resetAllFilters);
    dom.emptyResetBtn.addEventListener('click', resetAllFilters);

    // Load More Pagination
    dom.loadMoreBtn.addEventListener('click', () => {
      state.visibleCount += PAGE_SIZE;
      render();
    });

    // Settings: Saved Articles Navigation, Auth & Manual Refresh
    if (dom.openSavedPageBtn) {
      dom.openSavedPageBtn.addEventListener('click', () => {
        if (window.innerWidth < 1024) document.getElementById('otakuSidebarClose')?.click();
        openSavedView();
      });
    }

    if (dom.googleSigninBtn) {
      dom.googleSigninBtn.addEventListener('click', handleGoogleSignIn);
    }

    if (dom.googleSignoutBtn) {
      dom.googleSignoutBtn.addEventListener('click', handleGoogleSignOut);
    }

    if (dom.refreshFeedBtn) {
      dom.refreshFeedBtn.addEventListener('click', refreshFeedNow);
    }

    // Saved Page Controls & Hash Routing
    if (dom.savedBackBtn) {
      dom.savedBackBtn.addEventListener('click', () => closeSavedView());
    }
    if (dom.savedEmptyBackBtn) {
      dom.savedEmptyBackBtn.addEventListener('click', () => closeSavedView());
    }
    if (dom.savedClearAllBtn) {
      dom.savedClearAllBtn.addEventListener('click', clearAllBookmarks);
    }
    if (dom.savedSearchInput) {
      dom.savedSearchInput.addEventListener('input', (e) => {
        state.savedQuery = e.target.value;
        if (dom.savedSearchClear) {
          dom.savedSearchClear.hidden = state.savedQuery.length === 0;
        }
        renderSavedView();
      });
    }
    if (dom.savedSearchClear) {
      dom.savedSearchClear.addEventListener('click', () => {
        state.savedQuery = '';
        if (dom.savedSearchInput) {
          dom.savedSearchInput.value = '';
          dom.savedSearchInput.focus();
        }
        dom.savedSearchClear.hidden = true;
        renderSavedView();
      });
    }

    window.addEventListener('hashchange', handleHashRouting);
    window.addEventListener('popstate', handleHashRouting);

    try {
      if ('scrollRestoration' in window.history) {
        window.history.scrollRestoration = 'manual';
      }
      if (window.location.hash === '#saved') {
        window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
      }
      if (typeof state !== 'undefined' && state.viewMode === 'saved' && typeof closeSavedView === 'function') {
        closeSavedView({ updateHash: false });
      }
      window.scrollTo(0, 0);
    } catch {
      // Ignore history API errors in restricted contexts
    }
    // ========== Otaku Sidebar (RTL/LTR Drawer + Dropdowns) ==========
    const otakuSidebar = document.getElementById('otakuSidebar');
    const otakuSbToggle = document.getElementById('otakuSidebarToggle');
    const otakuSbClose = document.getElementById('otakuSidebarClose');
    const otakuSbOverlay = document.getElementById('otakuSidebarOverlay');

    function openOtakuSidebar() {
      if (!otakuSidebar) return;
      otakuSidebar.classList.add('is-open');
      otakuSbToggle?.setAttribute('aria-expanded', 'true');
      if (otakuSbOverlay) {
        otakuSbOverlay.hidden = false;
        requestAnimationFrame(() => otakuSbOverlay.classList.add('is-visible'));
      }
      document.body.style.overflow = 'hidden';
      requestAnimationFrame(() => otakuSbClose?.focus());
    }

    function closeOtakuSidebar({ restoreFocus = true } = {}) {
      if (!otakuSidebar) return;
      otakuSidebar.classList.remove('is-open');
      otakuSbToggle?.setAttribute('aria-expanded', 'false');
      if (otakuSbOverlay) {
        otakuSbOverlay.classList.remove('is-visible');
        setTimeout(() => { otakuSbOverlay.hidden = true; }, 200);
      }
      document.body.style.overflow = '';
      if (restoreFocus) otakuSbToggle?.focus();
    }

    otakuSbToggle?.addEventListener('click', () => {
      otakuSidebar?.classList.contains('is-open') ? closeOtakuSidebar() : openOtakuSidebar();
    });
    otakuSbClose?.addEventListener('click', () => closeOtakuSidebar());
    otakuSbOverlay?.addEventListener('click', () => closeOtakuSidebar());
    document.addEventListener('keydown', (e) => {
      if (!otakuSidebar?.classList.contains('is-open')) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        closeOtakuSidebar();
        return;
      }
      if (e.key === 'Tab') {
        const focusable = [...otakuSidebar.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )].filter((el) => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
        if (!focusable.length) {
          e.preventDefault();
          otakuSbClose?.focus();
          return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && (document.activeElement === first || !otakuSidebar.contains(document.activeElement))) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && (document.activeElement === last || !otakuSidebar.contains(document.activeElement))) {
          e.preventDefault();
          first.focus();
        }
      }
    });

    otakuSidebar?.querySelectorAll('.otaku-sub-toggle').forEach((btn) => {
      btn.addEventListener('click', () => {
        const sub = document.getElementById(btn.getAttribute('aria-controls'));
        if (!sub) return;
        const next = btn.getAttribute('aria-expanded') !== 'true';
        btn.setAttribute('aria-expanded', String(next));
        sub.classList.toggle('is-open', next);
      });
    });

    otakuSidebar?.querySelectorAll('[data-sb-category]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const cat = btn.dataset.sbCategory || 'all';
        navigateToCategory(cat);
        if (window.innerWidth < 1024) closeOtakuSidebar();
      });
    });

    otakuSidebar?.querySelectorAll('[data-sb-content-kind]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const kind = btn.dataset.sbContentKind || 'news';
        state.contentKind = kind;
        state.visibleCount = PAGE_SIZE;
        if (state.viewMode === 'saved') closeSavedView();
        else render();
        populateContentKindOptions();
        if (window.innerWidth < 1024) closeOtakuSidebar();
      });
    });
  }

  async function resolveDeepLinkFromArchive(articleId) {
    if (!articleId) return null;
    const index = await ensureArchiveIndex();
    if (!index || !Array.isArray(index.articles)) return null;

    const entry = index.articles.find((item) => item && item.id === articleId);
    if (!entry || !entry.month) return null;

    if (!state.loadedMonths.has(entry.month)) {
      try {
        const res = await fetch(`data/archive/${entry.month}.json`);
        if (!res.ok) return null;
        const data = await res.json();
        state.loadedMonths.add(entry.month);
        mergeArticles(data.articles);
      } catch {
        return null;
      }
    }

    return state.articleMap.get(articleId) || null;
  }

  function tryOpenDeepLinkedArticle() {
    if (!state.deepLinkId || state.deepLinkHandled) return false;
    const match = state.articleMap.get(state.deepLinkId);
    if (!match) return false;
    state.deepLinkHandled = true;
    openArticleModal(match);
    return true;
  }

  async function loadProgressiveFeed() {
    state.deepLinkId = new URLSearchParams(window.location.search).get('id');
    dom.feedSyncState.textContent = t('syncing_fast');

    // Stage 1: Immediate latest.json render
    try {
      const latestRes = await fetch('data/latest.json', { cache: 'no-cache' });
      if (latestRes.ok) {
        const latestData = await latestRes.json();
        if (latestData.last_updated) {
          state.lastUpdated = latestData.last_updated;
        }
        mergeArticles(latestData.articles);
        updateCategoryCounts();
        populateGenreOptions();
      populateSourceOptions();
        updateLastUpdatedUI();
        updateStatsUI();
        render();
        tryOpenDeepLinkedArticle();
      }
    } catch {
      // Proceed to full feed fallback
    }

    // Stage 2: Silent background fetch of feed.json
    dom.feedSyncState.textContent = t('syncing_bg');
    try {
      const feedRes = await fetch('data/feed.json', { cache: 'no-cache' });
      if (!feedRes.ok) throw new Error(`HTTP ${feedRes.status}`);
      const feedData = await feedRes.json();

      if (feedData.last_updated) {
        state.lastUpdated = feedData.last_updated;
      }

      const changed = mergeArticles(feedData.articles);
      updateCategoryCounts();
      populateGenreOptions();
      populateSourceOptions();
      updateLastUpdatedUI();
      updateStatsUI();

      if (changed || dom.skeletonGrid.hidden === false) {
        render();
      }

      tryOpenDeepLinkedArticle();
      dom.feedSyncState.textContent = t('sync_complete');
    } catch {
      dom.feedSyncState.textContent = state.articles.length > 0 ? t('sync_complete') : t('sync_error');
      if (state.articles.length === 0) {
        render();
      }
    }

    if (state.deepLinkId && !state.deepLinkHandled) {
      const archived = await resolveDeepLinkFromArchive(state.deepLinkId);
      if (archived) {
        state.deepLinkHandled = true;
        openArticleModal(archived);
      }
    }
  }

  function init() {
    cacheDom();
    state.category = readCategoryFromUrl();
    applyTheme();
    applyNsfw();
    applyLanguage();
    updateSavedCountUI();
    updateAuthUI();
    bindEvents();
    handleHashRouting();
    loadProgressiveFeed();
    // Initialize Firebase asynchronously without blocking initial feed render
    setTimeout(() => {
      initFirebaseNonBlocking();
    }, 0);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
/* OZ Theme Toggle Bind */
(() => {
  const key = (typeof STORAGE_KEYS !== 'undefined' && STORAGE_KEYS.theme) ? STORAGE_KEYS.theme : 'otaku_pulse_theme';
  const btn = document.getElementById('oz-theme-toggle');
  if (!btn) return;
  const media = window.matchMedia('(prefers-color-scheme: light)');
  const resolveTheme = () => {
    const saved = localStorage.getItem(key);
    if (saved === 'light' || saved === 'dark') return saved;
    return media.matches ? 'light' : 'dark';
  };
  const applyTheme = (theme, persist = false) => {
    document.documentElement.setAttribute('data-theme', theme);
    btn.setAttribute('aria-checked', String(theme === 'light'));
    btn.dataset.themeState = theme;
    if (persist) localStorage.setItem(key, theme);
  };
  applyTheme(resolveTheme(), false);
  btn.addEventListener('click', () => {
    const current = document.documentElement.getAttribute('data-theme') || resolveTheme();
    applyTheme(current === 'dark' ? 'light' : 'dark', true);
  });
  media.addEventListener('change', () => {
    if (!localStorage.getItem(key)) applyTheme(media.matches ? 'light' : 'dark', false);
  });
})();
/* OZ Radio Sync */
(() => {
  const syncRadios = () => {
    const lang = localStorage.getItem('otaku_pulse_lang') || (document.documentElement.lang === 'en' ? 'en' : 'ar');
    const theme = localStorage.getItem('otaku_pulse_theme') || document.documentElement.getAttribute('data-theme') || 'dark';
    const nsfw = localStorage.getItem('otaku_pulse_nsfw') || 'hide';
    document.querySelectorAll('input[data-setting-lang]').forEach(el => { el.checked = el.dataset.settingLang === lang; });
    document.querySelectorAll('input[data-setting-theme]').forEach(el => { el.checked = el.dataset.settingTheme === theme; });
    document.querySelectorAll('input[data-setting-nsfw]').forEach(el => { el.checked = el.dataset.settingNsfw === nsfw; });
  };

  document.addEventListener('change', (e) => {
    const t = e.target;
    if (!(t instanceof HTMLInputElement) || t.type !== 'radio') return;
    if (t.dataset.settingLang) {
      localStorage.setItem('otaku_pulse_lang', t.dataset.settingLang);
      document.documentElement.lang = t.dataset.settingLang;
      document.documentElement.dir = t.dataset.settingLang === 'en' ? 'ltr' : 'rtl';
    }
    if (t.dataset.settingTheme) {
      localStorage.setItem('otaku_pulse_theme', t.dataset.settingTheme);
      document.documentElement.setAttribute('data-theme', t.dataset.settingTheme);
      const btn = document.getElementById('oz-theme-toggle');
      if (btn) btn.setAttribute('aria-checked', String(t.dataset.settingTheme === 'light'));
    }
    if (t.dataset.settingNsfw) {
      localStorage.setItem('otaku_pulse_nsfw', t.dataset.settingNsfw);
      document.body.setAttribute('data-nsfw', t.dataset.settingNsfw);
    }
  });

  syncRadios();
})();

if ('serviceWorker' in navigator) {
  const registerSw = () => {
    navigator.serviceWorker.register('/sw.js').catch((error) => {
      const reason = error && error.name ? error.name : 'UnknownError';
      console.warn('[PWA] Service worker registration failed:', reason);
    });
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', registerSw, { once: true });
  } else {
    registerSw();
  }
}
