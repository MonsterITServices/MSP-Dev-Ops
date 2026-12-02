async function toggleGeminiDrawer() {
  const d = document.getElementById('gemini-drawer');
  if (d.classList.contains('hidden')) {
    d.classList.remove('hidden');
    await loadAiHistory();
  } else {
    d.classList.add('hidden');
  }
}

async function loadAiHistory() {
  const res = await apiFetch('/api/ai/history');
  const msgs = await res.json();
  const box = document.getElementById('gemini-messages');
  if (msgs.length === 0) {
    box.innerHTML = `<div class="text-slate-400 bg-slate-900/80 border border-slate-800 rounded p-3">Hi! I have live visibility into your servers, Plesk hosts, backups, SSL certs, WordPress updates, and WHMCS stats. How can I help?</div>`;
    return;
  }
  box.innerHTML = msgs.map(m => `
    <div class="p-3 rounded ${m.role === 'user' ? 'bg-blue-950/50 border border-blue-800/50 ml-6 text-white' : 'bg-slate-900 border border-slate-800 mr-4 text-slate-200 whitespace-pre-wrap'}">
      <div class="text-[10px] uppercase tracking-wider mb-1 ${m.role === 'user' ? 'text-blue-400' : 'text-emerald-400'}">${m.role === 'user' ? 'You' : '✨ Gemini'} • ${escapeHtml(m.created_at)}</div>
      <div>${escapeHtml(m.content)}</div>
    </div>
  `).join('');
  box.scrollTop = box.scrollHeight;
}

function askGeminiPreset(promptText) {
  document.getElementById('gemini-input').value = promptText;
  sendGeminiMessage(new Event('submit'));
}

async function sendGeminiMessage(e) {
  e.preventDefault();
  const input = document.getElementById('gemini-input');
  const btn = document.getElementById('gemini-send-btn');
  const msg = input.value.trim();
  if (!msg) return;
  input.value = '';
  btn.disabled = true;
  btn.textContent = 'Thinking...';

  const box = document.getElementById('gemini-messages');
  box.innerHTML += `<div class="p-3 rounded bg-blue-950/50 border border-blue-800/50 ml-6 text-white">${escapeHtml(msg)}</div>`;
  box.scrollTop = box.scrollHeight;

  const res = await apiFetch('/api/ai/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message: msg })
  });
  const data = await res.json();
  btn.disabled = false;
  btn.textContent = 'Send';

  if (!res.ok) {
    showToast(data.detail || 'Gemini error', true);
  } else {
    await loadAiHistory();
  }
}

async function clearAiHistory() {
  await apiFetch('/api/ai/history', { method: 'DELETE' });
  await loadAiHistory();
}
