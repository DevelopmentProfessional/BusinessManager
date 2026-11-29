/*
 * ============================================================
 * FILE: Inventory.jsx
 *
 * PURPOSE:
 *   Displays and manages the business inventory list. Allows users to view,
 *   search, filter, create, edit, and delete inventory items (Products, Resources,
 *   Assets, Locations, and generic Items). Access is gated by role permissions.
 *
 * FUNCTIONAL PARTS:
 *   [1]  Imports              — React, router, icons, store, API, and component imports
 *   [2]  State & Refs         — Editing target, search term, type/stock filter toggles, scroll ref
 *   [3]  Lifecycle            — One-shot data fetch on mount; auto-scroll to bottom on data change
 *   [4]  Data Loading         — loadInventoryData fetches all inventory items from the API
 *   [5]  CRUD Handlers        — handleUpdateInventory, handleOpenBulkImport, handleSubmitUpdate,
 *                               handleBulkImportItems, handleDeleteItem
 *   [6]  Display Utilities    — getItemTypeLabel, isLocationOrAsset,
 *                               isLowStock, getTypeFilterButtonClass, getStockFilterButtonClass
 *                               — badge variants via colorMapping.js utilities
 *   [7]  Derived Data         — filteredInventory memoized from search, type, and stock filters
 *   [8]  Render               — Header, error banner, upside-down scrollable table, footer
 *                               controls (search, Add, Type filter, Stock filter), and modals
 *
 * CHANGE LOG — all modifications to this file must be recorded here:
 *   Format : YYYY-MM-DD | Author | Description
 *   ─────────────────────────────────────────────────────────────
 *   2026-03-01 | Claude  | Added section comments and top-level documentation
 *   2026-03-07 | Copilot | Added type filter help popover trigger (`?`) in footer dropdown
 *   2026-03-19 | GitHub Copilot | Replaced single-add with spreadsheet-style bulk import modal flow
 *   2026-07-24 | GitHub Copilot | Switched delete to a selection-first bulk action and removed single-item delete from inventory row/edit flows
 *   2026-09-11 | GitHub Copilot | Removed dead inventory delete/UI imports and aligned memo dependencies for ESLint
 *   2026-11-15 | GitHub Copilot | Moved shared document icons to the application icon boundary
 *   2026-11-15 | GitHub Copilot | Removed the inventory template table column and its row action
 * ============================================================
 */

// ─── 1 IMPORTS ─────────────────────────────────────────────────────────────────
import React, { useCallback, useEffect, useState, useMemo, useRef } from "react";
import { S } from "../utils/strings";
import { itemTypeVariant, stockVariant } from "../utils/colorMapping";
import Badge from "./components/badges/Badge";
import useFetchOnce from "../services/useFetchOnce";
import usePagePermission from "../services/usePagePermission";
import useViewMode from "../services/useViewMode";
import { showConfirm } from "../services/showConfirm";
import PageLayout from "./components/layout/Page_Layout";
import PageTableFooter from "./components/footers/Page_TableFooter";
import PageTableHeader from "./components/tables/Page_TableHeader";
import PageTableRow from "./components/tables/Page_TableRow";
import { PlusIcon, TagIcon, CircleStackIcon, XMarkIcon, Cog6ToothIcon, PencilSquareIcon, TrashIcon, DocumentTextIcon } from "../../../Shared/icons";
import Filter_Menu from "./components/dropdowns/Filter_Menu";
import Modal_MultiEdit from "./components/modals/Modal_MultiEdit";
import Button_Toolbar from "./components/buttons/Button_Toolbar";
import Button_Icon from "./components/buttons/Button_Icon";
import useStore from "../services/useStore";
import api, { inventoryAPI, featuresAPI, assetUnitsAPI, bundleAPI, mixAPI, inventoryCategoriesAPI } from "../services/api";
import Modal_Detail_Item from "./components/modals/Modal_ItemDetail";
import Gate_Permission from "./components/layout/Gate_Permission";
import Modal_Bulk_Import_Items from "./components/modals/Modal_ImportItems";
import Modal_Inventory_AddItem from "./components/modals/Modal_Inventory_AddItem";
import Modal_Inventory_Settings from "./components/modals/Modal_Inventory_Settings";
import Modal_ManageLookup from "./components/modals/Modal_ManageLookup";
import Modal_InventoryFeatures from "./components/modals/Modal_InventoryFeatures";
import Modal_TemplateUse from "./components/modals/Modal_TemplateUse";
import Inventory_RowDetail from "./components/tables/Inventory_RowDetail";
import Toggle_MultiSelectIcon from "./components/buttons/Toggle_MultiSelectIcon";
import { EmptyState, LoadingSpinner } from "./components/feedback";
import { sortItemsAlphabetically } from "../utils/displaySort";
import { usePageTableSettings, getTextSizeStyle } from "../services/useTableSettings";

const ASSET_UNITS_PAGE_SIZE_KEY = "inventory_asset_units_page_size";
const ASSET_UNITS_PAGE_SIZE_OPTIONS = [10, 25, 50, 100];

export default function Inventory() {
  // ─── 2 PERMISSION GUARD ──────────────────────────────────────────────────────
  const { inventory, setInventory, loading, setLoading, error, setError, clearError, isModalOpen, modalContent, openModal, closeModal, hasPermission, user: currentUser } = useStore();

  // Use the permission refresh hook

  usePagePermission("inventory");

  // ─── 3 STATE & REFS ──────────────────────────────────────────────────────────
  const [editingInventory, setEditingInventory] = useState(null);
  const [featureSummary, setFeatureSummary] = useState({}); // { [inventory_id]: { feature_names, price_min, price_max } }
  const [showBulkImport, setShowBulkImport] = useState(false);
  const [showAddItemModal, setShowAddItemModal] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [typeFilter, setTypeFilter] = useState([]); // multi-select: [] = all, else subset of 'PRODUCT', 'RESOURCE', 'ASSET', ...
  const [stockFilter, setStockFilter] = useState("all"); // 'all', 'low', 'ok'
  const [isTypeFilterOpen, setIsTypeFilterOpen] = useState(false);
  const [isStockFilterOpen, setIsStockFilterOpen] = useState(false);
  const [assetUnitCounts, setAssetUnitCounts] = useState({});
  const [showPageControls, setShowPageControls] = useState(false);
  const [assetUnitsPerPage, setAssetUnitsPerPage] = useState(() => {
    const saved = parseInt(localStorage.getItem(ASSET_UNITS_PAGE_SIZE_KEY) || "", 10);
    return ASSET_UNITS_PAGE_SIZE_OPTIONS.includes(saved) ? saved : 25;
  });
  const [inventoryCategories, setInventoryCategories] = useState([]);
  const [showCategoryManager, setShowCategoryManager] = useState(false);
  const [showFeatureManager, setShowFeatureManager] = useState(false);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const selectionMode = selectedIds.size > 0;
  const [showMultiEdit, setShowMultiEdit] = useState(false);
  const [multiSaving, setMultiSaving] = useState(false);
  const [catalogueItems, setCatalogueItems] = useState(null);
  const [sortColumn, setSortColumn] = useState("name");
  const [sortAsc, setSortAsc] = useState(true);
  const { isTrainingMode } = useViewMode();
  const { settings: pageSettings, savePageSettings } = usePageTableSettings("inventory");
  const [pendingSettings, setPendingSettings] = useState(pageSettings);

  useEffect(() => {
    if (showPageControls) {
      setPendingSettings(pageSettings);
    }
  }, [showPageControls, pageSettings]);

  const scrollRef = useRef(null);

  const multiEditFields = useMemo(() => {
    const clearOption = { value: "__CLEAR__", label: "— Clear value —" };
    const locations = [...new Set(inventory.flatMap((item) => [item.location, (item.type || "").toUpperCase() === "LOCATION" ? item.name : ""]).filter(Boolean))].sort((a, b) => a.localeCompare(b));
    const categories = [...new Set(inventory.map((item) => item.category).filter(Boolean))].sort((a, b) => a.localeCompare(b));

    return [
      {
        key: "type",
        label: "Type",
        type: "select",
        options: [
          { value: "PRODUCT", label: "Product" },
          { value: "BUNDLE", label: "Bundle" },
          { value: "MIX", label: "Mix" },
          { value: "RESOURCE", label: "Resource" },
          { value: "ASSET", label: "Asset" },
          { value: "LOCATION", label: "Location" },
          { value: "ITEM", label: "Item" },
        ],
      },
      { key: "location", label: "Location", type: "select", options: [{ value: "", label: "— Leave unchanged —" }, clearOption, ...locations.map((location) => ({ value: location, label: location }))] },
      { key: "min_stock_level", label: "Min Stock Level", type: "number", placeholder: "e.g. 10", min: 0 },
      { key: "category", label: "Category", type: "select", options: [{ value: "", label: "— Leave unchanged —" }, clearOption, ...categories.map((category) => ({ value: category, label: category }))] },
      {
        key: "cost_type",
        label: "Cost Type",
        type: "select",
        options: [
          { value: "one_time", label: "One-time" },
          { value: "recurring", label: "Recurring" },
        ],
      },
    ];
  }, [inventory]);

  const typeFilterOptions = useMemo(
    () => [
      {
        value: "all",
        label: "All Types",
        description: "Shows every inventory item type together (Products, Resources, Assets, Locations, and Items). Use this to clear type filtering.",
      },
      {
        value: "PRODUCT",
        label: "Products",
        description: "Shows sellable product records only. New inventory entries saved as Product appear when this filter is selected.",
      },
      {
        value: "RESOURCE",
        label: "Resources",
        description: "Shows consumable/internal resource items used by the business. Use this to review stock for resources only.",
      },
      {
        value: "ASSET",
        label: "Assets",
        description: "Shows long-term business assets (equipment/property style items). Asset entries appear here when this filter is active.",
      },
      {
        value: "LOCATION",
        label: "Locations",
        description: "Shows location-type inventory records only. Use this when managing location entries separately from stock items.",
      },
      {
        value: "ITEM",
        label: "Items",
        description: "Shows generic item records that are not categorized as Product, Resource, Asset, or Location.",
      },
      {
        value: "BUNDLE",
        label: "Bundles",
        description: "Shows bundle items — pre-defined sets of products sold together at a fixed price. When a bundle is sold, each component product's stock decrements automatically.",
      },
      {
        value: "MIX",
        label: "Mixes",
        description: "Shows mix items — client picks a fixed number of products from a predefined list (e.g. any 10 blankets). Supports per-product maximums and fixed or percentage pricing.",
      },
    ],
    []
  );

  const stockFilterOptions = useMemo(
    () => [
      {
        value: "all",
        label: "All Stock",
        description: "Shows every inventory record regardless of stock level.",
      },
      {
        value: "low",
        label: "Low Stock",
        description: "Shows only items that are at or below minimum stock level.",
      },
      {
        value: "ok",
        label: "In Stock",
        description: "Shows items currently above minimum stock level and considered stocked.",
      },
    ],
    []
  );

  const sortedTypeFilterOptions = useMemo(() => {
    const pinned = typeFilterOptions.find((option) => option.value === "all");
    const rest = sortItemsAlphabetically(
      typeFilterOptions.filter((option) => option.value !== "all"),
      ["label"]
    );
    return pinned ? [pinned, ...rest] : rest;
  }, [typeFilterOptions]);

  const sortedStockFilterOptions = useMemo(() => {
    const pinned = stockFilterOptions.find((option) => option.value === "all");
    const rest = sortItemsAlphabetically(
      stockFilterOptions.filter((option) => option.value !== "all"),
      ["label"]
    );
    return pinned ? [pinned, ...rest] : rest;
  }, [stockFilterOptions]);

  // ─── 4 LIFECYCLE / EFFECTS ───────────────────────────────────────────────────
  useFetchOnce(() => {
    loadInventoryData();
    loadInventoryCategories();
  });

  const loadInventoryCategories = async () => {
    try {
      const res = await inventoryCategoriesAPI.getAll();
      setInventoryCategories(res?.data || []);
    } catch (err) {
      console.warn("Failed to load inventory categories:", err);
    }
  };

  // ─── 5 DATA LOADING ──────────────────────────────────────────────────────────
  const loadInventoryData = async () => {
    setLoading(true);
    try {
      const [inventoryRes, summaryRes] = await Promise.all([inventoryAPI.getAll(), featuresAPI.getInventorySummary().catch(() => ({ data: {} }))]);

      // Handle both direct data and response.data formats
      const inventoryData = inventoryRes?.data ?? inventoryRes;
      const summaryData = summaryRes?.data ?? summaryRes ?? {};

      if (Array.isArray(inventoryData)) {
        setInventory(inventoryData);

        const assets = inventoryData.filter((item) => (item?.type || "").toUpperCase() === "ASSET" && item?.id);
        if (assets.length > 0) {
          try {
            const counts = await Promise.all(
              assets.map(async (asset) => {
                const res = await assetUnitsAPI.list(asset.id);
                const list = res?.data ?? res ?? [];
                return [asset.id, Array.isArray(list) ? list.length : 0];
              })
            );
            setAssetUnitCounts(Object.fromEntries(counts));
          } catch {
            setAssetUnitCounts({});
          }
        } else {
          setAssetUnitCounts({});
        }
      } else {
        console.error("Invalid inventory data format:", inventoryData);
        setInventory([]);
        setAssetUnitCounts({});
      }

      setFeatureSummary(typeof summaryData === "object" ? summaryData : {});
      clearError();
    } catch (err) {
      setError("Failed to load inventory data");
      console.error("Error loading inventory:", err);
      setInventory([]);
    } finally {
      setLoading(false);
    }
  };

  // ─── 6 CRUD HANDLERS ─────────────────────────────────────────────────────────
  const handleUpdateInventory = (inventoryItem) => {
    if (!hasPermission("inventory", "write")) {
      setError("You do not have permission to update inventory");
      return;
    }
    setEditingInventory(inventoryItem);
    openModal("inventory-form");
  };

  const handleOpenBulkImport = () => {
    if (!hasPermission("inventory", "write")) {
      setError("You do not have permission to import items");
      return;
    }
    setShowBulkImport(true);
  };

  const handleOpenAddItem = () => {
    if (!hasPermission("inventory", "write")) {
      setError("You do not have permission to add items");
      return;
    }
    setShowAddItemModal(true);
  };

  const handleCreateInventory = async (createData) => {
    try {
      await inventoryAPI.create(createData);
      await loadInventoryData();
      setShowAddItemModal(false);
      clearError();
    } catch (err) {
      const detail = err?.response?.data?.detail || err?.message || "Failed to create inventory item";
      setError(String(detail));
    }
  };

  const handleCreateInventoryWithExtras = async (createData, extras = {}) => {
    try {
      const createResponse = await inventoryAPI.create(createData);
      const createdItem = createResponse?.data ?? createResponse;

      if (createdItem?.id && extras.pendingPhoto) {
        await inventoryAPI.uploadImageFile(createdItem.id, extras.pendingPhoto, true);
      }

      if (createdItem?.id && createData.type === "BUNDLE" && Array.isArray(extras.bundleComponents) && extras.bundleComponents.length > 0) {
        await Promise.all(extras.bundleComponents.map((component) => bundleAPI.addComponent(createdItem.id, component.id, parseFloat(component.quantity) || 1)));
      }

      if (createdItem?.id && createData.type === "MIX") {
        if (extras.mixConfig) {
          await mixAPI.saveConfig({
            inventory_id: createdItem.id,
            total_quantity: parseInt(extras.mixConfig.total_quantity, 10) || 10,
            has_max_per_product: extras.mixConfig.max_per_product != null,
            max_per_product: extras.mixConfig.max_per_product ?? null,
          });
        }

        if (Array.isArray(extras.mixComponents) && extras.mixComponents.length > 0) {
          await Promise.all(extras.mixComponents.map((component) => mixAPI.addComponent(createdItem.id, component.id, component.max_quantity ?? null)));
        }
      }

      await loadInventoryData();
      setShowAddItemModal(false);
      clearError();
    } catch (err) {
      const detail = err?.response?.data?.detail || err?.message || "Failed to create inventory item";
      setError(String(detail));
    }
  };

  const handleSubmitUpdate = async (inventoryId, updateData) => {
    try {
      await inventoryAPI.update(inventoryId, updateData);
      loadInventoryData();
      closeModal();
      clearError();
    } catch (err) {
      const detail = err?.response?.data?.detail || err?.message || "Failed to update inventory";
      setError(String(detail));
      console.error("Inventory update error:", err?.response || err);
    }
  };

  const handleBulkImportItems = async (rows) => {
    const res = await inventoryAPI.bulkImport(rows);
    await loadInventoryData();
    setShowBulkImport(false);
    clearError();
    return res?.data ?? res;
  };

  // ─── 7 DISPLAY UTILITIES ─────────────────────────────────────────────────────
  const getItemTypeLabel = (type) => {
    const labels = {
      PRODUCT: "Product",
      RESOURCE: "Resource",
      ASSET: "Asset",
      LOCATION: "Location",
      ITEM: "Item",
      BUNDLE: "Bundle",
      MIX: "Mix",
      product: "Product",
      resource: "Resource",
      asset: "Asset",
      location: "Location",
      item: "Item",
    };
    return labels[type] || type || "Product";
  };

  // Location and Asset items always have "OK" status
  const isLocationOrAsset = useCallback((item) => {
    const upperType = (item.type || "").toUpperCase();
    return upperType === "LOCATION" || upperType === "ASSET";
  }, []);

  const isLowStock = useCallback(
    (item) => {
      // Location and Asset items are always "OK"
      if (isLocationOrAsset(item)) return false;
      return item.min_stock_level != null && item.quantity <= item.min_stock_level;
    },
    [isLocationOrAsset]
  );

  const getTypeFilterButtonClass = () => {
    if (typeFilter.length === 0) return "btn-app-secondary";
    if (typeFilter.length > 1) return "bg-primary-600 text-white";
    if (typeFilter[0] === "RESOURCE") return "bg-blue-600 text-white";
    if (typeFilter[0] === "ASSET") return "bg-purple-600 text-white";
    if (typeFilter[0] === "LOCATION") return "bg-teal-600 text-white";
    if (typeFilter[0] === "ITEM") return "bg-orange-500 text-white";
    return "bg-gray-600 text-white"; // PRODUCT
  };

  const getStockFilterButtonClass = () => {
    if (stockFilter === "low") return "bg-orange-700 text-white";
    if (stockFilter === "ok") return "bg-green-600 text-white";
    return "btn-app-secondary";
  };

  const getPriceDisplay = (item) => {
    const s = featureSummary[item.id];
    if (s?.price_min != null && s?.price_max != null) {
      return s.price_min === s.price_max ? `$${s.price_min.toFixed(2)}` : `$${s.price_min.toFixed(2)}â€“$${s.price_max.toFixed(2)}`;
    }
    const price = Number(item.price);
    if (item.price === undefined || item.price === null || item.price === "" || Number.isNaN(price) || price <= 0) return null;
    return `$${price.toFixed(2)}`;
  };

  const getCountDisplay = useCallback(
    (item) => {
      const isAsset = (item?.type || "").toUpperCase() === "ASSET";
      if (isAsset) {
        const assetCount = assetUnitCounts[item.id];
        if (typeof assetCount === "number") return assetCount;
      }
      return item.quantity ?? 0;
    },
    [assetUnitCounts]
  );
  const formatCountDisplay = (item) => {
    const quantity = getCountDisplay(item);
    const formatted = Number(quantity).toLocaleString(undefined, { maximumFractionDigits: 4 });
    return item.stock_unit ? `${formatted} ${item.stock_unit}` : formatted;
  };

  const handleDeleteSelectedInv = async () => {
    if (selectedIds.size === 0) return;
    if (!hasPermission("inventory", "delete")) {
      setError("You do not have permission to delete items");
      return;
    }
    if (!(await showConfirm(`Delete ${selectedIds.size} selected item${selectedIds.size !== 1 ? "s" : ""}?`))) return;

    setMultiSaving(true);
    try {
      await Promise.all([...selectedIds].map((id) => inventoryAPI.delete(id)));
      await loadInventoryData();
      clearSelectionInv();
      clearError();
    } catch (err) {
      const detail = err?.response?.data?.detail || err?.message || "Failed to delete selected items";
      setError(String(detail));
    } finally {
      setMultiSaving(false);
    }
  };

  // ─── 8 DERIVED / FILTERED DATA ───────────────────────────────────────────────
  // Filtered inventory based on search, type, and stock filters
  const filteredInventory = useMemo(() => {
    return inventory.filter((inv) => {
      // Search filter (name or SKU) - inventory now has these fields directly
      if (searchTerm) {
        const term = searchTerm.toLowerCase();
        const matchesName = (inv.name || "").toLowerCase().includes(term);
        const matchesSku = (inv.sku || "").toLowerCase().includes(term);
        if (!matchesName && !matchesSku) return false;
      }

      // Type filter — item passes when it matches any selected type
      if (typeFilter.length > 0) {
        const itemType = (inv.type || "PRODUCT").toUpperCase();
        if (!typeFilter.includes(itemType)) return false;
      }

      // Stock filter
      if (stockFilter === "low" && !isLowStock(inv)) return false;
      if (stockFilter === "ok" && isLowStock(inv)) return false;

      return true;
    });
  }, [inventory, searchTerm, typeFilter, stockFilter, isLowStock]);

  const toggleSelectInv = (id) =>
    setSelectedIds((prev) => {
      const n = new Set(prev);
      n.has(id) ? n.delete(id) : n.add(id);
      return n;
    });
  const allVisibleSelectedInv = filteredInventory.length > 0 && filteredInventory.every((i) => selectedIds.has(i.id));
  const handleSelectAllInv = () => {
    if (allVisibleSelectedInv) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(filteredInventory.map((i) => i.id)));
    }
  };
  const clearSelectionInv = () => {
    setSelectedIds(new Set());
  };

  const handleSort = (column) => {
    if (sortColumn === column) {
      setSortAsc(!sortAsc);
    } else {
      setSortColumn(column);
      setSortAsc(true);
    }
  };

  const handleAssetUnitsPerPageChange = (value) => {
    const next = parseInt(value, 10);
    if (!ASSET_UNITS_PAGE_SIZE_OPTIONS.includes(next)) return;
    setAssetUnitsPerPage(next);
    localStorage.setItem(ASSET_UNITS_PAGE_SIZE_KEY, String(next));
  };

  const sortedAndFiltered = useMemo(() => {
    let sorted = [...filteredInventory];
    if (sortColumn) {
      sorted.sort((a, b) => {
        let aVal, bVal;
        if (sortColumn === "name") {
          aVal = (a.name || "").toLowerCase();
          bVal = (b.name || "").toLowerCase();
        } else if (sortColumn === "type") {
          aVal = (a.type || "").toLowerCase();
          bVal = (b.type || "").toLowerCase();
        } else if (sortColumn === "count") {
          aVal = getCountDisplay(a);
          bVal = getCountDisplay(b);
        }
        if (aVal === bVal) return 0;
        const cmp = aVal < bVal ? -1 : 1;
        return sortAsc ? cmp : -cmp;
      });
    }
    return sorted;
  }, [filteredInventory, sortColumn, sortAsc, getCountDisplay]);

  const handleMultiEditSave = async (updates) => {
    setMultiSaving(true);
    try {
      const coerced = { ...updates };
      if ("min_stock_level" in coerced) {
        const parsedMinStock = parseFloat(coerced.min_stock_level);
        if (Number.isNaN(parsedMinStock)) delete coerced.min_stock_level;
        else coerced.min_stock_level = parsedMinStock;
      }
      for (const key of ["location", "category"]) {
        if (coerced[key] === "__CLEAR__") coerced[key] = null;
      }
      await Promise.all([...selectedIds].map((id) => inventoryAPI.update(id, coerced)));
      await loadInventoryData();
      setShowMultiEdit(false);
      clearSelectionInv();
    } catch {
      setError("Failed to update some items");
    } finally {
      setMultiSaving(false);
    }
  };

  // Scroll to bottom when data loads (to show newest items near footer)
  useEffect(() => {
    if (scrollRef.current && sortedAndFiltered.length > 0) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [sortedAndFiltered.length]);

  // ─── 9 RENDER ────────────────────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="align-items-center d-flex justify-content-center p-4">
        <LoadingSpinner label="Loading inventory" size="lg" />
      </div>
    );
  }

  return (
    <PageLayout title="Inventory" error={error} contentGravity="bottom" headerRight={<Button_Toolbar icon={Cog6ToothIcon} label="Settings" onClick={() => setShowPageControls(true)} className="btn-outline-secondary" title="Page settings" />}>
      <div className="d-flex flex-column flex-grow-1 min-h-0 overflow-hidden">
        {/* Container_Scrollable rows â€“ grow upwards from bottom (header sits above footer, like Employees) */}
        <div ref={scrollRef} className="app-page-scroll-surface bg-white d-flex dark:bg-gray-900 flex-column-reverse flex-grow-1 min-h-0 no-scrollbar overflow-auto">
          {sortedAndFiltered.length > 0 ? (
            <table className="app-main-page-table mb-0 table table-borderless table-hover w-100" style={getTextSizeStyle(pageSettings.textSize)}>
              <colgroup>
                <col className="app-col-select" />
                <col className="app-col-flex" />
                {pageSettings.showType !== false && <col className="app-col-action-80" />}
                {pageSettings.showStock !== false && <col className="app-col-action-60" />}
              </colgroup>
              <tbody>
                {sortedAndFiltered.map((inv, index) => {
                  let totalCols = 2;
                  if (pageSettings.showType !== false) totalCols++;
                  if (pageSettings.showStock !== false) totalCols++;

                  return (
                    <PageTableRow
                      key={inv.id || index}
                      onClick={() => !selectionMode && handleUpdateInventory(inv)}
                      name={<div className="fw-medium text-wrap-word">{inv.name}</div>}
                      colSpan={totalCols}
                    >
                      <td className="app-col-select app-select-icon-cell" onClick={(e) => e.stopPropagation()}>
                        <Toggle_MultiSelectIcon selected={selectedIds.has(inv.id)} onToggle={() => toggleSelectInv(inv.id)} title="Select item" />
                      </td>
                      <Inventory_RowDetail item={inv} priceDisplay={getPriceDisplay(inv)} featureNames={featureSummary[inv.id]?.feature_names || []} showPrice={pageSettings.showPrice !== false} showCost={pageSettings.showCost !== false} showCategory={pageSettings.showCategory !== false} showName={false} />

                      {/* Type */}
                      {pageSettings.showType !== false && (
                        <td className="main-page-table-data">
                          <Badge variant={itemTypeVariant(inv.type)} pill label={getItemTypeLabel(inv.type)} />
                        </td>
                      )}

                      {/* Count */}
                      {pageSettings.showStock !== false && (
                        <td className="main-page-table-data text-center">
                          <Badge variant={stockVariant(inv)} pill label={formatCountDisplay(inv)} />
                        </td>
                      )}
                    </PageTableRow>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <div className="align-items-center d-flex flex-grow-1 justify-content-center p-3">
              <EmptyState title="No inventory items found" description={S.noResults} className="justify-content-center" />
            </div>
          )}
        </div>

        {selectedIds.size > 0 && (
          <div className="align-items-center border-top d-flex flex-shrink-0 px-1 py-1" style={{ background: "rgba(var(--app-active-color-rgb),0.08)", borderColor: "rgba(var(--app-active-color-rgb),0.2)" }}>
            <div className="ui-flex-center-gap-2">
              <span className="fw-semibold ui-text-sm" style={{ color: "var(--app-active-color)" }}>
                {selectedIds.size} selected item{selectedIds.size !== 1 ? "s" : ""}
              </span>
              <Button_Icon
                icon={DocumentTextIcon}
                label="Use template"
                onClick={() => setCatalogueItems(inventory.filter((item) => selectedIds.has(item.id)))}
                title="Generate a document using templates available to Inventory"
              />
              <Gate_Permission page="inventory" permission="write">
                <Button_Icon icon={PencilSquareIcon} label="Edit selected items" variant="primary" onClick={() => setShowMultiEdit(true)} />
              </Gate_Permission>
              <Gate_Permission
                page="inventory"
                permission="delete"
                hide={false}
                fallback={<Button_Icon icon={TrashIcon} label="Delete selected items" variant="outline-danger" onClick={handleDeleteSelectedInv} disabled title="Deletion requires inventory:delete permission and an online connection" />}
              >
                <Button_Icon icon={TrashIcon} label="Delete selected items" variant="outline-danger" onClick={handleDeleteSelectedInv} disabled={multiSaving} />
              </Gate_Permission>
              <Button_Icon icon={XMarkIcon} label="Clear selection" variant="secondary" onClick={clearSelectionInv} />
            </div>
          </div>
        )}
        <PageTableHeader
          columns={[
            { label: <Toggle_MultiSelectIcon selected={allVisibleSelectedInv} onToggle={handleSelectAllInv} title="Select all visible items" />, className: "app-col-select p-0 text-center" },
            { label: "Item", className: "app-col-flex", sortKey: "name" },
            ...(pageSettings.showType !== false ? [{ label: "Type", className: "app-col-action-80", sortKey: "type" }] : []),
            ...(pageSettings.showStock !== false ? [{ label: "Count", className: "app-col-action-60", sortKey: "count" }] : []),
          ]}
          sortColumn={sortColumn}
          sortAsc={sortAsc}
          onSort={handleSort}
        />

        {/* Fixed bottom â€“ headers + controls */}
        <PageTableFooter
          searchTerm={searchTerm}
          onSearch={setSearchTerm}
          searchPlaceholder="Search by name or SKU..."
          addButton={
            <Gate_Permission page="inventory" permission="write">
              <Button_Toolbar icon={PlusIcon} label="Add" onClick={handleOpenAddItem} className="btn-app-primary" />
            </Gate_Permission>
          }
        >
          <Gate_Permission page="inventory" permission="write">
            <Button_Toolbar icon={PlusIcon} label="Bulk" onClick={handleOpenBulkImport} className="btn-app-secondary" />
          </Gate_Permission>

          {/* Type Filter */}
          <Filter_Menu
            icon={TagIcon}
            label="Type"
            title="Filter by type"
            multiSelect
            value={typeFilter}
            onChange={setTypeFilter}
            isOpen={isTypeFilterOpen}
            setIsOpen={setIsTypeFilterOpen}
            activeClass={getTypeFilterButtonClass()}
            showHelp={isTrainingMode}
            options={sortedTypeFilterOptions}
          />

          {/* Stock Filter */}
          <Filter_Menu
            icon={CircleStackIcon}
            label="Stock"
            title="Filter by stock"
            value={stockFilter}
            onChange={setStockFilter}
            isOpen={isStockFilterOpen}
            setIsOpen={setIsStockFilterOpen}
            activeClass={getStockFilterButtonClass()}
            showHelp={isTrainingMode}
            options={sortedStockFilterOptions}
          />

          {/* Clear Filters Button */}
          {(typeFilter.length > 0 || stockFilter !== "all") && (
            <Button_Toolbar
              icon={XMarkIcon}
              label="Clear"
              onClick={() => {
                setTypeFilter([]);
                setStockFilter("all");
              }}
              className="btn-app-danger"
            />
          )}
        </PageTableFooter>
      </div>

      <Modal_Inventory_AddItem
        isOpen={showAddItemModal}
        onClose={() => setShowAddItemModal(false)}
        existingSkus={inventory.map((i) => i.sku).filter(Boolean)}
        onCreate={handleCreateInventory}
        onCreateWithExtras={handleCreateInventoryWithExtras}
      />

      {/* Modals remain unchanged */}
      <Modal_Detail_Item
        isOpen={isModalOpen && modalContent === "inventory-form"}
        onClose={closeModal}
        item={editingInventory}
        itemType={editingInventory?.type || "product"}
        mode="inventory"
        onUpdateInventory={handleSubmitUpdate}
        onStockAdjusted={loadInventoryData}
        onDelete={null}
        canDelete={false}
        existingSkus={inventory.map((i) => i.sku).filter(Boolean)}
        assetUnitsPerPage={assetUnitsPerPage}
      />

      <Modal_Bulk_Import_Items isOpen={showBulkImport} onClose={() => setShowBulkImport(false)} onImport={handleBulkImportItems} existingSkus={inventory.map((i) => i.sku).filter(Boolean)} />

      <Modal_Inventory_Settings
        isOpen={showPageControls}
        onClose={() => {
          setShowPageControls(false);
          setShowCategoryManager(false);
          setShowFeatureManager(false);
        }}
        onSave={async () => {
          try {
            await savePageSettings("inventory", pendingSettings);
            setShowPageControls(false);
          } catch (saveError) {
            setError(saveError?.response?.data?.detail || "Failed to save inventory settings.");
          }
        }}
        onOpenCategories={() => setShowCategoryManager(true)}
        onOpenFeatures={() => setShowFeatureManager(true)}
        subpageContent={
          showCategoryManager ? (
            <Modal_ManageLookup
              isOpen={showCategoryManager}
              container="inline"
              onClose={() => setShowCategoryManager(false)}
              title="Manage Categories"
              entityLabel="category"
              items={inventoryCategories}
              onItemsChanged={loadInventoryCategories}
              api={{
                list: () => inventoryCategoriesAPI.getAll(),
                create: (data) => inventoryCategoriesAPI.create("product", data.name),
                update: async (id, data) => api.put(`/isud/inventory_category/${id}`, { name: data.name }),
                delete: (id) => inventoryCategoriesAPI.delete(id),
              }}
            />
          ) : showFeatureManager ? (
            <Modal_InventoryFeatures
              isOpen={showFeatureManager}
              container="inline"
              onClose={() => setShowFeatureManager(false)}
              onFeaturesChanged={async () => {
                const response = await featuresAPI.getInventorySummary();
                const summary = response?.data ?? response;
                if (!summary || typeof summary !== "object") throw new Error("Inventory feature summary had an unexpected response.");
                setFeatureSummary(summary);
              }}
            />
          ) : null
        }
        assetUnitsPerPage={assetUnitsPerPage}
        onAssetUnitsPerPageChange={handleAssetUnitsPerPageChange}
        assetUnitsPageSizeOptions={ASSET_UNITS_PAGE_SIZE_OPTIONS}
        pendingSettings={pendingSettings}
        setPendingSettings={setPendingSettings}
      />

      <Modal_MultiEdit
        isOpen={showMultiEdit}
        onClose={() => setShowMultiEdit(false)}
        title={`Edit ${selectedIds.size} Inventory Item${selectedIds.size !== 1 ? "s" : ""}`}
        fields={multiEditFields}
        selectedItems={inventory.filter((i) => selectedIds.has(i.id))}
        onSave={handleMultiEditSave}
        saving={multiSaving}
      />
      {catalogueItems?.length > 0 && (
        <Modal_TemplateUse
          page="inventory"
          entity={catalogueItems[0]}
          selectedEntities={catalogueItems}
          catalogueItems={catalogueItems.filter((item) => String(item.type || "PRODUCT").toUpperCase() === "PRODUCT")}
          currentUser={currentUser}
          settings={{}}
          initialTemplateType="catalogue"
          onClose={() => setCatalogueItems(null)}
        />
      )}

    </PageLayout>
  );
}
