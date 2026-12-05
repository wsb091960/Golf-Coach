(() => {
  const video = document.getElementById("gcie-review-video");
  document.querySelectorAll(".gcie-checkpoint[data-checkpoint-time]").forEach((button) => {
    const time = Number(button.dataset.checkpointTime);
    if (!Number.isFinite(time)) {
      button.disabled = true;
      return;
    }
    button.addEventListener("click", () => {
      if (!video) return;
      video.pause();
      const seek = () => {
        video.currentTime = Math.max(0, Math.min(time, Number.isFinite(video.duration) ? video.duration : time));
      };
      if (video.readyState >= 1) seek();
      else video.addEventListener("loadedmetadata", seek, { once: true });
    });
  });

  const uploadButton = document.getElementById("gcie-upload-video-button");
  const uploadInput = document.getElementById("gcie-upload-video-file");
  const uploadStatus = document.getElementById("gcie-upload-status");
  if (uploadButton && uploadInput) {
    uploadButton.addEventListener("click", () => uploadInput.click());
    uploadInput.addEventListener("change", async () => {
      const file = uploadInput.files?.[0];
      if (!file) return;
      if (!file.name.toLowerCase().endsWith(".mp4")) {
        if (uploadStatus) {
          uploadStatus.hidden = false;
          uploadStatus.textContent = "Choose an MP4 exported from Onform.";
        }
        uploadInput.value = "";
        return;
      }
      const sessionId = uploadButton.dataset.sessionId;
      const analysisId = uploadButton.dataset.analysisId;
      const progress = message => {
        if (uploadStatus) {
          uploadStatus.hidden = false;
          uploadStatus.textContent = message;
        }
      };
      uploadButton.disabled = true;
      progress("Preparing video upload…");
      try {
        const resumeKey = `golf-r2-upload:${sessionId}:${file.name}:${file.size}:${file.lastModified}`;
        let uploadSessionId = localStorage.getItem(resumeKey) || "";
        const initResponse = await fetch(`/sessions/${encodeURIComponent(sessionId)}/videos/multipart/init`, {
          method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            filename: file.name, size: file.size, content_type: file.type || "video/mp4",
            video_type: "original_swing", swing_analysis_id: analysisId,
            title: file.name.replace(/\.[^.]+$/, "") || "Onform Swing Video",
            camera_view: uploadButton.dataset.cameraView || "", club: uploadButton.dataset.club || "",
            upload_session_id: uploadSessionId,
          }),
        });
        let setup = await initResponse.json();
        if (initResponse.status === 410 && uploadSessionId) {
          localStorage.removeItem(resumeKey);
          uploadSessionId = "";
          progress("Previous upload expired. Starting a new upload…");
          const retry = await fetch(`/sessions/${encodeURIComponent(sessionId)}/videos/multipart/init`, {
            method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filename: file.name, size: file.size, content_type: file.type || "video/mp4",
              video_type: "original_swing", swing_analysis_id: analysisId,
              title: file.name.replace(/\.[^.]+$/, "") || "Onform Swing Video",
              camera_view: uploadButton.dataset.cameraView || "", club: uploadButton.dataset.club || "" }),
          });
          setup = await retry.json();
          if (!retry.ok) throw new Error(setup.detail || "Could not start the video upload.");
        } else if (!initResponse.ok) {
          throw new Error(setup.detail || "Could not start the video upload.");
        }
        if (setup.enabled) {
          uploadSessionId = setup.upload_session_id;
          localStorage.setItem(resumeKey, uploadSessionId);
          const partBytes = Number(setup.part_bytes);
          const totalParts = Math.ceil(file.size / partBytes);
          const remoteParts = new Map((setup.parts || []).map(part => [Number(part.part_number), part]));
          const completedParts = [];
          for (let partNumber = 1; partNumber <= totalParts; partNumber += 1) {
            const start = (partNumber - 1) * partBytes;
            const blob = file.slice(start, Math.min(file.size, start + partBytes));
            const digestBuffer = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
            const sha256 = Array.from(new Uint8Array(digestBuffer), byte => byte.toString(16).padStart(2, "0")).join("");
            const existing = remoteParts.get(partNumber);
            if (existing && existing.size === blob.size && existing.sha256 === sha256) {
              completedParts.push({ part_number: partNumber, etag: existing.etag, sha256 });
            } else {
              const urlResponse = await fetch(`/sessions/${encodeURIComponent(sessionId)}/videos/multipart/${encodeURIComponent(uploadSessionId)}/part/${partNumber}/url`, {
                method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ size: blob.size }),
              });
              const urlData = await urlResponse.json();
              if (!urlResponse.ok) throw new Error(urlData.detail || `Could not resume video part ${partNumber}.`);
              const partResponse = await fetch(urlData.url, { method: "PUT", headers: { "Content-Type": "application/octet-stream" }, body: blob });
              if (!partResponse.ok) throw new Error(`Video part ${partNumber} could not be stored. Retry to resume.`);
              const etag = partResponse.headers.get("ETag");
              if (!etag) throw new Error("R2 did not return a part ETag; the upload can be resumed.");
              const recordResponse = await fetch(`/sessions/${encodeURIComponent(sessionId)}/videos/multipart/${encodeURIComponent(uploadSessionId)}/part/${partNumber}/record`, {
                method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ etag, size: blob.size, sha256 }),
              });
              const record = await recordResponse.json();
              if (!recordResponse.ok) throw new Error(record.detail || `Could not save video part ${partNumber}.`);
              completedParts.push({ part_number: partNumber, etag, sha256 });
            }
            progress(`Uploading Onform MP4 · ${Math.round(partNumber / totalParts * 100)}%`);
          }
          progress("Verifying video and attaching it to this swing review…");
          const finalResponse = await fetch(`/sessions/${encodeURIComponent(sessionId)}/videos/multipart/${encodeURIComponent(uploadSessionId)}/complete`, {
            method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ parts: completedParts }),
          });
          const result = await finalResponse.json();
          if (!finalResponse.ok) throw new Error(result.detail || "Could not verify and attach the Onform MP4.");
          localStorage.removeItem(resumeKey);
          window.location.assign(result.redirect_url);
          return;
        }
        const chunkBytes = Number(setup.chunk_bytes) || 512 * 1024;
        const totalChunks = Math.ceil(file.size / chunkBytes);
        for (let index = 0; index < totalChunks; index += 1) {
          const chunkResponse = await fetch(
            `/sessions/${encodeURIComponent(sessionId)}/videos/chunked/${encodeURIComponent(setup.upload_id)}/part/${index}`,
            { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/octet-stream" }, body: file.slice(index * chunkBytes, Math.min(file.size, (index + 1) * chunkBytes)) },
          );
          if (!chunkResponse.ok) {
            const error = await chunkResponse.json().catch(() => ({}));
            throw new Error(error.detail || `Video upload failed at ${Math.round((index + 1) / totalChunks * 100)}%.`);
          }
          progress(`Uploading Onform MP4 · ${Math.round((index + 1) / totalChunks * 100)}%`);
        }
        progress("Attaching video to this swing review…");
        const finalResponse = await fetch(
          `/sessions/${encodeURIComponent(sessionId)}/videos/chunked/${encodeURIComponent(setup.upload_id)}/finalize`,
          {
            method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              filename: file.name, content_type: file.type || "video/mp4", total_chunks: totalChunks,
              title: file.name.replace(/\.[^.]+$/, "") || "Onform Swing Video",
              camera_view: uploadButton.dataset.cameraView || "",
              club: uploadButton.dataset.club || "",
              video_type: "original_swing", swing_analysis_id: analysisId,
            }),
          },
        );
        const result = await finalResponse.json();
        if (!finalResponse.ok) throw new Error(result.detail || "Could not attach the Onform MP4.");
        window.location.assign(result.redirect_url);
      } catch (error) {
        progress(error.message || "Video upload failed. Try again.");
        uploadButton.disabled = false;
        uploadInput.value = "";
      }
    });
  }

  const chart = document.getElementById("gcie-turn-chart");
  const historyNode = document.getElementById("gcie-onform-history");
  if (!chart || !historyNode) return;
  let history = [];
  try { history = JSON.parse(historyNode.textContent || "[]"); } catch { history = []; }
  const order = ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10"];
  const latestByPoint = new Map();
  history.forEach((row) => {
    if (row && order.includes(row.checkpoint) && row.metrics && typeof row.metrics === "object") latestByPoint.set(row.checkpoint, row.metrics);
  });
  const points = order.filter((point) => latestByPoint.has(point));
  const series = [
    { key: "pelvis_rotation", color: "#d3a337" },
    { key: "torso_rotation", color: "#348368" },
    { key: "x_factor", color: "#77a2bc", dash: "5 4" },
  ];
  const ns = "http://www.w3.org/2000/svg";
  const add = (tag, attrs, content) => {
    const el = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([key, value]) => el.setAttribute(key, value));
    if (content !== undefined) el.textContent = content;
    chart.appendChild(el);
    return el;
  };
  chart.innerHTML = "";
  [40, 80, 120, 160].forEach((y) => add("line", { x1: 34, x2: 490, y1: y, y2: y, stroke: "#e7ece9", "stroke-width": 1 }));
  if (!points.length) {
    add("text", { x: 250, y: 94, "text-anchor": "middle", fill: "#77877f", "font-size": 12 }, "Save Onform data at P-positions to chart the swing");
    return;
  }
  const valueFor = (point, key) => {
    const raw = Number(latestByPoint.get(point)[key]);
    if (!Number.isFinite(raw)) return null;
    return key === "x_factor" ? Math.abs(raw) : raw;
  };
  const values = series.flatMap((s) => points.map((p) => valueFor(p, s.key)).filter(Number.isFinite));
  const low = Math.min(0, ...values);
  const high = Math.max(1, ...values);
  const span = high - low || 1;
  const xy = (index, value) => ({ x: points.length === 1 ? 262 : 38 + index * (448 / (points.length - 1)), y: 158 - ((value - low) / span) * 112 });
  series.forEach((s) => {
    const vals = points.map((p, index) => {
      const value = valueFor(p, s.key);
      return Number.isFinite(value) ? { ...xy(index, value), value } : null;
    });
    const defined = vals.filter(Boolean);
    if (defined.length > 1) {
      add("polyline", {
        points: defined.map((p) => `${p.x},${p.y}`).join(" "),
        fill: "none", stroke: s.color, "stroke-width": 2.5,
        ...(s.dash ? { "stroke-dasharray": s.dash } : {}),
      });
    }
    defined.forEach((p) => add("circle", { cx: p.x, cy: p.y, r: 3.5, fill: s.color }));
  });
  points.forEach((point, index) => {
    const pos = xy(index, low);
    add("text", { x: pos.x, y: 183, "text-anchor": "middle", fill: "#74847b", "font-size": 9 }, point);
  });
})();
