import compactButtonLabel from "../../../Shared/utils/compactButtonLabel";

/**
 * showConfirm — Bootstrap-styled imperative confirmation dialog.
 *
 * Replaces window.confirm() with a styled modal that shows the company name
 * in the header instead of the browser URL/IP.
 *
 * Usage:
 *   const ok = await showConfirm('Delete this item?');
 *   const ok = await showConfirm('Continue?', { confirmLabel: 'Continue', danger: false });
 */

function getCompanyName() {
  try {
    const b = JSON.parse(localStorage.getItem("app_branding") || "{}");
    return b.companyName || "Confirm";
  } catch {
    return "Confirm";
  }
}

export function showConfirm(message, { confirmLabel = "Delete", cancelLabel = "Cancel", danger = true } = {}) {
  return new Promise((resolve) => {
    // Remove any stale dialog
    document.getElementById("__bm_confirm_wrap")?.remove();
    document.getElementById("__bm_confirm_bd")?.remove();

    const companyName = getCompanyName();
    const headerClass = danger ? "bg-danger text-white" : "bg-primary text-white";
    const btnClass = danger ? "btn-danger" : "btn-primary";
    const compactConfirmLabel = compactButtonLabel(confirmLabel);
    const compactCancelLabel = compactButtonLabel(cancelLabel);

    // Backdrop
    const backdrop = document.createElement("div");
    backdrop.id = "__bm_confirm_bd";
    backdrop.style.cssText = "position:fixed;inset:0;z-index:20000;background:rgba(0,0,0,0.5);";
    document.body.appendChild(backdrop);

    // Dialog wrapper (centers the modal-content)
    const wrap = document.createElement("div");
    wrap.id = "__bm_confirm_wrap";
    wrap.style.cssText = "position:fixed;inset:0;z-index:20001;display:flex;align-items:center;justify-content:center;padding:1rem;";
    wrap.innerHTML = `
      <div style="width:100%;max-width:400px;">
        <div class="modal-content bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 shadow border-0 rounded-3 overflow-hidden" style="background-color: var(--bs-body-bg, #fff);">
          <div class="modal-header ${headerClass} border-0 rounded-top-3 px-3 py-2">
            <h6 class="modal-title fw-semibold mb-0">${companyName}</h6>
          </div>
          <div class="modal-body bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 px-3 py-3" style="background-color: var(--bs-body-bg, #fff); color: var(--bs-body-color, inherit);">
            <p class="mb-0">${message}</p>
          </div>
          <div class="modal-footer bg-white dark:bg-gray-800 border-top-0 px-3 pb-3 pt-1 gap-2 justify-content-end" style="background-color: var(--bs-body-bg, #fff);">
            <button type="button" class="btn btn-secondary btn-sm" id="__bm_cancel_btn">${compactCancelLabel}</button>
            <button type="button" class="btn ${btnClass} btn-sm" id="__bm_ok_btn">${compactConfirmLabel}</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(wrap);

    const cleanup = (result) => {
      wrap.remove();
      backdrop.remove();
      resolve(result);
    };

    document.getElementById("__bm_ok_btn").addEventListener("click", () => cleanup(true));
    document.getElementById("__bm_cancel_btn").addEventListener("click", () => cleanup(false));
    backdrop.addEventListener("click", () => cleanup(false));
  });
}
