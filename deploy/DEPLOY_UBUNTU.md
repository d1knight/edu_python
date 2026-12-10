# Деплой Python Basic LMS через Git на `178.62.30.40` (`python.mdauletov.uz`)

Сервер: Ubuntu 24.04.5 LTS (`178.62.30.40`), 512 МБ ОЗУ, диск `8.65 GB`.
- Удаляем: **`random-user-bot.service`** (`/opt/random_user_bot`) и старый **`edtech.service`** (`/var/www/python_backend`, Nginx `python_backend`).
- Не трогаем: **`nukus-forex.service`** (`trade.mdauletov.uz`), **`turkce_milliy.service`** (`mdauletov.uz`) и уже настроенный SSL-сертификат для **`python.mdauletov.uz`**.

---

## Шаг 1. Удаление `random-user-bot` и старого сайта `python_backend` (на сервере `178.62.30.40`)

```bash
# 1. Проверьте, что SSL-сертификат для python.mdauletov.uz на месте:
ls -la /etc/letsencrypt/live/python.mdauletov.uz/

# 2. Остановка и удаление бота random-user-bot:
systemctl stop random-user-bot.service
systemctl disable random-user-bot.service
rm -f /etc/systemd/system/random-user-bot.service
rm -rf /opt/random_user_bot

# 3. Остановка и удаление старого сайта python.mdauletov.uz:
systemctl stop edtech.service
systemctl disable edtech.service
rm -f /etc/systemd/system/edtech.service
rm -f /etc/nginx/sites-enabled/python_backend
rm -f /etc/nginx/sites-available/python_backend
rm -rf /var/www/python_backend /run/edtech

# 4. Перезагрузка конфигов systemd, чистка кэша/логов и проверка:
systemctl daemon-reload
nginx -t && systemctl reload nginx
apt autoremove -y && apt clean
journalctl --vacuum-time=7d
df -h / && free -h
```

*(По желанию можно перезагрузить сервер: `systemctl reboot`, затем снова зайти `ssh root@178.62.30.40`.)*

---

## Шаг 2. Публикация в Git-репозиторий (на Windows) и клонирование на сервер

1. Создайте пустой репозиторий на GitHub (например, `python-basic`, **без** README / `.gitignore`).
2. Привяжите его и отправьте код из PowerShell (`d:\edtech\python_basic`):

```powershell
cd d:\edtech\python_basic
git remote add origin https://github.com/ВАШ_ЛОГИН/python-basic.git
git push -u origin main
```

3. Клонируйте репозиторий **на сервере `178.62.30.40`** в `/var/www/python_basic`:

```bash
git clone https://github.com/ВАШ_ЛОГИН/python-basic.git /var/www/python_basic
```

> [!TIP]
> **Если репозиторий приватный**, есть 2 удобных способа клонировать его на сервер:
> - **Через Deploy Key (SSH, рекомендуется):** на сервере выполните `ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519` и `cat ~/.ssh/id_ed25519.pub`, добавьте ключ в **GitHub → Repo → Settings → Deploy keys → Add deploy key**, затем клонируйте: `git clone git@github.com:ВАШ_ЛОГИН/python-basic.git /var/www/python_basic`.
> - **Либо через HTTPS Token:** `git clone https://ВАШ_TOKEN@github.com/ВАШ_ЛОГИН/python-basic.git /var/www/python_basic`.

---

## Шаг 3. Виртуальное окружение, `.env`, база SQLite и статика

На сервере `178.62.30.40`:

```bash
cd /var/www/python_basic
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

SECRET=$(.venv/bin/python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())")
cat > /var/www/python_basic/.env <<EOF
DJANGO_SECRET_KEY=${SECRET}
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=python.mdauletov.uz,178.62.30.40
DJANGO_CSRF_TRUSTED_ORIGINS=https://python.mdauletov.uz
DJANGO_USE_HTTPS=True
EOF

.venv/bin/python manage.py migrate
.venv/bin/python manage.py load_all_topics
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py createsuperuser

mkdir -p /var/www/python_basic/media
chown -R www-data:www-data /var/www/python_basic
```

---

## Шаг 4. Запуск Gunicorn и включение Nginx для `python.mdauletov.uz`

```bash
cp /var/www/python_basic/deploy/python_basic.service /etc/systemd/system/python_basic.service
systemctl daemon-reload
systemctl enable --now python_basic
systemctl status python_basic --no-pager

cp /var/www/python_basic/deploy/nginx_python_basic.conf /etc/nginx/sites-available/python_basic
ln -sf /etc/nginx/sites-available/python_basic /etc/nginx/sites-enabled/python_basic
nginx -t && systemctl reload nginx
```

*(Если при `nginx -t` сертификат `/etc/letsencrypt/live/python.mdauletov.uz/` не найден, выпустите его командой `certbot --nginx -d python.mdauletov.uz`.)*

---

## Шаг 5. Обновление сайта в 1 команду (при добавлении Тем 3, 4 и т.д.)

1. **На Windows** после добавления `data/topics/topic_03.json`:
   ```powershell
   git add .
   git commit -m "Add topic 3"
   git push
   ```
2. **На сервере `178.62.30.40`** запустите:
   ```bash
   bash /var/www/python_basic/deploy/update.sh
   ```
   Скрипт сам подтянет изменения через `git pull --ff-only`, обновит зависимости, применит миграции, загрузит новые темы (не затрагивая прогресс и `db.sqlite3`), соберёт статику и перезапустит `python_basic`.
