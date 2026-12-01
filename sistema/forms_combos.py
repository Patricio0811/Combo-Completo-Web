from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms import inlineformset_factory

from .models import ComponenteCombo, Producto


class ComponenteComboForm(forms.ModelForm):
    opciones = forms.ModelMultipleChoiceField(
        queryset=Producto.objects.none(),
        required=False,
        label="Productos que se pueden elegir",
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = ComponenteCombo
        fields = ("nombre", "cantidad")
        labels = {"nombre": "Nombre del componente", "cantidad": "Cuántos lleva"}
        widgets = {"cantidad": forms.NumberInput(attrs={"min": 1, "max": 99})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        padre_id = self.instance.producto_id
        actuales = self.instance.opciones.values_list("pk", flat=True) if self.instance.pk else []
        if self.instance.pk:
            self.fields["opciones"].initial = list(actuales)
        disponibles = Producto.objects.filter(componentes__isnull=True).filter(
            Q(activo=True) | Q(pk__in=actuales)
        ).exclude(pk=padre_id).distinct()
        self.fields["opciones"].queryset = disponibles.order_by("nombre")


class BaseComponenteComboFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        for form in self.forms:
            if self.can_delete and self._should_delete_form(form):
                continue
            if not form.has_changed():
                continue
            opciones = form.cleaned_data.get("opciones")
            if not form.cleaned_data.get("nombre", "").strip():
                form.add_error("nombre", "Escribe el nombre del componente.")
            if not opciones:
                form.add_error("opciones", "Selecciona al menos un producto para este componente.")
            cantidad = form.cleaned_data.get("cantidad")
            if cantidad is not None and not 1 <= cantidad <= 99:
                form.add_error("cantidad", "La cantidad debe estar entre 1 y 99.")
        if any(form.errors for form in self.forms
               if not (self.can_delete and self._should_delete_form(form))):
            raise ValidationError("Revisa los componentes del combo.")

    def save(self, commit=True):
        componentes = super().save(commit=commit)
        if commit:
            for form in self.forms:
                if self.can_delete and self._should_delete_form(form):
                    continue
                if form.instance.pk and form.cleaned_data.get("opciones") is not None:
                    form.instance.opciones.set(form.cleaned_data["opciones"])
        return componentes


ComponenteComboFormSet = inlineformset_factory(
    Producto, ComponenteCombo, form=ComponenteComboForm, formset=BaseComponenteComboFormSet,
    extra=1, can_delete=True, max_num=99, validate_max=True,
)
