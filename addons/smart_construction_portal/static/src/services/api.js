(function () {
  "use strict";

  const root = (window.scPortal = window.scPortal || {});

  function pageToken() {
    try {
      const params = new URLSearchParams(window.location.search || "");
      return params.get("st") || "";
    } catch (_e) {
      return "";
    }
  }

  function withToken(url) {
    const token = pageToken();
    if (!token) {
      return url;
    }
    const sep = url.includes("?") ? "&" : "?";
    return `${url}${sep}st=${encodeURIComponent(token)}`;
  }

  function jsonRequest(url, payload) {
    return fetch(withToken(url), {
      method: "POST",
      credentials: "same-origin",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload || {}),
    }).then((res) => res.json());
  }

  function getJson(url) {
    return fetch(withToken(url), {credentials: "same-origin"}).then((res) => res.json());
  }

  function intent(intentName, params) {
    return jsonRequest("/api/v1/intent", {
      intent: intentName,
      params: params || {},
    });
  }

  function listProjects() {
    return intent("api.data", {
      op: "list",
      model: "project.project",
      fields: ["id", "name", "lifecycle_state"],
      order: "id desc",
      limit: 200,
    });
  }

  function getProjectCapabilities(projectId) {
    return intent("project.capabilities", {project_id: projectId});
  }

  function getPortalContract(route) {
    const encoded = encodeURIComponent(route || "/portal/lifecycle");
    return getJson(`/api/portal/contract?route=${encoded}`);
  }

  function getCapabilityMatrix() {
    return intent("capability.matrix", {});
  }

  function getPortalDashboard() {
    return intent("portal.dashboard", {});
  }

  function getPortalExecuteButton(params) {
    return intent("portal.action.contract", params || {});
  }

  function executePortalButton(payload) {
    return jsonRequest("/api/portal/execute_button", payload);
  }

  root.api = {
    intent,
    listProjects,
    getProjectCapabilities,
    getPortalContract,
    getCapabilityMatrix,
    getPortalDashboard,
    getPortalExecuteButton,
    executePortalButton,
  };
})();
