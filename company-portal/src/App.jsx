import React, { useEffect } from "react";
import { BrowserRouter as Router, Routes, Route, Navigate } from "react-router-dom";
import Login from "./pages/Login";
import CompanyManagement from "./pages/CompanyManagement";
import CompanyLogging from "./pages/CompanyLogging";
import PortalShell from "./components/PortalShell";

const token = () => localStorage.getItem("cc_token");

function ProtectedRoute({ children }) {
  return token() ? children : <Navigate to="/login" replace />;
}

export default function App() {
  useEffect(() => {
    const theme = localStorage.getItem("cc_theme") === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-bs-theme", theme);
    document.body.setAttribute("data-bs-theme", theme);
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, []);

  return (
    <Router>
      <div>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <PortalShell>
                  <CompanyManagement />
                </PortalShell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/logs"
            element={
              <ProtectedRoute>
                <PortalShell>
                  <CompanyLogging />
                </PortalShell>
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
    </Router>
  );
}
