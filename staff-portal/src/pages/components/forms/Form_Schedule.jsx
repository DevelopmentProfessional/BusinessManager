/*
 * ============================================================
 * FILE: Form_Schedule.jsx
 *
 * PURPOSE:
 *   Create/edit form for scheduling events (appointments, recurring
 *   series, meetings, and tasks). Dynamically shows or hides client,
 *   service, and employee selectors based on the chosen event type,
 *   enforces business-hour validation, and supports permission-based
 *   employee selection locking for self-scheduling users.
 *
 * FUNCTIONAL PARTS:
 *   [1] Constants          — APPOINTMENT_TYPES, APPOINTMENT_TYPE_CONFIG,
 *                            RECURRENCE_OPTIONS, ATTENDEE_STATUS_STYLE
 *   [2] State              — clients, services, employees lists; time/duration
 *                            errors; lazy-load flags; form data
 *   [3] Effects            — load services and employees (or use props);
 *                            populate form on edit; auto-select current user
 *                            for write-only permission holders
 *   [4] Handlers           — handleChange, handleServiceChange,
 *                            handleDurationChange, handleClientChange,
 *                            handleEmployeeChange, handleClientDropdownOpen,
 *                            handleSubmit, extractLocalParts, getInitialFormData
 *   [5] Render: Header     — dynamic title based on appointment type and mode
 *   [6] Render: Form Body  — event type selector, conditional client/service/
 *                            employee dropdowns, recurrence options, duration,
 *                            date+time pickers, attendee status panel, notes
 *   [7] Render: Footer     — Save/Book, Email, Delete, Cancel actions
 *
 * CHANGE LOG — all modifications to this file must be recorded here:
 *   Format : YYYY-MM-DD | Author | Description
 *   ─────────────────────────────────────────────────────────────
 *   2026-03-01 | Claude  | Added section comments and top-level documentation
 *   2026-03-01 | Claude  | P5-A — Added status field (APPOINTMENT_STATUS_OPTIONS, formData.status, submitData.status)
 *   2026-03-11 | Claude  | Added is_paid toggle, discount field, Pay-via-Sales button, resource consumption panel
 *   2026-06-13 | GitHub Copilot | Added schedule client create-from-search flow (+ button) with prefill and auto-select
 *   2026-06-13 | GitHub Copilot | Added schedule service create-from-search flow (+ button) with prefill and auto-select
 *   2026-06-13 | GitHub Copilot | Added schedule production item create-from-search flow (+ button) with prefill and auto-select
 *   2026-06-13 | GitHub Copilot | Switched schedule form to a single datetime input and moved discount handling to Sales checkout
 *   2026-06-13 | GitHub Copilot | Added per-appointment Reminder toggle and wired schedule-level reminder defaults
 *   2026-07-25 | GitHub Copilot | Fixed self-scheduling employee auto-selection by robustly resolving logged-in user to employee record
 *   2026-07-25 | GitHub Copilot | Show current employee name in create mode for self-schedulers; keep edit mode employee selection unchanged
 *   2026-07-26 | GitHub Copilot | Added write-only fallback to current user identity when employee list is not readable
 *   2026-07-31 | GitHub Copilot | Added appointment-level service add-on quantity controls and persistence
 *   2026-09-11 | GitHub Copilot | Removed unused schedule form helpers/imports and fixed exhaustive-deps warnings
 *   2026-11-26 | GitHub Copilot | Arrange duration/date/time evenly and order edit-event footer actions
 *   2026-11-26 | GitHub Copilot | Add appointment payment action above notes with paid status
 * ============================================================
 */

import React, { useCallback, useState, useEffect } from "react";
import useStore from "../../../services/useStore";
import { isudAPI, serviceRelationsAPI, inventoryAPI, scheduleAPI, getDetailedApiErrorMessage } from "../../../services/api";
import { XMarkIcon, CheckIcon, TrashIcon, EnvelopeIcon, CurrencyDollarIcon } from "../../../../../Shared/icons";
import Button_Toolbar from "../buttons/Button_Toolbar";
import Footer_Actions from "../footers/Footer_Actions";
import Dropdown_Custom from "../dropdowns/Dropdown_Custom";
import Modal_Client_Create from "../modals/Modal_Client_Create";
import Modal_Service_Form from "../modals/Modal_Service_Form";
import Modal_Employee_Form from "../modals/Modal_Employee_Form";
import { InputText, InputNumber, InputDate, InputTime, InputTextarea } from "../../../../../Shared/components/Inputs";

// ─── 1 CONSTANTS ───────────────────────────────────────────────────────────────
const APPOINTMENT_TYPES = [
  { value: "one_time", label: "Appointment", description: "Client appointment with service" },
  { value: "series", label: "Recurring", description: "Recurring appointment series" },
  { value: "meeting", label: "Meeting", description: "Internal meeting (employees only)" },
  { value: "task", label: "Task", description: "Personal task or reminder" },
];

// Define which fields are needed for each appointment type
const APPOINTMENT_TYPE_CONFIG = {
  one_time: { needsClient: true, needsService: true, needsEmployee: true, clientMultiple: true, employeeMultiple: true },
  series: { needsClient: true, needsService: true, needsEmployee: true, clientMultiple: true, employeeMultiple: true },
  meeting: { needsClient: false, needsService: false, needsEmployee: true, clientMultiple: false, employeeMultiple: true },
  task: { needsClient: false, needsService: false, needsEmployee: true, clientMultiple: false, employeeMultiple: false },
};

const RECURRENCE_OPTIONS = [
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "biweekly", label: "Bi-Weekly" },
  { value: "monthly", label: "Monthly" },
];

const ATTENDEE_STATUS_STYLE = {
  pending: { label: "Pending", bg: "#fef3c7", color: "#92400e" },
  accepted: { label: "Accepted", bg: "#d1fae5", color: "#065f46" },
  declined: { label: "Declined", bg: "#fee2e2", color: "#991b1b" },
};

const APPOINTMENT_STATUS_OPTIONS = [
  { value: "scheduled", label: "Scheduled" },
  { value: "confirmed", label: "Confirmed" },
  { value: "completed", label: "Completed" },
  { value: "cancelled", label: "Cancelled" },
];

const normalizeText = (value) =>
  String(value ?? "")
    .trim()
    .toLowerCase();

const getEmployeeName = (employee) => normalizeText(`${employee?.first_name ?? ""} ${employee?.last_name ?? ""}`);

const getEmployeeDisplayName = (employee) => {
  const fullName = `${employee?.first_name ?? ""} ${employee?.last_name ?? ""}`.trim();
  if (fullName) return fullName;
  return employee?.username || employee?.email || "Your profile";
};

const buildFallbackEmployeeFromUser = (currentUser) => {
  if (!currentUser) return null;
  const fallbackId = currentUser.employee_id ?? currentUser.id;
  if (!fallbackId) return null;

  return {
    id: fallbackId,
    first_name: currentUser.first_name ?? currentUser.firstName ?? "",
    last_name: currentUser.last_name ?? currentUser.lastName ?? "",
    username: currentUser.username ?? "",
    email: currentUser.email ?? "",
  };
};

const resolveCurrentEmployee = (employeesList, currentUser) => {
  if (!currentUser) return null;

  const userId = String(currentUser.id ?? "");
  const userEmployeeId = String(currentUser.employee_id ?? "");
  const userName = getEmployeeName(currentUser);
  const userUsername = normalizeText(currentUser.username);
  const userEmail = normalizeText(currentUser.email);

  if (!Array.isArray(employeesList) || employeesList.length === 0) {
    return buildFallbackEmployeeFromUser(currentUser);
  }

  const matched =
    employeesList.find((employee) => {
      const employeeId = String(employee.id ?? "");
      const employeeName = getEmployeeName(employee);
      const employeeUsername = normalizeText(employee.username);
      const employeeEmail = normalizeText(employee.email);

      if (userId && employeeId === userId) return true;
      if (userEmployeeId && employeeId === userEmployeeId) return true;
      if (userUsername && employeeUsername && employeeUsername === userUsername) return true;
      if (userEmail && employeeEmail && employeeEmail === userEmail) return true;
      if (userName && employeeName && employeeName === userName) return true;
      return false;
    }) || null;

  return matched || buildFallbackEmployeeFromUser(currentUser);
};

const parseServiceAddonDefinitions = (service) => {
  if (!service) return [];
  try {
    const raw = service.addons_json;
    const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
    if (!Array.isArray(parsed)) return [];
    return parsed
      .map((addon, index) => ({
        id: addon?.id || `addon-${index + 1}`,
        name: String(addon?.name || "").trim(),
        price_delta: Number(addon?.price_delta || 0),
        default_quantity: Math.max(0, parseInt(addon?.default_quantity ?? 0, 10) || 0),
        linked_inventory_id: addon?.linked_inventory_id || null,
        linked_product_id: addon?.linked_product_id || null,
        consume_quantity_per_unit: Math.max(0, Number(addon?.consume_quantity_per_unit || 0)),
        is_billable: addon?.is_billable !== false,
        consume_inventory: Boolean(addon?.consume_inventory),
      }))
      .filter((addon) => addon.name.length > 0);
  } catch {
    return [];
  }
};

const parseSelectedServiceAddons = (rawValue) => {
  if (!rawValue) return [];
  try {
    const parsed = typeof rawValue === "string" ? JSON.parse(rawValue) : rawValue;
    if (!Array.isArray(parsed)) return [];
    return parsed
      .map((addon, index) => ({
        id: addon?.id || `addon-${index + 1}`,
        name: String(addon?.name || "").trim(),
        price_delta: Number(addon?.price_delta || 0),
        quantity: Math.max(0, parseInt(addon?.quantity ?? 0, 10) || 0),
        linked_inventory_id: addon?.linked_inventory_id || null,
        linked_product_id: addon?.linked_product_id || null,
        consume_quantity_per_unit: Math.max(0, Number(addon?.consume_quantity_per_unit || 0)),
        is_billable: addon?.is_billable !== false,
        consume_inventory: Boolean(addon?.consume_inventory),
      }))
      .filter((addon) => addon.name.length > 0);
  } catch {
    return [];
  }
};

// ─── 2 STATE ───────────────────────────────────────────────────────────────────
export default function Form_Schedule({ appointment, onSubmit, onCancel, onDelete, onSendReminder, onPayAppointment, clients: clientsProp, services: servicesProp, employees: employeesProp, attendees = [], scheduleSettings = null }) {
  const { hasPermission, user } = useStore();
  const [clients, setClients] = useState(clientsProp || []);
  const [services, setServices] = useState(servicesProp || []);
  const [employees, setEmployees] = useState(employeesProp || []);
  const [timeError, setTimeError] = useState("");
  const [clientsLoading, setClientsLoading] = useState(false);
  const [clientsLoaded, setClientsLoaded] = useState(false);
  const [durationError, setDurationError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [clientMultiMode, setClientMultiMode] = useState(false);
  const [employeeMultiMode, setEmployeeMultiMode] = useState(false);
  const [serviceResources, setServiceResources] = useState([]);
  const [selectedServiceAddons, setSelectedServiceAddons] = useState([]);
  const [inventoryMap, setInventoryMap] = useState({});
  // Linked task (parent task) state
  const [linkedTasks, setLinkedTasks] = useState([]);
  const [linkedTasksLoading, setLinkedTasksLoading] = useState(false);
  const [linkedTasksLoaded, setLinkedTasksLoaded] = useState(false);

  // Quick-create from search state
  const [showClientCreateModal, setShowClientCreateModal] = useState(false);
  const [clientSearchPrefill, setClientSearchPrefill] = useState("");
  const [clientCreateError, setClientCreateError] = useState(null);

  const [showServiceCreateModal, setShowServiceCreateModal] = useState(false);
  const [serviceSearchPrefill, setServiceSearchPrefill] = useState("");

  const [showEmployeeCreateModal, setShowEmployeeCreateModal] = useState(false);
  const [employeeSearchPrefill, setEmployeeSearchPrefill] = useState("");

  // ─── 3 EFFECTS ───────────────────────────────────────────────────────────────
  // Load services and employees if not provided as props (clients loaded on-demand)
  useEffect(() => {
    // Use props if provided
    if (servicesProp && servicesProp.length > 0) {
      setServices(servicesProp);
    }
    if (employeesProp && employeesProp.length > 0) {
      setEmployees(employeesProp);
    }
    if (clientsProp && clientsProp.length > 0) {
      setClients(clientsProp);
      setClientsLoaded(true);
    }

    // Only fetch services and employees if props are not provided
    const needsServices = !servicesProp || servicesProp.length === 0;
    const needsEmployees = !employeesProp || employeesProp.length === 0;

    if (needsServices || needsEmployees) {
      let cancelled = false;
      const load = async () => {
        try {
          const promises = [];
          if (needsServices) promises.push(isudAPI.services.getAll());
          if (needsEmployees) promises.push(isudAPI.schedule.getAvailableEmployees());

          const results = await Promise.all(promises);
          if (cancelled) return;

          let resultIndex = 0;
          if (needsServices) {
            const servicesData = results[resultIndex]?.data ?? results[resultIndex];
            if (Array.isArray(servicesData)) setServices(servicesData);
            resultIndex++;
          }
          if (needsEmployees) {
            const employeesRaw = results[resultIndex]?.data ?? results[resultIndex];
            if (Array.isArray(employeesRaw)) {
              const transformed = employeesRaw.map((emp) => ({
                id: emp.id,
                first_name: emp.first_name ?? emp.firstName ?? "",
                last_name: emp.last_name ?? emp.lastName ?? "",
                role: emp.role ?? "",
              }));
              setEmployees(transformed);
            }
          }
        } catch (err) {
          if (!cancelled) console.error("Form_Schedule failed to load services/employees", err);
        }
      };
      load();
      return () => {
        cancelled = true;
      };
    }
  }, [servicesProp, employeesProp, clientsProp]);

  // ─── 4 HANDLERS ──────────────────────────────────────────────────────────────
  // Load clients on-demand when dropdown opens
  const handleClientDropdownOpen = async () => {
    // Skip if already loaded or loading
    if (clientsLoaded || clientsLoading || (clients && clients.length > 0)) return;

    setClientsLoading(true);
    try {
      const response = await isudAPI.clients.getAll();
      const clientsData = response?.data ?? response;
      if (Array.isArray(clientsData)) {
        setClients(clientsData);
        setClientsLoaded(true);
      }
    } catch (err) {
      console.error("Failed to load clients:", err);
    } finally {
      setClientsLoading(false);
    }
  };

  const handleLinkedTaskOpen = async () => {
    if (linkedTasksLoaded || linkedTasksLoading) return;
    setLinkedTasksLoading(true);
    try {
      const res = await scheduleAPI.getAll();
      const data = Array.isArray(res?.data) ? res.data : Array.isArray(res) ? res : [];
      setLinkedTasks(data.filter((s) => s.appointment_type === "task" && s.id !== appointment?.id));
      setLinkedTasksLoaded(true);
    } catch {
      // silently degrade
    } finally {
      setLinkedTasksLoading(false);
    }
  };

  // ── Quick-create from search handlers ──────────────────────────────────────
  const handleCreateClientFromSearch = (searchTerm) => {
    setClientSearchPrefill(searchTerm);
    setClientCreateError(null);
    setShowClientCreateModal(true);
  };

  const handleClientCreated = async (clientData) => {
    try {
      setClientCreateError(null);
      const response = await isudAPI.clients.create(clientData);
      const newClient = response?.data ?? response;
      setClients((prev) => [...prev, newClient]);
      setClientsLoaded(true);
      if (clientMultiMode) {
        setFormData((prev) => ({
          ...prev,
          client_ids: [...new Set([...(prev.client_ids || []), newClient.id])],
        }));
      } else {
        setFormData((prev) => ({
          ...prev,
          client_ids: [newClient.id],
        }));
      }
      useStore.getState().addClient?.(newClient);
      setShowClientCreateModal(false);
    } catch (err) {
      const detail = err?.response?.data?.detail || err?.message || "Failed to create client";
      setClientCreateError(String(detail));
    }
  };

  const handleCreateServiceFromSearch = (searchTerm) => {
    setServiceSearchPrefill(searchTerm);
    setShowServiceCreateModal(true);
  };

  const handleServiceCreated = async (serviceData) => {
    try {
      const response = await isudAPI.services.create(serviceData);
      const newService = response?.data ?? response;
      setServices((prev) => [...prev, newService]);
      setFormData((prev) => ({
        ...prev,
        service_id: newService.id,
        duration_minutes: newService.duration_minutes ? String(newService.duration_minutes) : prev.duration_minutes,
      }));
      useStore.getState().addService?.(newService);
      setShowServiceCreateModal(false);
    } catch (err) {
      console.error("Failed to create service:", err);
      throw err;
    }
  };

  const handleCreateEmployeeFromSearch = (searchTerm) => {
    setEmployeeSearchPrefill(searchTerm);
    setShowEmployeeCreateModal(true);
  };

  const handleEmployeeCreated = async (employeeData) => {
    try {
      const response = await isudAPI.employees.create(employeeData);
      const newEmployee = response?.data ?? response;
      const transformed = {
        id: newEmployee.id,
        first_name: newEmployee.first_name ?? newEmployee.firstName ?? "",
        last_name: newEmployee.last_name ?? newEmployee.lastName ?? "",
        role: newEmployee.role ?? "",
      };
      setEmployees((prev) => [...prev, transformed]);
      if (employeeMultiMode) {
        setFormData((prev) => ({
          ...prev,
          employee_ids: [...new Set([...(prev.employee_ids || []), transformed.id])],
        }));
      } else {
        setFormData((prev) => ({
          ...prev,
          employee_ids: [transformed.id],
        }));
      }
      setShowEmployeeCreateModal(false);
    } catch (err) {
      console.error("Failed to create employee:", err);
      throw err;
    }
  };

  // Extract local YYYY-MM-DD and HH:mm from a Date or ISO string reliably (no timezone shifts)
  const extractLocalParts = (value) => {
    const d = value instanceof Date ? value : new Date(value);
    if (Number.isNaN(d.getTime())) return { date: "", time: "" };
    const pad = (n) => String(n).padStart(2, "0");
    return {
      date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
      time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
    };
  };

  const getInitialFormData = useCallback(() => {
    if (appointment && appointment.appointment_date) {
      const { date, time } = extractLocalParts(appointment.appointment_date);
      const recEndDate = appointment.recurrence_end_date ? extractLocalParts(appointment.recurrence_end_date).date : "";
      return {
        client_ids: appointment.client_id ? [appointment.client_id] : [],
        service_id: appointment.service_id || "",
        employee_ids: appointment.employee_id ? [appointment.employee_id] : [],
        appointment_datetime: `${date}T${time}`,
        notes: appointment.notes || "",
        appointment_type: appointment.appointment_type || "one_time",
        recurrence_frequency: appointment.recurrence_frequency || "",
        recurrence_end_type: appointment.recurrence_count ? "count" : "date",
        recurrence_end_date: recEndDate,
        recurrence_count: appointment.recurrence_count || "",
        duration_minutes: appointment.duration_minutes || "",
        status: appointment.status || "scheduled",
        is_paid: appointment.is_paid || false,
        send_reminder: appointment.send_reminder ?? scheduleSettings?.reminder_send_notification ?? true,
        discount: appointment.discount || 0,
        sale_transaction_id: appointment.sale_transaction_id || null,
        parent_schedule_id: appointment.parent_schedule_id || null,
      };
    }
    return {
      client_ids: [],
      service_id: "",
      employee_ids: [],
      appointment_datetime: "",
      notes: "",
      appointment_type: "one_time",
      recurrence_frequency: "",
      recurrence_end_type: "date",
      recurrence_end_date: "",
      recurrence_count: "",
      duration_minutes: "",
      status: "scheduled",
      is_paid: false,
      send_reminder: scheduleSettings?.reminder_send_notification ?? true,
      discount: 0,
      sale_transaction_id: null,
      parent_schedule_id: null,
    };
  }, [appointment, scheduleSettings?.reminder_send_notification]);

  const [formData, setFormData] = useState(getInitialFormData);
  const typeConfig = APPOINTMENT_TYPE_CONFIG[formData.appointment_type] || APPOINTMENT_TYPE_CONFIG.one_time;
  useEffect(() => {
    setFormData(getInitialFormData());
  }, [getInitialFormData]);

  useEffect(() => {
    setClientMultiMode(Boolean((appointment?.client_ids || []).length > 1));
    setEmployeeMultiMode(Boolean((appointment?.employee_ids || []).length > 1));
  }, [appointment?.id, appointment?.client_ids, appointment?.employee_ids]);

  // Load resource consumption info when service changes
  const loadServiceResources = async (serviceId) => {
    if (!serviceId) {
      setServiceResources([]);
      return;
    }
    try {
      const res = await serviceRelationsAPI.getResources(serviceId);
      const resources = Array.isArray(res?.data) ? res.data : Array.isArray(res) ? res : [];
      setServiceResources(resources);
      // Fetch inventory names for each resource
      const ids = [...new Set(resources.map((r) => r.inventory_id).filter(Boolean))];
      if (ids.length > 0) {
        const invRes = await inventoryAPI.getAll();
        const invData = Array.isArray(invRes?.data) ? invRes.data : Array.isArray(invRes) ? invRes : [];
        const map = {};
        invData.forEach((item) => {
          map[item.id] = item.name;
        });
        setInventoryMap(map);
      }
    } catch (err) {
      console.error("Failed to load service resources:", err);
      setServiceResources([]);
    }
  };

  useEffect(() => {
    loadServiceResources(formData.service_id);
  }, [formData.service_id]);

  // Auto-select current user if they can only schedule for themselves
  const isWriteAll = hasPermission("schedule", "write_all") || hasPermission("schedule", "admin");
  const isWriteOnly = (hasPermission("schedule", "write") || hasPermission("schedule", "write_self_only")) && !isWriteAll;
  const isEditMode = Boolean(appointment?.id);
  const currentEmployee = resolveCurrentEmployee(employees, user);
  const employeeOptions = !isEditMode && isWriteOnly && currentEmployee ? [currentEmployee] : employees;
  const employeePlaceholder = !isEditMode && isWriteOnly && currentEmployee ? getEmployeeDisplayName(currentEmployee) : typeConfig.employeeMultiple ? "Select employees" : "Select employee";

  useEffect(() => {
    if (!isEditMode && isWriteOnly && currentEmployee) {
      // Lock employee selection to current user when write-only
      if (!Array.isArray(formData.employee_ids) || String(formData.employee_ids[0] ?? "") !== String(currentEmployee.id)) {
        setFormData((prev) => ({ ...prev, employee_ids: [currentEmployee.id] }));
      }
    } else if ((!Array.isArray(formData.employee_ids) || formData.employee_ids.length === 0) && employees.length === 1) {
      setFormData((prev) => ({ ...prev, employee_ids: [employees[0].id] }));
    }
  }, [currentEmployee, employees, formData.employee_ids, isEditMode, isWriteOnly]);

  useEffect(() => {
    if (!formData.service_id) {
      setSelectedServiceAddons([]);
      return;
    }

    const selectedService = services.find((service) => String(service.id) === String(formData.service_id));
    const definitions = parseServiceAddonDefinitions(selectedService);
    const existing = parseSelectedServiceAddons(appointment?.service_addons_json);

    if (existing.length > 0) {
      const existingQuantityById = new Map(existing.map((addon) => [String(addon.id), addon.quantity]));
      setSelectedServiceAddons(
        definitions.map((definition) => ({
          id: definition.id,
          name: definition.name,
          price_delta: definition.price_delta,
          linked_inventory_id: definition.linked_inventory_id,
          linked_product_id: definition.linked_product_id,
          consume_quantity_per_unit: definition.consume_quantity_per_unit,
          is_billable: definition.is_billable,
          consume_inventory: definition.consume_inventory,
          quantity: existingQuantityById.get(String(definition.id)) ?? definition.default_quantity,
        }))
      );
      return;
    }

    setSelectedServiceAddons(
      definitions.map((definition) => ({
        id: definition.id,
        name: definition.name,
        price_delta: definition.price_delta,
        linked_inventory_id: definition.linked_inventory_id,
        linked_product_id: definition.linked_product_id,
        consume_quantity_per_unit: definition.consume_quantity_per_unit,
        is_billable: definition.is_billable,
        consume_inventory: definition.consume_inventory,
        quantity: definition.default_quantity,
      }))
    );
  }, [appointment?.id, appointment?.service_addons_json, formData.service_id, services]);

  const adjustServiceAddonQuantity = (addonId, delta) => {
    setSelectedServiceAddons((prev) =>
      prev.map((addon) => {
        if (String(addon.id) !== String(addonId)) return addon;
        return { ...addon, quantity: Math.max(0, (addon.quantity || 0) + delta) };
      })
    );
  };

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData((prev) => ({
      ...prev,
      [name]: value,
    }));
    if (name === "duration_minutes") {
      setDurationError("");
    }
  };

  const handleAppointmentDateTimePartChange = (part, value) => {
    setFormData((prev) => {
      const [date = "", time = ""] = String(prev.appointment_datetime || "").split("T");
      const nextDate = part === "date" ? value : date;
      const nextTime = part === "time" ? value : time;
      return { ...prev, appointment_datetime: `${nextDate}T${nextTime}` };
    });
    setTimeError("");
  };

  const handleServiceChange = (e) => {
    const { value } = e.target;
    const selectedService = services.find((s) => s.id === value);
    const addonDefinitions = parseServiceAddonDefinitions(selectedService);
    setFormData((prev) => ({
      ...prev,
      service_id: value,
      duration_minutes: selectedService?.duration_minutes ? selectedService.duration_minutes : prev.duration_minutes,
    }));
    setSelectedServiceAddons(
      addonDefinitions.map((addon) => ({
        id: addon.id,
        name: addon.name,
        price_delta: addon.price_delta,
        linked_inventory_id: addon.linked_inventory_id,
        linked_product_id: addon.linked_product_id,
        consume_quantity_per_unit: addon.consume_quantity_per_unit,
        is_billable: addon.is_billable,
        consume_inventory: addon.consume_inventory,
        quantity: addon.default_quantity,
      }))
    );
    setServiceResources([]);
    if (selectedService?.duration_minutes) {
      setDurationError("");
    }
  };

  const handleClientChange = (e) => {
    const next = Array.isArray(e.target.value) ? e.target.value : e.target.value ? [e.target.value] : [];
    setFormData((prev) => ({
      ...prev,
      client_ids: next,
    }));
  };

  const handleEmployeeChange = (e) => {
    const next = Array.isArray(e.target.value) ? e.target.value : e.target.value ? [e.target.value] : [];
    setFormData((prev) => ({
      ...prev,
      employee_ids: next,
    }));
  };

  const toggleClientMultiMode = () => {
    setClientMultiMode((prev) => {
      const next = !prev;
      if (!next) {
        setFormData((current) => ({
          ...current,
          client_ids: current.client_ids?.length ? [current.client_ids[0]] : [],
        }));
      }
      return next;
    });
  };

  const toggleEmployeeMultiMode = () => {
    setEmployeeMultiMode((prev) => {
      const next = !prev;
      if (!next) {
        setFormData((current) => ({
          ...current,
          employee_ids: current.employee_ids?.length ? [current.employee_ids[0]] : [],
        }));
      }
      return next;
    });
  };

  const submitForm = async ({ checkoutAfterSave = false } = {}) => {
    if (isSubmitting) return;

    setSubmitError("");

    const dateTimeText = formData.appointment_datetime;
    const [dateText, rawTimeText] = String(dateTimeText || "").split("T");
    const [hourText, minuteText] = String(rawTimeText || "").split(":");

    if (!dateText || !hourText || !minuteText) {
      setTimeError("Please select a valid date and time");
      return;
    }

    const hour = parseInt(hourText, 10);
    if (hour < 6 || hour > 21) {
      setTimeError("Can only schedule between 6:00 and 21:00");
      return;
    }
    setTimeError("");

    if (!formData.duration_minutes) {
      setDurationError("Please set a duration for this event");
      return;
    }

    // Submit a naive local ISO string (no timezone) to avoid shifts server-side
    const appointmentDateStr = `${dateText}T${hourText}:${minuteText}:00`;

    // Get config for current type to determine required fields
    const config = APPOINTMENT_TYPE_CONFIG[formData.appointment_type] || APPOINTMENT_TYPE_CONFIG.one_time;

    const employeeIds = Array.isArray(formData.employee_ids) ? formData.employee_ids.filter(Boolean) : [];
    const clientIds = Array.isArray(formData.client_ids) ? formData.client_ids.filter(Boolean) : [];

    const isSeries = formData.appointment_type === "series";
    const submitData = {
      employee_id: employeeIds[0] || "",
      employee_ids: employeeIds,
      appointment_date: appointmentDateStr,
      notes: formData.notes,
      appointment_type: formData.appointment_type,
      recurrence_frequency: isSeries ? formData.recurrence_frequency : null,
      recurrence_end_date: isSeries && formData.recurrence_end_type === "date" && formData.recurrence_end_date ? `${formData.recurrence_end_date}T23:59:00` : null,
      recurrence_count: isSeries && formData.recurrence_end_type === "count" && formData.recurrence_count ? parseInt(formData.recurrence_count) : null,
      is_recurring_master: isSeries,
      duration_minutes: parseInt(formData.duration_minutes),
      status: formData.status,
      is_paid: formData.is_paid,
      send_reminder: !!formData.send_reminder,
      discount: parseFloat(formData.discount) || 0,
      sale_transaction_id: formData.sale_transaction_id || null,
      parent_schedule_id: formData.parent_schedule_id || null,
    };

    // Only include client_id and service_id if needed for this type
    if (config.needsClient && clientIds.length > 0) {
      submitData.client_id = clientIds[0];
      submitData.client_ids = clientIds;
    }
    if (config.needsService && formData.service_id) {
      submitData.service_id = formData.service_id;
      const selectedAddons = selectedServiceAddons
        .map((addon) => ({
          id: addon.id,
          name: addon.name,
          price_delta: Number(addon.price_delta || 0),
          quantity: Math.max(0, parseInt(addon.quantity ?? 0, 10) || 0),
          linked_inventory_id: addon.linked_inventory_id || null,
          linked_product_id: addon.linked_product_id || null,
          consume_quantity_per_unit: Math.max(0, Number(addon.consume_quantity_per_unit || 0)),
          is_billable: addon.is_billable !== false,
          consume_inventory: Boolean(addon.consume_inventory),
        }))
        .filter((addon) => addon.name && addon.quantity > 0);
      submitData.service_addons_json = selectedAddons.length > 0 ? JSON.stringify(selectedAddons) : null;
    }

    try {
      setIsSubmitting(true);
      const savedAppointment = await Promise.resolve(onSubmit(submitData));
      const lowStockWarnings = savedAppointment?.low_stock_warnings;
      if (Array.isArray(lowStockWarnings) && lowStockWarnings.length > 0) {
        const lowStockNames = [...new Set(lowStockWarnings.map((item) => item.name).filter(Boolean))];
        window.alert(`Low stock alert: ${lowStockNames.join(", ")} is at or below its minimum stock level.`);
      }
      if (checkoutAfterSave && onPayAppointment) {
        onPayAppointment(savedAppointment);
      }
    } catch (error) {
      setSubmitError(getDetailedApiErrorMessage(error, checkoutAfterSave ? "Failed to open payment checkout" : "Failed to save appointment"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    return submitForm();
  };

  // ─── 5 RENDER ─────────────────────────────────────────────────────────────────
  // Get config for current appointment type
  const appointmentDateOnly = formData.appointment_datetime ? formData.appointment_datetime.split("T")[0] : "";
  const [appointmentDateValue = "", appointmentTimeValue = ""] = String(formData.appointment_datetime || "").split("T");
  const canPayCurrentAppointment = Boolean(
    appointment?.id &&
      ["one_time", "series"].includes(formData.appointment_type) &&
      formData.service_id &&
      Array.isArray(formData.client_ids) &&
      formData.client_ids.some(Boolean)
  );

  const formTitle = appointment ? (formData.appointment_type === "meeting" ? "Edit Meeting" : formData.appointment_type === "task" ? "Edit Task" : "Edit Appointment") : formData.appointment_type === "meeting" ? "New Meeting" : formData.appointment_type === "task" ? "New Task" : "New Appointment";

  const renderDurationDateTimeFields = () => (
    <div className="row ui-row-g2">
      <div className="col-4 min-w-0">
        <Dropdown_Custom
          name="duration_minutes"
          value={formData.duration_minutes}
          onChange={handleChange}
          options={[15, 30, 45, 60, 90, 120, 180, 240].map((mins) => ({ value: mins.toString(), label: `${mins} min` }))}
          placeholder="Select duration"
          required
          label="Duration"
          openUpward
          closeOnSelect
        />
        {durationError && <p className="mt-1 text-red-500 text-xs">{durationError}</p>}
      </div>
      <div className="col-4 min-w-0">
        <div className={`app-date-time-input__field form-floating${appointmentDateValue ? " has-value" : ""}`}>
          <InputDate
            id="appointment-date"
            value={appointmentDateValue}
            onChange={(event) => handleAppointmentDateTimePartChange("date", event.target.value)}
            required
            floatingLabelInput
          />
          <label className="app-floating-label" htmlFor="appointment-date">Date</label>
        </div>
      </div>
      <div className="col-4 min-w-0">
        <div className={`app-date-time-input__field form-floating${appointmentTimeValue ? " has-value" : ""}`}>
          <InputTime
            id="appointment-time"
            value={appointmentTimeValue}
            onChange={(event) => handleAppointmentDateTimePartChange("time", event.target.value)}
            required
            floatingLabelInput
          />
          <label className="app-floating-label" htmlFor="appointment-time">Time</label>
        </div>
        {timeError && <p className="mt-1 text-red-500 text-xs">{timeError}</p>}
      </div>
    </div>
  );

  return (
    <div className="ui-page-shell">
      {/* Header */}
      <div className="app-modal-header align-items-center bg-white border-bottom border-gray-200 d-flex dark:bg-gray-900 dark:border-gray-700 flex-shrink-0 p-0">
        <h6 className="app-modal-title ui-heading-strong">{formTitle}</h6>
      </div>

      {/* ─── 6 RENDER: FORM BODY ────────────────────────────────────────────────── */}
      {/* Scrollable body — content floats to bottom */}
      <div className="bg-white d-flex dark:bg-gray-900 dark:text-gray-100 flex-column flex-grow-1 min-h-0 no-scrollbar overflow-auto p-2 pt-3 text-gray-900">
        <div className="flex-grow-1" />
        <form id="schedule-form" onSubmit={handleSubmit} className="d-flex flex-column gap-2 pb-0 pt-1">
          {(formData.appointment_type === "one_time" || formData.appointment_type === "series") && (
            <>
              {/* [Event Type][Event Status] */}
              <div className="row ui-row-g2">
                <div className="col-6">
                  <Dropdown_Custom
                    name="appointment_type"
                    value={formData.appointment_type}
                    onChange={handleChange}
                    options={APPOINTMENT_TYPES.map((type) => ({
                      value: type.value,
                      label: type.label,
                    }))}
                    placeholder="Select event type"
                    required
                    label="Event Type"
                    openUpward
                    closeOnSelect
                  />
                </div>
                <div className="col-6">
                  <Dropdown_Custom name="status" value={formData.status} onChange={handleChange} options={APPOINTMENT_STATUS_OPTIONS} placeholder="Select status" required label="Status" openUpward closeOnSelect />
                </div>
              </div>

              {/* [Select Clients][Select Employees] */}
              <div className="row ui-row-g2">
                <div className="col-6">
                  {typeConfig.needsClient && (
                    <Dropdown_Custom
                      name="client_id"
                      value={clientMultiMode ? formData.client_ids : formData.client_ids[0] || ""}
                      onChange={handleClientChange}
                      options={clients.map((client) => ({
                        value: client.id,
                        label: `${client.first_name || ""} ${client.last_name || ""}`.trim() || client.name,
                      }))}
                      placeholder={typeConfig.clientMultiple ? "Select clients" : "Select a client"}
                      required
                      searchable={true}
                      onOpen={handleClientDropdownOpen}
                      loading={clientsLoading}
                      multiSelect={clientMultiMode}
                      useCountLabelForMultiSelect={clientMultiMode}
                      showSelectionSummary={true}
                      selectionSummaryEmptyLabel="0 selected"
                      showActionFooter
                      showClearButton
                      allowMultiModeToggle
                      isMultiModeActive={clientMultiMode}
                      onToggleMultiMode={toggleClientMultiMode}
                      onCreateFromSearch={handleCreateClientFromSearch}
                      createButtonTitle="Add client"
                      openUpward
                      closeOnSelect={!clientMultiMode}
                    />
                  )}
                </div>
                <div className="col-6">
                  {typeConfig.needsEmployee && (
                    <div>
                      <Dropdown_Custom
                        name="employee_id"
                        value={employeeMultiMode ? formData.employee_ids : formData.employee_ids[0] || ""}
                        onChange={handleEmployeeChange}
                        options={employeeOptions.map((employee) => ({
                          value: employee.id,
                          label: getEmployeeDisplayName(employee),
                        }))}
                        placeholder={employeePlaceholder}
                        required
                        searchable={true}
                        disabled={isWriteOnly}
                        multiSelect={employeeMultiMode}
                        useCountLabelForMultiSelect={employeeMultiMode}
                        showSelectionSummary={true}
                        selectionSummaryEmptyLabel="0 selected"
                        showActionFooter
                        showClearButton
                        allowMultiModeToggle
                        isMultiModeActive={employeeMultiMode}
                        onToggleMultiMode={toggleEmployeeMultiMode}
                        onCreateFromSearch={!isWriteOnly ? handleCreateEmployeeFromSearch : undefined}
                        createButtonTitle="Add employee"
                        openUpward
                        closeOnSelect={!employeeMultiMode}
                      />
                      {(isWriteOnly || employees.length === 1) && <p className="mt-1 text-gray-500 text-xs">You can only schedule for yourself</p>}
                    </div>
                  )}
                </div>
              </div>

              {/* [Select Service] */}
              <div className="row ui-row-g2">
                <div className="col-12">
                  {typeConfig.needsService && (
                    <Dropdown_Custom
                      name="service_id"
                      value={formData.service_id}
                      onChange={handleServiceChange}
                      options={services.map((service) => ({
                        value: service.id,
                        label: `${service.name} - $${service.price}`,
                      }))}
                      placeholder="Select a service"
                      label="Service"
                      required
                      searchable={true}
                      onCreateFromSearch={handleCreateServiceFromSearch}
                      createButtonTitle="Add service"
                      openUpward
                      closeOnSelect
                    />
                  )}
                </div>
              </div>
              {renderDurationDateTimeFields()}
              {canPayCurrentAppointment && (onPayAppointment || formData.is_paid) && (
                <Button_Toolbar
                  icon={formData.is_paid ? CheckIcon : CurrencyDollarIcon}
                  label={isSubmitting ? "Saving..." : formData.is_paid ? "Paid" : "Pay"}
                  onClick={() => submitForm({ checkoutAfterSave: true })}
                  disabled={isSubmitting || formData.is_paid || !onPayAppointment}
                  variant={formData.is_paid ? "secondary" : "primary"}
                  showLabel
                  className="w-100 justify-content-center"
                  title={formData.is_paid ? "This appointment is paid" : "Open checkout to record this appointment in Sales History"}
                />
              )}
            </>
          )}

          {formData.appointment_type === "meeting" && (
            <>
              {/* [Event Type][Event Status] */}
              <div className="row ui-row-g2">
                <div className="col-6">
                  <Dropdown_Custom name="appointment_type" value={formData.appointment_type} onChange={handleChange} options={APPOINTMENT_TYPES.map((type) => ({ value: type.value, label: type.label }))} placeholder="Select event type" required label="Event Type" openUpward closeOnSelect />
                </div>
                <div className="col-6">
                  <Dropdown_Custom name="status" value={formData.status} onChange={handleChange} options={APPOINTMENT_STATUS_OPTIONS} placeholder="Select status" required label="Status" openUpward closeOnSelect />
                </div>
              </div>

              {/* [Meeting Title][Attendees] */}
              <div className="row ui-row-g2">
                <div className="col-6">
                  <div className="form-floating">
                    <InputText id="meeting_title" name="notes" value={formData.notes} onChange={handleChange} placeholder="Meeting Title" required />
                    <label htmlFor="meeting_title">Meeting Title</label>
                  </div>
                </div>
                <div className="col-6">
                  {typeConfig.needsEmployee && (
                    <div>
                      <Dropdown_Custom
                        name="employee_id"
                        value={employeeMultiMode ? formData.employee_ids : formData.employee_ids[0] || ""}
                        onChange={handleEmployeeChange}
                        options={employeeOptions.map((employee) => ({
                          value: employee.id,
                          label: `${employee.first_name} ${employee.last_name}`.trim(),
                        }))}
                        placeholder="Select attendees"
                        required
                        searchable={true}
                        disabled={isWriteOnly}
                        multiSelect={employeeMultiMode}
                        useCountLabelForMultiSelect={employeeMultiMode}
                        showSelectionSummary={true}
                        selectionSummaryEmptyLabel="0 selected"
                        showActionFooter
                        showClearButton
                        allowMultiModeToggle
                        isMultiModeActive={employeeMultiMode}
                        onToggleMultiMode={toggleEmployeeMultiMode}
                        onCreateFromSearch={!isWriteOnly ? handleCreateEmployeeFromSearch : undefined}
                        createButtonTitle="Add attendee"
                        openUpward
                        closeOnSelect={!employeeMultiMode}
                      />
                      {(isWriteOnly || employees.length === 1) && <p className="mt-1 text-gray-500 text-xs">You can only schedule for yourself</p>}
                    </div>
                  )}
                </div>
              </div>

              {renderDurationDateTimeFields()}
            </>
          )}

          {formData.appointment_type === "task" && (
            <>
              {/* [Event Type][Appointment Status] */}
              <div className="row ui-row-g2">
                <div className="col-6">
                  <Dropdown_Custom name="appointment_type" value={formData.appointment_type} onChange={handleChange} options={APPOINTMENT_TYPES.map((type) => ({ value: type.value, label: type.label }))} placeholder="Select event type" required label="Event Type" openUpward closeOnSelect />
                </div>
                <div className="col-6">
                  <Dropdown_Custom name="status" value={formData.status} onChange={handleChange} options={APPOINTMENT_STATUS_OPTIONS} placeholder="Select status" required label="Status" openUpward closeOnSelect />
                </div>
              </div>

              {/* [Link Task][Assigned to] */}
              <div className="row ui-row-g2">
                <div className="col-6">
                  <Dropdown_Custom
                    name="parent_schedule_id"
                    value={formData.parent_schedule_id || ""}
                    onChange={(e) => setFormData((prev) => ({ ...prev, parent_schedule_id: e.target.value || null }))}
                    options={[
                      { value: "", label: "None" },
                      ...linkedTasks.map((t) => ({
                        value: t.id,
                        label: t.notes ? `${t.notes.slice(0, 40)}${t.notes.length > 40 ? "…" : ""}` : `Task ${String(t.id).slice(0, 8)}`,
                      })),
                    ]}
                    placeholder="Link to parent task"
                    searchable={true}
                    onOpen={handleLinkedTaskOpen}
                    loading={linkedTasksLoading}
                    openUpward
                    closeOnSelect
                  />
                </div>
                <div className="col-6">
                  {typeConfig.needsEmployee && (
                    <div>
                      <Dropdown_Custom
                        name="employee_id"
                        value={employeeMultiMode ? formData.employee_ids : formData.employee_ids[0] || ""}
                        onChange={handleEmployeeChange}
                        options={employeeOptions.map((employee) => ({
                          value: employee.id,
                          label: `${employee.first_name} ${employee.last_name}`.trim(),
                        }))}
                        placeholder="Assign to"
                        required
                        searchable={true}
                        disabled={isWriteOnly}
                        multiSelect={employeeMultiMode}
                        useCountLabelForMultiSelect={employeeMultiMode}
                        showSelectionSummary={true}
                        selectionSummaryEmptyLabel="0 selected"
                        showActionFooter
                        showClearButton
                        allowMultiModeToggle
                        isMultiModeActive={employeeMultiMode}
                        onToggleMultiMode={toggleEmployeeMultiMode}
                        onCreateFromSearch={!isWriteOnly ? handleCreateEmployeeFromSearch : undefined}
                        createButtonTitle="Add employee"
                        openUpward
                        closeOnSelect={!employeeMultiMode}
                      />
                      {(isWriteOnly || employees.length === 1) && <p className="mt-1 text-gray-500 text-xs">You can only schedule for yourself</p>}
                    </div>
                  )}
                </div>
              </div>

              {renderDurationDateTimeFields()}

              {/* [Task Description — full width textarea] */}
              <div className="form-floating">
                <InputTextarea id="task_notes" name="notes" rows={6} value={formData.notes} onChange={handleChange} className="ui-description-textarea" placeholder="Task details" style={{ minHeight: "9rem", resize: "vertical" }} />
                <label htmlFor="task_notes">Task Description</label>
              </div>
            </>
          )}

          {/* Resource Consumption Panel */}
          {typeConfig.needsService && serviceResources.length > 0 && (
            <div className="border p-0 rounded" style={{ fontSize: "0.78rem" }}>
              <p className="dark:text-gray-400 fw-semibold mb-1 text-gray-600">Resources Consumed</p>
              <div className="d-flex flex-column gap-1">
                {serviceResources.map((r) => (
                  <div key={r.id} className="align-items-center d-flex justify-content-between">
                    <span className="dark:text-gray-200 text-gray-800">{inventoryMap[r.inventory_id] || r.inventory_id.slice(0, 8)}</span>
                    <div className="ui-flex-center-gap-2">
                      <span className="badge bg-secondary">{r.quantity} units</span>
                      {r.consumption_rate_pct != null && <span className="badge bg-info text-dark">{r.consumption_rate_pct}%</span>}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {typeConfig.needsService && selectedServiceAddons.length > 0 && (
            <div className="border p-0 rounded" style={{ fontSize: "0.78rem" }}>
              <p className="dark:text-gray-400 fw-semibold mb-1 text-gray-600">Included Items</p>
              <div className="d-flex flex-column gap-1">
                {selectedServiceAddons.map((addon) => (
                  <div key={addon.id} className="align-items-center d-flex justify-content-between">
                    <div className="d-flex flex-column">
                      <span className="dark:text-gray-200 text-gray-800">{addon.name}</span>
                      {addon.price_delta !== 0 && addon.is_billable !== false && (
                        <span className="text-muted" style={{ fontSize: "0.68rem" }}>
                          Price adjustment: {addon.price_delta >= 0 ? "+" : "-"}${Math.abs(Number(addon.price_delta || 0)).toFixed(2)} each
                        </span>
                      )}
                    </div>
                    <div className="align-items-center d-flex gap-1">
                      <button type="button" className="btn btn-outline-secondary btn-sm" onClick={() => adjustServiceAddonQuantity(addon.id, -1)}>
                        -
                      </button>
                      <span className="fw-semibold" style={{ minWidth: 24, textAlign: "center" }}>
                        {addon.quantity || 0}
                      </span>
                      <button type="button" className="btn btn-outline-secondary btn-sm" onClick={() => adjustServiceAddonQuantity(addon.id, 1)}>
                        +
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Recurrence */}
          {formData.appointment_type === "series" && (
            <>
              <Dropdown_Custom name="recurrence_frequency" value={formData.recurrence_frequency} onChange={handleChange} options={RECURRENCE_OPTIONS} placeholder="Select frequency" required label="Recurrence" openUpward closeOnSelect />

              {/* End type toggle */}
              <div className="d-flex gap-2">
                <button type="button" className={`btn btn-sm flex-1 ${formData.recurrence_end_type === "date" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setFormData((prev) => ({ ...prev, recurrence_end_type: "date", recurrence_count: "" }))}>
                  End by date
                </button>
                <button type="button" className={`btn btn-sm flex-1 ${formData.recurrence_end_type === "count" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setFormData((prev) => ({ ...prev, recurrence_end_type: "count", recurrence_end_date: "" }))}>
                  End after N times
                </button>
              </div>

              {formData.recurrence_end_type === "date" && (
                <div className="form-floating">
                  <InputDate id="recurrence_end_date" name="recurrence_end_date" value={formData.recurrence_end_date} onChange={handleChange} placeholder="End Date" min={appointmentDateOnly || undefined} />
                  <label htmlFor="recurrence_end_date">Repeat until</label>
                </div>
              )}

              {formData.recurrence_end_type === "count" && (
                <div className="form-floating">
                  <InputNumber id="recurrence_count" name="recurrence_count" value={formData.recurrence_count} onChange={handleChange} placeholder="Occurrences" min="1" max="365" />
                  <label htmlFor="recurrence_count">Number of occurrences</label>
                </div>
              )}
            </>
          )}

          {/* Notes — shown for appointment/series types */}
          {(formData.appointment_type === "one_time" || formData.appointment_type === "series") && (
            <div className="form-floating">
              <InputTextarea id="notes" name="notes" value={formData.notes} onChange={handleChange} className="border-0" placeholder="Notes" />
              <label htmlFor="notes">Notes (optional)</label>
            </div>
          )}

          {/* Attendee status panel — only when editing an existing meeting */}
          {appointment?.id && formData.appointment_type === "meeting" && attendees.length > 0 && (
            <div className="border p-0 rounded" style={{ fontSize: "0.8rem" }}>
              <p className="dark:text-gray-300 fw-semibold mb-1 text-gray-700">Attendees</p>
              <div className="d-flex flex-column gap-1">
                {attendees.map((att) => {
                  const emp = att.user_id ? employees.find((e) => e.id === att.user_id) : null;
                  const cli = att.client_id ? clients.find((c) => c.id === att.client_id) : null;
                  const name = emp ? `${emp.first_name} ${emp.last_name}`.trim() : cli ? cli.name : "Unknown";
                  const style = ATTENDEE_STATUS_STYLE[att.attendance_status] || ATTENDEE_STATUS_STYLE.pending;
                  return (
                    <div key={att.id} className="align-items-center d-flex gap-2 justify-content-between">
                      <span className="dark:text-gray-200 text-gray-800">{name}</span>
                      <span
                        style={{
                          backgroundColor: style.bg,
                          color: style.color,
                          borderRadius: "9999px",
                          padding: "1px 8px",
                          fontSize: "0.7rem",
                          fontWeight: 600,
                          whiteSpace: "nowrap",
                        }}
                      >
                        {style.label}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {submitError && (
            <div className="alert alert-danger mb-0 py-0" role="alert" style={{ fontSize: "0.8rem" }}>
              {submitError}
            </div>
          )}
        </form>
      </div>

      {/* ─── 7 RENDER: FOOTER ───────────────────────────────────────────────────── */}
      {/* Footer */}
      <div className="app-footer-padding app-form-footer app-standard-footer ui-form-footer-shell">
        <Footer_Actions
          start={
            <>
              <Button_Toolbar icon={CheckIcon} label={isSubmitting ? "Saving..." : appointment ? "Save" : "Book"} type="submit" form="schedule-form" className="btn-outline-secondary" title={appointment ? "Save changes" : "Book appointment"} disabled={isSubmitting} />
              {appointment?.id && onSendReminder && (
                <Button_Toolbar
                  icon={EnvelopeIcon}
                  label="Email"
                  onClick={onSendReminder}
                  className="btn-outline-secondary"
                  title="Send reminder or notification email to attendees"
                />
              )}
              {appointment?.id && onDelete && <Button_Toolbar icon={TrashIcon} label="Delete" onClick={onDelete} className="btn-outline-danger" title="Delete appointment" />}
              <Button_Toolbar icon={XMarkIcon} label="Cancel" onClick={onCancel} className="btn-outline-secondary" title="Cancel" />
            </>
          }
        />
      </div>

      {showClientCreateModal && (
        <Modal_Client_Create
          isOpen={showClientCreateModal}
          onClose={() => setShowClientCreateModal(false)}
          onSubmit={handleClientCreated}
          error={clientCreateError}
          initialName={clientSearchPrefill}
        />
      )}

      {showServiceCreateModal && (
        <Modal_Service_Form
          isOpen={showServiceCreateModal}
          onClose={() => setShowServiceCreateModal(false)}
          onSubmit={handleServiceCreated}
          initialName={serviceSearchPrefill}
        />
      )}

      {showEmployeeCreateModal && (
        <Modal_Employee_Form
          isOpen={showEmployeeCreateModal}
          onClose={() => setShowEmployeeCreateModal(false)}
          onSubmit={handleEmployeeCreated}
          employees={employees}
          initialName={employeeSearchPrefill}
        />
      )}
    </div>
  );
}
