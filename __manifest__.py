{
    "name": "Punto de Venta: Reporte de ventas por recetas",
    "summary": "Ventas y componentes de recetas por punto de venta y fechas en Excel",
    "version": "18.0.1.0.0",
    "author": "Silva technologies",
    "category": "Sales/Point of Sale",
    "license": "LGPL-3",
    "depends": ["point_of_sale", "mrp"],
    "external_dependencies": {"python": ["xlsxwriter"]},
    "data": [
        "security/ir.model.access.csv",
        "wizard/pos_bom_sales_report_views.xml",
    ],
    "installable": True,
    "application": False,
}
