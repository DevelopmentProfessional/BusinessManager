import React from "react";
import { getUserFacingApiError } from "../../../services/api";

/**
 * PageErrorBoundary — catches render-phase errors in any child component tree
 * and shows a recovery UI instead of a blank white page.
 *
 * Usage:
 *   <PageErrorBoundary>
 *     <SomePage />
 *   </PageErrorBoundary>
 */
export default class PageErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error) {
    const msg = String(error?.message || "");
    if (
      msg.includes("Failed to fetch dynamically imported module") ||
      msg.includes("Importing a module script failed") ||
      msg.includes("error loading dynamically imported module")
    ) {
      const lastReload = sessionStorage.getItem("last_chunk_reload");
      const now = Date.now();
      if (!lastReload || now - parseInt(lastReload, 10) > 10000) {
        sessionStorage.setItem("last_chunk_reload", String(now));
        window.location.reload();
      }
    }
  }

  handleReload() {
    const msg = String(this.state.error?.message || "");
    if (
      msg.includes("Failed to fetch dynamically imported module") ||
      msg.includes("Importing a module script failed") ||
      msg.includes("error loading dynamically imported module")
    ) {
      window.location.reload();
      return;
    }
    this.setState({ hasError: false, error: null });
  }

  render() {
    if (this.state.hasError) {
      const userFacing = getUserFacingApiError(this.state.error, "An unexpected error occurred. Please try again.", { allowErrorMessage: false });
      return (
        <div className="app-error-boundary align-items-center d-flex flex-column justify-content-center p-1 text-center">
          <div className="app-error-boundary__icon mb-3">⚠</div>
          <h4 className="fw-semibold mb-2">Something went wrong on this page</h4>
          <p className="app-error-boundary__message mb-1 small text-muted">An unexpected error occurred. This is usually a temporary issue. Try reloading or navigating back.</p>
          <p className="app-error-boundary__details bg-light border mt-2 p-2 rounded small text-danger text-start">
            {userFacing.message}
            {userFacing.requestId && <span className="d-block mt-1 text-muted">Reference: {userFacing.requestId}</span>}
          </p>
          {userFacing.solutionUrl && (
            <a className="small" href={userFacing.solutionUrl} target="_blank" rel="noreferrer">
              Get help
            </a>
          )}
          <div className="d-flex gap-2 mt-3">
            <button className="btn btn-primary btn-sm" onClick={() => this.handleReload()}>
              Retry
            </button>
            <button
              className="btn ui-btn-outline-secondary-sm"
              onClick={() => {
                window.history.back();
                this.handleReload();
              }}
            >
              Back
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
