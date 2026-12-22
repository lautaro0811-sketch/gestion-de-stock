import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase, override_settings

from core.middleware import WebProductionLoginRequiredMiddleware
from inventario.management.commands.ensure_demo_user import sync_demo_user


class WebProductionAuthTests(TestCase):
    """Pruebas de autenticación exclusiva para producción web (IS_WEB_PRODUCTION=True)."""

    ALL_GET_ROUTES = [
        "/",
        "/productos/nuevo/",
        "/productos/1/editar/",
        "/categorias/",
        "/clientes/",
        "/clientes/1/editar/",
        "/proveedores/",
        "/proveedores/1/editar/",
        "/pedidos/",
        "/pedidos/nuevo/",
        "/pedidos/1/",
        "/pedidos/1/pdf/",
        "/ordenes-compra/",
        "/ordenes-compra/nueva/",
        "/ordenes-compra/1/",
        "/ordenes-compra/1/pdf/",
        "/movimientos/",
        "/movimientos/nuevo/",
        "/backup/",
        "/exportar/",
        "/caja/",
        "/caja/egreso/",
    ]

    ALL_POST_ROUTES = [
        "/productos/nuevo/",
        "/productos/crear-ajax/",
        "/productos/1/editar/",
        "/productos/1/desactivar/",
        "/categorias/",
        "/clientes/",
        "/clientes/1/editar/",
        "/clientes/1/desactivar/",
        "/proveedores/",
        "/proveedores/1/editar/",
        "/proveedores/1/desactivar/",
        "/pedidos/nuevo/",
        "/pedidos/1/cancelar/",
        "/ordenes-compra/nueva/",
        "/ordenes-compra/1/recibir/",
        "/ordenes-compra/1/cancelar/",
        "/movimientos/nuevo/",
        "/caja/egreso/",
    ]

    def setUp(self):
        WebProductionLoginRequiredMiddleware._demo_user_synced = False
        User = get_user_model()
        self.demo_user = User.objects.create_user(
            username="demo_recruiter",
            password="DemoPassword123!",
            is_staff=False,
            is_superuser=False,
        )

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_anonymous_get_all_routes_redirect_to_login(self):
        for route in self.ALL_GET_ROUTES:
            with self.subTest(route=route):
                response = self.client.get(route, secure=True)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith("/login/?next="))

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_anonymous_post_all_routes_redirect_to_login(self):
        for route in self.ALL_POST_ROUTES:
            with self.subTest(route=route):
                response = self.client.post(route, data={}, secure=True)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith("/login/?next="))

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_anonymous_ajax_returns_401_json(self):
        response = self.client.post(
            "/productos/crear-ajax/",
            data={},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            secure=True,
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "Autenticación requerida.")

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_login_page_accessible_and_invalid_credentials_rejected(self):
        response = self.client.get("/login/", secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Control de Stock")

        bad_login = self.client.post(
            "/login/",
            {"username": "demo_recruiter", "password": "wrong"},
            secure=True,
        )
        self.assertEqual(bad_login.status_code, 200)
        self.assertContains(bad_login, "Usuario o contraseña incorrectos.")

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_authenticated_user_can_navigate_and_logout_invalidates_session(self):
        login_resp = self.client.post(
            "/login/",
            {"username": "demo_recruiter", "password": "DemoPassword123!"},
            secure=True,
        )
        self.assertEqual(login_resp.status_code, 302)
        self.assertEqual(login_resp["Location"], "/")

        home_resp = self.client.get("/", secure=True)
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, "Cerrar sesión")

        export_resp = self.client.get("/exportar/", secure=True)
        self.assertEqual(export_resp.status_code, 200)

        logout_resp = self.client.post("/logout/", secure=True)
        self.assertEqual(logout_resp.status_code, 302)
        self.assertEqual(logout_resp["Location"], "/login/")

        after_logout = self.client.get("/", secure=True)
        self.assertEqual(after_logout.status_code, 302)
        self.assertTrue(after_logout["Location"].startswith("/login/"))

    @override_settings(IS_WEB_PRODUCTION=False, IS_DESKTOP=True)
    def test_desktop_environment_does_not_require_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Cerrar sesión")

    @override_settings(IS_WEB_PRODUCTION=False, DEBUG=True)
    def test_debug_environment_does_not_require_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)

    def test_ensure_demo_user_command_creates_standard_user_idempotently(self):
        User = get_user_model()
        with patch.dict(
            os.environ,
            {"DEMO_USERNAME": "portfolio_demo", "DEMO_PASSWORD": "SecretDemo99!"},
        ):
            call_command("ensure_demo_user")
            user = User.objects.get(username="portfolio_demo")
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)
            self.assertTrue(user.is_active)
            self.assertTrue(user.check_password("SecretDemo99!"))

            # Idempotencia y actualización de contraseña
            with patch.dict(
                os.environ,
                {"DEMO_USERNAME": "portfolio_demo", "DEMO_PASSWORD": "NewSecretDemo99!"},
            ):
                call_command("ensure_demo_user")
                user.refresh_from_db()
                self.assertTrue(user.check_password("NewSecretDemo99!"))

    def test_sync_demo_user_handles_integrity_error_from_concurrent_process(self):
        User = get_user_model()
        existing = User.objects.create_user(
            username="race_demo",
            password="OldPassword123!",
            is_staff=True,
            is_superuser=True,
        )
        with patch.dict(
            os.environ,
            {"DEMO_USERNAME": "race_demo", "DEMO_PASSWORD": "NewPassword123!"},
        ), patch.object(User.objects, "get_or_create", side_effect=IntegrityError("UNIQUE constraint")):
            result = sync_demo_user()

        self.assertTrue(result)
        existing.refresh_from_db()
        self.assertFalse(existing.is_staff)
        self.assertFalse(existing.is_superuser)
        self.assertTrue(existing.check_password("NewPassword123!"))

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_sync_demo_user_concurrent_threads(self):
        with patch("core.middleware.sync_demo_user", return_value=True) as mocked_sync:
            with ThreadPoolExecutor(max_workers=4) as executor:
                responses = list(
                    executor.map(lambda _: self.client.get("/", secure=True), range(4))
                )

        self.assertEqual(mocked_sync.call_count, 1)
        for response in responses:
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response["Location"].startswith("/login/?next="))

    @override_settings(IS_WEB_PRODUCTION=True)
    def test_missing_demo_env_vars_logs_warning_once_and_keeps_routes_protected(self):
        with patch.dict(os.environ, {"DEMO_USERNAME": "", "DEMO_PASSWORD": ""}):
            with self.assertLogs(
                "inventario.management.commands.ensure_demo_user", level="WARNING"
            ) as cm:
                r1 = self.client.get("/", secure=True)
                r2 = self.client.get("/pedidos/", secure=True)

        self.assertEqual(len(cm.output), 1)
        self.assertIn("DEMO_USERNAME", cm.output[0])
        self.assertEqual(r1.status_code, 302)
        self.assertTrue(r1["Location"].startswith("/login/?next="))
        self.assertEqual(r2.status_code, 302)
        self.assertTrue(r2["Location"].startswith("/login/?next="))

    @override_settings(IS_WEB_PRODUCTION=True, STATIC_URL="static/")
    def test_static_url_normalized_in_middleware_exempt_prefixes(self):
        response = self.client.get("/static/css/style.css", secure=True)
        self.assertNotEqual(response.status_code, 302)
