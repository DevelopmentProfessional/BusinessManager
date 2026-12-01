/*
 * ============================================================
 * FILE: Employees.jsx
 *
 * PURPOSE:
 *   Central page for managing the employee roster. Provides full CRUD for
 *   employee records, payroll processing, granular per-user permission
 *   management, role administration, and HR workflows including leave,
 *   onboarding, and offboarding requests. Also surfaces real-time chat
 *   with individual employees and an insurance-plans manager.
 *
 * FUNCTIONAL PARTS:
 *   [1]  Imports                  — React, routing, icons, API clients, child modals/components
 *   [2]  Store & Dark-Mode        — Global Zustand store (employees, user, permissions) + dark-mode hook
 *   [3]  Core State               — Editing, permissions, roles, search/filter, and UI-flag state vars
 *   [4]  Payroll State            — Pay-modal form, available weeks, paid-status map
 *   [5]  Chat State               — Chat modal visibility, current chat target, unread counts
 *   [6]  Initialization Effects   — On-mount: load employees + settings; watch employees for pay status
 *   [7]  Unread-Count Loader      — Fetches per-employee unread chat counts from the API
 *   [8]  Role Helpers             — loadRoles(), getRoleName() utilities
 *   [9]  Payroll Helpers          — getCurrentPayPeriod(), isEmployeePaidForCurrentPeriod()
 *   [10] Payroll Handlers         — handleOpenPay(), handlePaySuccess()
 *   [11] Role Management Handlers — handleCreateRole(), handleDeleteRole(), handleAddRolePermission(), handleRemoveRolePermission()
 *   [12] Permission Guard         — Redirect non-authorised users to /profile
 *   [13] Data Loaders             — loadEmployees()
 *   [14] CRUD Handlers            — handleCreate(), handleEdit(), handleDelete(), handleSubmit()
 *   [15] Filter / Search Helpers  — roleOptions (memo), filteredEmployees (memo)
 *   [16] Permission Handlers      — handleManagePermissions(), fetchUserPermissions(), handleCreatePermission(),
 *                                   handleDeletePermission(), handleUpdatePermission(),
 *                                   handleScheduleViewAllToggle(), handleScheduleWriteAllToggle()
 *   [17] Admin Handlers           — handleCreateUser(), handleLockUser(), handleUnlockUser(),
 *                                   handleForcePasswordReset(), handleTestAppointments()
 *   [18] Request Handlers         — loadRequests(), handleOpenRequests(), handleRequestAction()
 *   [19] Insurance Handlers       — handleOpenInsurance(), handleInsurancePlanSave(),
 *                                   handleInsurancePlanDelete(), handleInsurancePlanToggle()
 *   [20] Misc Helper              — getManagerName()
 *   [21] Loading Guard            — Early return while data is in-flight
 *   [22] Render / JSX             — Page shell, employee table, footer controls, and all modal declarations
 *
 * CHANGE LOG — all modifications to this file must be recorded here:
 *   Format : YYYY-MM-DD | Author | Description
 *   ─────────────────────────────────────────────────────────────
 *   2026-03-01 | Claude  | Added section comments and top-level documentation
 *   2026-03-07 | Copilot | Added per-option help popovers for role/status filters
 *   2026-03-08 | Copilot | Moved lock/unlock column between Employee and Role
 *   2026-05-26 | GitHub Copilot | Added left-column row delete action and removed delete button from employee edit form
 *   2026-07-24 | GitHub Copilot | Replaced row delete with selection-first bulk delete and grouped selected edit/delete actions
 *   2026-07-26 | GitHub Copilot | Added initiate_refunds to assignable permission options for roles
 *   2026-12-01 | GitHub Copilot | Load employee and role permission options from subscription entitlements
 *   2026-09-11 | GitHub Copilot | Added staff-api-supported delete permission to role and user assignment options
 *   2026-09-11 | GitHub Copilot | Removed unused imports/handlers and dead payroll helper vars to reduce ESLint warnings
 *   2026-11-15 | GitHub Copilot | Routed employee chat actions through the shared circular icon button
 *   2026-11-25 | GitHub Copilot | Added footer access to role and department managers
 *   2026-11-25 | GitHub Copilot | Moved requests and insurance actions beside wages in page footer
 * ============================================================
 */

// ─── [1] IMPORTS ────────────────────────────────────────────────────────────────
import React, { useEffect, useState, useMemo } from "react";
import { formatDateTime } from "../utils/dateFormatters";
import { S } from "../utils/strings";
import useFetchOnce from "../services/useFetchOnce";
import usePagePermission from "../services/usePagePermission";
import { PlusIcon, XMarkIcon, UserGroupIcon, CheckCircleIcon, ChatBubbleLeftIcon, LockClosedIcon, Cog6ToothIcon, CurrencyDollarIcon, ClipboardDocumentListIcon, ShieldCheckIcon, PencilSquareIcon, TrashIcon, DocumentTextIcon } from "../../../Shared/icons";
import Button_Toolbar from "./components/buttons/Button_Toolbar";
import Button_AppRefresh from "./components/buttons/Button_AppRefresh";
import Button_Icon from "./components/buttons/Button_Icon";
import Filter_Menu from "./components/dropdowns/Filter_Menu";
import useStore from "../services/useStore";
import { showConfirm } from "../services/showConfirm";
import api, { employeesAPI, rolesAPI, employeeStatusesAPI, leaveRequestsAPI, onboardingRequestsAPI, offboardingRequestsAPI, insurancePlansAPI, payrollAPI, chatAPI, settingsAPI, departmentsAPI } from "../services/api";
import Modal_Employee_Form from "./components/modals/Modal_Employee_Form";
import Modal_Employees_Settings from "./components/modals/Modal_Employees_Settings";
import Gate_Permission from "./components/layout/Gate_Permission";
import PageTableFooter from "./components/footers/Page_TableFooter";
import PageTableHeader from "./components/tables/Page_TableHeader";
import PageTableRow from "./components/tables/Page_TableRow";
import useDarkMode from "../services/useDarkMode";
import useTableSettings, { usePageTableSettings, getTextSizeStyle } from "../services/useTableSettings";
import Modal_Create_User from "./components/modals/Modal_UserCreate";
import Modal_Permissions_User from "./components/modals/Modal_UserPermissions";
import Modal_Manage_Roles from "./components/modals/Modal_RolesManage";
import Modal_Requests_Employee from "./components/modals/Modal_EmployeeRequests";
import Modal_InsurancePlans from "./components/modals/Modal_InsurancePlans";
import Chat_Employee from "./components/widgets/Chat_Employee";
import Modal_Wages from "./components/modals/Modal_Wages";
import Modal_TemplateUse from "./components/modals/Modal_TemplateUse";
import Modal_Pay_Employee from "./components/modals/Modal_EmployeePay";
import Modal_Bulk_Import_Sheet from "./components/modals/Modal_ImportSheet";
import Modal_MultiEdit from "./components/modals/Modal_MultiEdit";
import Modal_ManageLookup from "./components/modals/Modal_ManageLookup";
import Toggle_MultiSelectIcon from "./components/buttons/Toggle_MultiSelectIcon";
import { EmptyState, LoadingSpinner } from "./components/feedback";
import { sortItemsAlphabetically } from "../utils/displaySort";

export default function Employees() {
  const sortInsuranceByName = (plans) => sortItemsAlphabetically(plans, ["name", "description"]);

  // ─── [2] STORE & DARK-MODE ──────────────────────────────────────────────────
  const { employees, setEmployees, addEmployee, updateEmployee, loading, setLoading, error, setError, clearError, isModalOpen, modalContent, openModal, closeModal, user: currentUser, setUser, hasPermission, refetchPermissions } = useStore();

  const { isDarkMode } = useDarkMode();
  const isAdmin = currentUser?.role === "admin";

  // Use the permission refresh hook

  // ─── [3] CORE STATE ─────────────────────────────────────────────────────────
  const [editingEmployee, setEditingEmployee] = useState(null);
  const [selectedUser, setSelectedUser] = useState(null);
  const [userPermissions, setUserPermissions] = useState([]);
  const [permissionCatalog, setPermissionCatalog] = useState({ pages: [], permissions: [] });
  const [newPermission, setNewPermission] = useState({ page: "", permission: "", granted: true });
  const [success, setSuccess] = useState("");
  const [showPageControls, setShowPageControls] = useState(false);
  const [permissionsModalOpen, setPermissionsModalOpen] = useState(false);
  const [showCreateUser, setShowCreateUser] = useState(false);
  const [systemInfo] = useState(null);
  const [availableRoles, setAvailableRoles] = useState([]);
  const [showRolesModal, setShowRolesModal] = useState(false);
  const [employeeStatuses, setEmployeeStatuses] = useState([]);
  const [showStatusManager, setShowStatusManager] = useState(false);
  const [showDepartmentManager, setShowDepartmentManager] = useState(false);
  const [showRequestsModal, setShowRequestsModal] = useState(false);
  const [allRequests, setAllRequests] = useState([]);
  const [showInsuranceModal, setShowInsuranceModal] = useState(false);
  const [insurancePlans, setInsurancePlans] = useState([]);
  const [insurancePlansLoading, setInsurancePlansLoading] = useState(false);
  const [editingPlan, setEditingPlan] = useState(null);
  const [newPlan, setNewPlan] = useState({ name: "", description: "", is_active: true, document_id: null });
  const [insuranceError, setInsuranceError] = useState("");
  const [requestsLoading, setRequestsLoading] = useState(false);
  const [requestTypeFilter, setRequestTypeFilter] = useState("all");
  const [requestTimeFilter, setRequestTimeFilter] = useState("all");
  const [editingRole, setEditingRole] = useState(null);
  const [newRole, setNewRole] = useState({ name: "", description: "" });
  const [newRolePermission, setNewRolePermission] = useState({ page: "", permission: "" });
  const [newUser, setNewUser] = useState({
    username: "",
    email: "",
    password: "",
    first_name: "",
    last_name: "",
    role: "employee",
  });
  const [showBulkImport, setShowBulkImport] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [roleFilter, setRoleFilter] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [statusFilter, setStatusFilter] = useState([]);
  const [isRoleFilterOpen, setIsRoleFilterOpen] = useState(false);
  const [isStatusFilterOpen, setIsStatusFilterOpen] = useState(false);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [templateEntities, setTemplateEntities] = useState([]);
  const selectionMode = selectedIds.size > 0;
  const [showMultiEdit, setShowMultiEdit] = useState(false);
  const [multiSaving, setMultiSaving] = useState(false);
  const [sortColumn, setSortColumn] = useState("name");
  const [sortAsc, setSortAsc] = useState(true);
  const { settings: pageSettings, savePageSettings } = usePageTableSettings("employees");
  const [pendingSettings, setPendingSettings] = useState(pageSettings);

  useEffect(() => {
    if (showPageControls) {
      setPendingSettings(pageSettings);
    }
  }, [showPageControls]);
  // ─── [4] MODAL-CONTROL & PAYROLL STATE ──────────────────────────────────────
  // All modal open/close flags and their associated target object grouped here.
  const [showPayModal, setShowPayModal] = useState(false);
  const [payingEmployee] = useState(null);
  const [, setPaidEmployeeIds] = useState({});

  // ─── [5] CHAT STATE ─────────────────────────────────────────────────────────
  const [showChatModal, setShowChatModal] = useState(false);
  const [chattingEmployee, setChattingEmployee] = useState(null);
  const [unreadCounts, setUnreadCounts] = useState({});

  const [, setAppSettings] = useState(null);

  // Wages modal
  const [showWagesModal, setShowWagesModal] = useState(false);

  const loadDepartments = async () => {
    try {
      const res = await departmentsAPI.getAll();
      const list = res?.data ?? res ?? [];
      setDepartments(sortItemsAlphabetically(Array.isArray(list) ? list : [], ["name"]));
    } catch (err) {
      console.warn("Failed to load departments:", err);
    }
  };

  // ─── [6] INITIALIZATION EFFECTS ─────────────────────────────────────────────
  // On mount: trigger employee load and fetch app settings once.
  useFetchOnce(() => {
    loadEmployees();
    loadEmployeeStatuses();
    // Roles are loaded on-demand when the Manage Roles modal is opened
    settingsAPI
      .getSettings()
      .then((res) => setAppSettings(res.data))
      .catch(() => {});
    loadDepartments();
  });

  // Whenever the employees list changes, re-evaluate each employee's paid
  // status for the current pay period so the UI badge stays accurate.
  useEffect(() => {
    const loadPaymentStatus = async () => {
      if (!employees.length) return;
      try {
        const res = await payrollAPI.getAll();
        const allSlips = res?.data ?? res ?? [];
        if (!Array.isArray(allSlips)) return;

        const statuses = {};
        for (const employee of employees) {
          if (!employee.pay_frequency) continue;
          const currentPeriod = getCurrentPayPeriod(employee);
          if (!currentPeriod) continue;
          const slips = allSlips.filter((s) => String(s.employee_id) === String(employee.id));
          statuses[employee.id] = slips.some((slip) => {
            const slipStart = new Date(slip.pay_period_start);
            const slipEnd = new Date(slip.pay_period_end);
            return slip.status === "paid" && slipStart <= currentPeriod.end && slipEnd >= currentPeriod.start;
          });
        }
        setPaidEmployeeIds(statuses);
      } catch {
        // silent — staff-api may be unavailable
      }
    };

    loadPaymentStatus();
  }, [employees]);

  // ─── [7] UNREAD-COUNT LOADER ────────────────────────────────────────────────
  const loadUnreadCounts = async () => {
    try {
      const res = await chatAPI.getUnreadCounts();
      const data = res?.data ?? res;
      if (data && typeof data === "object") setUnreadCounts(data);
    } catch {
      /* silent */
    }
  };

  useEffect(() => {
    loadUnreadCounts();
  }, []);

  // ─── [8] ROLE HELPERS ───────────────────────────────────────────────────────
  const loadRoles = async () => {
    try {
      const response = await rolesAPI.getAll();
      const rolesData = response?.data ?? response;
      if (Array.isArray(rolesData)) {
        setAvailableRoles(rolesData);
      }
    } catch (err) {
      console.error("Failed to load roles:", err);
    }
  };

  const loadPermissionCatalog = async () => {
    const response = await api.get("/auth/permissions/catalog");
    const catalog = response?.data ?? response;
    if (!Array.isArray(catalog?.pages) || !Array.isArray(catalog?.permissions)) {
      throw new Error("Permission catalog response is invalid");
    }
    setPermissionCatalog(catalog);
  };

  const loadEmployeeStatuses = async () => {
    try {
      const res = await employeeStatusesAPI.list();
      setEmployeeStatuses(res.data || []);
    } catch (err) {
      console.warn("Failed to load employee statuses", err);
    }
  };

  const handleOpenRoles = async () => {
    setError("");
    try {
      await Promise.all([loadPermissionCatalog(), loadRoles()]);
      setShowRolesModal(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load subscription permissions");
    }
  };

  const handleOpenDepartments = () => {
    setShowDepartmentManager(true);
    loadDepartments();
  };

  // ─── [10] PAYROLL HANDLERS ──────────────────────────────────────────────────

  const handlePaySuccess = (employeeId) => {
    setPaidEmployeeIds((prev) => ({ ...prev, [employeeId]: true }));
  };

  // ─── [11] ROLE MANAGEMENT HANDLERS ─────────────────────────────────────────
  const handleCreateRole = async (e) => {
    e.preventDefault();
    if (!newRole.name.trim()) {
      setError("Role name is required");
      return;
    }
    try {
      await rolesAPI.create(newRole);
      setSuccess("Role created successfully!");
      setNewRole({ name: "", description: "" });
      loadRoles();
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to create role");
    }
  };

  const handleDeleteRole = async (roleId) => {
    if (!(await showConfirm("Are you sure you want to delete this role?"))) return;
    try {
      await rolesAPI.delete(roleId);
      setSuccess("Role deleted successfully!");
      loadRoles();
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to delete role");
    }
  };

  const handleAddRolePermission = async (roleId) => {
    if (!newRolePermission.page || !newRolePermission.permission) {
      setError("Please select both page and permission");
      return;
    }
    try {
      await rolesAPI.addPermission(roleId, newRolePermission);
      setSuccess("Permission added to role!");
      setNewRolePermission({ page: "", permission: "" });
      loadRoles();
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to add permission");
    }
  };

  const handleRemoveRolePermission = async (roleId, permissionId) => {
    try {
      await rolesAPI.removePermission(roleId, permissionId);
      setSuccess("Permission removed from role!");
      loadRoles();
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to remove permission");
    }
  };

  // ─── [12] PERMISSION GUARD ──────────────────────────────────────────────────
  // Redirect any user who lacks every employee permission to their profile page.
  usePagePermission("employees");

  // ─── [13] DATA LOADERS ──────────────────────────────────────────────────────
  const loadEmployees = async () => {
    setLoading(true);
    try {
      const response = await employeesAPI.getAll();

      // Handle both direct data and response.data formats
      const employeesData = response?.data ?? response;
      if (Array.isArray(employeesData)) {
        setEmployees(employeesData);
        clearError();
      } else {
        console.error("Invalid employees data format:", employeesData);
        setError("Invalid data format received from server");
        setEmployees([]);
      }
    } catch (err) {
      setError("Failed to load employees");
      console.error("Error loading employees:", err);
      setEmployees([]);
    } finally {
      setLoading(false);
    }
  };

  // ─── [14] CRUD HANDLERS ─────────────────────────────────────────────────────
  const handleCreate = () => {
    setEditingEmployee(null);
    openModal("employee-form");
  };

  // ─── [15] FILTER / SEARCH HELPERS ───────────────────────────────────────────
  const roleOptions = useMemo(() => {
    const roles = employees.map((employee) => employee.role).filter(Boolean);
    return Array.from(new Set(roles)).sort();
  }, [employees]);

  const filteredEmployees = useMemo(() => {
    const term = searchTerm.trim().toLowerCase();

    return employees.filter((employee) => {
      if (roleFilter.length > 0 && !roleFilter.includes(employee.role)) return false;
      if (statusFilter.length > 0) {
        const activeKey = employee.is_active ? "active" : "inactive";
        const matchesStatus = statusFilter.includes(activeKey) || (employee.status_id && statusFilter.includes(String(employee.status_id)));
        if (!matchesStatus) return false;
      }

      if (!term) return true;

      const haystack = [employee.first_name, employee.last_name, employee.email, employee.username, employee.role].filter(Boolean).join(" ").toLowerCase();

      return haystack.includes(term);
    });
  }, [employees, searchTerm, roleFilter, statusFilter]);

  const toggleSelectEmp = (id) =>
    setSelectedIds((prev) => {
      const n = new Set(prev);
      n.has(id) ? n.delete(id) : n.add(id);
      return n;
    });
  const allVisibleSelectedEmp = filteredEmployees.length > 0 && filteredEmployees.every((e) => selectedIds.has(e.id));
  const handleSelectAllEmp = () => {
    if (allVisibleSelectedEmp) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(filteredEmployees.map((e) => e.id)));
    }
  };
  const clearSelectionEmp = () => {
    setSelectedIds(new Set());
  };

  const empMultiEditFields = [
    {
      key: "role",
      label: "Role",
      type: "select",
      options: [
        { value: "admin", label: "Admin" },
        { value: "manager", label: "Manager" },
        { value: "employee", label: "Employee" },
      ],
    },
    {
      key: "is_active",
      label: "Status",
      type: "select",
      options: [
        { value: "true", label: "Active" },
        { value: "false", label: "Inactive" },
      ],
    },
    {
      key: "status_id",
      label: "Custom Status",
      type: "select",
      options: sortItemsAlphabetically(employeeStatuses, ["name"]).map((st) => ({ value: st.id, label: st.name })),
    },
  ];

  const handleEmpMultiEditSave = async (updates) => {
    setMultiSaving(true);
    try {
      const coerced = { ...updates };
      if ("is_active" in coerced) coerced.is_active = coerced.is_active === "true";
      await Promise.all([...selectedIds].map((id) => employeesAPI.update(id, coerced)));
      await loadEmployees();
      setShowMultiEdit(false);
      clearSelectionEmp();
    } catch {
      setError("Failed to update some employees");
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
    let sorted = [...filteredEmployees];
    if (sortColumn) {
      sorted.sort((a, b) => {
        let aVal, bVal;
        if (sortColumn === "name") {
          aVal = `${a.first_name || ""} ${a.last_name || ""}`.toLowerCase().trim();
          bVal = `${b.first_name || ""} ${b.last_name || ""}`.toLowerCase().trim();
        } else if (sortColumn === "email") {
          aVal = (a.email || "").toLowerCase();
          bVal = (b.email || "").toLowerCase();
        } else if (sortColumn === "role") {
          aVal = (a.role || "").toLowerCase();
          bVal = (b.role || "").toLowerCase();
        }
        if (aVal === bVal) return 0;
        const cmp = aVal < bVal ? -1 : 1;
        return sortAsc ? cmp : -cmp;
      });
    }
    return sorted;
  }, [filteredEmployees, sortColumn, sortAsc]);

  // handleEdit, handleDelete, and handleSubmit are the CRUD action handlers —
  // continued from the handleCreate stub above under section [14].
  const handleEdit = (employee) => {
    console.log("handleEdit called with:", employee);
    setEditingEmployee(employee);
    openModal("employee-form");
  };

  const handleSubmit = async (employeeData) => {
    try {
      if (editingEmployee) {
        const response = await employeesAPI.update(editingEmployee.id, employeeData);
        const updatedEmployee = response?.data ?? response;
        updateEmployee(editingEmployee.id, updatedEmployee);

        if (currentUser?.id === editingEmployee.id) {
          const mergedCurrentUser = { ...currentUser, ...updatedEmployee };
          setUser(mergedCurrentUser);
          if (localStorage.getItem("user")) localStorage.setItem("user", JSON.stringify(mergedCurrentUser));
          if (sessionStorage.getItem("user")) sessionStorage.setItem("user", JSON.stringify(mergedCurrentUser));
        }
      } else {
        const response = await employeesAPI.create(employeeData);
        addEmployee(response.data);
      }
      closeModal();
      clearError();
    } catch (err) {
      setError(editingEmployee ? "Failed to update employee" : "Failed to create employee");
    }
  };

  const handleBulkImportSheet = async (records) => {
    const result = await employeesAPI.bulkImport(records);
    await loadEmployees();
    setShowBulkImport(false);
    clearError();
    return result;
  };

  const handleDeleteSelectedEmployees = async () => {
    if (selectedIds.size === 0) return;
    if (!hasPermission("employees", "delete")) {
      setError("You do not have permission to delete employees");
      return;
    }
    if (!(await showConfirm(`Delete ${selectedIds.size} selected employee${selectedIds.size !== 1 ? "s" : ""}?`, { confirmLabel: "Delete Employees" }))) return;

    try {
      await Promise.all([...selectedIds].map((id) => employeesAPI.delete(id)));
      await loadEmployees();
      if (editingEmployee && selectedIds.has(editingEmployee.id)) {
        setEditingEmployee(null);
        closeModal();
      }
      clearSelectionEmp();
      clearError();
    } catch {
      setError("Failed to delete selected employees");
    }
  };

  // ─── [16] PERMISSION HANDLERS ───────────────────────────────────────────────
  const handleManagePermissions = async (user) => {
    console.log("🔥 MANAGE PERMISSIONS - Opening modal for user:", user);

    setError("");
    try {
      await loadPermissionCatalog();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load subscription permissions");
      return;
    }

    setSelectedUser(user);
    setPermissionsModalOpen(true);

    // Add a small delay to ensure state is set
    setTimeout(() => {
      console.log("🔥 MANAGE PERMISSIONS - selectedUser after setState:", selectedUser);
    }, 100);

    await fetchUserPermissions(user.id);
  };

  const fetchUserPermissions = async (userId) => {
    try {
      const permissionsUrl = `/auth/users/${userId}/permissions`;

      const response = await api.get(permissionsUrl);

      if (response.data && Array.isArray(response.data)) {
        // Process permissions data if needed
      }

      setUserPermissions(response.data);
    } catch (err) {
      setError("Failed to fetch user permissions");
    }
  };

  const handleCreatePermission = async (e) => {
    e.preventDefault();

    console.log("🔥 PERMISSION CREATE - selectedUser:", selectedUser);
    console.log("🔥 PERMISSION CREATE - newPermission:", newPermission);

    setError("");
    setSuccess("");

    // Validate selectedUser exists
    if (!selectedUser || !selectedUser.id) {
      setError("No user selected for permission creation. Please close and reopen the permissions modal.");
      return;
    }

    try {
      const createUrl = `/auth/users/${selectedUser.id}/permissions`;
      const permissionData = {
        user_id: selectedUser.id, // Add user_id to payload as backup
        page: newPermission.page,
        permission: newPermission.permission,
        granted: true,
      };

      console.log("🔥 PERMISSION CREATE - URL:", createUrl);
      console.log("🔥 PERMISSION CREATE - Payload:", permissionData);

      const response = await api.post(createUrl, permissionData);
      console.log("🔥 PERMISSION CREATE - Response:", response.data);

      setSuccess("Permission added successfully!");
      setNewPermission({ page: "", permission: "" });

      fetchUserPermissions(selectedUser.id);
      if (selectedUser.id === currentUser?.id) refetchPermissions();

      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      console.error("🔥 PERMISSION CREATE ERROR:", err);
      console.error("🔥 PERMISSION CREATE ERROR Response:", err.response?.data);
      setError(err.response?.data?.detail || "Failed to create permission");
    }
  };

  const handleDeletePermission = async (permissionId) => {
    console.log("🔥 DELETE PERMISSION - selectedUser:", selectedUser);
    console.log("🔥 DELETE PERMISSION - permissionId:", permissionId);

    // Find the specific permission being deleted
    // Add confirmation dialog
    if (!(await showConfirm("Are you sure you want to delete this permission? This action cannot be undone."))) return;

    if (!selectedUser || !selectedUser.id) {
      setError("No user selected. Please close and reopen the permissions modal.");
      return;
    }

    setError("");
    setSuccess("");

    try {
      const deleteUrl = `/auth/users/${selectedUser.id}/permissions/${permissionId}`;
      console.log("🔥 DELETE PERMISSION - URL:", deleteUrl);

      await api.delete(deleteUrl);

      setSuccess("Permission deleted successfully!");

      fetchUserPermissions(selectedUser.id);
      if (selectedUser.id === currentUser?.id) refetchPermissions();

      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to delete permission");
      console.error("Delete permission error:", err);
    }
  };

  const handleUpdatePermission = async (permissionId, granted) => {
    setError("");
    setSuccess("");

    console.log("🔥 UPDATE PERMISSION - selectedUser:", selectedUser);
    console.log("🔥 UPDATE PERMISSION - permissionId:", permissionId, "granted:", granted);

    if (!selectedUser || !selectedUser.id) {
      setError("No user selected. Please close and reopen the permissions modal.");
      return;
    }

    try {
      await api.put(`/auth/users/${selectedUser.id}/permissions/${permissionId}`, { granted });
      setSuccess(granted ? "Permission granted!" : "Permission denied!");
      fetchUserPermissions(selectedUser.id);
      if (selectedUser.id === currentUser?.id) refetchPermissions();
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to update permission");
    }
  };

  const upsertSchedulePermission = async (permission, granted, successMessage) => {
    const existingPermission = userPermissions.find((p) => p.page === "schedule" && p.permission === permission);

    if (existingPermission) {
      await api.put(`/auth/users/${selectedUser.id}/permissions/${existingPermission.id}`, { granted });
    } else {
      await api.post(`/auth/users/${selectedUser.id}/permissions`, {
        user_id: selectedUser.id,
        page: "schedule",
        permission,
        granted,
      });
    }

    setSuccess(successMessage);
    await fetchUserPermissions(selectedUser.id);
    if (selectedUser.id === currentUser?.id) refetchPermissions();
  };

  const handleScheduleWriteSelfOnlyToggle = async (granted) => {
    setError("");
    setSuccess("");

    console.log("🔥 SCHEDULE WRITE SELF ONLY - selectedUser:", selectedUser);

    if (!selectedUser || !selectedUser.id) {
      setError("No user selected. Please close and reopen the permissions modal.");
      return;
    }

    try {
      await upsertSchedulePermission("write_self_only", granted, granted ? "Schedule self-only write granted!" : "Schedule self-only write revoked!");
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to update schedule self-only permission");
    }
  };

  const handleScheduleWriteAllToggle = async (granted) => {
    console.log("🔥 SCHEDULE WRITE ALL - selectedUser:", selectedUser);

    if (!selectedUser || !selectedUser.id) {
      setError("No user selected. Please close and reopen the permissions modal.");
      return;
    }

    try {
      await upsertSchedulePermission("write_all", granted, granted ? "Schedule write-all granted!" : "Schedule write-all revoked!");
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to update schedule write all permission");
    }
  };

  // ─── [17] LOCK / UNLOCK HANDLER ─────────────────────────────────────────────
  const handleToggleLock = async (e, employee) => {
    e.stopPropagation();
    if (!isAdmin || employee.id === currentUser?.id) return;
    try {
      if (employee.is_locked) {
        await employeesAPI.unlockUser(employee.id);
      } else {
        await employeesAPI.lockUser(employee.id);
      }
      updateEmployee(employee.id, { is_locked: !employee.is_locked, locked_until: null });
    } catch {
      setError("Failed to update account lock status");
    }
  };

  // ─── [18] ADMIN HANDLERS ────────────────────────────────────────────────────
  const handleCreateUser = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");

    try {
      await api.post("/auth/users", newUser);
      setSuccess("User created successfully!");
      setShowCreateUser(false);
      setNewUser({
        username: "",
        email: "",
        password: "",
        first_name: "",
        last_name: "",
        role: "employee",
      });
      loadEmployees();
      setTimeout(() => setSuccess(""), 3000);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to create user");
    } finally {
      setLoading(false);
    }
  };

  // ─── [18] REQUEST HANDLERS ──────────────────────────────────────────────────
  // Handles leave, onboarding, and offboarding request loading and approval actions.
  const loadRequests = async (typeFilter = requestTypeFilter) => {
    setRequestsLoading(true);
    try {
      const isAdmin = currentUser?.role === "admin";
      const supervisorId = currentUser?.id;

      const fetchLeave = async () => {
        const res = isAdmin ? await leaveRequestsAPI.getAll() : await leaveRequestsAPI.getBySupervisor(supervisorId);
        const rows = res?.data ?? res ?? [];
        return rows.map((r) => ({
          ...r,
          _requestType: r.leave_type === "vacation" ? "leave_vacation" : "leave_sick",
          _typeLabel: r.leave_type === "vacation" ? "Leave (Vacation)" : "Leave (Sick)",
          _dateInfo: `${r.start_date} â†’ ${r.end_date}${r.days_requested ? ` (${r.days_requested}d)` : ""}`,
        }));
      };

      const fetchOnboarding = async () => {
        const res = isAdmin ? await onboardingRequestsAPI.getAll() : await onboardingRequestsAPI.getBySupervisor(supervisorId);
        const rows = res?.data ?? res ?? [];
        return rows.map((r) => ({
          ...r,
          _requestType: "onboarding",
          _typeLabel: "Onboarding",
          _dateInfo: r.request_date || "—",
        }));
      };

      const fetchOffboarding = async () => {
        const res = isAdmin ? await offboardingRequestsAPI.getAll() : await offboardingRequestsAPI.getBySupervisor(supervisorId);
        const rows = res?.data ?? res ?? [];
        return rows.map((r) => ({
          ...r,
          _requestType: "offboarding",
          _typeLabel: "Offboarding",
          _dateInfo: r.request_date || "—",
        }));
      };

      let combined = [];
      if (typeFilter === "all") {
        const [leave, onboarding, offboarding] = await Promise.all([fetchLeave(), fetchOnboarding(), fetchOffboarding()]);
        combined = [...leave, ...onboarding, ...offboarding];
      } else if (typeFilter === "leave_vacation" || typeFilter === "leave_sick") {
        combined = await fetchLeave();
        if (typeFilter === "leave_vacation") combined = combined.filter((r) => r._requestType === "leave_vacation");
        else combined = combined.filter((r) => r._requestType === "leave_sick");
      } else if (typeFilter === "onboarding") {
        combined = await fetchOnboarding();
      } else if (typeFilter === "offboarding") {
        combined = await fetchOffboarding();
      }

      combined.sort((a, b) => new Date(b.created_at || 0) - new Date(a.created_at || 0));
      setAllRequests(combined);
    } catch (err) {
      setError("Failed to load requests");
    } finally {
      setRequestsLoading(false);
    }
  };

  const handleOpenRequests = () => {
    setShowRequestsModal(true);
    loadRequests(requestTypeFilter);
  };

  // ─── [19] INSURANCE HANDLERS ────────────────────────────────────────────────
  const handleOpenInsurance = async () => {
    setShowInsuranceModal(true);
    if (insurancePlans.length === 0) {
      setInsurancePlansLoading(true);
      try {
        const res = await insurancePlansAPI.getAll();
        setInsurancePlans(sortInsuranceByName(res?.data ?? res ?? []));
      } catch (err) {
        setInsuranceError("Failed to load insurance plans");
      } finally {
        setInsurancePlansLoading(false);
      }
    }
  };

  const handleInsurancePlanSave = async (e) => {
    e.preventDefault();
    setInsuranceError("");
    try {
      if (editingPlan?.id) {
        const res = await insurancePlansAPI.update(editingPlan.id, editingPlan);
        setInsurancePlans((prev) => sortInsuranceByName(prev.map((p) => (p.id === editingPlan.id ? (res?.data ?? res) : p))));
        setEditingPlan(null);
      } else {
        const res = await insurancePlansAPI.create(newPlan);
        setInsurancePlans((prev) => sortInsuranceByName([...prev, res?.data ?? res]));
        setNewPlan({ name: "", description: "", is_active: true, document_id: null });
      }
    } catch (err) {
      setInsuranceError(err.response?.data?.detail || "Failed to save plan");
    }
  };

  const handleInsurancePlanDelete = async (id) => {
    if (!(await showConfirm("Delete this insurance plan?"))) return;
    try {
      await insurancePlansAPI.delete(id);
      setInsurancePlans((prev) => prev.filter((p) => p.id !== id));
    } catch (err) {
      setInsuranceError("Failed to delete plan");
    }
  };

  const handleInsurancePlanToggle = async (plan) => {
    try {
      const res = await insurancePlansAPI.update(plan.id, { is_active: !plan.is_active });
      setInsurancePlans((prev) => sortInsuranceByName(prev.map((p) => (p.id === plan.id ? (res?.data ?? res) : p))));
    } catch (err) {
      setInsuranceError("Failed to update plan");
    }
  };

  const handleRequestAction = async (req, newStatus) => {
    try {
      if (req._requestType === "onboarding") {
        await onboardingRequestsAPI.action(req.id, newStatus);
      } else if (req._requestType === "offboarding") {
        await offboardingRequestsAPI.action(req.id, newStatus);
      } else {
        await leaveRequestsAPI.action(req.id, newStatus);
      }
      setAllRequests((prev) => prev.map((r) => (r.id === req.id ? { ...r, status: newStatus } : r)));
    } catch (err) {
      setError(`Failed to ${newStatus === "approved" ? "approve" : "deny"} request`);
    }
  };

  // ─── [9b] SHARED CONSTANTS & PAYROLL PERIOD HELPERS ────────────────────────
  // pages/permissions/roles are used by both the permission and role modals.
  const pages = permissionCatalog.pages;
  const permissions = permissionCatalog.permissions;
  const roles = ["admin", "manager", "employee", "viewer"];

  // Helper function to determine current pay period based on pay_frequency
  const getCurrentPayPeriod = (employee) => {
    if (!employee.pay_frequency) return null;

    const now = new Date();
    const startOfYear = new Date(now.getFullYear(), 0, 1);

    switch (employee.pay_frequency) {
      case "daily":
        return {
          start: new Date(now.getFullYear(), now.getMonth(), now.getDate()),
          end: new Date(now.getFullYear(), now.getMonth(), now.getDate()),
        };
      case "weekly": {
        const dayOfWeek = now.getDay();
        const diff = now.getDate() - dayOfWeek + (dayOfWeek === 0 ? -6 : 1);
        const weekStart = new Date(now.setDate(diff));
        const weekEnd = new Date(weekStart);
        weekEnd.setDate(weekEnd.getDate() + 6);
        return {
          start: new Date(weekStart.getFullYear(), weekStart.getMonth(), weekStart.getDate()),
          end: new Date(weekEnd.getFullYear(), weekEnd.getMonth(), weekEnd.getDate()),
        };
      }
      case "biweekly": {
        const weekStart2 = new Date(startOfYear);
        const weeksElapsed = Math.floor((now - weekStart2) / (7 * 24 * 60 * 60 * 1000));
        const periodNum = Math.floor(weeksElapsed / 2);
        const biStart = new Date(startOfYear);
        biStart.setDate(biStart.getDate() + periodNum * 14);
        const biEnd = new Date(biStart);
        biEnd.setDate(biEnd.getDate() + 13);
        return {
          start: new Date(biStart.getFullYear(), biStart.getMonth(), biStart.getDate()),
          end: new Date(biEnd.getFullYear(), biEnd.getMonth(), biEnd.getDate()),
        };
      }
      case "monthly":
        return {
          start: new Date(now.getFullYear(), now.getMonth(), 1),
          end: new Date(now.getFullYear(), now.getMonth() + 1, 0),
        };
      case "annually":
        return {
          start: new Date(now.getFullYear(), 0, 1),
          end: new Date(now.getFullYear(), 11, 31),
        };
      default:
        return null;
    }
  };

  const closeEmployeeSettings = () => {
    setShowPageControls(false);
    setShowStatusManager(false);
    setShowDepartmentManager(false);
    setShowRolesModal(false);
  };

  const employeeSettingsSubpage = showRolesModal ? (
    <Modal_Manage_Roles
      isOpen={showRolesModal}
      container="inline"
      onClose={() => setShowRolesModal(false)}
      availableRoles={availableRoles}
      newRole={newRole}
      setNewRole={setNewRole}
      editingRole={editingRole}
      setEditingRole={setEditingRole}
      newRolePermission={newRolePermission}
      setNewRolePermission={setNewRolePermission}
      onCreateRole={handleCreateRole}
      onDeleteRole={handleDeleteRole}
      onAddRolePermission={handleAddRolePermission}
      onRemoveRolePermission={handleRemoveRolePermission}
      pages={pages}
      permissions={permissions}
      isDarkMode={isDarkMode}
      error={error}
      success={success}
    />
  ) : showDepartmentManager ? (
    <Modal_ManageLookup
      isOpen={showDepartmentManager}
      container="inline"
      onClose={() => setShowDepartmentManager(false)}
      title="Manage Departments"
      entityLabel="department"
      items={departments}
      onItemsChanged={loadDepartments}
      api={departmentsAPI}
    />
  ) : showStatusManager ? (
    <Modal_ManageLookup
      isOpen={showStatusManager}
      container="inline"
      onClose={() => setShowStatusManager(false)}
      title="Manage Statuses"
      entityLabel="status"
      items={employeeStatuses}
      onItemsChanged={loadEmployeeStatuses}
      api={employeeStatusesAPI}
    />
  ) : null;

  // Helper function to check if employee has been paid for current pay period
  // ─── [21] LOADING GUARD ─────────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="align-items-center d-flex justify-content-center p-4">
        <LoadingSpinner label="Loading employees" size="lg" />
      </div>
    );
  }

  // ─── [22] RENDER / JSX ──────────────────────────────────────────────────────
  return (
    <div className="bg-body d-flex flex-column min-h-0 overflow-hidden vh-100">
      {/* Header - sticky on mobile */}
      <div className="app-page-header bg-body border-bottom d-flex flex-shrink-0 justify-content-between p-1" style={{ position: "sticky", top: 0, zIndex: 5 }}>
        <h1 className="app-page-title">Employees</h1>
        <div className="ui-flex-center-gap-2">
          <Button_Toolbar icon={Cog6ToothIcon} label="Settings" onClick={() => setShowPageControls(true)} className="btn-outline-secondary" title="Page settings" />
          <Button_AppRefresh />
        </div>
      </div>

      {/* Error / Success Alerts */}
      {error && <div className="alert alert-danger border-0 flex-shrink-0 m-0 rounded-0">{error}</div>}

      {success && <div className="alert alert-success border-0 flex-shrink-0 m-0 rounded-0">{success}</div>}

      {/* Main upside-down table container */}
      <div className="d-flex flex-column flex-grow-1 min-h-0 overflow-hidden">
        {/* Container_Scrollable rows â€“ grow upwards from bottom */}
        <div className="app-page-scroll-surface bg-white d-flex dark:bg-gray-900 flex-column-reverse flex-grow-1 min-h-0 no-scrollbar overflow-auto">
          {sortedAndFiltered.length > 0 ? (
            <table className="app-main-page-table mb-0 table table-borderless table-hover w-100" style={getTextSizeStyle(pageSettings.textSize)}>
              <colgroup>
                <col className="app-col-select" />
                <col className="app-col-flex" />
                {isAdmin && <col className="app-col-action-54" />}
                {pageSettings.showRole !== false && <col className="app-col-action-90" />}
                {pageSettings.showChat !== false && <col className="app-col-action-54" />}
              </colgroup>
              <tbody>
                {sortedAndFiltered.map((employee, index) => (
                  <PageTableRow
                    key={employee.id || index}
                    onClick={(e) => {
                      if (selectionMode) return;
                      e.preventDefault();
                      e.stopPropagation();
                      console.log("Row clicked for employee:", employee);
                      handleEdit(employee);
                    }}
                    name={
                      <div className={`fw-medium text-wrap-word ${employee.is_active ? "text-success" : "text-muted"}`} style={{ maxWidth: "100%" }}>
                        {employee.first_name} {employee.last_name}
                      </div>
                    }
                  >
                    <td className="app-col-select app-select-icon-cell" onClick={(e) => e.stopPropagation()}>
                      <Toggle_MultiSelectIcon selected={selectedIds.has(employee.id)} onToggle={() => toggleSelectEmp(employee.id)} title="Select employee" />
                    </td>

                    {/* Department */}
                    <td className="main-page-table-data">
                      {pageSettings.showDepartment !== false &&
                        employee.department_id &&
                        (() => {
                          const dept = departments.find((d) => d.id === employee.department_id);
                          return dept ? <span className="badge bg-info-subtle rounded-pill text-info text-xxs">{dept.name}</span> : null;
                        })()}
                    </td>

                    {/* Lock icon — admin only, only visible when account is locked */}
                    {isAdmin && (
                      <td className="main-page-table-data p-0 text-center">
                        {employee.is_locked && employee.id !== currentUser?.id && (
                          <button type="button" onClick={(e) => handleToggleLock(e, employee)} className="align-items-center btn btn-outline-danger d-flex justify-content-center m-0" title="Account locked — click to unlock">
                            <LockClosedIcon style={{ width: 22, height: 22 }} />
                          </button>
                        )}
                      </td>
                    )}

                    {/* Role */}
                    {pageSettings.showRole !== false && (
                      <td className="main-page-table-data">
                        <span className={`badge rounded-pill ${employee.role === "admin" ? "bg-danger" : employee.role === "manager" ? "bg-warning text-dark" : "bg-primary"}`}>{employee.role}</span>
                      </td>
                    )}

                    {/* Chat */}
                    {pageSettings.showChat !== false && (
                      <td className="main-page-table-data p-0 text-center">
                        {employee.id !== currentUser?.id && (
                          <Button_Icon
                            icon={ChatBubbleLeftIcon}
                            label={`Chat with ${employee.first_name}${unreadCounts[employee.id] ? ` (${unreadCounts[employee.id]} unread)` : ""}`}
                            title={`Chat with ${employee.first_name}${unreadCounts[employee.id] ? ` (${unreadCounts[employee.id]} unread)` : ""}`}
                            variant={unreadCounts[employee.id] ? "primary" : "secondary"}
                            className="m-0 position-relative"
                            badge={
                              unreadCounts[employee.id] > 0 ? (
                                <span className="badge bg-danger position-absolute rounded-pill" style={{ top: -4, right: -4, fontSize: "0.6rem", minWidth: 16, padding: "2px 4px" }}>
                                  {unreadCounts[employee.id] > 9 ? "9+" : unreadCounts[employee.id]}
                                </span>
                              ) : null
                            }
                            onClick={(e) => {
                              e.stopPropagation();
                              setChattingEmployee(employee);
                              setShowChatModal(true);
                              setUnreadCounts((prev) => {
                                const next = { ...prev };
                                delete next[employee.id];
                                return next;
                              });
                            }}
                          />
                        )}
                      </td>
                    )}
                  </PageTableRow>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="align-items-center d-flex flex-grow-1 justify-content-center p-3">
              <EmptyState title="No employees found" description={S.noResults} className="justify-content-center" />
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
                onClick={() => setTemplateEntities(employees.filter((employee) => selectedIds.has(employee.id)))}
                title="Generate one combined document using templates available to Employees"
              />
              <Button_Icon icon={PencilSquareIcon} label="Edit selected employees" variant="primary" onClick={() => setShowMultiEdit(true)} />
              <Gate_Permission
                page="employees"
                permission="delete"
                hide={false}
                fallback={<Button_Icon icon={TrashIcon} label="Delete selected employees" variant="outline-danger" onClick={handleDeleteSelectedEmployees} disabled title="Deletion requires employees:delete permission and an online connection" />}
              >
                <Button_Icon icon={TrashIcon} label="Delete selected employees" variant="outline-danger" onClick={handleDeleteSelectedEmployees} />
              </Gate_Permission>
              <Button_Icon icon={XMarkIcon} label="Clear selection" variant="secondary" onClick={clearSelectionEmp} />
            </div>
          </div>
        )}
        <PageTableHeader
          columns={[
            { label: <Toggle_MultiSelectIcon selected={allVisibleSelectedEmp} onToggle={handleSelectAllEmp} title="Select all visible employees" />, className: "app-col-select p-0 text-center" },
            { label: "Employee", className: "app-col-flex text-start ps-0", sortKey: "name" },
            ...(isAdmin ? [{ label: "", className: "app-col-action-54 p-0" }] : []),
            ...(pageSettings.showRole !== false ? [{ label: "Role", className: "app-col-action-90", sortKey: "role" }] : []),
            ...(pageSettings.showChat !== false ? [{ label: "", className: "app-col-action-54 p-0" }] : []),
          ]}
          sortColumn={sortColumn}
          sortAsc={sortAsc}
          onSort={handleSort}
        />

        {/* Fixed bottom â€“ headers + controls */}
        <PageTableFooter
          searchTerm={searchTerm}
          onSearch={setSearchTerm}
          searchPlaceholder="Search by name, email, or role..."
          beforeSearch={
            hasPermission("employees", "admin") || hasPermission("employees", "write") ? (
              <div className="align-items-center app-footer-toolbar d-flex">
                <Button_Toolbar icon={CurrencyDollarIcon} label="Wages" onClick={() => setShowWagesModal(true)} className="btn-outline-secondary" title="Wages & payroll" />
                <Button_Toolbar icon={ClipboardDocumentListIcon} label="Requests" onClick={handleOpenRequests} className="btn-outline-secondary" title="Review employee requests" />
                <Button_Toolbar icon={ShieldCheckIcon} label="Insurance" onClick={handleOpenInsurance} className="btn-outline-secondary" title="Manage insurance plans" />
              </div>
            ) : null
          }
          addButton={
            <Gate_Permission page="employees" permission="write">
              <Button_Toolbar icon={PlusIcon} label="Add" onClick={handleCreate} className="btn-app-primary" title="Add employee" />
            </Gate_Permission>
          }
        >
          <Gate_Permission page="employees" permission="write">
            <Button_Toolbar icon={PlusIcon} label="Bulk" onClick={() => setShowBulkImport(true)} className="btn-app-secondary" />
          </Gate_Permission>

          {/* Clear Filters Button */}
          {(roleFilter.length > 0 || statusFilter.length > 0) && (
            <Button_Toolbar
              icon={XMarkIcon}
              label="Clear"
              onClick={() => {
                setRoleFilter([]);
                setStatusFilter([]);
              }}
              className="btn-app-danger"
            />
          )}

          {/* Role Filter */}
          <Filter_Menu
            icon={UserGroupIcon}
            label="Role"
            title="Filter by role"
            multiSelect
            value={roleFilter}
            onChange={setRoleFilter}
            isOpen={isRoleFilterOpen}
            setIsOpen={setIsRoleFilterOpen}
            dropdownStyle={{ maxHeight: "300px", overflowY: "auto" }}
            options={[{ value: "all", label: "All Roles", description: "Shows employees from every role." }, ...roleOptions.map((r) => ({ value: r, label: r, description: `Shows only employees assigned the "${r}" role.` }))]}
          />

          {/* Status Filter */}
          <Filter_Menu
            icon={CheckCircleIcon}
            label="Status"
            title="Filter by status"
            multiSelect
            value={statusFilter}
            onChange={setStatusFilter}
            isOpen={isStatusFilterOpen}
            setIsOpen={setIsStatusFilterOpen}
            activeClass={statusFilter.length === 1 && statusFilter[0] === "active" ? "bg-green-600 text-white" : statusFilter.length === 1 && statusFilter[0] === "inactive" ? "bg-red-600 text-white" : "bg-primary-600 text-white"}
            options={[
              { value: "all", label: "All Statuses", description: "Shows employees in every status." },
              { value: "active", label: "Active", description: "Shows only active employees." },
              { value: "inactive", label: "Inactive", description: "Shows only inactive employees." },
              ...sortItemsAlphabetically(employeeStatuses, ["name"]).map((st) => ({ value: String(st.id), label: st.name, description: st.description || `Shows only employees with the "${st.name}" status.` })),
            ]}
          />
        </PageTableFooter>
      </div>

      {/* Bulk Import Sheet Modal */}
      <Modal_Bulk_Import_Sheet
        isOpen={showBulkImport}
        onClose={() => setShowBulkImport(false)}
        onImport={handleBulkImportSheet}
        title="Bulk Add Employees"
        entityLabel="employee"
        hint="A default password of 'Welcome1' will be assigned. Employees should change it after first login."
        fieldOptions={[
          { value: "first_name", label: "First Name (required)" },
          { value: "last_name", label: "Last Name (required)" },
          { value: "username", label: "Username" },
          { value: "email", label: "Email" },
          { value: "phone", label: "Phone" },
          { value: "role", label: "Role (employee/manager/admin/viewer)" },
        ]}
        defaultFieldSequence={["first_name", "last_name", "username", "email", "phone", "role"]}
        buildRecord={(data) => {
          const errors = [];
          if (!data.first_name?.trim()) errors.push("First Name is required.");
          if (!data.last_name?.trim()) errors.push("Last Name is required.");

          const firstName = data.first_name?.trim() || "";
          const lastName = data.last_name?.trim() || "";
          const username = data.username?.trim() || `${firstName.toLowerCase()}.${lastName.toLowerCase()}`.replace(/\s+/g, "");

          const VALID_ROLES = new Set(["employee", "manager", "admin", "viewer"]);
          const role = data.role ? String(data.role).trim().toLowerCase() : "employee";

          return {
            record: errors.length
              ? null
              : {
                  first_name: firstName,
                  last_name: lastName,
                  username,
                  email: data.email || null,
                  phone: data.phone || null,
                  role: VALID_ROLES.has(role) ? role : "employee",
                  password: "Welcome1",
                  force_password_reset: true,
                },
            errors,
          };
        }}
      />

      {/* Employee Form Modal */}
      <Modal_Employee_Form
        isOpen={isModalOpen && modalContent === "employee-form"}
        onClose={closeModal}
        employee={editingEmployee}
        onSubmit={handleSubmit}
        onManagePermissions={editingEmployee && hasPermission("employees", "admin") ? handleManagePermissions : null}
        employees={employees}
      />

      {/* Create User Modal */}
      <Modal_Create_User isOpen={showCreateUser} onClose={() => setShowCreateUser(false)} newUser={newUser} setNewUser={setNewUser} onSubmit={handleCreateUser} loading={loading} roles={roles} />

      {/* Permissions Management Modal */}
      <Modal_Permissions_User
        isOpen={permissionsModalOpen}
        onClose={() => setPermissionsModalOpen(false)}
        userPermissions={userPermissions}
        newPermission={newPermission}
        setNewPermission={setNewPermission}
        onCreatePermission={handleCreatePermission}
        onDeletePermission={handleDeletePermission}
        onUpdatePermission={handleUpdatePermission}
        onScheduleWriteSelfOnlyToggle={handleScheduleWriteSelfOnlyToggle}
        onScheduleWriteAllToggle={handleScheduleWriteAllToggle}
        pages={pages}
        permissions={permissions}
        isDarkMode={isDarkMode}
      />

      {/* System Info Display */}
      {systemInfo && (
        <div className="bg-blue-50 border border-blue-200 mt-6 p-1 rounded-md">
          <h3 className="font-medium mb-3 text-blue-900 text-lg">System Information</h3>
          <div className="gap-4 grid grid-cols-2 mb-4 md:grid-cols-4">
            <div className="text-center">
              <div className="font-bold text-2xl text-blue-600">{systemInfo.total_clients}</div>
              <div className="text-blue-700 text-sm">Clients</div>
            </div>
            <div className="text-center">
              <div className="font-bold text-2xl text-blue-600">{systemInfo.total_services}</div>
              <div className="text-blue-700 text-sm">Services</div>
            </div>
            <div className="text-center">
              <div className="font-bold text-2xl text-blue-600">{systemInfo.total_employees}</div>
              <div className="text-blue-700 text-sm">Employees</div>
            </div>
            <div className="text-center">
              <div className="font-bold text-2xl text-blue-600">{systemInfo.total_appointments}</div>
              <div className="text-blue-700 text-sm">Appointments</div>
            </div>
          </div>

          {systemInfo.sample_appointments && systemInfo.sample_appointments.length > 0 && (
            <div>
              <h4 className="font-medium mb-2 text-blue-900 text-md">Sample Appointments:</h4>
              <div className="space-y-2">
                {systemInfo.sample_appointments.map((apt, index) => (
                  <div key={index} className="bg-white border p-1 rounded">
                    <div className="font-medium">
                      {apt.client_name} - {apt.service_name}
                    </div>
                    <div className="text-gray-600 text-sm">
                      {apt.employee_name} â€¢ {formatDateTime(apt.appointment_date)} â€¢ {apt.status}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Process Pay Modal */}
      <Modal_Pay_Employee isOpen={showPayModal} onClose={() => setShowPayModal(false)} employee={payingEmployee} onPaySuccess={handlePaySuccess} />

      {/* Employee Chat Modal */}
      {showChatModal && chattingEmployee && (
        <Chat_Employee
          employee={chattingEmployee}
          currentUser={currentUser}
          onClose={() => {
            setShowChatModal(false);
            setChattingEmployee(null);
            loadUnreadCounts();
          }}
        />
      )}

      {/* Wages Modal */}
      {showWagesModal && <Modal_Wages employees={employees} onClose={() => setShowWagesModal(false)} />}

      {showRequestsModal && (
        <Modal_Requests_Employee
          isOpen={showRequestsModal}
          onClose={() => setShowRequestsModal(false)}
          allRequests={allRequests}
          requestTypeFilter={requestTypeFilter}
          setRequestTypeFilter={setRequestTypeFilter}
          requestTimeFilter={requestTimeFilter}
          setRequestTimeFilter={setRequestTimeFilter}
          requestsLoading={requestsLoading}
          employees={employees}
          onRequestAction={handleRequestAction}
          loadRequests={loadRequests}
        />
      )}

      {showInsuranceModal && (
        <Modal_InsurancePlans
          isOpen={showInsuranceModal}
          onClose={() => setShowInsuranceModal(false)}
          insurancePlans={insurancePlans}
          editingPlan={editingPlan}
          setEditingPlan={setEditingPlan}
          newPlan={newPlan}
          setNewPlan={setNewPlan}
          insurancePlansLoading={insurancePlansLoading}
          insuranceError={insuranceError}
          onSave={handleInsurancePlanSave}
          onDelete={handleInsurancePlanDelete}
          onToggle={handleInsurancePlanToggle}
        />
      )}

      <Modal_Employees_Settings
        isOpen={showPageControls}
        onClose={closeEmployeeSettings}
        onSave={async () => {
          await savePageSettings("employees", pendingSettings);
        }}
        onOpenRoles={handleOpenRoles}
        onOpenStatuses={() => setShowStatusManager(true)}
        onOpenDepartments={handleOpenDepartments}
        subpageContent={employeeSettingsSubpage}
        pendingSettings={pendingSettings}
        setPendingSettings={setPendingSettings}
      />

      <Modal_MultiEdit
        isOpen={showMultiEdit}
        onClose={() => setShowMultiEdit(false)}
        title={`Edit ${selectedIds.size} Employee${selectedIds.size !== 1 ? "s" : ""}`}
        fields={empMultiEditFields}
        selectedItems={employees.filter((e) => selectedIds.has(e.id))}
        onSave={handleEmpMultiEditSave}
        saving={multiSaving}
      />
      {templateEntities.length > 0 && (
        <Modal_TemplateUse
          page="employees"
          entity={templateEntities[0]}
          selectedEntities={templateEntities}
          currentUser={currentUser}
          settings={{}}
          onClose={() => setTemplateEntities([])}
        />
      )}
    </div>
  );
}
