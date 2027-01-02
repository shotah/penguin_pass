(function () {
  "use strict";

  const SHOTS = [
    {
      src: "assets/ride-together.png",
      label: "Ride Together through Millbrook Market Square with Drew, Casey, Blake, and Alex ahead",
      tab: "Ride together",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/penguin-pass-ride.png",
      label: "Penguin Pass (16.5 km) on Col du Pingouin through snowfields toward the avalanche gallery, with the minimap and Riders card",
      tab: "Penguin Pass",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/millbrook-ride.png",
      label: "Millbrook Crossing Market Square past Town Hall and Mount Penguin, with the minimap and Riders card",
      tab: "Millbrook",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/desert-ride.png",
      label: "Redrock Caldera (9.5 km) approaching the Natural Sandstone Arch, with the minimap and Riders card",
      tab: "Redrock",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/lonely-road-ride.png",
      label: "Lonely Road (18 km) across prairie flats past a weathered abandoned barn, with the minimap",
      tab: "Lonely Road",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/jungle-ride.png",
      label: "Welcome to the Jungle (12 km) at the temple crossroads on cobble Temple Run, with the minimap and Riders card",
      tab: "Jungle",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/salt-basin-ride.png",
      label: "Salt Basin on the white salt-flat playa with tire-track road and distant mesas, with the minimap",
      tab: "Salt Basin",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/vineyard-terraces-ride.png",
      label: "Vineyard Terraces climbing between vineyard rows and cliff faces, with the minimap",
      tab: "Vineyard",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/fjord-shelf-ride.png",
      label: "Fjord Shelf on the cliff road through the Narrows above fjord water, with the minimap and Riders card",
      tab: "Fjord",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/tidewater-headland-ride.png",
      label: "Tidewater Headland climbing toward the lighthouse crest and sea panorama, with the minimap and Riders card",
      tab: "Tidewater",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/harbour-crit-ride.png",
      label: "Harbour Crit on the Inner Quay cobbles past the cargo crane and harbour water, with the minimap and Riders card",
      tab: "Harbour Crit",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/crater-bore-ride.png",
      label: "Crater Bore across the outer ash plain toward the horizon volcano, with the minimap",
      tab: "Crater Bore",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/cinder-corkscrew-ride.png",
      label: "Cinder Corkscrew climbing toward the rim-bore rock tunnel on red cinder slopes and volcanic rock, with the minimap",
      tab: "Cinder",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/double-crossover-ride.png",
      label: "Double Crossover on the spur crest deck above the gorge with sea beyond, with the minimap",
      tab: "Crossover",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/jungle-temple-run.png",
      label: "Welcome to the Jungle inside the temple courtyard on flagstone avenue",
      tab: "Temple Run",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/salt-basin-windmill.png",
      label: "Salt Basin east-shore tempo straight past a desert windmill on luminous flats",
      tab: "Salt windmill",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/vineyard-stair.png",
      label: "Vineyard Terraces climbing between vine rows past a balcony winery with a rock spire ahead",
      tab: "Vine stair",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/fjord-tunnel.png",
      label: "Fjord Shelf approaching the rock tunnel in the Narrows with cliff and water ahead",
      tab: "Fjord tunnel",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/tidewater-strand.png",
      label: "Tidewater Headland on the south strand with a beach hut, sea stacks, and water along the left",
      tab: "Strand",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/harbour-lock-cut.png",
      label: "Harbour Crit on the lock-cut iron truss deck, cargo crane framed through the span over the harbour",
      tab: "Lock cut",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/crater-bore-portal.png",
      label: "Crater Bore at the West Bore mouth on the ash slope",
      tab: "Bore portal",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/cinder-crest.png",
      label: "Cinder Corkscrew on the rim crest with finish arch and overlook",
      tab: "Cinder crest",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/double-crossover-tunnel.png",
      label: "Double Crossover in the rock tunnel underpass beneath the high crest road",
      tab: "Under crest",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/penguin-pass-col.png",
      label: "Penguin Pass at Col du Pingouin summit with the obelisk ahead",
      tab: "Col du Pingouin",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/desert-volcano-1080.png",
      label: "Arroyo Oasis Town on Redrock Caldera — adobe cantinas, caldera volcano, minimap, and Riders card",
      tab: "Oasis Town",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/gravel-ride.png",
      label: "Gravel climb toward Climb 2 through alpine pastures, with the minimap",
      tab: "Gravel",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-peloton-1080.png",
      label: "Rolling into Millbrook Market Square with the minimap and Riders card",
      tab: "Old Town",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/workout-1080.png",
      label: "Structured ERG Sweet Spot workout climbing the cobbled Millbrook Koppenberg, with the minimap",
      tab: "Workouts",
      width: 1920,
      height: 1080,
    },
    {
      src: "assets/pr-celebration.png",
      label: "Personal-record celebration after Village Creek Sprint, with spinning 3D PR letters and confetti",
      tab: "PR celebration",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/desert-sunset.png",
      label: "Redrock Caldera sunset with the Moon perched above the Sandstone Arch",
      tab: "Desert sunset",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/moon-night.png",
      label: "Moonlit night ride on Millbrook Crossing with cratered Moon and stars",
      tab: "Night sky",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-dawn.png",
      label: "Dawn by the Millbrook watermill, river, and Mount Penguin",
      tab: "Alpine sunrise",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-sunset.png",
      label: "Sunset in Millbrook Market Square with glowing street lamps",
      tab: "Alpine sunset",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-clouds.png",
      label: "Volumetric clouds drifting over the Millbrook watermill and Mount Penguin",
      tab: "Clouds",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-fog.png",
      label: "Valley fog wrapping the Millbrook iron-truss river bridge",
      tab: "Fog",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-snow.png",
      label: "Snowfall blanketing Millbrook Market Square and Mount Penguin",
      tab: "Snow",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/alpine-rainbow.png",
      label: "Post-rain double rainbow arcing across the Millbrook river valley",
      tab: "Rainbow",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/title.png",
      label: "Title screen at the Millbrook Crossing cobblestone village start",
      tab: "Title",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/course-picker.png",
      label: "Two-pane Course picker with route map and elevation profile",
      tab: "Courses",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/workout-picker.png",
      label: "Training plans and ERG workouts with colour-coded zone profiles",
      tab: "Workout picker",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/rider-bike.png",
      label: "Rider & bike live 3D preview",
      tab: "Rider & bike",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/settings.png",
      label: "Settings showing Minimap On and the Announcer voice",
      tab: "Settings",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/progress.png",
      label: "Progress, lifetime totals, badges, and unlock milestones",
      tab: "Progress",
      width: 1280,
      height: 800,
    },
    {
      src: "assets/companion-dashboard.png",
      label: "Companion dashboard in a browser with live telemetry and profiles",
      tab: "Dashboard",
      width: 885,
      height: 524,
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
      label: "Climbing Millbrook Koppenberg with personal heart-rate zones, the minimap, and the Riders card",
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
    { src: "assets/alpine-night.png", label: "Village night" },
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