(() => {
  "use strict";

  const initialDataEl = document.getElementById("initial-data");
  const initialData = JSON.parse(initialDataEl ? initialDataEl.textContent : "{}");
  const capabilities = initialData.capabilities || { has_server_key: false, providers: [] };
  const catalog = initialData.catalog || [];
  const catalogBySku = Object.fromEntries(catalog.map((item) => [item.sku, item]));

  const state = {
    totalMessages: 0,
    cleanOrders: [],
    reviewItems: [],
    reviewFilter: "all",
    searchQuery: "",
    providerLabel: "",
    isOfflinePreview: false,
    isBusy: false,
  };

  // DOM refs
  const aiSettingsPanel = document.getElementById("ai-settings-panel");
  const toggleAiSettingsBtn = document.getElementById("toggle-ai-settings-btn");
  const closeSettingsBtn = document.getElementById("close-settings-btn");
  const aiStatusDot = document.getElementById("ai-status-dot");
  const aiStatusText = document.getElementById("ai-status-text");
  const providerSelect = document.getElementById("provider-select");
  const apiKeyInput = document.getElementById("api-key-input");
  const modelInput = document.getElementById("model-input");

  const rawInput = document.getElementById("raw-messages-input");
  const lineCounter = document.getElementById("line-counter");
  const loadSampleBtn = document.getElementById("load-sample-btn");
  const fileUploadInput = document.getElementById("file-upload-input");
  const clearInputBtn = document.getElementById("clear-input-btn");
  const previewSampleBtn = document.getElementById("preview-sample-btn");
  const processBtn = document.getElementById("process-btn");

  const progressBox = document.getElementById("progress-box");
  const progressLabel = document.getElementById("progress-label");
  const progressPct = document.getElementById("progress-pct");
  const progressBar = document.getElementById("progress-bar");
  const errorBanner = document.getElementById("error-banner");
  const previewBanner = document.getElementById("preview-banner");

  const resultsArea = document.getElementById("results-area");
  const kpiTotalMessages = document.getElementById("kpi-total-messages");
  const kpiCleanRows = document.getElementById("kpi-clean-rows");
  const kpiUniqueShops = document.getElementById("kpi-unique-shops");
  const kpiReviewCount = document.getElementById("kpi-review-count");

  const cleanCountPill = document.getElementById("clean-count-pill");
  const cleanSearchInput = document.getElementById("clean-search-input");
  const includeUnitCheckbox = document.getElementById("include-unit-checkbox");
  const downloadCsvBtn = document.getElementById("download-csv-btn");
  const providerUsedBadge = document.getElementById("provider-used-badge");
  const cleanOrdersTbody = document.getElementById("clean-orders-tbody");
  const cleanEmptyState = document.getElementById("clean-empty-state");

  const reviewCountPill = document.getElementById("review-count-pill");
  const dismissNonOrdersBtn = document.getElementById("dismiss-non-orders-btn");
  const reviewFilterBar = document.getElementById("review-filter-bar");
  const reviewList = document.getElementById("review-list");
  const reviewEmptyState = document.getElementById("review-empty-state");

  const openCatalogBtn = document.getElementById("open-catalog-btn");
  const closeCatalogBtn = document.getElementById("close-catalog-btn");
  const catalogBackdrop = document.getElementById("catalog-backdrop");
  const catalogModal = document.getElementById("catalog-modal");
  const catalogTbody = document.getElementById("catalog-tbody");

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function showError(msg) {
    errorBanner.textContent = msg;
    errorBanner.classList.remove("hidden");
  }

  function clearError() {
    errorBanner.textContent = "";
    errorBanner.classList.add("hidden");
  }

  function restoreSessionSettings() {
    try {
      const savedProvider = sessionStorage.getItem("wa_order_provider") || "";
      const savedKey = sessionStorage.getItem("wa_order_api_key") || "";
      const savedModel = sessionStorage.getItem("wa_order_model") || "";
      if (savedProvider) providerSelect.value = savedProvider;
      if (savedKey) apiKeyInput.value = savedKey;
      if (savedModel) modelInput.value = savedModel;
    } catch (_) {
      // Ignore storage access errors in restricted modes
    }
  }

  function persistSessionSettings() {
    try {
      sessionStorage.setItem("wa_order_provider", providerSelect.value);
      sessionStorage.setItem("wa_order_api_key", apiKeyInput.value);
      sessionStorage.setItem("wa_order_model", modelInput.value);
    } catch (_) {
      // Ignore
    }
  }

  function updateAiStatusIndicator() {
    const userKey = apiKeyInput.value.trim();
    const chosenProvider = providerSelect.value;

    if (userKey) {
      const labelMap = { gemini: "Gemini", groq: "Groq", openrouter: "OpenRouter" };
      let inferred = chosenProvider;
      if (!inferred) {
        if (userKey.startsWith("gsk_")) inferred = "groq";
        else if (userKey.startsWith("sk-or-")) inferred = "openrouter";
        else inferred = "gemini";
      }
      const label = labelMap[inferred] || "Gemini";
      aiStatusDot.className = "status-dot ready";
      aiStatusText.textContent = `AI Ready (${label} — Session Key)`;
    } else if (capabilities.has_server_key) {
      const active = capabilities.active_provider || "gemini";
      const labelMap = { gemini: "Gemini", groq: "Groq", openrouter: "OpenRouter" };
      aiStatusDot.className = "status-dot ready";
      aiStatusText.textContent = `AI Ready (${labelMap[active] || active})`;
    } else {
      aiStatusDot.className = "status-dot needs-key";
      aiStatusText.textContent = "Setup Free AI Key";
    }
  }

  function updateLineCounter() {
    const lines = rawInput.value
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    lineCounter.textContent = `${lines.length} non-empty line${lines.length === 1 ? "" : "s"}`;
  }

  function renderCatalogModal() {
    catalogTbody.innerHTML = "";
    for (const item of catalog) {
      const tr = el("tr");
      const skuCell = el("td");
      skuCell.appendChild(el("span", "sku-badge", item.sku));
      tr.appendChild(skuCell);
      tr.appendChild(el("td", "", item.name));
      tr.appendChild(el("td", "", item.base_unit));
      tr.appendChild(el("td", "", item.pack_conversions));
      catalogTbody.appendChild(tr);
    }
  }

  function updateKpis() {
    const uniqueShops = new Set(
      state.cleanOrders.map((r) => (r.shop_name || "").trim().toLowerCase()).filter(Boolean)
    );
    kpiTotalMessages.textContent = String(state.totalMessages);
    kpiCleanRows.textContent = String(state.cleanOrders.length);
    kpiUniqueShops.textContent = String(uniqueShops.size);
    kpiReviewCount.textContent = String(state.reviewItems.length);
    cleanCountPill.textContent = `${state.cleanOrders.length} row${state.cleanOrders.length === 1 ? "" : "s"}`;
    reviewCountPill.textContent = `${state.reviewItems.length} item${state.reviewItems.length === 1 ? "" : "s"}`;
    downloadCsvBtn.disabled = state.cleanOrders.length === 0;
  }

  function renderCleanOrdersTable() {
    const query = state.searchQuery.trim().toLowerCase();
    const filtered = state.cleanOrders.filter((row) => {
      if (!query) return true;
      return (
        (row.shop_name || "").toLowerCase().includes(query) ||
        (row.product || "").toLowerCase().includes(query) ||
        (row.notes || "").toLowerCase().includes(query)
      );
    });

    cleanOrdersTbody.innerHTML = "";
    if (filtered.length === 0) {
      cleanEmptyState.classList.remove("hidden");
    } else {
      cleanEmptyState.classList.add("hidden");
      for (const row of filtered) {
        const tr = el("tr");

        const shopTd = el("td");
        shopTd.appendChild(el("strong", "", row.shop_name));
        tr.appendChild(shopTd);

        const prodTd = el("td");
        prodTd.appendChild(el("span", "sku-badge", row.sku));
        prodTd.appendChild(document.createTextNode(row.product_name || row.product));
        tr.appendChild(prodTd);

        const qtyTd = el("td");
        qtyTd.appendChild(el("span", "qty-main", row.quantity));
        qtyTd.appendChild(el("span", "qty-unit", row.unit_label || row.base_unit));
        if (row.conversion_note && row.conversion_note.includes("×")) {
          qtyTd.appendChild(el("span", "qty-math-hint", row.conversion_note));
        }
        tr.appendChild(qtyTd);

        const notesTd = el("td");
        if (row.notes) {
          notesTd.appendChild(el("span", "notes-badge", row.notes));
        } else {
          notesTd.appendChild(el("span", "muted", "—"));
        }
        tr.appendChild(notesTd);

        const actionTd = el("td", "col-actions");
        const removeBtn = el("button", "row-remove-btn", "Remove");
        removeBtn.type = "button";
        removeBtn.title = "Remove this row from CSV";
        removeBtn.addEventListener("click", () => {
          state.cleanOrders = state.cleanOrders.filter((r) => r.id !== row.id);
          renderAllResults();
        });
        actionTd.appendChild(removeBtn);
        tr.appendChild(actionTd);

        cleanOrdersTbody.appendChild(tr);
      }
    }

    providerUsedBadge.textContent = state.providerLabel ? `Engine: ${state.providerLabel}` : "";
  }

  function categoryGroup(issueCategory) {
    if (issueCategory === "Non-Order / Casual Chat") return "non_order";
    if (issueCategory === "Missing Shop Name") return "missing_shop";
    if (issueCategory === "Cancellation / Modification" || issueCategory === "Missing Order History") {
      return "cancel_repeat";
    }
    return "product_issue";
  }

  function renderReviewSection() {
    const counts = {
      all: state.reviewItems.length,
      product_issue: 0,
      missing_shop: 0,
      cancel_repeat: 0,
      non_order: 0,
    };

    for (const item of state.reviewItems) {
      counts[categoryGroup(item.issue_category)] += 1;
    }

    if (counts.non_order > 0) {
      dismissNonOrdersBtn.classList.remove("hidden");
    } else {
      dismissNonOrdersBtn.classList.add("hidden");
    }

    const filterDefs = [
      { id: "all", label: `All (${counts.all})` },
      { id: "product_issue", label: `Ambiguous / Product (${counts.product_issue})` },
      { id: "missing_shop", label: `Missing Shop (${counts.missing_shop})` },
      { id: "cancel_repeat", label: `Cancel / Repeat (${counts.cancel_repeat})` },
      { id: "non_order", label: `Casual Chat (${counts.non_order})` },
    ];

    reviewFilterBar.innerHTML = "";
    for (const f of filterDefs) {
      if (f.id !== "all" && counts[f.id] === 0) continue;
      const btn = el("button", `filter-pill ${state.reviewFilter === f.id ? "active" : ""}`, f.label);
      btn.type = "button";
      btn.addEventListener("click", () => {
        state.reviewFilter = f.id;
        renderReviewSection();
      });
      reviewFilterBar.appendChild(btn);
    }

    const visibleItems = state.reviewItems.filter((item) => {
      if (state.reviewFilter === "all") return true;
      return categoryGroup(item.issue_category) === state.reviewFilter;
    });

    reviewList.innerHTML = "";
    if (visibleItems.length === 0) {
      reviewEmptyState.classList.remove("hidden");
      return;
    }
    reviewEmptyState.classList.add("hidden");

    for (const item of visibleItems) {
      const grp = categoryGroup(item.issue_category);
      let cardMod = "";
      let badgeMod = "";
      if (grp === "non_order") {
        cardMod = "cat-non-order";
        badgeMod = "non-order";
      } else if (item.issue_category === "Cancellation / Modification") {
        cardMod = "cat-cancel";
        badgeMod = "cancel";
      }

      const card = el("article", `review-item ${cardMod}`);

      const topRow = el("div", "review-top");
      const badges = el("div", "review-badges");
      badges.appendChild(el("span", `cat-badge ${badgeMod}`, item.issue_category));
      if (item.shop_display) {
        badges.appendChild(el("span", "shop-tag", `Shop: ${item.shop_display}`));
      }
      topRow.appendChild(badges);

      const dismissBtn = el("button", "btn btn-ghost btn-sm", "Dismiss");
      dismissBtn.type = "button";
      dismissBtn.addEventListener("click", () => {
        state.reviewItems = state.reviewItems.filter((r) => r.id !== item.id);
        renderAllResults();
      });
      topRow.appendChild(dismissBtn);
      card.appendChild(topRow);

      card.appendChild(el("p", "review-reason", item.reason));
      card.appendChild(el("pre", "raw-quote", item.original_message));

      // Interactive Quick-Resolve controls
      if (item.resolution_type === "pick_sku" && item.candidate_skus && item.candidate_skus.length > 0 && item.quantity_value) {
        const bar = el("div", "resolve-bar");
        for (const sku of item.candidate_skus) {
          const catItem = catalogBySku[sku];
          if (!catItem) continue;
          const pickBtn = el("button", "btn btn-outline btn-sm", `Assign ${sku}: ${catItem.name}`);
          pickBtn.type = "button";
          pickBtn.addEventListener("click", () => resolveSkuChoice(item, sku, pickBtn));
          bar.appendChild(pickBtn);
        }
        card.appendChild(bar);
      } else if (item.resolution_type === "assign_shop" && item.parsed_preview_items && item.parsed_preview_items.length > 0) {
        const chips = el("div", "preview-chips");
        for (const pItem of item.parsed_preview_items) {
          chips.appendChild(
            el("span", "preview-chip", `${pItem.quantity} ${pItem.unit_label} — ${pItem.product}`)
          );
        }
        card.appendChild(chips);

        const bar = el("div", "resolve-bar");
        const shopInput = el("input", "resolve-input");
        shopInput.type = "text";
        shopInput.placeholder = "Enter confirmed retail shop name...";
        const approveBtn = el("button", "btn btn-primary btn-sm", "Approve to Clean Orders");
        approveBtn.type = "button";
        approveBtn.addEventListener("click", () => {
          const typedShop = shopInput.value.trim();
          if (typedShop.length < 2) {
            shopInput.focus();
            showError("Please enter a valid retail shop name before approving.");
            return;
          }
          clearError();
          for (const pItem of item.parsed_preview_items) {
            state.cleanOrders.push({
              ...pItem,
              id: `${pItem.id}-resolved`,
              shop_name: typedShop,
              conversion_note: `${pItem.conversion_note} (shop confirmed)`,
            });
          }
          state.reviewItems = state.reviewItems.filter((r) => r.id !== item.id);
          renderAllResults();
        });
        bar.appendChild(shopInput);
        bar.appendChild(approveBtn);
        card.appendChild(bar);
      }

      reviewList.appendChild(card);
    }
  }

  async function resolveSkuChoice(reviewItem, sku, buttonEl) {
    clearError();
    buttonEl.disabled = true;
    try {
      const resp = await fetch("/api/resolve-review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sku,
          shop_name: reviewItem.shop_name,
          quantity_value: reviewItem.quantity_value,
          quantity_unit: reviewItem.quantity_unit || "base",
          notes: reviewItem.notes || "",
          source_message: reviewItem.original_message,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        showError(data.error || "Could not resolve this item automatically.");
        buttonEl.disabled = false;
        return;
      }
      state.cleanOrders.push(data.order_row);
      state.reviewItems = state.reviewItems.filter((r) => r.id !== reviewItem.id);
      renderAllResults();
    } catch (_) {
      showError("Network error while resolving item.");
      buttonEl.disabled = false;
    }
  }

  function renderAllResults() {
    resultsArea.classList.remove("hidden");
    updateKpis();
    renderCleanOrdersTable();
    renderReviewSection();
  }

  function setBusy(busy) {
    state.isBusy = busy;
    processBtn.disabled = busy;
    previewSampleBtn.disabled = busy;
    loadSampleBtn.disabled = busy;
    processBtn.textContent = busy ? "Processing..." : "Process Orders with AI";
  }

  async function processOrdersWithAI() {
    clearError();
    previewBanner.classList.add("hidden");
    const rawText = rawInput.value;
    if (!rawText.trim()) {
      showError("Please paste raw WhatsApp messages or click 'Load 9 Sample Messages'.");
      return;
    }

    const provider = providerSelect.value;
    const apiKey = apiKeyInput.value.trim();
    const model = modelInput.value.trim();

    setBusy(true);
    progressBox.classList.remove("hidden");
    progressLabel.textContent = "Segmenting messages...";
    progressPct.textContent = "0%";
    progressBar.style.width = "5%";

    try {
      const segResp = await fetch("/api/segment", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ raw_text: rawText }),
      });
      const segData = await segResp.json();
      if (!segResp.ok) {
        throw new Error(segData.error || "Could not segment messages.");
      }

      const batches = segData.batches || [];
      const totalMsgs = segData.total_messages || 0;
      if (batches.length === 0) {
        throw new Error("No messages detected in input.");
      }

      state.totalMessages = totalMsgs;
      state.cleanOrders = [];
      state.reviewItems = [];
      state.reviewFilter = "all";
      state.isOfflinePreview = false;
      state.providerLabel = "";

      let processedMsgs = 0;
      for (let i = 0; i < batches.length; i += 1) {
        const batch = batches[i];
        progressLabel.textContent =
          batches.length === 1
            ? `Analyzing ${totalMsgs} message${totalMsgs === 1 ? "" : "s"} with AI...`
            : `Processing batch ${i + 1} of ${batches.length} (${processedMsgs}/${totalMsgs} messages)...`;

        const resp = await fetch("/api/process-batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            messages: batch,
            provider,
            api_key: apiKey,
            model,
          }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          if (data.code === "missing_api_key") {
            aiSettingsPanel.classList.remove("hidden");
          }
          throw new Error(data.error || "Failed to process message batch.");
        }

        state.cleanOrders.push(...(data.clean_orders || []));
        state.reviewItems.push(...(data.review_items || []));
        if (data.provider_info && data.provider_info.provider_label) {
          state.providerLabel = `${data.provider_info.provider_label} (${data.provider_info.model})`;
        }

        processedMsgs += batch.length;
        const pct = Math.round((processedMsgs / totalMsgs) * 100);
        progressPct.textContent = `${pct}%`;
        progressBar.style.width = `${pct}%`;
        renderAllResults();
      }

      progressLabel.textContent = `Completed ${totalMsgs} message${totalMsgs === 1 ? "" : "s"}`;
      setTimeout(() => {
        if (!state.isBusy) progressBox.classList.add("hidden");
      }, 1500);
    } catch (err) {
      progressBox.classList.add("hidden");
      showError(err.message || "Unexpected error processing orders.");
    } finally {
      setBusy(false);
    }
  }

  async function loadSampleText() {
    clearError();
    const resp = await fetch("/api/sample");
    const data = await resp.json();
    rawInput.value = data.sample_text || "";
    updateLineCounter();
  }

  async function runOfflineSamplePreview() {
    clearError();
    setBusy(true);
    try {
      await loadSampleText();
      const resp = await fetch("/api/sample-preview", { method: "POST" });
      const data = await resp.json();
      state.totalMessages = (data.summary && data.summary.total_messages) || 9;
      state.cleanOrders = data.clean_orders || [];
      state.reviewItems = data.review_items || [];
      state.reviewFilter = "all";
      state.isOfflinePreview = true;
      state.providerLabel = (data.provider_info && data.provider_info.provider_label) || "Offline Sample Preview";
      previewBanner.classList.remove("hidden");
      renderAllResults();
    } catch (_) {
      showError("Could not load offline sample preview.");
    } finally {
      setBusy(false);
    }
  }

  async function downloadCsv() {
    if (state.cleanOrders.length === 0) return;
    clearError();
    try {
      const resp = await fetch("/api/export-csv", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          clean_orders: state.cleanOrders,
          include_unit_in_quantity: includeUnitCheckbox.checked,
        }),
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        throw new Error(data.error || "CSV export failed.");
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const today = new Date().toISOString().slice(0, 10);
      link.href = url;
      link.download = `whatsapp_orders_${today}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(err.message || "Could not download CSV.");
    }
  }

  // Event bindings
  toggleAiSettingsBtn.addEventListener("click", () => {
    aiSettingsPanel.classList.toggle("hidden");
  });

  closeSettingsBtn.addEventListener("click", () => {
    aiSettingsPanel.classList.add("hidden");
  });

  [providerSelect, apiKeyInput, modelInput].forEach((node) => {
    node.addEventListener("input", () => {
      persistSessionSettings();
      updateAiStatusIndicator();
    });
    node.addEventListener("change", () => {
      persistSessionSettings();
      updateAiStatusIndicator();
    });
  });

  rawInput.addEventListener("input", updateLineCounter);

  loadSampleBtn.addEventListener("click", () => {
    loadSampleText().catch(() => showError("Could not load sample messages."));
  });

  clearInputBtn.addEventListener("click", () => {
    rawInput.value = "";
    updateLineCounter();
    clearError();
    previewBanner.classList.add("hidden");
  });

  fileUploadInput.addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      rawInput.value = text;
      updateLineCounter();
      clearError();
    } catch (_) {
      showError("Could not read uploaded text file.");
    } finally {
      e.target.value = "";
    }
  });

  processBtn.addEventListener("click", processOrdersWithAI);
  previewSampleBtn.addEventListener("click", runOfflineSamplePreview);
  downloadCsvBtn.addEventListener("click", downloadCsv);

  cleanSearchInput.addEventListener("input", () => {
    state.searchQuery = cleanSearchInput.value;
    renderCleanOrdersTable();
  });

  dismissNonOrdersBtn.addEventListener("click", () => {
    state.reviewItems = state.reviewItems.filter(
      (item) => item.issue_category !== "Non-Order / Casual Chat"
    );
    if (state.reviewFilter === "non_order") state.reviewFilter = "all";
    renderAllResults();
  });

  openCatalogBtn.addEventListener("click", () => {
    catalogModal.classList.remove("hidden");
  });
  closeCatalogBtn.addEventListener("click", () => {
    catalogModal.classList.add("hidden");
  });
  catalogBackdrop.addEventListener("click", () => {
    catalogModal.classList.add("hidden");
  });

  // Init
  restoreSessionSettings();
  updateAiStatusIndicator();
  if (!capabilities.has_server_key && !apiKeyInput.value.trim()) {
    aiSettingsPanel.classList.remove("hidden");
  }
  renderCatalogModal();
  updateLineCounter();
})();
