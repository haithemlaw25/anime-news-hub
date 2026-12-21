from pathlib import Path
import re

ROOT = Path(".")
INDEX_PATH = ROOT / "public" / "index.html"
CSS_PATH = ROOT / "public" / "css" / "style.css"
JS_PATH = ROOT / "public" / "js" / "app.js"

# ================= 1) public/index.html =================
html = INDEX_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")

# أ) استبدال زر الترس بزر فتح القائمة الجانبية للموبايل
old_settings_btn_pattern = re.compile(
    r'<button\s+id="settings-toggle"[\s\S]*?</button>',
    re.MULTILINE,
)
new_sidebar_btn = '''<button
          id="otakuSidebarToggle"
          class="header-icon-btn otaku-sidebar-toggle"
          type="button"
          aria-label="فتح القائمة الجانبية"
          aria-expanded="false"
          aria-controls="otakuSidebar"
        >
          <svg class="icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M4 7h16M4 12h16M4 17h12"/>
          </svg>
        </button>'''

if not old_settings_btn_pattern.search(html):
    raise SystemExit("لم يتم العثور على زر #settings-toggle في index.html")
html = old_settings_btn_pattern.sub(new_sidebar_btn, html, count=1)

# ب) إضافة القائمة الجانبية بعد </header>
sidebar_html = '''
  <!-- Sidebar Overlay (Mobile) -->
  <div id="otakuSidebarOverlay" class="otaku-sidebar-overlay" hidden></div>

  <!-- RTL/LTR Sidebar Drawer -->
  <aside id="otakuSidebar" class="otaku-sidebar" aria-label="القائمة الجانبية">
    <div class="otaku-sidebar-inner">
      <div class="otaku-sidebar-header">
        <a href="#top" class="otaku-sidebar-brand">
          <span class="otaku-brand-dot" aria-hidden="true"></span>
          <span data-lang-only="ar">نبض الأوتاكو</span>
          <span data-lang-only="en">Otaku Pulse</span>
        </a>
        <button type="button" id="otakuSidebarClose" class="otaku-sidebar-close" aria-label="إغلاق القائمة">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <path d="M6 6l12 12M18 6L6 18"/>
          </svg>
        </button>
      </div>

      <nav class="otaku-sidebar-nav">
        <ul class="otaku-menu">
          <li>
            <button type="button" class="otaku-menu-link is-active" data-sb-category="all">
              <svg class="otaku-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M10 6.025A7.5 7.5 0 1 0 17.975 14H10V6.025Z"/>
                <path d="M13.5 3c-.169 0-.334.014-.5.025V11h7.975c.011-.166.025-.331.025-.5A7.5 7.5 0 0 0 13.5 3Z"/>
              </svg>
              <span class="otaku-menu-text" data-ar="كل الأخبار" data-en="All News">كل الأخبار</span>
              <span class="otaku-badge otaku-badge-muted" id="otaku-cat-count-all">0</span>
            </button>
          </li>

          <li class="otaku-has-sub">
            <button type="button" class="otaku-menu-link otaku-sub-toggle" aria-expanded="true" aria-controls="otakuSubCategories">
              <svg class="otaku-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M4 6h7v5H4zM13 6h7v5h-7zM4 13h7v5H4zM13 13h7v5h-7z"/>
              </svg>
              <span class="otaku-menu-text" data-ar="التصنيفات" data-en="Categories">التصنيفات</span>
              <svg class="otaku-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="m19 9-7 7-7-7"/>
              </svg>
            </button>
            <ul id="otakuSubCategories" class="otaku-submenu is-open">
              <li><button type="button" class="otaku-sub-link" data-sb-category="anime"><span data-ar="أنمي" data-en="Anime">أنمي</span><span class="otaku-sub-count" id="otaku-cat-count-anime">0</span></button></li>
              <li><button type="button" class="otaku-sub-link" data-sb-category="manga"><span data-ar="مانغا" data-en="Manga">مانغا</span><span class="otaku-sub-count" id="otaku-cat-count-manga">0</span></button></li>
              <li><button type="button" class="otaku-sub-link" data-sb-category="manhwa"><span data-ar="مانهوا" data-en="Manhwa">مانهوا</span><span class="otaku-sub-count" id="otaku-cat-count-manhwa">0</span></button></li>
              <li><button type="button" class="otaku-sub-link" data-sb-category="donghua"><span data-ar="دونغهوا" data-en="Donghua">دونغهوا</span><span class="otaku-sub-count" id="otaku-cat-count-donghua">0</span></button></li>
              <li><button type="button" class="otaku-sub-link" data-sb-category="novel"><span data-ar="روايات" data-en="Novels">روايات</span><span class="otaku-sub-count" id="otaku-cat-count-novel">0</span></button></li>
            </ul>
          </li>

          <li class="otaku-has-sub">
            <button type="button" class="otaku-menu-link otaku-sub-toggle" aria-expanded="false" aria-controls="otakuSubSources">
              <svg class="otaku-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="9"/>
                <path d="M3.6 9h16.8M3.6 15h16.8M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/>
              </svg>
              <span class="otaku-menu-text" data-ar="المصادر" data-en="Sources">المصادر</span>
              <svg class="otaku-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="m19 9-7 7-7-7"/>
              </svg>
            </button>
            <ul id="otakuSubSources" class="otaku-submenu" dir="auto">
              <li><button type="button" class="otaku-sub-link is-active" data-sb-source="all"><span>كل المصادر</span></button></li>
            </ul>
          </li>

          <li>
            <button type="button" class="otaku-menu-link" id="open-saved-page-btn">
              <svg class="otaku-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>
              </svg>
              <span class="otaku-menu-text" data-i18n="saved_articles_nav">الأخبار المحفوظة</span>
              <span class="otaku-badge" id="settings-saved-count">0</span>
            </button>
          </li>
        </ul>

        <div class="otaku-divider"></div>

        <div class="otaku-settings-section">
          <p class="otaku-section-title" data-i18n="settings_title">الإعدادات</p>

          <div class="otaku-setting-block">
            <span class="setting-label" data-i18n="setting_account">الحساب والمزامنة</span>
            <div class="account-card" id="account-card">
              <div class="auth-signed-out" id="auth-signed-out">
                <button type="button" class="google-signin-btn" id="google-signin-btn">
                  <svg class="google-g-icon" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                    <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"/>
                    <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"/>
                    <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"/>
                    <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"/>
                  </svg>
                  <span data-i18n="google_sign_in">تسجيل الدخول بحساب Google</span>
                </button>
              </div>

              <div class="auth-signed-in" id="auth-signed-in" hidden>
                <div class="auth-user-row">
                  <div class="auth-avatar-wrap">
                    <img id="auth-avatar" src="" alt="" hidden>
                    <span class="auth-avatar-fallback" id="auth-avatar-fallback" aria-hidden="true">U</span>
                  </div>
                  <div class="auth-user-meta">
                    <strong class="auth-user-name" id="auth-name"></strong>
                    <span class="auth-user-email" id="auth-email"></span>
                  </div>
                </div>
                <button type="button" class="auth-signout-btn" id="google-signout-btn" data-i18n="sign_out">تسجيل الخروج</button>
              </div>
            </div>
          </div>

          <div class="otaku-setting-block">
            <span class="setting-label" data-i18n="setting_language">اللغة</span>
            <div class="segmented-control" role="group" aria-label="اللغة" data-i18n-aria="setting_language">
              <button type="button" class="seg-btn is-active" data-setting-lang="ar" aria-pressed="true">العربية</button>
              <button type="button" class="seg-btn" data-setting-lang="en" aria-pressed="false">English</button>
            </div>
          </div>

          <div class="otaku-setting-block">
            <span class="setting-label" data-i18n="setting_theme">المظهر</span>
            <div class="segmented-control segmented-3" role="group" aria-label="المظهر" data-i18n-aria="setting_theme">
              <button type="button" class="seg-btn is-active" data-setting-theme="auto" aria-pressed="true" data-i18n="theme_auto">تلقائي</button>
              <button type="button" class="seg-btn" data-setting-theme="dark" aria-pressed="false" data-i18n="theme_dark">داكن</button>
              <button type="button" class="seg-btn" data-setting-theme="light" aria-pressed="false" data-i18n="theme_light">فاتح</button>
            </div>
          </div>

          <div class="otaku-setting-block">
            <span class="setting-label" data-i18n="setting_nsfw">محتوى +18</span>
            <div class="segmented-control segmented-3" role="group" aria-label="محتوى +18" data-i18n-aria="setting_nsfw">
              <button type="button" class="seg-btn is-active" data-setting-nsfw="hide" aria-pressed="true" data-i18n="nsfw_hide">إخفاء</button>
              <button type="button" class="seg-btn" data-setting-nsfw="blur" aria-pressed="false" data-i18n="nsfw_blur">تغبيش</button>
              <button type="button" class="seg-btn" data-setting-nsfw="show" aria-pressed="false" data-i18n="nsfw_show">إظهار</button>
            </div>
          </div>

          <button type="button" class="refresh-feed-btn" id="refresh-feed-btn">
            <svg class="icon refresh-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/>
              <path d="M21 3v5h-5"/>
              <path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/>
              <path d="M8 16H3v5"/>
            </svg>
            <span data-i18n="refresh_feed">تحديث الأخبار الآن</span>
          </button>
        </div>
      </nav>
    </div>
  </aside>
'''

if 'id="otakuSidebar"' not in html:
    if "</header>" not in html:
        raise SystemExit("لم يتم العثور على </header> في index.html")
    html = html.replace("</header>", "</header>\n" + sidebar_html, 1)

# ج) حذف نافذة الإعدادات القديمة (#settingsModal) بالكامل مع قسم الإحصائيات
old_modal_pattern = re.compile(
    r'\s*<!--\s*Settings Bottom Sheet / Modal\s*-->\s*<dialog[^>]*id="settingsModal"[\s\S]*?</dialog>',
    re.MULTILINE,
)
if old_modal_pattern.search(html):
    html = old_modal_pattern.sub("", html, count=1)
else:
    fallback_modal_pattern = re.compile(r'\s*<dialog[^>]*id="settingsModal"[\s\S]*?</dialog>', re.MULTILINE)
    html = fallback_modal_pattern.sub("", html, count=1)

INDEX_PATH.write_text(html, encoding="utf-8")
print("OK: public/index.html")

# ================= 2) public/css/style.css =================
css = CSS_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
sidebar_css = '''

/* ==========================================================================
   Otaku Sidebar (Vanilla CSS - RTL/LTR + Dark/Light Compatible)
   ========================================================================== */
:root {
  --otaku-sb-width: 280px;
}

.otaku-sidebar-overlay {
  position: fixed;
  inset: 0;
  background: var(--backdrop-scrim);
  z-index: 990;
  opacity: 0;
  transition: opacity 0.2s var(--ease-ui);
}

.otaku-sidebar-overlay.is-visible {
  opacity: 1;
}

.otaku-sidebar {
  position: fixed;
  top: 0;
  right: 0;
  z-index: 1000;
  width: var(--otaku-sb-width);
  max-width: 86vw;
  height: 100dvh;
  background-color: var(--bg-modal);
  border-left: 1px solid var(--border-hairline);
  color: var(--text-primary);
  transform: translateX(100%);
  transition: transform 0.25s var(--ease-ui);
}

html[dir="ltr"] .otaku-sidebar {
  right: auto;
  left: 0;
  border-left: none;
  border-right: 1px solid var(--border-hairline);
  transform: translateX(-100%);
}

.otaku-sidebar.is-open {
  transform: translateX(0) !important;
}

.otaku-sidebar-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 1rem 0.75rem calc(1.5rem + env(safe-area-inset-bottom, 0px));
  overflow-y: auto;
}

.otaku-sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.25rem 0.5rem 0.9rem;
}

.otaku-sidebar-brand {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  color: var(--text-primary);
  font-weight: 800;
  font-size: 0.98rem;
}

.otaku-brand-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--accent);
}

.otaku-sidebar-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 2rem;
  height: 2rem;
  border-radius: var(--radius-sm);
  color: var(--text-muted);
}

.otaku-sidebar-close:hover {
  background: var(--bg-elevated-hover);
  color: var(--text-primary);
}

.otaku-menu,
.otaku-submenu {
  list-style: none;
  margin: 0;
  padding: 0;
}

.otaku-menu {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.otaku-menu-link {
  display: flex;
  align-items: center;
  gap: 0.65rem;
  width: 100%;
  padding: 0.625rem 0.75rem;
  border-radius: var(--radius-md);
  color: var(--text-primary);
  font-size: 0.9rem;
  font-weight: 600;
  text-align: start;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.otaku-menu-link:hover {
  background: var(--bg-elevated-hover);
}

.otaku-menu-link.is-active {
  background: var(--accent-soft);
  color: var(--accent);
}

.otaku-menu-text {
  flex: 1;
  white-space: nowrap;
}

.otaku-icon {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  color: var(--text-muted);
}

.otaku-menu-link.is-active .otaku-icon,
.otaku-menu-link:hover .otaku-icon {
  color: inherit;
}

.otaku-chevron {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  color: var(--text-muted);
  transition: transform 0.2s var(--ease-ui);
}

.otaku-sub-toggle[aria-expanded="true"] .otaku-chevron {
  transform: rotate(180deg);
}

.otaku-submenu {
  display: none;
  flex-direction: column;
  gap: 0.15rem;
  margin-top: 0.25rem;
  padding-inline-start: 1.75rem;
}

.otaku-submenu.is-open {
  display: flex;
}

.otaku-sub-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  width: 100%;
  padding: 0.48rem 0.65rem;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-weight: 600;
  text-align: start;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.otaku-sub-link:hover,
.otaku-sub-link.is-active {
  background: var(--bg-elevated-hover);
  color: var(--text-primary);
}

.otaku-sub-count {
  font-size: 0.75rem;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.otaku-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 1.4rem;
  height: 1.35rem;
  padding-inline: 0.4rem;
  border-radius: var(--radius-pill);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 0.74rem;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.otaku-badge-muted {
  background: var(--bg-pill);
  color: var(--text-secondary);
}

.otaku-divider {
  height: 1px;
  margin: 0.9rem 0.25rem;
  background: var(--border-hairline);
}

.otaku-section-title {
  margin: 0 0 0.7rem;
  padding-inline: 0.5rem;
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--text-muted);
}

.otaku-setting-block {
  margin-bottom: 0.9rem;
}

.otaku-setting-block .setting-label {
  display: block;
  margin-bottom: 0.4rem;
  font-size: 0.78rem;
}

.otaku-sidebar .seg-btn {
  min-height: 38px;
  padding: 0.35rem 0.45rem;
  font-size: 0.76rem;
}

@media (min-width: 1024px) {
  .otaku-sidebar {
    transform: translateX(0) !important;
  }

  .otaku-sidebar-toggle,
  .otaku-sidebar-close,
  .otaku-sidebar-overlay {
    display: none !important;
  }

  html[dir="rtl"] .site-header,
  html[dir="rtl"] .filter-bar,
  html[dir="rtl"] .main-content,
  html[dir="rtl"] .site-footer {
    margin-right: var(--otaku-sb-width);
  }

  html[dir="ltr"] .site-header,
  html[dir="ltr"] .filter-bar,
  html[dir="ltr"] .main-content,
  html[dir="ltr"] .site-footer {
    margin-left: var(--otaku-sb-width);
  }
}
'''

if "Otaku Sidebar (Vanilla CSS" not in css:
    css = css.rstrip() + "\n" + sidebar_css
CSS_PATH.write_text(css, encoding="utf-8")
print("OK: public/css/style.css")

# ================= 3) public/js/app.js =================
js = JS_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")

# أ) تحديث عدادات التصنيفات في القائمة الجانبية داخل populateCategoryOptions()
cat_anchor = "    dom.filterCategory.value = CATEGORIES.includes(state.category) ? state.category : 'all';"
cat_addition = """
    for (const cat of CATEGORIES) {
      const badge = document.getElementById(`otaku-cat-count-${cat}`);
      if (badge) badge.textContent = String(counts[cat]);
    }"""
if "otaku-cat-count-" not in js and cat_anchor in js:
    js = js.replace(cat_anchor, cat_anchor + cat_addition, 1)

# ب) تعبئة قائمة المصادر المنسدلة داخل populateSourceOptions()
src_anchor = "    dom.filterSource.value = state.source === 'all' || sourceCounts.has(state.source) ? state.source : 'all';"
src_addition = """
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
    }"""
if "otakuSubSources" not in js and src_anchor in js:
    js = js.replace(src_anchor, src_anchor + src_addition, 1)

# ج) إزالة مستمعي أحداث settingsModal القديمة حتى لا تظهر أخطاء Console
old_settings_events = re.compile(
    r'\s*// Settings Modal\s*dom\.settingsToggle\.addEventListener[\s\S]*?dom\.settingsClose\.addEventListener\([^\n]+;\s*',
    re.MULTILINE,
)
js = old_settings_events.sub("\n    ", js, count=1)

js = js.replace(
    "[dom.settingsModal, dom.articleModal].forEach((dialog) => {",
    "[dom.articleModal].filter(Boolean).forEach((dialog) => {",
)

js = js.replace(
    "      dom.openSavedPageBtn.addEventListener('click', () => {\n        closeModal(dom.settingsModal);\n        openSavedView();\n      });",
    "      dom.openSavedPageBtn.addEventListener('click', () => {\n        if (window.innerWidth < 1024) document.getElementById('otakuSidebarClose')?.click();\n        openSavedView();\n      });",
)

# د) ربط القائمة الجانبية (Drawer + Dropdowns + Categories + Esc)
bind_anchor = "    window.addEventListener('popstate', handleHashRouting);"
sidebar_js = """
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
    }

    function closeOtakuSidebar() {
      if (!otakuSidebar) return;
      otakuSidebar.classList.remove('is-open');
      otakuSbToggle?.setAttribute('aria-expanded', 'false');
      if (otakuSbOverlay) {
        otakuSbOverlay.classList.remove('is-visible');
        setTimeout(() => { otakuSbOverlay.hidden = true; }, 200);
      }
      document.body.style.overflow = '';
    }

    otakuSbToggle?.addEventListener('click', () => {
      otakuSidebar?.classList.contains('is-open') ? closeOtakuSidebar() : openOtakuSidebar();
    });
    otakuSbClose?.addEventListener('click', closeOtakuSidebar);
    otakuSbOverlay?.addEventListener('click', closeOtakuSidebar);
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && otakuSidebar?.classList.contains('is-open')) closeOtakuSidebar();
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
        state.category = cat;
        state.visibleCount = PAGE_SIZE;
        if (dom.filterCategory) dom.filterCategory.value = cat;
        if (state.viewMode === 'saved') closeSavedView();
        else render();
        otakuSidebar.querySelectorAll('[data-sb-category]').forEach((el) => {
          el.classList.toggle('is-active', el.dataset.sbCategory === cat);
        });
        if (window.innerWidth < 1024) closeOtakuSidebar();
      });
    });"""

if "otakuSidebarToggle" not in js and bind_anchor in js:
    js = js.replace(bind_anchor, bind_anchor + sidebar_js, 1)

JS_PATH.write_text(js, encoding="utf-8")
print("OK: public/js/app.js")
print("Done! Run: python -m http.server 8000 --directory public")
