// Typed thin REST client for the Katha3D Animation Studio backend.

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(path, { ...options, headers });
  const contentType = resp.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await resp.json() : await resp.text();
  if (!resp.ok) {
    const err = new Error(
      (data && (data.message || data.detail)) || `Request failed (${resp.status})`
    );
    err.status = resp.status;
    err.payload = data;
    throw err;
  }
  return data;
}

export const api = {
  health: () => request("/api/health"),
  getSettings: () => request("/api/settings"),
  updateSettings: (payload) =>
    request("/api/settings", { method: "PUT", body: JSON.stringify(payload) }),
  testConnection: (provider) =>
    request("/api/settings/test", { method: "POST", body: JSON.stringify({ provider }) }),

  listCharacters: () => request("/api/characters"),
  createCharacter: (payload) =>
    request("/api/characters", { method: "POST", body: JSON.stringify(payload) }),
  updateCharacter: (id, payload) =>
    request(`/api/characters/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteCharacter: (id) =>
    request(`/api/characters/${id}`, { method: "DELETE" }),
  uploadCharacterRef: (id, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`/api/characters/${id}/reference-image`, { method: "POST", body: form });
  },
  generateCharacterRef: (id) =>
    request(`/api/characters/${id}/generate-image`, { method: "POST" }),

  listProjects: () => request("/api/projects"),
  createProject: (payload) =>
    request("/api/projects", { method: "POST", body: JSON.stringify(payload) }),
  getProject: (id) => request(`/api/projects/${id}`),
  updateProject: (id, payload) =>
    request(`/api/projects/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteProject: (id) => request(`/api/projects/${id}`, { method: "DELETE" }),

  updateScene: (id, payload) =>
    request(`/api/scenes/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  retryScene: (projectId, sceneId, target = "video") =>
    request(`/api/projects/${projectId}/scenes/${sceneId}/retry`, {
      method: "POST",
      body: JSON.stringify({ target }),
    }),

  runPreproduce: (id, allowTemplateDraft = true) =>
    request(`/api/projects/${id}/preproduce`, {
      method: "POST",
      body: JSON.stringify({ allow_template_draft: allowTemplateDraft }),
    }),
  runRender: (id, options = {}) =>
    request(`/api/projects/${id}/render`, {
      method: "POST",
      body: JSON.stringify(options),
    }),
  getJob: (jobId) => request(`/api/jobs/${jobId}`),
  listJobs: (projectId) => request(`/api/projects/${projectId}/jobs`),
};
