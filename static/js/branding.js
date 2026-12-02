(function () {
  let BRAND_STATE = {
    app_name: 'Unified Operations Portal',
    short_name: 'Unified Ops',
    support_name: 'Live Support',
    tagline: '',
    whmcs_admin_url: '',
    accent_color: '#5CA898',
    accent_hover: '#5CE9CB',
    accent_text: '#052e16',
    widget_position: 'left',
    widget_label: 'Live Support',
    embed_domains: '',
    has_custom_logo: false,
    has_custom_icon: false,
    logo_url: '',
    icon_url: ''
  };
  let PENDING_LOGO_B64 = null;
  let PENDING_LOGO_MIME = '';
  let CLEAR_LOGO_FLAG = false;
  let PENDING_ICON_B64 = null;
  let PENDING_ICON_MIME = '';
  let CLEAR_ICON_FLAG = false;

  function applyBrandingToDom(b) {
    if (!b) return;
    BRAND_STATE = b;
    window.PORTAL_BRAND = b;

    if (b.app_name) {
      const prefixMatch = document.title.match(/^(\(\d+\)\s*)/);
      document.title = (prefixMatch ? prefixMatch[1] : '') + b.app_name;
    }

    const loginTitle = document.querySelector('#login-screen h1');
    if (loginTitle && b.app_name) loginTitle.textContent = b.app_name;

    const mainTitle = document.querySelector('#main-app header h1');
    if (mainTitle && b.app_name) mainTitle.textContent = b.app_name;

    const mainTagline = document.querySelector('#main-app header h1 + p');
    if (mainTagline && b.tagline !== undefined) mainTagline.textContent = b.tagline;

    const sidebarBrand = document.querySelector('#sidebar > div:first-child span.font-bold');
    if (sidebarBrand && b.short_name) sidebarBrand.textContent = b.short_name;

    if (b.has_custom_logo && b.logo_url) {
      document.querySelectorAll('#login-screen img, #main-app header img').forEach(img => {
        img.src = b.logo_url;
        img.style.display = '';
        if (img.nextElementSibling && img.nextElementSibling.tagName === 'SPAN') {
          img.nextElementSibling.style.display = 'none';
        }
      });
    }

    const fav = document.getElementById('dynamic-favicon');
    if (fav) {
      if (b.has_custom_icon && b.icon_url) {
        window.__customFaviconActive = true;
        fav.href = b.icon_url;
      } else {
        window.__customFaviconActive = false;
      }
    }

    if (b.whmcs_admin_url) {
      window.WHMCS_ADMIN_BASE = b.whmcs_admin_url;
      document.querySelectorAll('a[href*="/admin"]').forEach(a => {
        if ((a.textContent || '').toLowerCase().includes('whmcs admin')) {
          a.href = b.whmcs_admin_url;
        }
      });
    }
  }

  async function loadPublicBranding() {
    try {
      const res = await fetch('/api/branding/public', { cache: 'no-store' });
      if (!res.ok) return;
      const data = await res.json();
      applyBrandingToDom(data);
    } catch (e) {}
  }

  function injectBrandingButton() {
    if (document.getElementById('hdr-btn-branding')) return;
    const settingsBtn = document.querySelector('#main-app header button[onclick*="modal-settings"]');
    if (!settingsBtn || !settingsBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'hdr-btn-branding';
    btn.type = 'button';
    btn.onclick = openBrandingModal;
    btn.className = 'px-3 py-2 text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-fuchsia-300 rounded border border-slate-700';
    btn.textContent = '🎨 Branding';
    settingsBtn.parentElement.insertBefore(btn, settingsBtn);
  }

  function ensureBrandingModalDom() {
    if (document.getElementById('modal-branding')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-branding';
    modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-4';
    modal.innerHTML = `
      <div class="card max-w-2xl w-full p-6 max-h-[92vh] overflow-y-auto shadow-2xl">
        <div class="flex items-center justify-between gap-2 pb-3 mb-4 border-b border-slate-800">
          <div>
            <h3 class="text-base font-bold text-white">🎨 Whitelabel &amp; Branding Setup</h3>
            <p class="text-[11px] text-slate-400 mt-0.5">Customize portal identity, logos, Live Chat widget colors, position, and allowed embed domains.</p>
          </div>
          <button type="button" onclick="closeModal('modal-branding')" class="text-slate-400 hover:text-white text-sm">✕</button>
        </div>

        <form onsubmit="saveBrandingSettings(event)" class="space-y-4 text-xs">
          <div class="bg-slate-900/70 border border-slate-800 rounded p-3.5 space-y-3">
            <div class="font-bold text-fuchsia-300 uppercase tracking-wider text-[11px]">Portal Identity</div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="block text-slate-400 mb-1">Application Name *</label>
                <input id="br-app-name" required maxlength="100" placeholder="e.g. Acme IT Operations Portal" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Short Sidebar / 2FA Name *</label>
                <input id="br-short-name" required maxlength="40" placeholder="e.g. Acme IT Ops" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Live Chat Support Desk Name *</label>
                <input id="br-support-name" required maxlength="80" placeholder="e.g. Acme IT Live Support" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Header Tagline / Subtitle</label>
                <input id="br-tagline" maxlength="140" placeholder="Infrastructure, Ticketing & Live Support" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
            </div>
            <div>
              <label class="block text-slate-400 mb-1">WHMCS Admin Portal URL (optional)</label>
              <input id="br-whmcs-url" type="url" placeholder="https://billing.yourdomain.com/admin" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
            </div>
          </div>

          <div class="bg-slate-900/70 border border-slate-800 rounded p-3.5 space-y-3">
            <div class="flex items-center justify-between gap-2">
              <span class="font-bold text-emerald-400 uppercase tracking-wider text-[11px]">Live Chat &amp; Website Widget Theme</span>
              <span id="br-widget-preview" class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-bold text-[11px] transition cursor-default">💬 Live Support</span>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="block text-slate-400 mb-1">Button Color (Hex)</label>
                <div class="flex items-center gap-2">
                  <input id="br-accent-picker" type="color" oninput="syncBrandColor('accent', this.value)" class="h-8 w-10 bg-slate-950 border border-slate-700 rounded cursor-pointer">
                  <input id="br-accent-hex" required pattern="^#[0-9A-Fa-f]{6}$" oninput="syncBrandColor('accent', this.value)" class="flex-1 bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
                </div>
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Hover Color (Hex)</label>
                <div class="flex items-center gap-2">
                  <input id="br-hover-picker" type="color" oninput="syncBrandColor('hover', this.value)" class="h-8 w-10 bg-slate-950 border border-slate-700 rounded cursor-pointer">
                  <input id="br-hover-hex" required pattern="^#[0-9A-Fa-f]{6}$" oninput="syncBrandColor('hover', this.value)" class="flex-1 bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
                </div>
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Widget Button Label</label>
                <input id="br-widget-label" required maxlength="40" oninput="refreshBrandPreview()" placeholder="Live Support" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Widget Position</label>
                <select id="br-widget-pos" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
                  <option value="left">Bottom-Left</option>
                  <option value="right">Bottom-Right</option>
                </select>
              </div>
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Allowed Website Embed Domains (space-separated for iframe CSP)</label>
              <input id="br-embed-domains" placeholder="https://*.yourdomain.com https://yourdomain.com" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white font-mono text-[11px]">
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2">
              <div class="flex items-center justify-between">
                <span class="font-semibold text-slate-200">Portal Logo</span>
                <button type="button" onclick="clearBrandingLogo()" class="text-[11px] text-rose-400 hover:underline">Reset</button>
              </div>
              <div class="h-20 bg-slate-950 border border-slate-800 rounded flex items-center justify-center p-2 overflow-hidden">
                <img id="br-logo-preview" src="" alt="Logo Preview" class="max-h-16 max-w-full object-contain hidden">
                <span id="br-logo-empty" class="text-[11px] text-slate-500">Default logo</span>
              </div>
              <input type="file" id="br-logo-input" accept="image/png,image/jpeg,image/gif,image/webp" onchange="handleBrandingFile(event, 'logo')" class="w-full text-[11px] text-slate-400">
            </div>

            <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2">
              <div class="flex items-center justify-between">
                <span class="font-semibold text-slate-200">App Icon &amp; Favicon (PNG)</span>
                <button type="button" onclick="clearBrandingIcon()" class="text-[11px] text-rose-400 hover:underline">Reset</button>
              </div>
              <div class="h-20 bg-slate-950 border border-slate-800 rounded flex items-center justify-center p-2 overflow-hidden">
                <img id="br-icon-preview" src="" alt="Icon Preview" class="w-12 h-12 object-contain hidden">
                <span id="br-icon-empty" class="text-[11px] text-slate-500">Default icon</span>
              </div>
              <input type="file" id="br-icon-input" accept="image/png,image/jpeg,image/webp" onchange="handleBrandingFile(event, 'icon')" class="w-full text-[11px] text-slate-400">
            </div>
          </div>

          <div class="flex justify-end gap-2 pt-2 border-t border-slate-800">
            <button type="button" onclick="closeModal('modal-branding')" class="px-4 py-2 bg-slate-800 hover:bg-slate-700 rounded text-slate-300">Cancel</button>
            <button type="submit" id="btn-br-save" class="px-4 py-2 bg-fuchsia-600 hover:bg-fuchsia-500 text-white font-semibold rounded">Save Branding</button>
          </div>
        </form>
      </div>
    `;
    document.body.appendChild(modal);
  }

  window.refreshBrandPreview = function () {
    const prev = document.getElementById('br-widget-preview');
    if (!prev) return;
    const bg = document.getElementById('br-accent-hex')?.value.trim() || '#5CA898';
    const hov = document.getElementById('br-hover-hex')?.value.trim() || '#5CE9CB';
    const lbl = document.getElementById('br-widget-label')?.value.trim() || 'Live Support';
    prev.textContent = '💬 ' + lbl;
    prev.style.background = bg;
    prev.style.color = '#052e16';
    prev.onmouseenter = () => { prev.style.background = hov; };
    prev.onmouseleave = () => { prev.style.background = bg; };
  };

  window.syncBrandColor = function (which, val) {
    const clean = String(val || '').trim();
    const picker = document.getElementById(which === 'accent' ? 'br-accent-picker' : 'br-hover-picker');
    const hexInp = document.getElementById(which === 'accent' ? 'br-accent-hex' : 'br-hover-hex');
    if (hexInp && hexInp.value !== clean) hexInp.value = clean;
    if (picker && /^#[0-9A-Fa-f]{6}$/.test(clean)) picker.value = clean;
    refreshBrandPreview();
  };

  window.openBrandingModal = async function () {
    if (typeof CURRENT_ROLE !== 'undefined' && CURRENT_ROLE !== 'full') {
      return showToast('Full admin permissions required to edit branding.', true);
    }
    ensureBrandingModalDom();
    await loadPublicBranding();

    PENDING_LOGO_B64 = null;
    PENDING_LOGO_MIME = '';
    CLEAR_LOGO_FLAG = false;
    PENDING_ICON_B64 = null;
    PENDING_ICON_MIME = '';
    CLEAR_ICON_FLAG = false;

    document.getElementById('br-app-name').value = BRAND_STATE.app_name || '';
    document.getElementById('br-short-name').value = BRAND_STATE.short_name || '';
    document.getElementById('br-support-name').value = BRAND_STATE.support_name || '';
    document.getElementById('br-tagline').value = BRAND_STATE.tagline || '';
    document.getElementById('br-whmcs-url').value = BRAND_STATE.whmcs_admin_url || '';
    syncBrandColor('accent', BRAND_STATE.accent_color || '#5CA898');
    syncBrandColor('hover', BRAND_STATE.accent_hover || '#5CE9CB');
    document.getElementById('br-widget-label').value = BRAND_STATE.widget_label || 'Live Support';
    document.getElementById('br-widget-pos').value = BRAND_STATE.widget_position === 'right' ? 'right' : 'left';
    document.getElementById('br-embed-domains').value = BRAND_STATE.embed_domains || '';
    document.getElementById('br-logo-input').value = '';
    document.getElementById('br-icon-input').value = '';
    refreshBrandPreview();

    const lp = document.getElementById('br-logo-preview');
    const le = document.getElementById('br-logo-empty');
    if (BRAND_STATE.has_custom_logo && BRAND_STATE.logo_url) {
      lp.src = BRAND_STATE.logo_url;
      lp.classList.remove('hidden');
      le.classList.add('hidden');
    } else {
      lp.classList.add('hidden');
      le.classList.remove('hidden');
    }

    const ip = document.getElementById('br-icon-preview');
    const ie = document.getElementById('br-icon-empty');
    if (BRAND_STATE.has_custom_icon && BRAND_STATE.icon_url) {
      ip.src = BRAND_STATE.icon_url;
      ip.classList.remove('hidden');
      ie.classList.add('hidden');
    } else {
      ip.classList.add('hidden');
      ie.classList.remove('hidden');
    }

    openModal('modal-branding');
  };

  window.handleBrandingFile = function (e, kind) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      e.target.value = '';
      return showToast('Image must be under 5 MB.', true);
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || '');
      if (kind === 'logo') {
        PENDING_LOGO_B64 = dataUrl;
        PENDING_LOGO_MIME = file.type || 'image/png';
        CLEAR_LOGO_FLAG = false;
        const lp = document.getElementById('br-logo-preview');
        lp.src = dataUrl;
        lp.classList.remove('hidden');
        document.getElementById('br-logo-empty')?.classList.add('hidden');
      } else {
        PENDING_ICON_B64 = dataUrl;
        PENDING_ICON_MIME = file.type || 'image/png';
        CLEAR_ICON_FLAG = false;
        const ip = document.getElementById('br-icon-preview');
        ip.src = dataUrl;
        ip.classList.remove('hidden');
        document.getElementById('br-icon-empty')?.classList.add('hidden');
      }
    };
    reader.readAsDataURL(file);
  };

  window.clearBrandingLogo = function () {
    PENDING_LOGO_B64 = null;
    CLEAR_LOGO_FLAG = true;
    document.getElementById('br-logo-input').value = '';
    document.getElementById('br-logo-preview')?.classList.add('hidden');
    document.getElementById('br-logo-empty')?.classList.remove('hidden');
  };

  window.clearBrandingIcon = function () {
    PENDING_ICON_B64 = null;
    CLEAR_ICON_FLAG = true;
    document.getElementById('br-icon-input').value = '';
    document.getElementById('br-icon-preview')?.classList.add('hidden');
    document.getElementById('br-icon-empty')?.classList.remove('hidden');
  };

  window.saveBrandingSettings = async function (e) {
    e.preventDefault();
    const btn = document.getElementById('btn-br-save');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }

    const payload = {
      app_name: document.getElementById('br-app-name').value.trim(),
      short_name: document.getElementById('br-short-name').value.trim(),
      support_name: document.getElementById('br-support-name').value.trim(),
      tagline: document.getElementById('br-tagline').value.trim(),
      whmcs_admin_url: document.getElementById('br-whmcs-url').value.trim(),
      accent_color: document.getElementById('br-accent-hex').value.trim(),
      accent_hover: document.getElementById('br-hover-hex').value.trim(),
      widget_label: document.getElementById('br-widget-label').value.trim(),
      widget_position: document.getElementById('br-widget-pos').value,
      embed_domains: document.getElementById('br-embed-domains').value.trim(),
      clear_logo: CLEAR_LOGO_FLAG,
      clear_icon: CLEAR_ICON_FLAG
    };
    if (PENDING_LOGO_B64) {
      payload.logo_data = PENDING_LOGO_B64;
      payload.logo_mime = PENDING_LOGO_MIME;
    }
    if (PENDING_ICON_B64) {
      payload.icon_data = PENDING_ICON_B64;
      payload.icon_mime = PENDING_ICON_MIME;
    }

    try {
      const res = await apiFetch('/api/branding/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        closeModal('modal-branding');
        await loadPublicBranding();
        showToast('Branding updated across portal & Live Chat.');
      } else {
        const d = await res.json().catch(() => ({}));
        showToast(d.detail || 'Failed to save branding.', true);
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Save Branding'; }
    }
  };

  function bootBranding() {
    injectBrandingButton();
    loadPublicBranding();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootBranding);
  } else {
    bootBranding();
  }
})();
