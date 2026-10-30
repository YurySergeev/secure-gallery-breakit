
# Create limited database account (SR-14). Postgres runs once, password comes from .env.
set -e

: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set in .env}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v app_pw="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE gallery_app LOGIN PASSWORD :'app_pw';
SQL
