"""XLSX rendering, independent of ORM access and sales selection."""

from io import BytesIO

import xlsxwriter


def build_workbook(metadata, sales, components):
    output = BytesIO()
    with xlsxwriter.Workbook(output, {
        "in_memory": True,
        "strings_to_formulas": False,
        "strings_to_urls": False,
    }) as workbook:
        title = workbook.add_format({"bold": True, "font_size": 16, "font_color": "#17365D"})
        note = workbook.add_format({"text_wrap": True, "font_color": "#595959", "font_size": 10})
        header = workbook.add_format({
            "bold": True, "bg_color": "#17365D", "font_color": "#FFFFFF",
            "text_wrap": True, "valign": "vcenter", "border": 1,
        })
        product = workbook.add_format({"bg_color": "#E8EFF7", "bold": True})
        product_number = workbook.add_format({"bg_color": "#E8EFF7", "bold": True, "num_format": "#,##0.######;[Red]-#,##0.######"})
        number = workbook.add_format({"num_format": "#,##0.######;[Red]-#,##0.######"})
        date = workbook.add_format({"num_format": "dd/mm/yyyy hh:mm"})
        product_date = workbook.add_format({"bg_color": "#E8EFF7", "bold": True, "num_format": "dd/mm/yyyy hh:mm"})

        def prepare_sheet(name, columns, widths):
            sheet = workbook.add_worksheet(name)
            last = len(columns) - 1
            sheet.merge_range(0, 0, 0, last, "VENTAS POR RECETAS", title)
            selection = "%s | Puntos de venta: %s" % (metadata["company"], metadata["pos"])
            sheet.merge_range(1, 0, 1, last, selection, note)
            sheet.set_row(1, 30 * max(1, (len(selection) + 159) // 160))
            sheet.merge_range(2, 0, 2, last, "Del %s al %s | Zona horaria: %s" % (
                metadata["date_start"].strftime("%d/%m/%Y"),
                metadata["date_end"].strftime("%d/%m/%Y"), metadata["timezone"],
            ))
            sheet.merge_range(3, 0, 3, last,
                "Cantidades teóricas según la receta vigente al exportar. "
                "Componentes directos; las devoluciones restan cantidades. No representa consumo real de inventario.", note)
            sheet.set_row(3, 32)
            sheet.write_row(5, 0, columns, header)
            sheet.set_row(5, 32)
            for column, width in enumerate(widths):
                sheet.set_column(column, column, width)
            sheet.freeze_panes(6, 0)
            sheet.set_landscape()
            sheet.set_paper(8)
            sheet.fit_to_pages(1, 0)
            sheet.repeat_rows(0, 5)
            sheet.set_footer("&CPágina &P de &N")
            return sheet

        detail = prepare_sheet("Detalle", [
            "Fecha de venta", "Compañía", "Punto de venta", "Pedido POS", "Factura", "Número FEL", "Producto vendido",
            "Cantidad vendida", "UdM venta", "Receta", "Componente",
            "Cantidad por unidad vendida", "Cantidad de componente", "UdM componente",
        ], [19, 26, 26, 23, 23, 24, 34, 16, 14, 30, 34, 19, 19, 16])
        row = 6
        for sale in sales:
            detail.write_row(row, 0, [
                sale["date"], sale["company"], sale["pos"], sale["order"], sale["invoice"], sale["fel"],
                sale["product"], sale["quantity"], sale["uom"], sale["bom"],
                "", "", "", "",
            ], product)
            detail.write_datetime(row, 0, sale["date"], product_date)
            detail.write_number(row, 7, sale["quantity"], product_number)
            row += 1
            for component in sale["components"]:
                # Keep references on every row for filtering, but count the sale only once.
                detail.write_row(row, 0, [
                    sale["date"], sale["company"], sale["pos"], sale["order"], sale["invoice"], sale["fel"], sale["product"],
                    "", "", sale["bom"], component["product"],
                    component["per_unit"], component["quantity"], component["uom"],
                ])
                detail.write_datetime(row, 0, sale["date"], date)
                detail.write_number(row, 11, component["per_unit"], number)
                detail.write_number(row, 12, component["quantity"], number)
                detail.set_row(row, None, None, {"level": 1})
                row += 1
        detail.outline_settings(True, False, True, False)
        detail.autofilter(5, 0, max(5, row - 1), 13)
        detail.print_area(0, 0, max(5, row - 1), 13)

        summary = prepare_sheet("Resumen componentes", [
            "Compañía", "Referencia", "Componente", "Cantidad neta", "Unidad de medida",
        ], [26, 22, 52, 24, 24])
        row = 6
        for component in components:
            summary.write_row(row, 0, [component["company"], component["reference"], component["product"], component["quantity"], component["uom"]])
            summary.write_number(row, 3, component["quantity"], number)
            row += 1
        if not components:
            summary.merge_range(6, 0, 6, 4, "Las recetas seleccionadas no tienen componentes aplicables.", note)
        summary.autofilter(5, 0, max(5, row - 1), 4)
        summary.print_area(0, 0, max(6, row - 1), 4)
    return output.getvalue()
