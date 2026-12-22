import threading

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse

from inventario.management.commands.ensure_demo_user import sync_demo_user


class WebProductionLoginRequiredMiddleware:
    """Exige autenticación en todas las rutas cuando IS_WEB_PRODUCTION es True."""

    _demo_user_synced = False
    _sync_lock = threading.Lock()

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, "IS_WEB_PRODUCTION", False):
            return self.get_response(request)

        if not WebProductionLoginRequiredMiddleware._demo_user_synced:
            with WebProductionLoginRequiredMiddleware._sync_lock:
                if not WebProductionLoginRequiredMiddleware._demo_user_synced:
                    if sync_demo_user():
                        WebProductionLoginRequiredMiddleware._demo_user_synced = True

        if request.user.is_authenticated:
            return self.get_response(request)

        path = request.path_info
        login_url = getattr(settings, "LOGIN_URL", "/login/")
        raw_static_url = getattr(settings, "STATIC_URL", "/static/")
        static_prefix = "/" + raw_static_url.lstrip("/")

        exempt_exact = {login_url, "/logout/"}
        exempt_prefixes = ("/admin/", static_prefix)

        if path in exempt_exact or any(path.startswith(prefix) for prefix in exempt_prefixes):
            return self.get_response(request)

        is_ajax = (
            request.headers.get("x-requested-with") == "XMLHttpRequest"
            or "application/json" in request.headers.get("accept", "")
        )
        if is_ajax:
            return JsonResponse({"error": "Autenticación requerida."}, status=401)

        return redirect_to_login(request.get_full_path(), login_url=login_url)
