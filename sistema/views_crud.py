"""CRUD de Productos (con su receta y su categoría), Categorías e Insumos, con vistas basadas en clases (solo administrador)."""
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import CategoriaForm, InsumoForm, ProductoForm, RecetaFormSet, ComponenteComboFormSet
from .forms_agregados import AgregadoForm, RecetaAgregadoFormSet
from .models import Agregado, Categoria, ComponenteCombo, Insumo, Producto
from .services import auditar


class SoloAdminMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        return self.request.user.tiene_rol("admin")

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        return render(self.request, "sistema/sin_permiso.html", status=403)


class _Crud(SoloAdminMixin):
    template_name = "sistema/crud_form.html"
    etiqueta = ""

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["etiqueta"] = self.etiqueta
        ctx["volver"] = self.success_url
        return ctx

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        messages.success(self.request, f"{self.etiqueta} guardado: {self.object}.")
        return respuesta


class _Borrar(SoloAdminMixin, DeleteView):
    template_name = "sistema/crud_borrar.html"
    etiqueta = ""
    aviso = ""      # texto propio de lo que se elimina; si queda vacío se muestra el aviso general

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx.update(etiqueta=self.etiqueta, volver=self.success_url, aviso=self.aviso)
        return ctx

    def form_valid(self, form):
        nombre = str(self.object)
        try:
            respuesta = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, f"No se puede eliminar «{nombre}»: tiene pedidos o recetas asociados.")
            return redirect(self.success_url)
        if isinstance(self.object, Agregado):
            auditar(self.request.user, "agregado_eliminado", nombre=nombre)
        messages.success(self.request, f"{self.etiqueta} eliminado.")
        return respuesta


# ---- Productos ----
class ProductoLista(SoloAdminMixin, ListView):
    template_name = "sistema/productos.html"
    context_object_name = "productos"

    def get_queryset(self):
        return (Producto.objects.annotate(n_insumos=Count("recetas"))
                .prefetch_related("recetas__insumo", "componentes__opciones", "componentes__personalizadas")
                .order_by("-activo", "nombre"))

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["agregados"] = (Agregado.objects.annotate(n_insumos=Count("recetas"))
                            .prefetch_related("recetas__insumo").order_by("-activo", "nombre"))
        # Productos agrupados por categoría (en el orden de las categorías); al final, los que no tienen categoría.
        # order_by explícito: con Count() Django ignora el orden por defecto del modelo.
        categorias = list(Categoria.objects.annotate(n=Count("productos")).order_by("orden", "nombre"))
        por_categoria = {c.pk: [] for c in categorias}
        sin_categoria = []
        for p in ctx["productos"]:
            (por_categoria[p.categoria_id] if p.categoria_id in por_categoria else sin_categoria).append(p)
        ctx["categorias"] = categorias
        ctx["grupos"] = [{"categoria": c, "productos": por_categoria[c.pk]} for c in categorias if por_categoria[c.pk]]
        ctx["sin_categoria"] = sin_categoria
        return ctx


class ProductoCategoria(SoloAdminMixin, View):
    """Cambia la categoría de un producto desde la lista (sin abrir el formulario completo)."""

    def post(self, request, pk):
        producto = get_object_or_404(Producto, pk=pk)
        valor = request.POST.get("categoria", "").strip()
        if valor == "":
            producto.categoria = None
        elif valor.isdigit() and Categoria.objects.filter(pk=int(valor)).exists():
            producto.categoria = Categoria.objects.get(pk=int(valor))
        else:
            messages.error(request, "Esa categoría no existe.")
            return redirect("productos")
        producto.save(update_fields=["categoria"])
        messages.success(request, f"«{producto}» ahora está en {producto.categoria or 'Sin categoría'}.")
        return redirect("productos")


# ---- Categorías (tipos de producto) ----
class CategoriaCrear(_Crud, CreateView):
    model, form_class, etiqueta = Categoria, CategoriaForm, "Categoría"
    success_url = reverse_lazy("productos")


class CategoriaEditar(_Crud, UpdateView):
    model, form_class, etiqueta = Categoria, CategoriaForm, "Categoría"
    success_url = reverse_lazy("productos")


class CategoriaEliminar(_Borrar):
    model, etiqueta, success_url = Categoria, "Categoría", reverse_lazy("productos")

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        n = self.object.productos.count()
        ctx["aviso"] = (f"Los {n} producto{'s' if n != 1 else ''} de esta categoría no se eliminan: quedan «Sin categoría»."
                        if n else "Esta categoría no tiene productos.")
        return ctx


class _ProductoGuardar(_Crud):
    """Guarda el producto y su receta (insumos del inventario que consume) en una sola transacción."""
    template_name = "sistema/producto_form.html"
    model, form_class, etiqueta = Producto, ProductoForm, "Producto"
    success_url = reverse_lazy("productos")

    def _recetas(self, data=None, instance=None):
        return RecetaFormSet(data, instance=instance if instance is not None else getattr(self, "object", None),
                             prefix="recetas")

    def _componentes(self, data=None, instance=None):
        return ComponenteComboFormSet(data, instance=instance if instance is not None else getattr(self, "object", None),
                                      prefix="componentes")

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        enviado = self.request.POST if self.request.method == "POST" else None
        if "recetas" not in kw:
            ctx["recetas"] = self._recetas(enviado)
        if "componentes" not in kw:
            ctx["componentes"] = self._componentes(enviado)
        ctx["insumos"] = Insumo.objects.all()      # para elegir los ingredientes de un producto personalizado
        return ctx

    def form_valid(self, form):
        recetas = self._recetas(self.request.POST, instance=form.instance)
        # Si el formulario no trae datos de componentes (clientes antiguos), los del producto no se tocan.
        componentes = (self._componentes(self.request.POST, instance=form.instance)
                       if "componentes-TOTAL_FORMS" in self.request.POST else None)
        if not (recetas.is_valid() & (componentes.is_valid() if componentes is not None else True)):
            return self.render_to_response(self.get_context_data(
                form=form, recetas=recetas, componentes=componentes if componentes is not None else self._componentes()))
        with transaction.atomic():
            self.object = form.save()
            recetas.instance = self.object
            recetas.save()
            if componentes is not None:
                componentes.instance = self.object
                componentes.save()
        messages.success(self.request, f"Producto guardado: {self.object}.")
        return redirect(self.success_url)


class ProductoCrear(_ProductoGuardar, CreateView):
    pass


class ProductoEditar(_ProductoGuardar, UpdateView):
    pass


class ProductoEliminar(_Borrar):
    model, etiqueta, success_url = Producto, "Producto", reverse_lazy("productos")

    def form_valid(self, form):
        combos = list(ComponenteCombo.objects.filter(opciones=self.object).values_list("combo__nombre", flat=True).distinct())
        if combos:
            messages.error(self.request, f"No se puede eliminar «{self.object}»: es una opción del combo "
                                         f"{', '.join(f'«{c}»' for c in combos)}. Quítalo primero de ese combo.")
            return redirect(self.success_url)
        return super().form_valid(form)


# ---- Agregados ----
class _AgregadoGuardar(_Crud):
    template_name = "sistema/agregado_form.html"
    model, form_class, etiqueta = Agregado, AgregadoForm, "Agregado"
    success_url = reverse_lazy("productos")

    def _recetas(self, data=None, instance=None):
        return RecetaAgregadoFormSet(data, instance=instance if instance is not None else getattr(self, "object", None),
                                     prefix="recetas")

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        if "recetas" not in kw:
            ctx["recetas"] = self._recetas(self.request.POST if self.request.method == "POST" else None)
        return ctx

    def form_valid(self, form):
        recetas = self._recetas(self.request.POST, instance=form.instance)
        if not recetas.is_valid():
            return self.render_to_response(self.get_context_data(form=form, recetas=recetas))
        es_nuevo = form.instance.pk is None
        precio_antes = None if es_nuevo else Agregado.objects.filter(
            pk=form.instance.pk).values_list("precio", flat=True).first()
        with transaction.atomic():
            self.object = form.save()
            recetas.instance = self.object
            recetas.save()
            if es_nuevo:
                auditar(self.request.user, "agregado_creado",
                        agregado=self.object.nombre, precio=str(self.object.precio))
            elif precio_antes is not None and precio_antes != self.object.precio:
                auditar(self.request.user, "cambio_precio_agregado", agregado=self.object.nombre,
                        antes=str(precio_antes), despues=str(self.object.precio))
        messages.success(self.request, f"Agregado guardado: {self.object}.")
        return redirect(self.success_url)


class AgregadoCrear(_AgregadoGuardar, CreateView):
    pass


class AgregadoEditar(_AgregadoGuardar, UpdateView):
    pass


class AgregadoEliminar(_Borrar):
    model, etiqueta, success_url = Agregado, "Agregado", reverse_lazy("productos")


# ---- Insumos (la lista y el stock siguen en /inventario/) ----
class InsumoCrear(_Crud, CreateView):
    model, form_class, etiqueta = Insumo, InsumoForm, "Insumo"
    success_url = reverse_lazy("inventario")


class InsumoEditar(_Crud, UpdateView):
    model, form_class, etiqueta = Insumo, InsumoForm, "Insumo"
    success_url = reverse_lazy("inventario")


class InsumoEliminar(_Borrar):
    model, etiqueta, success_url = Insumo, "Insumo", reverse_lazy("inventario")
