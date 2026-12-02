(function () {
  const FONT_STORAGE_KEY = 'whmcs_ticket_font_size';
  const DEFAULT_FONT_SIZE = 32;
  const MIN_FONT_SIZE = 14;
  const MAX_FONT_SIZE = 56;
  const PRESET_SIZES = [14, 16, 18, 20, 24, 28, 32, 36, 40, 48, 56];

  function getSavedFontSize() {
    const raw = parseInt(localStorage.getItem(FONT_STORAGE_KEY) || '', 10);
    if (!Number.isFinite(raw)) return DEFAULT_FONT_SIZE;
    return Math.min(MAX_FONT_SIZE, Math.max(MIN_FONT_SIZE, raw));
  }

  function applyFontSize(modal, size) {
    const clamped = Math.min(MAX_FONT_SIZE, Math.max(MIN_FONT_SIZE, parseInt(size, 10) || DEFAULT_FONT_SIZE));
    localStorage.setItem(FONT_STORAGE_KEY, String(clamped));
    if (modal) {
      modal.style.setProperty('--whmcs-ticket-font-size', clamped + 'px');
      const sel = modal.querySelector('#whmcs-font-size-select');
      if (sel) {
        if (!Array.from(sel.options).some(o => Number(o.value) === clamped)) {
          const opt = document.createElement('option');
          opt.value = String(clamped);
          opt.textContent = clamped + 'px';
          sel.appendChild(opt);
        }
        sel.value = String(clamped);
      }
    }
  }

  function ensureTextControls(modal, leftPane) {
    if (!leftPane) return;
    let bar = leftPane.querySelector('.whmcs-text-controls');
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'whmcs-text-controls';

      const label = document.createElement('span');
      label.textContent = 'Reading Size:';

      const btnDec = document.createElement('button');
      btnDec.type = 'button';
      btnDec.title = 'Decrease text size';
      btnDec.textContent = 'A-';
      btnDec.addEventListener('click', () => applyFontSize(modal, getSavedFontSize() - 2));

      const select = document.createElement('select');
      select.id = 'whmcs-font-size-select';
      select.title = 'Select ticket text size';
      PRESET_SIZES.forEach(sz => {
        const opt = document.createElement('option');
        opt.value = String(sz);
        opt.textContent = sz + 'px';
        select.appendChild(opt);
      });
      select.addEventListener('change', () => applyFontSize(modal, Number(select.value)));

      const btnInc = document.createElement('button');
      btnInc.type = 'button';
      btnInc.title = 'Increase text size';
      btnInc.textContent = 'A+';
      btnInc.addEventListener('click', () => applyFontSize(modal, getSavedFontSize() + 2));

      const btnReset = document.createElement('button');
      btnReset.type = 'button';
      btnReset.title = 'Reset to 32px';
      btnReset.textContent = 'Reset (32px)';
      btnReset.addEventListener('click', () => applyFontSize(modal, DEFAULT_FONT_SIZE));

      bar.appendChild(label);
      bar.appendChild(btnDec);
      bar.appendChild(select);
      bar.appendChild(btnInc);
      bar.appendChild(btnReset);
      leftPane.prepend(bar);
    }
    applyFontSize(modal, getSavedFontSize());
  }

  function findMessageCards(leftPane) {
    if (!leftPane) return [];
    const direct = Array.from(leftPane.children).filter(el => !el.classList.contains('whmcs-text-controls'));
    if (direct.length === 1 && direct[0].children.length > 0) {
      const container = direct[0];
      const firstGrand = container.children[0];
      const cls = container.className || '';
      const looksLikeSingleCard = /\b(border|rounded)\b/.test(cls) && firstGrand && firstGrand.classList.contains('flex');
      if (!looksLikeSingleCard) {
        return Array.from(container.children);
      }
    }
    return direct;
  }

  function tagTicketMessages(leftPane) {
    const cards = findMessageCards(leftPane);
    cards.forEach(card => {
      if (!card || card.nodeType !== 1 || card.classList.contains('whmcs-text-controls')) return;

      const cardCls = String(card.className || '');
      const headerEl = card.children[0];
      const headerHtml = headerEl ? String(headerEl.innerHTML || '') : '';
      const headerText = headerEl ? String(headerEl.textContent || '') : '';

      card.classList.remove('whmcs-msg-customer', 'whmcs-msg-staff', 'whmcs-msg-note');

      const isNote = /\b(border|bg|text)-(amber|yellow)-/i.test(cardCls + ' ' + headerHtml) ||
                     /\b(private\s*note|staff\s*note|internal\s*note)\b/i.test(headerText);
      const isStaff = !isNote && (
        /\b(border|bg|text)-(sky|blue|indigo|cyan)-/i.test(cardCls + ' ' + headerHtml) ||
        /\b(staff|admin)\b/i.test(headerText)
      );

      if (isNote) {
        card.classList.add('whmcs-msg-note');
      } else if (isStaff) {
        card.classList.add('whmcs-msg-staff');
      } else {
        card.classList.add('whmcs-msg-customer');
      }

      const kids = Array.from(card.children);
      if (kids.length >= 2) {
        for (let i = 1; i < kids.length; i++) {
          if (kids[i].tagName !== 'BUTTON') {
            kids[i].classList.add('whmcs-msg-body');
          }
        }
      } else if (kids.length === 1) {
        kids[0].classList.add('whmcs-msg-body');
      }
    });
  }

  function findChildContaining(parent, target) {
    let el = target;
    while (el && el.parentElement && el.parentElement !== parent) {
      el = el.parentElement;
    }
    return el && el.parentElement === parent ? el : null;
  }

  function findLCA(a, b, boundary) {
    const ancestors = new Set();
    let cur = a;
    while (cur && cur !== boundary) {
      ancestors.add(cur);
      cur = cur.parentElement;
    }
    cur = b;
    while (cur && cur !== boundary) {
      if (ancestors.has(cur)) return cur;
      cur = cur.parentElement;
    }
    return null;
  }

  function bindFormIfNeeded(btn, fallbackId) {
    if (!btn) return;
    const form = btn.closest('form');
    if (form) {
      if (!form.id) form.id = fallbackId;
      btn.setAttribute('form', form.id);
    }
  }

  function findButtonByText(root, needle) {
    const lower = needle.toLowerCase();
    return Array.from(root.querySelectorAll('button')).find(
      b => (b.textContent || '').trim().toLowerCase().includes(lower)
    ) || null;
  }

  function applyTicketSplitLayout() {
    const modal = document.querySelector('.modal-bg[id*="whmcs"]');
    if (!modal || modal.classList.contains('hidden')) return;

    const existingSplit = modal.querySelector('.whmcs-ticket-split');
    if (existingSplit) {
      const existingLeft = existingSplit.querySelector('.whmcs-split-left');
      ensureTextControls(modal, existingLeft);
      tagTicketMessages(existingLeft);
      return;
    }

    const replyTa = modal.querySelector('textarea[placeholder*="reply to the client" i]');
    const noteTa = modal.querySelector('textarea[placeholder*="Internal note" i]');
    if (!replyTa || !noteTa) return;

    const lca = findLCA(replyTa, noteTa, modal);
    if (!lca) return;

    const replyBox = findChildContaining(lca, replyTa);
    const noteBox = findChildContaining(lca, noteTa);
    if (!replyBox || !noteBox || replyBox === noteBox) return;

    const updateBtn = findButtonByText(modal, 'Update Properties');
    const lcaHasProps = Boolean(updateBtn && lca.contains(updateBtn));

    const ticketRoot = lcaHasProps ? lca : lca.parentElement;
    const formsWrapper = lcaHasProps ? null : lca;
    if (!ticketRoot) return;

    const propsBar = updateBtn ? findChildContaining(ticketRoot, updateBtn) : null;
    const children = Array.from(ticketRoot.children);
    const startIdx = propsBar ? children.indexOf(propsBar) + 1 : 0;

    const threadNodes = [];
    for (let i = startIdx; i < children.length; i++) {
      const ch = children[i];
      if (ch === replyBox || ch === noteBox || ch === formsWrapper) continue;
      if (ch.classList.contains('whmcs-ticket-split')) continue;
      threadNodes.push(ch);
    }

    const sendBtn = findButtonByText(replyBox, 'Send Reply');
    const noteBtn = findButtonByText(noteBox, 'Save Private Note');
    bindFormIfNeeded(sendBtn, 'whmcs-public-reply-form');
    bindFormIfNeeded(noteBtn, 'whmcs-private-note-form');

    const split = document.createElement('div');
    split.className = 'whmcs-ticket-split';

    const leftPane = document.createElement('div');
    leftPane.className = 'whmcs-split-left';
    threadNodes.forEach(n => leftPane.appendChild(n));

    const rightPane = document.createElement('div');
    rightPane.className = 'whmcs-split-right';

    replyBox.classList.add('whmcs-reply-panel');
    noteBox.classList.add('whmcs-note-panel');
    rightPane.appendChild(replyBox);
    rightPane.appendChild(noteBox);

    if (sendBtn || noteBtn) {
      const actionBar = document.createElement('div');
      actionBar.className = 'whmcs-split-actions';
      if (sendBtn) actionBar.appendChild(sendBtn);
      if (noteBtn) actionBar.appendChild(noteBtn);
      rightPane.appendChild(actionBar);
    }

    if (formsWrapper && formsWrapper.parentElement === ticketRoot && formsWrapper.children.length === 0) {
      formsWrapper.remove();
    }

    split.appendChild(leftPane);
    split.appendChild(rightPane);
    ticketRoot.classList.add('whmcs-ticket-root-flex');
    ticketRoot.appendChild(split);

    let p = ticketRoot.parentElement;
    const card = modal.querySelector(':scope > .card');
    while (p && card && p !== card) {
      p.classList.add('whmcs-ticket-root-flex');
      p = p.parentElement;
    }

    ensureTextControls(modal, leftPane);
    tagTicketMessages(leftPane);
  }

  function initObserver() {
    const modal = document.querySelector('.modal-bg[id*="whmcs"]');
    if (!modal) return;
    let raf = 0;
    const schedule = () => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        applyTicketSplitLayout();
      });
    };
    const obs = new MutationObserver(schedule);
    obs.observe(modal, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
    applyTicketSplitLayout();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initObserver);
  } else {
    initObserver();
  }
})();
