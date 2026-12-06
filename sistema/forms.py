import re
from decimal import Decimal
from itertools import zip_longest

from django import forms
from django.core.exceptions import ValidationError

from .models import Categoria, ComponenteCombo, IngredienteOpcion, Insumo, OpcionPersonalizada, Producto, Receta

_ENTERO = re.compile(r"^\d{1,9}$")
# Stock: hasta 3 decimales con coma. Con punto solo 2, porque «1.500» podría ser mil quinientos y no 1,5.
_DECIMAL = re.compile(r"^\d{1,9}(,\d{1,3}|\.\d{1,2})?$")
_DECIMAL3 = re.compile(r"^\d{1,6}([.,]\d{1,3})?$")


def _crudo(form, campo):
    """Texto tal como lo escribió la persona (Django ya lo convirtió a Decimal; aquí se revisa el original)."""
    return str(form.data.get(form.add_prefix(campo), "")).strip()


class DecimalFlexible(forms.DecimalField):
    """Acepta coma o punto como separador decimal."""
    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip().replace(",", ".")
        return super().to_python(value)


def _entrada(tipo, **extra):
    attrs = {"data-tipo": tipo, "inputmode": "numeric" if tipo == "entero" else "decimal", "autocomplete": "off"}
    attrs.update(extra)
    return forms.TextInput(attrs=attrs)


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = ("nombre", "categoria", "precio", "detalle", "activo")
        labels = {"nombre": "Nombre del producto", "precio": "Precio (en pesos)",
                  "categoria": "Categoría (tipo de producto)",
                  "detalle": "Detalle: qué contiene el pedido",
                  "activo": "Activo (aparece en la pantalla del garzón)"}
        help_texts = {"precio": "Solo números, sin puntos ni símbolos. Ej: 3500",
                      "categoria": "Agrupa el producto en la lista y en la pantalla del garzón. Puedes crear más categorías en la ventana de Productos.",
                      "detalle": "Lo verá la cocina al abrir la comanda. Ej: pan de completo, vienesa, palta, tomate y mayonesa."}
        widgets = {"precio": _entrada("entero", maxlength="9", placeholder="3500"),
                   "detalle": forms.Textarea(attrs={"rows": 4, "maxlength": "500"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categoria"].empty_label = "— Sin categoría —"

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        repetido = Producto.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise ValidationError("Ya existe un producto con ese nombre.")
        return nombre

    def clean_precio(self):
        precio = self.cleaned_data["precio"]
        if precio <= 0:
            raise ValidationError("El precio debe ser mayor que cero.")
        if not _ENTERO.match(_crudo(self, "precio")):
            raise ValidationError("Escribe solo números enteros, sin letras, puntos ni símbolos.")
        return precio


class InsumoForm(forms.ModelForm):
    stock_actual = DecimalFlexible(max_digits=13, decimal_places=3, label="Stock actual",
                                   help_text="Solo números; para decimales usa coma (hasta 3). Ej: 2,5 o 0,125",
                                   widget=_entrada("decimal", maxlength="13"))
    stock_minimo = DecimalFlexible(max_digits=13, decimal_places=3, label="Stock mínimo",
                                   help_text="Bajo este valor el sistema crea una alerta.",
                                   widget=_entrada("decimal", maxlength="13"))

    class Meta:
        model = Insumo
        fields = ("nombre", "unidad", "stock_actual", "stock_minimo")
        labels = {"nombre": "Nombre del insumo", "unidad": "Unidad de medida"}
        help_texts = {"unidad": "Ej: un, kg, litros"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in ("stock_actual", "stock_minimo"):      # muestra 9,995 (con coma), que es como se vuelve a leer
            valor = self.initial.get(campo)
            if isinstance(valor, Decimal):
                self.initial[campo] = format(valor.normalize(), "f").replace(".", ",")

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        repetido = Insumo.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise ValidationError("Ya existe un insumo con ese nombre.")
        return nombre

    def clean_stock_minimo(self):
        valor = self.cleaned_data["stock_minimo"]
        if valor < 0:
            raise ValidationError("El stock mínimo no puede ser negativo.")
        if not _DECIMAL.match(_crudo(self, "stock_minimo")):
            raise ValidationError("Escribe solo números, sin letras ni símbolos (hasta 3 decimales, con coma).")
        return valor

    def clean_stock_actual(self):
        valor = self.cleaned_data["stock_actual"]
        if valor < 0:
            raise ValidationError("El stock no puede ser negativo.")
        if not _DECIMAL.match(_crudo(self, "stock_actual")):
            raise ValidationError("Escribe solo números, sin letras ni símbolos (hasta 3 decimales, con coma).")
        return valor


class RecetaForm(forms.ModelForm):
    """Una fila de la receta: qué insumo del inventario usa el producto y cuánto por cada unidad vendida."""
    cantidad_por_unidad = DecimalFlexible(max_digits=10, decimal_places=3, label="Cantidad por unidad vendida",
                                          widget=_entrada("decimal", maxlength="10", placeholder="Ej: 1 o 0,05"))

    class Meta:
        model = Receta
        fields = ("insumo", "cantidad_por_unidad")
        labels = {"insumo": "Insumo del inventario"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["insumo"].empty_label = "— Elige un insumo —"

    def clean_cantidad_por_unidad(self):
        valor = self.cleaned_data["cantidad_por_unidad"]
        if valor <= 0:
            raise ValidationError("La cantidad debe ser mayor que cero.")
        if not _DECIMAL3.match(_crudo(self, "cantidad_por_unidad")):
            raise ValidationError("Escribe solo números (decimales con coma), sin letras ni símbolos.")
        return valor


class BaseRecetaFormSet(forms.BaseInlineFormSet):
    def clean(self):
        # Primero el aviso propio (más claro que el mensaje genérico de Django sobre datos duplicados).
        vistos = set()
        for form in self.forms:
            if self.can_delete and self._should_delete_form(form):
                continue
            insumo = form.cleaned_data.get("insumo") if hasattr(form, "cleaned_data") else None
            if insumo is None:
                continue
            if insumo.pk in vistos:
                raise ValidationError(f"El insumo «{insumo}» está repetido: súmalo en una sola fila.")
            vistos.add(insumo.pk)
        super().clean()


RecetaFormSet = forms.inlineformset_factory(
    Producto, Receta, form=RecetaForm, formset=BaseRecetaFormSet, extra=3, can_delete=True)


class OpcionesProducto(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre + ("" if obj.activo else " (inactivo)")


def _decimal_3(texto):
    """Cantidad de un ingrediente: número mayor que 0, hasta 3 decimales, coma o punto. None si no es válida."""
    texto = str(texto).strip()
    if not _DECIMAL3.match(texto):
        return None
    valor = Decimal(texto.replace(",", "."))
    return valor if valor > 0 else None


class ComponenteComboForm(forms.ModelForm):
    """Un componente del combo: «2 × Completo». Lo que se puede elegir en cada unidad son productos ya registrados
    (casillas) y/o productos personalizados que se crean ahí mismo con sus ingredientes."""
    cantidad = forms.CharField(label="Cuántos lleva", initial="1",
                               widget=_entrada("entero", maxlength="2", placeholder="Ej: 2"))
    opciones = OpcionesProducto(queryset=Producto.objects.none(), label="Productos ya registrados que se pueden elegir",
                                widget=forms.CheckboxSelectMultiple, required=False)

    class Meta:
        model = ComponenteCombo
        fields = ("nombre", "cantidad", "opciones")
        labels = {"nombre": "Nombre del componente"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # «cantidad» es un campo de texto, pero el valor guardado es un número: si no se pasa a texto, Django compara
        # 1 con «1», cree que siempre cambió y nunca distingue un formulario sin modificar de uno modificado.
        if self.initial.get("cantidad") is not None:
            self.initial["cantidad"] = str(self.initial["cantidad"])

    def clean_cantidad(self):
        texto = str(self.cleaned_data["cantidad"]).strip()
        if not re.match(r"^\d{1,2}$", texto) or not 1 <= int(texto) <= 20:
            raise ValidationError("Escribe un número entero entre 1 y 20, sin letras ni símbolos.")
        return int(texto)

    # ---- productos personalizados: llegan como campos «<prefijo>-pers-<j>-nombre / detalle / id / ing_insumo / ing_cantidad»
    def _indices_personalizados(self):
        patron = re.compile(rf"^{re.escape(self.prefix)}-pers-(\d+)-nombre$")
        return sorted({int(m.group(1)) for k in self.data.keys() if (m := patron.match(k))})

    def _lista(self, clave):
        return self.data.getlist(clave) if hasattr(self.data, "getlist") else list(self.data.get(clave) or [])

    def _crudo_personalizados(self):
        """Lo que escribió la persona, sin validar: sirve para volver a mostrar el formulario con sus datos."""
        filas = []
        for j in self._indices_personalizados():
            base = f"{self.prefix}-pers-{j}"
            ids, cants = self._lista(f"{base}-ing_insumo"), self._lista(f"{base}-ing_cantidad")
            filas.append({"j": j, "id": str(self.data.get(f"{base}-id", "")).strip(),
                          "nombre": str(self.data.get(f"{base}-nombre", "")), "detalle": str(self.data.get(f"{base}-detalle", "")),
                          "ingredientes": [{"insumo": str(i), "cantidad": str(c)} for i, c in zip_longest(ids, cants, fillvalue="")]})
        return filas

    @property
    def filas_personalizadas(self):
        if self.is_bound:
            return self._crudo_personalizados()
        if self.instance.pk:
            return [{"j": j, "id": str(o.pk), "nombre": o.nombre, "detalle": o.detalle,
                     "ingredientes": [{"insumo": str(i.insumo_id), "cantidad": format(i.cantidad_por_unidad.normalize(), "f")}
                                      for i in o.ingredientes.all()]}
                    for j, o in enumerate(self.instance.personalizadas.prefetch_related("ingredientes"))]
        return []

    @property
    def siguiente_pers(self):
        """Índice que usará el próximo producto personalizado que se agregue desde la pantalla."""
        return max((fila["j"] for fila in self.filas_personalizadas), default=-1) + 1

    def _validar_personalizados(self):
        """Devuelve [{id, nombre, detalle, ingredientes:[(Insumo, Decimal)]}] o lanza ValidationError."""
        existentes = set(self.instance.personalizadas.values_list("pk", flat=True)) if self.instance.pk else set()
        salida, nombres = [], set()
        for fila in self._crudo_personalizados():
            nombre, detalle = fila["nombre"].strip(), fila["detalle"].strip()
            ingredientes_crudos = [x for x in fila["ingredientes"] if x["insumo"].strip() or x["cantidad"].strip()]
            if not nombre and not detalle and not ingredientes_crudos:
                continue                                             # fila en blanco: se ignora
            if not nombre or len(nombre) > 100:
                raise ValidationError("Cada producto personalizado necesita un nombre (hasta 100 caracteres).")
            if nombre.lower() in nombres:
                raise ValidationError(f"El producto personalizado «{nombre}» está repetido en este componente.")
            nombres.add(nombre.lower())
            if len(detalle) > 500:
                raise ValidationError(f"El detalle de «{nombre}» es demasiado largo (máximo 500 caracteres).")
            if fila["id"] and (not fila["id"].isdigit() or int(fila["id"]) not in existentes):
                raise ValidationError(f"«{nombre}»: la opción que intentas editar ya no existe. Recarga la página.")
            if not ingredientes_crudos:
                raise ValidationError(f"«{nombre}» necesita al menos un ingrediente.")
            lineas, vistos = [], set()
            for x in ingredientes_crudos:
                insumo = Insumo.objects.filter(pk=int(x["insumo"])).first() if _ENTERO.match(x["insumo"].strip()) else None
                if insumo is None:
                    raise ValidationError(f"«{nombre}»: elige el insumo de cada ingrediente.")
                cantidad = _decimal_3(x["cantidad"])
                if cantidad is None:
                    raise ValidationError(f"«{nombre}»: la cantidad de «{insumo.nombre}» debe ser un número mayor que cero "
                                          "(hasta 3 decimales), sin letras ni símbolos.")
                if insumo.pk in vistos:
                    raise ValidationError(f"«{nombre}»: «{insumo.nombre}» está repetido; suma las cantidades en una sola línea.")
                vistos.add(insumo.pk)
                lineas.append((insumo, cantidad))
            salida.append({"id": int(fila["id"]) if fila["id"] else None, "nombre": nombre, "detalle": detalle, "ingredientes": lineas})
        return salida

    def clean(self):
        datos = super().clean()
        if datos.get("DELETE"):
            return datos
        try:
            personalizados = self._validar_personalizados()
        except ValidationError as error:
            self.add_error(None, error)
            personalizados = []
        datos["personalizadas"] = personalizados
        if not datos.get("opciones") and not personalizados and not self.errors:
            self.add_error(None, "Este componente necesita al menos una opción: marca un producto ya registrado "
                                 "o crea un producto personalizado.")
        return datos

    def has_changed(self):
        if super().has_changed():
            return True
        actual = [(o.nombre, o.detalle, tuple((i.insumo_id, i.cantidad_por_unidad) for i in o.ingredientes.all()))
                  for o in self.instance.personalizadas.prefetch_related("ingredientes")] if self.instance.pk else []
        nuevo = []
        for fila in self._crudo_personalizados():
            ings = [x for x in fila["ingredientes"] if x["insumo"].strip() or x["cantidad"].strip()]
            if not fila["nombre"].strip() and not ings:
                continue
            nuevo.append((fila["nombre"].strip(), fila["detalle"].strip(),
                          tuple((int(x["insumo"]) if x["insumo"].strip().isdigit() else None, _decimal_3(x["cantidad"])) for x in ings)))
        return actual != nuevo

    def guardar_extras(self, componente):
        """Sincroniza los productos personalizados: actualiza los que siguen, crea los nuevos y borra los que se quitaron."""
        existentes = {o.pk: o for o in componente.personalizadas.all()}
        conservar = set()
        for fila in self.cleaned_data.get("personalizadas") or []:
            opcion = existentes.get(fila["id"])
            if opcion is None:
                opcion = OpcionPersonalizada.objects.create(componente=componente, nombre=fila["nombre"], detalle=fila["detalle"])
            else:
                opcion.nombre, opcion.detalle = fila["nombre"], fila["detalle"]
                opcion.save(update_fields=["nombre", "detalle"])
            conservar.add(opcion.pk)
            opcion.ingredientes.all().delete()
            IngredienteOpcion.objects.bulk_create(
                [IngredienteOpcion(opcion=opcion, insumo=i, cantidad_por_unidad=c) for i, c in fila["ingredientes"]])
        componente.personalizadas.exclude(pk__in=conservar).delete()


class BaseComponenteFormSet(forms.BaseInlineFormSet):
    MAX_COMPONENTES = 20      # unidades editables por separado dentro de un mismo combo

    def add_fields(self, form, index):
        super().add_fields(form, index)
        combos_o_propio = Producto.objects.filter(componentes__isnull=False)
        if self.instance.pk:
            combos_o_propio = combos_o_propio | Producto.objects.filter(pk=self.instance.pk)
        # un combo no puede llevar otros combos (ni a sí mismo) como opción
        form.fields["opciones"].queryset = Producto.objects.exclude(pk__in=combos_o_propio.values("pk")).distinct()

    def save_new(self, form, commit=True):
        componente = super().save_new(form, commit=commit)
        if commit:
            form.guardar_extras(componente)
        return componente

    def save_existing(self, form, instance, commit=True):
        componente = super().save_existing(form, instance, commit=commit)
        if commit:
            form.guardar_extras(componente)
        return componente

    def clean(self):
        super().clean()
        total, hay = 0, False
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            if form.cleaned_data.get("opciones") is None:
                continue
            hay = True
            total += form.cleaned_data.get("cantidad") or 0
        if total > self.MAX_COMPONENTES:
            raise ValidationError(f"Un combo puede llevar como máximo {self.MAX_COMPONENTES} componentes en total.")
        if hay and self.instance.pk and ComponenteCombo.opciones.through.objects.filter(producto_id=self.instance.pk).exists():
            raise ValidationError("Este producto es opción de otro combo, así que no puede ser a la vez un combo. "
                                  "Quítalo primero de ese combo.")


ComponenteComboFormSet = forms.inlineformset_factory(
    Producto, ComponenteCombo, form=ComponenteComboForm, formset=BaseComponenteFormSet, extra=1, can_delete=True)


class CategoriaForm(forms.ModelForm):
    """Tipo de producto: Completos, Combos, Pichangas, Porciones, Milanesas, Sándwiches… (el administrador puede crear más)."""
    orden = forms.CharField(label="Orden", initial="0", help_text="Número entero de 0 a 99: las categorías se muestran de menor a mayor.",
                            widget=_entrada("entero", maxlength="2", placeholder="Ej: 1"))

    class Meta:
        model = Categoria
        fields = ("nombre", "orden")
        labels = {"nombre": "Nombre de la categoría"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.initial.get("orden") is not None:      # texto, para que Django distinga «sin cambios» de «modificado»
            self.initial["orden"] = str(self.initial["orden"])

    def clean_nombre(self):
        nombre = " ".join(self.cleaned_data["nombre"].split())
        if not nombre:
            raise ValidationError("Escribe el nombre de la categoría.")
        if Categoria.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Ya existe una categoría con ese nombre.")
        return nombre

    def clean_orden(self):
        texto = str(self.cleaned_data["orden"]).strip()
        if not re.match(r"^\d{1,2}$", texto):
            raise ValidationError("Escribe un número entero de 0 a 99, sin letras ni símbolos.")
        return int(texto)
