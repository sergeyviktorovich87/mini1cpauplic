class PrivateApiMiddleware:
    """Force host validation even when a view never calls get_host."""
    def __init__(self,get_response):
        self.get_response=get_response
    def __call__(self,request):
        request.get_host()
        response=self.get_response(request)
        response["Cache-Control"]="private, no-store"
        return response

class ActorBindingMiddleware:
    """UI requests bind to the account that supplied the displayed snapshot."""
    def __init__(self,get_response):
        self.get_response=get_response
    def __call__(self,request):
        from django.http import JsonResponse
        key=request.session.get("mini_passkey_id")
        if key and request.user.is_authenticated:
            from .models import Passkey
            from django.contrib.auth import logout
            from uuid import UUID
            try:valid=Passkey.objects.filter(id=UUID(key),account__user=request.user,revoked=False).exists()
            except (ValueError,TypeError,AttributeError):valid=False
            if not valid:
                logout(request)
                return JsonResponse({"error":"passkey_revoked"},status=401)
        expected=request.headers.get("X-Mini-Actor")
        if expected is not None and (not request.user.is_authenticated or expected!=str(request.user.pk)):
            return JsonResponse({"error":"account_changed"},status=401)
        return self.get_response(request)

class EdgeGuardMiddleware:
    """Production API only accepts HTTPS via one known reverse proxy."""
    def __init__(self,get_response):
        self.get_response=get_response
    def __call__(self,request):
        from django.conf import settings
        from django.http import JsonResponse
        import ipaddress
        request.mini_client_ip=None
        if settings.PRODUCTION:
            # Local container health probe sees only a non-secret health result.
            if request.path=="/healthz" and request.method=="GET" and request.META.get("REMOTE_ADDR")=="127.0.0.1":
                return self.get_response(request)
            try:
                peer=str(ipaddress.ip_address(request.META.get("REMOTE_ADDR","")))
                ip=ipaddress.ip_address(request.headers.get("X-Mini-Client-IP",""))
            except ValueError:return JsonResponse({"error":"proxy_required"},status=403)
            if peer!=settings.PROXY_IP or not request.is_secure() or request.headers.get("X-Forwarded-Proto")!="https":
                return JsonResponse({"error":"proxy_required"},status=403)
            # Group v6 addresses by /64 to avoid trivial address rotation; v4-mapped normalize.
            if isinstance(ip,ipaddress.IPv6Address) and ip.ipv4_mapped:ip=ip.ipv4_mapped
            request.mini_client_ip=str(ipaddress.ip_network(str(ip)+"/64",strict=False)) if ip.version==6 else str(ip)
        if request.method=="POST":
            raw=request.META.get("CONTENT_LENGTH","")
            if not raw.isascii() or not raw.isdigit():return JsonResponse({"error":"length_required"},status=411)
            limit=settings.DATA_UPLOAD_MAX_MEMORY_SIZE
            import re
            if re.fullmatch(r"/api/v1/orgs/[0-9a-fA-F-]{36}/directory-import/(preview|commit)",request.path):
                if request.content_type!="application/octet-stream" or request.META.get("HTTP_CONTENT_ENCODING","identity")!="identity":
                    return JsonResponse({"error":"import_invalid_format"},status=415)
                from .catalog_import_parser import MAX_BYTES
                limit=MAX_BYTES
            if len(raw)>8 or int(raw)>limit:return JsonResponse({"error":"body_too_large"},status=413)
        return self.get_response(request)
