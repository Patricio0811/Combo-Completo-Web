from django.contrib.auth import views as auth
from django.urls import path

from . import views, views_crud as crud

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("ingresar/", auth.LoginView.as_view(template_name="sistema/login.html"), name="login"),
    path("salir/", auth.LogoutView.as_view(), name="logout"),
    path("garzon/", views.garzon, name="garzon"),
    path("api/pedidos/", views.api_pedido_crear, name="api_pedido_crear"),
    path("api/pedidos/listos/", views.api_listos, name="api_listos"),
    path("api/pedidos/<int:pk>/entregar/", views.api_entregar, name="api_entregar"),
    path("cocina/", views.cocina, name="cocina"),
    path("api/comandas/", views.api_comandas, name="api_comandas"),
    path("api/comandas/<int:pk>/estado/", views.api_comanda_estado, name="api_comanda_estado"),
    path("inventario/", views.inventario, name="inventario"),
    path("caja/", views.caja, name="caja"),
    path("caja/pedidos/<int:pk>/agregar/", views.caja_agregar, name="caja_agregar"),
    path("api/pedidos/<int:pk>/agregar/", views.api_pedido_agregar, name="api_pedido_agregar"),
    path("reportes/", views.reportes, name="reportes"),
    path("auditoria/", views.auditoria, name="auditoria"),
    path("respaldo/", views.respaldo_pagina, name="respaldo"),
    path("productos/", crud.ProductoLista.as_view(), name="productos"),
    path("productos/nuevo/", crud.ProductoCrear.as_view(), name="producto_crear"),
    path("productos/<int:pk>/editar/", crud.ProductoEditar.as_view(), name="producto_editar"),
    path("productos/<int:pk>/eliminar/", crud.ProductoEliminar.as_view(), name="producto_eliminar"),
    path("productos/<int:pk>/categoria/", crud.ProductoCategoria.as_view(), name="producto_categoria"),
    path("categorias/nueva/", crud.CategoriaCrear.as_view(), name="categoria_crear"),
    path("categorias/<int:pk>/editar/", crud.CategoriaEditar.as_view(), name="categoria_editar"),
    path("categorias/<int:pk>/eliminar/", crud.CategoriaEliminar.as_view(), name="categoria_eliminar"),
    path("agregados/nuevo/", crud.AgregadoCrear.as_view(), name="agregado_crear"),
    path("agregados/<int:pk>/editar/", crud.AgregadoEditar.as_view(), name="agregado_editar"),
    path("agregados/<int:pk>/eliminar/", crud.AgregadoEliminar.as_view(), name="agregado_eliminar"),
    path("insumos/nuevo/", crud.InsumoCrear.as_view(), name="insumo_crear"),
    path("insumos/<int:pk>/editar/", crud.InsumoEditar.as_view(), name="insumo_editar"),
    path("insumos/<int:pk>/eliminar/", crud.InsumoEliminar.as_view(), name="insumo_eliminar"),
]
