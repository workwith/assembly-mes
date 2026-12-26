"""One immutable document for every inventory mutation."""
from decimal import Decimal

from app.modules.audit.service import log_event
from app.modules.identity.models import User
from app.modules.identity.security import Db, fail
from .models import SpareStock, StockCatalog, StockDocument, StockLine


def append_document(db: Db, actor: User, changes: list[tuple[SpareStock, Decimal]], *,
                    kind: str, reason: str, reference: str = "", note: str = "",
                    request_key: str | None = None, fingerprint: str | None = None) -> StockDocument:
    document = StockDocument(kind=kind, reason=reason, reference=reference, note=note,
                             operator_id=actor.id, operator_name=actor.display_name,
                             request_key=request_key, fingerprint=fingerprint)
    db.add(document)
    db.flush()
    for stock, delta in changes:
        catalog = db.get(StockCatalog, stock.catalog_id) if stock.catalog_id else None
        location = " / ".join(value + suffix for value, suffix in (
            (stock.rack, "架"), (stock.level, "层"), (stock.slot, "号")) if value)
        db.add(StockLine(document_id=document.id, stock_id=stock.id, delta=delta, balance=stock.quantity,
                         name=stock.name, specification=stock.specification, location=location,
                         code=catalog.code if catalog else "", unit=catalog.unit if catalog else "件"))
    log_event(db, actor.id, "warehouse.document", "stock_document", document.id, kind=kind,
              reason=reason, lines=len(changes))
    db.flush()
    return document


def validate_balance(amount: Decimal) -> None:
    if amount < 0:
        fail(409, "STOCK_INSUFFICIENT")
    if amount >= Decimal("1000000000000"):
        fail(422, "STOCK_OVERFLOW")
