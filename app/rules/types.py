from dataclasses import dataclass, field
from datetime import date
from uuid import UUID


@dataclass
class LineView:
    description: str
    hs_code: str
    quantity: float
    unit_price: float = 0
    line_total: float = 0


@dataclass
class EventView:
    event_type: str
    location: str = ""
    event_time: str = ""


@dataclass
class ShipmentView:
    id: UUID
    reference_no: str
    supplier_name: str
    carrier: str
    destination_port: str
    expected_arrival_date: date | None
    agreed_currency: str
    invoice_lines: list[LineView] = field(default_factory=list)
    packing_lines: list[LineView] = field(default_factory=list)
    invoice_total: float | None = None
    invoice_currency: str | None = None
    invoice_no: str | None = None
    invoice_sha256: str = ""
    gross_weight_kg: float | None = None
    net_weight_kg: float | None = None
    has_invoice: bool = False
    has_packing: bool = False
    events: list[EventView] = field(default_factory=list)
    shipper_name: str = ""
    consignee_name: str = ""
    origin_port: str = ""
    bl_number: str = ""
    vessel_name: str = ""
    voyage_no: str = ""


@dataclass
class Finding:
    shipment_id: UUID
    rule_code: str
    severity: str
    evidence: dict


@dataclass
class RuleContext:
    settings: dict[str, str]
    today: date
    views: list[ShipmentView]

    def num(self, key: str, default: float) -> float:
        try:
            return float(self.settings.get(key, default))
        except (TypeError, ValueError):
            return float(default)

    def text(self, key: str, default: str) -> str:
        return str(self.settings.get(key, default))
