const BACKUP_LABELS = {
  plesk_backup: 'Plesk Backup',
  ionos_acronis: 'IONOS Acronis',
  windows_backup: 'Windows Backup',
  windows_exporter: 'Windows Backup',
  azure_mars: 'Azure MARS',
  azure_blob: 'Azure Blob',
  zerobyte: 'ZeroByte',
  none: 'None'
};

async function launchMeshCentral(baseUrl, viewmode) {
  if (!isSafeHttpUrl(baseUrl)) return showToast('Invalid MeshCentral URL.', true);
  if (!HAS_MESH_KEY) {
    window.open(baseUrl, '_blank', 'noopener,noreferrer');
    return;
  }
  const res = await apiFetch(`/api/mesh/launch?target_url=${encodeURIComponent(baseUrl)}&viewmode=${viewmode}`);
  const data = await res.json();
  window.open(data.url || baseUrl, '_blank', 'noopener,noreferrer');
}

function renderServers() {
  document.getElementById('nav-count-servers').textContent = SERVERS_CACHE.length;
  const srvGrid = document.getElementById('servers-grid');
  srvGrid.innerHTML = SERVERS_CACHE.map(s => {
    const bLabel = BACKUP_LABELS[s.backup_type] || s.backup_type;
    const bStat = String(s.backup_status || '');
    const bColor = (bStat === 'OK' || bStat === 'Healthy')
      ? 'text-emerald-400'
      : (/fail|error|stopped|stale/i.test(bStat) ? 'text-rose-400' : 'text-amber-400');
    const healthOk = s.disk_health && (s.disk_health.toLowerCase().includes('healthy') || s.disk_health.toLowerCase() === 'ok');
    const pleskOk = s.plesk_services && s.plesk_services.includes('OK');
    const rdBadge = s.rustdesk_online === true
      ? `<span class="px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800 text-[10px]">RD Live</span>`
      : (s.rustdesk_online === false ? `<span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-500 text-[10px]">RD Offline</span>` : '');

    return `
    <div class="card p-4 flex flex-col justify-between">
      <div>
        <div class="flex items-center justify-between mb-2">
          <div class="flex items-center gap-1.5 flex-wrap">
            <span class="w-2.5 h-2.5 rounded-full ${s.online ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
            <span class="text-[11px] font-mono px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800">#${Number(s.id)}</span>
            <span class="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300">${escapeHtml(s.provider)}</span>
            <span class="font-bold text-white">${escapeHtml(s.name)}</span>
            ${rdBadge}
          </div>
          <div class="flex items-center gap-2">
            <button onclick="openEditServerModal(${Number(s.id)})" class="text-xs text-slate-400 hover:text-white">✎ Edit</button>
            <button onclick="deleteServer(${Number(s.id)})" class="text-xs text-slate-500 hover:text-rose-400">✕</button>
          </div>
        </div>
        <div class="flex items-center justify-between text-xs text-slate-400 mb-3">
          <span>${escapeHtml(s.hostname_ip)} (${escapeHtml((s.os_type || 'linux').toUpperCase())})</span>
          <button onclick="showAgentSetup(${Number(s.id)})" class="text-[11px] text-emerald-400 hover:underline font-medium">📋 1-Click Agent</button>
        </div>

        <div class="grid grid-cols-3 gap-2 text-center mb-3">
          <div class="bg-slate-900 p-2 rounded">
            <div class="text-[10px] text-slate-400">CPU</div>
            <div class="text-sm font-bold text-white">${s.cpu_pct !== null && s.cpu_pct !== undefined ? s.cpu_pct + '%' : 'N/A'}</div>
            <div class="text-[10px] text-slate-400 mt-0.5">${s.cpu_cores ? s.cpu_cores + ' Cores' : '-'}</div>
          </div>
          <div class="bg-slate-900 p-2 rounded">
            <div class="text-[10px] text-slate-400">RAM</div>
            <div class="text-sm font-bold text-white">${s.mem_pct !== null && s.mem_pct !== undefined ? s.mem_pct + '%' : 'N/A'}</div>
            <div class="text-[10px] text-slate-400 mt-0.5">${s.ram_total_gb ? `${s.ram_used_gb} / ${s.ram_total_gb} GB` : '-'}</div>
          </div>
          <div class="bg-slate-900 p-2 rounded">
            <div class="text-[10px] text-slate-400">STORAGE</div>
            <div class="text-sm font-bold text-white">${s.disk_pct !== null && s.disk_pct !== undefined ? s.disk_pct + '%' : 'N/A'}</div>
            <div class="text-[10px] text-slate-400 mt-0.5">${s.disk_total_gb ? `${s.disk_total_gb} GB` : '-'}${s.disk_count ? ` • ${s.disk_count} Disk${s.disk_count > 1 ? 's' : ''}` : ''}</div>
          </div>
        </div>

        ${(s.plesk_version || s.plesk_services) ? `
          <div class="bg-sky-950/30 border border-sky-800/50 rounded px-2.5 py-2 mb-3 text-xs flex items-center justify-between">
            <div>
              <span class="text-sky-300 font-semibold">Plesk ${escapeHtml(s.plesk_version || '')}</span>
              ${s.plesk_domains !== null && s.plesk_domains !== undefined ? `<span class="text-slate-400 ml-1.5">• ${s.plesk_domains} Sites</span>` : ''}
            </div>
            <span class="px-2 py-0.5 rounded text-[11px] font-semibold ${pleskOk ? 'bg-emerald-950/70 text-emerald-400 border border-emerald-800/60' : 'bg-rose-950/70 text-rose-400 border border-rose-800/60'}">
              ${escapeHtml(s.plesk_services || 'Active')}
            </span>
          </div>
        ` : ''}

        ${(s.raid_type || s.disk_health) ? `
          <div class="bg-slate-900/70 border border-slate-800 rounded px-2.5 py-2 mb-3 text-xs flex items-center justify-between">
            <span class="text-slate-400">RAID: <strong class="text-slate-200">${escapeHtml(s.raid_type || 'Unknown')}</strong></span>
            <span class="px-2 py-0.5 rounded text-[11px] font-semibold ${healthOk ? 'bg-emerald-950/70 text-emerald-400 border border-emerald-800/60' : 'bg-rose-950/70 text-rose-400 border border-rose-800/60'}">
              Disks: ${escapeHtml(s.disk_health || 'Unknown')}
            </span>
          </div>
        ` : ''}

        ${s.backup_type && s.backup_type !== 'none' ? `
          <div class="bg-slate-900/90 border border-slate-800 rounded p-2.5 mb-3 text-xs flex items-center justify-between">
            <div>
              <span class="text-slate-400">${escapeHtml(bLabel)}:</span>
              <span class="font-bold ml-1 ${bColor}">${escapeHtml(s.backup_status)}</span>
              ${s.backup_last_run ? `<div class="text-[11px] text-slate-400 mt-0.5">Last Run: ${escapeHtml(s.backup_last_run)}</div>` : ''}
            </div>
            <div class="text-right">
              ${s.backup_size_gb !== null && s.backup_size_gb !== undefined ? `<div class="text-slate-200 font-semibold">${s.backup_size_gb} GB</div>` : ''}
              ${s.backup_snapshots !== null && s.backup_snapshots !== undefined ? `<span class="px-2 py-0.5 bg-slate-800 rounded text-slate-300">Snaps: ${s.backup_snapshots}</span>` : ''}
            </div>
          </div>
        ` : ''}
      </div>

      <div class="flex flex-wrap gap-1.5 pt-2 border-t border-slate-800">
        ${s.plesk_url ? `<a href="${safeHref(s.plesk_url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 text-xs font-semibold bg-sky-600/20 text-sky-300 border border-sky-600/40 hover:bg-sky-600 hover:text-white rounded">🌐 Plesk</a>` : ''}
        ${s.rustdesk_id ? `<a href="rustdesk://connection/new/${encodeURIComponent(s.rustdesk_id)}" class="px-2 py-1 text-xs font-semibold bg-rose-600/20 text-rose-300 border border-rose-600/40 hover:bg-rose-600 hover:text-white rounded">⚡ RustDesk</a>` : ''}
        ${s.meshcentral_url ? `
          <button onclick="launchMeshCentral(decodeURIComponent('${safeJsArg(s.meshcentral_url)}'), 11)" class="px-2 py-1 text-xs font-semibold bg-blue-600/20 text-blue-300 border border-blue-600/40 hover:bg-blue-600 hover:text-white rounded">🖥 Desktop</button>
          <button onclick="launchMeshCentral(decodeURIComponent('${safeJsArg(s.meshcentral_url)}'), 13)" class="px-2 py-1 text-xs font-semibold bg-indigo-600/20 text-indigo-300 border border-indigo-600/40 hover:bg-indigo-600 hover:text-white rounded">&gt;_ Shell</button>
        ` : ''}
        ${s.xcitium_url ? `<a href="${safeHref(s.xcitium_url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 text-xs font-semibold bg-amber-600/20 text-amber-300 border border-amber-600/40 hover:bg-amber-600 hover:text-white rounded">🛡 Xcitium</a>` : ''}
      </div>
    </div>
  `}).join('');
}

function openAddServerModal() {
  document.getElementById('srv-modal-title').textContent = 'Add Server & Backup Monitor';
  document.getElementById('srv-edit-id').value = '';
  document.getElementById('srv-name').value = '';
  document.getElementById('srv-ip').value = '';
  document.getElementById('srv-os').value = 'plesk';
  document.getElementById('srv-provider').value = 'IONOS';
  document.getElementById('srv-backup-type').value = 'plesk_backup';
  document.getElementById('srv-metrics-url').value = '';
  document.getElementById('srv-backup-url').value = '';
  document.getElementById('srv-plesk').value = '';
  document.getElementById('srv-rustdesk').value = '';
  document.getElementById('srv-mesh').value = '';
  document.getElementById('srv-xcitium').value = '';
  openModal('modal-server');
}

function openEditServerModal(id) {
  const s = SERVERS_CACHE.find(x => x.id === id);
  if (!s) return;
  document.getElementById('srv-modal-title').textContent = `Edit Server #${s.id} (${s.name})`;
  document.getElementById('srv-edit-id').value = s.id;
  document.getElementById('srv-name').value = s.name || '';
  document.getElementById('srv-ip').value = s.hostname_ip || '';
  document.getElementById('srv-os').value = s.os_type || 'linux';
  document.getElementById('srv-provider').value = s.provider || 'IONOS';
  document.getElementById('srv-backup-type').value = s.backup_type === 'windows_exporter' ? 'windows_backup' : (s.backup_type || 'none');
  document.getElementById('srv-metrics-url').value = s.metrics_url || '';
  document.getElementById('srv-backup-url').value = s.backup_metrics_url || '';
  document.getElementById('srv-plesk').value = s.plesk_url || '';
  document.getElementById('srv-rustdesk').value = s.rustdesk_id || '';
  document.getElementById('srv-mesh').value = s.meshcentral_url || '';
  document.getElementById('srv-xcitium').value = s.xcitium_url || '';
  openModal('modal-server');
}

function showAgentSetup(id) {
  const s = SERVERS_CACHE.find(x => x.id === id);
  if (!s) return;
  const portalUrl = `${window.location.origin}/api/agent/push`;
  const bType = (s.backup_type || 'none').replace(/[^a-z0-9_]/gi, '');
  document.getElementById('agent-modal-title').textContent = `1-Click Agent Setup for #${s.id}: ${s.name}`;

  let script = '';
  if (s.os_type === 'windows') {
    script = `# Run in an Elevated Administrator PowerShell Window on ${s.name}
New-Item -ItemType Directory -Force -Path "C:\\Scripts" | Out-Null
$Lines = @(
    '$PortalUrl  = "${portalUrl}"',
    '$AgentToken = "${AGENT_TOKEN}"',
    '$ServerId   = ${s.id}',
    '$BackupType = "${bType}"',
    '[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12',
    '$Procs    = Get-CimInstance Win32_Processor',
    '$CpuPct   = [math]::Round(($Procs | Measure-Object -Property LoadPercentage -Average).Average, 1)',
    '$CpuCores = [int]($Procs | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum',
    '$Os       = Get-CimInstance Win32_OperatingSystem',
    '$RamTotal = [math]::Round($Os.TotalVisibleMemorySize / 1MB, 1)',
    '$RamUsed  = [math]::Round(($Os.TotalVisibleMemorySize - $Os.FreePhysicalMemory) / 1MB, 1)',
    '$MemPct   = [math]::Round((($Os.TotalVisibleMemorySize - $Os.FreePhysicalMemory) / $Os.TotalVisibleMemorySize) * 100, 1)',
    '$LogDisks  = Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3"',
    '$DiskTotal = [math]::Round(($LogDisks | Measure-Object -Property Size -Sum).Sum / 1GB, 1)',
    '$DiskFree  = [math]::Round(($LogDisks | Measure-Object -Property FreeSpace -Sum).Sum / 1GB, 1)',
    '$DiskPct   = if ($DiskTotal -gt 0) { [math]::Round((($DiskTotal - $DiskFree) / $DiskTotal) * 100, 1) } else { 0 }',
    '$PhysDrives = Get-CimInstance Win32_DiskDrive',
    '$DiskCount  = @($PhysDrives).Count',
    '$DiskHealth = "Healthy"',
    '$RaidType   = "Single / JBOD"',
    '$PdList = Get-PhysicalDisk -ErrorAction SilentlyContinue',
    'if ($PdList) {',
    '    $DiskCount = @($PdList).Count',
    '    if ($PdList | Where-Object { $_.HealthStatus -ne "Healthy" }) { $DiskHealth = "Warning / Degraded" }',
    '} elseif ($PhysDrives | Where-Object { $_.Status -ne "OK" }) {',
    '    $DiskHealth = "Warning / Degraded"',
    '}',
    '$Vd = Get-VirtualDisk -ErrorAction SilentlyContinue | Select-Object -First 1',
    'if ($Vd -and $Vd.ResiliencySettingName) {',
    '    $RaidType = "Storage Spaces (" + $Vd.ResiliencySettingName + ")"',
    '} elseif (($PhysDrives.Model -join " ") -match "PERC|RAID|Smart Array|Logical|ServeRAID|MegaRAID") {',
    '    $RaidType = "Hardware RAID"',
    '}',
    '$BackupStatus  = "Healthy"',
    '$BackupLastRun = ""',
    '$BackupSizeGb  = $null',
    '$BackupSnaps   = $null',
    '$MarsSvc       = Get-Service -Name "obengine" -ErrorAction SilentlyContinue',
    '$AcronisSvc    = Get-Service -Name "MMS" -ErrorAction SilentlyContinue',
    'if ($BackupType -eq "azure_mars" -or ($BackupType -ne "ionos_acronis" -and $BackupType -ne "windows_backup" -and $MarsSvc)) {',
    '    if (-not $MarsSvc -or $MarsSvc.Status -ne "Running") {',
    '        $BackupStatus = "Agent Stopped"',
    '    } else {',
    '        try {',
    '            $MarsMod = "C:\\Program Files\\Microsoft Azure Recovery Services Agent\\bin\\Modules\\MSOnlineBackup"',
    '            if (Test-Path $MarsMod) { Import-Module $MarsMod -ErrorAction Stop }',
    '            $LastJob = Get-OBJob -Previous 10 -ErrorAction Stop | Where-Object { "$($_.JobType)" -match "Backup" } | Sort-Object EndTime -Descending | Select-Object -First 1',
    '            if ($LastJob) {',
    '                $StateText = "$($LastJob.JobStatus) $($LastJob.JobState)".Trim()',
    '                if ($StateText -match "Fail|Abort|Cancel|Error") { $BackupStatus = "Failed" }',
    '                elseif ($StateText -match "Warning") { $BackupStatus = "Warning" }',
    '                elseif ($StateText -match "InProgress|Running") { $BackupStatus = "Running" }',
    '                elseif ($StateText -match "Completed|Success") { $BackupStatus = "Healthy" }',
    '                else { $BackupStatus = $StateText }',
    '                if ($LastJob.EndTime) { $BackupLastRun = $LastJob.EndTime.ToUniversalTime().ToString("yyyy-MM-dd HH:mm") }',
    '            } else {',
    '                $BackupStatus = "No Recent Backup"',
    '            }',
    '            try { $Usage = Get-OBMachineUsage -ErrorAction Stop; if ($Usage -and $Usage.StorageUsedByMachineInBytes) { $BackupSizeGb = [math]::Round(($Usage.StorageUsedByMachineInBytes / 1GB), 2) } } catch {}',
    '            try { $Rps = @(Get-OBAllRecoveryPoints -ErrorAction Stop); $BackupSnaps = $Rps.Count } catch {}',
    '        } catch {',
    '            $Ev = Get-WinEvent -LogName "CloudBackup/Operational" -MaxEvents 15 -ErrorAction SilentlyContinue | Where-Object { $_.Message -match "backup" } | Select-Object -First 1',
    '            if ($Ev) {',
    '                $BackupStatus = if ($Ev.LevelDisplayName -eq "Error") { "Failed" } elseif ($Ev.LevelDisplayName -eq "Warning") { "Warning" } else { "Healthy" }',
    '                $BackupLastRun = $Ev.TimeCreated.ToUniversalTime().ToString("yyyy-MM-dd HH:mm")',
    '            } else {',
    '                $BackupStatus = "Error"',
    '            }',
    '        }',
    '    }',
    '} elseif ($AcronisSvc) {',
    '    $BackupStatus = if ($AcronisSvc.Status -eq "Running") { "OK" } else { "Agent Stopped" }',
    '    $LatestAcronis = Get-ChildItem "C:\\ProgramData\\Acronis" -Recurse -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1',
    '    if ($LatestAcronis) { $BackupLastRun = $LatestAcronis.LastWriteTime.ToUniversalTime().ToString("yyyy-MM-dd HH:mm") }',
    '} else {',
    '    $LastSuccess = Get-WinEvent -FilterHashtable @{LogName="Microsoft-Windows-Backup"; Id=4} -MaxEvents 1 -ErrorAction SilentlyContinue',
    '    $LastFailure = Get-WinEvent -FilterHashtable @{LogName="Microsoft-Windows-Backup"; Id=5,19} -MaxEvents 1 -ErrorAction SilentlyContinue',
    '    if ($LastSuccess) {',
    '        $BackupLastRun = $LastSuccess.TimeCreated.ToUniversalTime().ToString("yyyy-MM-dd HH:mm")',
    '        $BackupStatus  = if ($LastFailure -and ($LastFailure.TimeCreated -gt $LastSuccess.TimeCreated)) { "Failed" } else { "Healthy" }',
    '    } else { $BackupStatus = "No Recent Backup" }',
    '}',
    '$Payload = @{',
    '    server_id        = $ServerId',
    '    cpu_pct          = $CpuPct',
    '    cpu_cores        = $CpuCores',
    '    mem_pct          = $MemPct',
    '    ram_used_gb      = $RamUsed',
    '    ram_total_gb     = $RamTotal',
    '    disk_pct         = $DiskPct',
    '    disk_count       = $DiskCount',
    '    disk_total_gb    = $DiskTotal',
    '    raid_type        = $RaidType',
    '    disk_health      = $DiskHealth',
    '    backup_status    = $BackupStatus',
    '    backup_last_run  = $BackupLastRun',
    '    backup_size_gb   = $BackupSizeGb',
    '    backup_snapshots = $BackupSnaps',
    '} | ConvertTo-Json',
    'Invoke-RestMethod -Uri $PortalUrl -Method Post -Headers @{"X-Agent-Token"=$AgentToken; "Content-Type"="application/json"} -Body $Payload'
)
[System.IO.File]::WriteAllLines("C:\\Scripts\\MonsterOpsAgent.ps1", $Lines)
schtasks /Create /SC MINUTE /MO 5 /TN "MonsterOpsAgent" /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\\Scripts\\MonsterOpsAgent.ps1" /RU SYSTEM /RL HIGHEST /F
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Scripts\\MonsterOpsAgent.ps1"`;
  } else {
    script = `# Run as root on Linux / Plesk Server: ${s.name}
cat << 'EOF' | sudo tee /usr/local/bin/monster-ops-agent.sh >/dev/null
#!/bin/bash
PORTAL_URL="${portalUrl}"
AGENT_TOKEN="${AGENT_TOKEN}"
SERVER_ID=${s.id}
BACKUP_TYPE="${bType}"

CPU_CORES=$(nproc)
CPU_IDLE=$(top -bn2 -d 1 | grep "Cpu(s)" | tail -n1 | awk -F',' '{for(i=1;i<=NF;i++) if($i ~ /id/) print $i}' | awk '{print $1}')
CPU_PCT=$(awk -v idle="$CPU_IDLE" 'BEGIN { printf "%.1f", 100 - idle }')

read RAM_USED RAM_TOTAL MEM_PCT <<< $(free -b | awk '/Mem:/ { printf "%.1f %.1f %.1f", ($2-$7)/1073741824, $2/1073741824, ($2-$7)/$2 * 100.0 }')

DISK_COUNT=$(lsblk -dn -o TYPE 2>/dev/null | grep -c '^disk$')
[ -z "$DISK_COUNT" ] || [ "$DISK_COUNT" -eq 0 ] && DISK_COUNT=1
read DISK_TOTAL DISK_PCT <<< $(df -B1 -x tmpfs -x devtmpfs -x overlay -x squashfs --total | awk '/^total/ { gsub(/%/,"",$5); printf "%.1f %s", $2/1073741824, $5 }')

RAID_TYPE="Single / Virtual"
DISK_HEALTH="Healthy"
if [ -f /proc/mdstat ] && grep -q "active raid" /proc/mdstat; then
    RAID_LVL=$(grep -oE "raid[0-9]+" /proc/mdstat | head -n1 | tr 'a-z' 'A-Z')
    RAID_TYPE="Linux MD ($RAID_LVL)"
    if grep -q "_" /proc/mdstat; then
        DISK_HEALTH="Degraded"
    fi
elif command -v lspci >/dev/null 2>&1 && lspci | grep -qiE "RAID|MegaRAID|Smart Array|PERC"; then
    RAID_TYPE="Hardware RAID"
fi

PLESK_VER=""
PLESK_DOMAINS="null"
PLESK_SVCS=""
BACKUP_STATUS="OK"
LAST_RUN=""
BACKUP_SIZE_GB="null"
SNAPS="null"

if command -v plesk >/dev/null 2>&1; then
    PLESK_VER=$(plesk version 2>/dev/null | awk '/Product version:/ {print $3}')
    PLESK_DOMAINS=$(plesk bin site -l 2>/dev/null | wc -l)

    DOWN_SVCS=""
    systemctl is-active --quiet sw-engine || DOWN_SVCS="$DOWN_SVCS Plesk"
    (systemctl is-active --quiet nginx || systemctl is-active --quiet apache2 || systemctl is-active --quiet httpd) || DOWN_SVCS="$DOWN_SVCS Web"
    (systemctl is-active --quiet mariadb || systemctl is-active --quiet mysql) || DOWN_SVCS="$DOWN_SVCS DB"
    (systemctl is-active --quiet postfix || systemctl is-active --quiet dovecot) || DOWN_SVCS="$DOWN_SVCS Mail"

    if [ -z "$DOWN_SVCS" ]; then
        PLESK_SVCS="Web, DB & Mail OK"
    else
        PLESK_SVCS="Down:$DOWN_SVCS"
    fi
fi

if [ "$BACKUP_TYPE" = "azure_blob" ] || { [ "$BACKUP_TYPE" != "plesk_backup" ] && [ -f /var/lib/monster-ops/azure-backup.json ]; }; then
    if [ -f /var/lib/monster-ops/azure-backup.json ]; then
        AZ_INFO=$(python3 - << 'PYEOF'
import json, time
try:
    with open("/var/lib/monster-ops/azure-backup.json", "r", encoding="utf-8") as f:
        d = json.load(f)
    st = str(d.get("status") or "Error").replace("|", " ").replace('"', "")
    ts = int(d.get("last_ts") or 0)
    max_h = float(d.get("max_age_hours") or 26)
    if st in ("OK", "Healthy") and ts > 0 and (time.time() - ts) > (max_h * 3600):
        st = "Failed"
    lr = str(d.get("last_run") or "").replace("|", " ").replace('"', "")
    sz = d.get("size_gb")
    sn = d.get("snapshots")
    sz_s = "null" if sz is None or sz == "" else str(round(float(sz), 2))
    sn_s = "null" if sn is None or sn == "" else str(int(sn))
    print(f"{st}|{lr}|{sz_s}|{sn_s}")
except Exception:
    print("Error||null|null")
PYEOF
)
        IFS='|' read -r BACKUP_STATUS LAST_RUN BACKUP_SIZE_GB SNAPS <<< "$AZ_INFO"
    else
        BACKUP_STATUS="Waiting for Data"
    fi
elif command -v plesk >/dev/null 2>&1; then
    PMM_LOG=$(ls -t /var/log/plesk/PMM/backup-*/backup.log 2>/dev/null | head -n1)
    if [ -n "$PMM_LOG" ]; then
        LAST_RUN=$(date -u -r "$PMM_LOG" +"%Y-%m-%d %H:%M")
        if grep -qiE "status=\"error\"|Failed to pack|fatal error" "$PMM_LOG"; then
            BACKUP_STATUS="Error"
        else
            BACKUP_STATUS="OK"
        fi
    fi
    DUMP_DIR=$(awk -F'=' '/^DUMP_D/ {gsub(/ /,"",$2); print $2}' /etc/psa/psa.conf 2>/dev/null)
    if [ -n "$DUMP_DIR" ] && [ -d "$DUMP_DIR" ]; then
        SNAPS=$(find "$DUMP_DIR" -maxdepth 3 -name "*.xml" 2>/dev/null | wc -l)
    fi
elif systemctl is-active --quiet acronis_mms; then
    BACKUP_STATUS="OK"
    LAST_RUN=$(find /var/lib/Acronis -type f -printf '%TY-%Tm-%Td %TH:%TM\\n' 2>/dev/null | sort -r | head -n 1)
elif [ -f /var/lib/prometheus/node-exporter/zerobyte.prom ]; then
    ZB_ST=$(awk '/^zerobyte_status/ {print $2}' /var/lib/prometheus/node-exporter/zerobyte.prom)
    SNAPS=$(awk '/^zerobyte_snapshots_count/ {print int($2)}' /var/lib/prometheus/node-exporter/zerobyte.prom)
    BACKUP_STATUS=$([ "$ZB_ST" = "1" ] && echo "OK" || echo "Check")
    LAST_RUN=$(date -u +"%Y-%m-%d %H:%M")
fi

curl -s -X POST "$PORTAL_URL" \\
  -H "X-Agent-Token: $AGENT_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d "{
    \\"server_id\\": $SERVER_ID,
    \\"cpu_pct\\": $CPU_PCT,
    \\"cpu_cores\\": $CPU_CORES,
    \\"mem_pct\\": $MEM_PCT,
    \\"ram_used_gb\\": $RAM_USED,
    \\"ram_total_gb\\": $RAM_TOTAL,
    \\"disk_pct\\": $DISK_PCT,
    \\"disk_count\\": $DISK_COUNT,
    \\"disk_total_gb\\": $DISK_TOTAL,
    \\"raid_type\\": \\"$RAID_TYPE\\",
    \\"disk_health\\": \\"$DISK_HEALTH\\",
    \\"plesk_version\\": \\"$PLESK_VER\\",
    \\"plesk_domains\\": \${PLESK_DOMAINS:-null},
    \\"plesk_services\\": \\"$PLESK_SVCS\\",
    \\"backup_status\\": \\"$BACKUP_STATUS\\",
    \\"backup_last_run\\": \\"$LAST_RUN\\",
    \\"backup_size_gb\\": \${BACKUP_SIZE_GB:-null},
    \\"backup_snapshots\\": \${SNAPS:-null}
  }" >/dev/null
EOF
sudo chmod +x /usr/local/bin/monster-ops-agent.sh
echo "*/5 * * * * root /usr/local/bin/monster-ops-agent.sh" | sudo tee /etc/cron.d/monster-ops
sudo /usr/local/bin/monster-ops-agent.sh`;
  }

  document.getElementById('agent-script-code').textContent = script;
  openModal('modal-agent-script');
}

function copyAgentScript() {
  const code = document.getElementById('agent-script-code').textContent;
  navigator.clipboard.writeText(code);
  showToast('Agent installer script copied to clipboard!');
}

async function submitServer(e) {
  e.preventDefault();
  const editId = document.getElementById('srv-edit-id').value;
  const payload = {
    name: document.getElementById('srv-name').value,
    hostname_ip: document.getElementById('srv-ip').value,
    os_type: document.getElementById('srv-os').value,
    provider: document.getElementById('srv-provider').value,
    metrics_url: document.getElementById('srv-metrics-url').value,
    backup_type: document.getElementById('srv-backup-type').value,
    backup_metrics_url: document.getElementById('srv-backup-url').value,
    plesk_url: document.getElementById('srv-plesk').value,
    rustdesk_id: document.getElementById('srv-rustdesk').value,
    meshcentral_url: document.getElementById('srv-mesh').value,
    xcitium_url: document.getElementById('srv-xcitium').value
  };

  if (editId) {
    await apiFetch(`/api/servers/${editId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    showToast('Server updated.');
  } else {
    await apiFetch('/api/servers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    showToast('Server added. Click "📋 1-Click Agent" on its card to copy the agent script.');
  }
  closeModal('modal-server');
  await loadDashboard();
}

async function deleteServer(id) {
  if (!confirm('Remove this server from monitoring?')) return;
  await apiFetch(`/api/servers/${id}`, { method: 'DELETE' });
  await loadDashboard();
}
