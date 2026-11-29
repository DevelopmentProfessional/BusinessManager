import React, { useState } from "react";
import { InputTextarea } from "../../../../../Shared/components/Inputs";
import { DocumentIcon, XMarkIcon, ArrowDownTrayIcon } from "../../../../../Shared/icons";
import Modal from "./Modal";
import Button_Toolbar from "../buttons/Button_Toolbar";
import Footer_Actions from "../footers/Footer_Actions";
import { documentsAPI } from "../../../services/api";
import { ErrorState } from "../feedback";

function formatFileSize(bytes) {
  if (!bytes) return "0 B";
  const k = 1024;
  const sizes = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}

export default function Modal_DocumentUpload({ isOpen, onClose, entityType, entityId, title = "Attach document", onUploaded }) {
  const [description, setDescription] = useState("");
  const [file, setFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);
  const [dragActive, setDragActive] = useState(false);

  const reset = () => {
    setDescription("");
    setFile(null);
    setError(null);
    setUploading(false);
    setDragActive(false);
  };

  const handleClose = () => {
    reset();
    onClose();
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!file || entityId == null) {
      setError("Select a file to upload.");
      return;
    }
    setUploading(true);
    setError(null);
    try {
      const res = await documentsAPI.upload(file, description, {
        entity_type: entityType,
        entity_id: entityId,
      });
      onUploaded?.(res?.data);
      handleClose();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || "Upload failed.");
      setUploading(false);
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={handleClose} noPadding>
      <form onSubmit={handleSubmit} className="ui-component-shell">
        <div className="component-header">
          <div className="component-header-left">{title}</div>
          <div className="component-header-center"></div>
          <div className="component-header-right"></div>
        </div>

        <div className="component-body">
          <div className="component-body-inner">
          <div
            className={`border border-2 border-dashed rounded p-1 text-center ${dragActive ? "border-primary bg-primary bg-opacity-10" : ""}`}
            onDragEnter={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={(e) => {
              e.preventDefault();
              setDragActive(false);
            }}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const f = e.dataTransfer.files?.[0];
              if (f) setFile(f);
            }}
          >
            {file ? (
              <>
                <p className="fw-medium mb-1 small">{file.name}</p>
                <p className="mb-2 ui-small-muted">{formatFileSize(file.size)}</p>
                <button type="button" className="btn btn-outline-danger btn-sm" onClick={() => setFile(null)}>
                  Remove
                </button>
              </>
            ) : (
              <>
                <DocumentIcon className="mb-2 mx-auto text-muted" style={{ width: 40, height: 40 }} />
                <p className="mb-2 ui-small-muted">Drag and drop or choose a file</p>
                <input type="file" id="modal-doc-upload-file" className="d-none" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                <label htmlFor="modal-doc-upload-file" className="btn btn-outline-primary btn-sm mb-0">
                  Select file
                </label>
              </>
            )}
          </div>
          <div className="form-floating mt-3">
            <InputTextarea id="po_doc_desc" rows={6} className="ui-description-textarea form-control form-control-sm" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Description" disabled={uploading} />
            <label htmlFor="po_doc_desc">Description (optional)</label>
          </div>
          {error && <ErrorState description={error} className="mb-0 mt-2" />}
          </div>{/* /component-body-inner */}
        </div>{/* /component-body */}

        <div className="component-footer">
          <Footer_Actions
            start={
              <Button_Toolbar
                type="submit"
                icon={ArrowDownTrayIcon}
                label={uploading ? "Uploading…" : "Upload"}
                className="btn-primary"
                disabled={uploading || !file}
                title="Upload file"
              />
            }
            center={<Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={handleClose} disabled={uploading} className="btn-outline-secondary" title="Cancel" />}
          />
        </div>
      </form>
    </Modal>
  );
}
