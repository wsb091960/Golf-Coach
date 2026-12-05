(() => {
  const formatTime = (seconds) => {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const whole = Math.floor(seconds);
    const hours = Math.floor(whole / 3600);
    const minutes = Math.floor((whole % 3600) / 60);
    const remainder = whole % 60;
    return hours
      ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`
      : `${minutes}:${String(remainder).padStart(2, "0")}`;
  };

  document.querySelectorAll("[data-video-player]").forEach((card) => {
    const video = card.querySelector("video.lesson-video");
    const timeline = card.querySelector("[data-video-timeline]");
    const timeReadout = card.querySelector("[data-video-time]");
    const speed = card.querySelector("[data-video-speed]");
    if (!video) return;
    let dragging = false;

    const seekToTimeline = () => {
      const duration = Number.isFinite(video.duration) ? video.duration : 0;
      if (timeline && duration) video.currentTime = (Number(timeline.value) / 1000) * duration;
      dragging = false;
      updateTime();
    };

    const updateTime = () => {
      const duration = Number.isFinite(video.duration) ? video.duration : 0;
      if (timeline && duration > 0) {
        if (!dragging) timeline.value = String(Math.round((video.currentTime / duration) * 1000));
        timeline.disabled = false;
      } else if (timeline) {
        timeline.value = "0";
        timeline.disabled = true;
      }
      if (timeReadout) timeReadout.textContent = `${formatTime(video.currentTime)} / ${formatTime(duration)}`;
    };

    video.addEventListener("loadedmetadata", updateTime);
    video.addEventListener("durationchange", updateTime);
    video.addEventListener("timeupdate", updateTime);
    video.addEventListener("ended", updateTime);
    video.addEventListener("error", () => {
      if (timeReadout) timeReadout.textContent = "Video unavailable";
    });

    card.querySelector("[data-video-play]")?.addEventListener("click", () => {
      if (video.paused) video.play().catch(() => {});
      else video.pause();
    });

    card.querySelectorAll("[data-video-seek]").forEach((button) => {
      button.addEventListener("click", () => {
        if (!Number.isFinite(video.duration)) return;
        const offset = Number(button.dataset.videoSeek);
        video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + offset));
      });
    });

    speed?.addEventListener("change", () => {
      const rate = Number(speed.value);
      if ([0.25, 0.5, 0.75, 1].includes(rate)) video.playbackRate = rate;
    });

    if (timeline) {
      timeline.addEventListener("pointerdown", () => { dragging = true; });
      timeline.addEventListener("pointerup", seekToTimeline);
      timeline.addEventListener("pointercancel", () => { dragging = false; updateTime(); });
      timeline.addEventListener("input", () => {
        const duration = Number.isFinite(video.duration) ? video.duration : 0;
        if (!duration) return;
        dragging = true;
        const target = (Number(timeline.value) / 1000) * duration;
        if (timeReadout) timeReadout.textContent = `${formatTime(target)} / ${formatTime(duration)}`;
      });
      timeline.addEventListener("change", () => {
        seekToTimeline();
      });
      timeline.addEventListener("blur", () => { dragging = false; updateTime(); });
    }

    card.querySelector("[data-video-fullscreen]")?.addEventListener("click", async () => {
      try {
        if (document.fullscreenElement === card) await document.exitFullscreen();
        else if (card.requestFullscreen) await card.requestFullscreen();
        else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
      } catch (_) {
        // Native video controls remain available if browser fullscreen is denied.
      }
    });
    updateTime();
  });
})();
