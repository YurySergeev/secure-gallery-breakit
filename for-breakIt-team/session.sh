# Secure Gallery: curl helpers for poking at the running app from a shell.
#
#   source for-breakIt-team/session.sh      (bash; on Windows use Git Bash)
#   sg_login admin 'the-password'
#   sg_get /occupancy
#   sg_post /events/new person_id=1 event_type=enter_gallery room_id=
#
# Each command prints the HTTP status (and redirect target) to stderr and the response body to stdout,
# so you can pipe the body: sg_get /history | grep -c '<tr><td>'
# The login cookie and the CSRF cookie live in $SG_JAR; sg_post fetches a fresh CSRF token for every request.
# Needs curl. curl sends the app's Secure cookies to http://127.0.0.1, so COOKIE_SECURE=true is fine.

_sg_native_path() {  # internal: Git Bash on Windows: give curl a Windows path, even with MSYS_NO_PATHCONV set
  if command -v cygpath > /dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi
}

SG_URL="${SG_URL:-http://127.0.0.1:8000}"
SG_JAR="$(_sg_native_path "${SG_JAR:-${TMPDIR:-/tmp}/sg-cookies-$$.txt}")"

_sg_request() {  # internal: curl with the cookie jar; prints status to stderr, body to stdout
  local body status
  body=$(_sg_native_path "$(mktemp)")
  status=$(curl -s -o "$body" -w '%{http_code} %{redirect_url}' -b "$SG_JAR" -c "$SG_JAR" "$@")
  cat "$body"
  rm -f "$body"
  echo "HTTP $status" >&2
}

# sg_token [PAGE]: prints a CSRF token for the current session, taken from PAGE's forms (default: /, or /login when logged out)
sg_token() {
  curl -s -L -b "$SG_JAR" -c "$SG_JAR" "$SG_URL${1:-/}" \
    | grep -o 'name="csrf_token" value="[^"]*"' | head -n 1 | sed 's/.*value="//; s/"$//'
}

# sg_login USER PASSWORD: logs in (302 = success, 401 = failed, 429 = rate limited)
sg_login() {
  local token
  token=$(sg_token /login)
  _sg_request --data-urlencode "csrf_token=$token" --data-urlencode "username=$1" \
    --data-urlencode "password=$2" "$SG_URL/login" > /dev/null
}

# sg_logout: ends the session on the server (303 = success)
sg_logout() {
  sg_post /logout > /dev/null
}

# sg_get PATH: GET as the current session, e.g. sg_get '/history?person=1&from=2026-10-01'
sg_get() {
  _sg_request "$SG_URL$1"
}

# sg_post PATH [field=value ...]: POST a form with a fresh CSRF token, e.g. sg_post /admin/rooms name=Textiles
sg_post() {
  local path="$1" token field
  shift
  token=$(sg_token)
  local args=(--data-urlencode "csrf_token=$token")
  for field in "$@"; do
    args+=(--data-urlencode "$field")
  done
  _sg_request "${args[@]}" "$SG_URL$path"
}

# sg_post_raw PATH [field=value ...]: POST exactly these fields, with no CSRF token added
sg_post_raw() {
  local path="$1" field
  shift
  local args=(-X POST)
  for field in "$@"; do
    args+=(--data-urlencode "$field")
  done
  _sg_request "${args[@]}" "$SG_URL$path"
}

# sg_whoami: prints the logged-in username and role, or "logged out"
sg_whoami() {
  local who
  who=$(curl -s -b "$SG_JAR" -c "$SG_JAR" "$SG_URL/" | tr -d '\n' | grep -o '<div class="account">.*</form>' \
    | sed 's/<[^>]*>/ /g; s/Log out//; s/  */ /g; s/^ //; s/ $//')
  echo "${who:-logged out}"
}

# sg_forget: deletes the cookie jar (starts a new, logged-out browser session)
sg_forget() {
  rm -f "$SG_JAR"
}

# sg_help: lists these commands
sg_help() {
  grep -E '^# sg_' "${BASH_SOURCE[0]:-$0}" | sed 's/^# //'
}
