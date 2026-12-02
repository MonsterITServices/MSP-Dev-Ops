(function () {
  const isMobile = () => window.innerWidth < 768;
  let suppressWaThreadOpen = false;
  let suppressLcThreadOpen = false;

  function tagDrawerPanes(drawerId, listId, threadId, activeNameId) {
    const drawer = document.getElementById(drawerId);
    const listEl = document.getElementById(listId);
    const threadEl = document.getElementById(threadId);
    if (!drawer || !listEl || !threadEl) return null;

    // Walk up from listEl to find the direct sibling panes inside the split flex container
    let listPane = listEl;
    while (listPane && listPane.parentElement && !listPane.parentElement.contains(threadEl)) {
      listPane = listPane.parentElement;
    }
    const splitBox = listPane ? listPane.parentElement : null;
    if (!splitBox) return drawer;

    let threadPane = threadEl;
    while (threadPane && threadPane.parentElement !== splitBox) {
      threadPane = threadPane.parentElement;
    }

    if (listPane && threadPane) {
      listPane.classList.add('m-list-pane');
      threadPane.classList.add('m-thread-pane');
    }

    // Inject "← Chats" back button into the thread header (shown only on < 768px)
    const backBtnId = `${drawerId}-m-back`;
    if (!document.getElementById(backBtnId)) {
      const nameEl = document.getElementById(activeNameId);
      const headerBar = nameEl?.parentElement?.parentElement;
      if (headerBar) {
        const btn = document.createElement('button');
        btn.id = backBtnId;
        btn.type = 'button';
        btn.className = 'm-back-btn';
        btn.textContent = '← Chats';
        btn.onclick = () => drawer.classList.remove('m-thread-open');
        headerBar.insertBefore(btn, headerBar.firstChild);
      }
    }

    return drawer;
  }

  function initWhatsAppHooks() {
    tagDrawerPanes('whatsapp-drawer', 'wa-chat-list', 'wa-thread-body', 'wa-active-name');

    if (typeof window.toggleWhatsAppDrawer === 'function' && !window.toggleWhatsAppDrawer.__mWrapped) {
      const origToggle = window.toggleWhatsAppDrawer;
      window.toggleWhatsAppDrawer = async function (chatIdToOpen = null) {
        const drawer = tagDrawerPanes('whatsapp-drawer', 'wa-chat-list', 'wa-thread-body', 'wa-active-name');
        const listOnly = isMobile() && !chatIdToOpen;
        if (listOnly) suppressWaThreadOpen = true;
        try {
          return await origToggle.apply(this, arguments);
        } finally {
          suppressWaThreadOpen = false;
          if (drawer && isMobile()) {
            drawer.classList.toggle('m-thread-open', Boolean(chatIdToOpen));
          }
        }
      };
      window.toggleWhatsAppDrawer.__mWrapped = true;
    }

    if (typeof window.openWhatsAppDrawer === 'function' && !window.openWhatsAppDrawer.__mWrapped) {
      const origOpen = window.openWhatsAppDrawer;
      window.openWhatsAppDrawer = function (chatId = null) {
        const drawer = tagDrawerPanes('whatsapp-drawer', 'wa-chat-list', 'wa-thread-body', 'wa-active-name');
        const res = origOpen.apply(this, arguments);
        if (drawer && isMobile()) {
          drawer.classList.toggle('m-thread-open', Boolean(chatId));
        }
        return res;
      };
      window.openWhatsAppDrawer.__mWrapped = true;
    }

    if (typeof window.selectWhatsAppChat === 'function' && !window.selectWhatsAppChat.__mWrapped) {
      const origSelect = window.selectWhatsAppChat;
      window.selectWhatsAppChat = async function (chatId, silent = false) {
        const drawer = tagDrawerPanes('whatsapp-drawer', 'wa-chat-list', 'wa-thread-body', 'wa-active-name');
        if (drawer && isMobile() && !silent && !suppressWaThreadOpen) {
          drawer.classList.add('m-thread-open');
        }
        return await origSelect.apply(this, arguments);
      };
      window.selectWhatsAppChat.__mWrapped = true;
    }
  }

  function initLiveChatHooks() {
    if (typeof window.toggleLiveChatDrawer === 'function' && !window.toggleLiveChatDrawer.__mWrapped) {
      const origToggle = window.toggleLiveChatDrawer;
      window.toggleLiveChatDrawer = function (sessionId = null) {
        const listOnly = isMobile() && !sessionId;
        if (listOnly) suppressLcThreadOpen = true;
        try {
          const res = origToggle.apply(this, arguments);
          const drawer = tagDrawerPanes('livechat-drawer', 'lc-session-list', 'lc-thread-body', 'lc-active-name');
          if (drawer && isMobile()) {
            drawer.classList.toggle('m-thread-open', Boolean(sessionId));
          }
          return res;
        } finally {
          suppressLcThreadOpen = false;
        }
      };
      window.toggleLiveChatDrawer.__mWrapped = true;
    }

    if (typeof window.openLiveChatDrawer === 'function' && !window.openLiveChatDrawer.__mWrapped) {
      const origOpen = window.openLiveChatDrawer;
      window.openLiveChatDrawer = function (sessionId = null) {
        const res = origOpen.apply(this, arguments);
        const drawer = tagDrawerPanes('livechat-drawer', 'lc-session-list', 'lc-thread-body', 'lc-active-name');
        if (drawer && isMobile()) {
          drawer.classList.toggle('m-thread-open', Boolean(sessionId));
        }
        return res;
      };
      window.openLiveChatDrawer.__mWrapped = true;
    }

    if (typeof window.selectLiveChatSession === 'function' && !window.selectLiveChatSession.__mWrapped) {
      const origSelect = window.selectLiveChatSession;
      window.selectLiveChatSession = async function (sessionId, silent = false) {
        const drawer = tagDrawerPanes('livechat-drawer', 'lc-session-list', 'lc-thread-body', 'lc-active-name');
        if (drawer && isMobile() && !silent && !suppressLcThreadOpen) {
          drawer.classList.add('m-thread-open');
        }
        return await origSelect.apply(this, arguments);
      };
      window.selectLiveChatSession.__mWrapped = true;
    }
  }

  function boot() {
    initWhatsAppHooks();
    initLiveChatHooks();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
