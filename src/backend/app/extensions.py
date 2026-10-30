"""Flask extensions, created once and bound to the app in create_app."""
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

csrf = CSRFProtect()  # SR-6: every POST needs the form's csrf_token

# SR-7: no default limits (the oracle must not be throttled on normal pages); /login sets its own.
# In memory, so per process: the Dockerfile runs one Gunicorn worker to keep the limit exact.
limiter = Limiter(get_remote_address, storage_uri="memory://", default_limits=[])
