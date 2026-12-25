"""Per-username fixed-window throttle. Edge per-IP limiting is still required."""
from datetime import timedelta
import hashlib,hmac,unicodedata
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import LoginWindow

def login_slot(username,client_ip=None):
    normalized=unicodedata.normalize("NFKC",username).casefold().encode("utf-8")
    secret=settings.SECRET_KEY.encode()
    # Separate key namespaces so no username aliases a global/IP limiter.
    keys=[(hmac.new(secret,b"name-login:"+normalized,hashlib.sha256).hexdigest(),5)]
    if client_ip:
        keys.insert(0,(hmac.new(secret,b"ip-login:"+client_ip.encode(),hashlib.sha256).hexdigest(),30))
        keys.append((hmac.new(secret,b"global-login",hashlib.sha256).hexdigest(),300))
    now=timezone.now()
    with transaction.atomic():
        old=now-timedelta(minutes=15)
        LoginWindow.objects.filter(window_start__lte=old).delete()
        for key,limit in keys:
            row,_=LoginWindow.objects.get_or_create(fingerprint=key,defaults={"window_start":now,"attempts":0})
            if row.attempts>=limit:return False
            row.attempts+=1;row.save(update_fields=["attempts"])
        return True
