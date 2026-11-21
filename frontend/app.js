(() => {
  "use strict";

  const API_BASE_URL = (window.SHOESTORE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
  const LOW_STOCK_THRESHOLD = 5;
  const PAGE_SIZE = 8;
  const state = {
    products: [],
    variants: [],
    search: "",
    category: "all",
    editingId: null,
    page: 1,
    view: "products",
    variantProduct: null,
    orders: [],
    orderFilter: "all",
    selectedOrder: null,
    availableVariants: []
  };
  const elements = {
    connectionStatus: document.querySelector("#connection-status"),
    totalProducts: document.querySelector("#total-products"),
    activeProducts: document.querySelector("#active-products"),
    lowStockProducts: document.querySelector("#low-stock-products"),
    inventoryValue: document.querySelector("#inventory-value"),
    productCount: document.querySelector("#product-count"),
    productTableBody: document.querySelector("#product-table-body"),
    resultsSummary: document.querySelector("#results-summary"),
    searchInput: document.querySelector("#search-input"),
    categoryFilter: document.querySelector("#category-filter"),
    productDialog: document.querySelector("#product-dialog"),
    productForm: document.querySelector("#product-form"),
    dialogTitle: document.querySelector("#dialog-title"),
    saveButton: document.querySelector("#save-product-button"),
    formError: document.querySelector("#form-error"),
    toast: document.querySelector("#toast"),
    pagination: document.querySelector(".pagination"),
    variantDialog: document.querySelector("#variant-dialog"),
    variantList: document.querySelector("#variant-list"),
    variantError: document.querySelector("#variant-error"),
    variantForm: document.querySelector("#variant-form"),
    orderDialog: document.querySelector("#order-dialog"),
    orderForm: document.querySelector("#order-form"),
    orderError: document.querySelector("#order-error"),
    orderItemsContainer: document.querySelector("#order-items-container"),
    orderTableBody: document.querySelector("#order-table-body"),
    orderCount: document.querySelector("#order-count"),
    ordersSummary: document.querySelector("#orders-summary"),
    orderFilter: document.querySelector("#order-status-filter"),
    orderDetailDialog: document.querySelector("#order-detail-dialog"),
    orderDetailContent: document.querySelector("#order-detail-content"),
    orderDetailActions: document.querySelector("#order-detail-actions"),
    orderDetailError: document.querySelector("#order-detail-error"),
    orderSaveButton: document.querySelector("#save-order-button")
  };
  const statusLabels = {
    PENDING: "Chờ xác nhận",
    CONFIRMED: "Đã xác nhận",
    PROCESSING: "Đang xử lý",
    SHIPPING: "Đang giao",
    DELIVERED: "Đã giao",
    CANCELLED: "Đã hủy"
  };
  const statusTransitions = {
    PENDING: ["CONFIRMED", "CANCELLED"],
    CONFIRMED: ["PROCESSING", "CANCELLED"],
    PROCESSING: ["SHIPPING", "CANCELLED"],
    SHIPPING: ["DELIVERED"],
    DELIVERED: [],
    CANCELLED: []
  };

  const currency = new Intl.NumberFormat("vi-VN", {
    style: "currency",
    currency: "VND",
    maximumFractionDigits: 0
  });

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;"
    })[character]);
  }

  async function apiRequest(path, options = {}) {
    let response;
    try {
      response = await fetch(`${API_BASE_URL}${path}`, {
        ...options,
        headers: {
          Accept: "application/json",
          ...(options.body ? { "Content-Type": "application/json" } : {}),
          ...options.headers
        }
      });
    } catch {
      throw new Error(`Không thể kết nối API tại ${API_BASE_URL}. Hãy kiểm tra Integration Service và cấu hình CORS.`);
    }

    if (!response.ok) {
      let detail = `Yêu cầu thất bại (${response.status})`;
      try {
        const payload = await response.json();
        if (typeof payload.detail === "string") detail = payload.detail;
        else if (payload.detail) detail = JSON.stringify(payload.detail);
      } catch {
        // Use the HTTP status message when the API returns no JSON body.
      }
      throw new Error(detail);
    }

    if (response.status === 204) return null;
    return response.json();
  }

  function setConnectionStatus(status, message) {
    elements.connectionStatus.className = `connection-status ${status}`;
    elements.connectionStatus.lastElementChild.textContent = message;
  }

  function filteredProducts() {
    const search = state.search.trim().toLocaleLowerCase("vi");
    return state.products.filter((product) => {
      const matchesSearch = !search || [
        product.name,
        product.description,
        product.id,
        product.category_id
      ].some((value) => String(value ?? "").toLocaleLowerCase("vi").includes(search));
      const matchesCategory = state.category === "all" || String(product.category_id) === state.category;
      return matchesSearch && matchesCategory;
    });
  }

  function updateSummary() {
    const count = state.products.length;
    const active = state.products.filter((product) => productStock(product) > 0).length;
    const lowStock = state.products.filter((product) => productStock(product) < LOW_STOCK_THRESHOLD).length;
    const inventoryValue = state.products.reduce(
      (total, product) => total + Number(product.price || 0) * productStock(product),
      0
    );

    elements.totalProducts.textContent = count.toLocaleString("vi-VN");
    elements.activeProducts.textContent = active.toLocaleString("vi-VN");
    elements.lowStockProducts.textContent = lowStock.toLocaleString("vi-VN");
    elements.inventoryValue.textContent = currency.format(inventoryValue);
    elements.productCount.textContent = count.toLocaleString("vi-VN");
  }

  function productStock(product) {
    const productVariants = state.variants.filter(
      (variant) => String(variant.product_id) === String(product.id)
    );
    return productVariants.length
      ? productVariants.reduce((total, variant) => total + Number(variant.stock || 0), 0)
      : Number(product.stock || 0);
  }

  function updateCategoryOptions() {
    const currentValue = state.category;
    const categories = [...new Set(state.products.map((product) => String(product.category_id)))].sort(
      (left, right) => Number(left) - Number(right)
    );
    elements.categoryFilter.innerHTML = '<option value="all">Tất cả danh mục</option>' +
      categories.map((categoryId) => `<option value="${escapeHtml(categoryId)}">Danh mục ${escapeHtml(categoryId)}</option>`).join("");
    if (categories.includes(currentValue)) elements.categoryFilter.value = currentValue;
    else {
      state.category = "all";
      elements.categoryFilter.value = "all";
    }
  }

  function renderProduct(product) {
    const stock = productStock(product);
    const statusClass = stock === 0 ? "status-out" : stock < LOW_STOCK_THRESHOLD ? "status-low" : "";
    const statusLabel = stock === 0 ? "Hết hàng" : stock < LOW_STOCK_THRESHOLD ? "Sắp hết" : "Đang bán";
    const stockClass = stock === 0 ? "stock-out" : stock < LOW_STOCK_THRESHOLD ? "stock-low" : "";
    const image = product.image_url
      ? `<img class="product-image" src="${escapeHtml(product.image_url)}" alt="${escapeHtml(product.name)}" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'product-placeholder',textContent:'👟','aria-hidden':'true'}))">`
      : '<div class="product-placeholder" aria-hidden="true">👟</div>';

    return `<tr>
      <td class="check-cell"><input type="checkbox" aria-label="Chọn ${escapeHtml(product.name)}" disabled></td>
      <td><div class="product-cell">${image}<div class="product-meta"><strong title="${escapeHtml(product.name)}">${escapeHtml(product.name)}</strong><span>Danh mục ${escapeHtml(product.category_id)}</span></div></div></td>
      <td><span class="product-code">SP-${String(product.id).padStart(4, "0")}</span></td>
      <td class="price-cell">${currency.format(Number(product.price))}</td>
      <td class="stock-cell ${stockClass}">${stock.toLocaleString("vi-VN")} đôi</td>
      <td><span class="status-badge ${statusClass}">${statusLabel}</span></td>
      <td class="action-cell"><div class="row-actions">
        <button class="row-action variant" type="button" data-action="variants" data-id="${escapeHtml(product.id)}" aria-label="Quản lý size ${escapeHtml(product.name)}" title="Quản lý size">Size</button>
        <button class="row-action" type="button" data-action="edit" data-id="${escapeHtml(product.id)}" aria-label="Sửa ${escapeHtml(product.name)}" title="Chỉnh sửa">✎</button>
        <button class="row-action delete" type="button" data-action="delete" data-id="${escapeHtml(product.id)}" aria-label="Xóa ${escapeHtml(product.name)}" title="Xóa">⌫</button>
      </div></td>
    </tr>`;
  }

  function renderProducts() {
    const products = filteredProducts();
    const pageCount = Math.max(1, Math.ceil(products.length / PAGE_SIZE));
    state.page = Math.min(state.page, pageCount);
    const pageProducts = products.slice((state.page - 1) * PAGE_SIZE, state.page * PAGE_SIZE);
    updateSummary();
    updateCategoryOptions();

    if (!products.length) {
      const hasFilters = state.search || state.category !== "all";
      elements.productTableBody.innerHTML = `<tr><td colspan="7"><div class="empty-state"><strong>${hasFilters ? "Không tìm thấy sản phẩm" : "Chưa có sản phẩm nào"}</strong><span>${hasFilters ? "Thử thay đổi từ khóa hoặc danh mục lọc." : "Thêm sản phẩm đầu tiên để bắt đầu quản lý cửa hàng."}</span></div></td></tr>`;
      elements.resultsSummary.textContent = hasFilters ? "Không có kết quả phù hợp" : "Chưa có sản phẩm";
      renderPagination(pageCount);
      return;
    }

    elements.productTableBody.innerHTML = pageProducts.map(renderProduct).join("");
    const firstItem = (state.page - 1) * PAGE_SIZE + 1;
    const lastItem = firstItem + pageProducts.length - 1;
    elements.resultsSummary.textContent = `Hiển thị ${firstItem}–${lastItem} trong tổng số ${products.length} sản phẩm`;
    renderPagination(pageCount);
  }

  function renderPagination(pageCount) {
    elements.pagination.innerHTML = `
      <button type="button" data-pagination="previous" ${state.page <= 1 ? "disabled" : ""} aria-label="Trang trước">‹</button>
      <button type="button" class="current-page" aria-current="page" aria-label="Trang ${state.page} trên ${pageCount}">${state.page}</button>
      <button type="button" data-pagination="next" ${state.page >= pageCount ? "disabled" : ""} aria-label="Trang sau">›</button>`;
  }

  async function loadProducts() {
    elements.productTableBody.innerHTML = '<tr><td colspan="7"><div class="loading-state"><span class="spinner"></span>Đang tải sản phẩm...</div></td></tr>';
    elements.resultsSummary.textContent = "Đang tải dữ liệu...";
    try {
      const [products, variants] = await Promise.all([
        apiRequest("/products?skip=0&limit=500"),
        apiRequest("/variants")
      ]);
      if (!Array.isArray(products) || !Array.isArray(variants)) {
        throw new Error("API trả về dữ liệu sản phẩm hoặc size không hợp lệ.");
      }
      state.products = products;
      state.variants = variants;
      setConnectionStatus("connected", "Đã kết nối");
      renderProducts();
    } catch (error) {
      setConnectionStatus("disconnected", "Mất kết nối");
      elements.productTableBody.innerHTML = `<tr><td colspan="7"><div class="error-state"><strong>Không thể tải sản phẩm</strong><span>${escapeHtml(error.message)}</span><button type="button" data-action="retry">Thử lại</button></div></td></tr>`;
      elements.resultsSummary.textContent = "Không thể tải dữ liệu";
      elements.totalProducts.textContent = "—";
      elements.activeProducts.textContent = "—";
      elements.lowStockProducts.textContent = "—";
      elements.inventoryValue.textContent = "—";
      elements.productCount.textContent = "—";
    }
  }

  function showToast(message) {
    elements.toast.textContent = message;
    elements.toast.classList.add("visible");
    window.clearTimeout(showToast.timeout);
    showToast.timeout = window.setTimeout(() => elements.toast.classList.remove("visible"), 3200);
  }

  function openDialog(product = null) {
    state.editingId = product ? product.id : null;
    elements.productForm.reset();
    elements.formError.hidden = true;
    elements.formError.textContent = "";
    elements.dialogTitle.textContent = product ? "Chỉnh sửa sản phẩm" : "Thêm sản phẩm";
    elements.saveButton.textContent = product ? "Lưu thay đổi" : "Lưu sản phẩm";

    if (product) {
      for (const [field, value] of Object.entries(product)) {
        const input = elements.productForm.elements.namedItem(field);
        if (input) input.value = value ?? "";
      }
    } else {
      elements.productForm.elements.namedItem("stock").value = "0";
    }
    elements.productDialog.showModal();
    elements.productForm.elements.namedItem("name").focus();
  }

  function closeDialog() {
    if (elements.productDialog.open) elements.productDialog.close();
  }

  async function saveProduct(event) {
    event.preventDefault();
    if (!elements.productForm.reportValidity()) return;

    const form = new FormData(elements.productForm);
    const product = {
      name: String(form.get("name")).trim(),
      price: Number(form.get("price")),
      stock: Number(form.get("stock")),
      category_id: Number(form.get("category_id")),
      image_url: String(form.get("image_url")).trim() || null,
      description: String(form.get("description")).trim() || null
    };

    if (!product.name || !Number.isFinite(product.price) || product.price < 0 ||
        !Number.isInteger(product.stock) || product.stock < 0 ||
        !Number.isInteger(product.category_id) || product.category_id < 1) {
      elements.formError.textContent = "Vui lòng kiểm tra tên, giá, số lượng và mã danh mục.";
      elements.formError.hidden = false;
      return;
    }

    elements.saveButton.disabled = true;
    elements.saveButton.textContent = "Đang lưu...";
    elements.formError.hidden = true;
    const isEditing = state.editingId !== null;

    try {
      const path = isEditing ? `/products/${encodeURIComponent(state.editingId)}` : "/products";
      await apiRequest(path, { method: isEditing ? "PUT" : "POST", body: JSON.stringify(product) });
      closeDialog();
      await loadProducts();
      showToast(isEditing ? "Đã cập nhật sản phẩm." : "Đã thêm sản phẩm mới.");
    } catch (error) {
      elements.formError.textContent = error.message;
      elements.formError.hidden = false;
    } finally {
      elements.saveButton.disabled = false;
      elements.saveButton.textContent = isEditing ? "Lưu thay đổi" : "Lưu sản phẩm";
    }
  }

  async function deleteProduct(productId) {
    const product = state.products.find((item) => String(item.id) === String(productId));
    if (!product || !window.confirm(`Bạn có chắc muốn xóa "${product.name}" không?`)) return;

    try {
      await apiRequest(`/products/${encodeURIComponent(productId)}`, { method: "DELETE" });
      await loadProducts();
      showToast("Đã xóa sản phẩm.");
    } catch (error) {
      showToast(`Không thể xóa sản phẩm: ${error.message}`);
    }
  }

  function setView(view) {
    state.view = view;
    document.querySelectorAll("[data-view-panel]").forEach((section) => {
      section.hidden = section.dataset.viewPanel !== view;
    });
    document.querySelectorAll(".sidebar-nav [data-view]").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === view);
    });
    document.querySelector(".breadcrumbs strong").textContent = view === "orders" ? "Đơn hàng" : "Sản phẩm";
    if (view === "orders") loadOrders();
  }

  function renderVariants(variants) {
    if (!variants.length) {
      elements.variantList.innerHTML = '<div class="variant-empty">Sản phẩm này chưa có size. Thêm size bên dưới để quản lý tồn kho và nhận đơn.</div>';
      return;
    }
    elements.variantList.innerHTML = variants.map((variant) => `
      <div class="variant-row" data-id="${escapeHtml(variant.id)}">
        <strong>Size ${escapeHtml(variant.size)}</strong>
        <span>${Number(variant.stock).toLocaleString("vi-VN")} đôi</span>
        <button type="button" data-variant-action="edit">Sửa</button>
        <button class="delete" type="button" data-variant-action="delete">Xóa</button>
      </div>`).join("");
  }

  async function loadVariants(productId) {
    elements.variantList.innerHTML = '<div class="loading-state"><span class="spinner"></span>Đang tải size...</div>';
    try {
      const variants = await apiRequest(`/products/${encodeURIComponent(productId)}/variants`);
      renderVariants(variants);
    } catch (error) {
      elements.variantList.innerHTML = `<div class="error-state">${escapeHtml(error.message)}</div>`;
    }
  }

  async function openVariants(product) {
    state.variantProduct = product;
    elements.variantDialog.querySelector("#variant-product-name").textContent = product.name;
    elements.variantForm.reset();
    elements.variantForm.elements.namedItem("stock").value = "0";
    elements.variantError.hidden = true;
    elements.variantDialog.showModal();
    await loadVariants(product.id);
  }

  async function saveVariant(event) {
    event.preventDefault();
    const size = String(new FormData(elements.variantForm).get("size")).trim();
    const stock = Number(new FormData(elements.variantForm).get("stock"));
    if (!size || !Number.isInteger(stock) || stock < 0) return;
    const button = elements.variantForm.querySelector('button[type="submit"]');
    button.disabled = true;
    elements.variantError.hidden = true;
    try {
      await apiRequest(`/products/${encodeURIComponent(state.variantProduct.id)}/variants`, {
        method: "POST",
        body: JSON.stringify({ size, stock })
      });
      elements.variantForm.reset();
      elements.variantForm.elements.namedItem("stock").value = "0";
      await loadVariants(state.variantProduct.id);
      await loadProducts();
      showToast(`Đã thêm size ${size}.`);
    } catch (error) {
      elements.variantError.textContent = error.message;
      elements.variantError.hidden = false;
    } finally {
      button.disabled = false;
    }
  }

  async function handleVariantAction(event) {
    const button = event.target.closest("[data-variant-action]");
    if (!button) return;
    const row = button.closest(".variant-row");
    try {
      const variants = await apiRequest(`/products/${encodeURIComponent(state.variantProduct.id)}/variants`);
      const item = variants.find((entry) => String(entry.id) === row.dataset.id);
      if (!item) throw new Error("Không tìm thấy size này. Hãy tải lại danh sách.");

      if (button.dataset.variantAction === "delete") {
        if (!window.confirm(`Xóa size ${item.size}?`)) return;
        await apiRequest(`/variants/${encodeURIComponent(item.id)}`, { method: "DELETE" });
        showToast(`Đã xóa size ${item.size}.`);
      } else {
        const size = window.prompt("Size mới:", item.size);
        if (size === null) return;
        const stock = window.prompt("Số lượng tồn kho:", String(item.stock));
        if (stock === null) return;
        if (!size.trim() || !/^\d+$/.test(stock) || Number(stock) < 0) {
          throw new Error("Size không được để trống và tồn kho phải là số nguyên không âm.");
        }
        await apiRequest(`/variants/${encodeURIComponent(item.id)}`, {
          method: "PUT",
          body: JSON.stringify({ size: size.trim(), stock: Number(stock) })
        });
        showToast("Đã cập nhật size.");
      }
      await loadVariants(state.variantProduct.id);
      await loadProducts();
    } catch (error) {
      elements.variantError.textContent = error.message;
      elements.variantError.hidden = false;
    }
  }

  function renderOrders() {
    const orders = state.orderFilter === "all"
      ? state.orders
      : state.orders.filter((order) => order.status === state.orderFilter);
    elements.orderCount.textContent = state.orders.length.toLocaleString("vi-VN");
    elements.ordersSummary.textContent = `Hiển thị ${orders.length} trong tổng số ${state.orders.length} đơn hàng`;
    if (!orders.length) {
      elements.orderTableBody.innerHTML = `<tr><td colspan="6"><div class="empty-state"><strong>${state.orders.length ? "Không có đơn hàng phù hợp" : "Chưa có đơn hàng"}</strong><span>${state.orders.length ? "Thử chọn trạng thái khác." : "Các đơn hàng sẽ xuất hiện tại đây."}</span></div></td></tr>`;
      return;
    }
    elements.orderTableBody.innerHTML = orders.map((order) => {
      const createdAt = order.created_at ? new Date(order.created_at).toLocaleString("vi-VN") : "—";
      const statusClass = String(order.status).toLowerCase();
      return `<tr>
        <td><span class="product-code">#${escapeHtml(order.id)}</span></td>
        <td><div class="product-meta"><strong>${escapeHtml(order.customer_name)}</strong><span>${escapeHtml(order.phone)}</span></div></td>
        <td>${escapeHtml(createdAt)}</td>
        <td class="price-cell">${currency.format(Number(order.total_amount))}</td>
        <td><span class="order-status status-${escapeHtml(statusClass)}">${escapeHtml(statusLabels[order.status] || order.status)}</span></td>
        <td class="action-cell"><button class="row-action" type="button" data-order-action="details" data-id="${escapeHtml(order.id)}" aria-label="Chi tiết đơn hàng ${escapeHtml(order.id)}">Chi tiết</button></td>
      </tr>`;
    }).join("");
  }

  async function loadOrders() {
    elements.orderTableBody.innerHTML = '<tr><td colspan="6"><div class="loading-state"><span class="spinner"></span>Đang tải đơn hàng...</div></td></tr>';
    elements.ordersSummary.textContent = "Đang tải dữ liệu...";
    try {
      const orders = await apiRequest("/orders?skip=0&limit=500");
      if (!Array.isArray(orders)) throw new Error("API trả về danh sách đơn hàng không hợp lệ.");
      state.orders = orders;
      renderOrders();
    } catch (error) {
      elements.orderTableBody.innerHTML = `<tr><td colspan="6"><div class="error-state"><strong>Không thể tải đơn hàng</strong><span>${escapeHtml(error.message)}</span><button type="button" data-order-action="retry">Thử lại</button></div></td></tr>`;
      elements.ordersSummary.textContent = "Không thể tải dữ liệu";
    }
  }

  async function openOrderDialog() {
    elements.orderForm.reset();
    elements.orderItemsContainer.innerHTML = `
      <div class="order-item-line">
        <select name="variant_id" required aria-label="Sản phẩm và size"><option value="">Đang tải size...</option></select>
        <input name="quantity" type="number" min="1" step="1" value="1" required aria-label="Số lượng">
      </div>`;
    elements.orderError.hidden = true;
    elements.orderDialog.showModal();
    try {
      const variants = await apiRequest("/variants");
      if (!Array.isArray(variants)) throw new Error("API trả về danh sách size không hợp lệ.");
      state.availableVariants = variants;
      updateOrderVariantSelects();
    } catch (error) {
      elements.orderError.textContent = error.message;
      elements.orderError.hidden = false;
    }
  }

  function updateOrderVariantSelects() {
    const options = state.availableVariants.length
      ? '<option value="">Chọn sản phẩm và size</option>' + state.availableVariants.map((variant) =>
        `<option value="${escapeHtml(variant.id)}" ${Number(variant.stock) < 1 ? "disabled" : ""}>${escapeHtml(variant.product_name)} · size ${escapeHtml(variant.size)} · còn ${Number(variant.stock)}</option>`
      ).join("")
      : '<option value="">Chưa có size nào. Hãy thêm size cho sản phẩm trước.</option>';
    elements.orderItemsContainer.querySelectorAll('select[name="variant_id"]').forEach((select) => {
      const selectedValue = select.value;
      select.innerHTML = options;
      if (state.availableVariants.some((variant) => String(variant.id) === selectedValue)) {
        select.value = selectedValue;
      }
    });
  }

  function addOrderItemRow() {
    const row = document.createElement("div");
    row.className = "order-item-line";
    row.innerHTML = `
      <select name="variant_id" required aria-label="Sản phẩm và size"></select>
      <input name="quantity" type="number" min="1" step="1" value="1" required aria-label="Số lượng">
      <button class="remove-order-item" type="button" aria-label="Xóa dòng sản phẩm">×</button>`;
    elements.orderItemsContainer.append(row);
    updateOrderVariantSelects();
  }

  async function submitOrder(event) {
    event.preventDefault();
    if (!elements.orderForm.reportValidity()) return;
    const data = new FormData(elements.orderForm);
    const payload = {
      customer_name: String(data.get("customer_name")).trim(),
      phone: String(data.get("phone")).trim(),
      email: String(data.get("email")).trim(),
      shipping_address: String(data.get("shipping_address")).trim(),
      items: [...elements.orderItemsContainer.querySelectorAll(".order-item-line")].map((row) => ({
        variant_id: Number(row.querySelector('[name="variant_id"]').value),
        quantity: Number(row.querySelector('[name="quantity"]').value)
      }))
    };
    elements.orderSaveButton.disabled = true;
    elements.orderError.hidden = true;
    try {
      const result = await apiRequest("/orders", { method: "POST", body: JSON.stringify(payload) });
      elements.orderDialog.close();
      await loadProducts();
      setView("orders");
      showToast(`Đã tạo đơn hàng #${result.order_id}.`);
    } catch (error) {
      elements.orderError.textContent = error.message;
      elements.orderError.hidden = false;
    } finally {
      elements.orderSaveButton.disabled = false;
    }
  }

  async function openOrderDetails(orderId) {
    elements.orderDetailError.hidden = true;
    elements.orderDetailContent.innerHTML = '<div class="loading-state"><span class="spinner"></span>Đang tải chi tiết...</div>';
    elements.orderDetailDialog.showModal();
    try {
      const order = await apiRequest(`/orders/${encodeURIComponent(orderId)}`);
      state.selectedOrder = order;
      const date = order.created_at ? new Date(order.created_at).toLocaleString("vi-VN") : "—";
      elements.orderDetailContent.innerHTML = `
        <div class="order-detail-grid">
          <div class="order-detail-item"><span>Khách hàng</span><strong>${escapeHtml(order.customer_name)}</strong></div>
          <div class="order-detail-item"><span>Điện thoại / email</span><strong>${escapeHtml(order.phone)} · ${escapeHtml(order.email)}</strong></div>
          <div class="order-detail-item"><span>Địa chỉ giao hàng</span><strong>${escapeHtml(order.shipping_address)}</strong></div>
          <div class="order-detail-item"><span>Ngày tạo</span><strong>${escapeHtml(date)}</strong></div>
          <div class="order-detail-item"><span>Trạng thái</span><strong>${escapeHtml(statusLabels[order.status] || order.status)}</strong></div>
          <div class="order-detail-item"><span>Tổng cộng</span><strong>${currency.format(Number(order.total_amount))}</strong></div>
        </div>
        <div class="order-items"><h3>Sản phẩm đặt mua</h3>${(order.items || []).map((item) => `<div class="order-item-row"><span>${escapeHtml(item.product_name)} · size ${escapeHtml(item.size)} × ${Number(item.quantity)}</span><strong>${currency.format(Number(item.subtotal))}</strong></div>`).join("") || '<div class="variant-empty">Không có sản phẩm trong đơn.</div>'}</div>
        <div class="order-history"><h3>Lịch sử trạng thái</h3>${(order.status_history || []).map((entry) => `<div class="order-history-entry">${escapeHtml(statusLabels[entry.new_status] || entry.new_status)} · ${escapeHtml(new Date(entry.changed_at).toLocaleString("vi-VN"))}</div>`).join("") || '<div class="order-history-entry">Chưa có lịch sử.</div>'}</div>`;
      renderOrderDetailActions(order);
    } catch (error) {
      elements.orderDetailContent.innerHTML = "";
      elements.orderDetailError.textContent = error.message;
      elements.orderDetailError.hidden = false;
    }
  }

  function renderOrderDetailActions(order) {
    elements.orderDetailActions.innerHTML = '<button class="secondary-button" type="button" data-close-dialog="order-detail-dialog">Đóng</button>';
    const transitions = statusTransitions[order.status] || [];
    if (!transitions.length) return;
    const select = document.createElement("select");
    select.id = "next-order-status";
    select.setAttribute("aria-label", "Trạng thái tiếp theo");
    select.innerHTML = transitions.map((status) => `<option value="${status}">${statusLabels[status]}</option>`).join("");
    const button = document.createElement("button");
    button.className = "primary-button";
    button.type = "button";
    button.dataset.orderAction = "update-status";
    button.textContent = "Cập nhật trạng thái";
    elements.orderDetailActions.append(select, button);
  }

  async function updateOrderStatus() {
    const order = state.selectedOrder;
    const status = document.querySelector("#next-order-status")?.value;
    if (!order || !status) return;
    try {
      await apiRequest(`/orders/${encodeURIComponent(order.id)}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status })
      });
      await loadOrders();
      await openOrderDetails(order.id);
      showToast(`Đã cập nhật trạng thái đơn #${order.id}.`);
    } catch (error) {
      elements.orderDetailError.textContent = error.message;
      elements.orderDetailError.hidden = false;
    }
  }

  document.querySelector("#add-product-button").addEventListener("click", () => openDialog());
  document.querySelector("#close-dialog-button").addEventListener("click", closeDialog);
  document.querySelector("#cancel-dialog-button").addEventListener("click", closeDialog);
  document.querySelector("#refresh-button").addEventListener("click", loadProducts);
  elements.productForm.addEventListener("submit", saveProduct);
  elements.variantForm.addEventListener("submit", saveVariant);
  elements.variantList.addEventListener("click", handleVariantAction);
  elements.orderForm.addEventListener("submit", submitOrder);
  document.querySelector("#add-order-button").addEventListener("click", openOrderDialog);
  document.querySelector("#add-order-item-button").addEventListener("click", addOrderItemRow);
  elements.orderItemsContainer.addEventListener("click", (event) => {
    const removeButton = event.target.closest(".remove-order-item");
    if (removeButton && elements.orderItemsContainer.querySelectorAll(".order-item-line").length > 1) {
      removeButton.closest(".order-item-line").remove();
    }
  });
  document.querySelector("#refresh-orders-button").addEventListener("click", loadOrders);
  elements.orderFilter.addEventListener("change", (event) => {
    state.orderFilter = event.target.value;
    renderOrders();
  });
  document.querySelectorAll(".sidebar-nav [data-view]").forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.view));
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-close-dialog]");
    if (button) document.getElementById(button.dataset.closeDialog).close();
  });
  elements.orderTableBody.addEventListener("click", (event) => {
    const button = event.target.closest("[data-order-action]");
    if (!button) return;
    if (button.dataset.orderAction === "retry") loadOrders();
    if (button.dataset.orderAction === "details") openOrderDetails(button.dataset.id);
  });
  elements.orderDetailActions.addEventListener("click", (event) => {
    if (event.target.closest('[data-order-action="update-status"]')) updateOrderStatus();
  });
  elements.searchInput.addEventListener("input", (event) => {
    state.search = event.target.value;
    state.page = 1;
    renderProducts();
  });
  elements.categoryFilter.addEventListener("change", (event) => {
    state.category = event.target.value;
    state.page = 1;
    renderProducts();
  });
  elements.pagination.addEventListener("click", (event) => {
    const button = event.target.closest("[data-pagination]");
    if (!button || button.disabled) return;
    state.page += button.dataset.page === "next" ? 1 : -1;
    renderProducts();
  });
  elements.productTableBody.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    if (button.dataset.action === "retry") loadProducts();
    if (button.dataset.action === "edit") {
      const product = state.products.find((item) => String(item.id) === button.dataset.id);
      if (product) openDialog(product);
    }
    if (button.dataset.action === "delete") deleteProduct(button.dataset.id);
    if (button.dataset.action === "variants") {
      const product = state.products.find((item) => String(item.id) === button.dataset.id);
      if (product) openVariants(product);
    }
  });
  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      elements.searchInput.focus();
    }
  });
  elements.productDialog.addEventListener("click", (event) => {
    if (event.target === elements.productDialog) closeDialog();
  });
  [elements.variantDialog, elements.orderDialog, elements.orderDetailDialog].forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  loadProducts();
})();