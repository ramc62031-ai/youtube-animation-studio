import { api } from "/src/api.js";

const state = {
  view: "projects",
  health: null,
  settings: null,
  characters: [],
  projects: [],
  activeProject: null,
  activeJob: null,
  pollTimer: null,
};

const els = {
  workspace: document.getElementById("workspaceContent"),
  topbarTitle: document.getElementById("topbarTitle"),
  topbarMeta: document.getElementById("topbarMeta"),
  btnQuickNew: document.getElementById("btnQuickNewProject"),
  btnPreproduce: document.getElementById("btnRunPreproduce"),
  btnGenerate: document.getElementById("btnGenerateVideo"),
  banner: document.getElementById("missingKeyBanner"),
  bannerDetail: document.getElementById("missingKeyBannerDetail"),
  btnBannerConfig: document.getElementById("btnBannerConfigure"),
  settingsDot: document.getElementById("settingsAlertDot"),
  railVideo: document.getElementById("railVideoStatus"),
  railLlm: document.getElementById("railLlmStatus"),
  railFfmpeg: document.getElementById("railFfmpegStatus"),
  toastStack: document.getElementById("toastStack"),
  modalBackdrop: document.getElementById("modalBackdrop"),
  modalPanel: document.getElementById("modalPanel"),
};

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function toast(message, kind = "info") {
  const node = document.createElement("div");
  node.className = `toast ${kind}`;
  node.textContent = message;
  els.toastStack.appendChild(node);
  setTimeout(() => node.remove(), 4800);
}

function openModal(html) {
  els.modalPanel.innerHTML = html;
  els.modalBackdrop.classList.remove("hidden");
}

function closeModal() {
  els.modalBackdrop.classList.add("hidden");
  els.modalPanel.innerHTML = "";
}

els.modalBackdrop.addEventListener("click", (e) => {
  if (e.target === els.modalBackdrop) closeModal();
});

function statusBadge(status) {
  const s = String(status || "pending").toLowerCase();
  if (["completed", "pass", "ready_to_render"].includes(s)) return `<span class="badge badge-green">${esc(s)}</span>`;
  if (["running", "planning", "rendering"].includes(s)) return `<span class="badge badge-teal">${esc(s)}</span>`;
  if (["failed", "blocked", "blocked_missing_key", "needs_api_key", "fail"].includes(s)) return `<span class="badge badge-coral">${esc(s)}</span>`;
  if (["warn", "verified_with_warnings", "template_draft"].includes(s)) return `<span class="badge badge-amber">${esc(s)}</span>`;
  return `<span class="badge">${esc(s)}</span>`;
}

function updateRailAndHeader() {
  const r = state.settings?.readiness;
  if (r) {
    els.railVideo.textContent = r.video_ready ? "READY" : "KEY MISSING";
    els.railVideo.className = `status-value ${r.video_ready ? "status-ok" : "status-err"}`;
    els.railLlm.textContent = r.llm_ready ? "LIVE" : "DRAFT ONLY";
    els.railLlm.className = `status-value ${r.llm_ready ? "status-ok" : "status-warn"}`;
    els.settingsDot.classList.toggle("visible", !r.video_ready);
    els.banner.classList.toggle("hidden", r.video_ready);
    if (!r.video_ready) {
      els.bannerDetail.textContent =
        `Active provider (${r.active_video_provider}) needs ${r.active_video_required_key}. No fake clips are ever generated — open API Settings to connect a real video API.`;
    }
  }
  if (state.health) {
    const ok = state.health.ffmpeg_available && state.health.ffprobe_available;
    els.railFfmpeg.textContent = ok ? "READY" : "MISSING";
    els.railFfmpeg.className = `status-value ${ok ? "status-ok" : "status-err"}`;
  }

  const p = state.activeProject;
  const viewTitles = {
    projects: "Studio Projects",
    story: "Story & Script",
    characters: "Character Library",
    storyboard: "Storyboard & Render",
    preview: "Preview & Export",
    settings: "API Settings & Key Vault",
  };
  els.topbarTitle.textContent = p && state.view !== "projects" && state.view !== "settings" && state.view !== "characters"
    ? p.title
    : viewTitles[state.view];

  if (p) {
    const ratio = p.video_format === "shorts" ? "9:16 Short" : "16:9 Long";
    const mode = p.generation_mode === "live_llm"
      ? `<span class="badge badge-teal">LIVE LLM</span>`
      : p.generation_mode === "template_draft"
      ? `<span class="badge badge-amber">TEMPLATE DRAFT</span>`
      : "";
    els.topbarMeta.innerHTML = `<span class="badge">${esc(ratio)}</span> <span class="badge">${esc(p.target_duration)}s</span> <span class="badge">${esc(p.language.toUpperCase())}</span> ${statusBadge(p.status)} ${mode}`;
    els.btnPreproduce.disabled = false;
    els.btnGenerate.disabled = !(p.scenes && p.scenes.length > 0);
  } else {
    els.topbarMeta.textContent = "Create or select a Hindi 3D animated YouTube project.";
    els.btnPreproduce.disabled = true;
    els.btnGenerate.disabled = true;
  }

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === state.view);
  });
}

async function refreshCore() {
  const [health, settings, charsRes, projRes] = await Promise.all([
    api.health(),
    api.getSettings(),
    api.listCharacters(),
    api.listProjects(),
  ]);
  state.health = health;
  state.settings = settings;
  state.characters = charsRes.characters;
  state.projects = projRes.projects;

  if (state.activeProject) {
    const stillExists = state.projects.find((p) => p.id === state.activeProject.id);
    if (stillExists) {
      const full = await api.getProject(stillExists.id);
      state.activeProject = full.project;
      state.activeJob = full.project.latest_job || null;
    } else {
      state.activeProject = null;
      state.activeJob = null;
    }
  } else if (state.projects.length > 0) {
    const full = await api.getProject(state.projects[0].id);
    state.activeProject = full.project;
    state.activeJob = full.project.latest_job || null;
  }
  updateRailAndHeader();
}

function startPollingJob(jobId) {
  stopPolling();
  state.pollTimer = setInterval(async () => {
    try {
      const res = await api.getJob(jobId);
      state.activeJob = res.job;
      if (state.activeProject) {
        const pRes = await api.getProject(state.activeProject.id);
        state.activeProject = pRes.project;
      }
      updateRailAndHeader();
      if (state.view === "storyboard" || state.view === "story" || state.view === "preview") {
        renderCurrentView();
      }
      if (["completed", "failed", "blocked_missing_key"].includes(res.job.status)) {
        stopPolling();
        if (res.job.status === "completed") {
          toast("Agent pipeline completed.", "success");
        } else {
          toast(res.job.error_message || "Pipeline stopped with an error.", "error");
        }
        await refreshCore();
        renderCurrentView();
      }
    } catch (err) {
      stopPolling();
    }
  }, 1800);
}

function stopPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function setView(view) {
  state.view = view;
  updateRailAndHeader();
  renderCurrentView();
}

function renderCurrentView() {
  switch (state.view) {
    case "projects": return renderProjectsView();
    case "story": return renderStoryView();
    case "characters": return renderCharactersView();
    case "storyboard": return renderStoryboardView();
    case "preview": return renderPreviewView();
    case "settings": return renderSettingsView();
  }
}

// ---------------- View 1: Projects ----------------
function renderProjectsView() {
  const cards = state.projects.length
    ? `<div class="grid-3">${state.projects.map((p) => {
        const isActive = state.activeProject && state.activeProject.id === p.id;
        return `
          <article class="project-card ${isActive ? "active" : ""}" data-select-project="${esc(p.id)}">
            <div class="card-meta-row">
              <span class="badge">${p.video_format === "shorts" ? "9:16 SHORT" : "16:9 LONG"}</span>
              ${statusBadge(p.status)}
            </div>
            <h3 class="project-title">${esc(p.title)}</h3>
            <p class="project-idea">${esc(p.story_idea)}</p>
            <div class="card-meta-row muted">
              <span>${p.scene_count || 0} scenes · ${p.target_duration}s</span>
              <span>${p.clips_completed || 0}/${p.scene_count || 0} clips</span>
            </div>
            <div class="card-meta-row">
              <button class="btn btn-secondary btn-sm" data-open-project="${esc(p.id)}" type="button">Open Studio</button>
              <button class="btn btn-ghost btn-sm" data-delete-project="${esc(p.id)}" type="button">Delete</button>
            </div>
          </article>
        `;
      }).join("")}</div>`
    : `<div class="panel empty-state">
         <h3>Start your first 3D animated YouTube story</h3>
         <p>Enter a simple story idea in Hindi or English, pick YouTube Shorts (9:16) or Long Video (16:9), and let the 9-agent production team build your script, character bible, shot plan, voiceover, and real MP4 render.</p>
         <button class="btn btn-primary" id="btnEmptyCreate" type="button">Create New Video Project</button>
       </div>`;

  els.workspace.innerHTML = `
    <div class="stack">
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">New Video Project</h2>
          <span class="badge badge-amber">Hindi Default · Pixar-Inspired 3D</span>
        </div>
        <form id="inlineCreateForm" class="form-grid">
          <div class="form-field full">
            <label for="newStoryIdea">Story Idea</label>
            <textarea id="newStoryIdea" name="story_idea" required placeholder="Example: आरव और उसका छोटा रोबोट चीकू एक टूटी हुई पुरानी पतंग को उड़ने वाली सौर-पतंग में बदल देते हैं और पूरे मोहल्ले की मदद करते हैं।"></textarea>
          </div>
          <div class="form-field">
            <label for="newTitle">Project Title (Optional)</label>
            <input id="newTitle" type="text" placeholder="Auto-generated if left blank" />
          </div>
          <div class="form-field">
            <label for="newTone">Tone &amp; Mood</label>
            <select id="newTone">
              <option value="heartwarming adventure">Heartwarming Adventure</option>
              <option value="funny playful comedy">Funny Playful Comedy</option>
              <option value="magical moral story">Magical Moral Story</option>
              <option value="curious science mystery">Curious Science Mystery</option>
            </select>
          </div>
          <div class="form-field">
            <label>Format</label>
            <div class="format-picker">
              <div class="format-option selected" data-format="shorts" id="optShorts">
                <div class="ratio-frame v"></div>
                <div><strong>YouTube Shorts</strong><div class="muted">9:16 · 1080×1920</div></div>
              </div>
              <div class="format-option" data-format="long" id="optLong">
                <div class="ratio-frame h"></div>
                <div><strong>Long Video</strong><div class="muted">16:9 · 1920×1080</div></div>
              </div>
            </div>
          </div>
          <div class="form-field">
            <label for="newDuration">Video Duration (seconds)</label>
            <div class="duration-chips" id="durationChips"></div>
            <input id="newDuration" type="number" min="15" max="600" value="30" />
          </div>
          <div class="form-field full">
            <label>Cast Characters (for cross-scene visual consistency)</label>
            <div class="char-selector-grid" id="castSelector">
              ${state.characters.map((ch, idx) => `
                <button type="button" class="char-pill ${idx < 2 ? "selected" : ""}" data-char-id="${esc(ch.id)}">
                  <span class="char-dot" style="background:${esc(ch.accent_color || "#E8A035")}"></span>
                  <span>${esc(ch.name)}</span>
                </button>
              `).join("")}
            </div>
          </div>
          <div class="form-field full" style="flex-direction:row; align-items:center; justify-content:space-between; margin-top:4px;">
            <span class="muted">Pre-production uses ${state.settings?.readiness?.llm_ready ? "your LIVE LLM API" : "an explicitly labeled offline draft template until GEMINI_API_KEY/OPENAI_API_KEY is added"}.</span>
            <button class="btn btn-primary" type="submit">Create &amp; Run Story Agents</button>
          </div>
        </form>
      </div>
      <section class="stack">
        <div class="panel-header" style="margin-bottom:0;">
          <h2 class="panel-title">Saved Projects (${state.projects.length})</h2>
        </div>
        ${cards}
      </section>
    </div>
  `;

  let selectedFormat = "shorts";
  const durInput = document.getElementById("newDuration");
  const chipsEl = document.getElementById("durationChips");

  function renderDurationChips() {
    const presets = selectedFormat === "shorts" ? [15, 30, 45, 60] : [60, 120, 180, 300];
    chipsEl.innerHTML = presets.map((s) => `<button type="button" class="chip ${Number(durInput.value) === s ? "selected" : ""}" data-dur="${s}">${s >= 60 ? `${s/60}m` : `${s}s`}</button>`).join("");
    chipsEl.querySelectorAll(".chip").forEach((b) => {
      b.addEventListener("click", () => {
        durInput.value = b.dataset.dur;
        renderDurationChips();
      });
    });
  }
  renderDurationChips();

  els.workspace.querySelectorAll(".format-option").forEach((opt) => {
    opt.addEventListener("click", () => {
      selectedFormat = opt.dataset.format;
      els.workspace.querySelectorAll(".format-option").forEach((o) => o.classList.toggle("selected", o === opt));
      durInput.value = selectedFormat === "shorts" ? 30 : 120;
      renderDurationChips();
    });
  });

  els.workspace.querySelectorAll(".char-pill").forEach((pill) => {
    pill.addEventListener("click", () => pill.classList.toggle("selected"));
  });

  document.getElementById("btnEmptyCreate")?.addEventListener("click", () => {
    document.getElementById("newStoryIdea")?.focus();
  });

  document.getElementById("inlineCreateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const idea = document.getElementById("newStoryIdea").value.trim();
    if (idea.length < 5) return toast("Please enter a story idea (at least 5 characters).", "error");
    const charIds = Array.from(els.workspace.querySelectorAll(".char-pill.selected")).map((el) => el.dataset.charId);
    try {
      const created = await api.createProject({
        title: document.getElementById("newTitle").value.trim() || null,
        story_idea: idea,
        video_format: selectedFormat,
        target_duration: Number(durInput.value) || (selectedFormat === "shorts" ? 30 : 120),
        language: "hi",
        tone: document.getElementById("newTone").value,
        character_ids: charIds,
      });
      state.activeProject = created.project;
      const pre = await api.runPreproduce(created.project.id, true);
      state.activeJob = pre.job;
      toast("Project created — running Story, Character, Script & YouTube agents.", "success");
      setView("storyboard");
      startPollingJob(pre.job.id);
    } catch (err) {
      toast(err.message, "error");
    }
  });

  els.workspace.querySelectorAll("[data-open-project]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const res = await api.getProject(btn.dataset.openProject);
      state.activeProject = res.project;
      state.activeJob = res.project.latest_job || null;
      setView(res.project.scenes?.length ? "storyboard" : "story");
    });
  });

  els.workspace.querySelectorAll("[data-delete-project]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm("Delete this project and its saved local files?")) return;
      await api.deleteProject(btn.dataset.deleteProject);
      toast("Project deleted.");
      await refreshCore();
      renderCurrentView();
    });
  });
}

// ---------------- View 2: Story, World Bible & YouTube Package ----------------
function renderStoryView() {
  const p = state.activeProject;
  if (!p) {
    els.workspace.innerHTML = `<div class="panel empty-state"><h3>No project selected</h3><p>Create or select a project to view its story, script, and YouTube publishing package.</p><button class="btn btn-primary" data-goto="projects">Go to Projects</button></div>`;
    els.workspace.querySelector("[data-goto]")?.addEventListener("click", () => setView("projects"));
    return;
  }
  const s = p.story || {};
  const yt = p.youtube || {};
  const world = p.world_bible || [];

  els.workspace.innerHTML = `
    <div class="stack">
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Story Writer Output</h2>
          <div style="display:flex;gap:8px;align-items:center;">
            ${s.source ? `<span class="badge ${s.source === "template_draft" ? "badge-amber" : "badge-teal"}">${esc(s.source)}</span>` : ""}
            <button class="btn btn-secondary btn-sm" id="btnRerunStory">Re-run Pre-Production</button>
          </div>
        </div>
        ${!s.synopsis ? `<p class="muted">Click "Run Story Agents" in the top bar to generate your Hindi story outline, character continuity bible, and timed scene script.</p>` : `
          <div class="stack" style="gap:12px;">
            <div><span class="muted">Hook</span><div class="scene-dialogue">${esc(s.hook)}</div></div>
            <div><span class="muted">Synopsis</span><p style="margin:4px 0;">${esc(s.synopsis)}</p></div>
            <div><span class="muted">Moral / Takeaway</span><p style="margin:4px 0;color:var(--accent-amber-bright);">${esc(s.moral)}</p></div>
            ${Array.isArray(s.outline) ? `<div class="grid-2">${s.outline.map((a) => `<div class="agent-tile"><strong class="agent-name">${esc(a.act)}</strong><div class="agent-desc">${esc(a.summary)}</div></div>`).join("")}</div>` : ""}
          </div>
        `}
      </div>

      <div class="grid-2">
        <div class="panel">
          <div class="panel-header"><h2 class="panel-title">World Bible (Locations &amp; Lighting)</h2></div>
          ${world.length ? `<div class="stack" style="gap:10px;">${world.map((loc) => `
            <div class="agent-tile">
              <strong class="agent-name">${esc(loc.name)}</strong>
              <p class="muted" style="margin:4px 0;">${esc(loc.description)}</p>
              <div class="scene-prompt-box">${esc(loc.master_prompt)}</div>
            </div>
          `).join("")}</div>` : `<p class="muted">No locations planned yet.</p>`}
        </div>

        <div class="panel">
          <div class="panel-header"><h2 class="panel-title">YouTube Publishing Package</h2></div>
          ${!yt.titles ? `<p class="muted">Prepared automatically by the YouTube Publishing Agent.</p>` : `
            <div class="stack" style="gap:10px;">
              <div><span class="muted">Title Options</span>
                <ul style="margin:6px 0 0 18px;padding:0;">${(yt.titles || []).map((t) => `<li style="margin:4px 0;">${esc(t)}</li>`).join("")}</ul>
              </div>
              <div><span class="muted">Description</span><div class="scene-dialogue" style="white-space:pre-line;">${esc(yt.description)}</div></div>
              <div><span class="muted">Keywords &amp; Hashtags</span>
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
                  ${(yt.hashtags || []).map((h) => `<span class="badge badge-teal">${esc(h)}</span>`).join("")}
                  ${(yt.keywords || []).map((k) => `<span class="badge">${esc(k)}</span>`).join("")}
                </div>
              </div>
              <div><span class="muted">Thumbnail Concept Prompt</span><div class="scene-prompt-box">${esc(yt.thumbnail_prompt)}</div></div>
              <div><span class="muted">Compliance Reminder</span><p class="muted" style="margin:4px 0;">${esc(yt.ai_disclosure_note)}</p></div>
            </div>
          `}
        </div>
      </div>
    </div>
  `;
  document.getElementById("btnRerunStory")?.addEventListener("click", handleRunPreproduce);
}

// ---------------- View 3: Character Library ----------------
function renderCharactersView() {
  const canGenImg = Boolean(state.settings?.keys?.OPENAI_API_KEY?.configured);
  els.workspace.innerHTML = `
    <div class="stack">
      <div class="panel-header" style="margin-bottom:0;">
        <div>
          <h2 class="panel-title" style="font-size:17px;">Reusable Character Library (${state.characters.length})</h2>
          <span class="muted">Upload PNG/JPG reference sheets so Gemini Omni / Runway / Replicate lock character appearance across every shot.</span>
        </div>
        <button class="btn btn-primary" id="btnNewCharacter">+ New Character</button>
      </div>
      <div class="grid-3">
        ${state.characters.map((ch) => {
          const initial = (ch.name || "?").trim().charAt(0).toUpperCase();
          const imgHtml = ch.has_reference_image
            ? `<img src="/api/characters/${esc(ch.id)}/reference-image?t=${Date.now()}" alt="${esc(ch.name)} reference" /><span class="char-portrait-label">REF LOCKED</span>`
            : `<div class="char-monogram" style="background:${esc(ch.accent_color || "#E8A035")}">${esc(initial)}</div><span class="char-portrait-label">NO REF IMAGE</span>`;
          return `
            <article class="char-card">
              <div class="char-portrait">${imgHtml}</div>
              <div class="char-body">
                <div class="card-meta-row">
                  <strong>${esc(ch.name)}</strong>
                  <span class="badge">${esc(ch.age_category || "character")}</span>
                </div>
                <div class="muted">${esc(ch.role)} · Voice: <span class="mono">${esc(ch.tts_voice)}</span></div>
                <div class="scene-prompt-box">${esc(ch.master_prompt)}</div>
                <div class="card-meta-row" style="margin-top:auto;padding-top:6px;">
                  <label class="btn btn-secondary btn-sm" style="cursor:pointer;">
                    Upload Ref
                    <input type="file" accept="image/png,image/jpeg,image/webp" hidden data-upload-ref="${esc(ch.id)}" />
                  </label>
                  <button class="btn btn-ghost btn-sm" data-gen-ref="${esc(ch.id)}" ${canGenImg ? "" : 'title="Requires OPENAI_API_KEY"'} type="button">AI Sheet</button>
                  <button class="btn btn-ghost btn-sm" data-edit-char="${esc(ch.id)}" type="button">Edit</button>
                </div>
              </div>
            </article>
          `;
        }).join("")}
      </div>
    </div>
  `;

  document.getElementById("btnNewCharacter").addEventListener("click", () => openCharacterModal(null));
  els.workspace.querySelectorAll("[data-edit-char]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ch = state.characters.find((c) => c.id === btn.dataset.editChar);
      openCharacterModal(ch);
    });
  });
  els.workspace.querySelectorAll("[data-upload-ref]").forEach((inp) => {
    inp.addEventListener("change", async () => {
      const file = inp.files?.[0];
      if (!file) return;
      try {
        await api.uploadCharacterRef(inp.dataset.uploadRef, file);
        toast("Reference image saved for character continuity.", "success");
        await refreshCore();
        renderCharactersView();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
  els.workspace.querySelectorAll("[data-gen-ref]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        toast("Generating character reference sheet via OpenAI Images…");
        await api.generateCharacterRef(btn.dataset.genRef);
        toast("Reference sheet generated and saved.", "success");
        await refreshCore();
        renderCharactersView();
      } catch (err) {
        toast(err.message, "error");
        if (err.status === 428) setView("settings");
      }
    });
  });
}

function openCharacterModal(ch) {
  openModal(`
    <div class="panel-header">
      <h2 class="panel-title">${ch ? `Edit ${esc(ch.name)}` : "Create Original Character"}</h2>
      <button class="btn btn-ghost btn-sm" id="btnCloseModal">Close</button>
    </div>
    <form id="charForm" class="form-grid">
      <div class="form-field"><label>Name</label><input id="chName" required value="${esc(ch?.name || "")}" /></div>
      <div class="form-field"><label>Role</label><input id="chRole" value="${esc(ch?.role || "")}" placeholder="e.g. Curious Explorer" /></div>
      <div class="form-field"><label>Age Category</label><input id="chAge" value="${esc(ch?.age_category || "child")}" /></div>
      <div class="form-field"><label>Hindi TTS Voice</label>
        <select id="chVoice">
          <option value="hi-IN-MadhurNeural" ${ch?.tts_voice === "hi-IN-MadhurNeural" ? "selected" : ""}>hi-IN-MadhurNeural (Male Hindi)</option>
          <option value="hi-IN-SwaraNeural" ${ch?.tts_voice === "hi-IN-SwaraNeural" ? "selected" : ""}>hi-IN-SwaraNeural (Female Hindi)</option>
          <option value="coral" ${ch?.tts_voice === "coral" ? "selected" : ""}>coral (OpenAI TTS)</option>
          <option value="sage" ${ch?.tts_voice === "sage" ? "selected" : ""}>sage (OpenAI TTS)</option>
        </select>
      </div>
      <div class="form-field full"><label>Appearance</label><textarea id="chAppearance">${esc(ch?.appearance || "")}</textarea></div>
      <div class="form-field full"><label>Outfit &amp; Props</label><input id="chOutfit" value="${esc(ch?.outfit || "")}" /></div>
      <div class="form-field full"><label>Master Character Prompt (reused in every shot)</label><textarea id="chPrompt">${esc(ch?.master_prompt || "")}</textarea></div>
      <div class="form-field full"><label>Negative Continuity Prompt</label><textarea id="chNeg">${esc(ch?.negative_prompt || "")}</textarea></div>
      <div class="form-field full" style="flex-direction:row;justify-content:flex-end;gap:10px;">
        <button type="button" class="btn btn-ghost" id="btnCancelChar">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Character</button>
      </div>
    </form>
  `);
  document.getElementById("btnCloseModal").onclick = closeModal;
  document.getElementById("btnCancelChar").onclick = closeModal;
  document.getElementById("charForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("chName").value.trim(),
      role: document.getElementById("chRole").value.trim(),
      age_category: document.getElementById("chAge").value.trim(),
      tts_voice: document.getElementById("chVoice").value,
      appearance: document.getElementById("chAppearance").value.trim(),
      outfit: document.getElementById("chOutfit").value.trim(),
      master_prompt: document.getElementById("chPrompt").value.trim(),
      negative_prompt: document.getElementById("chNeg").value.trim(),
    };
    try {
      if (ch) await api.updateCharacter(ch.id, payload);
      else await api.createCharacter(payload);
      closeModal();
      toast("Character saved.", "success");
      await refreshCore();
      renderCharactersView();
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

// ---------------- View 4: Storyboard, 9-Agent Progress & Render ----------------
function renderStoryboardView() {
  const p = state.activeProject;
  if (!p) {
    els.workspace.innerHTML = `<div class="panel empty-state"><h3>No project selected</h3><p>Create a project first to see the 9-agent pipeline and scene-by-scene storyboard.</p><button class="btn btn-primary" data-goto="projects">Go to Projects</button></div>`;
    els.workspace.querySelector("[data-goto]")?.addEventListener("click", () => setView("projects"));
    return;
  }

  const job = state.activeJob;
  const agents = state.health?.agents || [];
  const scenes = p.scenes || [];
  const agentStates = job?.agent_states || {};
  const pct = job?.progress ?? 0;

  els.workspace.innerHTML = `
    <div class="stack">
      <!-- Live 9-Agent Orchestrator & Render Progress -->
      <div class="panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">Autonomous 9-Agent Pipeline &amp; Render Progress</h2>
            <span class="muted">${job ? esc(job.current_message || job.status) : "Ready to run Story & Script agents or real Video Generation."}</span>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            ${job ? statusBadge(job.status) : ""}
            <span class="mono">${pct}%</span>
          </div>
        </div>
        <div class="progress-track" style="margin-bottom:14px;">
          <div class="progress-fill" style="width:${pct}%"></div>
        </div>
        <div class="agent-grid">
          ${agents.map((ag) => {
            const st = agentStates[ag.id] || { status: "idle" };
            return `
              <div class="agent-tile">
                <div class="agent-tile-head">
                  <span class="agent-name">${ag.order}. ${esc(ag.name)}</span>
                  ${statusBadge(st.status)}
                </div>
                <div class="agent-desc">${esc(st.error || ag.description)}</div>
              </div>
            `;
          }).join("")}
        </div>
        ${job?.events?.length ? `
          <hr class="divider" />
          <div class="event-log" id="eventLog">
            ${job.events.map((ev) => `<div class="log-line ${esc(ev.level)}">[${esc(ev.agent_id || "studio")}] ${esc(ev.message)}</div>`).join("")}
          </div>
        ` : ""}
      </div>

      <!-- Scene-by-Scene Preview -->
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Scene-by-Scene Preview (${scenes.length} shots)</h2>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-secondary btn-sm" id="btnSbPreprod">Run Story Agents</button>
            <button class="btn btn-primary btn-sm" id="btnSbRender" ${scenes.length ? "" : "disabled"}>Generate Real Video</button>
          </div>
        </div>
        ${!scenes.length ? `<div class="empty-state"><h3>No scenes planned yet</h3><p>Click "Run Story Agents" to generate your Hindi story, character bible, and timed scene shots.</p></div>` : `
          <div class="stack" style="gap:12px;">
            ${scenes.map((sc) => `
              <article class="scene-card">
                <div class="scene-preview-box">
                  ${sc.has_video_clip
                    ? `<video controls preload="metadata" src="/api/scenes/${esc(sc.id)}/clip"></video><span class="badge badge-green">${esc(sc.video_provider || "real clip")}</span>`
                    : `<div><strong>Shot ${sc.scene_number}</strong><div class="muted">${sc.duration_sec}s · ${esc(sc.framing)}</div>${statusBadge(sc.video_status)}${sc.video_error ? `<div style="color:var(--accent-coral);font-size:11px;margin-top:4px;">${esc(sc.video_error).slice(0,110)}</div>` : ""}</div>`
                  }
                  ${sc.has_voice_audio ? `<audio controls preload="none" style="width:100%;height:30px;" src="/api/scenes/${esc(sc.id)}/voice"></audio>` : ""}
                </div>
                <div>
                  <div class="card-meta-row">
                    <strong>Scene ${sc.scene_number}: ${esc(sc.title)}</strong>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <span class="badge">${esc(sc.location || "Location")}</span>
                      <span class="badge">${esc(sc.camera_movement)}</span>
                      <span class="badge">${esc(sc.music_mood)}</span>
                    </div>
                  </div>
                  <div class="scene-dialogue">
                    <span class="muted">${esc(sc.speaker)}:</span> ${esc(sc.dialogue_hi || sc.narration_hi || "(Visual action only)")}
                  </div>
                  <div class="scene-prompt-box">${esc(sc.video_prompt)}</div>
                  <div class="card-meta-row" style="margin-top:10px;">
                    <span class="muted">SFX: ${esc(sc.sfx_cue || "none")}</span>
                    <div style="display:flex;gap:6px;">
                      <button class="btn btn-ghost btn-sm" data-edit-scene="${esc(sc.id)}">Edit Shot</button>
                      <button class="btn btn-secondary btn-sm" data-retry-scene="${esc(sc.id)}">Retry Clip</button>
                    </div>
                  </div>
                </div>
              </article>
            `).join("")}
          </div>
        `}
      </div>
    </div>
  `;

  const logEl = document.getElementById("eventLog");
  if (logEl) logEl.scrollTop = logEl.scrollHeight;

  document.getElementById("btnSbPreprod")?.addEventListener("click", handleRunPreproduce);
  document.getElementById("btnSbRender")?.addEventListener("click", handleStartRender);
  els.workspace.querySelectorAll("[data-edit-scene]").forEach((b) => {
    b.addEventListener("click", () => {
      const sc = scenes.find((x) => x.id === b.dataset.editScene);
      openSceneModal(sc);
    });
  });
  els.workspace.querySelectorAll("[data-retry-scene]").forEach((b) => {
    b.addEventListener("click", async () => {
      try {
        const res = await api.retryScene(p.id, b.dataset.retryScene, "both");
        state.activeJob = res.job;
        toast("Retrying scene clip & Hindi voiceover…");
        startPollingJob(res.job.id);
      } catch (err) {
        toast(err.message, "error");
        if (err.status === 428) setView("settings");
      }
    });
  });
}

function openSceneModal(sc) {
  openModal(`
    <div class="panel-header">
      <h2 class="panel-title">Edit Scene ${sc.scene_number}: ${esc(sc.title)}</h2>
      <button class="btn btn-ghost btn-sm" id="btnCloseSc">Close</button>
    </div>
    <form id="scForm" class="form-grid">
      <div class="form-field"><label>Title</label><input id="scTitle" value="${esc(sc.title)}" /></div>
      <div class="form-field"><label>Duration (sec)</label><input id="scDur" type="number" step="0.5" min="3" max="15" value="${esc(sc.duration_sec)}" /></div>
      <div class="form-field"><label>Speaker</label><input id="scSpeaker" value="${esc(sc.speaker)}" /></div>
      <div class="form-field"><label>Camera Movement</label><input id="scCam" value="${esc(sc.camera_movement)}" /></div>
      <div class="form-field full"><label>Hindi Dialogue</label><textarea id="scDialogue">${esc(sc.dialogue_hi || sc.narration_hi)}</textarea></div>
      <div class="form-field full"><label>Self-Contained 3D Video Prompt</label><textarea id="scPrompt" style="min-height:110px;">${esc(sc.video_prompt)}</textarea></div>
      <div class="form-field full"><label>Negative Continuity Prompt</label><textarea id="scNeg">${esc(sc.negative_prompt)}</textarea></div>
      <div class="form-field full" style="flex-direction:row;justify-content:flex-end;gap:10px;">
        <button type="button" class="btn btn-ghost" id="btnCancelSc">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Scene</button>
      </div>
    </form>
  `);
  document.getElementById("btnCloseSc").onclick = closeModal;
  document.getElementById("btnCancelSc").onclick = closeModal;
  document.getElementById("scForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api.updateScene(sc.id, {
        title: document.getElementById("scTitle").value.trim(),
        duration_sec: Number(document.getElementById("scDur").value),
        speaker: document.getElementById("scSpeaker").value.trim(),
        camera_movement: document.getElementById("scCam").value.trim(),
        dialogue_hi: document.getElementById("scDialogue").value.trim(),
        video_prompt: document.getElementById("scPrompt").value.trim(),
        negative_prompt: document.getElementById("scNeg").value.trim(),
      });
      closeModal();
      toast("Scene updated.", "success");
      await refreshCore();
      renderStoryboardView();
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

// ---------------- View 5: Preview & Export ----------------
function renderPreviewView() {
  const p = state.activeProject;
  if (!p) {
    els.workspace.innerHTML = `<div class="panel empty-state"><h3>No project selected</h3><p>Select a project to preview verified MP4 renders and download exports.</p></div>`;
    return;
  }
  const hasVideo = Boolean(p.final_video_verified);
  const meta = p.final_video_meta || {};
  const qc = p.qc || {};

  els.workspace.innerHTML = `
    <div class="stack">
      <div class="panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">Final Video Preview</h2>
            <span class="muted">${hasVideo ? "Verified playable MP4 on disk (checked via ffprobe)." : "No verified MP4 rendered yet — fake previews are disabled."}</span>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${hasVideo ? `<a class="btn btn-primary" href="/api/projects/${esc(p.id)}/video?download=true">Export MP4</a>` : `<button class="btn btn-primary" disabled title="Render a verified MP4 first">Export MP4</button>`}
            ${p.subtitle_path ? `<a class="btn btn-secondary" href="/api/projects/${esc(p.id)}/subtitles">Hindi SRT</a>` : ""}
            <a class="btn btn-secondary" href="/api/projects/${esc(p.id)}/export/zip">Download Project ZIP</a>
          </div>
        </div>
        <div class="player-stage">
          ${hasVideo
            ? `<video controls playsinline src="/api/projects/${esc(p.id)}/video?t=${Date.now()}"></video>`
            : `<div class="empty-state">
                 <h3>No playable MP4 generated yet</h3>
                 <p>This studio strictly verifies every MP4 with FFprobe before claiming it exists. Configure a real video-generation API key (Gemini Omni 1.2 Flash, Runway, or Replicate) and run Render to generate your actual animated video.</p>
                 <div style="display:flex;gap:10px;margin-top:6px;">
                   <button class="btn btn-secondary" data-goto="settings">Open API Settings</button>
                   <button class="btn btn-primary" data-goto="storyboard">Back to Storyboard</button>
                 </div>
               </div>`
          }
        </div>
        ${hasVideo ? `
          <div class="grid-3" style="margin-top:16px;">
            <div class="kv-row"><span>Resolution</span><span class="mono">${meta.width}×${meta.height}</span></div>
            <div class="kv-row"><span>Duration / FPS</span><span class="mono">${meta.duration_sec}s @ ${meta.fps}fps</span></div>
            <div class="kv-row"><span>Size / Codecs</span><span class="mono">${(meta.size_bytes / 1048576).toFixed(2)} MB (${meta.video_codec}/${meta.audio_codec || "none"})</span></div>
          </div>
        ` : ""}
      </div>

      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Quality Control Agent Report</h2>
          ${qc.overall ? statusBadge(qc.overall) : `<span class="badge">not run</span>`}
        </div>
        ${!qc.checks?.length ? `<p class="muted">QC runs automatically after FFmpeg assembly.</p>` : `
          <table class="qc-table">
            <thead><tr><th>Check</th><th>Status</th><th>Details</th></tr></thead>
            <tbody>
              ${qc.checks.map((c) => `<tr><td>${esc(c.name)}</td><td>${statusBadge(c.status)}</td><td class="muted">${esc(c.detail)}</td></tr>`).join("")}
            </tbody>
          </table>
        `}
      </div>
    </div>
  `;

  els.workspace.querySelectorAll("[data-goto]").forEach((b) => {
    b.addEventListener("click", () => setView(b.dataset.goto));
  });
}

// ---------------- View 6: API Settings & Secure Key Vault ----------------
function renderSettingsView() {
  const s = state.settings;
  const keys = s?.keys || {};
  const cfg = s?.config || {};
  const keyDefs = [
    { name: "GEMINI_API_KEY", label: "Google Gemini API Key", desc: "Powers live Story/Script agents (default gemini-flash-lite-latest, switchable below) AND real 3D video generation via Gemini Omni 1.2 Flash (paid tier, up to 6 ref images).", test: "gemini_omni" },
    { name: "RUNWAY_API_KEY", label: "Runway Dev API Key", desc: "Real video generation via Runway Gen-4.5 / Gen-4 Turbo / Kling 4 Flash.", test: "runway" },
    { name: "REPLICATE_API_TOKEN", label: "Replicate API Token", desc: "Real video generation for configurable models like minimax/video-01 or wan-video/wan-2.6-i2v.", test: "replicate" },
    { name: "OPENAI_API_KEY", label: "OpenAI API Key", desc: "Optional LLM planning (gpt-4o-mini), expressive Hindi TTS (gpt-4o-mini-tts), and character reference sheets (gpt-image-1).", test: "openai" },
    { name: "ELEVENLABS_API_KEY", label: "ElevenLabs API Key", desc: "Optional studio-grade multilingual Hindi voiceovers (eleven_multilingual_v2) and AI sound effects.", test: "elevenlabs" },
  ];

  els.workspace.innerHTML = `
    <div class="stack">
      <div class="panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">Encrypted API Key Vault</h2>
            <span class="muted">Keys are encrypted locally with Fernet (mode 0600), masked in every response, never logged, and excluded from exported ZIPs.</span>
          </div>
          ${s.readiness.video_ready ? `<span class="badge badge-green">Video API Ready</span>` : `<span class="badge badge-coral">Video API Missing</span>`}
        </div>
        <form id="settingsForm" class="stack" style="gap:12px;">
          ${keyDefs.map((k) => {
            const st = keys[k.name] || { configured: false, source: "missing", masked: "" };
            return `
              <div class="key-row">
                <div class="card-meta-row">
                  <strong>${esc(k.label)} <span class="mono muted">(${esc(k.name)})</span></strong>
                  <div style="display:flex;gap:6px;align-items:center;">
                    ${st.configured ? `<span class="badge badge-green">configured · ${esc(st.source)}</span><span class="mono muted">${esc(st.masked)}</span>` : `<span class="badge badge-coral">missing</span>`}
                    <button type="button" class="btn btn-ghost btn-sm" data-test-provider="${esc(k.test)}" ${st.configured ? "" : "disabled"}>Test</button>
                    ${st.source === "vault" ? `<button type="button" class="btn btn-ghost btn-sm" data-clear-key="${esc(k.name)}">Clear</button>` : ""}
                  </div>
                </div>
                <div class="muted">${esc(k.desc)}</div>
                <input type="password" autocomplete="off" data-secret-input="${esc(k.name)}" placeholder="${st.configured ? "Leave blank to keep existing key, or paste new key to replace" : `Paste ${k.name} here`}" />
              </div>
            `;
          }).join("")}

          <hr class="divider" />
          <h3 class="panel-title">Active Provider Routing</h3>
          <div class="form-grid">
            <div class="form-field">
              <label for="cfgVideoProvider">Video Generation Provider</label>
              <select id="cfgVideoProvider">
                <option value="gemini_omni" ${cfg.video_provider === "gemini_omni" ? "selected" : ""}>Google Gemini Omni 1.2 Flash (Native Audio + 6 Refs)</option>
                <option value="runway" ${cfg.video_provider === "runway" ? "selected" : ""}>Runway Dev API (Gen-4.5 / Gen-4 Turbo)</option>
                <option value="replicate" ${cfg.video_provider === "replicate" ? "selected" : ""}>Replicate Video API</option>
              </select>
            </div>
            <div class="form-field">
              <label for="cfgLlmProvider">Story &amp; Script LLM Provider</label>
              <select id="cfgLlmProvider">
                <option value="gemini" ${cfg.llm_provider === "gemini" ? "selected" : ""}>Google Gemini (Interactions API)</option>
                <option value="openai" ${cfg.llm_provider === "openai" ? "selected" : ""}>OpenAI (gpt-4o-mini)</option>
              </select>
            </div>
            <div class="form-field">
              <label for="cfgGeminiLlmModel">Gemini LLM Model</label>
              <select id="cfgGeminiLlmModel">
                <option value="gemini-flash-lite-latest" ${cfg.gemini_llm_model === "gemini-flash-lite-latest" ? "selected" : ""}>gemini-flash-lite-latest (Fast, Recommended)</option>
                <option value="gemini-flash-latest" ${cfg.gemini_llm_model === "gemini-flash-latest" ? "selected" : ""}>gemini-flash-latest</option>
                <option value="gemini-3.8-flash" ${cfg.gemini_llm_model === "gemini-3.8-flash" ? "selected" : ""}>gemini-3.8-flash</option>
                <option value="gemini-4-neon" ${cfg.gemini_llm_model === "gemini-4-neon" ? "selected" : ""}>gemini-4-neon</option>
                <option value="gemini-4-carbon" ${cfg.gemini_llm_model === "gemini-4-carbon" ? "selected" : ""}>gemini-4-carbon</option>
              </select>
            </div>
            <div class="form-field">
              <label for="cfgTtsProvider">Hindi Voice (TTS) Provider</label>
              <select id="cfgTtsProvider">
                <option value="edge_tts" ${cfg.tts_provider === "edge_tts" ? "selected" : ""}>Edge Neural Hindi TTS (No Key Required)</option>
                <option value="elevenlabs" ${cfg.tts_provider === "elevenlabs" ? "selected" : ""}>ElevenLabs Multilingual v2</option>
                <option value="openai" ${cfg.tts_provider === "openai" ? "selected" : ""}>OpenAI gpt-4o-mini-tts (Hindi)</option>
              </select>
            </div>
            <div class="form-field">
              <label for="cfgSfxProvider">Music &amp; Sound Effects</label>
              <select id="cfgSfxProvider">
                <option value="procedural" ${cfg.sfx_provider === "procedural" ? "selected" : ""}>Procedural Royalty-Free Score (Local WAV)</option>
                <option value="elevenlabs" ${cfg.sfx_provider === "elevenlabs" ? "selected" : ""}>ElevenLabs AI SFX + Procedural Music Bed</option>
              </select>
            </div>
            <div class="form-field">
              <label for="cfgRunwayModel">Runway Model</label>
              <select id="cfgRunwayModel">
                <option value="gen4.5" ${cfg.runway_video_model === "gen4.5" ? "selected" : ""}>gen4.5</option>
                <option value="gen4_turbo" ${cfg.runway_video_model === "gen4_turbo" ? "selected" : ""}>gen4_turbo</option>
                <option value="kling_4_flash" ${cfg.runway_video_model === "kling_4_flash" ? "selected" : ""}>kling_4_flash</option>
              </select>
            </div>
            <div class="form-field">
              <label for="cfgReplicateSlug">Replicate Video Model Slug</label>
              <input id="cfgReplicateSlug" class="mono" type="text" value="${esc(cfg.replicate_video_model || "minimax/video-01")}" />
            </div>
          </div>

          <div style="display:flex;justify-content:flex-end;margin-top:8px;">
            <button class="btn btn-primary" type="submit">Save Encrypted Settings</button>
          </div>
        </form>
      </div>
    </div>
  `;

  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const secrets = {};
    els.workspace.querySelectorAll("[data-secret-input]").forEach((inp) => {
      if (inp.value.trim()) secrets[inp.dataset.secretInput] = inp.value.trim();
    });
    const config = {
      video_provider: document.getElementById("cfgVideoProvider").value,
      llm_provider: document.getElementById("cfgLlmProvider").value,
      gemini_llm_model: document.getElementById("cfgGeminiLlmModel").value,
      tts_provider: document.getElementById("cfgTtsProvider").value,
      sfx_provider: document.getElementById("cfgSfxProvider").value,
      runway_video_model: document.getElementById("cfgRunwayModel").value,
      replicate_video_model: document.getElementById("cfgReplicateSlug").value.trim(),
    };
    try {
      state.settings = await api.updateSettings({ secrets, config });
      updateRailAndHeader();
      renderSettingsView();
      toast("Settings encrypted and saved.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  els.workspace.querySelectorAll("[data-clear-key]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.settings = await api.updateSettings({ secrets: { [btn.dataset.clearKey]: "" } });
      updateRailAndHeader();
      renderSettingsView();
      toast(`Cleared ${btn.dataset.clearKey} from vault.`);
    });
  });

  els.workspace.querySelectorAll("[data-test-provider]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const res = await api.testConnection(btn.dataset.testProvider);
        toast(res.message || `${res.provider} verified!`, "success");
      } catch (err) {
        toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
  });
}

// ---------------- Global Actions ----------------
async function handleRunPreproduce() {
  if (!state.activeProject) return;
  try {
    const res = await api.runPreproduce(state.activeProject.id, true);
    state.activeJob = res.job;
    setView("storyboard");
    startPollingJob(res.job.id);
    toast("Running Story, Character, Script & YouTube agents…");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function handleStartRender() {
  if (!state.activeProject) return;
  if (!state.settings?.readiness?.video_ready) {
    toast("Configure a real video-generation API key first (no fake clips are created).", "error");
    setView("settings");
    return;
  }
  try {
    const res = await api.runRender(state.activeProject.id, { include_subtitles: true, music_volume: 0.18 });
    state.activeJob = res.job;
    setView("storyboard");
    startPollingJob(res.job.id);
    toast("Started real video generation & FFmpeg assembly pipeline!", "success");
  } catch (err) {
    toast(err.message, "error");
    if (err.status === 428) setView("settings");
  }
}

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => setView(btn.dataset.view));
});
els.btnQuickNew.addEventListener("click", () => setView("projects"));
els.btnPreproduce.addEventListener("click", handleRunPreproduce);
els.btnGenerate.addEventListener("click", handleStartRender);
els.btnBannerConfig.addEventListener("click", () => setView("settings"));

// Bootstrap
(async () => {
  try {
    await refreshCore();
    renderCurrentView();
    if (state.activeJob && state.activeJob.status === "running") {
      startPollingJob(state.activeJob.id);
    }
  } catch (err) {
    toast(`Studio failed to initialize: ${err.message}`, "error");
  }
})();
