/*
 * ============================================================
 * FILE: Documents.jsx
 *
 * PURPOSE:
 *   Document management page that enables uploading, viewing, editing,
 *   signing, and deleting documents. Also provides category management,
 *   filterable document and template lists, and a template editor for
 *   reusable HTML content templates (invoices, emails, memos, etc.).
 *
 * FUNCTIONAL PARTS:
 *   [1]  Imports                        — React, router, icons, store, API helpers, and modal components
 *   [2]  DocumentUploadForm Component   — Standalone drag-and-drop file upload form with description field
 *   [3]  formatFileSize Helper          — Utility to convert bytes to a human-readable size string
 *   [4]  Documents Component (export)   — Main page shell with store bindings and permission guard
 *   [5]  State Declarations             — Documents list, filter state, modal open flags, category and template state
 *   [6]  Derived / Computed Values      — categoryNameById map, entityTypeOptions list, filteredDocuments memo
 *   [7]  Lifecycle / useEffect          — Initial fetch guard that loads documents, categories, and templates
 *   [8]  Template API Handlers          — loadTemplates, handleNewTemplate, handleEditTemplate, handleSaveTemplate, handleDeleteTemplate
 *   [9]  Document Data Loading          — loadDocuments (with retry), loadCategories (with retry)
 *   [10] Document View / Edit Handlers  — handleView, handleOpenEdit, handleEditFromViewer, handleSaveEdit, handleOpenEditor
 *   [11] Document Sign Handlers         — handleOpenSign, handleSubmitSign
 *   [12] Document History Handlers      — handleOpenHistory, handleReplaceContent
 *   [13] Upload / Delete Handlers       — handleUploadDocument, handleSubmitDocument, handleDeleteDocument
 *   [14] Category Management Handlers   — handleCreateCategory, startEditCategory, cancelEditCategory, saveEditCategory, handleDeleteCategory
 *   [15] Render / Return                — Table layout toggling between documents and templates, footer controls, and all modal outlets
 *
 * CHANGE LOG — all modifications to this file must be recorded here:
 *   Format : YYYY-MM-DD | Author | Description
 *   ─────────────────────────────────────────────────────────────
 *   2026-03-01 | Claude  | Added section comments and top-level documentation
 *   2026-03-07 | Copilot | Added per-option help popovers for footer filter options
 *   2026-05-15 | Copilot | Shortened standalone document action button labels for compact training-mode layouts
 *   2026-05-26 | GitHub Copilot | Added left-column delete action for documents list and removed delete action from viewer modal wiring
 *   2026-07-24 | GitHub Copilot | Replaced row delete buttons with selection-first bulk delete and combined selected edit/delete actions
 *   2026-09-11 | GitHub Copilot | Removed unused imports and dead handlers to clear ESLint warnings
 *   2026-11-08 | GitHub Copilot | Made template rows clickable to open the template editor
 *   2026-11-24 | GitHub Copilot | Added multi-file document uploads with per-file retry handling
 * ============================================================
 */

// ─── 1  IMPORTS ────────────────────────────────────────────────────────────
import React, { useEffect, useState, useMemo } from "react";
import { formatDateTime } from "../utils/dateFormatters";
import { S } from "../utils/strings";
import useFetchOnce from "../services/useFetchOnce";
import usePagePermission from "../services/usePagePermission";
import useViewMode from "../services/useViewMode";
import { PlusIcon, DocumentIcon, XMarkIcon, MagnifyingGlassIcon, PencilIcon, PencilSquareIcon, CheckIcon, Squares2X2Icon, CheckCircleIcon, TagIcon, ListBulletIcon, PhotoIcon, ArrowDownTrayIcon, Cog6ToothIcon, TrashIcon, DocumentTextIcon } from "../../../Shared/icons";
import useStore from "../services/useStore";
import { showConfirm } from "../services/showConfirm";
import Button_Toolbar from "./components/buttons/Button_Toolbar";
import Button_AppRefresh from "./components/buttons/Button_AppRefresh";
import Footer_Actions from "./components/footers/Footer_Actions";
import api, { documentsAPI, documentCategoriesAPI, documentStatusesAPI, templatesAPI, documentTagsAPI } from "../services/api";
import Modal from "./components/modals/Modal";
import Modal_Documents_Settings from "./components/modals/Modal_Documents_Settings";
import Modal_Document_Form from "./components/modals/Modal_Document_Form";
import Modal_Document_History from "./components/modals/Modal_Document_History";
import Modal_Document_Sign from "./components/modals/Modal_Document_Sign";
import Modal_Document_Categories from "./components/modals/Modal_Document_Categories";
import Gate_Permission from "./components/layout/Gate_Permission";
import PageTableRow from "./components/tables/Page_TableRow";
import Modal_Viewer_Document from "./components/modals/Modal_DocumentView";
import Modal_Edit_Document from "./components/modals/Modal_DocumentEdit";
import Modal_Template_Editor from "./components/modals/Modal_TemplateEdit";
import PageTableFooter from "./components/footers/Page_TableFooter";
import PageTableHeader from "./components/tables/Page_TableHeader";
import Modal_Generic from "./components/modals/Modal";
import { WorkflowModal, WorkflowStatusTracker } from "./components/panels/Panel_Workflow";
import Filter_Menu from "./components/dropdowns/Filter_Menu";
import Modal_MultiEdit from "./components/modals/Modal_MultiEdit";
import Modal_ManageLookup from "./components/modals/Modal_ManageLookup";
import Toggle_MultiSelectIcon from "./components/buttons/Toggle_MultiSelectIcon";
import { EmptyState, LoadingSpinner } from "./components/feedback";
import { sortItemsAlphabetically } from "../utils/displaySort";
import useTableSettings, { usePageTableSettings, getTextSizeStyle } from "../services/useTableSettings";

// ─── 3  FILE TYPE ICON HELPER ───────────────────────────────────────────
function getFileTypeIcon(filename = "", contentType = "") {
  const ext = (filename || "").toLowerCase().split(".").pop();
  const mimeType = (contentType || "").toLowerCase();

  // Image types
  if (mimeType.startsWith("image/") || ["jpg", "jpeg", "png", "gif", "svg", "webp"].includes(ext)) {
    return PhotoIcon;
  }

  // PDF
  if (ext === "pdf" || mimeType === "application/pdf") {
    return DocumentTextIcon;
  }

  // Documents
  if (["doc", "docx"].includes(ext) || mimeType.includes("word")) {
    return DocumentIcon;
  }

  // Spreadsheets
  if (["xls", "xlsx", "csv"].includes(ext) || mimeType.includes("spreadsheet")) {
    return Squares2X2Icon;
  }

  // Presentations
  if (["ppt", "pptx"].includes(ext) || mimeType.includes("presentation")) {
    return DocumentIcon;
  }

  // Default file icon
  return DocumentIcon;
}

// ─── 4  FORMAT FILE SIZE HELPER ───────────────────────────────────────────
function formatFileSize(bytes) {
  const size = Number(bytes);
  if (!Number.isFinite(size) || size <= 0) return "0 B";

  const units = ["B", "KB", "MB", "GB", "TB"];
  const unitIndex = Math.min(Math.floor(Math.log(size) / Math.log(1024)), units.length - 1);
  const formatted = size / Math.pow(1024, unitIndex);
  const precision = unitIndex === 0 ? 0 : 2;

  return `${formatted.toFixed(precision)} ${units[unitIndex]}`;
}

export default function Documents() {
  const { user, loading, setLoading, error, setError, clearError, isModalOpen, modalContent, openModal, closeModal, hasPermission } = useStore();
  const canReadDocuments = hasPermission("documents", "read");

  // ─── 5  STATE DECLARATIONS ────────────────────────────────────────────────
  const [documents, setDocuments] = useState([]);
  const [searchTerm, setSearchTerm] = useState("");
  const [categoryFilter, setCategoryFilter] = useState([]);
  const [statusFilter, setStatusFilter] = useState([]);
  const [typeFilter, setTypeFilter] = useState([]);
  const [viewMode, setViewMode] = useState("list"); // 'list' or 'grid'

  // Viewer modal state
  const [viewerDoc, setViewerDoc] = useState(null);
  const [isViewerOpen, setIsViewerOpen] = useState(false);

  // Edit modal state
  const [editDoc, setEditDoc] = useState(null);
  const [isEditOpen, setIsEditOpen] = useState(false);

  // Sign modal state
  const [signDoc, setSignDoc] = useState(null);
  const [isSignOpen, setIsSignOpen] = useState(false);
  const [signaturePreview, setSignaturePreview] = useState(null);
  const [signLoading, setSignLoading] = useState(false);

  // History modal state
  const [historyDoc] = useState(null);
  const [historyItems, setHistoryItems] = useState([]);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);

  // Categories management state
  const [categories, setCategories] = useState([]);
  const [categoriesLoading, setCategoriesLoading] = useState(false);
  const [categoryError, setCategoryError] = useState("");
  const [isCategoriesOpen, setIsCategoriesOpen] = useState(false);
  // Statuses management state
  const [docStatuses, setDocStatuses] = useState([]);
  const [showStatusManager, setShowStatusManager] = useState(false);
  const [showPageControls, setShowPageControls] = useState(false);
  const { settings: pageSettings, savePageSettings } = usePageTableSettings("documents");
  const [pendingSettings, setPendingSettings] = useState(pageSettings);

  useEffect(() => {
    if (showPageControls) {
      setPendingSettings(pageSettings);
    }
  }, [showPageControls]);

  const [newCatName, setNewCatName] = useState("");
  const [newCatDesc, setNewCatDesc] = useState("");
  const [editingCatId, setEditingCatId] = useState(null);
  const [editingCatName, setEditingCatName] = useState("");
  const [editingCatDesc, setEditingCatDesc] = useState("");

  // Filter dropdown state
  const [isFilterCategoriesOpen, setIsFilterCategoriesOpen] = useState(false);
  const [isFilterStatusOpen, setIsFilterStatusOpen] = useState(false);
  const [isFilterTypeOpen, setIsFilterTypeOpen] = useState(false);
  const { isTrainingMode } = useViewMode();
  const [selectedIds, setSelectedIds] = useState(new Set());
  const selectionMode = selectedIds.size > 0;
  const [showMultiEdit, setShowMultiEdit] = useState(false);
  const [multiSaving, setMultiSaving] = useState(false);
  const [sortColumn, setSortColumn] = useState("filename");
  const [sortAsc, setSortAsc] = useState(true);

  // Tag data: {documentId: [tagName, ...]} — loaded once, refreshed after edit
  const [docTagMap, setDocTagMap] = useState({});

  // Templates state
  const [showTemplates, setShowTemplates] = useState(() => !canReadDocuments && hasPermission("templates", "read"));
  const [templates, setTemplates] = useState([]);
  const [templatesLoading, setTemplatesLoading] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState(null);
  const [isTemplateEditorOpen, setIsTemplateEditorOpen] = useState(false);
  const [templateReadOnly, setTemplateReadOnly] = useState(false);
  const [templateTypeFilter, setTemplateTypeFilter] = useState("all");
  const [isTemplateTypeFilterOpen, setIsTemplateTypeFilterOpen] = useState(false);
  const [workflowDoc, setWorkflowDoc] = useState(null);
  const [showWorkflowAssign, setShowWorkflowAssign] = useState(false);
  const [showWorkflowStatus, setShowWorkflowStatus] = useState(false);

  // ─── 6  DERIVED / COMPUTED VALUES ────────────────────────────────────────
  const categoryNameById = useMemo(() => {
    return new Map(categories.map((cat) => [String(cat.id), cat.name]));
  }, [categories]);

  const entityTypeOptions = useMemo(() => {
    const types = documents.map((doc) => doc.entity_type).filter(Boolean);
    return Array.from(new Set(types)).sort();
  }, [documents]);

  const sortedCategories = useMemo(() => sortItemsAlphabetically(categories, ["name"]), [categories]);
  const sortedDocStatuses = useMemo(() => sortItemsAlphabetically(docStatuses, ["name"]), [docStatuses]);

  const getStatusFilterButtonClass = () => {
    if (statusFilter.length === 1 && statusFilter[0] === "signed") return "bg-green-600 text-white";
    if (statusFilter.length === 1 && statusFilter[0] === "unsigned") return "bg-red-600 text-white";
    if (statusFilter.length > 0) return "bg-primary-600 text-white";
    return "btn-app-secondary";
  };

  const filteredDocuments = useMemo(() => {
    const term = searchTerm.trim().toLowerCase();

    return documents.filter((doc) => {
      const categoryId = doc.category_id ?? doc.category?.id;
      const categoryName = categoryId != null ? categoryNameById.get(String(categoryId)) || "" : "";
      const docType = doc.entity_type || "document";

      if (categoryFilter.length > 0 && !categoryFilter.includes(String(categoryId || ""))) return false;
      if (statusFilter.length > 0) {
        const signedKey = doc.is_signed ? "signed" : "unsigned";
        const matchesStatus = statusFilter.includes(signedKey) || (doc.status_id && statusFilter.includes(String(doc.status_id)));
        if (!matchesStatus) return false;
      }
      if (typeFilter.length > 0 && !typeFilter.includes(docType)) return false;

      if (!term) return true;

      const tagNames = (docTagMap[String(doc.id)] || []).join(" ");
      const haystack = [doc.original_filename, doc.description, doc.entity_type, categoryName, tagNames].filter(Boolean).join(" ").toLowerCase();

      return haystack.includes(term);
    });
  }, [documents, searchTerm, categoryFilter, statusFilter, typeFilter, categoryNameById, docTagMap]);

  const docMultiEditFields = useMemo(
    () => [
      { key: "category_id", label: "Category", type: "select", options: [{ value: "", label: "— Leave unchanged —" }, ...sortedCategories.map((c) => ({ value: c.id, label: c.name }))] },
      { key: "status_id", label: "Status", type: "select", options: sortedDocStatuses.map((s) => ({ value: s.id, label: s.name })) },
    ],
    [sortedCategories, sortedDocStatuses]
  );

  const toggleSelectDoc = (id) =>
    setSelectedIds((prev) => {
      const n = new Set(prev);
      n.has(id) ? n.delete(id) : n.add(id);
      return n;
    });
  const allVisibleSelectedDoc = filteredDocuments.length > 0 && filteredDocuments.every((d) => selectedIds.has(d.id));
  const handleSelectAllDoc = () => {
    if (allVisibleSelectedDoc) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(filteredDocuments.map((d) => d.id)));
    }
  };
  const clearSelectionDoc = () => {
    setSelectedIds(new Set());
  };

  const handleDocMultiEditSave = async (updates) => {
    setMultiSaving(true);
    try {
      await Promise.all([...selectedIds].map((id) => documentsAPI.update(id, updates)));
      await loadDocuments();
      setShowMultiEdit(false);
      clearSelectionDoc();
    } catch {
      setError("Failed to update some documents");
    } finally {
      setMultiSaving(false);
    }
  };

  const handleSort = (column) => {
    if (sortColumn === column) {
      setSortAsc(!sortAsc);
    } else {
      setSortColumn(column);
      setSortAsc(true);
    }
  };

  const sortedAndFiltered = useMemo(() => {
    let sorted = [...filteredDocuments];
    if (sortColumn) {
      sorted.sort((a, b) => {
        let aVal, bVal;
        if (sortColumn === "filename") {
          aVal = (a.original_filename || "").toLowerCase();
          bVal = (b.original_filename || "").toLowerCase();
        } else if (sortColumn === "category") {
          const aCatId = a.category_id ?? a.category?.id;
          const bCatId = b.category_id ?? b.category?.id;
          aVal = (categoryNameById.get(String(aCatId || "")) || "").toLowerCase();
          bVal = (categoryNameById.get(String(bCatId || "")) || "").toLowerCase();
        }
        if (aVal === bVal) return 0;
        const cmp = aVal < bVal ? -1 : 1;
        return sortAsc ? cmp : -cmp;
      });
    }
    return sorted;
  }, [filteredDocuments, sortColumn, sortAsc, categoryNameById]);

  // ─── 7  LIFECYCLE / useEffect HOOKS ──────────────────────────────────────
  useFetchOnce(() => {
    if (canReadDocuments) {
      loadDocuments();
      loadCategories();
      loadDocStatuses();
      loadDocTagMap();
    }
    if (hasPermission("templates", "read")) loadTemplates();
  });

  // ─── 8  TEMPLATE API HANDLERS ─────────────────────────────────────────────
  const loadTemplates = async () => {
    setTemplatesLoading(true);
    try {
      const res = await templatesAPI.getAll();
      setTemplates(sortItemsAlphabetically(res.data || [], ["name", "template_type"]));
    } catch (err) {
      console.warn("Failed to load templates", err);
    } finally {
      setTemplatesLoading(false);
    }
  };

  const handleNewTemplate = () => {
    if (!hasPermission("templates", "write")) return;
    setEditingTemplate(null);
    setTemplateReadOnly(false);
    setIsTemplateEditorOpen(true);
  };

  const handleEditTemplate = (tpl) => {
    if (!hasPermission("templates", "write") || tpl?.is_standard) return;
    setEditingTemplate(tpl);
    setTemplateReadOnly(false);
    setIsTemplateEditorOpen(true);
  };

  const handleOpenTemplate = (tpl) => {
    if (tpl?.is_standard) {
      if (!hasPermission("templates", "read")) return;
      setEditingTemplate(tpl);
      setTemplateReadOnly(true);
      setIsTemplateEditorOpen(true);
      return;
    }
    handleEditTemplate(tpl);
  };

  const handleCustomizeTemplate = (tpl) => {
    if (!hasPermission("templates", "write") || !tpl?.is_standard) return;
    setEditingTemplate({ ...tpl, id: null, is_standard: false, name: `${tpl.name} (Copy)` });
    setTemplateReadOnly(false);
    setIsTemplateEditorOpen(true);
  };

  const handleSaveTemplate = async (data) => {
    if (!hasPermission("templates", "write")) {
      setError("You do not have permission to manage templates.");
      return;
    }
    const normalizedName = String(data?.name || "").trim().toLocaleLowerCase();
    const duplicate = templates.some(
      (tpl) =>
        tpl.id !== editingTemplate?.id &&
        String(tpl.name || "").trim().toLocaleLowerCase() === normalizedName
    );
    if (duplicate) {
      const error = new Error("A template with this name already exists. Please choose a different name.");
      error.response = { data: { detail: error.message } };
      throw error;
    }
    if (editingTemplate?.id) {
      const res = await templatesAPI.update(editingTemplate.id, data);
      setTemplates((prev) =>
        sortItemsAlphabetically(
          prev.map((t) => (t.id === editingTemplate.id ? res.data : t)),
          ["name", "template_type"]
        )
      );
    } else {
      const res = await templatesAPI.create(data);
      setTemplates((prev) => sortItemsAlphabetically([...prev, res.data], ["name", "template_type"]));
    }
    setIsTemplateEditorOpen(false);
    setEditingTemplate(null);
  };

  const handleDeleteTemplate = async (tpl) => {
    if (!hasPermission("templates", "delete")) {
      setError("You do not have permission to delete templates.");
      return;
    }
    if (!(await showConfirm(`Delete template "${tpl.name}"?`))) return;
    try {
      await templatesAPI.delete(tpl.id);
      setTemplates((prev) => prev.filter((t) => t.id !== tpl.id));
    } catch (err) {
      const msg = err?.response?.data?.detail || "Failed to delete template";
      alert(msg);
    }
  };

  // ─── 9  DOCUMENT DATA LOADING ─────────────────────────────────────────────
  const loadDocuments = async (retries = 2) => {
    setLoading(true);
    for (let attempt = 0; attempt <= retries; attempt++) {
      try {
        const response = await documentsAPI.getAll();
        const documentsData = response?.data ?? response;
        if (Array.isArray(documentsData)) {
          setDocuments(documentsData);
          clearError();
          setLoading(false);
          return;
        } else {
          console.error("Invalid documents data format:", documentsData);
          setError("Invalid data format received from server");
          setDocuments([]);
        }
      } catch (err) {
        const isTimeout = err.code === "ECONNABORTED" || err.message?.includes("timeout");
        if (isTimeout && attempt < retries) {
          console.warn(`Document load timeout, retrying (${attempt + 1}/${retries})...`);
          continue;
        }
        setError("Failed to load documents");
        console.error("Error loading documents:", err);
        setDocuments([]);
      }
    }
    setLoading(false);
  };

  const loadCategories = async (retries = 2) => {
    setCategoriesLoading(true);
    setCategoryError("");
    try {
      for (let attempt = 0; attempt <= retries; attempt++) {
        try {
          const res = await documentCategoriesAPI.list();
          const items = res?.data ?? res;
          if (!Array.isArray(items)) throw new Error("The document categories response was not a list.");
          setCategories(sortItemsAlphabetically(items, ["name"]));
          return;
        } catch (err) {
          const isTimeout = err?.code === "ECONNABORTED" || err?.message?.includes("timeout");
          if (isTimeout && attempt < retries) continue;
          setCategoryError(err?.response?.data?.detail || err?.message || "Failed to load document categories.");
          console.warn("Failed to load categories", err);
          return;
        }
      }
    } finally {
      setCategoriesLoading(false);
    }
  };

  const loadDocStatuses = async () => {
    try {
      const res = await documentStatusesAPI.list();
      setDocStatuses(res.data || []);
    } catch (err) {
      console.warn("Failed to load document statuses", err);
    }
  };

  const loadDocTagMap = async () => {
    try {
      const res = await documentTagsAPI.getAllLinks();
      setDocTagMap(res.data || {});
    } catch {
      // non-critical — search will just not include tags
    }
  };

  // ─── 10  DOCUMENT VIEW / EDIT HANDLERS ───────────────────────────────────
  // View document in modal
  const handleView = (doc) => {
    setViewerDoc(doc);
    setIsViewerOpen(true);
  };

  // Open edit modal (can be called from viewer)
  const handleOpenEdit = (doc) => {
    setEditDoc(doc);
    setIsEditOpen(true);
  };

  // Handle edit from viewer modal
  const handleEditFromViewer = () => {
    if (viewerDoc) {
      setIsViewerOpen(false);
      handleOpenEdit(viewerDoc);
    }
  };

  // Handle sign from viewer modal
  const handleSignFromViewer = (doc) => {
    setIsViewerOpen(false);
    handleOpenSign(doc);
  };

  // Save edited document
  const handleSaveEdit = (updatedDoc) => {
    setDocuments((prev) => prev.map((d) => (d.id === updatedDoc.id ? updatedDoc : d)));
    // Also update viewerDoc if it's the same document
    if (viewerDoc && viewerDoc.id === updatedDoc.id) {
      setViewerDoc(updatedDoc);
    }
    // Refresh tag map so search reflects any tag changes
    loadDocTagMap();
  };

  // ─── 11  DOCUMENT SIGN HANDLERS ──────────────────────────────────────────
  // Sign document
  const handleOpenSign = async (doc) => {
    setSignDoc(doc);
    setSignaturePreview(null);
    setIsSignOpen(true);
    // Load user's signature
    try {
      const res = await api.get("/auth/me/signature");
      setSignaturePreview(res.data?.signature_data || null);
    } catch (err) {
      setSignaturePreview(null);
    }
  };

  const handleSubmitSign = async () => {
    if (!signDoc) return;
    setSignLoading(true);
    try {
      const res = await documentsAPI.sign(signDoc.id);
      const signData = res.data;
      // Update the document in the list with sign info
      setDocuments((prev) =>
        prev.map((d) =>
          d.id === signDoc.id
            ? {
                ...d,
                is_signed: true,
                signed_by: signData.signed_by,
                signed_at: signData.signed_at,
                signature_image: signData.signature_image,
              }
            : d
        )
      );
      setIsSignOpen(false);
      setSignDoc(null);
      clearError();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to sign document");
      console.error(err);
    } finally {
      setSignLoading(false);
    }
  };

  // ─── 12  DOCUMENT HISTORY HANDLERS ───────────────────────────────────────
  const handleReplaceContent = async (e) => {
    e.preventDefault();
    if (!historyDoc) return;
    const fileInput = e.target.elements?.newVersionFile;
    const noteInput = e.target.elements?.newVersionNote;
    const file = fileInput?.files?.[0];
    const note = noteInput?.value || undefined;
    if (!file) return;
    try {
      await documentsAPI.replaceContent(historyDoc.id, file, note);
      await loadDocuments();
      const res = await documentsAPI.history(historyDoc.id);
      setHistoryItems(res.data || []);
      clearError();
    } catch (err) {
      setError("Failed to replace content");
      console.error(err);
    }
  };

  // ─── 13  UPLOAD / DELETE HANDLERS ────────────────────────────────────────
  // Upload
  const handleUploadDocument = () => {
    if (!hasPermission("documents", "write")) {
      setError("You do not have permission to upload documents");
      return;
    }
    openModal("document-form");
  };

  const handleSubmitDocument = async (documentData) => {
    const results = [];
    for (const fileEntry of documentData.files) {
      const file = fileEntry?.file || fileEntry;
      const description = fileEntry?.file ? fileEntry.description : documentData.description;
      try {
        results.push({ status: "fulfilled", value: await documentsAPI.upload(file, description) });
      } catch (reason) {
        results.push({ status: "rejected", reason });
      }
    }

    const uploadedDocuments = [];
    const failedFiles = [];
    const failureMessages = [];

    results.forEach((result, index) => {
      const fileEntry = documentData.files[index];
      const file = fileEntry?.file || fileEntry;
      if (result.status === "fulfilled" && result.value?.data?.id) {
        uploadedDocuments.push(result.value.data);
        return;
      }

      failedFiles.push(fileEntry);
      const detail = result.status === "rejected" ? result.reason?.response?.data?.detail : null;
      const reason = typeof detail === "string" ? detail : result.status === "rejected" ? result.reason?.message : null;
      failureMessages.push(`${file.name}: ${reason || "Upload failed."}`);
    });

    if (uploadedDocuments.length) {
      setDocuments((prev) => {
        const existingIds = new Set(prev.map((doc) => String(doc.id)));
        return [...uploadedDocuments.filter((doc) => !existingIds.has(String(doc.id))), ...prev];
      });
    }

    if (failedFiles.length) {
      const successCount = documentData.files.length - failedFiles.length;
      return {
        failedFiles,
        errorMessage: `${successCount} of ${documentData.files.length} files uploaded. ${failureMessages.join(" ")}`,
      };
    }

    if (uploadedDocuments.length !== documentData.files.length) {
      throw new Error("The server did not return document details for every uploaded file.");
    }

    closeModal();
    clearError();
  };

  const handleDeleteSelectedDocuments = async () => {
    if (selectedIds.size === 0) return;
    if (!hasPermission("documents", "delete")) {
      setError("You do not have permission to delete documents");
      return;
    }
    if (!(await showConfirm(`Delete ${selectedIds.size} selected document${selectedIds.size !== 1 ? "s" : ""}?`))) return;

    try {
      await Promise.all([...selectedIds].map((id) => documentsAPI.delete(id)));
      setDocuments((docs) => docs.filter((doc) => !selectedIds.has(doc.id)));
      clearSelectionDoc();
      clearError();
    } catch (err) {
      const msg = err?.response?.data?.detail || "Failed to delete selected documents";
      setError(msg);
    }
  };

  // ─── 14  CATEGORY MANAGEMENT HANDLERS ────────────────────────────────────
  // Categories management
  const handleCreateCategory = async (e) => {
    e?.preventDefault?.();
    const name = newCatName.trim();
    if (!name) return;
    setCategoryError("");
    try {
      await documentCategoriesAPI.create({
        name,
        description: newCatDesc || null,
      });
      await loadCategories();
      setNewCatName("");
      setNewCatDesc("");
    } catch (err) {
      setCategoryError(err?.response?.data?.detail || err?.message || "Failed to create category.");
    }
  };

  const startEditCategory = (cat) => {
    setEditingCatId(cat.id);
    setEditingCatName(cat.name || "");
    setEditingCatDesc(cat.description || "");
  };

  const cancelEditCategory = () => {
    setEditingCatId(null);
    setEditingCatName("");
    setEditingCatDesc("");
  };

  const saveEditCategory = async (catId) => {
    setCategoryError("");
    try {
      const payload = {
        name: editingCatName || undefined,
        description: editingCatDesc,
      };
      await documentCategoriesAPI.update(catId, payload);
      await loadCategories();
      cancelEditCategory();
    } catch (err) {
      setCategoryError(err?.response?.data?.detail || err?.message || "Failed to update category.");
    }
  };

  const handleDeleteCategory = async (catId) => {
    if (!(await showConfirm("Delete this category?"))) return;
    setCategoryError("");
    try {
      await documentCategoriesAPI.delete(catId);
      await loadCategories();
    } catch (err) {
      setCategoryError(err?.response?.data?.detail || err?.message || "Failed to delete category.");
    }
  };

  // ─── 15  RENDER / RETURN ──────────────────────────────────────────────────
  usePagePermission(["documents", "templates"]);

  if (loading) {
    return (
      <div className="align-items-center d-flex justify-content-center p-4">
        <LoadingSpinner label="Loading documents" size="lg" />
      </div>
    );
  }

  return (
    <div className="bg-body d-flex flex-column min-h-0 overflow-hidden vh-100">
      {/* Header */}
      <div className="app-page-header align-items-center border-bottom d-flex flex-shrink-0 justify-content-between p-1">
        <h1 className="app-page-title">{showTemplates ? "Templates" : "Documents"}</h1>
        <div className="ui-flex-center-gap-2">
          {canReadDocuments && <Button_Toolbar icon={Cog6ToothIcon} label="Settings" onClick={() => setShowPageControls(true)} className="btn-outline-secondary" title="Page settings" />}
          <Button_AppRefresh />
        </div>
      </div>

      {/* Error Alert */}
      {error && (
        <div className="alert alert-danger align-items-center border-0 d-flex flex-shrink-0 justify-content-between m-0 rounded-0">
          <span>{error}</span>
          <button
            className="btn btn-outline-danger btn-sm ms-3"
            onClick={() => {
              clearError();
              loadDocuments();
              loadCategories();
            }}
          >
            Retry
          </button>
        </div>
      )}

      {/* Main table container */}
      <div className="d-flex flex-column flex-grow-1 min-h-0 overflow-hidden">
        {/* Container_Scrollable rows â€“ grow upwards from bottom (header sits above footer, like Employees) */}
        <div className="app-page-scroll-surface bg-white d-flex dark:bg-gray-900 flex-column-reverse flex-grow-1 min-h-0 no-scrollbar overflow-auto">
          {showTemplates ? (
            /* ── Templates list ── */
            (() => {
              const TEMPLATE_TYPE_COLORS = {
                email: "bg-blue-100 text-blue-800",
                invoice: "bg-green-100 text-green-800",
                receipt: "bg-teal-100 text-teal-800",
                memo: "bg-purple-100 text-purple-800",
                quote: "bg-yellow-100 text-yellow-800",
                payslip: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300",
                custom: "bg-gray-100 text-gray-700",
              };
              const filtered = templates.filter((t) => templateTypeFilter === "all" || t.template_type === templateTypeFilter).sort((a, b) => String(a?.name || "").localeCompare(String(b?.name || ""), undefined, { sensitivity: "base" }));
              return filtered.length > 0 ? (
                <table className="app-main-page-table mb-0 table table-borderless table-hover w-100">
                  <colgroup>
                    <col className="app-col-action-56" />
                    <col className="app-col-flex" />
                    <col className="app-col-action-56" />
                  </colgroup>
                  <tbody>
                    {filtered.map((tpl) => {
                      const canOpenTemplate = tpl.is_standard ? hasPermission("templates", "read") : hasPermission("templates", "write");
                      return (
                      <tr
                        key={tpl.id}
                        className={`${canOpenTemplate ? "app-clickable-row" : ""} align-middle border-bottom`}
                        tabIndex={canOpenTemplate ? 0 : -1}
                        onClick={canOpenTemplate ? () => handleOpenTemplate(tpl) : undefined}
                        onKeyDown={canOpenTemplate ? (e) => {
                          if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
                            e.preventDefault();
                            handleOpenTemplate(tpl);
                          }
                        } : undefined}
                      >
                        <td className="px-1 text-center" onClick={(e) => e.stopPropagation()}>
                          <Gate_Permission page="templates" permission="delete">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleDeleteTemplate(tpl);
                              }}
                              className="align-items-center border-0 btn btn-outline-danger btn-sm d-flex justify-content-center p-1"
                              title={tpl.is_standard ? "Standard templates cannot be deleted" : "Delete"}
                              disabled={tpl.is_standard}
                            >
                              <XMarkIcon className="ui-icon-4" />
                            </button>
                          </Gate_Permission>
                        </td>
                        <td className="px-0">
                          <div className="ui-flex-center-gap-2">
                            <span className="fw-medium text-truncate">{tpl.name}</span>
                            {tpl.is_standard && <span className="badge bg-warning text-dark text-xxs">Standard</span>}
                          </div>
                          <span className={`badge rounded-pill mt-1 text-xxs ${TEMPLATE_TYPE_COLORS[tpl.template_type] || TEMPLATE_TYPE_COLORS.custom}`}>{tpl.template_type}</span>
                        </td>
                        <td className="px-1 text-center" onClick={(e) => e.stopPropagation()}>
                          {!tpl.is_standard && (
                            <Gate_Permission page="templates" permission="write">
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleEditTemplate(tpl);
                                }}
                                className="align-items-center border-0 btn btn-outline-primary btn-sm d-flex justify-content-center p-1"
                                title="Edit"
                              >
                                <PencilIcon className="ui-icon-4" />
                              </button>
                            </Gate_Permission>
                          )}
                        </td>
                      </tr>
                      );
                    })}
                  </tbody>
                </table>
              ) : (
                <div className="align-items-center d-flex flex-grow-1 justify-content-center p-3">
                  {templatesLoading ? <LoadingSpinner label="Loading templates" /> : <EmptyState title="No templates found" description={S.noResults} />}
                </div>
              );
            })()
          ) : /* ── Documents: List or Grid View ── */
          sortedAndFiltered.length > 0 ? (
            viewMode === "grid" ? (
              /* Grid View */
              <div className="p-1" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))", gap: "1.5rem", overflowY: "auto" }}>
                {sortedAndFiltered.map((doc, index) => {
                  const FileIcon = getFileTypeIcon(doc.original_filename, doc.content_type);
                  const isImage = doc.content_type?.startsWith("image/");
                  return (
                    <div key={doc.id || index} className="app-clickable-card align-items-center d-flex flex-column gap-2 hover-highlight p-0 rounded-lg" role="button" onClick={() => handleView(doc)}>
                      {isImage ? (
                        <img src={documentsAPI.fileUrl(doc.id)} alt={doc.original_filename} style={{ width: "100%", height: "100px", objectFit: "cover", borderRadius: "6px", border: "1px solid var(--bs-border-color)" }} />
                      ) : (
                        <div
                          style={{
                            width: "100%",
                            height: "100px",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            borderRadius: "6px",
                            border: "1px solid var(--bs-border-color)",
                            backgroundColor: "var(--bs-gray-100)",
                          }}
                        >
                          <FileIcon className="h-12 text-muted w-12" />
                        </div>
                      )}
                      <div className="small text-center text-truncate" style={{ maxWidth: "120px" }} title={doc.original_filename}>
                        {doc.original_filename ?? "(unnamed)"}
                      </div>
                      <div className="text-muted text-xs">{formatFileSize(doc.file_size)}</div>
                    </div>
                  );
                })}
              </div>
            ) : (
              /* List View */
              <table className="app-main-page-table mb-0 table table-borderless table-hover w-100" style={getTextSizeStyle(pageSettings.textSize)}>
                <colgroup>
                  <col className="app-col-select" />
                  <col className="app-col-flex" />
                  {pageSettings.showActions !== false && <col className="app-col-action-60" />}
                </colgroup>
                <tbody>
                  {sortedAndFiltered.map((doc, index) => {
                    const catId = doc.category_id ?? doc.category?.id;
                    const catName = catId != null ? categoryNameById.get(String(catId)) : null;

                    return (
                      <PageTableRow
                        key={doc.id || index}
                        className="app-clickable-row align-middle"
                        onClick={() => !selectionMode && handleView(doc)}
                        name={
                          <div className="fw-medium text-wrap-word">
                            {doc.original_filename ?? "(unnamed)"}
                          </div>
                        }
                      >
                        <td className="app-col-select app-select-icon-cell text-center" onClick={(e) => e.stopPropagation()}>
                          <Toggle_MultiSelectIcon selected={selectedIds.has(doc.id)} onToggle={() => toggleSelectDoc(doc.id)} title="Select document" />
                        </td>

                        {/* Metadata */}
                        <td className="px-1">
                          <div className="align-items-center d-flex flex-wrap gap-1 small text-muted">
                            {pageSettings.showType !== false && <span className="text-capitalize">{doc.entity_type || "Document"}</span>}
                            {pageSettings.showCategory !== false && catName && (
                              <span className="badge bg-secondary-subtle rounded-pill text-secondary text-xxs">
                                {catName}
                              </span>
                            )}
                            {pageSettings.showTags !== false &&
                              (docTagMap[String(doc.id)] || []).map((tag) => (
                                <span key={tag} className="badge fw-medium rounded-pill text-xxs" style={{ background: "var(--bs-info-bg-subtle)", color: "var(--bs-info-text-emphasis)" }}>
                                  {tag}
                                </span>
                              ))}
                          </div>
                        </td>

                        {/* View */}
                        {pageSettings.showActions !== false && (
                          <td className="px-0 text-center">
                            <button onClick={() => handleView(doc)} className="border-0 btn btn-outline-primary btn-sm p-1" title="View">
                              <MagnifyingGlassIcon className="ui-icon-4" />
                            </button>
                          </td>
                        )}
                      </PageTableRow>
                    );
                  })}
                </tbody>
              </table>
            )
          ) : (
            <div className="align-items-center d-flex flex-grow-1 justify-content-center p-3">
              <EmptyState title="No documents found" description={S.noResults} className="justify-content-center" />
            </div>
          )}
        </div>

        {selectedIds.size > 0 && !showTemplates && (
          <div className="align-items-center border-top d-flex flex-shrink-0 px-1 py-1" style={{ background: "rgba(var(--app-active-color-rgb),0.08)", borderColor: "rgba(var(--app-active-color-rgb),0.2)" }}>
            <div className="ui-flex-center-gap-2">
              <span className="fw-semibold ui-text-sm" style={{ color: "var(--app-active-color)" }}>
                {selectedIds.size} selected item{selectedIds.size !== 1 ? "s" : ""}
              </span>
              <button type="button" className="btn btn-circle btn-primary" title="Edit selected documents" onClick={() => setShowMultiEdit(true)}>
                <PencilSquareIcon className="app-icon-14" />
              </button>
              <Gate_Permission
                page="documents"
                permission="delete"
                hide={false}
                fallback={<button type="button" className="btn btn-circle btn-outline-danger" title="Deletion requires documents:delete permission and an online connection" aria-label="Delete selected documents" onClick={handleDeleteSelectedDocuments} disabled>
                  <TrashIcon className="app-icon-14" />
                </button>}
              >
                <button type="button" className="btn btn-circle btn-outline-danger" title="Delete selected documents" onClick={handleDeleteSelectedDocuments}>
                  <TrashIcon className="app-icon-14" />
                </button>
              </Gate_Permission>
              <button type="button" className="btn btn-circle btn-outline-secondary" title="Clear selection" onClick={clearSelectionDoc}>
                <XMarkIcon className="app-icon-14" />
              </button>
            </div>
          </div>
        )}
        <PageTableHeader
          columns={
            showTemplates
              ? [
                  { label: "", className: "app-col-action-56" },
                  { label: "Template", className: "app-col-flex" },
                  { label: "Actions", className: "app-col-action-56 app-col-action-header" },
                ]
              : [
                  { label: <Toggle_MultiSelectIcon selected={allVisibleSelectedDoc} onToggle={handleSelectAllDoc} title="Select all visible documents" />, className: "app-col-select p-0 text-center" },
                  { label: "Document", className: "app-col-flex", sortKey: "filename" },
                  ...(pageSettings.showActions !== false ? [{ label: "View", className: "app-col-action-60 text-center" }] : []),
                ]
          }
          sortColumn={sortColumn}
          sortAsc={sortAsc}
          onSort={handleSort}
        />

        {/* Fixed bottom â€“ headers + controls */}
        <PageTableFooter
          searchTerm={searchTerm}
          onSearch={setSearchTerm}
          searchPlaceholder="Search by name, type, description, or tag…"
          hideSearch={showTemplates}
          addButton={
            !showTemplates ? (
              <Gate_Permission page="documents" permission="write">
                <Button_Toolbar icon={PlusIcon} label="Add" onClick={handleUploadDocument} className="btn-app-primary" />
              </Gate_Permission>
            ) : null
          }
        >
          {showTemplates ? (
            /* Templates mode controls */
            <>
              <Gate_Permission page="templates" permission="write">
                <Button_Toolbar icon={PlusIcon} label="Add" onClick={handleNewTemplate} className="btn-app-primary" title="Add" />
              </Gate_Permission>
              <Gate_Permission page="templates" permission="read">
                {canReadDocuments && <Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={() => setShowTemplates(false)} className="btn-app-secondary" title="Cancel" />}
              </Gate_Permission>
              {/* Type filter for templates */}
              <Filter_Menu
                options={[
                  { value: "all", label: "All Types" },
                  { value: "email", label: "Email" },
                  { value: "invoice", label: "Invoice" },
                  { value: "receipt", label: "Receipt" },
                  { value: "memo", label: "Memo" },
                  { value: "quote", label: "Quote" },
                  { value: "payslip", label: "Payslip" },
                  { value: "custom", label: "Custom" },
                ]}
                value={templateTypeFilter}
                onChange={setTemplateTypeFilter}
                icon={TagIcon}
                label="Type"
                isOpen={isTemplateTypeFilterOpen}
                setIsOpen={setIsTemplateTypeFilterOpen}
                showHelp={false}
                activeClass="bg-indigo-600 hover:bg-indigo-700 text-white"
                inactiveClass="btn-app-secondary"
              />
            </>
          ) : (
            /* Documents mode controls */
            <>
              <Gate_Permission page="templates" permission="read">
                <Button_Toolbar
                  icon={DocumentTextIcon}
                  label="Temp"
                  title="Document templates"
                  onClick={() => setShowTemplates(true)}
                  className="btn-app-secondary"
                />
              </Gate_Permission>

              {/* View Toggle: List <-> Grid */}
              <Button_Toolbar
                icon={viewMode === "grid" ? ListBulletIcon : Squares2X2Icon}
                label={viewMode === "grid" ? "List" : "Grid"}
                onClick={() => setViewMode(viewMode === "grid" ? "list" : "grid")}
                className={`border-0 shadow-lg transition-all ${viewMode === "grid" ? "bg-indigo-600 hover:bg-indigo-700 text-white" : "btn-app-secondary"}`}
                title={viewMode === "grid" ? "Switch to list view" : "Switch to grid view"}
              />

              {/* Clear Filters Button */}
              {(categoryFilter.length > 0 || statusFilter.length > 0 || typeFilter.length > 0) && (
                <Button_Toolbar
                  icon={XMarkIcon}
                  label="Clear"
                  onClick={() => {
                    setCategoryFilter([]);
                    setStatusFilter([]);
                    setTypeFilter([]);
                  }}
                  className="btn-app-danger"
                />
              )}

              {/* Categories Filter */}
              <Filter_Menu
                icon={Squares2X2Icon}
                label="Category"
                multiSelect
                value={categoryFilter}
                onChange={setCategoryFilter}
                isOpen={isFilterCategoriesOpen}
                setIsOpen={setIsFilterCategoriesOpen}
                showHelp={isTrainingMode}
                options={[{ value: "all", label: "All Categories", description: "Shows documents from every category." }, ...sortedCategories.map((cat) => ({ value: String(cat.id), label: cat.name, description: `Shows only documents in the "${cat.name}" category.` }))]}
              />

              {/* Status Filter */}
              <Filter_Menu
                icon={CheckCircleIcon}
                label="Status"
                multiSelect
                value={statusFilter}
                onChange={setStatusFilter}
                isOpen={isFilterStatusOpen}
                setIsOpen={setIsFilterStatusOpen}
                activeClass={getStatusFilterButtonClass()}
                showHelp={isTrainingMode}
                options={[
                  { value: "all", label: "All Statuses", description: "Shows documents in every status." },
                  { value: "signed", label: "Signed", description: "Shows only documents that have signatures." },
                  { value: "unsigned", label: "Unsigned", description: "Shows only documents without signatures." },
                  ...sortedDocStatuses.map((st) => ({ value: String(st.id), label: st.name, description: st.description || `Shows only documents with the "${st.name}" status.` })),
                ]}
              />

              {/* Type Filter */}
              <Filter_Menu
                icon={TagIcon}
                label="Type"
                multiSelect
                value={typeFilter}
                onChange={setTypeFilter}
                isOpen={isFilterTypeOpen}
                setIsOpen={setIsFilterTypeOpen}
                activeClass="bg-indigo-600 hover:bg-indigo-700 text-white"
                showHelp={isTrainingMode}
                dropdownStyle={{ maxHeight: "300px", overflowY: "auto" }}
                options={[{ value: "all", label: "All Types", description: "Shows all document entity types." }, ...entityTypeOptions.map((type) => ({ value: type, label: type, description: `Shows only documents with type "${type}".` }))]}
              />
            </>
          )}
        </PageTableFooter>
      </div>

      {/* Template Editor Modal */}
      {isTemplateEditorOpen && (
        <Modal_Template_Editor
          template={editingTemplate}
          readOnly={templateReadOnly}
          onCustomize={templateReadOnly && hasPermission("templates", "write") ? () => handleCustomizeTemplate(editingTemplate) : undefined}
          onSave={handleSaveTemplate}
          onClose={() => {
            setIsTemplateEditorOpen(false);
            setEditingTemplate(null);
            setTemplateReadOnly(false);
          }}
        />
      )}

      {/* Document Upload Modal */}
      <Modal_Document_Form
        isOpen={isModalOpen && modalContent === "document-form"}
        onClose={closeModal}
        onSubmit={handleSubmitDocument}
      />

      {/* Document Viewer Modal */}
      <Modal_Viewer_Document
        isOpen={isViewerOpen}
        onClose={() => setIsViewerOpen(false)}
        document={viewerDoc}
        onEdit={handleEditFromViewer}
        onSign={handleSignFromViewer}
        onWorkflow={(doc) => {
          setWorkflowDoc(doc);
          setShowWorkflowStatus(true);
        }}
      />

      {showWorkflowAssign && workflowDoc && (
        <WorkflowModal
          documentId={workflowDoc.id}
          onClose={() => setShowWorkflowAssign(false)}
          onAssigned={() => {
            setShowWorkflowAssign(false);
            setShowWorkflowStatus(true);
            loadDocuments();
          }}
        />
      )}

      <Modal_Generic isOpen={showWorkflowStatus} onClose={() => setShowWorkflowStatus(false)} fullScreen={true} noPadding={true}>
        {showWorkflowStatus && workflowDoc && (
          <div className="bg-white dark:bg-gray-900 h-full overflow-auto p-1">
            <div className="align-items-center d-flex justify-content-between mb-3">
              <div>
                <h3 className="font-semibold mb-1 text-lg">Workflow</h3>
                <p className="mb-0 text-muted text-sm">{workflowDoc.original_filename}</p>
              </div>
              <div className="d-flex gap-2">
                <button type="button" onClick={() => setShowWorkflowAssign(true)} className="btn btn-primary btn-sm">
                  Assign
                </button>
                <button type="button" onClick={() => setShowWorkflowStatus(false)} className="btn ui-btn-outline-secondary-sm">
                  Close
                </button>
              </div>
            </div>
            <WorkflowStatusTracker documentId={workflowDoc.id} currentUserId={user?.id} onWorkflowUpdated={loadDocuments} />
          </div>
        )}
      </Modal_Generic>

      {/* Document Edit Modal */}
      <Modal_Edit_Document isOpen={isEditOpen} onClose={() => setIsEditOpen(false)} document={editDoc} onSave={handleSaveEdit} />

      {/* History Modal */}
      <Modal_Document_History
        isOpen={isHistoryOpen}
        onClose={() => setIsHistoryOpen(false)}
        historyDoc={historyDoc}
        historyItems={historyItems}
        onReplaceContent={handleReplaceContent}
      />

      {/* Sign Document Modal */}
      <Modal_Document_Sign
        isOpen={isSignOpen}
        onClose={() => setIsSignOpen(false)}
        signDoc={signDoc}
        signaturePreview={signaturePreview}
        user={user}
        signLoading={signLoading}
        onSubmitSign={handleSubmitSign}
      />

      {/* Categories Management Modal */}
      <Modal_Documents_Settings
        isOpen={showPageControls}
        onClose={() => {
          setShowPageControls(false);
          setIsCategoriesOpen(false);
          setShowStatusManager(false);
          cancelEditCategory();
        }}
        onSave={async () => {
          await savePageSettings("documents", pendingSettings);
        }}
        onOpenCategories={() => {
          setIsCategoriesOpen(true);
          void loadCategories();
        }}
        onOpenStatuses={() => setShowStatusManager(true)}
        subpageContent={
          isCategoriesOpen ? (
            <Modal_Document_Categories
              isOpen={isCategoriesOpen}
              container="inline"
              onClose={() => {
                setIsCategoriesOpen(false);
                cancelEditCategory();
              }}
              categories={categories}
              sortedCategories={sortedCategories}
              loading={categoriesLoading}
              error={categoryError}
              editingCatId={editingCatId}
              editingCatName={editingCatName}
              setEditingCatName={setEditingCatName}
              editingCatDesc={editingCatDesc}
              setEditingCatDesc={setEditingCatDesc}
              startEditCategory={startEditCategory}
              saveEditCategory={saveEditCategory}
              cancelEditCategory={cancelEditCategory}
              handleDeleteCategory={handleDeleteCategory}
              newCatName={newCatName}
              setNewCatName={setNewCatName}
              newCatDesc={newCatDesc}
              setNewCatDesc={setNewCatDesc}
              handleCreateCategory={handleCreateCategory}
            />
          ) : showStatusManager ? (
            <Modal_ManageLookup
              isOpen={showStatusManager}
              container="inline"
              onClose={() => setShowStatusManager(false)}
              title="Manage Statuses"
              entityLabel="status"
              items={docStatuses}
              onItemsChanged={loadDocStatuses}
              api={documentStatusesAPI}
            />
          ) : null
        }
        pendingSettings={pendingSettings}
        setPendingSettings={setPendingSettings}
      />

      <Modal_MultiEdit
        isOpen={showMultiEdit}
        onClose={() => setShowMultiEdit(false)}
        title={`Edit ${selectedIds.size} Document${selectedIds.size !== 1 ? "s" : ""}`}
        fields={docMultiEditFields}
        selectedItems={documents.filter((d) => selectedIds.has(d.id))}
        onSave={handleDocMultiEditSave}
        saving={multiSaving}
      />
    </div>
  );
}
