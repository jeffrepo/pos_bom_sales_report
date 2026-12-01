"""Report helpers that also run without an Odoo server."""

from datetime import datetime, time, timedelta

import pytz


def utc_date_bounds(date_start, date_end, timezone):
    """Inclusive local dates, expressed as a half-open naive UTC interval."""
    if date_start > date_end:
        raise ValueError("La fecha inicial no puede ser posterior a la fecha final.")
    zone = pytz.timezone(timezone)
    start = zone.localize(datetime.combine(date_start, time.min))
    end = zone.localize(datetime.combine(date_end + timedelta(days=1), time.min))
    return (
        start.astimezone(pytz.UTC).replace(tzinfo=None),
        end.astimezone(pytz.UTC).replace(tzinfo=None),
    )


def component_quantity(sold_quantity_in_bom_uom, bom_quantity, line_quantity):
    """Keep fractional quantities and the sign of POS refunds."""
    if bom_quantity <= 0:
        raise ValueError("La cantidad base de la receta debe ser mayor que cero.")
    return sold_quantity_in_bom_uom / bom_quantity * line_quantity
