"""Run directly: python3 tests/test_standalone.py (no Odoo/database required)."""

from copy import deepcopy
from datetime import date, datetime, timedelta
import importlib.util
from io import BytesIO
from pathlib import Path
import unittest

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


utils = load_module("report_utils", ROOT / "report" / "utils.py")
xlsx = load_module("report_xlsx", ROOT / "report" / "xlsx.py")


def sample_workbook(product="Hamburguesa", component="Carne", with_components=True, multiple_pos=False):
    metadata = {
        "company": "Empresa de prueba", "pos": "Restaurante",
        "date_start": date(2026, 11, 1), "date_end": date(2026, 11, 30),
        "timezone": "America/Guatemala",
    }
    sales = [{
        "date": datetime(2026, 11, 17, 12), "company": metadata["company"], "pos": metadata["pos"],
        "order": "POS/001", "invoice": "INV/001",
        "fel": "SERIE-123", "product": product, "quantity": 10, "uom": "Unidades",
        "bom": "Receta Hamburguesa",
        "components": [{"product": component, "per_unit": 150, "quantity": 1500, "uom": "g"}] if with_components else [],
    }]
    totals = [{"company": metadata["company"], "reference": "CARNE", "product": component, "quantity": 1.5, "uom": "kg"}] if with_components else []
    if multiple_pos:
        metadata["pos"] += ", Piscina"
        second = deepcopy(sales[0])
        second.update({"pos": "Piscina", "order": "POS/002", "invoice": "INV/002", "quantity": 3})
        if with_components:
            second["components"][0]["quantity"] = 450
            totals[0]["quantity"] = 1.95
        sales.append(second)
    return xlsx.build_workbook(metadata, sales, totals)


class TestReportCalculations(unittest.TestCase):
    def test_guatemala_inclusive_dates(self):
        start, end = utils.utc_date_bounds(date(2026, 11, 1), date(2026, 11, 30), "America/Guatemala")
        self.assertEqual(start, datetime(2026, 11, 1, 6))
        self.assertEqual(end, datetime(2026, 12, 1, 6))
        self.assertLess(datetime(2026, 12, 1, 5, 59, 59), end)

    def test_daylight_saving_day_is_not_always_24_hours(self):
        start, end = utils.utc_date_bounds(date(2026, 3, 8), date(2026, 3, 8), "America/New_York")
        self.assertEqual(end - start, timedelta(hours=23))

    def test_leap_day(self):
        start, end = utils.utc_date_bounds(date(2024, 2, 29), date(2024, 2, 29), "UTC")
        self.assertEqual(end, datetime(2024, 3, 1))
        self.assertEqual(end - start, timedelta(days=1))

    def test_reject_inverted_dates(self):
        with self.assertRaises(ValueError):
            utils.utc_date_bounds(date(2026, 12, 1), date(2026, 11, 30), "UTC")

    def test_batch_recipe(self):
        self.assertEqual(utils.component_quantity(10, 10, 1500), 1500)
        self.assertEqual(utils.component_quantity(1, 10, 1500), 150)

    def test_fractional_sales_and_refunds(self):
        self.assertEqual(utils.component_quantity(0.5, 10, 1500), 75)
        self.assertEqual(utils.component_quantity(-2, 10, 1500), -300)
        self.assertEqual(utils.component_quantity(10, 10, 0), 0)

    def test_invalid_recipe_base(self):
        for quantity in (0, -1):
            with self.assertRaises(ValueError):
                utils.component_quantity(10, quantity, 1500)


class TestReportExcel(unittest.TestCase):
    def test_detail_and_summary_quantities(self):
        book = load_workbook(BytesIO(sample_workbook()))
        self.assertEqual(book.sheetnames, ["Detalle", "Resumen componentes"])
        detail = book["Detalle"]
        self.assertEqual(detail["H7"].value, 10)
        self.assertIsNone(detail["H8"].value)
        self.assertEqual(detail["L8"].value, 150)
        self.assertEqual(detail["M8"].value, 1500)
        self.assertEqual(detail["N8"].value, "g")
        self.assertEqual(book["Resumen componentes"]["D7"].value, 1.5)
        self.assertEqual(book["Resumen componentes"]["E7"].value, "kg")
        self.assertEqual(detail["A7"].value, datetime(2026, 11, 17, 12))
        self.assertEqual(detail["E8"].value, "INV/001")
        self.assertEqual(detail["F8"].value, "SERIE-123")

    def test_excel_text_is_never_executable(self):
        book = load_workbook(BytesIO(sample_workbook(product='=HYPERLINK("https://example.com")', component="https://example.com")))
        self.assertEqual(book["Detalle"]["G7"].data_type, "s")
        self.assertEqual(book["Detalle"]["G8"].data_type, "s")
        self.assertIsNone(book["Detalle"]["K8"].hyperlink)

    def test_recipe_without_applicable_components(self):
        book = load_workbook(BytesIO(sample_workbook(with_components=False)))
        self.assertEqual(book["Detalle"]["H7"].value, 10)
        self.assertEqual(book["Detalle"]["J7"].value, "Receta Hamburguesa")
        self.assertIn("no tienen componentes aplicables", book["Resumen componentes"]["A7"].value)

    def test_multiple_pos_are_identified_on_every_row(self):
        book = load_workbook(BytesIO(sample_workbook(multiple_pos=True)))
        detail = book["Detalle"]
        self.assertEqual([detail.cell(row, 3).value for row in range(7, 11)],
                         ["Restaurante", "Restaurante", "Piscina", "Piscina"])
        self.assertEqual(detail["B7"].value, "Empresa de prueba")
        self.assertEqual(detail["H9"].value, 3)
        self.assertEqual(detail["M10"].value, 450)
        self.assertIn("Restaurante, Piscina", detail["A2"].value)
        self.assertEqual(book["Resumen componentes"]["D7"].value, 1.95)

    def test_readable_layout_and_scope_note(self):
        book = load_workbook(BytesIO(sample_workbook()))
        self.assertEqual(book["Detalle"].freeze_panes, "A7")
        self.assertEqual(book["Detalle"].auto_filter.ref, "A6:N8")
        self.assertEqual(book["Detalle"].row_dimensions[8].outlineLevel, 1)
        self.assertIn("vigente al exportar", book["Detalle"]["A4"].value)
        self.assertIn("America/Guatemala", book["Detalle"]["A3"].value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
