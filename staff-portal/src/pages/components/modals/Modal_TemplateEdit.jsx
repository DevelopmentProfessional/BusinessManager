import React, { useState, useRef, lazy, Suspense, useCallback, useMemo } from "react";
import { InputTextarea, InputText } from "../../../../../Shared/components/Inputs";
import { XMarkIcon, CheckIcon, PhotoIcon, TableCellsIcon, VariableIcon, MagnifyingGlassIcon, ArrowPathIcon, EyeIcon, EyeSlashIcon, PencilIcon, DocumentTextIcon } from "../../../../../Shared/icons";
import { TEMPLATE_VARIABLES, SCOPE_PAGE_CONTEXT, LAYOUT_TEMPLATES } from "../utils/Utils_TemplateVariables";
import { documentsAPI } from "../../../services/api";
import Editor_Toolbar from "../editors/Editor_Toolbar";
import Modal from "./Modal";
import Button_Toolbar from "../buttons/Button_Toolbar";
import { sortItemsAlphabetically } from "../../../utils/displaySort";
import Dropdown_Custom from "../dropdowns/Dropdown_Custom";

const Editor_RichText = lazy(() => import("../editors/Editor_RichText"));

// ─── Constants ────────────────────────────────────────────────────────────────

const TEMPLATE_TYPES = [
  { value: "email", label: "Email" },
  { value: "invoice", label: "Invoice" },
  { value: "receipt", label: "Receipt" },
  { value: "memo", label: "Memo" },
  { value: "quote", label: "Quote" },
  { value: "catalogue", label: "Catalogue" },
  { value: "purchase_order", label: "Purchase Order" },
  { value: "payslip", label: "Payslip" },
  { value: "custom", label: "Custom" },
];

const PAGE_OPTIONS = [
  { value: "clients", label: "Clients" },
  { value: "employees", label: "Employees" },
  { value: "sales", label: "Sales" },
  { value: "schedule", label: "Schedule" },
  { value: "services", label: "Services" },
  { value: "inventory", label: "Inventory" },
  { value: "suppliers", label: "Suppliers" },
];

// Tailwind colour helpers for scope badges
const SCOPE_COLORS = {
  gray: "bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300",
  blue: "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300",
  green: "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300",
  amber: "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300",
  purple: "bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300",
};

const PAGE_LABEL = {
  clients: "Clients",
  employees: "Employees",
  sales: "Sales",
  schedule: "Schedule",
  services: "Services",
  inventory: "Inventory",
  suppliers: "Suppliers",
};

// ─── Picker tab IDs ───────────────────────────────────────────────────────────
const TAB_NONE = null;
const TAB_VARS = "vars";
const TAB_LAYOUTS = "layouts";
const TAB_IMAGES = "images";

// ─── Component ────────────────────────────────────────────────────────────────

export default function Modal_Template_Editor({ template, onSave, onClose, onCustomize, readOnly = false }) {
  const isNew = !template?.id;
  const isStandard = template?.is_standard === true;

  // ── Meta state ──────────────────────────────────────────────────────────────
  const [name, setName] = useState(template?.name || "");
  const [description, setDescription] = useState(template?.description || "");
  const [templateType, setTemplateType] = useState(template?.template_type || "custom");
  const [accessiblePages, setAccessiblePages] = useState(() => {
    try {
      return JSON.parse(template?.accessible_pages || "[]");
    } catch {
      return [];
    }
  });
  const [content, setContent] = useState(template?.content || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saveStatus, setSaveStatus] = useState("idle");

  // ── Picker state ─────────────────────────────────────────────────────────────
  const [activeTab, setActiveTab] = useState(TAB_NONE);
  const [openScope, setOpenScope] = useState(null);
  const [images, setImages] = useState([]);
  const [loadingImgs, setLoadingImgs] = useState(false);
  const [showPagesDropup, setShowPagesDropup] = useState(false);
  const [showInsertDropup, setShowInsertDropup] = useState(false);
  const [showTemplateDetails, setShowTemplateDetails] = useState(false);
  const [editorInstance, setEditorInstance] = useState(null);
  const [zoomLevel, setZoomLevel] = useState(1);
  const [isEditorMinimized, setIsEditorMinimized] = useState(false);

  const editorRef = useRef(null);
  const originalPages = useMemo(() => {
    try {
      return JSON.parse(template?.accessible_pages || "[]");
    } catch {
      return [];
    }
  }, [template?.accessible_pages]);
  const isDirty = name !== (template?.name || "") || description !== (template?.description || "") || templateType !== (template?.template_type || "custom") || JSON.stringify([...accessiblePages].sort()) !== JSON.stringify([...originalPages].sort()) || content !== (template?.content || "");
  const sortedTemplateTypes = useMemo(() => sortItemsAlphabetically(TEMPLATE_TYPES, ["label"]), []);
  const sortedPageOptions = useMemo(() => sortItemsAlphabetically(PAGE_OPTIONS, ["label"]), []);
  const sortedLayoutTemplates = useMemo(() => sortItemsAlphabetically(LAYOUT_TEMPLATES, ["label"]), []);
  const sortedImages = useMemo(() => sortItemsAlphabetically(images, ["original_filename", "filename"]), [images]);
  const visibleScopes = useMemo(
    () =>
      Object.keys(TEMPLATE_VARIABLES).filter((scope) => {
        if (accessiblePages.length === 0) return true;
        const pages = SCOPE_PAGE_CONTEXT[scope]?.pages || [];
        return pages.some((page) => accessiblePages.includes(page));
      }),
    [accessiblePages]
  );
  const visibleLayouts = useMemo(() => sortedLayoutTemplates.filter((layout) => accessiblePages.length === 0 || layout.pages.some((page) => accessiblePages.includes(page))), [accessiblePages, sortedLayoutTemplates]);

  // ── Helpers ──────────────────────────────────────────────────────────────────

  const toggleTab = (tab) => setActiveTab((prev) => (prev === tab ? TAB_NONE : tab));

  const insertVariable = (key) => {
    const editor = editorRef.current;
    if (editor) editor.chain().focus().insertContent(`{{${key}}}`).run();
  };

  const insertHtml = (html) => {
    const editor = editorRef.current;
    if (editor) editor.chain().focus().insertContent(html).run();
  };

  const insertImage = (doc) => {
    const editor = editorRef.current;
    if (!editor) return;
    const src = documentsAPI.fileUrl(doc.id);
    const alt = doc.original_filename || doc.filename || "";
    editor.chain().focus().setImage({ src, alt, width: 320, wrapMode: "through", x: 0, y: 0 }).run();
    setActiveTab(TAB_NONE);
  };

  const editorCallbackRef = useCallback((instance) => {
    editorRef.current = instance;
    setEditorInstance(instance || null);
  }, []);

  const loadImages = async () => {
    setLoadingImgs(true);
    try {
      const res = await documentsAPI.getAll();
      const docs = Array.isArray(res?.data) ? res.data : Array.isArray(res) ? res : [];
      setImages(
        sortItemsAlphabetically(
          docs.filter((d) => (d.content_type || "").startsWith("image/")),
          ["original_filename", "filename"]
        )
      );
    } catch {
      setImages([]);
    } finally {
      setLoadingImgs(false);
    }
  };

  const handleTabClick = (tab) => {
    if (tab === TAB_IMAGES && activeTab !== TAB_IMAGES && images.length === 0) loadImages();
    toggleTab(tab);
  };

  const handlePageToggle = (page) => setAccessiblePages((prev) => (prev.includes(page) ? prev.filter((p) => p !== page) : [...prev, page]));

  const handleSave = async () => {
    if (readOnly) return;
    if (!name.trim()) {
      setError("Template name is required");
      return;
    }
    setSaving(true);
    setSaveStatus("saving");
    setError("");
    try {
      await onSave({
        name: name.trim(),
        description: description.trim() || null,
        template_type: templateType,
        accessible_pages: JSON.stringify(accessiblePages),
        content,
        is_standard: isStandard,
      });
      setSaveStatus("saved");
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to save template");
      setSaveStatus("error");
    } finally {
      setSaving(false);
    }
  };

  const handleUndo = () => {
    editorInstance?.chain().focus().undo().run();
  };

  const handleRedo = () => {
    editorInstance?.chain().focus().redo().run();
  };

  // ── Scope row in Variables panel ─────────────────────────────────────────────
  const renderScopeRow = (scope) => {
    const vars = sortItemsAlphabetically(TEMPLATE_VARIABLES[scope] || [], ["key", "description"]);
    const ctx = SCOPE_PAGE_CONTEXT[scope] || { label: scope, pages: [], color: "gray" };
    const isOpen = openScope === scope;
    return (
      <div key={scope}>
        <button type="button" onClick={() => setOpenScope(isOpen ? null : scope)} className="dark:hover:text-primary-400 flex hover:text-primary-600 items-center justify-between py-0.5 w-full">
          <div className="flex gap-1.5 items-center">
            <span className="capitalize dark:text-gray-300 font-semibold text-gray-700 text-xs">{ctx.label}</span>
            {/* Page badges */}
            <div className="flex gap-1">
              {ctx.pages.map((pg) => (
                <span key={pg} className={`text-[10px] px-1 rounded ${SCOPE_COLORS[ctx.color]}`}>
                  {PAGE_LABEL[pg] || pg}
                </span>
              ))}
            </div>
          </div>
        </button>

        {isOpen && (
          <div className="flex flex-wrap gap-1 pb-1 pl-0">
            {vars.map((v) => (
              <button
                key={v.key}
                type="button"
                onClick={() => insertVariable(v.key)}
                title={v.description}
                className={`px-0 py-0.5 rounded text-xs border ${
                  v.isLayout
                    ? "bg-amber-100 dark:bg-amber-900/30 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-700 hover:bg-amber-200 dark:hover:bg-amber-800/50"
                    : "bg-primary-100 dark:bg-primary-900/30 text-primary-700 dark:text-primary-300 border-primary-200 dark:border-primary-700 hover:bg-primary-200 dark:hover:bg-primary-800/50"
                }`}
              >
                {v.isLayout ? "⊞ " : ""}
                {`{{${v.key}}}`}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  };

  // ─────────────────────────────────────────────────────────────────────────────

  return (
    <Modal isOpen onClose={onClose} noPadding fullScreen>
      <div className="ui-component-shell">
        <div className="component-header">
          <div className="component-header-left">
            <DocumentTextIcon className="app-icon me-1 text-muted" aria-hidden="true" />
            {readOnly ? (
              "View Template"
            ) : isNew ? (
              <>
                <span className="text-nowrap">New Template</span>
                <InputText
                  type="text"
                  value={name}
                  onChange={(e) => {
                    setName(e.target.value);
                    setSaveStatus("idle");
                  }}
                  className="form-control form-control-sm ms-auto"
                  placeholder="Template name"
                  aria-label="Template name"
                  style={{ maxWidth: "20rem" }}
                />
              </>
            ) : (
              "Edit Template"
            )}
          </div>
          <div className="component-header-center"></div>
          <div className="component-header-right"></div>
        </div>

        {/* ── Zoom Range Bar ─────────────────────────────────────────────────── */}
        <div className="align-items-center bg-gray-50 border-bottom border-gray-200 d-flex dark:bg-gray-800 dark:border-gray-700 flex-shrink-0 gap-2 px-3 py-1 w-100">
          <MagnifyingGlassIcon className="flex-shrink-0 text-muted ui-icon-4" title="Zoom" />
          <input type="range" min="0.5" max="2" step="0.05" value={zoomLevel} onChange={(e) => setZoomLevel(parseFloat(e.target.value) || 1)} className="flex-grow-1 form-range" title={`${Math.round(zoomLevel * 100)}%`} style={{ cursor: "pointer" }} />
          <span className="text-muted text-xs" aria-live="polite">
            {Math.round(zoomLevel * 100)}%
          </span>
          <button type="button" onClick={() => setZoomLevel(1)} className="align-items-center btn btn-outline-secondary btn-sm d-flex flex-shrink-0 justify-content-center p-1 rounded-circle" title="Reset zoom to 100%">
            <ArrowPathIcon className="ui-icon-4" />
          </button>
        </div>

        {/* ── Body ───────────────────────────────────────────────────────────── */}
        <div className="component-body">
          <div className="component-body-inner template-editor-body">
            {/* Error banner */}
            <div className="flex-shrink-0 pb-0 pt-1 px-1">{error && <div className="bg-red-50 dark:bg-red-900/20 px-0 py-1 rounded text-red-600 text-sm">{error}</div>}</div>

            {/* ── Editor area ─────────────────────────────────────────────────── */}
            <div className="flex flex-1 flex-col overflow-hidden template-editor-content-shell">
              {/* ── Variables panel ─────────────────────────────────────────── */}
              {!readOnly && activeTab === TAB_VARS && (
                <div className="bg-gray-50 border-b border-gray-200 dark:bg-gray-800 dark:border-gray-700 flex-shrink-0 max-h-52 overflow-y-auto px-1 py-0">
                  <p className="dark:text-gray-500 mb-1.5 text-[10px] text-gray-400">
                    Click a variable to insert it. Coloured badges show which page populates it.
                    <span className="dark:text-amber-400 ml-1 text-amber-600">⊞ table variables</span> render as formatted tables.
                  </p>
                  <div className="space-y-1">{sortItemsAlphabetically(visibleScopes).map(renderScopeRow)}</div>
                </div>
              )}

              {/* ── Layouts panel ───────────────────────────────────────────── */}
              {!readOnly && activeTab === TAB_LAYOUTS && (
                <div className="bg-gray-50 border-b border-gray-200 dark:bg-gray-800 dark:border-gray-700 flex-shrink-0 max-h-52 overflow-y-auto px-1 py-0">
                  <p className="dark:text-gray-500 mb-1.5 text-[10px] text-gray-400">Pre-built HTML blocks. Click to insert at the cursor. Data is filled when the template is used on the matching page.</p>
                  <div className="gap-1.5 grid grid-cols-2">
                    {visibleLayouts.map((layout) => (
                      <button key={layout.id} type="button" onClick={() => insertHtml(layout.html)} className="border border-gray-200 dark:border-gray-600 dark:hover:bg-primary-900/20 hover:bg-primary-50 hover:border-primary-400 p-0 rounded text-left transition-colors">
                        <div className="flex gap-1 items-start justify-between">
                          <span className="dark:text-gray-200 font-medium leading-tight text-gray-800 text-xs">{layout.label}</span>
                          <div className="flex flex-col flex-shrink-0 gap-0.5">
                            {layout.pages.map((pg) => (
                              <span key={pg} className="bg-primary-100 dark:bg-primary-900/30 dark:text-primary-300 px-1 rounded text-[9px] text-primary-700 whitespace-nowrap">
                                {PAGE_LABEL[pg]}
                              </span>
                            ))}
                          </div>
                        </div>
                        <p className="dark:text-gray-400 leading-tight mt-0.5 text-[10px] text-gray-500">{layout.description}</p>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* ── Images panel ────────────────────────────────────────────── */}
              {!readOnly && activeTab === TAB_IMAGES && (
                <div className="bg-gray-50 border-b border-gray-200 dark:bg-gray-800 dark:border-gray-700 flex-shrink-0 max-h-52 overflow-y-auto px-1 py-0">
                  {loadingImgs ? (
                    <p className="text-gray-500 text-xs">Loading images…</p>
                  ) : sortedImages.length === 0 ? (
                    <p className="ui-muted-xs">No images found. Upload images in the Documents section first, then return here.</p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {sortedImages.map((doc) => (
                        <button
                          key={doc.id}
                          type="button"
                          onClick={() => insertImage(doc)}
                          title={`Insert: ${doc.original_filename || doc.filename}`}
                          className="border border-gray-200 dark:border-gray-600 dark:hover:bg-primary-900/20 flex flex-col gap-1 hover:bg-primary-50 hover:border-primary-400 items-center p-1 rounded transition-colors"
                        >
                          <img
                            src={documentsAPI.fileUrl(doc.id)}
                            alt={doc.original_filename || ""}
                            className="h-16 object-cover rounded w-16"
                            onError={(e) => {
                              e.target.style.display = "none";
                            }}
                          />
                          <span className="dark:text-gray-400 max-w-[64px] text-gray-600 text-xs truncate">{doc.original_filename || doc.filename}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Rich text editor */}
              <div className="flex-1 h-full min-h-0 overflow-hidden p-0 template-editor-richtext-wrap w-100" style={{ zoom: zoomLevel }}>
                <Suspense fallback={<div className="flex h-full items-center justify-center text-gray-500 text-sm">Loading editor…</div>}>
                  <Editor_RichText ref={editorCallbackRef} content={content} onChange={readOnly ? undefined : setContent} editable={!readOnly} />
                </Suspense>
              </div>
            </div>
            {/* /component-body-inner */}
          </div>
          {/* /component-body-inner */}
        </div>
        {/* /component-body */}

        {/* ── Footer ─────────────────────────────────────────────────────────── */}
        <div className="component-footer app-modal-footer app-form-footer app-standard-footer d-flex flex-column p-0 template-editor-footer" style={{ gap: 0, alignItems: "stretch" }}>
          {/* Row 1: editor controls */}
          {!readOnly && !isEditorMinimized && (
            <div className="template-editor-toolbar-shell template-editor-footer-row w-100">
              <Editor_Toolbar editorType="richtext" editor={editorInstance} onSave={handleSave} onUndo={handleUndo} onRedo={handleRedo} isDirty={isDirty} isSaving={saving} saveStatus={saveStatus} showDesignTab={false} wrapToolbar />
            </div>
          )}
          {/* Row 2: template metadata + dropups */}
          {!readOnly && !isEditorMinimized && (
            <div className="template-editor-meta-row template-editor-footer-row align-items-center border-top d-flex flex-wrap gap-2 px-1 py-1 w-100">
              <div className="template-editor-meta-group align-items-center d-flex flex-wrap gap-2 w-100">
                <div className="ui-pos-rel" style={showPagesDropup ? { zIndex: 30 } : undefined}>
                  <button type="button" className="align-items-center app-menu-trigger btn btn-outline-secondary btn-sm d-flex gap-1" onClick={() => setShowPagesDropup((prev) => !prev)} title="Available pages">
                    Pages
                  </button>
                  {showPagesDropup && (
                    <div className="app-menu-panel bg-white border border-gray-200 bottom-100 dark:bg-gray-800 dark:border-gray-700 mb-2 p-0 position-absolute rounded shadow start-0" style={{ minWidth: "180px", zIndex: 100 }}>
                      {sortedPageOptions.map((pg) => (
                        <label key={pg.value} className="align-items-center app-menu-item d-flex gap-2 py-1">
                          <input
                            type="checkbox"
                            checked={accessiblePages.includes(pg.value)}
                            onChange={() => {
                              handlePageToggle(pg.value);
                              setSaveStatus("idle");
                            }}
                          />
                          <span>{pg.label}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>

                <div className="ui-pos-rel" style={showInsertDropup ? { zIndex: 30 } : undefined}>
                  <button type="button" className="app-menu-trigger btn btn-outline-secondary btn-sm d-flex gap-1" onClick={() => setShowInsertDropup((prev) => !prev)} title="Insert options">
                    Insert
                  </button>
                  {showInsertDropup && (
                    <div className="app-menu-panel bg-white border border-gray-200 bottom-100 dark:bg-gray-800 dark:border-gray-700 mb-2 p-0 position-absolute rounded shadow start-0" style={{ minWidth: "180px", zIndex: 100 }}>
                      <button
                        type="button"
                        className="app-menu-item btn btn-sm text-start w-100"
                        onClick={() => {
                          handleTabClick(TAB_VARS);
                          setShowInsertDropup(false);
                        }}
                      >
                        <VariableIcon className="h-3.5 me-1 w-3.5" /> Variables
                      </button>
                      <button
                        type="button"
                        className="app-menu-item btn btn-sm text-start w-100"
                        onClick={() => {
                          handleTabClick(TAB_LAYOUTS);
                          setShowInsertDropup(false);
                        }}
                      >
                        <TableCellsIcon className="h-3.5 me-1 w-3.5" /> Layouts
                      </button>
                      <button
                        type="button"
                        className="app-menu-item align-items-center btn btn-sm d-flex gap-1 text-start w-100"
                        onClick={() => {
                          handleTabClick(TAB_IMAGES);
                          setShowInsertDropup(false);
                        }}
                      >
                        <PhotoIcon className="h-3.5 me-1 w-3.5" /> Images
                      </button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Row 3: save/cancel */}
          <div className="border-top d-flex align-items-center justify-content-start gap-2 p-1 template-editor-actions w-100">
            {readOnly ? (
              <>
                {onCustomize && <Button_Toolbar icon={PencilIcon} label="" onClick={onCustomize} className="btn-primary" title="Create an editable copy of this template" />}
                <Button_Toolbar icon={XMarkIcon} label="Close" onClick={onClose} className="btn-outline-secondary" title="Close template preview" />
              </>
            ) : (
              <>
                <Button_Toolbar icon={CheckIcon} label={saving ? "Saving…" : isNew ? "Add" : "Save"} onClick={handleSave} disabled={saving} className="btn-primary" title="Save Template" />
                <Button_Toolbar icon={PencilIcon} label="" onClick={() => setShowTemplateDetails(true)} className="btn-outline-secondary" title="Edit template details" />
                <Button_Toolbar
                  icon={isEditorMinimized ? EyeIcon : EyeSlashIcon}
                  label=""
                  onClick={() => setIsEditorMinimized((previous) => !previous)}
                  className="btn-outline-secondary"
                  title={isEditorMinimized ? "Show rich text editor" : "Hide rich text editor"}
                  aria-expanded={!isEditorMinimized}
                />
                <Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={onClose} disabled={saving} className="btn-outline-secondary" title="Cancel" />
              </>
            )}
          </div>
        </div>
        {/* /component-footer */}
      </div>
      {!readOnly && (
        <Modal
          isOpen={showTemplateDetails}
          onClose={() => setShowTemplateDetails(false)}
          title="Template details"
          footer={
            <div className="d-flex gap-2 justify-content-end p-1">
              <Button_Toolbar icon={CheckIcon} label="Done" onClick={() => setShowTemplateDetails(false)} className="btn-primary" title="Done editing template details" />
            </div>
          }
        >
          <div className="d-flex flex-column gap-2">
            <div className="form-floating">
              <InputText
                type="text"
                id="template-details-name"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setSaveStatus("idle");
                }}
                className="form-control ui-control-sm"
                placeholder="Template name"
                aria-label="Template name"
              />
              <label htmlFor="template-details-name">Template name</label>
            </div>
            <Dropdown_Custom
              value={templateType}
              onChange={(e) => {
                setTemplateType(e.target.value);
                setSaveStatus("idle");
              }}
              className="form-select ui-control-sm"
              floatingLabel="Type"
              options={sortedTemplateTypes.map((t) => ({ value: t.value, label: t.label }))}
            />
            <div className="form-floating">
              <InputTextarea
                id="template-details-description"
                value={description}
                onChange={(e) => {
                  setDescription(e.target.value);
                  setSaveStatus("idle");
                }}
                className="form-control ui-control-sm"
                placeholder="Template description"
                aria-label="Template description"
                style={{ minHeight: "6rem" }}
              />
              <label htmlFor="template-details-description">Template description</label>
            </div>
          </div>
        </Modal>
      )}
      {/* /component */}
    </Modal>
  );
}
