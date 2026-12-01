import os
import sys
import shutil
import socket
import threading
import time
import traceback
os.environ["QT_API"] = "pyside6"
os.environ["WEBVIEW_BACKEND"] = "edge"
import webview
from waitress import serve

# 1. Configurar directorios para ejecución empaquetada (PyInstaller) y normal
if getattr(sys, "frozen", False):
    EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    BASE_DIR = getattr(sys, "_MEIPASS", EXE_DIR)
else:
    EXE_DIR = os.path.dirname(os.path.abspath(__file__))
    BASE_DIR = EXE_DIR

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# 2. Redirigir stdout y stderr a un log dentro de AppData (oculto)
appdata_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ControlStock")
os.makedirs(appdata_dir, exist_ok=True)
log_dir = os.path.join(appdata_dir, "log")
os.makedirs(log_dir, exist_ok=True)
log_file_path = os.path.join(log_dir, "controlstock_debug.log")
try:
    log_file = open(log_file_path, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file
    if sys.stderr is None:
        sys.stderr = log_file
except Exception:
    pass

# 3. Migrar base de datos a AppData para persistencia entre actualizaciones
if getattr(sys, "frozen", False):
    db_appdata = os.path.join(appdata_dir, "db.sqlite3")
    if not os.path.exists(db_appdata):
        db_legacy_paths = (
            os.path.join(BASE_DIR, "db.sqlite3"),
            os.path.join(EXE_DIR, "db.sqlite3"),
        )
        for db_local in db_legacy_paths:
            if os.path.isfile(db_local):
                try:
                    shutil.copy2(db_local, db_appdata)
                except OSError as exc:
                    with open(log_file_path, "a", encoding="utf-8") as f:
                        f.write(f"[ERROR DB]: No se pudo migrar la base a AppData: {exc}\n")
                    raise RuntimeError("No se pudo migrar la base de datos a AppData") from exc
                break
    os.environ["CONTROLSTOCK_DB_PATH"] = db_appdata

# 4. Configurar entorno Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
import django
django.setup()

from django.core.management import call_command
from django.core.wsgi import get_wsgi_application


def obtener_puerto_libre(puerto_inicial=8000):
    """Busca un puerto libre a partir del puerto inicial para evitar colisiones."""
    for puerto in range(puerto_inicial, puerto_inicial + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", puerto))
                return puerto
            except OSError:
                continue
    return puerto_inicial


def iniciar_servidor(puerto):
    """Arranca Waitress con captura de excepciones para diagnóstico seguro."""
    try:
        app = get_wsgi_application()
        def wsgi_logged_app(environ, start_response):
            try:
                return app(environ, start_response)
            except Exception as exc:
                with open(log_file_path, "a", encoding="utf-8") as f:
                    f.write(f"\n[ERROR WSGI]: {exc}\n")
                    traceback.print_exc(file=f)
                raise
        serve(wsgi_logged_app, host="127.0.0.1", port=puerto, threads=6)
    except Exception as exc:
        with open(log_file_path, "a", encoding="utf-8") as f:
            f.write(f"\n[ERROR WAITRESS]: {exc}\n")
            traceback.print_exc(file=f)


def configurar_descargas_qt():
    from webview.platforms import qt

    def guardar_descarga(self, download):
        nombre = download.downloadFileName()
        if not nombre:
            nombre = qt.QtCore.QFileInfo(download.url().path()).fileName()
        extension = qt.QtCore.QFileInfo(nombre).suffix()
        filtro = f"*.{extension}" if extension else ""
        ruta, _ = qt.QFileDialog.getSaveFileName(
            self, self.localization["global.saveFile"], nombre, filtro
        )
        if ruta:
            download.setDownloadDirectory(os.path.dirname(ruta))
            download.setDownloadFileName(os.path.basename(ruta))
            download.accept()

    qt.BrowserView.on_download_requested = guardar_descarga


def main():
    # 5. Aplicar migraciones (creará DB en AppData si corresponde)
    try:
        call_command("migrate", interactive=False)
    except Exception as err:
        with open(log_file_path, "a", encoding="utf-8") as f:
            f.write(f"[Aviso] No se pudieron verificar migraciones: {err}\n")

    # 6. Obtener puerto y arrancar servidor en segundo plano
    puerto = obtener_puerto_libre(8000)
    hilo = threading.Thread(target=iniciar_servidor, args=(puerto,), daemon=True)
    hilo.start()
    time.sleep(1.0)  # breve pausa para asegurar socket activo
    # 7. Lanzar la ventana nativa de PyWebView
    url = f"http://127.0.0.1:{puerto}/"
    webview.create_window(
        title="BriBur - Sistema de Control de Stock",
        url=url,
        width=1280,
        height=800,
        min_size=(960, 640),
        confirm_close=False,
    )
    webview.settings["ALLOW_DOWNLOADS"] = True
    configurar_descargas_qt()
    webview.start(gui='qt')

if __name__ == "__main__":
    main()
