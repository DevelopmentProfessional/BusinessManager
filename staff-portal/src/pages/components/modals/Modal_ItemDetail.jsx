/*
 * ============================================================
 * FILE: Modal_Detail_Item.jsx
 *
 * PURPOSE:
 *   Standard modal for viewing or editing an inventory item, operating
 *   in two modes: "sales" (display + add-to-cart) and "inventory" (full
 *   edit form with image management, barcode scanning, and stock tracking).
 *
 * FUNCTIONAL PARTS:
 *   [1] State Initialisation — Form data, image list, scanner/camera state, edit mode flags
 *   [2] Data Loaders — loadImages (fetches InventoryImage records), location cache read
 *   [3] Form & SKU Handlers — handleChange, isDuplicateSku, handleBarcodeDetected
 *   [4] Image Management Handlers — add URL, capture photo, delete image, edit image URL
 *   [5] Cart & Inventory Action Handlers — handleAddToCart, handleUpdateInventory, handleDelete
 *   [6] Derived Display Helpers — getTypeIcon, isLowStock, renderImage (with nav arrows)
 *   [7] Sales Mode Header — Full-width image with stock badge and multi-image navigation
 *   [8] Inventory Mode Header — Compact "Edit Item" title bar
 *   [9] Sales Mode Content — Name, price, description, quantity selector, add-to-cart button
 *   [10] Inventory Mode Form — Image panel + stock fields side-by-side, photo strip,
 *        full-width form fields (name, type, SKU with scanner, location, description)
 *   [11] Fixed Footer — Delete / Cancel / Save actions (inventory mode only)
 *   [12] Sub-modal Mounts — Barcode scanner modal and camera widget
 *
 * CHANGE LOG — all modifications to this file must be recorded here:
 *   Format : YYYY-MM-DD | Author | Description
 *   ─────────────────────────────────────────────────────────────
 *   2026-11-19 | GitHub Copilot | Synced effectiveStock with featureStock when features are present
 *   2026-09-11 | GitHub Copilot | Removed dead location relations code and resolved ESLint warnings
 *   2026-03-01 | Claude  | Added section comments and top-level documentation
 *   2026-05-19 | GitHub Copilot | Added cost type/date editing and bundle/mix subtotal summaries
 * ============================================================
 */
import React, { useState, useEffect, useCallback, useRef } from "react";
import { XMarkIcon, TagIcon, SparklesIcon, CubeIcon, PlusIcon, MinusIcon, MapPinIcon, WrenchScrewdriverIcon, BuildingOfficeIcon, ChevronLeftIcon, ChevronRightIcon, CheckIcon, BeakerIcon } from "../../../../../Shared/icons";
import { CheckCircleIcon as CheckCircleSolid } from "@heroicons/react/24/solid";
import Button_Toolbar from "../buttons/Button_Toolbar";
import Footer_Actions from "../footers/Footer_Actions";
import useViewMode from "../../../services/useViewMode";
import { inventoryAPI, inventoryFeaturesAPI, inventoryCategoriesAPI, productRelationsAPI, bundleAPI, mixAPI, suppliersAPI } from "../../../services/api";
import useStore from "../../../services/useStore";
import { showConfirm } from "../../../services/showConfirm";
import Modal from "./Modal";
import cacheService from "../../../services/cacheService";
import { useAuthenticatedImageSrc } from "../utils/Utils_Image";
import Scanner_Barcode from "../widgets/Scanner_Barcode";
import Widget_Camera from "../widgets/Widget_Camera";
import FeatureSection from "../panels/Panel_Features";
import AssetUnitsPanel from "../panels/Panel_AssetUnits";
import Dropdown_Custom from "../dropdowns/Dropdown_Custom";
import Dropdown_InventoryPurchaseUnit from "../dropdowns/Dropdown_InventoryPurchaseUnit";
import { InputText, InputNumber, InputDate, InputTextarea, InputCheckbox } from "../../../../../Shared/components/Inputs";
import ImagePreview from "../media/ImagePreview";

const AuthenticatedImagePreview = ({ image, ...props }) => (
  <ImagePreview src={useAuthenticatedImageSrc(image)} {...props} />
);

// ─── Production Relations Panel ────────────────────────────────────────────────
// Shown only for PRODUCT type items in inventory mode
function ProductionRelationsPanel({ productId }) {
  const openAddInventoryModal = useStore((state) => state.openAddInventoryModal);
  const [activeTab, setActiveTab] = useState("resources");
  const [resources, setResources] = useState([]);
  const [assets, setAssets] = useState([]);
  const [allInventory, setAllInventory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Add-row state
  const [addingResource, setAddingResource] = useState(false);
  const [newResourceId, setNewResourceId] = useState("");
  const [newResourceQty, setNewResourceQty] = useState(1);
  const [addingAsset, setAddingAsset] = useState(false);
  const [newAssetId, setNewAssetId] = useState("");
  const [newAssetBatch, setNewAssetBatch] = useState(1);
  const [newAssetDur, setNewAssetDur] = useState("");

  const load = useCallback(async () => {
    if (!productId) return;
    setLoading(true);
    setError("");
    try {
      const [rRes, aRes, invRes] = await Promise.all([productRelationsAPI.getResources(productId), productRelationsAPI.getAssets(productId), inventoryAPI.getAll()]);
      setResources(Array.isArray(rRes?.data) ? rRes.data : []);
      setAssets(Array.isArray(aRes?.data) ? aRes.data : []);
      setAllInventory(Array.isArray(invRes?.data) ? invRes.data : []);
    } catch {
      setError("Failed to load production relations.");
    } finally {
      setLoading(false);
    }
  }, [productId]);

  useEffect(() => {
    load();
  }, [load]);

  const invMap = Object.fromEntries(allInventory.map((i) => [i.id, i]));
  const resourceItems = allInventory.filter((i) => (i.type || "").toUpperCase() === "RESOURCE");
  const assetItems = allInventory.filter((i) => (i.type || "").toUpperCase() === "ASSET");

  const handleAddResource = async () => {
    if (!newResourceId) return;
    try {
      await productRelationsAPI.addResource(productId, newResourceId, newResourceQty);
      load();
      setAddingResource(false);
      setNewResourceId("");
      setNewResourceQty(1);
    } catch {
      setError("Failed to add resource.");
    }
  };
  const handleRemoveResource = async (id) => {
    try {
      await productRelationsAPI.removeResource(id);
      load();
    } catch {
      setError("Failed to remove resource.");
    }
  };
  const handleUpdateResourceQty = async (id, qty) => {
    try {
      await productRelationsAPI.updateResource(id, { quantity_per_batch: parseFloat(qty) || 1 });
      load();
    } catch {
      setError("Failed to update resource.");
    }
  };

  const handleAddAsset = async () => {
    if (!newAssetId) return;
    try {
      await productRelationsAPI.addAsset(productId, newAssetId, parseInt(newAssetBatch) || 1, newAssetDur ? parseFloat(newAssetDur) : null);
      load();
      setAddingAsset(false);
      setNewAssetId("");
      setNewAssetBatch(1);
      setNewAssetDur("");
    } catch {
      setError("Failed to add asset.");
    }
  };
  const handleRemoveAsset = async (id) => {
    try {
      await productRelationsAPI.removeAsset(id);
      load();
    } catch {
      setError("Failed to remove asset.");
    }
  };
  const handleUpdateAsset = async (id, data) => {
    try {
      await productRelationsAPI.updateAsset(id, data);
      load();
    } catch {
      setError("Failed to update asset.");
    }
  };

  const tabStyle = (t) => ({
    padding: "4px 10px",
    fontSize: "0.75rem",
    fontWeight: 600,
    borderBottom: activeTab === t ? "2px solid #6366f1" : "2px solid transparent",
    color: activeTab === t ? "#6366f1" : "#6b7280",
    background: "none",
    border: "none",
    cursor: "pointer",
  });

  const rowStyle = { display: "flex", alignItems: "center", gap: 6, padding: "4px 0", borderBottom: "1px solid #e5e7eb", fontSize: "0.8rem" };
  const inputSm = { fontSize: "0.75rem", padding: "3px 6px", border: "1px solid #d1d5db", borderRadius: 4, background: "var(--bs-body-bg)", color: "var(--bs-body-color)" };
  const btnDangerClass = "btn btn-unstyled text-danger p-0";
  const btnPrimaryClass = "btn btn-primary btn-sm";
  const btnOutlineClass = "btn btn-outline-primary btn-sm";

  return (
    <div className="mt-3" style={{ border: "1px solid #e5e7eb", borderRadius: 8 }}>
      {/* Header */}
      <div style={{ padding: "6px 10px 0", background: "#f9fafb", borderRadius: "8px 8px 0 0", borderBottom: "1px solid #e5e7eb" }}>
        <div style={{ display: "flex" }}>
          {[
            { key: "resources", label: "Resources" },
            { key: "assets", label: "Assets" },
          ].map(({ key, label }) => (
            <button type="button" key={key} className="btn-tab btn-unstyled" style={tabStyle(key)} onClick={() => setActiveTab(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>

      <div style={{ padding: "8px 10px", minHeight: 80 }}>
        {loading && <div style={{ fontSize: "0.8rem", color: "#6b7280" }}>Loading…</div>}
        {error && <div style={{ fontSize: "0.75rem", color: "#ef4444" }}>{error}</div>}

        {/* ── Resources tab ── */}
        {activeTab === "resources" && !loading && (
          <>
            {resources.length === 0 && !addingResource && <div style={{ fontSize: "0.78rem", color: "#9ca3af", marginBottom: 6 }}>No resources linked. Add resources that are consumed when making a batch.</div>}
            {resources.map((r) => (
              <div key={r.id} style={rowStyle}>
                <BeakerIcon style={{ width: 13, height: 13, color: "#6b7280", flexShrink: 0 }} />
                <span style={{ flex: 1 }}>{invMap[r.resource_id]?.name || r.resource_id?.slice(0, 8)}</span>
                <InputNumber min="0.01" step="0.01" defaultValue={r.quantity_per_batch} onBlur={(e) => handleUpdateResourceQty(r.id, e.target.value)} style={{ ...inputSm, width: 60 }} title="Quantity consumed per batch" />
                <span style={{ fontSize: "0.7rem", color: "#6b7280" }}>/ batch</span>
                <button type="button" className={btnDangerClass} onClick={() => handleRemoveResource(r.id)} title="Remove">
                  ×
                </button>
              </div>
            ))}

            {addingResource ? (
              <div style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}>
                <Dropdown_Custom
                  value={newResourceId}
                  onChange={(e) => setNewResourceId(e.target.value)}
                  style={{ ...inputSm, flex: 1 }}
                  options={[{ value: "", label: "Select resource…" }, ...resourceItems.filter((i) => !resources.some((r) => r.resource_id === i.id)).map((i) => ({ value: i.id, label: i.name }))]}
                  searchable
                  onCreateFromSearch={(searchTerm) =>
                    openAddInventoryModal((newItem) => {
                      setAllInventory((prev) => [...prev, newItem]);
                      setNewResourceId(newItem.id);
                    }, searchTerm)
                  }
                  createButtonTitle="Add resource"
                />
                <InputNumber min="0.01" step="0.01" value={newResourceQty} onChange={(e) => setNewResourceQty(e.target.value)} style={{ ...inputSm, width: 60 }} placeholder="Qty" />
                <button type="button" className={`${btnPrimaryClass} d-flex align-items-center gap-2`} onClick={handleAddResource}>
                  <PlusIcon className="ui-icon-4" />
                  <span>Add</span>
                </button>
                <button
                  type="button"
                  className={`${btnOutlineClass} d-flex align-items-center gap-2`}
                  onClick={() => {
                    setAddingResource(false);
                    setNewResourceId("");
                    setNewResourceQty(1);
                  }}
                >
                  <XMarkIcon className="ui-icon-4" />
                  <span>Cancel</span>
                </button>
              </div>
            ) : (
              <button type="button" className={`${btnOutlineClass} d-flex align-items-center gap-2`} style={{ marginTop: 6 }} onClick={() => setAddingResource(true)}>
                <PlusIcon className="ui-icon-4" />
                <span>Add</span>
              </button>
            )}
          </>
        )}

        {/* ── Assets tab ── */}
        {activeTab === "assets" && !loading && (
          <>
            {assets.length === 0 && !addingAsset && <div style={{ fontSize: "0.78rem", color: "#9ca3af", marginBottom: 6 }}>No assets linked. Add equipment used to produce this item.</div>}
            {assets.map((a) => (
              <div key={a.id} style={rowStyle}>
                <WrenchScrewdriverIcon style={{ width: 13, height: 13, color: "#6b7280", flexShrink: 0 }} />
                <span style={{ flex: 1 }}>{invMap[a.asset_id]?.name || a.asset_id?.slice(0, 8)}</span>
                <InputNumber min="1" step="1" defaultValue={a.batch_size} onBlur={(e) => handleUpdateAsset(a.id, { batch_size: parseInt(e.target.value) || 1 })} style={{ ...inputSm, width: 55 }} title="Units produced per batch" />
                <span style={{ fontSize: "0.7rem", color: "#6b7280" }}>units/batch</span>
                <InputNumber min="0" step="1" defaultValue={a.duration_minutes ?? ""} onBlur={(e) => handleUpdateAsset(a.id, { duration_minutes: e.target.value ? parseFloat(e.target.value) : null })} style={{ ...inputSm, width: 55 }} placeholder="min" title="Duration in minutes per batch" />
                <span style={{ fontSize: "0.7rem", color: "#6b7280" }}>min</span>
                <button type="button" className={btnDangerClass} onClick={() => handleRemoveAsset(a.id)} title="Remove">
                  ×
                </button>
              </div>
            ))}

            {addingAsset ? (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", marginTop: 6 }}>
                <Dropdown_Custom
                  value={newAssetId}
                  onChange={(e) => setNewAssetId(e.target.value)}
                  style={{ ...inputSm, flex: "1 1 120px" }}
                  options={[{ value: "", label: "Select asset…" }, ...assetItems.filter((i) => !assets.some((a) => a.asset_id === i.id)).map((i) => ({ value: i.id, label: i.name }))]}
                  searchable
                  onCreateFromSearch={(searchTerm) =>
                    openAddInventoryModal((newItem) => {
                      setAllInventory((prev) => [...prev, newItem]);
                      setNewAssetId(newItem.id);
                    }, searchTerm)
                  }
                  createButtonTitle="Add asset"
                />
                <InputNumber min="1" value={newAssetBatch} onChange={(e) => setNewAssetBatch(e.target.value)} style={{ ...inputSm, width: 60 }} placeholder="Units/batch" title="Units produced per batch" />
                <InputNumber min="0" value={newAssetDur} onChange={(e) => setNewAssetDur(e.target.value)} style={{ ...inputSm, width: 60 }} placeholder="Min" title="Duration per batch in minutes" />
                <button type="button" className={`${btnPrimaryClass} d-flex align-items-center gap-2`} onClick={handleAddAsset}>
                  <PlusIcon className="ui-icon-4" />
                  <span>Add</span>
                </button>
                <button
                  type="button"
                  className={`${btnOutlineClass} d-flex align-items-center gap-2`}
                  onClick={() => {
                    setAddingAsset(false);
                    setNewAssetId("");
                    setNewAssetBatch(1);
                    setNewAssetDur("");
                  }}
                >
                  <XMarkIcon className="ui-icon-4" />
                  <span>Cancel</span>
                </button>
              </div>
            ) : (
              <button type="button" className={`${btnOutlineClass} d-flex align-items-center gap-2`} style={{ marginTop: 6 }} onClick={() => setAddingAsset(true)}>
                <PlusIcon className="ui-icon-4" />
                <span>Add</span>
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// ─── Mix Setup Panel ─────────────────────────────────────────────────────────────
// Shown only for MIX type items in inventory mode
function MixSetupPanel({ mixId }) {
  const openAddInventoryModal = useStore((state) => state.openAddInventoryModal);
  const [config, setConfig] = useState(null); // MixConfig record or null
  const [components, setComponents] = useState([]);
  const [allInventory, setAllInventory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [newCompId, setNewCompId] = useState("");
  const [newMaxQty, setNewMaxQty] = useState("");
  // local config edit state
  const [totalQty, setTotalQty] = useState(1);
  const [hasMax, setHasMax] = useState(false);
  const [maxPer, setMaxPer] = useState("");
  const [configSaving, setConfigSaving] = useState(false);

  const load = useCallback(async () => {
    if (!mixId) return;
    setLoading(true);
    setError("");
    try {
      const [cfgRes, compRes, invRes] = await Promise.all([mixAPI.getConfig(mixId), mixAPI.getComponents(mixId), inventoryAPI.getAll()]);
      const cfgList = Array.isArray(cfgRes?.data) ? cfgRes.data : [];
      const cfg = cfgList[0] || null;
      setConfig(cfg);
      if (cfg) {
        setTotalQty(cfg.total_quantity);
        setHasMax(cfg.has_max_per_product);
        setMaxPer(cfg.max_per_product ?? "");
      }
      setComponents(Array.isArray(compRes?.data) ? compRes.data : []);
      setAllInventory(Array.isArray(invRes?.data) ? invRes.data : []);
    } catch {
      setError("Failed to load mix setup.");
    } finally {
      setLoading(false);
    }
  }, [mixId]);

  useEffect(() => {
    load();
  }, [load]);

  const productItems = allInventory.filter((i) => (i.type || "").toUpperCase() === "PRODUCT");
  const invMap = Object.fromEntries(allInventory.map((i) => [i.id, i]));
  const mixSummary = components.reduce(
    (acc, comp) => {
      const item = invMap[comp.component_id] || {};
      acc.count += 1;
      acc.price += parseFloat(item.price) || 0;
      acc.cost += parseFloat(item.cost ?? item.price) || 0;
      return acc;
    },
    { count: 0, price: 0, cost: 0 }
  );

  const handleSaveConfig = async () => {
    setConfigSaving(true);
    try {
      const payload = {
        inventory_id: mixId,
        total_quantity: parseInt(totalQty) || 1,
        has_max_per_product: hasMax,
        max_per_product: hasMax && maxPer !== "" ? parseInt(maxPer) : null,
      };
      if (config?.id) {
        await mixAPI.updateConfig(config.id, payload);
      } else {
        await mixAPI.saveConfig(payload);
      }
      load();
    } catch {
      setError("Failed to save mix config.");
    } finally {
      setConfigSaving(false);
    }
  };

  const handleAddComponent = async () => {
    if (!newCompId) return;
    try {
      await mixAPI.addComponent(mixId, newCompId, newMaxQty !== "" ? parseInt(newMaxQty) : null);
      load();
      setAdding(false);
      setNewCompId("");
      setNewMaxQty("");
    } catch {
      setError("Failed to add component.");
    }
  };
  const handleRemoveComponent = async (id) => {
    try {
      await mixAPI.removeComponent(id);
      load();
    } catch {
      setError("Failed to remove component.");
    }
  };
  const handleUpdateMax = async (id, val) => {
    try {
      await mixAPI.updateComponent(id, { max_quantity: val !== "" ? parseInt(val) : null });
      load();
    } catch {
      setError("Failed to update.");
    }
  };

  const mixBtnDanger = "btn btn-unstyled text-danger p-0";
  const mixBtnPrimary = "btn btn-primary btn-sm";
  const mixBtnOutline = "btn btn-outline-primary btn-sm";
  const s = {
    row: { display: "flex", alignItems: "center", gap: 6, padding: "4px 0", borderBottom: "1px solid var(--bs-border-color)", fontSize: "0.8rem" },
    input: { fontSize: "0.75rem", padding: "3px 6px", border: "1px solid var(--bs-border-color)", borderRadius: 4, background: "var(--bs-body-bg)", color: "var(--bs-body-color)" },
    label: { fontSize: "0.75rem", fontWeight: 600 },
  };

  return (
    <div className="border border-pink-300 dark:border-pink-800/60 mt-3 rounded-lg overflow-hidden bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100">
      {/* Header */}
      <div className="bg-pink-50 dark:bg-pink-950/40 border-b border-pink-200 dark:border-pink-900/60 d-flex align-items-center gap-2 px-2 py-1">
        <SparklesIcon className="text-pink-500 flex-shrink-0" style={{ width: 14, height: 14 }} />
        <span className="fw-bold text-gray-800 dark:text-gray-200" style={{ fontSize: "0.8rem" }}>
          Mix Setup
        </span>
        <span className="text-muted small ms-1" style={{ fontSize: "0.72rem" }}>
          Client picks from a list
        </span>
      </div>

      <div style={{ padding: "8px 10px" }}>
        {loading && <div style={{ fontSize: "0.8rem", color: "#6b7280" }}>Loading…</div>}
        {error && <div style={{ fontSize: "0.75rem", color: "#ef4444", marginBottom: 4 }}>{error}</div>}

        {/* ── Config section ── */}
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-end", marginBottom: 8, paddingBottom: 8, borderBottom: "1px solid var(--bs-border-color)" }}>
          <div>
            <div style={s.label}>Total to pick</div>
            <InputNumber min="1" value={totalQty} onChange={(e) => setTotalQty(e.target.value)} style={{ ...s.input, width: 60 }} title="How many products the client must pick total" />
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
            <InputCheckbox id="mix-has-max" checked={hasMax} onChange={(e) => setHasMax(e.target.checked)} />
            <label htmlFor="mix-has-max" style={{ ...s.label, fontWeight: 400, cursor: "pointer" }}>
              Max per product
            </label>
          </div>
          {hasMax && (
            <div>
              <div style={s.label}>Max each</div>
              <InputNumber min="1" value={maxPer} onChange={(e) => setMaxPer(e.target.value)} style={{ ...s.input, width: 60 }} placeholder="e.g. 3" />
            </div>
          )}
          <button type="button" className={mixBtnPrimary} disabled={configSaving} onClick={handleSaveConfig}>
            {configSaving ? "Saving…" : config ? "Update" : "Save Config"}
          </button>
        </div>

        {/* ── Products available in mix ── */}
        <div style={{ ...s.label, marginBottom: 4 }}>Products available in this mix</div>
        {components.length === 0 && !adding && !loading && <div style={{ fontSize: "0.78rem", color: "#9ca3af", marginBottom: 6 }}>No products yet. Add products the client can choose from.</div>}
        {components.map((c) => (
          <div key={c.id} style={s.row}>
            <CubeIcon className="text-pink-500 flex-shrink-0" style={{ width: 13, height: 13 }} />
            <span style={{ flex: 1 }}>{invMap[c.component_id]?.name || c.component_id?.slice(0, 8)}</span>
            <span style={{ fontSize: "0.72rem", color: "#9ca3af" }}>${(invMap[c.component_id]?.cost ?? invMap[c.component_id]?.price ?? 0).toFixed(2)} cost</span>
            <span style={{ fontSize: "0.72rem", color: "#6b7280" }}>${(invMap[c.component_id]?.price ?? 0).toFixed(2)} sell</span>
            <span style={{ fontSize: "0.7rem", color: "#9ca3af" }}>max override:</span>
            <InputNumber min="1" defaultValue={c.max_quantity ?? ""} onBlur={(e) => handleUpdateMax(c.id, e.target.value)} style={{ ...s.input, width: 50 }} placeholder="—" title="Per-product max (overrides global)" />
            <button type="button" className={mixBtnDanger} onClick={() => handleRemoveComponent(c.id)} title="Remove">
              ×
            </button>
          </div>
        ))}
        {components.length > 0 && (
          <div className="align-items-center bg-gray-50 dark:bg-gray-700/60 border border-pink-200 dark:border-pink-900/40 d-flex gap-2 justify-content-between mt-2 p-1 rounded">
            <span style={{ fontSize: "0.75rem", fontWeight: 700 }}>Totals</span>
            <span style={{ fontSize: "0.72rem" }}>Items: {mixSummary.count}</span>
            <span style={{ fontSize: "0.72rem" }}>Cost: ${mixSummary.cost.toFixed(2)}</span>
            <span style={{ fontSize: "0.72rem" }}>Price: ${mixSummary.price.toFixed(2)}</span>
          </div>
        )}
        {adding ? (
          <div style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}>
            <Dropdown_Custom
              value={newCompId}
              onChange={(e) => setNewCompId(e.target.value)}
              style={{ ...s.input, flex: 1 }}
              options={[{ value: "", label: "Select product…" }, ...productItems.filter((i) => i.id !== mixId && !components.some((c) => c.component_id === i.id)).map((i) => ({ value: i.id, label: i.name }))]}
              searchable
              onCreateFromSearch={(searchTerm) =>
                openAddInventoryModal((newItem) => {
                  setAllInventory((prev) => [...prev, newItem]);
                  setNewCompId(newItem.id);
                }, searchTerm)
              }
              createButtonTitle="Add product"
            />
            <InputNumber min="1" value={newMaxQty} onChange={(e) => setNewMaxQty(e.target.value)} style={{ ...s.input, width: 55 }} placeholder="max" title="Per-product max (leave blank for global default)" />
            <button type="button" className={mixBtnPrimary} onClick={handleAddComponent}>
              Add
            </button>
            <button
              type="button"
              className={mixBtnOutline}
              onClick={() => {
                setAdding(false);
                setNewCompId("");
                setNewMaxQty("");
              }}
            >
              Cancel
            </button>
          </div>
        ) : (
          <button type="button" className={mixBtnOutline} style={{ marginTop: 6 }} onClick={() => setAdding(true)}>
            + Add Product
          </button>
        )}
      </div>
    </div>
  );
}

// ─── Bundle Components Panel ────────────────────────────────────────────────────
// Shown only for BUNDLE type items in inventory mode
function BundleComponentsPanel({ bundleId }) {
  const openAddInventoryModal = useStore((state) => state.openAddInventoryModal);
  const [components, setComponents] = useState([]);
  const [allInventory, setAllInventory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [newComponentId, setNewComponentId] = useState("");
  const [newQty, setNewQty] = useState(1);

  const load = useCallback(async () => {
    if (!bundleId) return;
    setLoading(true);
    setError("");
    try {
      const [cRes, invRes] = await Promise.all([bundleAPI.getComponents(bundleId), inventoryAPI.getAll()]);
      setComponents(Array.isArray(cRes?.data) ? cRes.data : []);
      setAllInventory(Array.isArray(invRes?.data) ? invRes.data : []);
    } catch {
      setError("Failed to load bundle components.");
    } finally {
      setLoading(false);
    }
  }, [bundleId]);

  useEffect(() => {
    load();
  }, [load]);

  const productItems = allInventory.filter((i) => (i.type || "").toUpperCase() === "PRODUCT");
  const invMap = Object.fromEntries(allInventory.map((i) => [i.id, i]));
  const bundleSummary = components.reduce(
    (acc, comp) => {
      const item = invMap[comp.component_id] || {};
      const qty = parseFloat(comp.quantity) || 0;
      const price = parseFloat(item.price) || 0;
      const cost = parseFloat(item.cost ?? item.price) || 0;
      acc.count += qty;
      acc.price += price * qty;
      acc.cost += cost * qty;
      return acc;
    },
    { count: 0, price: 0, cost: 0 }
  );

  const handleAdd = async () => {
    if (!newComponentId) return;
    try {
      await bundleAPI.addComponent(bundleId, newComponentId, parseFloat(newQty) || 1);
      load();
      setAdding(false);
      setNewComponentId("");
      setNewQty(1);
    } catch {
      setError("Failed to add component.");
    }
  };
  const handleRemove = async (id) => {
    try {
      await bundleAPI.removeComponent(id);
      load();
    } catch {
      setError("Failed to remove component.");
    }
  };
  const handleUpdateQty = async (id, qty) => {
    try {
      await bundleAPI.updateComponent(id, { quantity: parseFloat(qty) || 1 });
      load();
    } catch {
      setError("Failed to update quantity.");
    }
  };

  const rowStyle = { display: "flex", alignItems: "center", gap: 6, padding: "4px 0", borderBottom: "1px solid var(--bs-border-color)", fontSize: "0.8rem" };
  const inputSm = { fontSize: "0.75rem", padding: "3px 6px", border: "1px solid var(--bs-border-color)", borderRadius: 4, background: "var(--bs-body-bg)", color: "var(--bs-body-color)" };
  const btnDangerClass = "btn btn-unstyled text-danger p-0";
  const btnPrimaryClass = "btn btn-primary btn-sm";
  const btnOutlineClass = "btn btn-outline-primary btn-sm";

  return (
    <div className="border border-orange-300 dark:border-orange-800/60 mt-3 rounded-lg overflow-hidden bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100">
      <div className="bg-orange-50 dark:bg-orange-950/40 border-b border-orange-200 dark:border-orange-900/60 d-flex align-items-center gap-2 px-2 py-1">
        <CubeIcon className="text-orange-500 flex-shrink-0" style={{ width: 14, height: 14 }} />
        <span className="fw-bold text-gray-800 dark:text-gray-200" style={{ fontSize: "0.8rem" }}>
          Bundle Components
        </span>
        <span className="text-muted small ms-1" style={{ fontSize: "0.72rem" }}>
          Products included per unit sold
        </span>
      </div>
      <div style={{ padding: "8px 10px", minHeight: 60 }}>
        {loading && <div style={{ fontSize: "0.8rem", color: "#6b7280" }}>Loading…</div>}
        {error && <div style={{ fontSize: "0.75rem", color: "#ef4444" }}>{error}</div>}
        {components.length === 0 && !adding && !loading && <div style={{ fontSize: "0.78rem", color: "#9ca3af", marginBottom: 6 }}>No components yet. Add products that make up this bundle.</div>}
        {components.map((c) => (
          <div key={c.id} style={rowStyle}>
            <CubeIcon className="text-orange-500 flex-shrink-0" style={{ width: 13, height: 13 }} />
            <span style={{ flex: 1 }}>{invMap[c.component_id]?.name || c.component_id?.slice(0, 8)}</span>
            <span style={{ fontSize: "0.72rem", color: "#9ca3af" }}>${(invMap[c.component_id]?.cost ?? invMap[c.component_id]?.price ?? 0).toFixed(2)} cost</span>
            <span style={{ fontSize: "0.72rem", color: "#6b7280" }}>${(invMap[c.component_id]?.price ?? 0).toFixed(2)} sell</span>
            <InputNumber min="0.01" step="0.01" defaultValue={c.quantity} onBlur={(e) => handleUpdateQty(c.id, e.target.value)} style={{ ...inputSm, width: 60 }} title="Quantity per bundle unit" />
            <span style={{ fontSize: "0.7rem", color: "#6b7280" }}>× each</span>
            <button type="button" className={btnDangerClass} onClick={() => handleRemove(c.id)} title="Remove">
              ×
            </button>
          </div>
        ))}
        {components.length > 0 && (
          <div className="align-items-center bg-gray-50 dark:bg-gray-700/60 border border-orange-200 dark:border-orange-900/40 d-flex gap-2 justify-content-between mt-2 p-1 rounded">
            <span style={{ fontSize: "0.75rem", fontWeight: 700 }}>Totals</span>
            <span style={{ fontSize: "0.72rem" }}>Qty: {bundleSummary.count.toFixed(2)}</span>
            <span style={{ fontSize: "0.72rem" }}>Cost: ${bundleSummary.cost.toFixed(2)}</span>
            <span style={{ fontSize: "0.72rem" }}>Price: ${bundleSummary.price.toFixed(2)}</span>
          </div>
        )}
        {adding ? (
          <div style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}>
            <Dropdown_Custom
              value={newComponentId}
              onChange={(e) => setNewComponentId(e.target.value)}
              style={{ ...inputSm, flex: 1 }}
              options={[{ value: "", label: "Select product…" }, ...productItems.filter((i) => i.id !== bundleId && !components.some((c) => c.component_id === i.id)).map((i) => ({ value: i.id, label: i.name }))]}
              searchable
              onCreateFromSearch={(searchTerm) =>
                openAddInventoryModal((newItem) => {
                  setAllInventory((prev) => [...prev, newItem]);
                  setNewComponentId(newItem.id);
                }, searchTerm)
              }
              createButtonTitle="Add product"
            />
            <InputNumber min="0.01" step="0.01" value={newQty} onChange={(e) => setNewQty(e.target.value)} style={{ ...inputSm, width: 60 }} placeholder="Qty" />
            <button type="button" className={btnPrimaryClass} onClick={handleAdd}>
              Add
            </button>
            <button
              type="button"
              className={btnOutlineClass}
              onClick={() => {
                setAdding(false);
                setNewComponentId("");
                setNewQty(1);
              }}
            >
              Cancel
            </button>
          </div>
        ) : (
          <button type="button" className={btnOutlineClass} style={{ marginTop: 6 }} onClick={() => setAdding(true)}>
            + Add Component
          </button>
        )}
      </div>
    </div>
  );
}

// ─── 1 COMPONENT DEFINITION & STATE ────────────────────────────────────────
export default function Modal_Detail_Item({
  isOpen,
  onClose,
  item,
  itemType = "product",
  mode = "sales",
  onAddToCart,
  canAddToCart = true,
  onUpdateInventory,
  onStockAdjusted,
  onDelete: _onDelete,
  canDelete: _canDelete = false,
  isDeleting: _isDeleting = false,
  cartQuantity = 0,
  existingSkus = [],
  assetUnitsPerPage = 25,
}) {
  const [quantity, setQuantity] = useState(1);
  const [images, setImages] = useState([]);
  const [currentImageIndex, setCurrentImageIndex] = useState(0);
  const [availableLocations, setAvailableLocations] = useState([]);
  const [isScannerOpen, setIsScannerOpen] = useState(false);
  const [scanError, setScanError] = useState("");
  const [saleDateError, setSaleDateError] = useState("");
  const [inventorySaveError, setInventorySaveError] = useState("");
  const [addImageMode, setAddImageMode] = useState(null); // null | 'url' | 'camera' | 'upload'
  const [newImageUrl, setNewImageUrl] = useState("");
  const [isCameraOpen, setIsCameraOpen] = useState(false);
  const fileInputRef = useRef(null);
  const [imageError, setImageError] = useState("");
  const [editingImageId, setEditingImageId] = useState(null);
  const [editingImageUrl, setEditingImageUrl] = useState("");
  const [itemCategories, setItemCategories] = useState([]);
  const [isStockAdjustmentOpen, setIsStockAdjustmentOpen] = useState(false);
  const [stockAdjustmentDelta, setStockAdjustmentDelta] = useState("");
  const [stockAdjustmentReason, setStockAdjustmentReason] = useState("");
  const [stockAdjustmentCost, setStockAdjustmentCost] = useState("");
  const [stockAdjustmentError, setStockAdjustmentError] = useState("");
  const [stockAdjustmentSaving, setStockAdjustmentSaving] = useState(false);
  const originalItemTypeRef = useRef("");
  // Feature-derived values (updated by FeatureSection callbacks)
  const [featureStock, setFeatureStock] = useState(null); // total qty from features, or null
  const [featuresPriceRange, setFeaturesPriceRange] = useState(null); // { min, max } or null
  const [salesPriceRange, setSalesPriceRange] = useState(null); // { min, max } or null — sales mode only
  const [formData, setFormData] = useState({
    name: "",
    sku: "",
    price: 0,
    cost: "",
    cost_type: "one_time",
    date_of_purchase: "",
    date_of_sale: "",
    description: "",
    quantity: 0,
    min_stock_level: 10,
    auto_min_stock_level: false,
    stock_unit: "",
    purchase_unit: "unit",
    units_per_purchase_unit: 1,
    location: "",
    image_url: "",
    type: "PRODUCT",
    supplier_id: "",
    category: "",
  });
  const [availableSuppliers, setAvailableSuppliers] = useState([]);
  const { isTrainingMode } = useViewMode();

  const upperType = (itemType || item?.type || "product").toUpperCase();
  const isService = upperType === "SERVICE";
  const isAsset = upperType === "ASSET";
  const isLocation = upperType === "LOCATION";
  const isResource = upperType === "RESOURCE";
  const isBundle = upperType === "BUNDLE";
  const isMix = upperType === "MIX";
  const hasImages = images.length > 0;
  const currentImage = hasImages ? images[currentImageIndex] : null;
  const displayImage = useAuthenticatedImageSrc(currentImage);
  const inCart = cartQuantity > 0;
  const isSalesMode = mode === "sales";
  const equalFieldStyle = { flex: "1 1 0", minWidth: 0 };
  const inventoryRowClass = "d-flex gap-2 mb-2 inventory-edit-row";

  const loadAvailableLocations = useCallback(async () => {
    try {
      const [inventoryRes, distinctRes] = await Promise.all([inventoryAPI.getAll(), inventoryAPI.getLocations()]);
      const inventoryRows = inventoryRes?.data ?? inventoryRes ?? [];
      const rawDistinct = distinctRes?.data;
      const distinctRows = Array.isArray(rawDistinct) ? rawDistinct : Array.isArray(rawDistinct?.locations) ? rawDistinct.locations : [];

      const all = new Set(cacheService.getLocations());

      distinctRows.forEach((loc) => {
        const value = String(loc || "").trim();
        if (value) all.add(value);
      });

      if (Array.isArray(inventoryRows)) {
        inventoryRows.forEach((row) => {
          const rowLocation = String(row?.location || "").trim();
          if (rowLocation) all.add(rowLocation);
          if (String(row?.type || "").toUpperCase() === "LOCATION") {
            const locationName = String(row?.name || "").trim();
            if (locationName) all.add(locationName);
          }
        });
      }

      setAvailableLocations([...all].sort((a, b) => a.localeCompare(b)));
    } catch {
      setAvailableLocations(cacheService.getLocations());
    }
  }, []);

  useEffect(() => {
    if (isOpen && item) {
      setFormData({
        name: item.name || "",
        sku: item.sku || "",
        price: item.price || 0,
        cost: item.cost ?? "",
        cost_type: item.cost_type || "one_time",
        date_of_purchase: item.date_of_purchase ? item.date_of_purchase.slice(0, 10) : "",
        date_of_sale: item.date_of_sale ? item.date_of_sale.slice(0, 10) : "",
        description: item.description || "",
        quantity: item.quantity || 0,
        min_stock_level: item.min_stock_level ?? 10,
        auto_min_stock_level: item.auto_min_stock_level || false,
        stock_unit: item.stock_unit || "",
        purchase_unit: item.purchase_unit || "unit",
        units_per_purchase_unit: item.units_per_purchase_unit ?? 1,
        location: item.location || "",
        image_url: item.image_url || "",
        type: (item.type || "PRODUCT").toUpperCase(),
        supplier_id: item.supplier_id || "",
        category: item.category || "",
      });
      originalItemTypeRef.current = String(item.type || itemType || "PRODUCT").toUpperCase();
      if (isSalesMode) {
        setQuantity(cartQuantity > 0 ? cartQuantity : 1);
      }
      // Reset feature-derived state for fresh load
      setFeatureStock(null);
      setFeaturesPriceRange(null);
      setSalesPriceRange(null);
      setSaleDateError("");
      setInventorySaveError("");

      // In sales mode, fetch feature price range for this item
      if (isSalesMode) {
        inventoryFeaturesAPI
          .get(item.id)
          .then((res) => {
            const features = res?.data ?? res;
            if (!Array.isArray(features)) return;
            const active = features.find((f) => f.affects_price);
            if (!active) return;
            const prices = active.options.filter((o) => o.is_enabled && o.price != null).map((o) => parseFloat(o.price));
            if (prices.length) {
              setSalesPriceRange({ min: Math.min(...prices), max: Math.max(...prices) });
            }
          })
          .catch(() => {});
      }

      // Seed images immediately from already-fetched item data, then refresh async
      setImages(Array.isArray(item.images) ? item.images : []);
      setCurrentImageIndex(0);
      inventoryAPI
        .getImages(item.id)
        .then((response) => {
          const imageList = response.data || [];
          setImages(imageList);
          setCurrentImageIndex(0);
        })
        .catch(() => {});

      // Load latest available locations from inventory + distinct location endpoint
      loadAvailableLocations();

      // Load suppliers for dropdown
      suppliersAPI
        .getAll()
        .then((res) => {
          const data = res?.data ?? res;
          setAvailableSuppliers(Array.isArray(data) ? data : []);
        })
        .catch(() => {});
    }
  }, [isOpen, item, itemType, cartQuantity, isSalesMode, loadAvailableLocations]);

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    const itemTypeForCategories = String(formData.type || "PRODUCT").toLowerCase();
    inventoryCategoriesAPI
      .getByType(itemTypeForCategories)
      .then((res) => {
        if (cancelled) return;
        const categories = Array.isArray(res?.data) ? res.data : [];
        const currentCategory = String(formData.category || "").trim();
        const typeChanged = originalItemTypeRef.current && itemTypeForCategories.toUpperCase() !== originalItemTypeRef.current;
        if (typeChanged && currentCategory) {
          setFormData((previous) => (previous.category ? { ...previous, category: "" } : previous));
        }
        if (!typeChanged && currentCategory && !categories.some((category) => category.name === currentCategory)) {
          categories.push({ id: `current-${currentCategory}`, name: currentCategory });
        }
        setItemCategories(categories.sort((a, b) => a.name.localeCompare(b.name)));
      })
      .catch(() => {
        const typeChanged = originalItemTypeRef.current && itemTypeForCategories.toUpperCase() !== originalItemTypeRef.current;
        if (!cancelled) setItemCategories(!typeChanged && formData.category ? [{ id: `current-${formData.category}`, name: formData.category }] : []);
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen, formData.type, formData.category]);

  // ─── 2 DATA LOADERS ───────────────────────────────────────────────────────
  const loadImages = async (inventoryId) => {
    try {
      // Always try to fetch fresh from database first (direct API call, not cached)
      const response = await inventoryAPI.getImages(inventoryId);
      const imageList = response.data || [];
      setImages(imageList);
      setCurrentImageIndex(0);
    } catch (error) {
      // Network error or offline — fall back to item's embedded images if available
      // These might be stale if images were updated since the item was loaded,
      // but they're better than nothing in offline mode
      if (item?.images && Array.isArray(item.images) && item.images.length > 0) {
        setImages(item.images);
        setCurrentImageIndex(0);
        console.warn("Using cached images from item (offline mode or network error):", error?.message);
      } else {
        // No fallback available — truly offline with no cached images
        console.error("Error loading images and no cached images available:", error);
        setImages([]);
      }
    }
  };

  // ─── 3 FORM & SKU HANDLERS ────────────────────────────────────────────────
  const handleChange = (e) => {
    const { name, value, type } = e.target;
    const nextValue = type === "number" ? parseFloat(value) || 0 : value;
    setFormData((prev) => ({
      ...prev,
      [name]: nextValue,
      ...(name === "type" && String(nextValue).toUpperCase() !== originalItemTypeRef.current ? { category: "" } : {}),
    }));
    if (name === "sku" && scanError) {
      setScanError(isDuplicateSku(nextValue) ? scanError : "");
    }
    if ((name === "date_of_purchase" || name === "date_of_sale") && saleDateError) {
      setSaleDateError("");
    }
  };

  const handleOpenScanner = () => {
    if (isSalesMode) return;
    setIsScannerOpen(true);
  };

  const isDuplicateSku = (value) => {
    const normalized = String(value || "")
      .trim()
      .toLowerCase();
    if (!normalized) return false;
    const currentSku = String(item?.sku || "")
      .trim()
      .toLowerCase();
    return (
      normalized !== currentSku &&
      existingSkus.some(
        (sku) =>
          String(sku || "")
            .trim()
            .toLowerCase() === normalized
      )
    );
  };

  const handleBarcodeDetected = (code) => {
    const scanned = String(code || "").trim();
    if (!scanned) {
      setScanError("No barcode detected. Please try again.");
      return;
    }
    if (isDuplicateSku(scanned)) {
      setScanError(`Item with SKU "${scanned}" already exists.`);
      return;
    }
    setScanError("");
    setFormData((prev) => ({ ...prev, sku: scanned }));
    setIsScannerOpen(false);
  };

  const handleCreateSupplierFromSearch = async (searchTerm) => {
    try {
      const res = await suppliersAPI.create({ name: searchTerm });
      const newSupplier = res?.data ?? res;
      setAvailableSuppliers((prev) => [...prev, newSupplier]);
      setFormData((prev) => ({ ...prev, supplier_id: String(newSupplier.id) }));
    } catch (err) {
      console.error("Failed to create supplier:", err);
    }
  };

  // ─── 4 IMAGE MANAGEMENT HANDLERS ──────────────────────────────────────────
  const handleAddImageUrl = async () => {
    const url = newImageUrl.trim();
    if (!url) return;
    setImageError("");
    try {
      await inventoryAPI.addImageUrl(item.id, { image_url: url, is_primary: images.length === 0 });
      setNewImageUrl("");
      setAddImageMode(null);
      // Fetch fresh images from database (not cached)
      await loadImages(item.id);
    } catch (err) {
      setImageError("Failed to add image URL.");
    }
  };

  const handlePhotoCapture = async (blob) => {
    setIsCameraOpen(false);
    setAddImageMode(null);
    setImageError("");
    try {
      const file = new File([blob], `photo_${Date.now()}.jpg`, { type: "image/jpeg" });
      await inventoryAPI.uploadImageFile(item.id, file, images.length === 0);
      // Fetch fresh images from database (not cached)
      await loadImages(item.id);
    } catch (err) {
      setImageError("Failed to upload photo.");
    }
  };

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setAddImageMode(null);
    setImageError("");
    // Reset so the same file can be re-selected
    e.target.value = "";
    try {
      await inventoryAPI.uploadImageFile(item.id, file, images.length === 0);
      // Fetch fresh images from database (not cached)
      await loadImages(item.id);
    } catch (err) {
      setImageError("Failed to upload photo.");
    }
  };

  const handleDeleteImage = async (imageId) => {
    if (!(await showConfirm("Delete this image?"))) return;
    setImageError("");
    try {
      await inventoryAPI.deleteImage(imageId);
      if (editingImageId === imageId) {
        setEditingImageId(null);
        setEditingImageUrl("");
      }
      setCurrentImageIndex((prev) => Math.max(0, prev - 1));
      await loadImages(item.id);
    } catch {
      setImageError("Failed to delete image.");
    }
  };

  const handleSaveEditImageUrl = async () => {
    const url = editingImageUrl.trim();
    if (!url) return;
    setImageError("");
    try {
      await inventoryAPI.updateImage(editingImageId, { image_url: url });
      setEditingImageId(null);
      setEditingImageUrl("");
      await loadImages(item.id);
    } catch {
      setImageError("Failed to update image URL.");
    }
  };

  // ─── 5 CART & INVENTORY ACTION HANDLERS ───────────────────────────────────
  const handleAddToCart = () => {
    if (!canAddToCart) return;
    onAddToCart?.(item, itemType, quantity);
    onClose();
  };

  const handleUpdateInventory = async (e) => {
    e.preventDefault();
    setSaleDateError("");
    if (isDuplicateSku(formData.sku)) {
      setScanError(`Item with SKU "${formData.sku}" already exists.`);
      return;
    }

    const purchaseDate = formData.date_of_purchase ? new Date(formData.date_of_purchase) : null;
    const saleDate = formData.date_of_sale ? new Date(formData.date_of_sale) : null;
    if (purchaseDate && saleDate && saleDate < purchaseDate) {
      setSaleDateError("Date of Sale cannot be earlier than Date of Purchase.");
      return;
    }

    const unitsPerPurchaseUnit = Number(formData.units_per_purchase_unit);
    if (!Number.isInteger(unitsPerPurchaseUnit) || unitsPerPurchaseUnit < 1) {
      setInventorySaveError("Units per purchase unit must be a positive whole number.");
      return;
    }

    setInventorySaveError("");
    try {
      await onUpdateInventory?.(item.id, {
        name: formData.name,
        sku: formData.sku,
        // When features manage price, preserve the existing fixed price (don't override by range)
        price: parseFloat(formData.price) || 0,
        cost: formData.cost !== "" && formData.cost != null ? parseFloat(formData.cost) : null,
        cost_type: formData.cost_type || "one_time",
        date_of_purchase: formData.date_of_purchase || null,
        date_of_sale: formData.date_of_sale || null,
        description: formData.description,
        min_stock_level: formData.auto_min_stock_level ? null : Number(formData.min_stock_level || 0),
        auto_min_stock_level: Boolean(formData.auto_min_stock_level),
        stock_unit: formData.stock_unit.trim() || null,
        purchase_unit: formData.purchase_unit || "unit",
        units_per_purchase_unit: unitsPerPurchaseUnit,
        location: formData.location,
        image_url: formData.image_url,
        type: formData.type,
        supplier_id: formData.supplier_id || null,
        category: formData.category || null,
      });
    } catch (updateError) {
      setInventorySaveError(String(updateError?.response?.data?.detail || updateError?.message || "Failed to update inventory item."));
    }
  };

  const handleStockAdjustment = async (e) => {
    e?.preventDefault();
    const delta = Number(stockAdjustmentDelta);
    if (!Number.isFinite(delta) || delta === 0 || (!isResource && !Number.isInteger(delta))) {
      setStockAdjustmentError(isResource ? "Enter a non-zero quantity." : "Enter a non-zero whole number of units.");
      return;
    }
    if (!stockAdjustmentReason.trim()) {
      setStockAdjustmentError("A reason is required.");
      return;
    }
    if (delta > 0 && stockAdjustmentCost !== "" && (!Number.isFinite(Number(stockAdjustmentCost)) || Number(stockAdjustmentCost) < 0)) {
      setStockAdjustmentError("Unit cost must be a non-negative number.");
      return;
    }

    setStockAdjustmentSaving(true);
    setStockAdjustmentError("");
    try {
      const response = await inventoryAPI.adjustStock(item.id, {
        quantity_delta: delta,
        reason: stockAdjustmentReason.trim(),
        ...(delta > 0 && stockAdjustmentCost !== "" ? { unit_cost: Number(stockAdjustmentCost) } : {}),
      });
      const adjustment = response?.data ?? response;
      setFormData((previous) => ({ ...previous, quantity: adjustment.quantity_after }));
      setIsStockAdjustmentOpen(false);
      setStockAdjustmentDelta("");
      setStockAdjustmentReason("");
      setStockAdjustmentCost("");
      await onStockAdjusted?.();
    } catch (error) {
      const detail = error?.response?.data?.detail;
      setStockAdjustmentError(typeof detail === "string" ? detail : error?.message || "Could not adjust stock.");
    } finally {
      setStockAdjustmentSaving(false);
    }
  };

  // ─── 6 DISPLAY HELPERS ────────────────────────────────────────────────────
  const incrementQuantity = () => setQuantity((q) => q + 1);
  const decrementQuantity = () => setQuantity((q) => Math.max(1, q - 1));

  const getTypeIcon = () => {
    if (isService) return <SparklesIcon className="h-16 w-16" />;
    if (isAsset) return <WrenchScrewdriverIcon className="h-16 w-16" />;
    if (isLocation) return <BuildingOfficeIcon className="h-16 w-16" />;
    if (isResource) return <CubeIcon className="h-16 w-16" />;
    return <CubeIcon className="h-16 w-16" />;
  };

  const effectiveStock = featureStock != null ? featureStock : formData.quantity;
  const isLowStock = formData.min_stock_level != null && effectiveStock <= formData.min_stock_level;

  // Reusable image display with navigation
  const renderImage = (containerStyle = {}) => (
    <div className="ui-pos-rel" style={{ borderRadius: "8px", overflow: "hidden", background: "var(--bs-secondary-bg)", ...containerStyle }}>
      <ImagePreview src={displayImage} alt={formData.name} fallback={getTypeIcon()} />

      {hasImages && images.length > 1 && (
        <>
          <button type="button" onClick={() => setCurrentImageIndex((prev) => (prev === 0 ? images.length - 1 : prev - 1))} className="btn btn-dark btn-sm ms-1 position-absolute rounded-circle start-0 top-50 translate-middle-y">
            <ChevronLeftIcon className="ui-icon-4" />
          </button>
          <button type="button" onClick={() => setCurrentImageIndex((prev) => (prev === images.length - 1 ? 0 : prev + 1))} className="btn btn-dark btn-sm end-0 me-1 position-absolute rounded-circle top-50 translate-middle-y">
            <ChevronRightIcon className="ui-icon-4" />
          </button>
          <div className="bg-dark bg-opacity-75 bottom-0 end-0 position-absolute px-0 py-1 text-white" style={{ fontSize: "0.7rem", borderTopLeftRadius: "4px" }}>
            {currentImageIndex + 1} / {images.length}
          </div>
        </>
      )}
    </div>
  );

  if (!item) return null;

  return (
    <Modal isOpen={isOpen} onClose={onClose} title={!isSalesMode ? "Edit Item" : undefined} showFooterClose={false}>
      <div className="ui-page-shell">
        {/* Sales Mode: Full-width image header */}
        {isSalesMode && (
          <div className="flex-shrink-0 position-relative">
            <div className="square-image-container">
              <ImagePreview src={displayImage} alt={formData.name} fallback={getTypeIcon()} className="square-image" />
            </div>

            {hasImages && images.length > 1 && (
              <>
                <button type="button" onClick={() => setCurrentImageIndex((prev) => (prev === 0 ? images.length - 1 : prev - 1))} className="btn btn-dark btn-sm ms-2 position-absolute rounded-circle start-0 top-50 translate-middle-y">
                  <ChevronLeftIcon className="ui-icon-4" />
                </button>
                <button type="button" onClick={() => setCurrentImageIndex((prev) => (prev === images.length - 1 ? 0 : prev + 1))} className="btn btn-dark btn-sm end-0 me-2 position-absolute rounded-circle top-50 translate-middle-y">
                  <ChevronRightIcon className="ui-icon-4" />
                </button>
                <div className="bg-dark bg-opacity-75 bottom-0 end-0 position-absolute px-0 py-1 rounded-top-start text-white">
                  {currentImageIndex + 1} / {images.length}
                </div>
              </>
            )}

            {!isLocation && !isAsset && (
              <span className={`badge position-absolute bottom-0 end-0 m-3 ${isLowStock ? "bg-danger" : "bg-success"}`}>
                {effectiveStock} in stock {isLowStock && "(Low)"}
              </span>
            )}
          </div>
        )}

        {/* Scrollable Content Area */}
        <div className="bg-white dark:bg-gray-900 dark:text-gray-100 flex-grow-1 min-h-0 no-scrollbar overflow-auto pt-1 px-1 text-gray-900">
          {isSalesMode ? (
            /* Sales Mode - Display only */
            <div>
              <h4 className="fw-bold mb-2">{item.name}</h4>
              <div className="fs-4 fw-bold mb-3 text-primary">{salesPriceRange ? (salesPriceRange.min === salesPriceRange.max ? `$${salesPriceRange.min.toFixed(2)}` : `From $${salesPriceRange.min.toFixed(2)} to $${salesPriceRange.max.toFixed(2)}`) : `$${item.price?.toFixed(2)}`}</div>

              {item.description && <p className="mb-3 text-muted">{item.description}</p>}

              <div className="d-flex gap-2 mb-4 small text-muted">
                {item.sku && (
                  <span className="ui-flex-center-gap-1">
                    <TagIcon className="ui-icon-4" /> {item.sku}
                  </span>
                )}
                {item.location && (
                  <span className="ui-flex-center-gap-1">
                    <MapPinIcon className="ui-icon-4" /> {item.location}
                  </span>
                )}
              </div>

              {/* Quantity Selector */}
              <div className="align-items-center d-flex justify-content-between mb-3">
                <div>
                  <span className="fw-medium">Quantity</span>
                  {inCart && <div className="ui-small-muted">{cartQuantity} already in cart</div>}
                </div>
                <div className="align-items-center d-flex gap-3">
                  <button onClick={decrementQuantity} disabled={quantity <= 1} className={`btn btn-outline-secondary ${isTrainingMode ? "rounded-pill px-0" : "rounded-circle p-0"}`} style={{ width: isTrainingMode ? "auto" : "40px", height: isTrainingMode ? "auto" : "40px" }}>
                    <MinusIcon className="ui-icon-5" style={{ margin: "auto", display: "block" }} />
                  </button>
                  <span className="fs-4 fw-semibold" style={{ minWidth: "50px", textAlign: "center" }}>
                    {quantity}
                  </span>
                  <button onClick={incrementQuantity} className={`btn btn-outline-secondary ${isTrainingMode ? "rounded-pill px-0" : "rounded-circle p-0"}`} style={{ width: isTrainingMode ? "auto" : "40px", height: isTrainingMode ? "auto" : "40px" }}>
                    <PlusIcon className="ui-icon-5" style={{ margin: "auto", display: "block" }} />
                  </button>
                </div>
              </div>

              {/* Total Display */}
              <div className="align-items-center d-flex justify-content-between mb-3">
                <small className="text-muted">Total</small>
                <div className="fs-3 fw-bold text-primary">{salesPriceRange && salesPriceRange.min !== salesPriceRange.max ? `$${(salesPriceRange.min * quantity).toFixed(2)}–$${(salesPriceRange.max * quantity).toFixed(2)}` : `$${((salesPriceRange?.min ?? item.price) * quantity).toFixed(2)}`}</div>
              </div>
            </div>
          ) : (
            /* Inventory Mode - Image + Stock fields at top, form fields below */
            <>
              <form onSubmit={handleUpdateInventory} className="inventory-edit-form">
                {inventorySaveError && (
                  <div className="alert alert-danger py-1 small" role="alert">
                    {inventorySaveError}
                  </div>
                )}
                {/* Top Section: Image and add-photo controls */}
                <div className="mb-3" style={{ minHeight: "200px" }}>
                  {/* Image */}
                  <div style={{ width: "100%" }}>
                    {renderImage({ width: "100%", aspectRatio: "1" })}
                    {/* Add image panel */}
                    {addImageMode !== null && (
                      <div className="bg-gray-100 border dark:bg-gray-800 mt-1 p-0 rounded">
                        <div className="align-items-center d-flex gap-2 mb-2">
                          <div className="btn-group btn-group-sm">
                            <button type="button" className={`btn ${addImageMode === "camera" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setAddImageMode("camera")} style={{ fontSize: "0.72rem", padding: "2px 10px" }}>
                              Camera
                            </button>
                            <button type="button" className={`btn ${addImageMode === "upload" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setAddImageMode("upload")} style={{ fontSize: "0.72rem", padding: "2px 10px" }}>
                              Upload
                            </button>
                            <button type="button" className={`btn ${addImageMode === "url" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setAddImageMode("url")} style={{ fontSize: "0.72rem", padding: "2px 10px" }}>
                              URL
                            </button>
                          </div>
                          <button
                            type="button"
                            onClick={() => {
                              setAddImageMode(null);
                              setNewImageUrl("");
                              setImageError("");
                            }}
                            className="btn btn-link btn-sm ms-auto p-0"
                            style={{ fontSize: "0.75rem", color: "#6c757d", lineHeight: 1 }}
                          >
                            ✕
                          </button>
                        </div>

                        {addImageMode === "camera" && (
                          <button type="button" onClick={() => setIsCameraOpen(true)} className="align-items-center btn btn-outline-primary btn-sm d-flex gap-1" style={{ fontSize: "0.8rem" }}>
                            <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" fill="currentColor" viewBox="0 0 16 16">
                              <path d="M15 12a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h1.172a3 3 0 0 0 2.12-.879l.83-.828A1 1 0 0 1 6.827 3h2.344a1 1 0 0 1 .707.293l.828.828A3 3 0 0 0 12.828 5H14a1 1 0 0 1 1 1zM2 4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-1.172a2 2 0 0 1-1.414-.586l-.828-.828A2 2 0 0 0 9.172 2H6.828a2 2 0 0 0-1.414.586l-.828.828A2 2 0 0 1 3.172 4z" />
                              <path d="M8 11a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5m0 1a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M3 6.5a.5.5 0 1 1-1 0 .5.5 0 0 1 1 0" />
                            </svg>
                            Cam
                          </button>
                        )}

                        {addImageMode === "upload" && (
                          <div>
                            <input ref={fileInputRef} type="file" accept="image/*" style={{ display: "none" }} onChange={handleFileUpload} />
                            <button type="button" onClick={() => fileInputRef.current?.click()} className="align-items-center btn btn-outline-primary btn-sm d-flex gap-1" style={{ fontSize: "0.8rem" }}>
                              <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" fill="currentColor" viewBox="0 0 16 16">
                                <path d="M.5 9.9a.5.5 0 0 1 .5.5v2.5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-2.5a.5.5 0 0 1 1 0v2.5a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2v-2.5a.5.5 0 0 1 .5-.5" />
                                <path d="M7.646 1.146a.5.5 0 0 1 .708 0l3 3a.5.5 0 0 1-.708.708L8.5 2.707V11.5a.5.5 0 0 1-1 0V2.707L5.354 4.854a.5.5 0 1 1-.708-.708z" />
                              </svg>
                              Choose from Device
                            </button>
                          </div>
                        )}

                        {addImageMode === "url" && (
                          <div className="d-flex gap-1">
                            <InputText type="url" value={newImageUrl} onChange={(e) => setNewImageUrl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && handleAddImageUrl()} placeholder="https://..." style={{ fontSize: "0.8rem" }} />
                            <button type="button" onClick={handleAddImageUrl} className="btn btn-primary btn-sm flex-shrink-0">
                              Add
                            </button>
                          </div>
                        )}

                        {imageError && (
                          <div className="mt-1 text-danger" style={{ fontSize: "0.75rem" }}>
                            {imageError}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Photo management strip */}
                  <div className="mb-2">
                    <div className="align-items-center d-flex flex-wrap gap-1" style={{ minHeight: "44px" }}>
                      {images.map((img, idx) => (
                        <div key={img.id} style={{ position: "relative", flexShrink: 0 }}>
                          <button type="button" onClick={() => setCurrentImageIndex(idx)} className="border-0 p-0" style={{ width: "44px", height: "44px" }} aria-label={`Select image ${idx + 1}`}>
                            <AuthenticatedImagePreview image={img} alt="" fallback={<CubeIcon style={{ width: 14, height: 14 }} />} />
                          </button>
                          {/* Delete button — top right */}
                          <button
                            type="button"
                            onClick={() => handleDeleteImage(img.id)}
                            style={{
                              position: "absolute",
                              top: "-5px",
                              right: "-5px",
                              width: "16px",
                              height: "16px",
                              borderRadius: "50%",
                              background: "#dc3545",
                              color: "#fff",
                              border: "none",
                              padding: 0,
                              fontSize: "10px",
                              lineHeight: 1,
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              cursor: "pointer",
                            }}
                          >
                            ×
                          </button>
                          {/* Edit URL button — bottom left (only for URL-based images) */}
                          {img.image_url && (
                            <button
                              type="button"
                              onClick={() => {
                                setAddImageMode(null);
                                if (editingImageId === img.id) {
                                  setEditingImageId(null);
                                  setEditingImageUrl("");
                                } else {
                                  setEditingImageId(img.id);
                                  setEditingImageUrl(img.image_url);
                                }
                              }}
                              title="Edit image URL"
                              style={{
                                position: "absolute",
                                bottom: "-5px",
                                left: "-5px",
                                width: "16px",
                                height: "16px",
                                borderRadius: "50%",
                                background: editingImageId === img.id ? "#ffc107" : "#6c757d",
                                color: "#fff",
                                border: "none",
                                padding: 0,
                                fontSize: "9px",
                                lineHeight: 1,
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "center",
                                cursor: "pointer",
                              }}
                            >
                              ✎
                            </button>
                          )}
                        </div>
                      ))}

                      {/* Add photo button */}
                      {addImageMode === null && (
                        <button type="button" onClick={() => setAddImageMode("camera")} className="align-items-center btn btn-outline-secondary d-flex flex-shrink-0 justify-content-center" title="Add photo">
                          <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                            <path d="M15 12a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h1.172a3 3 0 0 0 2.12-.879l.83-.828A1 1 0 0 1 6.827 3h2.344a1 1 0 0 1 .707.293l.828.828A3 3 0 0 0 12.828 5H14a1 1 0 0 1 1 1zM2 4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-1.172a2 2 0 0 1-1.414-.586l-.828-.828A2 2 0 0 0 9.172 2H6.828a2 2 0 0 0-1.414.586l-.828.828A2 2 0 0 1 3.172 4z" />
                            <path d="M8 11a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5m0 1a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M3 6.5a.5.5 0 1 1-1 0 .5.5 0 0 1 1 0" />
                          </svg>
                        </button>
                      )}
                    </div>

                    {/* Edit existing image URL panel */}
                    {editingImageId !== null && (
                      <div className="bg-gray-100 border dark:bg-gray-800 mt-1 p-0 rounded">
                        <div className="align-items-center d-flex gap-2 mb-2">
                          <span style={{ fontSize: "0.75rem", fontWeight: 600 }}>Edit</span>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingImageId(null);
                              setEditingImageUrl("");
                              setImageError("");
                            }}
                            className="btn btn-link btn-sm ms-auto p-0"
                            style={{ fontSize: "0.75rem", color: "#6c757d", lineHeight: 1 }}
                          >
                            ✕
                          </button>
                        </div>
                        <div className="d-flex gap-1">
                          <InputText type="url" value={editingImageUrl} onChange={(e) => setEditingImageUrl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && handleSaveEditImageUrl()} placeholder="https://..." style={{ fontSize: "0.8rem" }} autoFocus />
                          <button type="button" onClick={handleSaveEditImageUrl} className="btn btn-sm btn-warning flex-shrink-0">
                            Save
                          </button>
                        </div>
                        {imageError && (
                          <div className="mt-1 text-danger" style={{ fontSize: "0.75rem" }}>
                            {imageError}
                          </div>
                        )}
                      </div>
                    )}

                    {imageError && addImageMode === null && editingImageId === null && (
                      <div className="mt-1 text-danger" style={{ fontSize: "0.75rem" }}>
                        {imageError}
                      </div>
                    )}
                  </div>

                  {/* Equal-width inventory field rows */}
                  {!isLocation && !isAsset ? (
                    <div className="mb-2">
                      <div className={`text-center w-50 py-1 rounded fw-medium small ${isLowStock ? "bg-danger bg-opacity-10 text-danger" : "bg-success bg-opacity-10 text-success"}`}>{isLowStock ? "Low Stock" : "In Stock"}</div>
                    </div>
                  ) : (
                    <div className="d-flex flex-column gap-2 mb-2">
                      <div className="align-items-center d-flex gap-2 text-success">
                        <CheckCircleSolid className="ui-icon-5" />
                        <div>
                          <div className="fw-medium">Status: OK</div>
                          <div className="ui-small-muted">{isLocation ? "Locations" : "Assets"} do not track stock</div>
                        </div>
                      </div>
                    </div>
                  )}

                  <div className={inventoryRowClass}>
                    {!isLocation && !isAsset && (
                      <div className="form-floating position-relative" style={equalFieldStyle}>
                        <InputNumber
                          id="min_stock_level"
                          name="min_stock_level"
                          value={formData.min_stock_level ?? ""}
                          onChange={handleChange}
                          placeholder={formData.auto_min_stock_level ? "Learning from usage" : "Min Count"}
                          min="0"
                          step={isResource ? "0.01" : "1"}
                          disabled={formData.auto_min_stock_level}
                        />
                        <label htmlFor="min_stock_level">{isResource ? "Min" : "Min"}</label>
                      </div>
                    )}
                    {!isLocation && !isAsset && (
                      <div className="form-floating" style={equalFieldStyle}>
                        <InputNumber id="quantity" name="quantity" value={effectiveStock} readOnly placeholder="Current Count" min="0" />
                        <label htmlFor="quantity">Count</label>
                      </div>
                    )}
                    <div className="form-floating" style={equalFieldStyle}>
                      <InputNumber id="detail_cost" name="cost" value={formData.cost} onChange={handleChange} placeholder="Cost" step="0.01" min="0" />
                      <label htmlFor="detail_cost">Cost</label>
                    </div>
                    <div className="form-floating" style={equalFieldStyle}>
                      <InputNumber id="detail_price" name="price" value={formData.price} onChange={handleChange} placeholder="Price" step="0.01" min="0" />
                      <label htmlFor="detail_price">Price</label>
                    </div>
                  </div>
                  {!isLocation && !isAsset && (
                    <>
                      <div className={inventoryRowClass}>
                        <div style={equalFieldStyle}>
                          <Dropdown_InventoryPurchaseUnit id="detail-purchase-unit" value={formData.purchase_unit} onChange={handleChange} />
                        </div>
                        <div className="form-floating" style={equalFieldStyle}>
                          <InputNumber id="detail-units-per-purchase-unit" name="units_per_purchase_unit" value={formData.units_per_purchase_unit} onChange={handleChange} min="1" step="1" placeholder="Stock units per package" />
                          <label htmlFor="detail-units-per-purchase-unit">Stock per unit</label>
                        </div>
                      </div>
                    </>
                  )}
                  {isResource && (
                    <div className="form-floating mb-2">
                      <InputText id="detail-stock-unit" name="stock_unit" value={formData.stock_unit} onChange={handleChange} placeholder="Stock unit" />
                      <label htmlFor="detail-stock-unit">Stock unit</label>
                    </div>
                  )}
                  {!isLocation && !isAsset && (
                    <div className="form-check mb-2">
                      <InputCheckbox
                        id="detail-auto-stock-threshold"
                        checked={formData.auto_min_stock_level}
                        onChange={(e) =>
                          setFormData((previous) => ({
                            ...previous,
                            auto_min_stock_level: e.target.checked,
                            min_stock_level: e.target.checked ? null : (previous.min_stock_level ?? 10),
                          }))
                        }
                      />
                      <label htmlFor="detail-auto-stock-threshold" className="form-check-label">
                        Set threshold from usage history
                      </label>
                    </div>
                  )}
                  {!isLocation && !isAsset && (
                    <div className="d-flex justify-content-end mb-2">
                      <button
                        type="button"
                        className="btn btn-outline-primary btn-sm"
                        onClick={() => {
                          setStockAdjustmentError("");
                          setStockAdjustmentDelta("");
                          setStockAdjustmentReason("");
                          setStockAdjustmentCost("");
                          setIsStockAdjustmentOpen(true);
                        }}
                      >
                        Adjust stock
                      </button>
                    </div>
                  )}
                  {featuresPriceRange && (
                    <div className="fw-semibold mb-2 mt-1 small text-primary">{featuresPriceRange.min === featuresPriceRange.max ? `Feature price: $${featuresPriceRange.min.toFixed(2)}` : `From $${featuresPriceRange.min.toFixed(2)} to $${featuresPriceRange.max.toFixed(2)}`}</div>
                  )}

                  <div className={inventoryRowClass}>
                    <Dropdown_Custom
                      id="detail_cost_type"
                      name="cost_type"
                      floatingLabel="Cost Type"
                      value={formData.cost_type}
                      onChange={handleChange}
                      style={equalFieldStyle}
                      options={[
                        { value: "one_time", label: "One-Time Purchase" },
                        { value: "recurring", label: "Recurring Rental" },
                      ]}
                    />
                    <div className="form-floating" style={equalFieldStyle}>
                      <InputText id="detail_name" name="name" value={formData.name} onChange={handleChange} placeholder="Name" required />
                      <label htmlFor="detail_name">Name *</label>
                    </div>
                  </div>

                  {!isLocation ? (
                    <div className={inventoryRowClass}>
                      <Dropdown_Custom
                        id="detail_location"
                        name="location"
                        floatingLabel="Location"
                        value={formData.location || ""}
                        onChange={handleChange}
                        style={equalFieldStyle}
                        options={[{ value: "", label: "Select location" }, ...availableLocations.map((location) => ({ value: location, label: location }))]}
                      />

                      <div className="form-floating position-relative" style={equalFieldStyle}>
                        <InputText id="detail_sku" name="sku" value={formData.sku} onChange={handleChange} placeholder="Serial Number" style={!isSalesMode ? { paddingRight: "2.5rem" } : undefined} />
                        <label htmlFor="detail_sku">Serial Number</label>
                        {!isSalesMode && (
                          <button type="button" onClick={handleOpenScanner} className="btn btn-link btn-sm m-0 p-0 position-absolute top-50 translate-middle-y app-input-icon-btn" style={{ right: "0.25rem" }} title="Scan Barcode">
                            <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                              <path d="M1.5 1a.5.5 0 0 0-.5.5v4a.5.5 0 0 1-1 0v-4A1.5 1.5 0 0 1 1.5 0h4a.5.5 0 0 1 0 1zM10 .5a.5.5 0 0 1 .5-.5h4A1.5 1.5 0 0 1 16 1.5v4a.5.5 0 0 1-1 0v-4a.5.5 0 0 0-.5-.5h-4a.5.5 0 0 1-.5-.5M.5 10a.5.5 0 0 1 .5.5v4a.5.5 0 0 0 .5.5h4a.5.5 0 0 1 0 1h-4A1.5 1.5 0 0 1 0 14.5v-4a.5.5 0 0 1 .5-.5m15 0a.5.5 0 0 1 .5.5v4a1.5 1.5 0 0 1-1.5 1.5h-4a.5.5 0 0 1 0-1h4a.5.5 0 0 0 .5-.5v-4a.5.5 0 0 1 .5-.5" />
                              <path d="M3 8.5a.5.5 0 0 1 .5-.5h9a.5.5 0 0 1 0 1h-9a.5.5 0 0 1-.5-.5" />
                            </svg>
                          </button>
                        )}
                      </div>
                    </div>
                  ) : null}
                </div>

                {scanError && <div className="alert alert-danger mb-2 mt-0 py-1 small">{scanError}</div>}

                <div className={inventoryRowClass}>
                  <Dropdown_Custom
                    id="detail_type"
                    name="type"
                    floatingLabel="Type"
                    value={formData.type}
                    onChange={handleChange}
                    style={equalFieldStyle}
                    options={[
                      { value: "PRODUCT", label: "Product" },
                      { value: "BUNDLE", label: "Bundle" },
                      { value: "MIX", label: "Mix" },
                      { value: "RESOURCE", label: "Resource" },
                      { value: "ASSET", label: "Asset" },
                      { value: "LOCATION", label: "Location" },
                      { value: "ITEM", label: "Item" },
                    ]}
                  />
                  <div className="form-floating" style={equalFieldStyle}>
                    <InputDate id="detail_date_of_purchase" name="date_of_purchase" value={formData.date_of_purchase} onChange={handleChange} placeholder="Date of Purchase" />
                    <label htmlFor="detail_date_of_purchase">Purchase Date</label>
                  </div>
                </div>

                <div className={inventoryRowClass}>
                  <Dropdown_Custom
                    id="detail_supplier"
                    name="supplier_id"
                    floatingLabel="Supplier"
                    value={formData.supplier_id || ""}
                    onChange={handleChange}
                    style={equalFieldStyle}
                    options={[{ value: "", label: "— None —" }, ...availableSuppliers.map((s) => ({ value: String(s.id), label: s.name }))]}
                    searchable
                    onCreateFromSearch={handleCreateSupplierFromSearch}
                    createButtonTitle="Add supplier"
                  />
                  <div className="form-floating" style={equalFieldStyle}>
                    <InputDate id="detail_date_of_sale" name="date_of_sale" value={formData.date_of_sale} onChange={handleChange} placeholder="Date of Sale" />
                    <label htmlFor="detail_date_of_sale">Sale Date</label>
                  </div>
                </div>
                {saleDateError && <div className="alert alert-danger mb-2 mt-1 py-1 small">{saleDateError}</div>}

                {String(formData.type || "").toUpperCase() !== "LOCATION" && (
                  <div className="mb-2 mt-2">
                    <Dropdown_Custom id="detail_category" name="category" floatingLabel="Category" value={formData.category || ""} onChange={handleChange} options={[{ value: "", label: "— None —" }, ...itemCategories.map((category) => ({ value: category.name, label: category.name }))]} />
                  </div>
                )}
              </form>

              {/* Descriptive Features — most types, shown after item is saved */}
              {item?.id && !isResource && !isLocation && !isService && <FeatureSection inventoryId={item.id} onStockChange={setFeatureStock} onPriceRangeChange={setFeaturesPriceRange} onFeaturesChanged={onStockAdjusted} />}

              {/* Asset Unit Management — ASSET type only */}
              {item?.id && isAsset && <AssetUnitsPanel assetId={item.id} perPage={assetUnitsPerPage} />}

              {/* Production Setup — PRODUCT type only */}
              {item?.id && upperType === "PRODUCT" && <ProductionRelationsPanel productId={item.id} />}

              {/* Bundle Components — BUNDLE type only */}
              {item?.id && isBundle && <BundleComponentsPanel bundleId={item.id} />}

              {/* Mix Setup — MIX type only */}
              {item?.id && isMix && <MixSetupPanel mixId={item.id} />}

              <hr className="my-2" />
              <div className="border-0 form-floating mb-4 pb-4">
                <InputTextarea id="detail_description" name="description" rows={6} value={formData.description} onChange={(e) => setFormData((prev) => ({ ...prev, description: e.target.value }))} className="ui-description-textarea" placeholder="Description" />
                <label htmlFor="detail_description">Description</label>
              </div>
            </>
          )}
        </div>

        {/* Footer with Action Buttons */}
        <div className="app-footer-padding app-form-footer app-standard-footer ui-form-footer-shell">
          <div className="w-100">
            {!isSalesMode ? (
              <Footer_Actions
                start={<Button_Toolbar icon={CheckIcon} label="Save" onClick={handleUpdateInventory} className="btn-outline-secondary" title="Save changes" />}
                center={<Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={onClose} className="btn-outline-secondary" title="Cancel" />}
              />
            ) : (
              <Footer_Actions
                start={canAddToCart ? <Button_Toolbar icon={PlusIcon} label="Add" onClick={handleAddToCart} className="btn-primary" title="Add to cart" /> : null}
                center={<Button_Toolbar icon={XMarkIcon} label="Close" onClick={onClose} className="btn-outline-secondary" title="Close" />}
              />
            )}
          </div>
        </div>
      </div>

      <Modal isOpen={isScannerOpen} onClose={() => setIsScannerOpen(false)} title="Scan Barcode" centered={true}>
        <Scanner_Barcode onDetected={handleBarcodeDetected} onCancel={() => setIsScannerOpen(false)} />
      </Modal>

      {isCameraOpen && <Widget_Camera onCapture={handlePhotoCapture} onCancel={() => setIsCameraOpen(false)} />}

      <Modal
        isOpen={isStockAdjustmentOpen}
        onClose={() => {
          if (!stockAdjustmentSaving) setIsStockAdjustmentOpen(false);
        }}
        title="Adjust Stock"
        centered
        footer={
          <Footer_Actions
            start={<Button_Toolbar icon={CheckIcon} label={stockAdjustmentSaving ? "Applying…" : "Apply adjustment"} onClick={handleStockAdjustment} className="btn-primary" disabled={stockAdjustmentSaving} />}
            center={<Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={() => setIsStockAdjustmentOpen(false)} className="btn-outline-secondary" disabled={stockAdjustmentSaving} />}
          />
        }
      >
        <div className="mb-2">
          <label className="form-label" htmlFor="stock-adjustment-delta">
            Quantity change (+ or -)
          </label>
          <InputNumber id="stock-adjustment-delta" value={stockAdjustmentDelta} onChange={(e) => setStockAdjustmentDelta(e.target.value)} step={isResource ? "0.01" : "1"} />
          <div className="form-text">
            Current stock: {effectiveStock}
            {formData.stock_unit ? ` ${formData.stock_unit}` : ""}. The adjustment cannot reduce stock below zero.
          </div>
        </div>
        {Number(stockAdjustmentDelta) > 0 && (
          <div className="mb-2">
            <label className="form-label" htmlFor="stock-adjustment-cost">
              Unit cost (optional)
            </label>
            <InputNumber id="stock-adjustment-cost" value={stockAdjustmentCost} onChange={(e) => setStockAdjustmentCost(e.target.value)} min="0" step="0.01" />
            <div className="form-text">Leave blank to use the item's current cost, when available.</div>
          </div>
        )}
        <div className="mb-2">
          <label className="form-label" htmlFor="stock-adjustment-reason">
            Reason
          </label>
          <InputTextarea id="stock-adjustment-reason" rows={3} value={stockAdjustmentReason} onChange={(e) => setStockAdjustmentReason(e.target.value)} maxLength={1000} />
        </div>
        {stockAdjustmentError && <div className="alert alert-danger mb-0 py-2">{stockAdjustmentError}</div>}
      </Modal>
    </Modal>
  );
}
