import React, { useCallback, useEffect, useMemo, useState } from "react";
import { InputText } from "../../../../../Shared/components/Inputs";
import { paymentTerminalsAPI } from "../../../services/api";
import Dropdown_Custom from "../dropdowns/Dropdown_Custom";

const responseData = (response) => response?.data ?? response;
const optionKey = (providerId, deviceId) => `${providerId}:${deviceId}`;

export default function Panel_PaymentTerminals() {
  const [catalog, setCatalog] = useState([]);
  const [configs, setConfigs] = useState([]);
  const [selectedKey, setSelectedKey] = useState("");
  const [label, setLabel] = useState("");
  const [environment, setEnvironment] = useState("test");
  const [configuration, setConfiguration] = useState({});
  const [editingConfigId, setEditingConfigId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const selectedDevice = useMemo(
    () => catalog.find((item) => optionKey(item.provider_id, item.device_id) === selectedKey) || null,
    [catalog, selectedKey]
  );
  const editingConfig = configs.find((item) => item.id === editingConfigId) || null;

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [catalogResponse, configResponse] = await Promise.all([
        paymentTerminalsAPI.getCatalog(),
        paymentTerminalsAPI.listConfigs(),
      ]);
      const nextCatalog = responseData(catalogResponse);
      const nextConfigs = responseData(configResponse);
      setCatalog(Array.isArray(nextCatalog) ? nextCatalog : []);
      setConfigs(Array.isArray(nextConfigs) ? nextConfigs : []);
    } catch (requestError) {
      const status = requestError?.response?.status;
      setError(
        requestError?.response?.data?.detail ||
          (status === 404
            ? "POS terminal settings are not available on this server yet. Deploy the staff-api terminal routes, then reload this page."
            : "Unable to load payment terminal options.")
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (selectedKey) return;
    const powertranzDevice = catalog.find(
      (item) => item.provider_id === "powertranz" && item.device_id === "amp_pos"
    );
    if (!powertranzDevice) return;
    const powertranzConfig = configs.find(
      (item) => item.provider_id === "powertranz" && item.device_id === "amp_pos"
    );
    setSelectedKey(optionKey(powertranzDevice.provider_id, powertranzDevice.device_id));
    setLabel(powertranzConfig?.label || powertranzDevice.label);
    setEnvironment(powertranzConfig?.environment || "test");
    setEditingConfigId(powertranzConfig?.id || null);
  }, [catalog, configs, selectedKey]);

  const resetForm = () => {
    setSelectedKey("");
    setLabel("");
    setEnvironment("test");
    setConfiguration({});
    setEditingConfigId(null);
  };

  const handleDeviceChange = (event) => {
    const nextKey = event.target.value;
    const device = catalog.find((item) => optionKey(item.provider_id, item.device_id) === nextKey);
    setSelectedKey(nextKey);
    setLabel(device?.label || "");
    setEnvironment("test");
    setConfiguration({});
    setEditingConfigId(null);
    setError("");
    setMessage("");
  };

  const handleEdit = (record) => {
    setSelectedKey(optionKey(record.provider_id, record.device_id));
    setLabel(record.label);
    setEnvironment(record.environment);
    setConfiguration({});
    setEditingConfigId(record.id);
    setError("");
    setMessage("");
  };

  const handleSave = async () => {
    if (!selectedDevice || !label.trim()) {
      setError("Choose a terminal type and enter a label.");
      return;
    }

    setSaving(true);
    setError("");
    setMessage("");
    const payload = {
      label: label.trim(),
      environment,
      configuration,
    };

    try {
      if (editingConfigId) {
        const response = await paymentTerminalsAPI.updateConfig(editingConfigId, payload);
        const updated = responseData(response);
        setConfigs((current) => current.map((item) => (item.id === editingConfigId ? updated : item)));
        setMessage("Configuration saved. Payment processing is not enabled for this connector yet.");
      } else {
        const response = await paymentTerminalsAPI.createConfig({
          ...payload,
          provider_id: selectedDevice.provider_id,
          device_id: selectedDevice.device_id,
        });
        setConfigs((current) => [...current, responseData(response)]);
        setMessage("Configuration saved securely. Payment processing is not enabled for this connector yet.");
      }
      resetForm();
    } catch (requestError) {
      setError(requestError?.response?.data?.detail || "Unable to save terminal configuration.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (record) => {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await paymentTerminalsAPI.deleteConfig(record.id);
      setConfigs((current) => current.filter((item) => item.id !== record.id));
      if (editingConfigId === record.id) resetForm();
      setMessage("Terminal configuration and its saved credentials were removed.");
    } catch (requestError) {
      setError(requestError?.response?.data?.detail || "Unable to remove terminal configuration.");
    } finally {
      setSaving(false);
    }
  };

  const deviceOptions = catalog.map((item) => ({
    value: optionKey(item.provider_id, item.device_id),
    label: `${item.label} · ${item.category}`,
    searchText: `${item.label} ${item.category} ${item.search_text || ""}`,
  }));

  return (
    <div className="border mt-3 p-2 rounded">
      <div className="fw-semibold mb-1 small">POS terminal configurations</div>
      <div className="alert alert-warning mb-2 py-1 small">
        Settings are saved per company and encrypted. The planned flow pairs this phone once with a supported terminal and uses it for one active checkout at a time. Bluetooth and payment processing remain disabled until the Powertranz/AMP terminal interface is verified.
      </div>

      {error && <div className="alert alert-danger mb-2 py-1 small">{error}</div>}
      {message && <div className="alert alert-success mb-2 py-1 small">{message}</div>}

      {loading ? (
        <div className="small text-muted">Loading terminal options…</div>
      ) : catalog.length === 0 ? (
        <div className="alert alert-info mb-0 py-1 small">
          {error || "No terminal options were returned by the staff API. Check that the backend terminal routes are deployed and that your account has payment settings access."}
          <button type="button" className="btn btn-link btn-sm ms-1 p-0" onClick={loadData}>
            Reload
          </button>
        </div>
      ) : (
        <>
          {configs.length > 0 && (
            <div className="mb-2">
              {configs.map((record) => {
                const device = catalog.find(
                  (item) => item.provider_id === record.provider_id && item.device_id === record.device_id
                );
                return (
                  <div key={record.id} className="align-items-center border-bottom d-flex flex-wrap gap-2 py-1">
                    <div className="flex-grow-1 small">
                      <div className="fw-semibold">{record.label}</div>
                      <div className="text-muted">
                        {device?.label || record.provider_id} · {record.environment.toUpperCase()} · configuration only
                      </div>
                    </div>
                    <button type="button" className="btn btn-outline-secondary btn-sm" onClick={() => handleEdit(record)} disabled={saving}>
                      Edit
                    </button>
                    <button type="button" className="btn btn-outline-danger btn-sm" onClick={() => handleDelete(record)} disabled={saving}>
                      Remove
                    </button>
                  </div>
                );
              })}
            </div>
          )}

          <div className="form-floating ui-form-floating-mb2">
            <Dropdown_Custom
              id="terminal_device_type"
              value={selectedKey}
              onChange={handleDeviceChange}
              options={deviceOptions}
              placeholder="Search device or category"
              className="ui-control-sm"
              openUpward
            />
            <label htmlFor="terminal_device_type">Provider / device / category</label>
          </div>

          {selectedDevice && (
            <>
              <div className="row ui-row-g2">
                <div className="col-md-6">
                  <div className="form-floating ui-form-floating-mb2">
                    <InputText
                      id="terminal_config_label"
                      className="form-control ui-control-sm"
                      value={label}
                      onChange={(event) => setLabel(event.target.value)}
                      placeholder="Register name"
                    />
                    <label htmlFor="terminal_config_label">Register / terminal label</label>
                  </div>
                </div>
                <div className="col-md-6">
                  <div className="form-floating ui-form-floating-mb2">
                    <Dropdown_Custom
                      id="terminal_config_environment"
                      value={environment}
                      onChange={(event) => setEnvironment(event.target.value)}
                      options={[
                        { value: "test", label: "Test / sandbox" },
                        { value: "live", label: "Live / production" },
                      ]}
                      className="ui-control-sm"
                    />
                    <label htmlFor="terminal_config_environment">Environment</label>
                  </div>
                </div>
                {selectedDevice.configuration_fields.map((field) => {
                  const alreadyConfigured = editingConfig?.configured_fields?.includes(field.key);
                  return (
                    <div className="col-md-6" key={field.key}>
                      <div className="form-floating ui-form-floating-mb2">
                        <InputText
                          id={`terminal_config_${field.key}`}
                          type={field.secret ? "password" : "text"}
                          className="form-control ui-control-sm"
                          value={configuration[field.key] || ""}
                          onChange={(event) =>
                            setConfiguration((current) => ({ ...current, [field.key]: event.target.value }))
                          }
                          placeholder={field.label}
                          autoComplete={field.secret ? "new-password" : "off"}
                        />
                        <label htmlFor={`terminal_config_${field.key}`}>{field.label}</label>
                        {alreadyConfigured && <div className="ui-small-muted">Saved already; leave blank to keep the stored value.</div>}
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="d-flex flex-wrap gap-2">
                <button type="button" className="btn btn-success btn-sm" onClick={handleSave} disabled={saving}>
                  {saving ? "Saving…" : editingConfigId ? "Update configuration" : "Save configuration"}
                </button>
                {editingConfigId && (
                  <button type="button" className="btn btn-outline-secondary btn-sm" onClick={resetForm} disabled={saving}>
                    Cancel edit
                  </button>
                )}
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
