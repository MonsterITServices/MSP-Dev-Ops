# Pre-GitHub Upload Sanitization Checklist

Before pushing your code to a public GitHub repository, replace these personal/company-specific defaults in your copies of `app.py`, `whmcs_api.py`, and `index.html`:

## 1. `app.py` (CRITICAL — Contains your live WHMCS tokens & default password)
Look for `default_settings` and the initial admin user inside `init_db()`:
* Replace `"whmcs_status_url": "https://www.monster-it.co.uk/grafana_status.php"` with `""` (or `"https://billing.example.com/grafana_status.php"`).
* Replace `"whmcs_status_token": "8f3ke91a-xyz-monster-it"` with `""`.
* Replace `"whmcs_tracker_url": "https://www.monster-it.co.uk/index.php?m=ServerUpdateTracker"` with `""`.
* Replace `"whmcs_tracker_key": "8f3ke91a-xyz-monster-it"` with `""`.
* Replace `hash_password("MonsterIT2026!")` with `hash_password("ChangeMeImmediately123!")`.

## 2. `whmcs_api.py`
* Replace `'https://www.monster-it.co.uk/includes/api.php'` (2 occurrences) with `'https://billing.example.com/includes/api.php'`.

## 3. `index.html`
* Replace `https://www.monster-it.co.uk/admin` (in the sidebar, WHMCS header link, and `const WHMCS_ADMIN_BASE`) with `https://billing.example.com/admin`.
* Replace placeholder text `https://rustdesk.monster-it.co.uk/webclient2` with `https://rustdesk.example.com/webclient2`.
* Replace `placeholder="e.g. alextovey"` with `placeholder="e.g. admin"`.
* Replace `placeholder="8f3ke91a-xyz-turtletots"` in the Add WordPress Site modal with `placeholder="your-status-token"`.
* Optionally replace `"Monster IT Operations Portal"` with `"Unified IT Operations Portal"` if you want it completely white-labeled.

## 4. `integrations.py`
* In `chat_with_gemini`, update `"You are the Monster IT Services technical operations assistant..."` to `"You are an IT Operations technical assistant..."` if you want it white-labeled.

## 5. Final Verification Before `git push`
Run this command in your repo folder before pushing to confirm zero secrets or personal domains remain:
```bash
grep -rnE "monster-it|8f3ke91a|alextovey|turtletots|AIzaSy" . --exclude-dir=data --exclude-dir=.git
```
Make sure `git status` does **not** list `data/ops.db` or `.env`.