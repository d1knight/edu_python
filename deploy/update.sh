#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/var/www/python_basic"
cd "$PROJECT_DIR"

git config --global --get-all safe.directory 2>/dev/null | grep -qx "$PROJECT_DIR" || git config --global --add safe.directory "$PROJECT_DIR"
git pull --ff-only

.venv/bin/pip install -r requirements.txt
chown -R www-data:www-data "$PROJECT_DIR"

sudo -u www-data .venv/bin/python manage.py migrate --noinput
sudo -u www-data .venv/bin/python manage.py load_all_topics
sudo -u www-data .venv/bin/python manage.py collectstatic --noinput

systemctl restart python_basic
systemctl status python_basic --no-pager -n 10
