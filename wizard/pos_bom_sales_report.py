import base64
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..report.utils import component_quantity, utc_date_bounds
from ..report.xlsx import build_workbook


class PosBomSalesReportWizard(models.TransientModel):
    _name = "pos.bom.sales.report.wizard"
    _description = "Reporte de ventas por recetas"

    config_id = fields.Many2one("pos.config", string="Punto de venta", required=True)
    company_id = fields.Many2one(related="config_id.company_id", readonly=True)
    date_start = fields.Date(
        string="Fecha inicial", required=True,
        default=lambda self: (fields.Date.context_today(self).replace(day=1) - timedelta(days=1)).replace(day=1),
    )
    date_end = fields.Date(
        string="Fecha final", required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1) - timedelta(days=1),
    )
    file_data = fields.Binary(string="Archivo Excel", readonly=True, attachment=False)
    file_name = fields.Char(string="Nombre del archivo", readonly=True)

    @api.constrains("date_start", "date_end")
    def _check_dates(self):
        for wizard in self:
            if wizard.date_start and wizard.date_end and wizard.date_start > wizard.date_end:
                raise ValidationError(_("La fecha inicial no puede ser posterior a la fecha final."))

    def _get_timezone(self):
        return self.env.context.get("tz") or self.env.user.tz or "UTC"

    def _get_sale_lines(self):
        self.ensure_one()
        start, end = utc_date_bounds(self.date_start, self.date_end, self._get_timezone())
        return self.env["pos.order.line"].search([
            ("order_id.config_id", "=", self.config_id.id),
            ("company_id", "=", self.company_id.id),
            ("order_id.state", "in", ["paid", "done", "invoiced"]),
            ("order_id.date_order", ">=", fields.Datetime.to_string(start)),
            ("order_id.date_order", "<", fields.Datetime.to_string(end)),
            ("qty", "!=", 0),
        ]).sorted(lambda line: (line.order_id.date_order, line.order_id.id, line.id))

    def _get_invoice_numbers(self, order):
        invoice = order.account_move
        if not invoice:
            return _("Sin factura"), ""
        # Optional Guatemala fields; the addon does not require a particular localization.
        series = invoice.fac_serie if "fac_serie" in invoice._fields else False
        number = invoice.fac_numero if "fac_numero" in invoice._fields else False
        fel = "-".join(str(value) for value in (series, number) if value)
        return invoice.name or "", fel

    def _prepare_report_data(self, lines):
        self.ensure_one()
        bom_by_product = self.env["mrp.bom"]._bom_find(
            lines.product_id, company_id=self.company_id.id,
        )
        sales = []
        totals = {}
        for line in lines:
            product = line.product_id
            bom = bom_by_product.get(product)
            invoice, fel = self._get_invoice_numbers(line.order_id)
            sale = {
                "date": fields.Datetime.context_timestamp(self, line.order_id.date_order).replace(tzinfo=None),
                "order": line.order_id.name,
                "invoice": invoice,
                "fel": fel,
                "product": line.full_product_name or product.display_name,
                "quantity": line.qty,
                "uom": line.product_uom_id.display_name,
                "bom": bom.display_name if bom else _("Sin receta"),
                "components": [],
            }
            if bom:
                if bom.product_qty <= 0:
                    raise UserError(_("La receta %s debe tener una cantidad base mayor que cero.", bom.display_name))
                one_unit = line.product_uom_id._compute_quantity(1.0, bom.product_uom_id, round=False)
                for component in bom.bom_line_ids:
                    if component._skip_bom_line(product, line.attribute_value_ids):
                        continue
                    per_unit = component_quantity(one_unit, bom.product_qty, component.product_qty)
                    quantity = line.qty * per_unit
                    component_product = component.product_id
                    sale["components"].append({
                        "product": component_product.display_name,
                        "per_unit": per_unit,
                        "quantity": quantity,
                        "uom": component.product_uom_id.display_name,
                    })
                    # A component can occur in grams in one recipe and kg in another.
                    total = totals.setdefault(component_product.id, {
                        "reference": component_product.default_code or "",
                        "product": component_product.display_name,
                        "quantity": 0.0,
                        "uom": component_product.uom_id.display_name,
                    })
                    total["quantity"] += component.product_uom_id._compute_quantity(
                        quantity, component_product.uom_id, round=False,
                    )
            sales.append(sale)
        return sales, sorted(totals.values(), key=lambda item: (item["product"], item["reference"]))

    def action_export_xlsx(self):
        self.ensure_one()
        self.check_access("write")
        if not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo los administradores de Punto de Venta pueden generar este reporte."))
        self.config_id.check_access("read")
        if self.company_id not in self.env.companies:
            raise AccessError(_("El punto de venta debe pertenecer a una compañía habilitada."))
        self._check_dates()
        wizard = self.with_company(self.company_id)
        lines = wizard._get_sale_lines()
        if not lines:
            raise UserError(_("No hay ventas para el punto de venta y el rango de fechas seleccionados."))
        sales, components = wizard._prepare_report_data(lines)
        row_count = 6 + sum(1 + len(sale["components"]) for sale in sales)
        if row_count > 1048576:
            raise UserError(_("El detalle supera el límite de filas de Excel. Seleccione un rango de fechas menor."))
        content = build_workbook({
            "company": wizard.company_id.display_name,
            "pos": wizard.config_id.display_name,
            "date_start": wizard.date_start,
            "date_end": wizard.date_end,
            "timezone": wizard._get_timezone(),
        }, sales, components)
        wizard.write({
            "file_data": base64.b64encode(content),
            "file_name": "ventas_recetas_%s_%s_%s.xlsx" % (wizard.config_id.id, wizard.date_start, wizard.date_end),
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/?model=pos.bom.sales.report.wizard&id=%s&field=file_data&filename_field=file_name&download=true" % wizard.id,
            "target": "download",
        }
