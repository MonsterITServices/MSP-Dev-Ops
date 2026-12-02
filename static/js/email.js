let EMAIL_CFG = {};

async function openEmailModal() {
  openModal('modal-email');
  await loadEmailConfig();
}

async function loadEmailConfig() {
  const res = await apiFetch('/api/email/config');
  if (!res.ok) return;
  EMAIL_CFG = await res.json();

  document.getElementById('em-provider').value = EMAIL_CFG.provider || 'none';
  document.getElementById('em-alert-to').value = EMAIL_CFG.alert_to || '';
  document.getElementById('em-from').value = EMAIL_CFG.from_email || '';

  document.getElementById('em-smtp-host').value = EMAIL_CFG.smtp_host || '';
  document.getElementById('em-smtp-port').value = EMAIL_CFG.smtp_port || 587;
  document.getElementById('em-smtp-user').value = EMAIL_CFG.smtp_user || '';
  document.getElementById('em-smtp-tls').checked = Boolean(EMAIL_CFG.smtp_tls);
  document.getElementById('em-smtp-pass-badge').classList.toggle('hidden', !EMAIL_CFG.has_smtp_pass);

  document.getElementById('em-ms-tenant').value = EMAIL_CFG.ms_tenant_id || 'common';
  document.getElementById('em-ms-client').value = EMAIL_CFG.ms_client_id || '';
  document.getElementById('em-ms-secret-badge').classList.toggle('hidden', !EMAIL_CFG.has_ms_secret);
  document.getElementById('em-ms-redirect').textContent = EMAIL_CFG.ms_redirect_uri || '';

  const msStatus = document.getElementById('em-ms-status');
  if (EMAIL_CFG.ms_connected) {
    msStatus.innerHTML = `<span class="text-emerald-400 font-semibold">✓ Linked: ${escapeHtml(EMAIL_CFG.ms_connected_email || 'Microsoft 365')}</span> <button type="button" onclick="disconnectEmailOauth('microsoft')" class="ml-2 text-rose-400 hover:underline">Disconnect</button>`;
  } else {
    msStatus.innerHTML = `<span class="text-amber-400">Not linked yet</span>`;
  }

  document.getElementById('em-g-client').value = EMAIL_CFG.google_client_id || '';
  document.getElementById('em-g-secret-badge').classList.toggle('hidden', !EMAIL_CFG.has_google_secret);
  document.getElementById('em-g-redirect').textContent = EMAIL_CFG.google_redirect_uri || '';

  const gStatus = document.getElementById('em-g-status');
  if (EMAIL_CFG.google_connected) {
    gStatus.innerHTML = `<span class="text-emerald-400 font-semibold">✓ Linked: ${escapeHtml(EMAIL_CFG.google_connected_email || 'Google Account')}</span> <button type="button" onclick="disconnectEmailOauth('google')" class="ml-2 text-rose-400 hover:underline">Disconnect</button>`;
  } else {
    gStatus.innerHTML = `<span class="text-amber-400">Not linked yet</span>`;
  }

  toggleEmailProviderFields();
}

function toggleEmailProviderFields() {
  const p = document.getElementById('em-provider').value;
  document.getElementById('em-box-smtp').classList.toggle('hidden', p !== 'smtp');
  document.getElementById('em-box-ms').classList.toggle('hidden', p !== 'microsoft');
  document.getElementById('em-box-google').classList.toggle('hidden', p !== 'google');
}

async function saveEmailConfig(e, silent = false) {
  if (e) e.preventDefault();
  const res = await apiFetch('/api/email/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      provider: document.getElementById('em-provider').value,
      alert_to: document.getElementById('em-alert-to').value,
      from_email: document.getElementById('em-from').value,
      smtp_host: document.getElementById('em-smtp-host').value,
      smtp_port: Number(document.getElementById('em-smtp-port').value || 587),
      smtp_user: document.getElementById('em-smtp-user').value,
      smtp_pass: document.getElementById('em-smtp-pass').value,
      smtp_tls: document.getElementById('em-smtp-tls').checked,
      ms_tenant_id: document.getElementById('em-ms-tenant').value,
      ms_client_id: document.getElementById('em-ms-client').value,
      ms_client_secret: document.getElementById('em-ms-secret').value,
      google_client_id: document.getElementById('em-g-client').value,
      google_client_secret: document.getElementById('em-g-secret').value
    })
  });
  if (res.ok) {
    document.getElementById('em-smtp-pass').value = '';
    document.getElementById('em-ms-secret').value = '';
    document.getElementById('em-g-secret').value = '';
    if (!silent) showToast('Email alert settings saved.');
    await loadEmailConfig();
    return true;
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to save email settings', true);
    return false;
  }
}

async function startEmailOauth(provider) {
  const ok = await saveEmailConfig(null, true);
  if (!ok) return;
  window.location.href = `/api/email/oauth/${provider}/start`;
}

async function disconnectEmailOauth(provider) {
  if (!confirm(`Disconnect your linked ${provider} account?`)) return;
  await apiFetch(`/api/email/disconnect/${provider}`, { method: 'POST' });
  showToast('Account disconnected.');
  await loadEmailConfig();
}

async function sendTestEmailAlert() {
  const btn = document.getElementById('btn-test-email');
  btn.disabled = true;
  btn.textContent = 'Sending...';
  const ok = await saveEmailConfig(null, true);
  if (!ok) {
    btn.disabled = false;
    btn.textContent = '✉ Send Test Email';
    return;
  }
  const res = await apiFetch('/api/email/test', { method: 'POST' });
  const data = await res.json();
  btn.disabled = false;
  btn.textContent = '✉ Send Test Email';
  if (res.ok) {
    showToast(data.message || 'Test email sent!');
  } else {
    showToast(data.detail || 'Failed to send test email', true);
  }
}

// Show toast automatically when redirected back from Microsoft / Google MFA login
(function checkEmailOauthReturn() {
  const params = new URLSearchParams(window.location.search);
  if (params.get('email_linked')) {
    const p = params.get('email_linked');
    window.history.replaceState({}, document.title, '/');
    setTimeout(() => showToast(`Successfully linked ${p.toUpperCase()} account for email alerts!`), 500);
  } else if (params.get('email_error')) {
    const err = params.get('email_error');
    window.history.replaceState({}, document.title, '/');
    setTimeout(() => showToast(`Email OAuth linking failed: ${err}`, true), 500);
  }
})();
