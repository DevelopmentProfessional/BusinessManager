# ============================================================
# FILE: products.py
#
# PURPOSE:
#   Product-focused endpoints, including bulk import for inventory products.
# ============================================================

from typing import List, Optional, Any, Dict
import math

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, SQLModel, select

from database import get_session
from models import (
    INVENTORY_PURCHASE_UNIT_BUILT_INS, Inventory, InventoryPurchaseUnit, User,
    AssetUnit, ASSET_UNIT_STATES,
    DescriptiveFeature, FeatureOption, InventoryFeature, InventoryFeatureOptionData,
)
from routers.auth import get_current_user, require_page_permission
from inventory_costing import create_opening_stock_layer

router = APIRouter()


class BulkFeatureOptionIn(SQLModel):
    name: str


class BulkFeatureIn(SQLModel):
    name: str
    options: List[str] = []


class BulkProductIn(SQLModel):
    name: str
    sku: Optional[str] = None
    price: float = 0
    quantity: float = 0
    min_stock_level: Optional[float] = 10
    type: str = "product"
    category: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    cost: Optional[float] = None
    purchase_unit: str = "unit"
    units_per_purchase_unit: float = 1
    # New: asset unit count — only used when type == "asset"
    asset_unit_count: Optional[int] = None
    # New: feature definitions — list of {name, options: [str]}
    features: Optional[List[BulkFeatureIn]] = None


class BulkImportRequest(SQLModel):
    products: List[BulkProductIn]


class BulkImportResponse(SQLModel):
    imported_count: int
    skipped_count: int
    errors: List[str]


def _normalize_import_name(value: str) -> str:
    return " ".join(str(value or "").split()).casefold()


def _merge_bulk_features(features: Optional[List[BulkFeatureIn]]) -> List[BulkFeatureIn]:
    merged: Dict[str, BulkFeatureIn] = {}
    option_names: Dict[str, set[str]] = {}
    for feature in features or []:
        name = (feature.name or "").strip()
        key = _normalize_import_name(name)
        if not key:
            continue
        if key not in merged:
            merged[key] = BulkFeatureIn(name=name, options=[])
            option_names[key] = set()
        for option in feature.options or []:
            option_name = (option or "").strip()
            option_key = _normalize_import_name(option_name)
            if option_key and option_key not in option_names[key]:
                merged[key].options.append(option_name)
                option_names[key].add(option_key)
    return list(merged.values())


def _ensure_inventory_write_permission(current_user: User, session: Session) -> None:
    require_page_permission(current_user, session, "inventory", "write")


@router.post("/products/bulk-import", response_model=BulkImportResponse)
def bulk_import_products(
    payload: BulkImportRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    _ensure_inventory_write_permission(current_user, session)

    products = payload.products or []
    if not products:
        raise HTTPException(status_code=400, detail="No products supplied for bulk import.")

    if len(products) > 2500:
        raise HTTPException(status_code=413, detail="Too many rows. Maximum is 2500 per import.")

    normalized_existing_skus = set(
        sku.strip().lower()
        for sku in session.exec(
            select(Inventory.sku).where(
                Inventory.company_id == current_user.company_id,
                Inventory.sku.is_not(None),
            )
        ).all()
        if sku and str(sku).strip()
    )

    seen_skus = set()
    errors: List[str] = []
    imported_count = 0
    skipped_count = 0
    features_by_name = {}
    for feature in session.exec(
        select(DescriptiveFeature).where(DescriptiveFeature.company_id == current_user.company_id)
    ).all():
        features_by_name.setdefault(_normalize_import_name(feature.name), feature)
    purchase_units_by_name = {
        _normalize_import_name(unit.name): unit
        for unit in session.exec(
            select(InventoryPurchaseUnit).where(
                InventoryPurchaseUnit.company_id == current_user.company_id
            )
        ).all()
    }
    built_in_purchase_units = {unit: unit for unit in INVENTORY_PURCHASE_UNIT_BUILT_INS}

    for idx, product in enumerate(products, start=1):
        name = (product.name or "").strip()
        if not name:
            errors.append(f"Row {idx}: Name is required.")
            skipped_count += 1
            continue

        if product.price is not None and product.price < 0:
            errors.append(f"Row {idx}: Price cannot be negative.")
            skipped_count += 1
            continue

        if product.quantity is not None and product.quantity < 0:
            errors.append(f"Row {idx}: Quantity cannot be negative.")
            skipped_count += 1
            continue

        if product.min_stock_level is not None and product.min_stock_level < 0:
            errors.append(f"Row {idx}: Min stock level cannot be negative.")
            skipped_count += 1
            continue
        if product.cost is not None and product.cost < 0:
            errors.append(f"Row {idx}: Cost cannot be negative.")
            skipped_count += 1
            continue
        purchase_unit = str(product.purchase_unit or "unit").strip()
        units_per_purchase_unit = float(product.units_per_purchase_unit)
        if not purchase_unit or len(purchase_unit) > 80:
            errors.append(f"Row {idx}: Purchase unit is required and must be 80 characters or fewer.")
            skipped_count += 1
            continue
        if (
            not math.isfinite(units_per_purchase_unit)
            or units_per_purchase_unit < 1
            or not units_per_purchase_unit.is_integer()
        ):
            errors.append(f"Row {idx}: Units per purchase unit must be a positive whole number.")
            skipped_count += 1
            continue
        purchase_unit = built_in_purchase_units.get(purchase_unit.casefold(), purchase_unit)

        sku_value = (product.sku or "").strip()
        normalized_sku = sku_value.lower()
        if normalized_sku:
            if normalized_sku in seen_skus:
                errors.append(f"Row {idx}: Duplicate SKU in request ({sku_value}).")
                skipped_count += 1
                continue
            if normalized_sku in normalized_existing_skus:
                errors.append(f"Row {idx}: SKU already exists ({sku_value}).")
                skipped_count += 1
                continue
            seen_skus.add(normalized_sku)

        item_type = (product.type or "product").strip().lower()
        if item_type not in {"product", "resource", "asset", "location", "item", "bundle", "mix"}:
            item_type = "product"
        if item_type != "resource" and (
            not float(product.quantity or 0).is_integer()
            or (
                product.min_stock_level is not None
                and not float(product.min_stock_level).is_integer()
            )
        ):
            errors.append(f"Row {idx}: Only resource stock quantities and thresholds may be fractional.")
            skipped_count += 1
            continue

        item = Inventory(
            name=name,
            sku=sku_value or None,
            price=float(product.price or 0),
            quantity=float(product.quantity or 0),
            min_stock_level=(
                float(product.min_stock_level)
                if product.min_stock_level is not None
                else None
            ),
            type=item_type,
            category=(product.category or "").strip() or None,
            description=(product.description or "").strip() or None,
            location=(product.location or "").strip() or None,
            cost=product.cost,
            purchase_unit=purchase_unit,
            units_per_purchase_unit=int(units_per_purchase_unit),
            company_id=current_user.company_id,
        )

        purchase_unit_key = _normalize_import_name(purchase_unit)
        if (
            purchase_unit_key not in built_in_purchase_units
            and purchase_unit_key not in purchase_units_by_name
        ):
            unit = InventoryPurchaseUnit(
                name=purchase_unit,
                company_id=current_user.company_id,
            )
            session.add(unit)
            purchase_units_by_name[purchase_unit_key] = unit

        session.add(item)
        session.flush()  # get item.id before creating child records

        # ── Asset units ──────────────────────────────────────────────────────
        if item_type == "asset":
            unit_count = int(product.asset_unit_count or 1)
            unit_count = max(1, min(unit_count, 500))  # clamp to [1, 500]
            for u in range(unit_count):
                session.add(AssetUnit(
                    inventory_id=item.id,
                    label=f"Unit {u + 1}",
                    state="available",
                    company_id=current_user.company_id,
                ))
            # Sync quantity to actual unit count
            item.quantity = unit_count
            session.add(item)

        # ── Descriptive features ─────────────────────────────────────────────
        raw_features = _merge_bulk_features(product.features)
        for feat_in in raw_features:
            feat_name = (feat_in.name or "").strip()
            if not feat_name:
                continue

            feature_key = _normalize_import_name(feat_name)
            feature = features_by_name.get(feature_key)
            if feature is None:
                feature = DescriptiveFeature(
                    name=feat_name,
                    company_id=current_user.company_id,
                )
                session.add(feature)
                session.flush()
                features_by_name[feature_key] = feature

            # Link the feature to this inventory item (skip if already linked)
            existing_link = session.exec(
                select(InventoryFeature).where(
                    InventoryFeature.inventory_id == item.id,
                    InventoryFeature.feature_id == feature.id,
                )
            ).first()
            if existing_link is None:
                session.add(InventoryFeature(
                    inventory_id=item.id,
                    feature_id=feature.id,
                    affects_price=False,
                    company_id=current_user.company_id,
                ))

            # Get-or-create each option and add per-item data rows
            options_by_name = {
                _normalize_import_name(option.name): option
                for option in session.exec(
                    select(FeatureOption).where(FeatureOption.feature_id == feature.id)
                ).all()
            }
            for opt_name in feat_in.options or []:
                opt_name = opt_name.strip()
                option_key = _normalize_import_name(opt_name)
                if not option_key:
                    continue

                option = options_by_name.get(option_key)
                if option is None:
                    option = FeatureOption(
                        feature_id=feature.id,
                        name=opt_name,
                        company_id=current_user.company_id,
                    )
                    session.add(option)
                    session.flush()
                    options_by_name[option_key] = option

                # Create per-item option data (enabled by default)
                existing_data = session.exec(
                    select(InventoryFeatureOptionData).where(
                        InventoryFeatureOptionData.inventory_id == item.id,
                        InventoryFeatureOptionData.feature_id == feature.id,
                        InventoryFeatureOptionData.option_id == option.id,
                    )
                ).first()
                if existing_data is None:
                    session.add(InventoryFeatureOptionData(
                        inventory_id=item.id,
                        feature_id=feature.id,
                        option_id=option.id,
                        is_enabled=True,
                        quantity=0,
                        company_id=current_user.company_id,
                    ))

        create_opening_stock_layer(session, item)
        imported_count += 1

    if imported_count > 0:
        session.commit()

    return BulkImportResponse(
        imported_count=imported_count,
        skipped_count=skipped_count,
        errors=errors,
    )
