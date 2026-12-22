import logging
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import IntegrityError, OperationalError, ProgrammingError

logger = logging.getLogger(__name__)


def sync_demo_user() -> bool:
    """Crea o actualiza el usuario demo estándar desde variables de entorno.

    Retorna True si la verificación/sincronización se completó (o si faltan variables
    y no debe reintentarse en cada request), y False si la DB aún no está migrada.
    """
    username = os.environ.get("DEMO_USERNAME", "").strip()
    password = os.environ.get("DEMO_PASSWORD", "").strip()
    if not username or not password:
        logger.warning(
            "No se pudo inicializar el usuario demo: faltan DEMO_USERNAME o DEMO_PASSWORD."
        )
        return True

    User = get_user_model()
    try:
        try:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "is_staff": False,
                    "is_superuser": False,
                    "is_active": True,
                },
            )
        except IntegrityError:
            # Otro proceso/hilo creó el usuario simultáneamente; reintentar lectura.
            user = User.objects.get(username=username)
            created = False

        changed = created
        if user.is_staff or user.is_superuser or not user.is_active:
            user.is_staff = False
            user.is_superuser = False
            user.is_active = True
            changed = True
        if not user.check_password(password):
            user.set_password(password)
            changed = True
        if changed:
            user.save()
        return True
    except (OperationalError, ProgrammingError):
        return False


class Command(BaseCommand):
    help = "Crea o actualiza el usuario demo a partir de DEMO_USERNAME y DEMO_PASSWORD."

    def handle(self, *args, **options):
        username = os.environ.get("DEMO_USERNAME", "").strip()
        password = os.environ.get("DEMO_PASSWORD", "").strip()
        if not username or not password:
            sync_demo_user()
            self.stdout.write("DEMO_USERNAME/DEMO_PASSWORD no configurados; omitido.")
            return

        if sync_demo_user():
            self.stdout.write(self.style.SUCCESS("Usuario demo sincronizado correctamente."))
        else:
            self.stdout.write("Base de datos no migrada; omitido.")
