import csv
import sqlite3
from datetime import datetime
from io import BytesIO

from django.conf import settings
from django.contrib import messages
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import F, Q, Count, Min, Sum
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from xhtml2pdf import pisa

from .forms import (
    CategoriaForm,
    ClienteForm,
    EgresoCajaForm,
    ItemPedidoFormSet,
    MovimientoUnificadoForm,
    OrdenCompraForm,
    OrdenCompraItemFormSet,
    PedidoForm,
    ProductoCrearForm,
    ProductoEditarForm,
    ProductoForm,
    ProveedorForm,
)
from .models import (
    Categoria,
    Cliente,
    Movimiento,
    MovimientoCaja,
    OrdenCompra,
    Pedido,
    PedidoItem,
    Producto,
    Proveedor,
)

from .services import (
    cancelar_pedido,
    cancelar_orden_compra,
    crear_orden_compra,
    crear_pedido,
    registrar_ajuste,
    registrar_egreso_caja,
    registrar_entrada,
    registrar_salida,
    recibir_mercaderia,
)


# --- PRODUCTOS ---
def producto_list(request):
    return render(
        request,
        "inventario/producto_list.html",
        _producto_list_context(request),
    )


def _producto_list_context(request, producto_form=None, categoria_form=None):
    query = request.GET.get("q", "").strip()
    categoria_id = request.GET.get("categoria", "").strip()
    solo_stock_bajo = request.GET.get("stock_bajo") == "1"

    # Ordering parameters
    orden = request.GET.get("orden")
    dir_param = request.GET.get("dir", "asc")
    whitelist = {
        "nombre": "nombre",
        "categoria": "categoria__nombre",
        "stock_actual": "stock_actual",
        "stock_minimo": "stock_minimo",
    }
    if orden in whitelist:
        order_field = whitelist[orden]
        if dir_param == "desc":
            order_field = f"-{order_field}"
        productos = Producto.objects.filter(activo=True).select_related("categoria").order_by(order_field)
    else:
        productos = Producto.objects.filter(activo=True).select_related("categoria")

    if query:
        productos = productos.filter(
            Q(nombre__icontains=query) | Q(descripcion__icontains=query)
        )
    if categoria_id:
        productos = productos.filter(categoria_id=categoria_id)
    if solo_stock_bajo:
        productos = productos.filter(stock_actual__lte=F("stock_minimo"))

    categorias = Categoria.objects.all()
    paginator = Paginator(productos, 15)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return {
        "productos": page_obj,
        "page_obj": page_obj,
        "categorias": categorias,
        "query": query,
        "categoria_seleccionada": categoria_id,
        "solo_stock_bajo": solo_stock_bajo,
        "orden": orden,
        "dir": dir_param,
        "producto_form": producto_form if producto_form is not None else ProductoForm(),
        "categoria_form": categoria_form if categoria_form is not None else CategoriaForm(),
    }



@transaction.atomic
def producto_crear(request):
    if request.method == "POST":
        form = ProductoCrearForm(request.POST)
        if form.is_valid():
            producto = form.save(commit=False)
            producto.stock_actual = 0  # Garantizamos que nazca en 0
            producto.save()

            stock_inicial = form.cleaned_data.get("stock_inicial") or 0
            if stock_inicial > 0:
                usuario = request.user if request.user.is_authenticated else None
                registrar_entrada(
                    producto_id=producto.id,
                    cantidad=stock_inicial,
                    observacion="Stock inicial de apertura de producto",
                    usuario=usuario,
                )

            messages.success(request, f"Producto '{producto.nombre}' creado exitosamente.")
            return redirect("producto_list")
    else:
        form = ProductoCrearForm()

    if request.method == "POST":
        return render(
            request,
            "inventario/producto_list.html",
            _producto_list_context(request, producto_form=form),
        )

    return render(
        request,
        "inventario/producto_form.html",
        {"form": form, "titulo": "Nuevo Producto"},
    )


@require_POST
@transaction.atomic
def producto_crear_ajax(request):
    form = ProductoForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {"success": False, "errors": form.errors.get_json_data()},
            status=400,
        )

    producto = form.save(commit=False)
    producto.stock_actual = 0
    producto.save()

    stock_inicial = form.cleaned_data.get("stock_inicial") or 0
    if stock_inicial > 0:
        usuario = request.user if request.user.is_authenticated else None
        registrar_entrada(
            producto_id=producto.id,
            cantidad=stock_inicial,
            observacion="Stock inicial de apertura de producto",
            usuario=usuario,
        )

    return JsonResponse(
        {"success": True, "id": producto.id, "nombre": producto.nombre}
    )


def producto_editar(request, pk):
    producto = get_object_or_404(Producto, pk=pk, activo=True)
    if request.method == "POST":
        form = ProductoEditarForm(request.POST, instance=producto)
        if form.is_valid():
            form.save()
            messages.success(request, f"Producto '{producto.nombre}' actualizado.")
            return redirect("producto_list")
    else:
        form = ProductoEditarForm(instance=producto)

    return render(
        request,
        "inventario/producto_form.html",
        {"form": form, "titulo": "Editar Producto", "producto": producto},
    )


def producto_desactivar(request, pk):
    producto = get_object_or_404(Producto, pk=pk, activo=True)
    if request.method == "POST":
        producto.activo = False
        producto.save(update_fields=["activo", "fecha_actualizacion"])
        messages.success(request, f"Producto '{producto.nombre}' dado de baja correctamente.")
        return redirect("producto_list")

    return render(request, "inventario/producto_confirm_delete.html", {"producto": producto})


# --- CATEGORÍAS ---
def categoria_list_crear(request):
    if request.method == "POST":
        form = CategoriaForm(request.POST)
        if form.is_valid():
            categoria = form.save()
            messages.success(request, f"Categoría '{categoria.nombre}' creada.")
            if request.POST.get("next") == reverse("producto_list"):
                return redirect("producto_list")
            return redirect("categoria_list")
    else:
        form = CategoriaForm()

    # Annotate each category with count of active products
    if request.POST.get("next") == reverse("producto_list"):
        return render(
            request,
            "inventario/producto_list.html",
            _producto_list_context(request, categoria_form=form),
        )

    categorias = Categoria.objects.annotate(
        productos_activos=Count('productos', filter=Q(productos__activo=True))
    )
    return render(
        request,
        "inventario/categoria_list.html",
        {"categorias": categorias, "form": form},
    )


# --- CLIENTES ---
def cliente_list_crear(request):
    if request.method == "POST":
        form = ClienteForm(request.POST)
        if form.is_valid():
            cliente = form.save()
            messages.success(request, f"Cliente '{cliente.nombre}' registrado con éxito.")
            return redirect("cliente_list")
    else:
        form = ClienteForm()

    clientes = Cliente.objects.filter(activo=True)
    query = request.GET.get("q", "").strip()
    if query:
        filtro = Q(nombre__icontains=query) | Q(numero_documento__icontains=query)
        query_digits = "".join(c for c in query if c.isdigit())
        if query_digits:
            filtro |= Q(numero_documento__icontains=query_digits)
            if query.isdigit():
                filtro |= Q(id=int(query))
        clientes = clientes.filter(filtro)

    paginator = Paginator(clientes, 15)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "inventario/cliente_list.html",
        {
            "clientes": page_obj,
            "page_obj": page_obj,
            "form": form,
            "query": query,
        },
    )


def cliente_editar(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk, activo=True)
    if request.method == "POST":
        form = ClienteForm(request.POST, instance=cliente)
        if form.is_valid():
            cliente = form.save()
            messages.success(request, f"Cliente '{cliente.nombre}' actualizado con éxito.")
            return redirect("cliente_list")
    else:
        form = ClienteForm(instance=cliente)

    return render(
        request,
        "inventario/cliente_form.html",
        {"form": form, "cliente": cliente, "titulo": "Editar Cliente"},
    )


def cliente_desactivar(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk, activo=True)
    if request.method == "POST":
        cliente.activo = False
        cliente.save(update_fields=["activo"])
        messages.success(request, f"Cliente '{cliente.nombre}' dado de baja correctamente.")
        return redirect("cliente_list")

    return render(request, "inventario/cliente_confirm_delete.html", {"cliente": cliente})


def proveedor_list_crear(request):
    if request.method == "POST":
        form = ProveedorForm(request.POST)
        if form.is_valid():
            proveedor = form.save()
            messages.success(request, f"Proveedor '{proveedor.nombre}' registrado con éxito.")
            return redirect("proveedor_list")
    else:
        form = ProveedorForm()

    proveedores = Proveedor.objects.filter(activo=True)
    query = request.GET.get("q", "").strip()
    if query:
        filtro = Q(nombre__icontains=query) | Q(numero_documento__icontains=query)
        query_digits = "".join(c for c in query if c.isdigit())
        if query_digits:
            filtro |= Q(numero_documento__icontains=query_digits)
            if query.isdigit():
                filtro |= Q(id=int(query))
        proveedores = proveedores.filter(filtro)

    paginator = Paginator(proveedores, 15)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "inventario/proveedor_list.html",
        {
            "proveedores": page_obj,
            "page_obj": page_obj,
            "form": form,
            "query": query,
        },
    )


def proveedor_editar(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk, activo=True)
    if request.method == "POST":
        form = ProveedorForm(request.POST, instance=proveedor)
        if form.is_valid():
            proveedor = form.save()
            messages.success(request, f"Proveedor '{proveedor.nombre}' actualizado con éxito.")
            return redirect("proveedor_list")
    else:
        form = ProveedorForm(instance=proveedor)

    return render(
        request,
        "inventario/proveedor_form.html",
        {"form": form, "proveedor": proveedor, "titulo": "Editar Proveedor"},
    )


def proveedor_desactivar(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk, activo=True)
    if request.method == "POST":
        proveedor.activo = False
        proveedor.save(update_fields=["activo"])
        messages.success(request, f"Proveedor '{proveedor.nombre}' dado de baja correctamente.")
        return redirect("proveedor_list")

    return render(request, "inventario/proveedor_confirm_delete.html", {"proveedor": proveedor})



# --- MOVIMIENTOS ---
@transaction.atomic
def movimiento_crear(request):
    """Registra ajustes manuales de inventario con auditoría."""
    producto_id_param = request.GET.get("producto")

    if request.method == "POST":
        form = MovimientoUnificadoForm(request.POST)
        if form.is_valid():
            producto = form.cleaned_data["producto"]
            fecha_date = form.cleaned_data["fecha"]
            tipo = form.cleaned_data["tipo"]
            cantidad = form.cleaned_data["cantidad"]
            observacion = form.cleaned_data["observacion"]

            hora_actual = timezone.localtime().time()
            fecha_completa = timezone.make_aware(
                datetime.combine(fecha_date, hora_actual)
            )
            usuario = request.user if request.user.is_authenticated else None

            try:
                if tipo == MovimientoUnificadoForm.TIPO_CONTEO_FISICO:
                    registrar_ajuste(
                        producto.id,
                        cantidad,
                        observacion,
                        fecha=fecha_completa,
                        usuario=usuario,
                    )
                    messages.success(
                        request,
                        f"Stock de '{producto.nombre}' ajustado al conteo de {cantidad} u.",
                    )
                elif tipo == MovimientoUnificadoForm.TIPO_ROTURA_MERMA:
                    registrar_salida(
                        producto.id,
                        cantidad,
                        f"{MovimientoUnificadoForm.PREFIJO_ROTURA_MERMA}{observacion}",
                        fecha=fecha_completa,
                        usuario=usuario,
                    )
                    messages.success(
                        request,
                        f"Baja por rotura o merma registrada: -{cantidad} u. de '{producto.nombre}'.",
                    )
                elif tipo == MovimientoUnificadoForm.TIPO_INGRESO_EXTRAORDINARIO:
                    registrar_entrada(
                        producto.id,
                        cantidad,
                        observacion,
                        fecha=fecha_completa,
                        usuario=usuario,
                    )
                    messages.success(
                        request,
                        f"Ingreso extraordinario registrado: +{cantidad} u. de '{producto.nombre}'.",
                    )

                return redirect("movimiento_historial")

            except ValidationError as e:
                err_msg = e.message if hasattr(e, "message") else ", ".join(e.messages)
                messages.error(request, err_msg)
                form.add_error(None, err_msg)
    else:
        initial_data = {}
        # Safely convert the product ID to an integer
        if producto_id_param:
            try:
                producto_id = int(producto_id_param)
                initial_data["producto"] = producto_id
            except ValueError:
                # Invalid ID; ignore and let form validation handle it
                pass
        # Preserve movement type if provided via query string
        tipo_param = request.GET.get("tipo")
        if tipo_param:
            initial_data["tipo"] = tipo_param
        form = MovimientoUnificadoForm(initial=initial_data)

    productos_stock = dict(
        Producto.objects.filter(activo=True).values_list("id", "stock_actual")
    )
    return render(
        request,
        "inventario/movimiento_form.html",
        {"form": form, "productos_stock": productos_stock},
    )


def movimiento_historial(request):
    tipo_filtro = request.GET.get("tipo", "").strip()
    producto_filtro = request.GET.get("producto", "").strip()

    movimientos = Movimiento.objects.select_related(
        "producto__categoria",
        "created_by",
        "pedido",
        "orden_compra",
    ).all()

    if tipo_filtro:
        movimientos = movimientos.filter(tipo=tipo_filtro)
    if producto_filtro:
        movimientos = movimientos.filter(producto_id=producto_filtro)

    productos = Producto.objects.all().order_by("nombre")

    # Paginación (20 movimientos por página)
    paginator = Paginator(movimientos, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "inventario/movimiento_historial.html",
        {
            "movimientos": page_obj,
            "page_obj": page_obj,
            "productos": productos,
            "tipos": Movimiento.TipoMovimiento.choices,
            "tipo_seleccionado": tipo_filtro,
            "producto_seleccionado": producto_filtro,
        },
    )

# --- PEDIDOS DE VENTA ---
def pedido_list(request):
    pedidos = Pedido.objects.select_related("cliente").prefetch_related("items__producto").all()
    query = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()

    if query:
        pedidos = pedidos.filter(
            Q(numero_operacion__icontains=query)
            | Q(cliente__nombre__icontains=query)
            | Q(cliente__numero_documento__icontains=query)
        )
    if estado:
        pedidos = pedidos.filter(estado=estado)

    paginator = Paginator(pedidos, 15)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "inventario/pedido_list.html",
        {
            "pedidos": page_obj,
            "page_obj": page_obj,
            "query": query,
            "estado_seleccionado": estado,
            "estados": Pedido.EstadoPedido.choices,
        },
    )


@transaction.atomic
def pedido_crear(request):
    if request.method == "POST":
        form = PedidoForm(request.POST)
        formset = ItemPedidoFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            cliente = form.cleaned_data["cliente"]
            nombre_comprador = form.cleaned_data["nombre_comprador"]
            fecha_date = form.cleaned_data["fecha"]
            observacion = form.cleaned_data.get("observacion", "")

            hora_actual = timezone.localtime().time()
            fecha_completa = timezone.make_aware(
                datetime.combine(fecha_date, hora_actual)
            )
            usuario = request.user if request.user.is_authenticated else None

            # Extraer ítems válidos
            items_data = []
            for item_form in formset:
                if item_form.cleaned_data and not item_form.cleaned_data.get("DELETE", False):
                    producto = item_form.cleaned_data.get("producto")
                    cantidad = item_form.cleaned_data.get("cantidad")
                    if producto and cantidad and cantidad > 0:
                        items_data.append({
                            "producto_id": producto.id,
                            "cantidad": cantidad,
                            "precio_unitario": producto.precio_unitario,
                        })

            if not items_data:
                messages.error(request, "Debe agregar al menos un producto al pedido.")
            else:
                try:
                    pedido = crear_pedido(
                        cliente_id=cliente.id if cliente else None,
                        items_data=items_data,
                        usuario=usuario,
                        fecha=fecha_completa,
                        observacion=observacion,
                        nombre_comprador=nombre_comprador,
                    )
                    messages.success(
                        request,
                        f"Pedido #{pedido.numero_operacion} registrado exitosamente para '{pedido.cliente_nombre}'."
                    )
                    return redirect("pedido_detalle", pk=pedido.pk)
                except ValidationError as e:
                    err_msg = e.message if hasattr(e, "message") else ", ".join(e.messages)
                    messages.error(request, err_msg)
                    form.add_error(None, err_msg)
    else:
        form = PedidoForm()
        producto_id = request.GET.get("producto")
        producto_inicial = None
        if producto_id:
            try:
                producto_inicial = Producto.objects.get(pk=producto_id, activo=True)
            except (Producto.DoesNotExist, ValueError):
                messages.warning(
                    request,
                    "El producto indicado no está disponible; podés seleccionarlo manualmente.",
                )
        formset_initial = [{"producto": producto_inicial}] if producto_inicial else None
        formset = ItemPedidoFormSet(initial=formset_initial)

    productos = list(Producto.objects.filter(activo=True).order_by("nombre"))
    productos_json = [
        {"id": p.id, "nombre": p.nombre, "precio": float(p.precio_unitario), "stock": p.stock_actual}
        for p in productos
    ]

    return render(
        request,
        "inventario/pedido_form.html",
        {
            "form": form,
            "formset": formset,
            "productos": productos,
            "productos_json": productos_json,
        },
    )


def pedido_detalle(request, pk):
    pedido = get_object_or_404(
        Pedido.objects.select_related("cliente").prefetch_related(
            "items__producto", "movimientos__producto", "movimientos__created_by"
        ),
        pk=pk,
    )
    return render(
        request,
        "inventario/pedido_detalle.html",
        {"pedido": pedido},
    )


def _pdf_static_link_callback(uri, rel):
    static_prefix = settings.STATIC_URL.strip("/")
    resource_path = uri.lstrip("/")
    if resource_path.startswith(f"{static_prefix}/"):
        resource_path = resource_path[len(static_prefix) + 1:]
        return finders.find(resource_path) or uri
    return uri


def pedido_pdf_view(request, pk):
    pedido = get_object_or_404(
        Pedido.objects.prefetch_related("items__producto"),
        pk=pk,
    )
    html = render_to_string("inventario/pdf/remito_v2.html", {"pedido": pedido})
    pdf_buffer = BytesIO()
    result = pisa.CreatePDF(
        html,
        dest=pdf_buffer,
        encoding="UTF-8",
        link_callback=_pdf_static_link_callback,
    )
    if result.err:
        return HttpResponse("No se pudo generar el remito.", status=500)

    response = HttpResponse(pdf_buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="Remito_{pedido.numero_operacion}.pdf"'
    )
    return response


def orden_compra_pdf_view(request, pk):
    orden = get_object_or_404(
        OrdenCompra.objects.select_related("proveedor").prefetch_related(
            "items__producto"
        ),
        pk=pk,
    )
    html = render_to_string("inventario/pdf/orden_compra.html", {"orden": orden})
    pdf_buffer = BytesIO()
    result = pisa.CreatePDF(
        html,
        dest=pdf_buffer,
        encoding="UTF-8",
        link_callback=_pdf_static_link_callback,
    )
    if result.err:
        return HttpResponse("No se pudo generar la orden de compra.", status=500)

    response = HttpResponse(pdf_buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="{orden.numero_operacion}.pdf"'
    )
    return response


def descargar_backup(request):
    if connection.vendor != "sqlite":
        return HttpResponse("La descarga de backup solo está disponible para SQLite.", status=501)

    backup_connection = sqlite3.connect(":memory:")
    try:
        connection.ensure_connection()
        connection.connection.backup(backup_connection)
        backup_file = BytesIO(backup_connection.serialize())
    except sqlite3.Error:
        return HttpResponse("No se pudo generar la copia de seguridad.", status=500)
    finally:
        backup_connection.close()

    filename = f"backup_{timezone.localtime():%Y%m%d_%H%M%S}.sqlite3"
    return FileResponse(
        backup_file,
        as_attachment=True,
        filename=filename,
        content_type="application/vnd.sqlite3",
    )


def pedido_cancelar(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk)
    if request.method == "POST":
        motivo = request.POST.get("motivo", "").strip()
        usuario = request.user if request.user.is_authenticated else None
        try:
            cancelar_pedido(pedido_id=pedido.id, usuario=usuario, motivo=motivo)
            messages.success(
                request,
                f"Pedido #{pedido.numero_operacion} cancelado correctamente. El stock ha sido restituido."
            )
            return redirect("pedido_detalle", pk=pedido.pk)
        except ValidationError as e:
            err_msg = e.message if hasattr(e, "message") else ", ".join(e.messages)
            messages.error(request, err_msg)
            return redirect("pedido_detalle", pk=pedido.pk)

    return render(
        request,
        "inventario/pedido_confirm_cancel.html",
        {"pedido": pedido},
    )


def orden_compra_list(request):
    ordenes = OrdenCompra.objects.select_related("proveedor").prefetch_related(
        "items__producto"
    )
    query = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()

    if query:
        ordenes = ordenes.filter(
            Q(numero_operacion__icontains=query) | Q(proveedor__nombre__icontains=query)
        )
    if estado:
        ordenes = ordenes.filter(estado=estado)

    paginator = Paginator(ordenes, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "inventario/orden_compra_list.html",
        {
            "ordenes": page_obj,
            "page_obj": page_obj,
            "query": query,
            "estado_seleccionado": estado,
            "estados": OrdenCompra.EstadoOrdenCompra.choices,
        },
    )


@transaction.atomic
def orden_compra_crear(request):
    if request.method == "POST":
        form = OrdenCompraForm(request.POST)
        formset = OrdenCompraItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            proveedor = form.cleaned_data["proveedor"]
            fecha_orden = timezone.make_aware(
                datetime.combine(form.cleaned_data["fecha"], timezone.localtime().time())
            )
            items_data = []
            for item_form in formset:
                if item_form.cleaned_data and not item_form.cleaned_data.get("DELETE", False):
                    producto = item_form.cleaned_data.get("producto")
                    cantidad = item_form.cleaned_data.get("cantidad")
                    precio = item_form.cleaned_data.get("precio_unitario_compra")
                    if producto and cantidad and precio is not None:
                        items_data.append(
                            {
                                "producto_id": producto.id,
                                "cantidad": cantidad,
                                "precio_unitario_compra": precio,
                            }
                        )

            if not items_data:
                messages.error(request, "Debe agregar al menos un producto a la orden de compra.")
            else:
                try:
                    orden = crear_orden_compra(
                        proveedor_id=proveedor.id,
                        items_data=items_data,
                        observacion=form.cleaned_data.get("observacion", ""),
                        fecha=fecha_orden,
                    )
                    messages.success(
                        request,
                        f"Orden de compra #{orden.numero_operacion} creada para '{proveedor.nombre}'.",
                    )
                    return redirect("orden_compra_detalle", pk=orden.pk)
                except ValidationError as error:
                    err_msg = error.message if hasattr(error, "message") else ", ".join(error.messages)
                    messages.error(request, err_msg)
                    form.add_error(None, err_msg)
    else:
        form = OrdenCompraForm()
        formset = OrdenCompraItemFormSet()

    return render(
        request,
        "inventario/orden_compra_form.html",
        {
            "form": form,
            "formset": formset,
            "producto_form": ProductoForm(),
        },
    )


def orden_compra_detalle(request, pk):
    orden = get_object_or_404(
        OrdenCompra.objects.select_related("proveedor").prefetch_related(
            "items__producto", "movimientos__producto"
        ),
        pk=pk,
    )
    return render(request, "inventario/orden_compra_detalle.html", {"orden": orden})


@require_POST
def orden_compra_recibir(request, pk):
    get_object_or_404(OrdenCompra, pk=pk)
    try:
        orden = recibir_mercaderia(
            orden_compra_id=pk,
            usuario=request.user if request.user.is_authenticated else None,
        )
        messages.success(request, f"Orden de compra {orden.numero_operacion} recibida correctamente.")
    except ValidationError as error:
        err_msg = error.message if hasattr(error, "message") else ", ".join(error.messages)
        messages.error(request, err_msg)
    return redirect("orden_compra_detalle", pk=pk)


@require_POST
def orden_compra_cancelar(request, pk):
    get_object_or_404(OrdenCompra, pk=pk)
    try:
        orden = cancelar_orden_compra(orden_compra_id=pk)
        messages.success(request, f"Orden de compra {orden.numero_operacion} cancelada.")
    except ValidationError as error:
        err_msg = error.message if hasattr(error, "message") else ", ".join(error.messages)
        messages.error(request, err_msg)
    return redirect("orden_compra_detalle", pk=pk)


@transaction.atomic
def export_csv(request):
    """Export an inventory audit and replenishment worksheet as Excel-friendly CSV."""
    query = request.GET.get("q", "").strip()
    categoria_id = request.GET.get("categoria", "").strip()
    solo_stock_bajo = request.GET.get("stock_bajo") == "1"
    orden = request.GET.get("orden")
    dir_param = request.GET.get("dir", "asc")
    whitelist = {
        "nombre": "nombre",
        "categoria": "categoria__nombre",
        "stock_actual": "stock_actual",
        "stock_minimo": "stock_minimo",
    }
    if orden in whitelist:
        order_field = whitelist[orden]
        if dir_param == "desc":
            order_field = f"-{order_field}"
        productos_qs = Producto.objects.filter(activo=True).select_related("categoria").order_by(order_field)
    else:
        productos_qs = Producto.objects.filter(activo=True).select_related("categoria")
    if query:
        productos_qs = productos_qs.filter(Q(nombre__icontains=query) | Q(descripcion__icontains=query))
    if categoria_id:
        productos_qs = productos_qs.filter(categoria_id=categoria_id)
    if solo_stock_bajo:
        productos_qs = productos_qs.filter(stock_actual__lte=F("stock_minimo"))
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = "attachment; filename=productos.csv"
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow([
        "ID",
        "Categoría",
        "Producto",
        "Stock Actual",
        "Stock Mínimo",
        "Estado",
        "Precio Unitario ($)",
        "Valorización de Stock ($)",
        "Conteo Físico (Verificación)",
    ])
    for p in productos_qs:
        estado = "Sin Stock" if p.stock_actual == 0 else ("Stock Bajo" if p.stock_bajo else "Normal")
        writer.writerow([
            p.id,
            p.categoria.nombre if p.categoria else "",
            p.nombre,
            p.stock_actual,
            p.stock_minimo,
            estado,
            f"{p.precio_unitario:.2f}",
            f"{p.precio_unitario * p.stock_actual:.2f}",
            "",
        ])
    return response


# --- CAJA ---
def caja_dashboard(request):
    """Dashboard de caja con saldo calculado dinámicamente."""
    from decimal import Decimal

    periodo = (request.GET.get("periodo") or "todo").strip().lower()
    mes = (request.GET.get("mes") or "").strip()
    anio = (request.GET.get("anio") or "").strip()
    tipo = (request.GET.get("tipo") or "TODOS").strip().upper()

    valid_periodos = {"todo", "mes_actual", "anio_actual", "mes_especifico"}
    if periodo not in valid_periodos:
        periodo = "todo"

    if tipo not in {"TODOS", "INGRESO", "EGRESO"}:
        tipo = "TODOS"

    mes_num = None
    anio_num = None
    hoy = timezone.localdate()
    meses = [
        (1, "Enero"), (2, "Febrero"), (3, "Marzo"), (4, "Abril"),
        (5, "Mayo"), (6, "Junio"), (7, "Julio"), (8, "Agosto"),
        (9, "Septiembre"), (10, "Octubre"), (11, "Noviembre"), (12, "Diciembre"),
    ]
    primer_movimiento = MovimientoCaja.objects.aggregate(primer_fecha=Min("fecha"))["primer_fecha"]
    anio_inicial = min(primer_movimiento.year, hoy.year) if primer_movimiento else hoy.year - 4
    anios = list(range(hoy.year, anio_inicial - 1, -1))

    if periodo == "mes_especifico":
        try:
            mes_num = int(mes)
            anio_num = int(anio)
        except (TypeError, ValueError):
            periodo = "todo"
        else:
            if not (1 <= mes_num <= 12):
                periodo = "todo"

    queryset_periodo = MovimientoCaja.objects.select_related("pedido", "orden_compra")
    if periodo != "todo":
        if periodo == "mes_actual":
            inicio = timezone.make_aware(datetime(hoy.year, hoy.month, 1, 0, 0, 0), timezone.get_current_timezone())
            if hoy.month == 12:
                fin = timezone.make_aware(datetime(hoy.year + 1, 1, 1, 0, 0, 0), timezone.get_current_timezone())
            else:
                fin = timezone.make_aware(datetime(hoy.year, hoy.month + 1, 1, 0, 0, 0), timezone.get_current_timezone())
        elif periodo == "anio_actual":
            inicio = timezone.make_aware(datetime(hoy.year, 1, 1, 0, 0, 0), timezone.get_current_timezone())
            fin = timezone.make_aware(datetime(hoy.year + 1, 1, 1, 0, 0, 0), timezone.get_current_timezone())
        else:
            inicio = timezone.make_aware(datetime(anio_num, mes_num, 1, 0, 0, 0), timezone.get_current_timezone())
            if mes_num == 12:
                fin = timezone.make_aware(datetime(anio_num + 1, 1, 1, 0, 0, 0), timezone.get_current_timezone())
            else:
                fin = timezone.make_aware(datetime(anio_num, mes_num + 1, 1, 0, 0, 0), timezone.get_current_timezone())
        queryset_periodo = queryset_periodo.filter(fecha__gte=inicio, fecha__lt=fin)

    agregados = queryset_periodo.aggregate(
        total_ingresos=Sum("monto", filter=Q(tipo="INGRESO")),
        total_egresos=Sum("monto", filter=Q(tipo="EGRESO")),
    )

    total_ingresos = agregados["total_ingresos"] or Decimal("0.00")
    total_egresos = agregados["total_egresos"] or Decimal("0.00")
    saldo = total_ingresos - total_egresos

    queryset_tabla = queryset_periodo
    if tipo in {"INGRESO", "EGRESO"}:
        queryset_tabla = queryset_tabla.filter(tipo=tipo)

    paginator = Paginator(queryset_tabla.order_by("-fecha", "-id"), 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "inventario/caja_dashboard.html",
        {
            "total_ingresos": total_ingresos,
            "total_egresos": total_egresos,
            "saldo": saldo,
            "movimientos": page_obj,
            "page_obj": page_obj,
            "periodo": periodo,
            "mes": str(mes_num) if mes_num is not None else "",
            "anio": str(anio_num) if anio_num is not None else "",
            "tipo": tipo,
            "mostrar_saldo_periodo": periodo != "todo",
            "meses": meses,
            "anios": anios,
        },
    )


def caja_egreso_crear(request):
    """Registra un egreso manual de caja."""
    if request.method == "POST":
        form = EgresoCajaForm(request.POST)
        if form.is_valid():
            monto = form.cleaned_data["monto"]
            concepto = form.cleaned_data["concepto"]
            try:
                registrar_egreso_caja(monto=monto, concepto=concepto)
                messages.success(request, f"Egreso de ${monto} registrado correctamente: {concepto}")
                return redirect("caja_dashboard")
            except ValidationError as e:
                err_msg = e.message if hasattr(e, "message") else ", ".join(e.messages)
                messages.error(request, err_msg)
    else:
        form = EgresoCajaForm()

    return render(
        request,
        "inventario/caja_egreso_form.html",
        {"form": form},
    )
