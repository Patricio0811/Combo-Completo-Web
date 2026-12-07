# Cómo funciona el menú

## Personalizar un producto del pedido (sin ingredientes y con agregados)

En **Pedidos**, cada línea de la comanda tiene el botón **Personalizar**:

- **Quitar ingredientes:** marca, por ejemplo, «Sin Palta». Ese ingrediente **no se descuenta del inventario** en ese pedido, y el precio no cambia. Solo se pueden quitar ingredientes que están en la receta del producto.
- **Agregados para ese producto:** suma extras (por unidad del producto). Se cobran y **sí descuentan** sus insumos.
- Si la línea tiene varias unidades, Personalizar separa **1 unidad** para no alterar las demás. Las unidades idénticas se vuelven a juntar solas.
- La **cocina** ve en la comanda «SIN palta» y «+ Queso ×2» en la línea correspondiente. Los «Agregados sueltos» siguen existiendo para extras de todo el pedido.
- Al anular un pedido se repone solo lo que se había descontado (lo quitado nunca se repone). En Caja, la casilla «Reponer ingredientes» decide si vuelven al inventario: viene marcada solo si la cocina aún no empieza el pedido. Si ya tenía pagos, se registra la devolución: un pago negativo en la caja actual, por el mismo medio o por el que se elija.

## Categorías: los productos se agrupan por tipo

Los productos se agrupan por **categoría** (tipo de producto) en la ventana de **Productos** y también en la pantalla donde el garzón toma el pedido. Vienen creadas: **Completos, Combos, Pichangas, Porciones, Milanesas y Sándwiches**.

- **Listas desplegables:** en Productos, cada categoría es una lista que parte cerrada y muestra cuántos productos tiene. Abre solo las que te interesan; siguen abiertas al mover o editar un producto, mientras no cierres la pestaña. «Administrar categorías» y «Agregados» funcionan igual.
- **Asignar un producto a una categoría:** desde la lista de Productos, con el selector de cada fila y el botón **Mover** (cambio rápido), o desde **Editar** (campo «Categoría»). Un producto puede quedar «Sin categoría».
- **Administrar las categorías:** al final de la ventana de Productos están las categorías, con botones para **crear, renombrar, cambiar el orden y eliminar**. El nombre no puede repetirse (sin importar mayúsculas). El orden es un número entero de 0 a 99 (se muestran de menor a mayor). Al eliminar una categoría **sus productos no se borran**: quedan «Sin categoría».
- **Pantalla del garzón:** los productos aparecen bajo el título de su categoría y, si hay 2 o más, aparecen botones (**Todos, Completos, Combos…**) para ver solo un tipo. Si ningún producto tiene categoría, se ve una sola lista como antes.
- **Productos que ya tenías:** la migración `0010_categorias_iniciales` los asigna sola cuando el nombre lo deja claro (por ejemplo «Completo italiano» → Completos, «Combo 2» → Combos, «Papas fritas» → Porciones, «Milanesa…» → Milanesas) y a los combos por tener componentes. Lo que no calza queda «Sin categoría» para que lo asignes con **Mover**. Nunca cambia un producto que ya tenga categoría.

## Combos: cada componente se edita por separado

Un **combo** es un producto formado por componentes. Ejemplo: «Combo 2» = **2 Completos** (a elegir entre italiano y as); un combo de 5 completos se define igual con cantidad 5.

**Para el administrador** (Productos → Nuevo / Editar → sección «3. Componentes del combo»):
- Nombre del componente (por ejemplo «Completo»), **cuántos lleva** y **qué productos se pueden elegir** en cada uno.
- El combo tiene su **propio precio**. En su receta deja solo lo que **no** es parte de los componentes (por ejemplo una bebida incluida): la receta del combo se **suma** a la de cada componente, así que si repites ahí el pan y la vienesa se descontarían dos veces. Si tu «Combo 2» ya existe con los insumos de los dos completos en su receta, **conviértelo**: quita esas líneas de la receta y define el componente.
- Un combo no puede llevar otros combos, y un producto que es opción de un combo no se puede eliminar hasta quitarlo de ahí.

**Para el garzón** (Pedidos): al tocar «Personalizar» en un combo aparece una tarjeta por cada componente («Completo 1 de 2», «Completo 2 de 2»…). Cada una se edita de forma independiente: cambiar el tipo de completo, quitar ingredientes («sin palta») o sumar agregados solo a ese. Lo que se quita no se descuenta del inventario.

**Cocina** ve cada componente con lo suyo: «Completo 1: italiano · SIN palta» y «Completo 2: as · + Queso». Al anular un pedido se repone exactamente lo que se había descontado.

### Productos personalizados dentro de un componente

En cada componente del combo, además de marcar productos **ya registrados**, puedes **crear aquí mismo** los productos que se pueden elegir, sin registrarlos en el menú: con el botón **«+ Crear producto personalizado»** escribes su nombre, un detalle opcional y sus **ingredientes** (insumo del inventario y cantidad por unidad). Ejemplo: componente «Plato» con la opción «Churrasco italiano» = pan 1, churrasco 0,1, palta 0,05, tomate 0,04, mayonesa 0,02.

- Un componente puede mezclar productos registrados y personalizados. Debe tener al menos una opción.
- Al tomar el pedido, el garzón elige la opción de cada unidad y puede **quitarle ingredientes** (por ejemplo «Sin palta» o «Sin tomate»); lo quitado **no se descuenta** del inventario. Los agregados también funcionan en ellos.
- Las cantidades solo admiten números mayores que cero, con hasta 3 decimales. Un mismo insumo no puede repetirse dentro de un producto.
- Si después quitas un producto personalizado o lo editas, los pedidos antiguos conservan el nombre de lo que se eligió.
- Un insumo usado por un producto personalizado no se puede eliminar mientras lo use.

`python manage.py cargar_datos` crea «Combo 2» y «Combo Churrasco» como ejemplos.

[Volver al README](../README.md)
