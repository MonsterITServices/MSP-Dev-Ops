# Local SQLite databases & runtime data (NEVER commit these)
data/
*.db
*.sqlite
*.sqlite3
*.sqlite3-wal
*.sqlite3-shm

# Environment & local override files
.env
.env.*
!.env.example
docker-compose.yml
!docker-compose.example.yml

# Python cache
__pycache__/
*.py[cod]
*$py.class
.venv/
venv/

# Backups, logs & OS artifacts
*.bak
*.log
.DS_Store
Thumbs.db