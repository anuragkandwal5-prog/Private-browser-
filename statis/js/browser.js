(() => {
  "use strict";

  const isNativeAndroid = typeof window.AndroidBridge !== "undefined";

  const DEFAULT_SHORTCUTS = [
    { title: "DuckDuckGo", url: "https://duckduckgo.com", icon: "D" },
    { title: "Wikipedia", url: "https://en.m.wikipedia.org", icon: "W" },
    { title: "Internet Archive", url: "https://archive.org", icon: "A" },
    { title: "GitHub", url: "https://github.com", icon: "G" }
  ];

  const state = {
    tabs: [
      {
        id: "tab-1",
        title: "Home",
        url: "",
        history: [""],
        historyIndex: 0,
        private: false,
        desktopMode: false,
        detectedMedia: []
      }
    ],
    activeTabId: "tab-1",
    bookmarks: JSON.parse(localStorage.getItem("aura_bookmarks") || "[]"),
    history: JSON.parse(localStorage.getItem("aura_history") || "[]"),
    downloads: JSON.parse(localStorage.getItem("aura_downloads") || "[]"),
    activeControllers: {},
    settings: Object.assign(
      {
        theme: "dark",
        searchEngine: "https://duckduckgo.com/?q=",
        blockTrackers: true,
        autoScanMedia: true
      },
      JSON.parse(localStorage.getItem("aura_settings") || "{}")
    ),
    readerFontSize: 16
  };

  const el = {
    topBar: document.getElementById("topBar"),
    bottomBar: document.getElementById("bottomBar"),
    incognitoBadge: document.getElementById("incognitoBadge"),
    addressForm: document.getElementById("addressForm"),
    urlInput: document.getElementById("urlInput"),
    clearUrlBtn: document.getElementById("clearUrlBtn"),
    reloadBtn: document.getElementById("reloadBtn"),
    mediaDetectBtn: document.getElementById("mediaDetectBtn"),
    mediaCountBadge: document.getElementById("mediaCountBadge"),
    pageProgress: document.getElementById("pageProgress"),
    homeDashboard: document.getElementById("homeDashboard"),
    quickLinksGrid: document.getElementById("quickLinksGrid"),
    directMediaInput: document.getElementById("directMediaInput"),
    scanMediaDirectBtn: document.getElementById("scanMediaDirectBtn"),
    webFrame: document.getElementById("webFrame"),
    readerView: document.getElementById("readerView"),
    readerTitle: document.getElementById("readerTitle"),
    readerBody: document.getElementById("readerBody"),
    closeReaderBtn: document.getElementById("closeReaderBtn"),
    fontIncBtn: document.getElementById("fontIncBtn"),
    fontDecBtn: document.getElementById("fontDecBtn"),
    exitFullscreenBtn: document.getElementById("exitFullscreenBtn"),
    backBtn: document.getElementById("backBtn"),
    forwardBtn: document.getElementById("forwardBtn"),
    homeBtn: document.getElementById("homeBtn"),
    tabsBtn: document.getElementById("tabsBtn"),
    tabCounter: document.getElementById("tabCounter"),
    menuBtn: document.getElementById("menuBtn"),
    drawerBackdrop: document.getElementById("drawerBackdrop"),
    bottomDrawer: document.getElementById("bottomDrawer"),
    drawerTitle: document.getElementById("drawerTitle"),
    drawerContent: document.getElementById("drawerContent"),
    closeDrawerBtn: document.getElementById("closeDrawerBtn")
  };

  function getActiveTab() {
    return state.tabs.find((t) => t.id === state.activeTabId) || state.tabs[0];
  }

  function savePersistent() {
    localStorage.setItem("aura_bookmarks", JSON.stringify(state.bookmarks));
    localStorage.setItem("aura_history", JSON.stringify(state.history.slice(0, 150)));
    const storableDownloads = state.downloads.map((d) => ({
      id: d.id,
      filename: d.filename,
      url: d.url,
      status: d.status === "downloading" ? "paused" : d.status,
      received: d.received || 0,
      total: d.total || 0,
      ext: d.ext || "mp4"
    }));
    localStorage.setItem("aura_downloads", JSON.stringify(storableDownloads.slice(0, 60)));
    localStorage.setItem("aura_settings", JSON.stringify(state.settings));
  }

  function applyTheme() {
    document.documentElement.setAttribute("data-theme", state.settings.theme);
  }

  function normalizeInputToUrl(raw) {
    const trimmed = raw.trim();
    if (!trimmed) return "";
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    if (/^[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+/.test(trimmed) && !trimmed.includes(" ")) {
      return "https://" + trimmed;
    }
    return state.settings.searchEngine + encodeURIComponent(trimmed);
  }

  function renderShortcuts() {
    el.quickLinksGrid.innerHTML = "";
    DEFAULT_SHORTCUTS.forEach((sc) => {
      const tile = document.createElement("div");
      tile.className = "quick-tile";
      tile.innerHTML = `<div class="tile-icon">${sc.icon}</div><div class="tile-label">${sc.title}</div>`;
      tile.addEventListener("click", () => navigateTo(sc.url));
      el.quickLinksGrid.appendChild(tile);
    });
  }

  function updateMediaIndicator() {
    const tab = getActiveTab();
    const count = tab.detectedMedia.length;
    if (count > 0) {
      el.mediaDetectBtn.classList.add("active");
      el.mediaCountBadge.hidden = false;
      el.mediaCountBadge.textContent = String(count);
    } else {
      el.mediaDetectBtn.classList.remove("active");
      el.mediaCountBadge.hidden = true;
    }
  }

  function syncUI() {
    const tab = getActiveTab();
    el.urlInput.value = tab.url;
    el.incognitoBadge.hidden = !tab.private;
    el.tabCounter.textContent = String(state.tabs.length);
    el.backBtn.disabled = tab.historyIndex <= 0;
    el.forwardBtn.disabled = tab.historyIndex >= tab.history.length - 1;
    el.readerView.hidden = true;
    updateMediaIndicator();

    if (!tab.url) {
      el.homeDashboard.hidden = false;
      el.webFrame.hidden = true;
      el.webFrame.src = "about:blank";
      if (isNativeAndroid) {
        window.AndroidBridge.showHome();
      }
    } else {
      el.homeDashboard.hidden = true;
      if (isNativeAndroid) {
        el.webFrame.hidden = true;
        window.AndroidBridge.loadUrl(tab.url, tab.private, tab.desktopMode);
      } else {
        el.webFrame.hidden = false;
        el.webFrame.src = tab.url;
      }
    }
  }

  async function scanMediaForUrl(url, openPanelAfter = false) {
    if (!url) return;
    const tab = getActiveTab();
    try {
      const res = await fetch("/api/detect-media", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url })
      });
      const data = await res.json();
      if (data.ok && Array.isArray(data.media)) {
        tab.detectedMedia = data.media;
      } else {
        tab.detectedMedia = [];
        if (openPanelAfter && data.error) {
          alert(data.error);
        }
      }
    } catch {
      tab.detectedMedia = [];
    }
    updateMediaIndicator();
    if (openPanelAfter) openMediaPanel();
  }

  window.onNativeMediaSniffed = function (mediaJson) {
    try {
      const item = typeof mediaJson === "string" ? JSON.parse(mediaJson) : mediaJson;
      const tab = getActiveTab();
      if (!tab.detectedMedia.some((m) => m.url === item.url)) {
        tab.detectedMedia.unshift(item);
        updateMediaIndicator();
      }
    } catch (e) {
      console.error("Native media sniff parse error", e);
    }
  };

  function navigateTo(rawInput, pushHistory = true) {
    const targetUrl = normalizeInputToUrl(rawInput);
    const tab = getActiveTab();
    tab.url = targetUrl;
    tab.title = targetUrl || "Home";
    tab.detectedMedia = [];

    if (pushHistory) {
      tab.history = tab.history.slice(0, tab.historyIndex + 1);
      tab.history.push(targetUrl);
      tab.historyIndex = tab.history.length - 1;
    }

    if (targetUrl && !tab.private) {
      state.history.unshift({ title: targetUrl, url: targetUrl, time: Date.now() });
      savePersistent();
    }

    el.pageProgress.style.width = "65%";
    setTimeout(() => {
      el.pageProgress.style.width = "100%";
      setTimeout(() => (el.pageProgress.style.width = "0%"), 250);
    }, 350);

    syncUI();

    if (targetUrl && state.settings.autoScanMedia) {
      scanMediaForUrl(targetUrl, false);
    }
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "Unknown size";
    const units = ["B", "KB", "MB", "GB"];
    let idx = 0;
    let val = bytes;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx++;
    }
    return `${val.toFixed(1)} ${units[idx]}`;
  }

  function startRealDownload(mediaItem, existingRecord = null) {
    const safeName = (mediaItem.title || "media")
      .replace(/[^a-zA-Z0-9._-]/g, "_")
      .slice(0, 60) + "." + (mediaItem.ext || "mp4");

    if (isNativeAndroid) {
      window.AndroidBridge.enqueueDownload(mediaItem.url, safeName);
      const record = existingRecord || {
        id: "dl-" + Date.now(),
        filename: safeName,
        url: mediaItem.url,
        ext: mediaItem.ext || "mp4",
        status: "delegated_android",
        received: 0,
        total: mediaItem.filesize || 0
      };
      if (!existingRecord) state.downloads.unshift(record);
      savePersistent();
      openDownloadsPanel();
      return;
    }

    const record = existingRecord || {
      id: "dl-" + Date.now(),
      filename: safeName,
      url: mediaItem.url,
      ext: mediaItem.ext || "mp4",
      status: "downloading",
      received: 0,
      total: mediaItem.filesize || 0,
      speedBps: 0,
      chunks: []
    };

    if (!existingRecord) {
      state.downloads.unshift(record);
    } else {
      record.status = "downloading";
    }

    const controller = new AbortController();
    state.activeControllers[record.id] = controller;
    openDownloadsPanel();

    const proxyEndpoint = `/api/proxy-download?url=${encodeURIComponent(record.url)}&filename=${encodeURIComponent(record.filename)}`;
    const fetchHeaders = {};
    if (record.received > 0) {
      fetchHeaders["Range"] = `bytes=${record.received}-`;
    }

    let lastBytes = record.received;
    let lastTime = performance.now();

    fetch(proxyEndpoint, { headers: fetchHeaders, signal: controller.signal })
      .then(async (response) => {
        if (!response.ok && response.status !== 206) {
          throw new Error(`HTTP ${response.status}`);
        }
        const contentLen = Number(response.headers.get("Content-Length") || 0);
        if (contentLen > 0) {
          record.total = record.received + contentLen;
        }
        const reader = response.body.getReader();
        if (!record.chunks) record.chunks = [];

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          record.chunks.push(value);
          record.received += value.byteLength;

          const now = performance.now();
          if (now - lastTime >= 400) {
            record.speedBps = ((record.received - lastBytes) / (now - lastTime)) * 1000;
            lastBytes = record.received;
            lastTime = now;
            if (el.drawerTitle.textContent === "Downloads") renderDownloadsList();
          }
        }

        const blob = new Blob(record.chunks);
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = record.filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);

        record.status = "completed";
        record.chunks = [];
        delete state.activeControllers[record.id];
        savePersistent();
        if (el.drawerTitle.textContent === "Downloads") renderDownloadsList();
      })
      .catch((err) => {
        if (err.name === "AbortError") {
          record.status = record.status === "cancelled" ? "cancelled" : "paused";
        } else {
          record.status = "failed";
          record.error = err.message;
        }
        delete state.activeControllers[record.id];
        savePersistent();
        if (el.drawerTitle.textContent === "Downloads") renderDownloadsList();
      });
  }

  function openDrawer(title, renderFn) {
    el.drawerTitle.textContent = title;
    el.drawerContent.innerHTML = "";
    renderFn(el.drawerContent);
    el.drawerBackdrop.hidden = false;
    el.bottomDrawer.hidden = false;
  }

  function closeDrawer() {
    el.drawerBackdrop.hidden = true;
    el.bottomDrawer.hidden = true;
  }

  function openMediaPanel() {
    const tab = getActiveTab();
    openDrawer("Detected Media", (container) => {
      if (!tab.detectedMedia.length) {
        container.innerHTML = `<p class="list-card-meta">No supported downloadable media detected on this page.</p>`;
        return;
      }
      tab.detectedMedia.forEach((item) => {
        const card = document.createElement("div");
        card.className = "list-card";
        card.innerHTML = `
          <div class="list-card-title">${item.title}</div>
          <div class="list-card-meta">${item.ext.toUpperCase()} &bull; ${item.resolution} &bull; ${formatBytes(item.filesize)}</div>
          <div class="card-actions">
            <button type="button" class="primary-btn dl-now">Download</button>
          </div>
        `;
        card.querySelector(".dl-now").addEventListener("click", () => startRealDownload(item));
        container.appendChild(card);
      });
    });
  }

  function renderDownloadsList() {
    const container = el.drawerContent;
    container.innerHTML = "";
    if (!state.downloads.length) {
      container.innerHTML = `<p class="list-card-meta">No downloads yet.</p>`;
      return;
    }
    state.downloads.forEach((dl) => {
      const pct = dl.total > 0 ? Math.min(100, Math.round((dl.received / dl.total) * 100)) : 0;
      const card = document.createElement("div");
      card.className = "list-card";
      card.innerHTML = `
        <div class="list-card-title">${dl.filename}</div>
        <div class="list-card-meta">
          Status: ${dl.status.toUpperCase()} &bull; ${formatBytes(dl.received)} / ${formatBytes(dl.total)} (${pct}%)
          ${dl.status === "downloading" ? ` &bull; ${formatBytes(dl.speedBps)}/s` : ""}
        </div>
        <div class="dl-bar-bg"><div class="dl-bar-fill" style="width:${pct}%"></div></div>
        <div class="card-actions"></div>
      `;
      const actions = card.querySelector(".card-actions");

      if (dl.status === "downloading") {
        const pauseBtn = document.createElement("button");
        pauseBtn.className = "secondary-btn";
        pauseBtn.textContent = "Pause";
        pauseBtn.onclick = () => {
          dl.status = "paused";
          state.activeControllers[dl.id]?.abort();
        };

        const cancelBtn = document.createElement("button");
        cancelBtn.className = "secondary-btn";
        cancelBtn.textContent = "Cancel";
        cancelBtn.onclick = () => {
          dl.status = "cancelled";
          dl.chunks = [];
          state.activeControllers[dl.id]?.abort();
        };
        actions.append(pauseBtn, cancelBtn);
      } else if (dl.status === "paused" || dl.status === "failed") {
        const resumeBtn = document.createElement("button");
        resumeBtn.className = "primary-btn";
        resumeBtn.textContent = dl.status === "paused" ? "Resume" : "Retry";
        resumeBtn.onclick = () => startRealDownload({ title: dl.filename, url: dl.url, ext: dl.ext }, dl);
        actions.appendChild(resumeBtn);
      }

      const delBtn = document.createElement("button");
      delBtn.className = "secondary-btn";
      delBtn.textContent = "Remove";
      delBtn.onclick = () => {
        state.downloads = state.downloads.filter((item) => item.id !== dl.id);
        savePersistent();
        renderDownloadsList();
      };
      actions.appendChild(delBtn);

      container.appendChild(card);
    });
  }

  function openDownloadsPanel() {
    openDrawer("Downloads", () => renderDownloadsList());
  }

  function openTabsPanel() {
    openDrawer(`Tabs (${state.tabs.length})`, (container) => {
      const topActions = document.createElement("div");
      topActions.className = "card-actions";
      topActions.style.marginBottom = "12px";

      const newTabBtn = document.createElement("button");
      newTabBtn.className = "primary-btn";
      newTabBtn.textContent = "+ New Tab";
      newTabBtn.onclick = () => {
        const id = "tab-" + Date.now();
        state.tabs.push({ id, title: "Home", url: "", history: [""], historyIndex: 0, private: false, desktopMode: false, detectedMedia: [] });
        state.activeTabId = id;
        closeDrawer();
        syncUI();
      };

      const incTabBtn = document.createElement("button");
      incTabBtn.className = "secondary-btn";
      incTabBtn.textContent = "+ Private Tab";
      incTabBtn.onclick = () => {
        const id = "tab-" + Date.now();
        state.tabs.push({ id, title: "Private Home", url: "", history: [""], historyIndex: 0, private: true, desktopMode: false, detectedMedia: [] });
        state.activeTabId = id;
        closeDrawer();
        syncUI();
      };

      topActions.append(newTabBtn, incTabBtn);
      container.appendChild(topActions);

      state.tabs.forEach((t) => {
        const card = document.createElement("div");
        card.className = "list-card";
        card.innerHTML = `
          <div class="list-card-title">${t.private ? "[Private] " : ""}${t.title || "New Tab"}</div>
          <div class="list-card-meta">${t.url || "Home Dashboard"}</div>
          <div class="card-actions">
            <button type="button" class="primary-btn switch-tab">Open</button>
            ${state.tabs.length > 1 ? '<button type="button" class="secondary-btn close-tab">Close</button>' : ""}
          </div>
        `;
        card.querySelector(".switch-tab").onclick = () => {
          state.activeTabId = t.id;
          closeDrawer();
          syncUI();
        };
        const closeBtn = card.querySelector(".close-tab");
        if (closeBtn) {
          closeBtn.onclick = () => {
            state.tabs = state.tabs.filter((item) => item.id !== t.id);
            if (state.activeTabId === t.id) state.activeTabId = state.tabs[0].id;
            openTabsPanel();
            syncUI();
          };
        }
        container.appendChild(card);
      });
    });
  }

  async function activateReaderMode() {
    const tab = getActiveTab();
    if (!tab.url) return alert("Open a webpage first to use Reader Mode.");
    closeDrawer();
    try {
      const res = await fetch("/api/reader", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: tab.url })
      });
      const data = await res.json();
      if (!data.ok) return alert(data.error || "Reader extraction failed.");
      el.readerTitle.textContent = data.title;
      el.readerBody.innerHTML = data.blocks.map((b) => `<p>${b.text}</p>`).join("");
      el.readerBody.style.fontSize = `${state.readerFontSize}px`;
      el.webFrame.hidden = true;
      el.readerView.hidden = false;
    } catch {
      alert("Could not load Reader Mode.");
    }
  }

  function openMainMenu() {
    const tab = getActiveTab();
    openDrawer("Browser Menu", (container) => {
      const grid = document.createElement("div");
      grid.className = "menu-grid";

      const items = [
        {
          label: "Add Bookmark",
          action: () => {
            if (!tab.url) return alert("Open a page to bookmark.");
            state.bookmarks.unshift({ title: tab.title, url: tab.url });
            savePersistent();
            closeDrawer();
          }
        },
        {
          label: "Bookmarks",
          action: () =>
            openDrawer("Bookmarks", (c) => {
              if (!state.bookmarks.length) c.innerHTML = `<p class="list-card-meta">No bookmarks saved.</p>`;
              state.bookmarks.forEach((b) => {
                const card = document.createElement("div");
                card.className = "list-card";
                card.innerHTML = `<div class="list-card-title">${b.title}</div><div class="list-card-meta">${b.url}</div>`;
                card.onclick = () => {
                  closeDrawer();
                  navigateTo(b.url);
                };
                c.appendChild(card);
              });
            })
        },
        {
          label: "History",
          action: () =>
            openDrawer("Browsing History", (c) => {
              const clearBtn = document.createElement("button");
              clearBtn.className = "secondary-btn";
              clearBtn.textContent = "Clear History";
              clearBtn.style.marginBottom = "10px";
              clearBtn.onclick = () => {
                state.history = [];
                savePersistent();
                closeDrawer();
              };
              c.appendChild(clearBtn);
              state.history.forEach((h) => {
                const card = document.createElement("div");
                card.className = "list-card";
                card.innerHTML = `<div class="list-card-title">${h.title}</div>`;
                card.onclick = () => {
                  closeDrawer();
                  navigateTo(h.url);
                };
                c.appendChild(card);
              });
            })
        },
        { label: "Downloads", action: openDownloadsPanel },
        { label: "Reader Mode", action: activateReaderMode },
        {
          label: tab.desktopMode ? "Mobile Site" : "Desktop Site",
          action: () => {
            tab.desktopMode = !tab.desktopMode;
            closeDrawer();
            syncUI();
          }
        },
        {
          label: state.settings.theme === "dark" ? "Light Theme" : "Dark Theme",
          action: () => {
            state.settings.theme = state.settings.theme === "dark" ? "light" : "dark";
            applyTheme();
            savePersistent();
            closeDrawer();
          }
        },
        {
          label: "Fullscreen",
          action: () => {
            el.topBar.hidden = true;
            el.bottomBar.hidden = true;
            el.exitFullscreenBtn.hidden = false;
            closeDrawer();
          }
        },
        {
          label: "Settings",
          action: () =>
            openDrawer("Settings & Privacy", (c) => {
              c.innerHTML = `
                <div class="list-card">
                  <div class="list-card-title">Search Engine</div>
                  <select id="engineSelect" style="width:100%;margin-top:8px;padding:8px;">
                    <option value="https://duckduckgo.com/?q=">DuckDuckGo (Private)</option>
                    <option value="https://www.google.com/search?q=">Google</option>
                    <option value="https://www.bing.com/search?q=">Bing</option>
                  </select>
                </div>
                <button type="button" id="wipeDataBtn" class="primary-btn" style="width:100%;">Clear All Browsing Data</button>
              `;
              const sel = c.querySelector("#engineSelect");
              sel.value = state.settings.searchEngine;
              sel.onchange = () => {
                state.settings.searchEngine = sel.value;
                savePersistent();
              };
              c.querySelector("#wipeDataBtn").onclick = () => {
                localStorage.clear();
                if (isNativeAndroid) window.AndroidBridge.clearPrivateData();
                location.reload();
              };
            })
        }
      ];

      items.forEach((it) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "menu-item";
        btn.textContent = it.label;
        btn.onclick = it.action;
        grid.appendChild(btn);
      });

      container.appendChild(grid);
    });
  }

  el.addressForm.addEventListener("submit", (e) => {
    e.preventDefault();
    navigateTo(el.urlInput.value);
  });

  el.scanMediaDirectBtn.addEventListener("click", () => {
    const val = el.directMediaInput.value.trim();
    if (val) scanMediaForUrl(val, true);
  });

  el.mediaDetectBtn.addEventListener("click", openMediaPanel);
  el.reloadBtn.addEventListener("click", () => {
    const tab = getActiveTab();
    if (tab.url) navigateTo(tab.url, false);
  });
  el.backBtn.addEventListener("click", () => {
    const tab = getActiveTab();
    if (tab.historyIndex > 0) {
      tab.historyIndex--;
      tab.url = tab.history[tab.historyIndex];
      syncUI();
    }
  });
  el.forwardBtn.addEventListener("click", () => {
    const tab = getActiveTab();
    if (tab.historyIndex < tab.history.length - 1) {
      tab.historyIndex++;
      tab.url = tab.history[tab.historyIndex];
      syncUI();
    }
  });
  el.homeBtn.addEventListener("click", () => navigateTo(""));
  el.tabsBtn.addEventListener("click", openTabsPanel);
  el.menuBtn.addEventListener("click", openMainMenu);
  el.closeDrawerBtn.addEventListener("click", closeDrawer);
  el.drawerBackdrop.addEventListener("click", closeDrawer);
  el.closeReaderBtn.addEventListener("click", () => {
    el.readerView.hidden = true;
    syncUI();
  });
  el.fontIncBtn.addEventListener("click", () => {
    state.readerFontSize = Math.min(24, state.readerFontSize + 2);
    el.readerBody.style.fontSize = `${state.readerFontSize}px`;
  });
  el.fontDecBtn.addEventListener("click", () => {
    state.readerFontSize = Math.max(12, state.readerFontSize - 2);
    el.readerBody.style.fontSize = `${state.readerFontSize}px`;
  });
  el.exitFullscreenBtn.addEventListener("click", () => {
    el.topBar.hidden = false;
    el.bottomBar.hidden = false;
    el.exitFullscreenBtn.hidden = true;
  });

  applyTheme();
  renderShortcuts();
  syncUI();
})();
