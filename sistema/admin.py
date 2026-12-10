from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group

from . import models


@admin.register(models.Usuario)
class UsuarioAdmin(UserAdmin):
    """CU08: gestionar usuarios y roles."""
    list_display = ("username", "first_name", "last_name", "rol", "is_active")
    list_filter = ("rol", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Rol en el local", {"fields": ("rol",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Rol en el local", {"fields": ("rol",)}),)

    def _es_consulta(self, request):
        return request.user.rol == models.Usuario.Rol.CONSULTA

    def get_fieldsets(self, request, obj=None):
        if self._es_consulta(request):
            return [(None, {"fields": ("username", "first_name", "last_name", "email",
                                       "rol", "is_active", "groups")})]
        return super().get_fieldsets(request, obj)

    def has_view_permission(self, request, obj=None):
        if self._es_consulta(request):
            return request.user.has_perm("sistema.view_usuario")
        return super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        if self._es_consulta(request):
            return False
        return super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        if self._es_consulta(request):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if self._es_consulta(request):
            return False
        return super().has_delete_permission(request, obj)


admin.site.unregister(Group)


@admin.register(Group)
class GrupoAdmin(GroupAdmin):
    def _es_consulta(self, request):
        return request.user.rol == models.Usuario.Rol.CONSULTA

    def has_view_permission(self, request, obj=None):
        if self._es_consulta(request):
            return request.user.has_perm("auth.view_group")
        return super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        if self._es_consulta(request):
            return False
        return super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        if self._es_consulta(request):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if self._es_consulta(request):
            return False
        return super().has_delete_permission(request, obj)


class RecetaInline(admin.TabularInline):
    model = models.Receta
    extra = 1


@admin.register(models.Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "precio", "activo")
    inlines = [RecetaInline]


admin.site.register(models.Insumo)
