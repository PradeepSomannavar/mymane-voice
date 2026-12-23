"""M2 Deliverable 2: Property editor, CSV/Excel import, and document knowledge base APIs."""

from __future__ import annotations

import csv
import io
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from apps.api.onboarding import (
    AdminEmployee,
    CurrentEmployee,
    DbDep,
    NowDep,
    _as_utc,
    _record_audit,
)
from packages.database.models import KnowledgeDocument, Property
from packages.database.normalize import (
    PropertyKind,
    TransactionKind,
    normalize_locality,
    normalize_property_type,
)

ListingStatus = Literal["active", "withdrawn"]
KnowledgeCategory = Literal["policy", "faq", "brochure"]

MAX_IMPORT_BYTES = 5 * 1024 * 1024  # 5 MB limit for CSV/XLSX imports


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PropertyCreate(StrictModel):
    reference: str = Field(min_length=1, max_length=64)
    transaction: TransactionKind
    property_type: PropertyKind
    locality: str = Field(min_length=1, max_length=120)
    price_inr: int = Field(gt=0)
    status: ListingStatus = "active"
    bedrooms: int | None = Field(default=None, ge=1, le=20)
    area_sqft: int | None = Field(default=None, ge=50, le=1000000)
    dimensions: str | None = Field(default=None, max_length=64)
    parking: str | None = Field(default=None, max_length=64)
    lift: bool | None = None
    deposit_inr: int | None = Field(default=None, ge=0)
    notes: str = Field(default="", max_length=2000)


class PropertyUpdate(StrictModel):
    transaction: TransactionKind | None = None
    property_type: PropertyKind | None = None
    locality: str | None = Field(default=None, min_length=1, max_length=120)
    price_inr: int | None = Field(default=None, gt=0)
    status: ListingStatus | None = None
    bedrooms: int | None = Field(default=None, ge=1, le=20)
    area_sqft: int | None = Field(default=None, ge=50, le=1000000)
    dimensions: str | None = Field(default=None, max_length=64)
    parking: str | None = Field(default=None, max_length=64)
    lift: bool | None = None
    deposit_inr: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=2000)


class KnowledgeCreate(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    category: KnowledgeCategory = "faq"
    content: str = Field(min_length=1, max_length=20000)
    active: bool = True


class KnowledgeUpdate(StrictModel):
    category: KnowledgeCategory | None = None
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    active: bool | None = None


def _property_view(row: Property) -> dict[str, Any]:
    updated = _as_utc(row.updated_at).isoformat()
    return {
        "id": row.id,
        "reference": row.reference,
        "transaction": row.transaction,
        "propertyType": row.property_type,
        "locality": row.locality,
        "bedrooms": row.bedrooms,
        "priceInr": row.price_inr,
        "status": row.status,
        "areaSqft": row.area_sqft,
        "dimensions": row.dimensions,
        "parking": row.parking,
        "lift": row.lift,
        "depositInr": row.deposit_inr,
        "notes": row.notes,
        "updatedAt": updated,
        "citation": {
            "kind": "listing",
            "reference": row.reference,
            "updatedAt": updated,
        },
    }


def _knowledge_view(doc: KnowledgeDocument) -> dict[str, Any]:
    updated = _as_utc(doc.updated_at).isoformat()
    return {
        "id": doc.id,
        "title": doc.title,
        "category": doc.category,
        "content": doc.content,
        "active": doc.active,
        "updatedAt": updated,
        "citation": {
            "kind": "knowledge",
            "id": doc.id,
            "title": doc.title,
            "category": doc.category,
            "updatedAt": updated,
        },
    }


def _parse_optional_int(raw: Any, field_name: str, *, allow_zero: bool = False) -> int | None:
    if raw is None:
        return None
    text = str(raw).strip().replace(",", "")
    if not text:
        return None
    try:
        value = int(float(text))
    except ValueError as exc:
        raise ValueError(f"Invalid integer for {field_name}") from exc
    if value < 0 or (not allow_zero and value == 0):
        raise ValueError(f"{field_name} must be positive")
    return value


def _parse_optional_bool(raw: Any) -> bool | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().casefold()
    if not text:
        return None
    if text in ("true", "yes", "1", "y"):
        return True
    if text in ("false", "no", "0", "n"):
        return False
    raise ValueError(f"Invalid boolean value: {raw}")


def _read_import_rows(filename: str, data: bytes) -> list[tuple[int, dict[str, Any]]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "CSV file must be UTF-8 encoded.") from exc
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise HTTPException(400, "CSV file is missing a header row.")
        return [
            (idx, {str(k).strip().casefold(): v for k, v in row.items() if k is not None})
            for idx, row in enumerate(reader, start=2)
        ]
    if lower.endswith(".xlsx"):
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:
            raise HTTPException(400, "Invalid Excel (.xlsx) workbook.") from exc
        try:
            sheet = wb.active
            if sheet is None:
                raise HTTPException(400, "Excel workbook has no active sheet.")
            rows_iter = sheet.iter_rows(values_only=True)
            header_raw = next(rows_iter, None)
            if not header_raw:
                raise HTTPException(400, "Excel sheet is missing a header row.")
            headers = [
                str(cell).strip().casefold() if cell is not None else "" for cell in header_raw
            ]
            parsed: list[tuple[int, dict[str, Any]]] = []
            for idx, values in enumerate(rows_iter, start=2):
                if all(v is None or str(v).strip() == "" for v in values):
                    continue
                parsed.append(
                    (
                        idx,
                        {
                            headers[i]: values[i]
                            for i in range(min(len(headers), len(values)))
                            if headers[i]
                        },
                    )
                )
            return parsed
        finally:
            wb.close()
    raise HTTPException(400, "Unsupported file format. Upload a .csv or .xlsx file.")


def _validate_import_row(raw: dict[str, Any]) -> PropertyCreate:
    ref = str(raw.get("reference") or "").strip().upper()
    if not ref:
        raise ValueError("Missing reference")
    tx = str(raw.get("transaction") or "").strip().casefold()
    if tx not in ("rent", "buy", "lease"):
        raise ValueError(f"Unsupported transaction '{tx}' (expected rent, buy, or lease)")
    ptype_raw = str(raw.get("property_type") or "").strip()
    ptype = normalize_property_type(ptype_raw)
    if ptype is None:
        raise ValueError(f"Unsupported property_type '{ptype_raw}'")
    locality = str(raw.get("locality") or "").strip()
    if not locality:
        raise ValueError("Missing locality")
    price = _parse_optional_int(raw.get("price_inr"), "price_inr")
    if price is None:
        raise ValueError("Missing price_inr")
    status_raw = str(raw.get("status") or "active").strip().casefold()
    if status_raw not in ("active", "withdrawn"):
        raise ValueError(f"Unsupported status '{status_raw}' (expected active or withdrawn)")
    return PropertyCreate(
        reference=ref,
        transaction=tx,  # type: ignore[arg-type]
        property_type=ptype,
        locality=locality,
        price_inr=price,
        status=status_raw,  # type: ignore[arg-type]
        bedrooms=_parse_optional_int(raw.get("bedrooms"), "bedrooms"),
        area_sqft=_parse_optional_int(raw.get("area_sqft"), "area_sqft"),
        dimensions=str(raw.get("dimensions") or "").strip() or None,
        parking=str(raw.get("parking") or "").strip() or None,
        lift=_parse_optional_bool(raw.get("lift")),
        deposit_inr=_parse_optional_int(raw.get("deposit_inr"), "deposit_inr", allow_zero=True),
        notes=str(raw.get("notes") or "").strip(),
    )


router = APIRouter()


@router.get("/api/properties")
def list_properties(
    _employee: CurrentEmployee,
    db: DbDep,
    transaction: TransactionKind | None = None,
    locality: str | None = None,
    property_type: str | None = None,
    bedrooms: int | None = None,
    max_price_inr: int | None = None,
    include_withdrawn: bool = Query(default=False),
) -> dict[str, Any]:
    stmt = select(Property)
    if not include_withdrawn:
        stmt = stmt.where(Property.status == "active")
    if transaction is not None:
        stmt = stmt.where(Property.transaction == transaction)
    if locality:
        stmt = stmt.where(Property.locality_normalized == normalize_locality(locality))
    if property_type:
        normalized_type = normalize_property_type(property_type)
        if normalized_type:
            stmt = stmt.where(Property.property_type == normalized_type)
    if bedrooms is not None and bedrooms > 0:
        stmt = stmt.where(Property.bedrooms == bedrooms)
    if max_price_inr is not None and max_price_inr > 0:
        stmt = stmt.where(Property.price_inr <= max_price_inr)
    rows = db.scalars(stmt.order_by(Property.reference.asc())).all()
    return {"properties": [_property_view(row) for row in rows]}


@router.post("/api/properties", status_code=201)
def create_property(
    body: PropertyCreate,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    ref = body.reference.upper()
    if db.scalar(select(Property).where(Property.reference == ref)) is not None:
        raise HTTPException(409, f"Property reference '{ref}' already exists.")
    row = Property(
        reference=ref,
        transaction=body.transaction,
        property_type=body.property_type,
        locality=body.locality,
        locality_normalized=normalize_locality(body.locality),
        bedrooms=body.bedrooms,
        price_inr=body.price_inr,
        status=body.status,
        area_sqft=body.area_sqft,
        dimensions=body.dimensions,
        parking=body.parking,
        lift=body.lift,
        deposit_inr=body.deposit_inr,
        notes=body.notes,
        updated_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    _record_audit(
        db,
        "property.created",
        actor_id=actor.id,
        detail={"reference": ref, "transaction": body.transaction, "status": body.status},
    )
    db.commit()
    db.refresh(row)
    return {"property": _property_view(row)}


@router.patch("/api/properties/{property_id}")
def update_property(
    property_id: str,
    body: PropertyUpdate,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    row = db.get(Property, property_id)
    if row is None:
        raise HTTPException(404, "Property not found.")
    updates = body.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(row, field, value)
    if "locality" in updates and updates["locality"] is not None:
        row.locality_normalized = normalize_locality(updates["locality"])
    row.updated_by_id = actor.id
    row.updated_at = now
    _record_audit(
        db,
        "property.updated",
        actor_id=actor.id,
        detail={"reference": row.reference, "fields": sorted(updates.keys())},
    )
    db.commit()
    db.refresh(row)
    return {"property": _property_view(row)}


@router.post("/api/properties/import")
async def import_properties(
    file: Annotated[UploadFile, File(...)],
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    data = await file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "Import file exceeds 5 MB limit.")
    rows = _read_import_rows(file.filename or "upload.csv", data)
    existing_refs = set(db.scalars(select(Property.reference)).all())
    seen_in_file: set[str] = set()

    imported: list[str] = []
    skipped_duplicates: list[dict[str, Any]] = []
    invalid_rows: list[dict[str, Any]] = []

    for line_no, raw in rows:
        try:
            item = _validate_import_row(raw)
        except ValueError as exc:
            invalid_rows.append(
                {
                    "row": line_no,
                    "reference": str(raw.get("reference") or "").strip(),
                    "reason": str(exc),
                }
            )
            continue
        if item.reference in existing_refs or item.reference in seen_in_file:
            skipped_duplicates.append({"row": line_no, "reference": item.reference})
            continue
        seen_in_file.add(item.reference)
        db.add(
            Property(
                reference=item.reference,
                transaction=item.transaction,
                property_type=item.property_type,
                locality=item.locality,
                locality_normalized=normalize_locality(item.locality),
                bedrooms=item.bedrooms,
                price_inr=item.price_inr,
                status=item.status,
                area_sqft=item.area_sqft,
                dimensions=item.dimensions,
                parking=item.parking,
                lift=item.lift,
                deposit_inr=item.deposit_inr,
                notes=item.notes,
                updated_by_id=actor.id,
                created_at=now,
                updated_at=now,
            )
        )
        imported.append(item.reference)

    _record_audit(
        db,
        "properties.imported",
        actor_id=actor.id,
        detail={
            "imported": len(imported),
            "duplicates": len(skipped_duplicates),
            "invalid": len(invalid_rows),
        },
    )
    db.commit()
    return {
        "imported": imported,
        "importedCount": len(imported),
        "skippedDuplicates": skipped_duplicates,
        "invalidRows": invalid_rows,
    }


@router.get("/api/knowledge")
def list_knowledge(
    _employee: CurrentEmployee,
    db: DbDep,
    q: str | None = None,
    include_inactive: bool = Query(default=False),
) -> dict[str, Any]:
    stmt = select(KnowledgeDocument)
    if not include_inactive:
        stmt = stmt.where(KnowledgeDocument.active.is_(True))
    docs = db.scalars(stmt.order_by(KnowledgeDocument.title.asc())).all()
    if q and q.strip():
        terms = [t for t in q.casefold().split() if t]
        docs = [
            doc
            for doc in docs
            if any(term in doc.title.casefold() or term in doc.content.casefold() for term in terms)
        ]
    return {"documents": [_knowledge_view(doc) for doc in docs]}


@router.post("/api/knowledge", status_code=201)
def create_knowledge(
    body: KnowledgeCreate,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    if (
        db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.title == body.title))
        is not None
    ):
        raise HTTPException(409, f"Knowledge document '{body.title}' already exists.")
    doc = KnowledgeDocument(
        title=body.title,
        category=body.category,
        content=body.content,
        active=body.active,
        updated_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(doc)
    db.flush()
    _record_audit(
        db,
        "knowledge.created",
        actor_id=actor.id,
        detail={"documentId": doc.id, "category": doc.category},
    )
    db.commit()
    db.refresh(doc)
    return {"document": _knowledge_view(doc)}


@router.patch("/api/knowledge/{doc_id}")
def update_knowledge(
    doc_id: str,
    body: KnowledgeUpdate,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(404, "Knowledge document not found.")
    updates = body.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(doc, field, value)
    doc.updated_by_id = actor.id
    doc.updated_at = now
    _record_audit(
        db,
        "knowledge.updated",
        actor_id=actor.id,
        detail={"documentId": doc.id, "fields": sorted(updates.keys())},
    )
    db.commit()
    db.refresh(doc)
    return {"document": _knowledge_view(doc)}
