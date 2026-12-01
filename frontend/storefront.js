const isLocalDirect = window.location.protocol === 'file:' ||
  (window.location.port !== '5173' && window.location.port !== '5174' && window.location.port !== '8000' && window.location.port !== '');
const API_BASE = isLocalDirect ? 'http://127.0.0.1:8000' : '/api';
const FALLBACK_IMAGE = '/storage/images/product-nike.png';
const CART_STORAGE_KEY = 'shoe-store-cart';
const CUSTOMER_TOKEN_KEY = 'shoe-store-customer-token';
const LAST_ORDER_KEY = 'shoe-store-last-order';
const homeTemplate = document.getElementById('storefront-main').innerHTML;

const state = {
  products: [],
  categories: [],
  variantsByProduct: new Map(),
  route: { name: 'home' },
  search: '',
  cart: loadCart(),
  customerOrders: [],
  selectedVariantId: null,
  catalogLoaded: false,
  catalogError: '',
  accessToken: sessionStorage.getItem(CUSTOMER_TOKEN_KEY) || '',
  authUser: null,
  passwordResetEmail: '',
  passwordResetCode: '',
  emailChangeTarget: '',
  orderNotifications: null,
  paymentMethod: 'COD',
  momoPaid: false,
};

const escapeHtml = (value = '') => String(value ?? '').replace(/[&<>'"]/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#039;', '"': '&quot;',
}[char]));

const formatCurrency = (amount) => new Intl.NumberFormat('vi-VN', {
  style: 'currency',
  currency: 'VND',
  maximumFractionDigits: 0,
}).format(Number(amount || 0));

const PASSWORD_HINT_TEXT = 'Từ 8–128 ký tự, gồm chữ hoa, chữ thường, số và ký tự đặc biệt, không chứa khoảng trắng.';

function validatePasswordStrength(password) {
  const value = String(password || '');
  if (value.length < 8 || value.length > 128) return 'Mật khẩu phải từ 8 đến 128 ký tự.';
  if (/\s/.test(value)) return 'Mật khẩu không được chứa khoảng trắng.';
  if (!/[A-Z]/.test(value)) return 'Mật khẩu phải có ít nhất 1 chữ cái in hoa.';
  if (!/[a-z]/.test(value)) return 'Mật khẩu phải có ít nhất 1 chữ cái in thường.';
  if (!/\d/.test(value)) return 'Mật khẩu phải có ít nhất 1 chữ số.';
  if (!/[^A-Za-z0-9\s]/.test(value)) return 'Mật khẩu phải có ít nhất 1 ký tự đặc biệt.';
  return '';
}

function loadCart() {
  try {
    const stored = JSON.parse(localStorage.getItem(CART_STORAGE_KEY) || '[]');
    return Array.isArray(stored) ? stored.filter((item) =>
      Number.isInteger(item.variant_id) && Number.isInteger(item.product_id) &&
      Number.isInteger(item.quantity) && item.quantity > 0
    ) : [];
  } catch (error) {
    console.warn('Không thể đọc giỏ hàng đã lưu:', error);
    return [];
  }
}

function saveCart() {
  localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(state.cart));
  renderCartCount();
}

async function apiRequest(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(state.accessToken ? { Authorization: `Bearer ${state.accessToken}` } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    let message = `Máy chủ trả về lỗi (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === 'string') {
        message = body.detail;
      } else if (Array.isArray(body.detail)) {
        message = body.detail
          .map((item) => String(item?.msg || '').replace(/^Value error,\s*/i, ''))
          .filter(Boolean)
          .join('; ') || message;
      } else if (body.detail) {
        message = JSON.stringify(body.detail);
      }
    } catch (error) {
      console.warn('Không thể đọc nội dung lỗi từ máy chủ:', error);
    }
    throw new Error(message);
  }
  return response.json();
}

function resolveImage(path) {
  if (!path) return FALLBACK_IMAGE;
  if (/^https?:\/\//i.test(path)) return path;
  if (path.startsWith('/storage/')) return path;
  if (path.startsWith('/')) return `/storage${path}`;
  return `/storage/${path.replace(/^\.?\//, '')}`;
}

function showToast(message, type = 'success') {
  const toast = document.createElement('div');
  toast.className = `toast${type === 'error' ? ' error' : ''}`;
  toast.textContent = message;
  document.getElementById('toast-region').append(toast);
  window.setTimeout(() => toast.remove(), 3500);
}

function parseRoute() {
  const route = window.location.hash.replace(/^#\/?/, '');
  if (!route || route === 'about') return { name: route === 'about' ? 'about' : 'home' };
  const [name, id] = route.split('/');
  if (name === 'products') return { name: 'products' };
  if (name === 'my-orders') return { name: 'my-orders' };
  if (name === 'category' && /^\d+$/.test(id || '')) return { name, id: Number(id) };
  if (name === 'product' && /^\d+$/.test(id || '')) return { name, id: Number(id) };
  if (name === 'cart' || name === 'checkout') return { name };
  if (name === 'order-success' && /^\d+$/.test(id || '')) return { name, id };
  return { name: 'not-found' };
}

function setActiveNavigation() {
  document.querySelectorAll('.main-nav .nav-link').forEach((link) => {
    const route = link.getAttribute('href');
    const active = (route === '#/' && state.route.name === 'home') ||
      (route === '#/about' && state.route.name === 'about') ||
      (route === '#/my-orders' && state.route.name === 'my-orders') ||
      (route === '#/products' && ['products', 'category', 'product'].includes(state.route.name));
    link.classList.toggle('active', active);
  });
}

function renderCartCount() {
  const count = state.cart.reduce((total, item) => total + item.quantity, 0);
  document.getElementById('cart-count').textContent = count > 99 ? '99+' : String(count);
  document.getElementById('open-cart').setAttribute('aria-label', `Giỏ hàng, ${count} sản phẩm`);
}

function renderAccountButton() {
  const button = document.getElementById('open-account');
  const label = document.getElementById('account-button-label');
  if (!button || !label) return;
  if (state.authUser) {
    label.textContent = state.authUser.full_name || state.authUser.username;
    button.setAttribute('aria-label', `Tài khoản ${label.textContent}`);
  } else {
    label.textContent = 'Đăng nhập';
    button.setAttribute('aria-label', 'Đăng nhập tài khoản');
  }
}

function openAccountModal(mode = 'login') {
  const user = state.authUser;
  if (user && mode === 'edit-profile') {
    document.getElementById('modal-root').innerHTML = `
      <div class="account-modal" role="dialog" aria-modal="true" aria-labelledby="account-title">
        <div class="account-modal-header">
          <div>
            <p class="eyebrow"><span class="eyebrow-line"></span> THÔNG TIN TÀI KHOẢN</p>
            <h2 id="account-title">Cập nhật hồ sơ</h2>
          </div>
          <button class="icon-button" type="button" data-close-modal aria-label="Đóng">×</button>
        </div>
        <form id="customer-profile-form" class="account-form profile-form">
          <div class="form-field"><label for="profile-full-name">Họ và tên</label><input id="profile-full-name" name="full_name" required minlength="1" maxlength="200" value="${escapeHtml(user.full_name)}" autocomplete="name" /></div>
          <div class="form-field"><label for="profile-username">Tên đăng nhập</label><input id="profile-username" name="username" required minlength="3" maxlength="50" pattern="[a-zA-Z0-9_.-]+" value="${escapeHtml(user.username)}" autocomplete="username" /></div>
          <div class="form-field"><label for="profile-phone">Số điện thoại</label><input id="profile-phone" name="phone" type="tel" maxlength="30" value="${escapeHtml(user.phone || '')}" autocomplete="tel" /></div>
          <div class="form-field"><label for="profile-address">Địa chỉ</label><textarea id="profile-address" name="address" maxlength="500" autocomplete="street-address">${escapeHtml(user.address || '')}</textarea></div>
          <button class="account-submit" type="submit">Lưu thông tin</button>
        </form>
        ${user.role === 'CUSTOMER' ? `
          <section class="email-change-section">
            <p class="eyebrow"><span class="eyebrow-line"></span> ĐỊA CHỈ EMAIL</p>
            <p class="current-email">Email hiện tại: <strong>${escapeHtml(user.email)}</strong></p>
            ${state.emailChangeTarget ? `
              <form id="email-change-confirm-form" class="account-form">
                <p class="otp-hint">Nhập mã 6 số đã gửi tới <strong>${escapeHtml(state.emailChangeTarget)}</strong>.</p>
                <div class="form-field"><label for="email-change-code">Mã OTP</label><input id="email-change-code" name="code" required inputmode="numeric" pattern="[0-9]{6}" minlength="6" maxlength="6" autocomplete="one-time-code" /></div>
                <button class="account-submit" type="submit">Xác nhận email mới</button>
              </form>
            ` : `
              <form id="email-change-request-form" class="account-form">
                <div class="form-field"><label for="new-account-email">Email mới</label><input id="new-account-email" name="email" type="email" required maxlength="254" autocomplete="email" /></div>
                <button class="account-submit" type="submit">Gửi mã xác nhận</button>
              </form>
            `}
          </section>
        ` : ''}
        <button class="text-link account-back-button" type="button" data-account-profile>Quay lại tài khoản</button>
      </div>
    `;
    return;
  }
  if (user) {
    document.getElementById('modal-root').innerHTML = `
      <div class="account-modal" role="dialog" aria-modal="true" aria-labelledby="account-title">
        <div class="size-modal-heading">
          <div>
            <p class="eyebrow"><span class="eyebrow-line"></span> TÀI KHOẢN CỦA BẠN</p>
            <h2 id="account-title">${escapeHtml(user.full_name || user.username)}</h2>
            <p>@${escapeHtml(user.username)} · ${user.role === 'CUSTOMER' ? 'Khách hàng' : 'Quản trị viên'}</p>
          </div>
          <button class="icon-button" type="button" data-close-modal aria-label="Đóng">×</button>
        </div>
        <div class="account-details">
          <div><span>Email</span><strong>${escapeHtml(user.email)}</strong></div>
          ${user.phone ? `<div><span>Điện thoại</span><strong>${escapeHtml(user.phone)}</strong></div>` : ''}
          ${user.address ? `<div><span>Địa chỉ</span><strong>${escapeHtml(user.address)}</strong></div>` : ''}
        </div>
        ${user.role === 'CUSTOMER' ? '<button class="account-submit" type="button" data-account-edit>Cập nhật hồ sơ</button>' : ''}
        ${user.role === 'CUSTOMER' ? '<button class="account-submit" type="button" data-account-orders>Đơn hàng của tôi</button>' : ''}
        <button class="account-submit logout-button" type="button" data-account-action="logout">Đăng xuất</button>
      </div>
    `;
    return;
  }

  document.getElementById('modal-root').innerHTML = `
    <div class="account-modal" role="dialog" aria-modal="true" aria-labelledby="account-title">
      <div class="account-modal-header">
        <div>
          <p class="eyebrow"><span class="eyebrow-line"></span> SHOE STORE ACCOUNT</p>
          <h2 id="account-title">${mode === 'register' ? 'Tạo tài khoản' : mode === 'forgot-password' ? 'Lấy lại mật khẩu' : mode === 'reset-password' ? 'Xác nhận mã OTP' : mode === 'set-password' ? 'Đổi mật khẩu' : 'Chào mừng trở lại'}</h2>
        </div>
        <button class="icon-button" type="button" data-close-modal aria-label="Đóng">×</button>
      </div>
      <div class="account-tabs" role="tablist">
        <button type="button" role="tab" data-account-mode="login" class="${mode === 'login' ? 'active' : ''}" aria-selected="${mode === 'login'}">Đăng nhập</button>
        <button type="button" role="tab" data-account-mode="register" class="${mode === 'register' ? 'active' : ''}" aria-selected="${mode === 'register'}">Đăng ký</button>
      </div>
      ${mode === 'login' ? `
        <form id="customer-login-form" class="account-form">
          <div class="form-field"><label for="account-username">Tên đăng nhập</label><input id="account-username" name="username" required minlength="3" maxlength="50" autocomplete="username" /></div>
          <div class="form-field"><label for="account-password">Mật khẩu</label><input id="account-password" name="password" type="password" required minlength="1" maxlength="128" autocomplete="current-password" /></div>
          <button class="account-submit" type="submit">Đăng nhập</button>
          <button class="text-link forgot-password-link" type="button" data-account-mode="forgot-password">Quên mật khẩu?</button>
        </form>
      ` : mode === 'register' ? `
        <form id="customer-register-form" class="account-form">
          <div class="form-field"><label for="register-name">Họ và tên *</label><input id="register-name" name="full_name" required minlength="1" maxlength="200" autocomplete="name" /></div>
          <div class="form-field"><label for="register-username">Tên đăng nhập *</label><input id="register-username" name="username" required minlength="3" maxlength="50" pattern="[a-zA-Z0-9_.-]+" autocomplete="username" /></div>
          <div class="form-field"><label for="register-email">Email *</label><input id="register-email" name="email" type="email" required maxlength="254" autocomplete="email" /></div>
          <div class="form-field"><label for="register-password">Mật khẩu *</label><input id="register-password" name="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password" /><small class="field-hint">${PASSWORD_HINT_TEXT}</small></div>
          <div class="form-field"><label for="register-phone">Số điện thoại</label><input id="register-phone" name="phone" type="tel" maxlength="30" autocomplete="tel" /></div>
          <button class="account-submit" type="submit">Tạo tài khoản</button>
        </form>
      ` : mode === 'forgot-password' ? `
        <form id="password-reset-request-form" class="account-form">
          <p class="otp-hint">Nhập email đã đăng ký. Nếu có tài khoản khách hàng, mã OTP sẽ được gửi tới email đó.</p>
          <div class="form-field"><label for="password-reset-email">Email</label><input id="password-reset-email" name="email" type="email" required maxlength="254" autocomplete="email" value="${escapeHtml(state.passwordResetEmail)}" /></div>
          <button class="account-submit" type="submit">Gửi mã OTP</button>
        </form>
      ` : mode === 'reset-password' ? `
        <form id="password-reset-confirm-form" class="account-form">
          <p class="otp-hint">Nhập mã OTP 6 số đã gửi tới email của bạn. Mã có hiệu lực trong 10 phút.</p>
          <div class="form-field"><label for="password-reset-email-confirm">Email</label><input id="password-reset-email-confirm" name="email" type="email" required readonly value="${escapeHtml(state.passwordResetEmail)}" /></div>
          <div class="form-field"><label for="password-reset-code">Mã OTP</label><input id="password-reset-code" name="code" required inputmode="numeric" pattern="[0-9]{6}" minlength="6" maxlength="6" autocomplete="one-time-code" value="${escapeHtml(state.passwordResetCode)}" /></div>
          <button class="account-submit" type="submit">Xác nhận OTP</button>
          <button class="text-link forgot-password-link" type="button" data-account-mode="forgot-password">Gửi lại mã OTP</button>
        </form>
      ` : `
        <form id="password-reset-new-password-form" class="account-form">
          <p class="otp-hint">Mã OTP đã được xác nhận. ${PASSWORD_HINT_TEXT}</p>
          <div class="form-field"><label for="password-reset-new-password">Mật khẩu mới</label><input id="password-reset-new-password" name="new_password" type="password" required minlength="8" maxlength="128" autocomplete="new-password" /></div>
          <button class="account-submit" type="submit">Đổi mật khẩu</button>
          <button class="text-link account-back-button" type="button" data-account-mode="reset-password">Quay lại nhập mã OTP</button>
        </form>
      `}
    </div>
  `;
}

function closeAccountModal() {
  document.getElementById('modal-root').innerHTML = '';
}

async function loginCustomer(form) {
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    const formData = new FormData(form);
    const result = await apiRequest('/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        username: String(formData.get('username')).trim(),
        password: String(formData.get('password')),
      }),
    });
    state.accessToken = result.access_token;
    state.authUser = result.user;
    sessionStorage.setItem(CUSTOMER_TOKEN_KEY, state.accessToken);
    renderAccountButton();
    closeAccountModal();
    showToast(`Xin chào, ${state.authUser.full_name || state.authUser.username}!`);
    if (['checkout', 'my-orders'].includes(parseRoute().name)) {
      renderRoute({ scroll: false });
    }
  } catch (error) {
    showToast(error.message || 'Đăng nhập thất bại', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function registerCustomer(form) {
  const formData = new FormData(form);
  const password = String(formData.get('password') || '');
  const passwordError = validatePasswordStrength(password);
  if (passwordError) {
    showToast(passwordError, 'error');
    form.querySelector('[name="password"]')?.focus();
    return;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    await apiRequest('/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        full_name: String(formData.get('full_name')).trim(),
        username: String(formData.get('username')).trim(),
        email: String(formData.get('email')).trim(),
        password,
        phone: String(formData.get('phone')).trim() || null,
      }),
    });
    openAccountModal('login');
    showToast('Tạo tài khoản thành công. Hãy đăng nhập.');
  } catch (error) {
    showToast(error.message || 'Không thể tạo tài khoản', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function updateCustomerProfile(form) {
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    const formData = new FormData(form);
    state.authUser = await apiRequest('/auth/me', {
      method: 'PUT',
      body: JSON.stringify({
        full_name: String(formData.get('full_name')).trim(),
        username: String(formData.get('username')).trim(),
        phone: String(formData.get('phone')).trim() || null,
        address: String(formData.get('address')).trim() || null,
      }),
    });
    renderAccountButton();
    openAccountModal();
    showToast('Đã cập nhật thông tin tài khoản.');
  } catch (error) {
    showToast(error.message || 'Không thể cập nhật hồ sơ.', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function requestEmailChange(form) {
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    const formData = new FormData(form);
    const email = String(formData.get('email')).trim();
    await apiRequest('/auth/me/email-change/request', {
      method: 'POST',
      body: JSON.stringify({ email }),
    });
    state.emailChangeTarget = email;
    openAccountModal('edit-profile');
    showToast('Đã gửi mã xác nhận tới email mới.');
  } catch (error) {
    showToast(error.message || 'Không thể gửi mã xác nhận email.', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function confirmEmailChange(form) {
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    const formData = new FormData(form);
    state.authUser = await apiRequest('/auth/me/email-change/confirm', {
      method: 'POST',
      body: JSON.stringify({ code: String(formData.get('code')).trim() }),
    });
    state.emailChangeTarget = '';
    renderAccountButton();
    openAccountModal();
    showToast('Đã xác nhận và cập nhật email.');
  } catch (error) {
    showToast(error.message || 'Mã OTP không hợp lệ hoặc đã hết hạn.', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function requestPasswordReset(form) {
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    const formData = new FormData(form);
    state.passwordResetEmail = String(formData.get('email')).trim();
    await apiRequest('/auth/password-reset/request', {
      method: 'POST',
      body: JSON.stringify({ email: state.passwordResetEmail }),
    });
    state.passwordResetCode = '';
    openAccountModal('reset-password');
    showToast('Nếu email có tài khoản khách hàng, mã OTP sẽ được gửi tới hộp thư.');
  } catch (error) {
    showToast(error.message || 'Chưa thể gửi OTP. Vui lòng thử lại sau.', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function verifyPasswordReset(form) {
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    const formData = new FormData(form);
    state.passwordResetCode = String(formData.get('code')).trim();
    await apiRequest('/auth/password-reset/verify', {
      method: 'POST',
      body: JSON.stringify({
        email: state.passwordResetEmail,
        code: state.passwordResetCode,
      }),
    });
    openAccountModal('set-password');
    showToast('OTP hợp lệ. Bây giờ bạn có thể nhập mật khẩu mới.');
  } catch (error) {
    showToast(error.message || 'Mã OTP không hợp lệ hoặc đã hết hạn.', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

async function confirmPasswordReset(form) {
  const formData = new FormData(form);
  const newPassword = String(formData.get('new_password') || '');
  const passwordError = validatePasswordStrength(newPassword);
  if (passwordError) {
    showToast(passwordError, 'error');
    form.querySelector('[name="new_password"]')?.focus();
    return;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    await apiRequest('/auth/password-reset/confirm', {
      method: 'POST',
      body: JSON.stringify({
        email: state.passwordResetEmail,
        code: state.passwordResetCode,
        new_password: newPassword,
      }),
    });
    state.passwordResetEmail = '';
    state.passwordResetCode = '';
    openAccountModal('login');
    showToast('Đặt lại mật khẩu thành công. Hãy đăng nhập bằng mật khẩu mới.');
  } catch (error) {
    showToast(error.message || 'Không thể đặt lại mật khẩu.', 'error');
  } finally {
    submitButton.disabled = false;
  }
}

function logoutCustomer() {
  state.accessToken = '';
  state.authUser = null;
  sessionStorage.removeItem(CUSTOMER_TOKEN_KEY);
  closeAccountModal();
  renderAccountButton();
  if (parseRoute().name === 'my-orders') renderRoute({ scroll: false });
  showToast('Đã đăng xuất.');
}

async function restoreCustomerSession() {
  if (!state.accessToken) {
    renderAccountButton();
    return;
  }
  try {
    state.authUser = await apiRequest('/auth/me');
  } catch (error) {
    state.accessToken = '';
    state.authUser = null;
    sessionStorage.removeItem(CUSTOMER_TOKEN_KEY);
  }
  renderAccountButton();
  if (parseRoute().name === 'my-orders') renderRoute({ scroll: false });
}

function getVisibleProducts(categoryId) {
  const normalizedSearch = state.search.trim().toLocaleLowerCase('vi');
  return state.products.filter((product) => {
    const matchesCategory = categoryId === undefined ||
      Number(product.category_id) === Number(categoryId);
    const category = state.categories.find((item) => Number(item.id) === Number(product.category_id));
    const searchableText = `${product.name} ${product.description || ''} ${category?.name || ''}`.toLocaleLowerCase('vi');
    return matchesCategory && (!normalizedSearch || searchableText.includes(normalizedSearch));
  });
}

function renderCategories(activeCategoryId) {
  const buttons = [
    { id: null, name: 'Tất cả', href: '#/products' },
    ...state.categories.map((category) => ({
      id: category.id,
      name: category.name,
      href: `#/category/${category.id}`,
    })),
  ];
  document.getElementById('category-filters').innerHTML = buttons.map((category) => {
    const isActive = category.id === null
      ? activeCategoryId === undefined
      : Number(category.id) === Number(activeCategoryId);
    return `<a class="filter-button${isActive ? ' active' : ''}" href="${category.href}"${isActive ? ' aria-current="page"' : ''}>
      ${escapeHtml(category.name)}
    </a>`;
  }).join('');
}

function renderProductsGrid(products, targetId = 'product-grid') {
  const grid = document.getElementById(targetId);
  const categoryById = new Map(state.categories.map((category) => [Number(category.id), category.name]));
  const resultCount = document.getElementById('result-count');
  if (resultCount) resultCount.textContent = `${products.length} sản phẩm`;
  if (!products.length) {
    grid.innerHTML = '<div class="empty-products">Chưa tìm thấy sản phẩm phù hợp. Hãy thử từ khóa hoặc danh mục khác nhé.</div>';
    return;
  }
  grid.innerHTML = products.map((product, index) => {
    const image = resolveImage(product.image_url);
    const stock = Number(product.stock || 0);
    return `
      <article class="product-card">
        <div class="product-image-wrap">
          <a class="product-image-link" href="#/product/${product.id}" aria-label="Xem ${escapeHtml(product.name)}">
            <img class="product-image" src="${escapeHtml(image)}" alt="${escapeHtml(product.name)}"
              loading="lazy" onerror="this.onerror=null;this.src='${FALLBACK_IMAGE}'" />
          </a>
          ${index < 2 ? `<span class="product-tag">${index === 0 ? 'BÁN CHẠY' : 'NEW ARRIVAL'}</span>` : ''}
          <a class="quick-add" href="#/product/${product.id}">
            Xem chi tiết <span aria-hidden="true">↗</span>
          </a>
        </div>
        <div class="product-meta">
          <div>
            <h3 class="product-name"><a href="#/product/${product.id}">${escapeHtml(product.name)}</a></h3>
            <p class="product-category">${escapeHtml(categoryById.get(Number(product.category_id)) || 'Shoe Store')}</p>
          </div>
          <p class="product-price">${formatCurrency(product.price)}</p>
        </div>
        <p class="product-stock${stock <= 0 ? ' out-of-stock' : ''}">${stock > 0 ? `Còn ${stock} sản phẩm` : 'Tạm hết hàng'}</p>
      </article>
    `;
  }).join('');
}

function renderHome() {
  const main = document.getElementById('storefront-main');
  main.innerHTML = homeTemplate;
  renderCategories();
  if (state.catalogLoaded) {
    renderProductsGrid(getVisibleProducts());
  } else {
    document.getElementById('product-grid').innerHTML = '<div class="catalog-message">Đang tải bộ sưu tập...</div>';
  }
  document.getElementById('product-search').value = state.search;
  document.getElementById('mobile-search').value = state.search;
  showCatalogError();
}

function showCatalogError() {
  const errorPanel = document.getElementById('catalog-error');
  if (!errorPanel) return;
  if (state.catalogError) {
    errorPanel.hidden = false;
    errorPanel.textContent = state.catalogError;
  } else {
    errorPanel.hidden = true;
    errorPanel.textContent = '';
  }
}

function renderCategoryNavigation(activeCategoryId) {
  return `
    <nav class="category-page-nav" aria-label="Danh mục sản phẩm">
      <a class="filter-button${activeCategoryId === undefined ? ' active' : ''}" href="#/products">Tất cả</a>
      ${state.categories.map((category) => `
        <a class="filter-button${Number(category.id) === Number(activeCategoryId) ? ' active' : ''}"
          href="#/category/${category.id}"${Number(category.id) === Number(activeCategoryId) ? ' aria-current="page"' : ''}>
          ${escapeHtml(category.name)}
        </a>
      `).join('')}
    </nav>
  `;
}

function renderCatalogPage(categoryId) {
  const category = categoryId === undefined
    ? null
    : state.categories.find((item) => Number(item.id) === Number(categoryId));
  const title = category
    ? category.name
    : categoryId === undefined ? 'Tất cả sản phẩm' : 'Không tìm thấy danh mục';
  const description = category?.description || 'Khám phá những đôi giày được tuyển chọn dành cho phong cách và hành trình của bạn.';
  document.getElementById('storefront-main').innerHTML = `
    <section class="page-shell catalog-page">
      <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><span>${escapeHtml(title)}</span></nav>
      <header class="page-heading">
        <p class="eyebrow"><span class="eyebrow-line"></span> BỘ SƯU TẬP SHOE STORE</p>
        <h1>${escapeHtml(title)}</h1>
        <p>${escapeHtml(description)}</p>
      </header>
      ${renderCategoryNavigation(categoryId)}
      <div class="catalog-toolbar">
        <span class="result-count" id="result-count"></span>
        <label class="catalog-search"><span aria-hidden="true">⌕</span><input id="catalog-search" type="search" value="${escapeHtml(state.search)}" placeholder="Tìm trong danh mục..." /></label>
      </div>
      <div class="product-grid" id="catalog-product-grid"></div>
      ${categoryId !== undefined && !category ? '<p class="catalog-error">Danh mục này không tồn tại.</p>' : ''}
      ${state.catalogError ? `<p class="catalog-error">${escapeHtml(state.catalogError)}</p>` : ''}
    </section>
  `;
  const products = category
    ? getVisibleProducts(category.id)
    : categoryId === undefined ? getVisibleProducts() : [];
  renderProductsGrid(products, 'catalog-product-grid');
}

function renderAboutPage() {
  document.getElementById('storefront-main').innerHTML = `
    <section class="page-shell about-page">
      <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><span>Về chúng tôi</span></nav>
      <header class="page-heading about-heading">
        <p class="eyebrow"><span class="eyebrow-line"></span> CÂU CHUYỆN SHOE STORE</p>
        <h1>Điều tuyệt vời bắt đầu<br />từ <span>một bước chân.</span></h1>
        <p>Chúng tôi tin một đôi giày phù hợp không chỉ giúp bạn đi xa hơn, mà còn giúp bạn tự tin là chính mình trên mọi hành trình.</p>
      </header>
      <section class="about-story-panel" aria-labelledby="about-story-title">
        <div class="about-story-image">
          <img src="/storage/images/men-shoes.png" alt="Những đôi giày được tuyển chọn bởi Shoe Store" />
          <span class="story-image-tag">BƯỚC ĐI THEO<br />CÁCH CỦA BẠN</span>
        </div>
        <div class="about-story-copy">
          <p class="eyebrow"><span class="eyebrow-line"></span> TỪ ĐIỀU BẠN CẦN</p>
          <h2 id="about-story-title">Tìm đúng đôi giày,<br /><span>cho đúng hành trình.</span></h2>
          <p>Shoe Store tuyển chọn những thiết kế cân bằng giữa sự thoải mái, chất lượng và cá tính riêng. Dù là một ngày năng động, buổi tập luyện hay những dịp cần chỉn chu, chúng tôi mong bạn luôn tìm thấy lựa chọn phù hợp.</p>
          <p>Mỗi bước chân đều có câu chuyện riêng. Hãy để chúng tôi đồng hành cùng bạn tìm đôi giày dành cho câu chuyện ấy.</p>
          <a class="text-link" href="#/products">Khám phá bộ sưu tập <span aria-hidden="true">→</span></a>
        </div>
      </section>
      <section class="about-values" aria-labelledby="about-values-title">
        <header class="about-values-heading">
          <p class="eyebrow"><span class="eyebrow-line"></span> ĐIỀU CHÚNG TÔI THEO ĐUỔI</p>
          <h2 id="about-values-title">Tốt hơn trong<br /><span>từng lựa chọn.</span></h2>
        </header>
        <div class="about-value-grid">
          <article class="about-value-card"><span aria-hidden="true">◇</span><h3>Thoải mái mỗi ngày</h3><p>Ưu tiên những thiết kế giúp bạn tự tin và thoải mái trong nhịp sống thường ngày.</p></article>
          <article class="about-value-card"><span aria-hidden="true">✳</span><h3>Cá tính của riêng bạn</h3><p>Đa dạng phong cách để bạn dễ dàng chọn đôi giày phù hợp với mình.</p></article>
          <article class="about-value-card"><span aria-hidden="true">♡</span><h3>Đồng hành tận tâm</h3><p>Chúng tôi luôn sẵn sàng hỗ trợ để trải nghiệm mua sắm của bạn thật thuận tiện.</p></article>
        </div>
      </section>
      <section class="about-cta">
        <div><p class="eyebrow"><span class="eyebrow-line"></span> HÀNH TRÌNH TIẾP THEO ĐANG CHỜ</p><h2>Sẵn sàng tìm đôi giày<br /><span>dành cho bạn?</span></h2></div>
        <a class="button button-dark" href="#/products">Xem sản phẩm <span aria-hidden="true">↗</span></a>
      </section>
    </section>
  `;
}

function renderProductPage(productId) {
  const main = document.getElementById('storefront-main');
  const product = state.products.find((item) => Number(item.id) === Number(productId));
  if (!state.catalogLoaded) {
    main.innerHTML = '<section class="page-shell"><p class="catalog-message">Đang tải thông tin sản phẩm...</p></section>';
    return;
  }
  if (!product) {
    main.innerHTML = '<section class="page-shell"><p class="catalog-error">Không tìm thấy sản phẩm này.</p><a class="button button-dark" href="#/products">Quay lại sản phẩm</a></section>';
    return;
  }
  const category = state.categories.find((item) => Number(item.id) === Number(product.category_id));
  const variants = state.variantsByProduct.get(Number(product.id));
  main.innerHTML = `
    <section class="page-shell product-page">
      <nav class="breadcrumbs" aria-label="Breadcrumb">
        <a href="#/">Trang chủ</a><span>/</span>
        <a href="${category ? `#/category/${product.category_id}` : '#/products'}">${escapeHtml(category?.name || 'Sản phẩm')}</a><span>/</span>
        <span>${escapeHtml(product.name)}</span>
      </nav>
      <div class="product-detail">
        <div class="product-detail-image"><img src="${escapeHtml(resolveImage(product.image_url))}" alt="${escapeHtml(product.name)}" onerror="this.onerror=null;this.src='${FALLBACK_IMAGE}'" /></div>
        <div class="product-detail-info">
          <p class="eyebrow"><span class="eyebrow-line"></span> ${escapeHtml(category?.name || 'SHOE STORE')}</p>
          <h1>${escapeHtml(product.name)}</h1>
          <p class="detail-price">${formatCurrency(product.price)}</p>
          <p class="detail-description">${escapeHtml(product.description || 'Thiết kế thoải mái, bền bỉ và sẵn sàng đồng hành cùng bạn mỗi ngày.')}</p>
          <div class="detail-stock">${Number(product.stock) > 0 ? `Còn ${Number(product.stock)} sản phẩm` : 'Tạm hết hàng'}</div>
          <div class="size-picker">
            <div class="size-picker-heading"><strong>Chọn size</strong><span>Chọn size phù hợp với bạn</span></div>
            <div class="size-list" id="product-size-list">
              ${variants ? renderSizeOptions(variants) : '<span class="size-loading">Đang tải size...</span>'}
            </div>
          </div>
          <div class="detail-actions">
            <button class="button button-dark" type="button" data-add-selected ${state.selectedVariantId ? '' : 'disabled'}>Thêm vào giỏ hàng <span aria-hidden="true">↗</span></button>
            <button class="button button-outline" type="button" data-buy-now ${state.selectedVariantId ? '' : 'disabled'}>Mua ngay</button>
          </div>
          <p class="detail-note">Đổi size trong vòng 30 ngày · Hỗ trợ giao hàng toàn quốc</p>
        </div>
      </div>
    </section>
  `;
  document.getElementById('product-search').value = state.search;
  if (!variants) loadProductVariants(product.id);
}

function renderSizeOptions(variants) {
  if (!variants.length) return '<span class="size-loading">Sản phẩm chưa có size.</span>';
  return variants.map((variant) => {
    const inStock = Number(variant.stock) > 0;
    const selected = Number(state.selectedVariantId) === Number(variant.id);
    return `<button class="size-option${selected ? ' selected' : ''}" type="button"
      data-select-size="${variant.id}" aria-pressed="${selected}" ${inStock ? '' : 'disabled'}>
      ${escapeHtml(variant.size)}
    </button>`;
  }).join('');
}

async function loadProductVariants(productId) {
  try {
    const variants = await apiRequest(`/products/${productId}/variants`);
    state.variantsByProduct.set(Number(productId), variants);
    if (state.route.name === 'product' && Number(state.route.id) === Number(productId)) {
      state.selectedVariantId = null;
      renderProductPage(productId);
    }
  } catch (error) {
    console.error('Không thể tải size sản phẩm:', error);
    const list = document.getElementById('product-size-list');
    if (list) list.innerHTML = '<span class="catalog-error">Không thể tải size. Vui lòng thử lại sau.</span>';
  }
}

function addToCart(product, variant) {
  if (!variant || Number(variant.stock) < 1) {
    showToast('Size này hiện đã hết hàng.', 'error');
    return false;
  }
  const existing = state.cart.find((item) => Number(item.variant_id) === Number(variant.id));
  if (existing) {
    if (existing.quantity >= Number(variant.stock)) {
      showToast('Số lượng trong giỏ đã đạt tồn kho của size này.', 'error');
      return false;
    }
    existing.quantity += 1;
    existing.stock = Number(variant.stock);
  } else {
    state.cart.push({
      product_id: product.id,
      variant_id: variant.id,
      name: product.name,
      price: Number(product.price),
      image: product.image_url,
      size: variant.size,
      stock: Number(variant.stock),
      quantity: 1,
    });
  }
  saveCart();
  showToast('Đã thêm sản phẩm vào giỏ hàng.');
  return true;
}

function renderCartPage() {
  const main = document.getElementById('storefront-main');
  if (!state.cart.length) {
    main.innerHTML = `
      <section class="page-shell cart-page">
        <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><span>Giỏ hàng</span></nav>
        <header class="page-heading"><p class="eyebrow"><span class="eyebrow-line"></span> GIỎ HÀNG</p><h1>Giỏ hàng của bạn</h1></header>
        <div class="empty-cart-page"><span class="empty-cart-mark" aria-hidden="true">♧</span><h2>Giỏ hàng đang trống</h2><p>Chọn một đôi giày yêu thích để bắt đầu nhé.</p><a class="button button-dark" href="#/products">Tiếp tục mua sắm <span aria-hidden="true">→</span></a></div>
      </section>
    `;
    return;
  }
  const total = state.cart.reduce((sum, item) => sum + Number(item.price) * item.quantity, 0);
  main.innerHTML = `
    <section class="page-shell cart-page">
      <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><span>Giỏ hàng</span></nav>
      <header class="page-heading"><p class="eyebrow"><span class="eyebrow-line"></span> GIỎ HÀNG</p><h1>Giỏ hàng của bạn</h1><p>${state.cart.reduce((sum, item) => sum + item.quantity, 0)} sản phẩm đã chọn</p></header>
      <div class="cart-layout">
        <div class="cart-items">
          ${state.cart.map((item) => `
            <article class="cart-item">
              <a href="#/product/${item.product_id}" class="cart-item-image"><img src="${escapeHtml(resolveImage(item.image))}" alt="${escapeHtml(item.name)}" onerror="this.onerror=null;this.src='${FALLBACK_IMAGE}'" /></a>
              <div class="cart-item-info">
                <a class="cart-item-name" href="#/product/${item.product_id}">${escapeHtml(item.name)}</a>
                <span>Size ${escapeHtml(item.size)}</span><strong>${formatCurrency(item.price)}</strong>
                <div class="quantity-control">
                  <button type="button" data-cart-action="decrease" data-variant="${item.variant_id}" aria-label="Giảm số lượng">−</button>
                  <span>${item.quantity}</span>
                  <button type="button" data-cart-action="increase" data-variant="${item.variant_id}" aria-label="Tăng số lượng" ${item.quantity >= item.stock ? 'disabled' : ''}>+</button>
                </div>
              </div>
              <div class="cart-item-total"><strong>${formatCurrency(item.price * item.quantity)}</strong><button class="remove-item" type="button" data-cart-action="remove" data-variant="${item.variant_id}">Xóa</button></div>
            </article>
          `).join('')}
          <a class="text-link continue-shopping" href="#/products"><span aria-hidden="true">←</span> Tiếp tục mua sắm</a>
        </div>
        <aside class="order-summary">
          <h2>Tóm tắt đơn hàng</h2>
          <div class="summary-row"><span>Tạm tính</span><span>${formatCurrency(total)}</span></div>
          <div class="summary-row"><span>Phí vận chuyển</span><span>Được xác nhận sau</span></div>
          <div class="summary-total"><span>Tổng cộng</span><strong>${formatCurrency(total)}</strong></div>
          <div class="summary-payment"><span>Thanh toán</span><strong>${state.paymentMethod === 'MOMO' ? 'Momo (mô phỏng)' : 'COD'}</strong></div>
          <a class="button button-dark checkout-link" href="#/checkout">Tiến hành thanh toán <span aria-hidden="true">→</span></a>
          <p>Đơn hàng được xác nhận sau khi cửa hàng liên hệ với bạn.</p>
        </aside>
      </div>
    </section>
  `;
}

function renderCheckoutPage() {
  const main = document.getElementById('storefront-main');
  if (!state.accessToken || !state.authUser || state.authUser.role !== 'CUSTOMER') {
    main.innerHTML = `
      <section class="page-shell checkout-page">
        <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><a href="#/cart">Giỏ hàng</a><span>/</span><span>Thanh toán</span></nav>
        <div class="checkout-login-required">
          <span class="empty-cart-mark" aria-hidden="true">○</span>
          <p class="eyebrow"><span class="eyebrow-line"></span> YÊU CẦU ĐĂNG NHẬP</p>
          <h1>Đăng nhập để tiếp tục thanh toán</h1>
          <p>Chỉ khách hàng đã đăng nhập mới có thể đặt hàng. Bạn có thể đăng nhập hoặc tạo tài khoản mới.</p>
          <div class="checkout-login-actions">
            <button class="button button-dark" type="button" data-account-mode="login">Đăng nhập <span aria-hidden="true">→</span></button>
            <button class="button button-outline" type="button" data-account-mode="register">Tạo tài khoản</button>
          </div>
          <a class="back-to-cart" href="#/cart">← Quay lại giỏ hàng</a>
        </div>
      </section>
    `;
    return;
  }
  if (!state.cart.length) {
    main.innerHTML = `
      <section class="page-shell checkout-page">
        <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><a href="#/cart">Giỏ hàng</a><span>/</span><span>Thanh toán</span></nav>
        <div class="empty-cart-page"><h2>Chưa có sản phẩm để thanh toán</h2><p>Thêm sản phẩm vào giỏ hàng trước khi thanh toán.</p><a class="button button-dark" href="#/products">Khám phá sản phẩm <span aria-hidden="true">→</span></a></div>
      </section>
    `;
    return;
  }
  const total = state.cart.reduce((sum, item) => sum + Number(item.price) * item.quantity, 0);
  const customerName = state.authUser?.full_name || '';
  const customerPhone = state.authUser?.phone || '';
  const customerEmail = state.authUser?.email || '';
  const customerAddress = state.authUser?.address || '';
  main.innerHTML = `
    <section class="page-shell checkout-page">
      <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><a href="#/cart">Giỏ hàng</a><span>/</span><span>Thanh toán</span></nav>
      <header class="page-heading"><p class="eyebrow"><span class="eyebrow-line"></span> HOÀN TẤT ĐƠN HÀNG</p><h1>Thông tin thanh toán</h1><p>Điền thông tin nhận hàng để cửa hàng xác nhận đơn.</p></header>
      <form class="checkout-layout" id="checkout-form">
        <div class="checkout-fields">
          <h2>Thông tin nhận hàng</h2>
          <div class="checkout-fields-grid">
            <div class="form-field"><label for="customer-name">Họ và tên *</label><input id="customer-name" name="customer_name" required maxlength="200" autocomplete="name" value="${escapeHtml(customerName)}" /></div>
            <div class="form-field"><label for="customer-phone">Số điện thoại *</label><input id="customer-phone" name="phone" type="tel" required minlength="9" maxlength="30" autocomplete="tel" value="${escapeHtml(customerPhone)}" /></div>
            <div class="form-field full"><label for="customer-email">Email *</label><input id="customer-email" name="email" type="email" required maxlength="254" autocomplete="email" value="${escapeHtml(customerEmail)}" /></div>
            <div class="form-field full"><label for="customer-address">Địa chỉ giao hàng *</label><textarea id="customer-address" name="shipping_address" required minlength="5" maxlength="500" autocomplete="street-address">${escapeHtml(customerAddress)}</textarea></div>
          </div>
          <div class="payment-section">
            <h3>Phương thức thanh toán</h3>
            <div class="payment-options">
              <label class="payment-option${state.paymentMethod === 'COD' ? ' selected' : ''}">
                <input type="radio" name="payment_method" value="COD" ${state.paymentMethod === 'COD' ? 'checked' : ''} />
                <img src="/storage/images/Payment/COC.png" alt="Thanh toán khi nhận hàng" />
                <span><strong>Thanh toán khi nhận hàng</strong><small>COD - thanh toán bằng tiền mặt</small></span>
              </label>
              <label class="payment-option${state.paymentMethod === 'MOMO' ? ' selected' : ''}">
                <input type="radio" name="payment_method" value="MOMO" ${state.paymentMethod === 'MOMO' ? 'checked' : ''} />
                <img src="/storage/images/Payment/Momo-1.png" alt="Ví Momo" />
                <span><strong>Ví Momo (mô phỏng)</strong><small>Thanh toán demo, không trừ tiền thật</small></span>
              </label>
            </div>
            ${state.paymentMethod === 'MOMO' ? `
              <div class="momo-sandbox">
                <img src="/storage/images/Payment/Momo-2.png" alt="Momo sandbox" />
                <div>
                  <strong>Xác nhận thanh toán demo</strong>
                  <label><input type="checkbox" id="momo-paid" ${state.momoPaid ? 'checked' : ''} /> Tôi đã mô phỏng thanh toán thành công</label>
                </div>
              </div>
            ` : ''}
          </div>
          <p class="checkout-privacy">Thông tin của bạn được sử dụng để xử lý và giao đơn hàng.</p>
        </div>
        <aside class="order-summary">
          <h2>Đơn hàng của bạn</h2>
          <div class="checkout-items">
            ${state.cart.map((item) => `
              <div class="checkout-item">
                <img src="${escapeHtml(resolveImage(item.image))}" alt="" onerror="this.onerror=null;this.src='${FALLBACK_IMAGE}'" />
                <div><strong>${escapeHtml(item.name)}</strong><span>Size ${escapeHtml(item.size)} · SL ${item.quantity}</span></div>
                <b>${formatCurrency(item.price * item.quantity)}</b>
              </div>
            `).join('')}
          </div>
          <div class="summary-row"><span>Tạm tính</span><span>${formatCurrency(total)}</span></div>
          <div class="summary-row"><span>Phí vận chuyển</span><span>Được xác nhận sau</span></div>
          <div class="summary-total"><span>Tổng cộng</span><strong>${formatCurrency(total)}</strong></div>
          <button class="button button-dark checkout-link" type="submit" ${state.isSubmitting ? 'disabled' : ''}>
            ${state.isSubmitting ? 'Đang gửi đơn...' : 'Đặt hàng'} <span aria-hidden="true">→</span>
          </button>
          <a class="back-to-cart" href="#/cart">← Quay lại giỏ hàng</a>
        </aside>
      </form>
    </section>
  `;
}

function renderOrderSuccess(orderId) {
  let lastOrder = state.orderNotifications;
  if (!lastOrder) {
    try {
      lastOrder = JSON.parse(sessionStorage.getItem(LAST_ORDER_KEY) || 'null');
    } catch (error) {
      console.warn('Không thể đọc trạng thái email của đơn hàng:', error);
    }
  }
  const notifications = lastOrder?.orderId === String(orderId) ? lastOrder.results : null;
  const customerEmailStatus = notifications?.customer;
  const storeEmailStatus = notifications?.store;
  const paymentMethodLabel = lastOrder?.paymentMethod === 'MOMO'
    ? 'Ví Momo (mô phỏng)'
    : 'Thanh toán khi nhận hàng';
  const paymentStatusLabel = lastOrder?.paymentStatus === 'PAID'
    ? 'Đã thanh toán (demo)'
    : lastOrder?.paymentStatus === 'PENDING'
      ? 'Chờ thanh toán'
      : 'Chưa thanh toán';
  let notificationMessage = 'Đơn hàng đã được ghi nhận. Chưa xác định được trạng thái gửi email.';
  if (customerEmailStatus === 'sent' && storeEmailStatus === 'sent') {
    notificationMessage = 'Email xác nhận đã được gửi cho bạn và cửa hàng cũng đã nhận thông báo đơn hàng.';
  } else if (customerEmailStatus === 'sent') {
    notificationMessage = 'Email xác nhận đã được gửi đến địa chỉ email bạn cung cấp. Cửa hàng sẽ sớm liên hệ.';
  } else if (customerEmailStatus === 'failed' && storeEmailStatus === 'sent') {
    notificationMessage = 'Cửa hàng đã nhận đơn hàng, nhưng email xác nhận cho bạn chưa gửi được.';
  } else if (customerEmailStatus === 'failed') {
    notificationMessage = 'Đơn hàng đã được ghi nhận nhưng email xác nhận chưa gửi được. Cửa hàng sẽ liên hệ với bạn.';
  } else if (customerEmailStatus === 'not_configured' && storeEmailStatus === 'sent') {
    notificationMessage = 'Cửa hàng đã nhận đơn hàng, nhưng dịch vụ email xác nhận khách hàng chưa được cấu hình.';
  } else if (customerEmailStatus === 'not_configured') {
    notificationMessage = 'Đơn hàng đã được ghi nhận. Dịch vụ email chưa được cấu hình; cửa hàng sẽ liên hệ với bạn.';
  }
  document.getElementById('storefront-main').innerHTML = `
    <section class="page-shell order-success-page">
      <div class="success-panel">
        <span class="success-mark" aria-hidden="true">✓</span>
        <p class="eyebrow"><span class="eyebrow-line"></span> ĐẶT HÀNG THÀNH CÔNG</p>
        <h1>Cảm ơn bạn đã đặt hàng!</h1>
        <p>Mã đơn hàng <strong>#${escapeHtml(orderId)}</strong><br />Phương thức: ${escapeHtml(paymentMethodLabel)} · ${escapeHtml(paymentStatusLabel)}<br />${escapeHtml(notificationMessage)}</p>
        <div class="success-actions">
          <a class="button button-dark" href="#/my-orders">Theo dõi đơn hàng <span aria-hidden="true">→</span></a>
          <a class="text-link" href="#/products">Tiếp tục mua sắm</a>
        </div>
      </div>
    </section>
  `;
}

const ORDER_STATUS_LABELS = {
  PENDING: 'Chờ xác nhận',
  CONFIRMED: 'Đã xác nhận',
  PROCESSING: 'Đang chuẩn bị',
  SHIPPING: 'Đang giao hàng',
  DELIVERED: 'Đã giao hàng',
  CANCELLED: 'Đã hủy',
};

function formatOrderDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Không rõ thời gian';
  return new Intl.DateTimeFormat('vi-VN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function renderCustomerOrders(orders) {
  if (!orders.length) {
    return `
      <div class="empty-orders">
        <span class="empty-cart-mark" aria-hidden="true">↗</span>
        <h2>Bạn chưa có đơn hàng nào</h2>
        <p>Đơn hàng bạn đặt sẽ xuất hiện tại đây để tiện theo dõi.</p>
        <a class="button button-dark" href="#/products">Khám phá sản phẩm <span aria-hidden="true">→</span></a>
      </div>
    `;
  }
  return `
    <div class="customer-order-list">
      ${orders.map((order) => {
        const status = ORDER_STATUS_LABELS[order.status] ? order.status : 'PENDING';
        const statusHistory = order.status_history?.length
          ? order.status_history
          : [{ new_status: status, changed_at: order.created_at }];
        const paymentMethod = order.payment_method === 'MOMO'
          ? 'Momo (mô phỏng)'
          : 'Thanh toán khi nhận hàng';
        const paymentStatus = {
          UNPAID: 'Chưa thanh toán',
          PENDING: 'Chờ thanh toán',
          PAID: 'Đã thanh toán',
          FAILED: 'Thanh toán thất bại',
        }[order.payment_status] || 'Chưa xác định';
        return `
          <article class="customer-order-card">
            <header class="customer-order-header">
              <div><span>Mã đơn hàng</span><strong>#${escapeHtml(order.id)}</strong></div>
              <span class="order-status-badge status-${status.toLowerCase()}">${ORDER_STATUS_LABELS[status]}</span>
            </header>
            <div class="customer-order-meta">
              <span>Đặt ngày ${escapeHtml(formatOrderDate(order.created_at))}</span>
              <strong>${formatCurrency(order.total_amount)}</strong>
            </div>
            <details class="customer-order-details">
              <summary>Xem chi tiết đơn hàng</summary>
              <div class="customer-order-detail-grid">
                <section>
                  <h3>Sản phẩm</h3>
                  ${(order.items || []).map((item) => `
                    <div class="customer-order-item">
                      <span>${escapeHtml(item.product_name)} · Size ${escapeHtml(item.size)} × ${escapeHtml(item.quantity)}</span>
                      <strong>${formatCurrency(item.subtotal)}</strong>
                    </div>
                  `).join('')}
                  <p class="customer-order-payment">${escapeHtml(paymentMethod)} · ${escapeHtml(paymentStatus)}</p>
                </section>
                <section>
                  <h3>Lịch sử trạng thái</h3>
                  <ol class="order-status-history">
                    ${statusHistory.map((entry) => `
                      <li>
                        <span class="status-history-dot" aria-hidden="true"></span>
                        <div><strong>${ORDER_STATUS_LABELS[entry.new_status] || escapeHtml(entry.new_status)}</strong><time>${escapeHtml(formatOrderDate(entry.changed_at))}</time></div>
                      </li>
                    `).join('')}
                  </ol>
                </section>
              </div>
            </details>
          </article>
        `;
      }).join('')}
    </div>
  `;
}

async function loadCustomerOrders() {
  try {
    state.customerOrders = await apiRequest('/orders/mine');
    if (state.route.name !== 'my-orders') return;
    document.getElementById('customer-orders-content').innerHTML =
      renderCustomerOrders(state.customerOrders);
  } catch (error) {
    if (state.route.name !== 'my-orders') return;
    document.getElementById('customer-orders-content').innerHTML = `
      <div class="catalog-error" role="alert">
        Không thể tải đơn hàng: ${escapeHtml(error.message)}
        <button class="text-link" type="button" data-retry-customer-orders>Thử lại</button>
      </div>
    `;
  }
}

function renderMyOrdersPage() {
  const main = document.getElementById('storefront-main');
  if (!state.accessToken || !state.authUser || state.authUser.role !== 'CUSTOMER') {
    main.innerHTML = `
      <section class="page-shell my-orders-page">
        <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><span>Đơn hàng của tôi</span></nav>
        <div class="checkout-login-required">
          <p class="eyebrow"><span class="eyebrow-line"></span> ĐƠN HÀNG CỦA BẠN</p>
          <h1>Đăng nhập để theo dõi đơn hàng</h1>
          <p>Đăng nhập tài khoản khách hàng để xem trạng thái và lịch sử các đơn đã đặt.</p>
          <div class="checkout-login-actions">
            <button class="button button-dark" type="button" data-account-mode="login">Đăng nhập <span aria-hidden="true">→</span></button>
            <button class="button button-outline" type="button" data-account-mode="register">Tạo tài khoản</button>
          </div>
        </div>
      </section>
    `;
    return;
  }
  main.innerHTML = `
    <section class="page-shell my-orders-page">
      <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/">Trang chủ</a><span>/</span><span>Đơn hàng của tôi</span></nav>
      <header class="page-heading">
        <p class="eyebrow"><span class="eyebrow-line"></span> THEO DÕI ĐƠN HÀNG</p>
        <h1>Đơn hàng của tôi</h1>
        <p>Xem trạng thái xử lý, thanh toán và lịch sử cập nhật cho từng đơn hàng.</p>
      </header>
      <div id="customer-orders-content" aria-live="polite"><p class="catalog-message">Đang tải đơn hàng...</p></div>
    </section>
  `;
  loadCustomerOrders();
}

function renderRoute({ scroll = true } = {}) {
  state.route = parseRoute();
  state.selectedVariantId = null;
  setActiveNavigation();
  switch (state.route.name) {
    case 'home':
      renderHome();
      break;
    case 'about':
      renderAboutPage();
      break;
    case 'products':
      renderCatalogPage();
      break;
    case 'my-orders':
      renderMyOrdersPage();
      break;
    case 'category':
      renderCatalogPage(state.route.id);
      break;
    case 'product':
      renderProductPage(state.route.id);
      break;
    case 'cart':
      renderCartPage();
      break;
    case 'checkout':
      renderCheckoutPage();
      break;
    case 'order-success':
      renderOrderSuccess(state.route.id);
      break;
    default:
      document.getElementById('storefront-main').innerHTML = `
        <section class="page-shell"><p class="catalog-error">Không tìm thấy trang bạn cần.</p><a class="button button-dark" href="#/">Về trang chủ</a></section>
      `;
  }
  if (scroll) window.scrollTo({ top: 0, behavior: 'smooth' });
}

function updateCart(variantId, action) {
  const itemIndex = state.cart.findIndex((entry) => Number(entry.variant_id) === Number(variantId));
  if (itemIndex < 0) return;
  const item = state.cart[itemIndex];
  if (action === 'remove' || (action === 'decrease' && item.quantity === 1)) {
    state.cart.splice(itemIndex, 1);
  } else if (action === 'decrease') {
    item.quantity -= 1;
  } else if (action === 'increase' && item.quantity < item.stock) {
    item.quantity += 1;
  }
  saveCart();
  renderRoute({ scroll: false });
}

async function submitOrder(event) {
  event.preventDefault();
  if (state.isSubmitting) return;
  if (!state.cart.length) {
    renderRoute({ scroll: false });
    return;
  }
  if (!state.accessToken || !state.authUser || state.authUser.role !== 'CUSTOMER') {
    showToast('Vui lòng đăng nhập tài khoản khách hàng để đặt hàng.', 'error');
    openAccountModal('login');
    return;
  }
  const form = event.target;
  if (!form.reportValidity()) return;
  const formData = new FormData(form);
  const order = {
    customer_name: String(formData.get('customer_name')).trim(),
    phone: String(formData.get('phone')).trim(),
    email: String(formData.get('email')).trim(),
    shipping_address: String(formData.get('shipping_address')).trim(),
    payment_method: state.paymentMethod,
    momo_paid: state.paymentMethod === 'MOMO' && state.momoPaid,
    items: state.cart.map((item) => ({ variant_id: item.variant_id, quantity: item.quantity })),
  };
  state.isSubmitting = true;
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton) {
    submitButton.disabled = true;
    submitButton.textContent = 'Đang gửi đơn...';
  }
  try {
    const result = await apiRequest('/orders', { method: 'POST', body: JSON.stringify(order) });
    state.cart = [];
    saveCart();
    state.orderNotifications = {
      orderId: String(result.order_id),
      results: result.email_notifications || null,
      paymentMethod: result.payment_method || state.paymentMethod,
      paymentStatus: result.payment_status || (state.paymentMethod === 'MOMO' ? 'PENDING' : 'UNPAID'),
    };
    state.momoPaid = false;
    try {
      sessionStorage.setItem(LAST_ORDER_KEY, JSON.stringify(state.orderNotifications));
    } catch (storageError) {
      console.warn('Không thể lưu thông tin đơn hàng vừa đặt:', storageError);
    }
    window.location.hash = `#/order-success/${result.order_id}`;
    loadCatalog();
  } catch (error) {
    showToast(`Đặt hàng chưa thành công: ${error.message}`, 'error');
    if (submitButton) {
      submitButton.disabled = false;
      submitButton.innerHTML = 'Đặt hàng <span aria-hidden="true">→</span>';
    }
  } finally {
    state.isSubmitting = false;
  }
}

async function loadCatalog() {
  try {
    const [productsResult, categoriesResult] = await Promise.allSettled([
      apiRequest('/products?limit=500'),
      apiRequest('/categories?limit=500'),
    ]);
    if (productsResult.status === 'rejected') throw productsResult.reason;
    state.products = productsResult.value;
    state.categories = categoriesResult.status === 'fulfilled' ? categoriesResult.value : [];
    if (categoriesResult.status === 'rejected') {
      console.error('Không thể tải danh mục sản phẩm:', categoriesResult.reason);
      state.catalogError = 'Danh mục chưa tải được. Bạn vẫn có thể xem toàn bộ sản phẩm.';
    } else {
      state.catalogError = '';
    }
    state.catalogLoaded = true;
    renderRoute({ scroll: false });
  } catch (error) {
    console.error('Không thể tải bộ sưu tập sản phẩm:', error);
    state.catalogLoaded = true;
    state.catalogError = `Không thể kết nối cửa hàng: ${error.message}`;
    if (parseRoute().name === 'home') {
      renderHome();
      document.getElementById('product-grid').innerHTML =
        '<div class="catalog-message">Hiện chưa thể tải sản phẩm. Vui lòng thử tải lại trang sau ít phút.</div>';
    } else {
      renderRoute({ scroll: false });
    }
  }
}

document.addEventListener('click', (event) => {
  const target = event.target instanceof Element ? event.target : null;
  if (!target) return;
  if (target.closest('#open-account')) {
    openAccountModal();
    return;
  }
  if (target.closest('[data-close-modal]')) {
    closeAccountModal();
    return;
  }
  const accountMode = target.closest('[data-account-mode]');
  if (accountMode) {
    openAccountModal(accountMode.dataset.accountMode);
    return;
  }
  if (target.closest('[data-account-edit]')) {
    openAccountModal('edit-profile');
    return;
  }
  if (target.closest('[data-account-profile]')) {
    state.emailChangeTarget = '';
    openAccountModal();
    return;
  }
  if (target.closest('[data-account-orders]')) {
    closeAccountModal();
    window.location.hash = '#/my-orders';
    return;
  }
  if (target.closest('[data-retry-customer-orders]')) {
    const content = document.getElementById('customer-orders-content');
    if (content) content.innerHTML = '<p class="catalog-message">Đang tải đơn hàng...</p>';
    loadCustomerOrders();
    return;
  }
  if (target.closest('[data-account-action="logout"]')) {
    logoutCustomer();
    return;
  }
  if (target.id === 'modal-root') {
    closeAccountModal();
    return;
  }
  const sizeButton = target.closest('[data-select-size]');
  if (sizeButton && !sizeButton.disabled) {
    state.selectedVariantId = Number(sizeButton.dataset.selectSize);
    document.querySelectorAll('[data-select-size]').forEach((button) => {
      const selected = button === sizeButton;
      button.classList.toggle('selected', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
    document.querySelectorAll('[data-add-selected], [data-buy-now]').forEach((button) => {
      button.disabled = false;
    });
    return;
  }
  const addButton = target.closest('[data-add-selected], [data-buy-now]');
  if (addButton) {
    const product = state.products.find((item) => Number(item.id) === Number(state.route.id));
    const variant = state.variantsByProduct.get(Number(state.route.id))
      ?.find((item) => Number(item.id) === Number(state.selectedVariantId));
    if (addToCart(product, variant) && addButton.hasAttribute('data-buy-now')) {
      window.location.hash = '#/checkout';
    }
    return;
  }
  const cartAction = target.closest('[data-cart-action]');
  if (cartAction) {
    updateCart(Number(cartAction.dataset.variant), cartAction.dataset.cartAction);
  }
});

document.addEventListener('change', (event) => {
  const input = event.target;
  if (input?.name === 'payment_method') {
    state.paymentMethod = input.value;
    state.momoPaid = false;
    renderRoute({ scroll: false });
  } else if (input?.id === 'momo-paid') {
    state.momoPaid = input.checked;
  }
});

document.addEventListener('input', (event) => {
  const input = event.target;
  if (!['product-search', 'mobile-search', 'catalog-search'].includes(input.id)) return;
  state.search = input.value;
  document.getElementById('product-search').value = state.search;
  const mobileSearch = document.getElementById('mobile-search');
  if (mobileSearch) mobileSearch.value = state.search;
  if (state.route.name === 'home') {
    renderProductsGrid(getVisibleProducts());
  } else if (state.route.name === 'products') {
    renderProductsGrid(getVisibleProducts(), 'catalog-product-grid');
  } else if (state.route.name === 'category') {
    renderProductsGrid(getVisibleProducts(state.route.id), 'catalog-product-grid');
  }
});

document.addEventListener('submit', (event) => {
  if (event.target.id === 'checkout-form') submitOrder(event);
  if (event.target.id === 'customer-profile-form') {
    event.preventDefault();
    updateCustomerProfile(event.target);
  }
  if (event.target.id === 'email-change-request-form') {
    event.preventDefault();
    requestEmailChange(event.target);
  }
  if (event.target.id === 'email-change-confirm-form') {
    event.preventDefault();
    confirmEmailChange(event.target);
  }
  if (event.target.id === 'password-reset-request-form') {
    event.preventDefault();
    requestPasswordReset(event.target);
  }
  if (event.target.id === 'password-reset-confirm-form') {
    event.preventDefault();
    verifyPasswordReset(event.target);
  }
  if (event.target.id === 'password-reset-new-password-form') {
    event.preventDefault();
    confirmPasswordReset(event.target);
  }
  if (event.target.id === 'customer-login-form') {
    event.preventDefault();
    loginCustomer(event.target);
  }
  if (event.target.id === 'customer-register-form') {
    event.preventDefault();
    registerCustomer(event.target);
  }
});

document.addEventListener('keydown', (event) => {
  if (event.key === '/' && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
    event.preventDefault();
    document.getElementById('product-search').focus();
  }
});

window.addEventListener('storage', (event) => {
  if (event.key !== CART_STORAGE_KEY && event.key !== null) return;
  state.cart = loadCart();
  renderCartCount();
  if (['cart', 'checkout'].includes(state.route.name)) {
    renderRoute({ scroll: false });
  }
});
window.addEventListener('hashchange', () => renderRoute());
renderCartCount();
renderRoute({ scroll: false });
loadCatalog();
restoreCustomerSession();
