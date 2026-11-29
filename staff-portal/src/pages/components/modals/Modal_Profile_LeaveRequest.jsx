import React from "react";
import { InputDate, InputTextarea } from "../../../../../Shared/components/Inputs";
import Modal from "./Modal";
import Button_Toolbar from "../buttons/Button_Toolbar";
import Dropdown_Custom from "../dropdowns/Dropdown_Custom";
import { XMarkIcon, CheckIcon } from "../../../../../Shared/icons";

export default function Modal_Profile_LeaveRequest({
  isOpen,
  onClose,
  onSubmit,
  leaveForm,
  setLeaveForm,
  leaveModalType,
  setLeaveModalType,
  leaveError,
  setLeaveError,
  leaveSubmitting = false,
}) {
  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="New Request"
      footer={
        <div className="d-flex gap-2 justify-content-start align-items-center">
          <Button_Toolbar icon={CheckIcon} label={leaveSubmitting ? "Submitting…" : "Submit"} type="submit" form="profile-leave-form" className="btn-primary" disabled={leaveSubmitting} title="Submit request" />
          <Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={onClose} className="btn-outline-secondary" title="Cancel" />
        </div>
      }
    >
      <form id="profile-leave-form" onSubmit={onSubmit} className="p-1">
        {leaveError && <div className="alert alert-danger mb-2 py-1 small">{leaveError}</div>}
        <div className="mb-2">
          <label className="form-label ui-form-label-sm">Request Type</label>
          <Dropdown_Custom
            className="ui-control-sm"
            value={leaveModalType}
            onChange={(e) => {
              setLeaveModalType(e.target.value);
              setLeaveForm({ start_date: "", end_date: "", notes: "" });
              setLeaveError?.("");
            }}
            options={[
              { value: "vacation", label: "Vacation" },
              { value: "sick", label: "Sick" },
              { value: "onboarding", label: "Onboarding" },
              { value: "offboarding", label: "Offboarding" },
            ]}
            placeholder="Request type"
            closeOnSelect
          />
        </div>
        {leaveModalType === "vacation" || leaveModalType === "sick" ? (
          <>
            <div className="mb-2">
              <label className="form-label ui-form-label-sm">Start Date</label>
              <InputDate className="form-control ui-control-sm" value={leaveForm.start_date} onChange={(e) => setLeaveForm((f) => ({ ...f, start_date: e.target.value }))} required />
            </div>
            <div className="mb-2">
              <label className="form-label ui-form-label-sm">End Date</label>
              <InputDate className="form-control ui-control-sm" value={leaveForm.end_date} min={leaveForm.start_date || undefined} onChange={(e) => setLeaveForm((f) => ({ ...f, end_date: e.target.value }))} required />
            </div>
          </>
        ) : (
          <div className="mb-2">
            <label className="form-label ui-form-label-sm">Requested Date (optional)</label>
            <InputDate className="form-control ui-control-sm" value={leaveForm.start_date} onChange={(e) => setLeaveForm((f) => ({ ...f, start_date: e.target.value }))} />
          </div>
        )}
        <div className="mb-0">
          <label className="form-label ui-form-label-sm">Notes (optional)</label>
          <InputTextarea className="form-control ui-control-sm" rows={6} value={leaveForm.notes} onChange={(e) => setLeaveForm((f) => ({ ...f, notes: e.target.value }))} placeholder="Reason or additional info..." />
        </div>
      </form>
    </Modal>
  );
}
