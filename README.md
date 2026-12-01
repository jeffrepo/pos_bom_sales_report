# Punto de Venta: Reporte de ventas por recetas

Addon `pos_bom_sales_report` para **Odoo 18**, versión `18.0.1.1.0`.
La raíz del repositorio es directamente la raíz del addon.

Genera un Excel con las ventas de uno o varios puntos de venta y las cantidades
de los componentes de sus recetas (listas de materiales). Incluye únicamente
productos que tengan una receta activa aplicable.

## Uso

1. Entrar como administrador de Punto de Venta.
2. Abrir **Punto de Venta > Reportes > Ventas por recetas**.
3. Seleccionar uno o varios puntos de venta, fecha inicial y fecha final.
4. Presionar **Exportar a Excel**.

El período predeterminado es el mes calendario anterior. Ambos días se incluyen
completos, utilizando la zona horaria del usuario. Se puede seleccionar un POS
archivado para consultar sus ventas históricas. Se debe seleccionar al menos un
POS. Si no hay ventas de productos con receta, se muestra un aviso.

## Contenido del Excel

- **Detalle:** fecha de venta, compañía, punto de venta, pedido POS, factura, número FEL (si está disponible),
  producto vendido, cantidad, unidad de venta y receta. Debajo de cada venta se
  muestran sus componentes, cantidad por unidad vendida, cantidad total y unidad.
  La cantidad vendida aparece una sola vez, evitando duplicarla al sumar filas.
- **Resumen componentes:** cantidades netas por componente, convertidas a la
  unidad de inventario del componente para sumar correctamente recetas que usan
  gramos y kilogramos, por ejemplo. Consolida los POS seleccionados dentro de cada
  compañía y mantiene separadas las cantidades de compañías diferentes.

Las filas de componentes se pueden contraer y las columnas permiten filtrar.
Las ventas sin factura muestran **Sin factura** y conservan su pedido POS.
La factura de Odoo y el número FEL se presentan en columnas separadas. Los campos
opcionales `fac_serie` y `fac_numero` se leen cuando existen.

## Reglas del reporte

- Fuente: líneas de pedidos de los POS seleccionados en las compañías habilitadas.
- Se excluyen los productos vendidos que no tengan una receta activa aplicable.
  Sus componentes se siguen mostrando aunque no tengan una receta propia.
- Fecha de filtro: fecha/hora de la venta (`pos.order.date_order`), no fecha de
  factura, pago o cierre de sesión.
- Estados incluidos: pagado, contabilizado y facturado (`paid`, `done`, `invoiced`).
  Se excluyen borradores, cancelados y líneas con cantidad cero.
- Las devoluciones registradas en POS restan cantidades en su propia fecha.
  Una nota de crédito creada solo en Contabilidad no modifica las líneas POS.
- Se selecciona la lista de materiales activa mediante la selección estándar de
  Odoo, respetando compañía, producto, variantes y prioridad. Se admiten recetas
  de fabricación y kits. Si hay varias, se usa la primera aplicable según Odoo.
- Se consideran los atributos elegidos en la línea POS para decidir qué
  componentes de variante aplicar.
- Cantidad de componente = cantidad vendida convertida a la unidad base de la
  receta / cantidad base de la receta × cantidad del componente en la receta.
  Se conserva la precisión durante el cálculo; no se redondean por separado las
  cantidades de cada venta.
- Ejemplo: una receta para 10 hamburguesas lleva 1,500 g de carne. Vender 10 y
  devolver 2 produce 1,200 g netos, o **1.2 kg** en el resumen.

## Alcance

Se utilizan las **recetas vigentes al exportar**, no una versión histórica de la
receta al momento de la venta. Modificar o archivar una receta cambia el resultado
de posteriores exportaciones de períodos anteriores.

El desglose incluye los **componentes directos** de la receta. Un componente que
tenga su propia receta se presenta como componente, sin desglosar niveles
adicionales. No incluye subproductos, operaciones ni mermas reales.

Las cantidades son teóricas según las ventas y la receta; no representan consumos
reales de inventario ni crean movimientos de almacén o fabricación. Este reporte
se centra en cantidades, sin importes ni costos.

El acceso está limitado a administradores de POS. Se mantienen los permisos y
reglas de compañía de Odoo; no se utiliza `sudo`. El grupo estándar de
administradores POS hereda Inventario, que permite leer listas de materiales.
No se otorgan permisos nuevos sobre recetas ni contabilidad.

## Instalación

Dependencias: `point_of_sale`, `mrp` y la biblioteca Python `xlsxwriter`.
No requiere `report_xlsx` ni una localización fiscal específica.

Colocar el repositorio en `<ruta_addons>/pos_bom_sales_report`, reiniciar Odoo,
actualizar la lista de aplicaciones e instalar el módulo. Para instalar desde
consola, usando la configuración de conexión y addons del entorno:

```sh
odoo-bin -d BASE_PRUEBAS -i pos_bom_sales_report --stop-after-init
```

Usar `-u` en lugar de `-i` para actualizar una instalación existente.

## Validación

Pruebas independientes de Odoo (requieren `xlsxwriter`, `openpyxl` y `pytz`):

```sh
python3 tests/test_standalone.py
```

Verifican fechas inclusivas y zona horaria, cambios de horario, cantidades por
lote, fracciones, devoluciones y el contenido real del XLSX. Los textos de los
productos se escriben como texto, sin convertirlos a fórmulas o hipervínculos.

Pruebas de integración en una base **de pruebas** de Odoo 18:

```sh
odoo-bin -d BASE_PRUEBAS -i pos_bom_sales_report --test-enable \
  --test-tags /pos_bom_sales_report --stop-after-init
```

Cubren el ORM, selección de ventas, estados, fechas, selección de varios POS,
aislamiento por compañía, unidades de medida, devoluciones, exclusión de
productos sin receta y permisos.
Las pruebas independientes no sustituyen instalar y ejecutar estas pruebas en
Odoo. Antes de usarlo en Mayan, comparar un período corto contra sus facturas y
recetas, incluyendo una devolución, varios POS y la exclusión de un producto sin receta.

Referencias de compatibilidad:

- [Pedidos y líneas POS de Odoo 18](https://github.com/odoo/odoo/blob/18.0/addons/point_of_sale/models/pos_order.py).
- [Selección de listas de materiales y componentes de variante](https://github.com/odoo/odoo/blob/18.0/addons/mrp/models/mrp_bom.py).
- [Menú de reportes POS](https://github.com/odoo/odoo/blob/18.0/addons/point_of_sale/views/point_of_sale_view.xml).
