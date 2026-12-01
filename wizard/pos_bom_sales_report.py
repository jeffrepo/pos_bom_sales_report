import base64
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..report.utils import component_quantity, utc_date_bounds
from ..report.xlsx import build_workbook


class PosBomSalesReportWizard(models.TransientModel):
    _name = "pos.bom.sales.report.wizard"
    _description = "Reporte de ventas por recetas"

    config_ids = fields.Many2many(
        "pos.config", string="Puntos de venta", required=True,
        context={"active_test": False},
    )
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
            ("order_id.config_id", "in", self.config_ids.ids),
            ("company_id", "in", self.config_ids.company_id.ids),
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
        bom_by_company_product = {}
        for company, company_lines in lines.grouped("company_id").items():
            boms = self.env["mrp.bom"].with_company(company)._bom_find(
                company_lines.product_id, company_id=company.id,
            )
            bom_by_company_product.update({
                (company.id, product.id): bom for product, bom in boms.items()
            })
        sales = []
        totals = {}
        for line in lines:
            product = line.product_id
            bom = bom_by_company_product.get((line.company_id.id, product.id))
            if not bom:
                continue
            invoice, fel = self._get_invoice_numbers(line.order_id)
            sale = {
                "date": fields.Datetime.context_timestamp(self, line.order_id.date_order).replace(tzinfo=None),
                "company": line.company_id.display_name,
                "pos": line.order_id.config_id.display_name,
                "order": line.order_id.name,
                "invoice": invoice,
                "fel": fel,
                "product": line.full_product_name or product.display_name,
                "quantity": line.qty,
                "uom": line.product_uom_id.display_name,
                "bom": bom.display_name,
                "components": [],
            }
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
                # Combine POS within a company and normalize grams/kg without mixing companies.
                total = totals.setdefault((line.company_id.id, component_product.id), {
                    "company": line.company_id.display_name,
                    "reference": component_product.default_code or "",
                    "product": component_product.display_name,
                    "quantity": 0.0,
                    "uom": component_product.uom_id.display_name,
                })
                total["quantity"] += component.product_uom_id._compute_quantity(
                    quantity, component_product.uom_id, round=False,
                )
            sales.append(sale)
        return sales, sorted(totals.values(), key=lambda item: (item["company"], item["product"], item["reference"]))

    def action_export_xlsx(self):
        self.ensure_one()
        self.check_access("write")
        if not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo los administradores de Punto de Venta pueden generar este reporte."))
        if not self.config_ids:
            raise UserError(_("Seleccione al menos un punto de venta."))
        self.config_ids.check_access("read")
        if self.config_ids.company_id - self.env.companies:
            raise AccessError(_("Los puntos de venta deben pertenecer a compañías habilitadas."))
        self._check_dates()
        lines = self._get_sale_lines()
        sales, components = self._prepare_report_data(lines)
        if not sales:
            raise UserError(_("No hay ventas de productos con receta para los puntos de venta y el rango de fechas seleccionados."))
        row_count = 6 + sum(1 + len(sale["components"]) for sale in sales)
        if row_count > 1048576:
            raise UserError(_("El detalle supera el límite de filas de Excel. Seleccione un rango de fechas menor."))
        content = build_workbook({
            "company": ", ".join(self.config_ids.company_id.mapped("display_name")),
            "pos": ", ".join(self.config_ids.mapped("display_name")),
            "date_start": self.date_start,
            "date_end": self.date_end,
            "timezone": self._get_timezone(),
        }, sales, components)
        self.write({
            "file_data": base64.b64encode(content),
            "file_name": "ventas_recetas_%s_%s.xlsx" % (self.date_start, self.date_end),
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/?model=pos.bom.sales.report.wizard&id=%s&field=file_data&filename_field=file_name&download=true" % self.id,
            "target": "download",
        }
