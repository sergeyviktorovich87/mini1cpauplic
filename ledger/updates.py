"""Owner-only fixed host update request bridge; no shell, credentials or Docker access."""
import datetime as dt
import json
import os
import re
import stat
import uuid
from django.conf import settings
from django.views.decorators.http import require_http_methods
from .permissions import platform_admin
from .views import body, reply

CURRENT_VERSION = "0.1.1-alpha26"
STATUS_UID = 0
DATA_DIR = "/data"
STATUS = "update-status.json"
REQUEST = "update-request.json"
SCHEDULE = "03:00 Asia/Yakutsk"
STATES = {"checking", "available", "up_to_date", "applying", "updated", "held", "error", "ready"}
KEYS = {"state", "installed", "available", "request_id", "checked_at", "auto_enabled", "schedule"}
VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}-alpha(?:[1-9][0-9]{0,5})?")
MAX_BYTES = 8192
ADVICE = "update-advice.json"
ADVICE_BYTES = 1024
MAX_COOLDOWN = 7200
ADVICE_REASONS = {"GITHUB_RATE_LIMITED", "GITHUB_RATE_BUDGET_LOW", "ATTESTATION_TRUST_ROOT_UNAVAILABLE"}
ADVICE_KEYS = {"reason", "retry_at", "request_id", "checked_at", "installed"}


def update_admin(user):
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    return platform_admin(user) if settings.WORKSPACES_ENABLED else bool(user.is_superuser)


def _version(v):
    return v is None or (type(v) is str and VERSION.fullmatch(v) is not None)


def _read_status(fd):
    f = os.open(STATUS, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        s = os.fstat(f)
        if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != STATUS_UID or s.st_mode & 0o022 or not 0 < s.st_size <= MAX_BYTES:
            raise ValueError()
        raw = os.read(f, MAX_BYTES + 1)
        if len(raw) != s.st_size or len(raw) > MAX_BYTES:
            raise ValueError()
        def unique(pairs):
            d = {}
            for k, v in pairs:
                if k in d: raise ValueError()
                d[k] = v
            return d
        p = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if type(p) is not dict or not KEYS <= set(p) <= KEYS | {"changes"}:
            raise ValueError()
        if type(p["state"]) is not str or p["state"] not in STATES or not _version(p["installed"]) or not _version(p["available"]):
            raise ValueError()
        if p["request_id"] is not None and (type(p["request_id"]) is not str or str(uuid.UUID(p["request_id"],version=4)) != p["request_id"]):
            raise ValueError()
        changes = p.get("changes",[])
        if type(changes) is not list or len(changes)>10 or any(type(x) is not str or not 1<=len(x)<=160 or any(ord(c)<32 or 127<=ord(c)<=159 or 0xD800<=ord(c)<=0xDFFF for c in x) for x in changes):
            raise ValueError()
        p["changes"] = changes
        if type(p["checked_at"]) is not str or len(p["checked_at"]) > 40 or type(p["auto_enabled"]) is not bool or p["schedule"] != SCHEDULE:
            raise ValueError()
        checked = dt.datetime.fromisoformat(p["checked_at"].replace("Z","+00:00"))
        if checked.tzinfo is None or checked.utcoffset() != dt.timedelta(0):
            raise ValueError()
        age = (dt.datetime.now(dt.timezone.utc) - checked).total_seconds()
        if age < -60:
            raise ValueError()
        return p, age
    finally:
        os.close(f)


def _read_advice(fd, status):
    if status["state"] != "error":
        return None
    f = None
    try:
        f = os.open(ADVICE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        st = os.fstat(f)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != STATUS_UID or stat.S_IMODE(st.st_mode) != 0o644 or not 0 < st.st_size <= ADVICE_BYTES:
            return None
        raw = os.read(f, ADVICE_BYTES + 1)
        if len(raw) != st.st_size or len(raw) > ADVICE_BYTES:
            return None
        def unique(pairs):
            out = {}
            for k, v in pairs:
                if k in out: raise ValueError()
                out[k] = v
            return out
        a = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if type(a) is not dict or set(a) != ADVICE_KEYS:
            return None
        if type(a["reason"]) is not str or a["reason"] not in ADVICE_REASONS or type(a["retry_at"]) is not int:
            return None
        if any(a[k] != status[k] for k in ("request_id", "checked_at", "installed")):
            return None
        checked = dt.datetime.fromisoformat(status["checked_at"].replace("Z", "+00:00"))
        if checked.tzinfo is None or checked.utcoffset() != dt.timedelta(0): return None
        now = dt.datetime.now(dt.timezone.utc).timestamp()
        if not now < a["retry_at"] <= checked.timestamp() + MAX_COOLDOWN + 60:
            return None
        return {"reason":a["reason"], "retry_at":a["retry_at"]}
    except (OSError, ValueError, TypeError, OverflowError, KeyError):
        return None
    finally:
        if f is not None: os.close(f)


def _exists(fd):
    try:
        os.stat(REQUEST, dir_fd=fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def _snapshot(fd):
    try:
        p, age = _read_status(fd)
    except FileNotFoundError:
        p, age = {"state":"unconfigured", "installed":None, "available":None,"request_id":None,"checked_at":None,"auto_enabled":False,"schedule":SCHEDULE}, float("inf")
    except (OSError,ValueError,TypeError,OverflowError):
        p, age = {"state":"unavailable","installed":None,"available":None,"request_id":None,"checked_at":None,"auto_enabled":False,"schedule":SCHEDULE}, float("inf")
    if p["state"] in {"updated","up_to_date"} and p["installed"] != CURRENT_VERSION:
        p["state"] = "ready"
    p["current_version"] = CURRENT_VERSION
    p["pending"] = _exists(fd)
    p["stale"] = age > 1800
    if p["state"] != "available" or p["stale"] or p["installed"] != CURRENT_VERSION:
        p["changes"] = []
    busy = p["state"] in {"checking","applying"} and age <= 3600
    p["configured"] = p["state"] not in {"unconfigured","unavailable"}
    advice = _read_advice(fd,p)
    if advice is not None: p["advice"] = advice
    p["can_check"] = p["configured"] and not p["pending"] and not busy and advice is None
    p["can_apply"] = (p["can_check"] and p["state"] == "available" and not p["stale"]
        and p["installed"] == CURRENT_VERSION and p["available"] not in {None,CURRENT_VERSION} and p["request_id"] is not None)
    # Never present a verified candidate as installable on stale/mismatched status.
    return p


def _publish(fd, action, checked_request_id=None):
    request_id = str(uuid.uuid4())
    tmp = ".update-request-" + request_id
    data = {"action":action,"request_id":request_id}
    if action == "apply": data["checked_request_id"] = checked_request_id
    raw = json.dumps(data, separators=(",",":")).encode()
    file_fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(file_fd, "wb") as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        # Atomic no-overwrite publication, never follow or replace a competing marker.
        os.link(tmp, REQUEST, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        os.unlink(tmp, dir_fd=fd)
    os.fsync(fd)
    return request_id


@require_http_methods(["GET","POST"])
def updates(request):
    if not request.user.is_authenticated:
        return reply({"error":"authentication_required"},401)
    if not update_admin(request.user):
        return reply({"error":"forbidden"},403)
    action = None
    checked_request_id = None
    if request.method == "POST":
        if request.headers.get("X-Mini-Actor") != str(request.user.pk):
            return reply({"error":"account_changed"},401)
        try:
            if len(request.body) > 1024:
                raise ValueError()
            d = body(request, ["action"], ["checked_request_id"])
            action = d["action"]
            if type(action) is not str or action not in {"check","apply"}:
                raise ValueError()
            if action == "apply":
                checked_request_id = d.get("checked_request_id")
                if type(checked_request_id) is not str or str(uuid.UUID(checked_request_id,version=4)) != checked_request_id:
                    raise ValueError()
            elif "checked_request_id" in d:
                raise ValueError()
        except (ValueError,TypeError,UnicodeError):
            return reply({"error":"invalid_input"},400)
    try:
        fd = os.open(DATA_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return reply({"error":"updater_unavailable"},503)
    try:
        p = _snapshot(fd)
        if action is None: return reply(p)
        if not p["can_"+action] or (action == "apply" and p["request_id"] != checked_request_id):
            return reply({"error":"update_not_ready"},409)
        try:
            key = _publish(fd, action, checked_request_id)
        except FileExistsError:
            return reply({"error":"update_not_ready"},409)
        return reply({"accepted":True,"request_id":key},202)
    except OSError:
        return reply({"error":"updater_unavailable"},503)
    finally:
        os.close(fd)
