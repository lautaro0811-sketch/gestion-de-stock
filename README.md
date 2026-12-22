# Sistema de Gestión de Stock

Aplicación de gestión de inventario desarrollada a medida para un cliente real, orientada al control y seguimiento de productos, movimientos de mercadería y operaciones comerciales.

El sistema fue desarrollado con **Python** y **Django**, utilizando **SQLite** como base de datos. Se implementó una versión de escritorio para Windows, distribuida mediante un ejecutable, y una versión web alojada en Render para pruebas y demostraciones.

---

## Demo online

🔗 **[Acceder a la aplicación](https://gestion-de-stock-24qv.onrender.com/)**

La versión online reproduce prácticamente todas las funcionalidades de la aplicación entregada al cliente y se utiliza como entorno de demostración y testeo.

### Credenciales de acceso

La aplicación cuenta con un usuario de demostración para que puedas explorar sus funcionalidades.

| Campo | Credencial |
| :--- | :--- |
| **Usuario** | `demo` |
| **Contraseña** | `Demo123.` |

## Capturas de pantalla

### Control de Inventario
![Control de Inventario](docs/images/inventario.png)

### Alta de Producto
![Nuevo Producto](docs/images/nuevo-producto.png)

### Registro de Nueva Venta
![Registrar Nueva Venta](docs/images/nueva-venta.png)

### Historial de Ventas
![Historial de Ventas](docs/images/ventas.png)

### Caja y Flujo de Efectivo
![Caja y Flujo de Efectivo](docs/images/caja.png)

---

## Funcionalidades principales

- **Gestión de productos:** administración de productos, categorías y niveles de stock.
- **Control de inventario:** registro de entradas, salidas y ajustes de mercadería.
- **Trazabilidad:** historial de movimientos con información sobre las variaciones del inventario.
- **Gestión de compras:** administración de proveedores y órdenes de compra.
- **Gestión de ventas:** registro de clientes y operaciones de venta.
- **Control de stock mínimo:** identificación de productos que requieren reposición.
- **Reportes:** generación y exportación de información en distintos formatos.
- **Persistencia de datos:** almacenamiento mediante SQLite.

---

## Tecnologías utilizadas

| Tecnología | Aplicación |
| :--- | :--- |
| **Python** | Lenguaje principal |
| **Django** | Framework backend |
| **SQLite** | Base de datos |
| **HTML, CSS y JavaScript** | Interfaz web |
| **Waitress** | Servidor WSGI local |
| **PyWebView** | Integración de la interfaz web en escritorio |
| **PySide6 / Qt** | Entorno gráfico |
| **PyInstaller** | Empaquetado para Windows |
| **WhiteNoise** | Gestión de archivos estáticos |

---

## Arquitectura y distribución

El proyecto cuenta con dos modalidades de ejecución:

### Aplicación de escritorio

La versión entregada al cliente se distribuye como una aplicación para Windows. Su implementación utiliza:

- **PyInstaller** para generar el ejecutable y sus dependencias.
- **PyWebView** y **PySide6** para mostrar la interfaz dentro de una ventana nativa.
- **Waitress** para ejecutar el servidor Django localmente.
- **SQLite** para almacenar la información.

El servidor se ejecuta exclusivamente en `127.0.0.1`, sin necesidad de exponerlo a Internet. La base de datos se almacena en el directorio local de datos de Windows:

```text
%LOCALAPPDATA%\ControlStock\
```

Esto permite conservar la información del cliente independientemente de las actualizaciones de la aplicación.

### Versión web

Se encuentra alojada en **Render** y permite probar las funcionalidades del sistema sin instalar la aplicación de escritorio.

---

## Distribución para Windows

La aplicación se empaqueta mediante **PyInstaller** en modalidad `onedir`. La distribución incluye:

- `ControlStock.exe`
- Directorio `_internal` con las dependencias y recursos necesarios.

> **Nota:** El ejecutable debe permanecer acompañado por los archivos de distribución (`_internal`) para funcionar correctamente.

---

## Instalación y ejecución (entorno de desarrollo)

1. Clonar el repositorio:
   ```bash
   git clone <url-del-repositorio>
   cd "Sitema Control de Stock"
   ```

2. Crear y activar un entorno virtual:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. Instalar las dependencias y ejecutar las migraciones:
   ```bash
   pip install -r requirements.txt
   cd gestion_stock
   python manage.py migrate
   ```

4. Iniciar el servidor de desarrollo:
   ```bash
   python manage.py runserver
   ```

---

## Contexto del proyecto

Este sistema fue desarrollado para responder a las necesidades operativas de un cliente particular. El trabajo incluyó el desarrollo de la aplicación, la implementación de sus funcionalidades y la preparación de una versión ejecutable para su utilización en un entorno Windows.

La versión web alojada se utiliza como instancia de prueba y demostración.

---

*Proyecto desarrollado con Python y Django.*
