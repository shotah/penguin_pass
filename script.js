(function () {
  "use strict";

  const SHOTS = [
    {
      src: "assets/ride-together.png",
      label: "Ride together on Penguin Pass",
      tab: "Ride together",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/gravel-ride.png",
      label: "Gravel climb under the Climb 2 timber arch",
      tab: "Gravel",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-ride.png",
      label: "Alpine climb toward the valley village",
      tab: "Alpine",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/desert-ride.png",
      label: "Desert road toward the volcano under volumetric clouds",
      tab: "Desert",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-dawn.png",
      label: "Alpine sunrise",
      tab: "Alpine sunrise",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-sunset.png",
      label: "Alpine sunset",
      tab: "Alpine sunset",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-clouds.png",
      label: "Volumetric clouds",
      tab: "Volumetric clouds",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-fog.png",
      label: "Mountain fog",
      tab: "Mountain fog",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/desert-sunset.png",
      label: "Desert sunset over red-rock mesas and volumetric clouds",
      tab: "Desert sunset",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/moon-night.png",
      label: "Moonlit night ride under a starry sky and cratered moon",
      tab: "Moonlit night",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-snow.png",
      label: "Alpine snowfall blanketing the road and valley",
      tab: "Snow",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-rainbow.png",
      label: "Post-rain double rainbow over the alpine climb",
      tab: "Rainbow",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/desert-volcano-1080.png",
      label: "Desert volcano and red rock gorge",
      tab: "Desert volcano",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/title.png",
      label: "Title screen on Penguin Pass",
      tab: "Title",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/course-picker.png",
      label: "Two-pane Course picker with map and elevation profile",
      tab: "Courses",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/workout-picker.png",
      label: "Training plans and ERG workouts with zone profiles",
      tab: "Workout picker",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/workout-1080.png",
      label: "Structured ERG workouts",
      tab: "Workouts",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/rider-bike.png",
      label: "Rider & bike live preview",
      tab: "Rider & bike",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/settings.png",
      label: "Grouped Settings menu for trainers, zones, world, and audio",
      tab: "Settings",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/progress.png",
      label: "Progress, badges, and unlock milestones",
      tab: "Progress",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/companion-dashboard.png",
      label: "Companion dashboard on a second screen",
      tab: "Dashboard",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/coaching-trends.png",
      label: "Trends: recent ride power bars, FTP line, and aerobic efficiency",
      tab: "Trends",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/coaching-hr-zone.png",
      label: "Ride console with personal heart-rate zones",
      tab: "HR zones",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/coaching-metrics.png",
      label: "Rider physiology: Critical Power, W′ and HR zones",
      tab: "Physiology",
      width: 1280,
      height: 800,
    },
  ];

  const ATMOSPHERE = [
    { src: "assets/alpine-dawn.png", label: "Alpine sunrise" },
    { src: "assets/alpine-sunset.png", label: "Alpine sunset" },
    { src: "assets/desert-sunset.png", label: "Desert sunset" },
    { src: "assets/moon-night.png", label: "Moon & starry night" },
    { src: "assets/alpine-clouds.png", label: "Volumetric clouds" },
    { src: "assets/alpine-fog.png", label: "Mountain fog" },
    { src: "assets/alpine-rain.png", label: "Alpine rain" },
    { src: "assets/alpine-rainbow.png", label: "Post-rain rainbow" },
    { src: "assets/alpine-snow.png", label: "Alpine snow" },
  ];

  let activeIndex = 0;

  const tabsEl = document.querySelector("[data-gallery-tabs]");
  const thumbsEl = document.querySelector("[data-gallery-thumbs]");
  const mainImg = document.querySelector("[data-gallery-image]");
  const mainCap = document.querySelector("[data-gallery-caption]");
  const atmosphereEl = document.querySelector("[data-atmosphere]");
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.querySelector("[data-lightbox-img]");
  const lightboxCap = document.querySelector("[data-lightbox-cap]");

  function setShot(index) {
    activeIndex = index;
    const shot = SHOTS[index];
    mainImg.src = shot.src;
    mainImg.alt = shot.label;
    mainImg.width = shot.width;
    mainImg.height = shot.height;
    mainCap.textContent = shot.label;

    tabsEl.querySelectorAll(".gallery-tab").forEach((btn, i) => {
      btn.classList.toggle("is-active", i === index);
      btn.setAttribute("aria-selected", i === index ? "true" : "false");
    });
    thumbsEl.querySelectorAll(".gallery-thumb").forEach((btn, i) => {
      btn.classList.toggle("is-active", i === index);
    });
  }

  function openLightbox(src, label) {
    if (!lightbox || !lightboxImg) return;
    lightboxImg.src = src;
    lightboxImg.alt = label;
    if (lightboxCap) lightboxCap.textContent = label;
    lightbox.hidden = false;
    lightbox.classList.add("is-open");
    document.body.style.overflow = "hidden";
  }

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.classList.remove("is-open");
    lightbox.hidden = true;
    if (lightboxImg) lightboxImg.src = "";
    document.body.style.overflow = "";
  }

  if (tabsEl && thumbsEl && mainImg && mainCap) {
    SHOTS.forEach((shot, i) => {
      const tab = document.createElement("button");
      tab.type = "button";
      tab.className = "gallery-tab" + (i === 0 ? " is-active" : "");
      tab.textContent = shot.tab;
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", i === 0 ? "true" : "false");
      tab.addEventListener("click", () => setShot(i));
      tabsEl.appendChild(tab);

      const thumb = document.createElement("button");
      thumb.type = "button";
      thumb.className = "gallery-thumb" + (i === 0 ? " is-active" : "");
      const img = document.createElement("img");
      img.src = shot.src;
      img.alt = "";
      img.loading = "lazy";
      img.width = shot.width;
      img.height = shot.height;
      thumb.appendChild(img);
      thumb.addEventListener("click", () => setShot(i));
      thumbsEl.appendChild(thumb);
    });

    mainImg.addEventListener("click", () => {
      openLightbox(SHOTS[activeIndex].src, SHOTS[activeIndex].label);
    });
  }

  if (atmosphereEl) {
    ATMOSPHERE.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const img = document.createElement("img");
      img.src = item.src;
      img.alt = item.label;
      img.loading = "lazy";
      btn.appendChild(img);
      btn.addEventListener("click", () => openLightbox(item.src, item.label));
      atmosphereEl.appendChild(btn);
    });
  }

  document.querySelectorAll("[data-zoom]").forEach((el) => {
    const img = el.querySelector("img");
    if (!img) return;
    el.style.cursor = "zoom-in";
    el.addEventListener("click", () => openLightbox(img.getAttribute("src"), img.alt || ""));
  });

  document.querySelector("[data-lightbox-close]")?.addEventListener("click", closeLightbox);
  lightbox?.addEventListener("click", (e) => {
    if (e.target === lightbox) closeLightbox();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && lightbox?.classList.contains("is-open")) closeLightbox();
  });

  const menuToggle = document.querySelector("[data-menu-toggle]");
  const navMobile = document.getElementById("nav-mobile");
  menuToggle?.addEventListener("click", () => {
    const open = navMobile.classList.toggle("is-open");
    navMobile.hidden = !open;
    menuToggle.setAttribute("aria-expanded", open ? "true" : "false");
  });
  navMobile?.querySelectorAll("a").forEach((a) => {
    a.addEventListener("click", () => {
      navMobile.classList.remove("is-open");
      navMobile.hidden = true;
      menuToggle?.setAttribute("aria-expanded", "false");
    });
  });

  document.querySelectorAll("[data-copy-target]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-copy-target");
      const pre = document.getElementById(id);
      if (!pre) return;
      const text = pre.textContent.replace(/^\s*Copy\s*/, "").trim();
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "Copied!";
        btn.classList.add("copied");
        setTimeout(() => {
          btn.textContent = "Copy";
          btn.classList.remove("copied");
        }, 2000);
      } catch {
        btn.textContent = "Select & copy";
      }
    });
  });
})();