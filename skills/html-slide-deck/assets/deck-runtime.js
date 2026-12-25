(function () {
  "use strict";
  const viewport = document.getElementById("viewport");
  const stage = document.querySelector(".stage");
  const slides = Array.from(document.querySelectorAll(".slide"));
  const dots = Array.from(document.querySelectorAll(".dot"));
  const currentEl = document.getElementById("currentPage");
  const totalEl = document.getElementById("totalPages");
  const notesDrawer = document.getElementById("notesDrawer");
  const notesBody = document.getElementById("notesBody");
  const notesTitle = document.getElementById("notesTitle");
  const overviewMask = document.getElementById("overviewMask");
  const infoMask = document.getElementById("infoMask");
  const overviewGrid = document.getElementById("overviewGrid");
  let current = Math.max(0, Math.min(slides.length - 1, Number(location.hash.slice(1)) - 1 || 0));
  totalEl && (totalEl.textContent = String(slides.length));

  function scale() {
    if (!viewport) return;
    const availableWidth = Math.max(280, window.innerWidth - 40);
    const availableHeight = Math.max(180, window.innerHeight - (stage && stage.classList.contains("notes-open") ? 220 : 88));
    const ratio = Math.min(availableWidth / 1280, availableHeight / 720, 1);
    viewport.style.transform = `scale(${ratio})`;
  }
  function updateNotes() {
    const slide = slides[current];
    if (!slide) return;
    if (notesTitle) notesTitle.textContent = slide.dataset.title || `第 ${current + 1} 页`;
    if (notesBody) notesBody.textContent = slide.dataset.notes || "这页没有额外演讲备注。";
  }
  function go(index) {
    if (!slides.length) return;
    current = (index + slides.length) % slides.length;
    slides.forEach((slide, i) => slide.classList.toggle("active", i === current));
    dots.forEach((dot, i) => dot.classList.toggle("active", i === current));
    currentEl && (currentEl.textContent = String(current + 1).padStart(2, "0"));
    updateNotes();
    history.replaceState(null, "", `#${current + 1}`);
  }
  function toggleNotes() {
    if (!notesDrawer) return;
    const open = notesDrawer.classList.toggle("open");
    stage && stage.classList.toggle("notes-open", open);
    scale();
  }
  function toggleOverview(open) {
    if (!overviewMask) return;
    overviewMask.classList.toggle("open", open === undefined ? !overviewMask.classList.contains("open") : open);
  }
  dots.forEach((dot, i) => dot.addEventListener("click", () => go(i)));
  document.getElementById("prevBtn")?.addEventListener("click", () => go(current - 1));
  document.getElementById("nextBtn")?.addEventListener("click", () => go(current + 1));
  document.getElementById("notesBtn")?.addEventListener("click", toggleNotes);
  document.getElementById("overviewBtn")?.addEventListener("click", () => toggleOverview());
  document.getElementById("closeOverview")?.addEventListener("click", () => toggleOverview(false));
  document.getElementById("closeInfo")?.addEventListener("click", () => infoMask?.classList.remove("open"));
  overviewGrid && slides.forEach((slide, i) => {
    const item = document.createElement("button");
    item.className = "ov-item";
    item.innerHTML = `<span class="ov-n">${String(i + 1).padStart(2, "0")}</span><span>${slide.dataset.title || "未命名页面"}</span>`;
    item.addEventListener("click", () => { go(i); toggleOverview(false); });
    overviewGrid.appendChild(item);
  });
  document.querySelectorAll(".info-btn").forEach((button) => button.addEventListener("click", (event) => {
    event.stopPropagation();
    const tip = document.getElementById(button.dataset.tip);
    const title = document.getElementById("infoTitle");
    const body = document.getElementById("infoBody");
    if (!infoMask || !body) return;
    title && (title.textContent = button.dataset.title || "补充说明");
    body.innerHTML = tip ? tip.innerHTML : (button.dataset.body || "没有补充说明。");
    infoMask.classList.add("open");
  }));
  document.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") go(current - 1);
    else if (event.key === "ArrowRight" || event.key === " " || event.code === "Space") { event.preventDefault(); go(current + 1); }
    else if (event.key === "Home") go(0);
    else if (event.key === "End") go(slides.length - 1);
    else if (event.key.toLowerCase() === "n") toggleNotes();
    else if (event.key === "?") toggleOverview();
    else if (event.key === "Escape") { toggleOverview(false); infoMask?.classList.remove("open"); }
  });
  window.addEventListener("resize", scale);
  if (window.ResizeObserver && stage) new ResizeObserver(scale).observe(stage);
  go(current);
  scale();
}());
