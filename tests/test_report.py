import base64
from io import BytesIO
from zipfile import ZipFile

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.addons.point_of_sale.tests.common import TestPointOfSaleCommon


@tagged("post_install", "-at_install")
class TestPosBomSalesReport(TestPointOfSaleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.unit = cls.env.ref("uom.product_uom_unit")
        cls.kg = cls.env.ref("uom.product_uom_kgm")
        cls.gram = cls.env.ref("uom.product_uom_gram")
        cls.burger = cls.env["product.product"].create({
            "name": "Hamburguesa", "type": "consu", "available_in_pos": True,
            "uom_id": cls.unit.id, "uom_po_id": cls.unit.id, "taxes_id": [Command.clear()],
        })
        cls.meat = cls.env["product.product"].create({
            "name": "Carne", "type": "consu", "default_code": "CARNE",
            "uom_id": cls.kg.id, "uom_po_id": cls.kg.id,
        })
        cls.bom = cls.env["mrp.bom"].create({
            "product_tmpl_id": cls.burger.product_tmpl_id.id,
            "product_qty": 10, "product_uom_id": cls.unit.id,
            "company_id": cls.env.company.id,
            "bom_line_ids": [Command.create({
                "product_id": cls.meat.id, "product_qty": 1500, "product_uom_id": cls.gram.id,
            })],
        })
        cls.session = cls.env["pos.session"].create({"config_id": cls.pos_config.id})
        cls.wizard = cls.env["pos.bom.sales.report.wizard"].with_context(tz="America/Guatemala").create({
            "config_id": cls.pos_config.id, "date_start": "2026-11-01", "date_end": "2026-11-30",
        })

    def _order(self, product=None, qty=10, date="2026-11-17 18:00:00", state="paid", session=None):
        return self.env["pos.order"].create({
            "session_id": (session or self.session).id,
            "company_id": self.env.company.id,
            "date_order": date, "state": state,
            "amount_tax": 0, "amount_total": 0, "amount_paid": 0, "amount_return": 0,
            "lines": [Command.create({
                "product_id": (product or self.burger).id,
                "qty": qty, "price_unit": 0, "price_subtotal": 0, "price_subtotal_incl": 0,
                "tax_ids": [Command.clear()],
            })],
        })

    def test_batch_quantity_and_summary_uom(self):
        self._order()
        sales, totals = self.wizard._prepare_report_data(self.wizard._get_sale_lines())
        self.assertEqual(sales[0]["quantity"], 10)
        self.assertAlmostEqual(sales[0]["components"][0]["quantity"], 1500)
        self.assertAlmostEqual(sales[0]["components"][0]["per_unit"], 150)
        self.assertAlmostEqual(totals[0]["quantity"], 1.5)
        self.assertEqual(totals[0]["uom"], self.kg.display_name)

    def test_refund_reduces_components(self):
        self._order(qty=10)
        self._order(qty=-2)
        sales, totals = self.wizard._prepare_report_data(self.wizard._get_sale_lines())
        self.assertEqual(sum(s["quantity"] for s in sales), 8)
        self.assertAlmostEqual(totals[0]["quantity"], 1.2)

    def test_no_recipe_and_no_invoice(self):
        self._order(product=self.led_lamp, qty=2)
        sales, totals = self.wizard._prepare_report_data(self.wizard._get_sale_lines())
        self.assertEqual(len(sales), 1)
        self.assertEqual(sales[0]["components"], [])
        self.assertEqual(totals, [])
        self.assertEqual(sales[0]["invoice"], "Sin factura")

    def test_local_dates_and_states(self):
        first = self._order(date="2026-11-01 06:00:00")
        last = self._order(date="2026-12-01 05:59:59", state="done")
        invoiced = self._order(date="2026-11-17 18:00:00", state="invoiced")
        self._order(date="2026-11-01 05:59:59")
        self._order(date="2026-12-01 06:00:00")
        self._order(state="draft")
        self._order(state="cancel")
        self._order(qty=0)
        self.assertEqual(self.wizard._get_sale_lines(), first.lines | invoiced.lines | last.lines)

    def test_other_pos_is_excluded(self):
        config = self.pos_config.copy({"name": "Otro POS"})
        session = self.env["pos.session"].create({"config_id": config.id})
        included = self._order()
        self._order(session=session)
        self.assertEqual(self.wizard._get_sale_lines(), included.lines)

    def test_mixed_component_units_are_normalized(self):
        self.bom.write({"bom_line_ids": [Command.create({
            "product_id": self.meat.id, "product_qty": 0.5, "product_uom_id": self.kg.id,
        })]})
        self._order()
        sales, totals = self.wizard._prepare_report_data(self.wizard._get_sale_lines())
        self.assertEqual(len(sales[0]["components"]), 2)
        self.assertAlmostEqual(totals[0]["quantity"], 2.0)

    def test_bom_base_uom_conversion(self):
        self.bom.write({"product_qty": 1, "product_uom_id": self.env.ref("uom.product_uom_dozen").id})
        self._order(qty=6)
        sales, totals = self.wizard._prepare_report_data(self.wizard._get_sale_lines())
        self.assertAlmostEqual(sales[0]["components"][0]["quantity"], 750)
        self.assertAlmostEqual(totals[0]["quantity"], 0.75)

    def test_empty_and_invalid_period(self):
        with self.assertRaises(UserError):
            self.wizard.action_export_xlsx()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.wizard.date_start = fields.Date.to_date("2026-12-01")

    def test_export_as_pos_manager_without_mrp_group(self):
        manager = new_test_user(self.env, login="bom_report_manager", groups="point_of_sale.group_pos_manager")
        manager.write({"company_id": self.env.company.id, "company_ids": [Command.set(self.env.company.ids)]})
        self.assertFalse(manager.has_group("mrp.group_mrp_user"))
        self._order()
        wizard = self.env["pos.bom.sales.report.wizard"].with_user(manager).with_context(tz="America/Guatemala").create({
            "config_id": self.pos_config.id, "date_start": "2026-11-01", "date_end": "2026-11-30",
        })
        action = wizard.action_export_xlsx()
        self.assertEqual(action["type"], "ir.actions.act_url")
        self.assertIn("download=true", action["url"])
        with ZipFile(BytesIO(base64.b64decode(wizard.file_data))) as archive:
            self.assertIn("xl/worksheets/sheet2.xml", archive.namelist())

    def test_pos_cashier_cannot_create_report(self):
        cashier = new_test_user(self.env, login="bom_report_cashier", groups="point_of_sale.group_pos_user")
        with self.assertRaises(AccessError):
            self.env["pos.bom.sales.report.wizard"].with_user(cashier).create({
                "config_id": self.pos_config.id, "date_start": "2026-11-01", "date_end": "2026-11-30",
            })
