const STORAGE_TOKEN_KEY = "sentinel_access_token";
const STORAGE_USER_KEY = "sentinel_user";

const state = {
  token: localStorage.getItem(STORAGE_TOKEN_KEY),
  user: JSON.parse(localStorage.getItem(STORAGE_USER_KEY) || "null"),
  items: [],
  bookings: [],
  selectedItem: null,
  activeView: "login",
};

const els = {
  mainNav: document.getElementById("main-nav"),
  navCatalog: document.getElementById("nav-catalog"),
  navBookings: document.getElementById("nav-bookings"),
  userBadge: document.getElementById("user-badge"),
  logoutBtn: document.getElementById("logout-btn"),
  toast: document.getElementById("toast-notification"),

  loginView: document.getElementById("login-view"),
  loginForm: document.getElementById("login-form"),
  loginUsername: document.getElementById("login-username"),
  loginPassword: document.getElementById("login-password"),
  loginError: document.getElementById("login-error"),

  catalogView: document.getElementById("catalog-view"),
  searchInput: document.getElementById("search-input"),
  categoryFilter: document.getElementById("category-filter"),
  availableOnlyCheckbox: document.getElementById("available-only-checkbox"),
  catalogError: document.getElementById("catalog-error"),
  catalogGrid: document.getElementById("catalog-grid"),

  bookingsView: document.getElementById("bookings-view"),
  bookingsError: document.getElementById("bookings-error"),
  bookingsList: document.getElementById("bookings-list"),
  refreshBookingsBtn: document.getElementById("refresh-bookings-btn"),

  modalBackdrop: document.getElementById("booking-modal-backdrop"),
  modalSummary: document.getElementById("modal-item-summary"),
  bookingForm: document.getElementById("booking-form"),
  passengerNameInput: document.getElementById("passenger-name-input"),
  seatsInput: document.getElementById("seats-input"),
  modalTotal: document.getElementById("modal-total"),
  bookingError: document.getElementById("booking-error"),
  closeModalBtn: document.getElementById("close-modal-btn"),
  cancelModalBtn: document.getElementById("cancel-modal-btn"),
};

function formatCurrency(cents) {
  return `$${(Number(cents) / 100).toFixed(2)}`;
}

function showAlert(el, message) {
  el.textContent = message;
  el.hidden = false;
}

function hideAlert(el) {
  el.textContent = "";
  el.hidden = true;
}

function showToast(message) {
  els.toast.textContent = message;
  els.toast.hidden = false;
  setTimeout(() => {
    els.toast.hidden = true;
  }, 4500);
}

async function apiFetch(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const response = await fetch(path, { ...options, headers });
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const detail = body && body.detail ? body.detail : `Request failed with status ${response.status}`;
    const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    err.status = response.status;
    throw err;
  }
  return body;
}

function setSession(token, user) {
  state.token = token;
  state.user = user;
  if (token && user) {
    localStorage.setItem(STORAGE_TOKEN_KEY, token);
    localStorage.setItem(STORAGE_USER_KEY, JSON.stringify(user));
  } else {
    localStorage.removeItem(STORAGE_TOKEN_KEY);
    localStorage.removeItem(STORAGE_USER_KEY);
  }
}

function switchView(view) {
  state.activeView = view;
  const isAuthed = Boolean(state.token);

  els.mainNav.hidden = !isAuthed;
  els.loginView.hidden = isAuthed && view !== "login";
  els.catalogView.hidden = !isAuthed || view !== "catalog";
  els.bookingsView.hidden = !isAuthed || view !== "bookings";

  if (!isAuthed) {
    els.loginView.hidden = false;
    return;
  }

  els.userBadge.textContent = state.user ? `${state.user.full_name} (${state.user.username})` : "";

  els.navCatalog.classList.toggle("active", view === "catalog");
  els.navBookings.classList.toggle("active", view === "bookings");
  if (view === "catalog") {
    els.navCatalog.setAttribute("aria-current", "page");
    els.navBookings.removeAttribute("aria-current");
  } else if (view === "bookings") {
    els.navBookings.setAttribute("aria-current", "page");
    els.navCatalog.removeAttribute("aria-current");
  }
}

function renderCatalog() {
  els.catalogGrid.innerHTML = "";
  if (state.items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.dataset.testid = "catalog-empty";
    empty.textContent = "No inventory items match the selected filters.";
    els.catalogGrid.appendChild(empty);
    return;
  }

  for (const item of state.items) {
    const card = document.createElement("article");
    card.className = "card item-card";
    card.dataset.testid = `item-card-${item.id}`;

    const meta = document.createElement("div");
    meta.className = "item-meta";
    const catBadge = document.createElement("span");
    catBadge.className = "badge";
    catBadge.textContent = item.category;
    const skuSpan = document.createElement("span");
    skuSpan.textContent = item.sku;
    meta.append(catBadge, skuSpan);

    const title = document.createElement("h3");
    title.className = "item-title";
    title.textContent = item.title;

    const route = document.createElement("p");
    route.className = "muted";
    route.textContent = `${item.origin} → ${item.destination} • ${item.description}`;

    const footer = document.createElement("div");
    footer.className = "item-footer";

    const priceBox = document.createElement("div");
    const price = document.createElement("div");
    price.className = "price";
    price.textContent = formatCurrency(item.price_cents);
    const seats = document.createElement("div");
    seats.className = "seats-info";
    seats.dataset.testid = `item-seats-${item.id}`;
    seats.textContent = `${item.available_seats} of ${item.total_seats} seats left`;
    priceBox.append(price, seats);

    const bookBtn = document.createElement("button");
    bookBtn.type = "button";
    bookBtn.className = "btn btn-primary";
    bookBtn.dataset.testid = `book-btn-${item.id}`;
    bookBtn.textContent = item.available_seats > 0 ? "Book Now" : "Sold Out";
    bookBtn.disabled = item.available_seats <= 0;
    bookBtn.setAttribute(
      "aria-label",
      item.available_seats > 0 ? `Book Now: ${item.title}` : `Sold Out: ${item.title}`
    );
    bookBtn.addEventListener("click", () => openBookingModal(item));

    footer.append(priceBox, bookBtn);
    card.append(meta, title, route, footer);
    els.catalogGrid.appendChild(card);
  }
}

function renderBookings() {
  els.bookingsList.innerHTML = "";
  if (state.bookings.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.dataset.testid = "bookings-empty";
    empty.textContent = "You have no bookings yet.";
    els.bookingsList.appendChild(empty);
    return;
  }

  for (const booking of state.bookings) {
    const row = document.createElement("article");
    row.className = "card booking-row";
    row.dataset.testid = `booking-row-${booking.id}`;

    const details = document.createElement("div");
    const title = document.createElement("h3");
    title.className = "item-title";
    title.textContent = `${booking.booking_ref} — ${booking.item_title}`;

    const sub = document.createElement("p");
    sub.className = "muted";
    sub.textContent = `Passenger: ${booking.passenger_name} • Seats: ${booking.seats} • Total: ${formatCurrency(booking.total_price_cents)}`;

    details.append(title, sub);

    const actions = document.createElement("div");
    actions.style.display = "flex";
    actions.style.alignItems = "center";
    actions.style.gap = "0.75rem";

    const statusBadge = document.createElement("span");
    statusBadge.dataset.testid = `booking-status-${booking.id}`;
    statusBadge.className = `badge ${booking.status === "CONFIRMED" ? "badge-confirmed" : "badge-cancelled"}`;
    statusBadge.textContent = booking.status;

    actions.appendChild(statusBadge);

    if (booking.status === "CONFIRMED") {
      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn btn-danger btn-sm";
      cancelBtn.dataset.testid = `cancel-booking-btn-${booking.id}`;
      cancelBtn.textContent = "Cancel Booking";
      cancelBtn.setAttribute("aria-label", `Cancel booking ${booking.booking_ref}`);
      cancelBtn.addEventListener("click", () => handleCancelBooking(booking.id));
      actions.appendChild(cancelBtn);
    }

    row.append(details, actions);
    els.bookingsList.appendChild(row);
  }
}

async function loadCatalog() {
  hideAlert(els.catalogError);
  const params = new URLSearchParams();
  const q = els.searchInput.value.trim();
  const cat = els.categoryFilter.value;
  if (q) params.set("q", q);
  if (cat && cat !== "ALL") params.set("category", cat);
  if (els.availableOnlyCheckbox.checked) params.set("available_only", "true");

  try {
    const data = await apiFetch(`/api/items?${params.toString()}`);
    state.items = data.items || [];
    renderCatalog();
  } catch (err) {
    showAlert(els.catalogError, `Unable to load inventory: ${err.message}`);
  }
}

async function loadBookings() {
  hideAlert(els.bookingsError);
  try {
    const data = await apiFetch("/api/bookings");
    state.bookings = data.bookings || [];
    renderBookings();
  } catch (err) {
    if (err.status === 401) {
      handleUnauthorized();
      return;
    }
    showAlert(els.bookingsError, `Unable to load bookings: ${err.message}`);
  }
}

function handleUnauthorized() {
  setSession(null, null);
  closeBookingModal();
  switchView("login");
  showAlert(els.loginError, "Your session expired or is unauthorized. Please sign in again.");
}

function updateModalTotal() {
  if (!state.selectedItem) return;
  const seats = Number(els.seatsInput.value || 1);
  const totalCents = state.selectedItem.price_cents * Math.max(1, seats);
  els.modalTotal.textContent = `Total: ${formatCurrency(totalCents)}`;
}

function openBookingModal(item) {
  state.selectedItem = item;
  hideAlert(els.bookingError);
  els.modalSummary.textContent = `${item.title} (${item.sku}) — ${item.available_seats} seats available`;
  els.passengerNameInput.value = state.user ? state.user.full_name : "";
  els.seatsInput.value = "1";
  updateModalTotal();
  els.modalBackdrop.hidden = false;
  els.passengerNameInput.focus();
}

function closeBookingModal() {
  state.selectedItem = null;
  els.modalBackdrop.hidden = true;
}

async function handleCancelBooking(bookingId) {
  hideAlert(els.bookingsError);
  try {
    const cancelled = await apiFetch(`/api/bookings/${bookingId}`, { method: "DELETE" });
    showToast(`Booking ${cancelled.booking_ref} cancelled and seats restored.`);
    await Promise.all([loadBookings(), loadCatalog()]);
  } catch (err) {
    if (err.status === 401) {
      handleUnauthorized();
      return;
    }
    showAlert(els.bookingsError, err.message);
  }
}

els.loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideAlert(els.loginError);
  const username = els.loginUsername.value.trim();
  const password = els.loginPassword.value;
  if (!username || !password) {
    showAlert(els.loginError, "Username and password are required.");
    return;
  }

  try {
    const data = await apiFetch("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setSession(data.access_token, data.user);
    switchView("catalog");
    await loadCatalog();
  } catch (err) {
    showAlert(els.loginError, err.message);
  }
});

els.navCatalog.addEventListener("click", async () => {
  switchView("catalog");
  await loadCatalog();
});

els.navBookings.addEventListener("click", async () => {
  switchView("bookings");
  await loadBookings();
});

els.logoutBtn.addEventListener("click", () => {
  setSession(null, null);
  switchView("login");
});

els.searchInput.addEventListener("input", () => loadCatalog());
els.categoryFilter.addEventListener("change", () => loadCatalog());
els.availableOnlyCheckbox.addEventListener("change", () => loadCatalog());
els.refreshBookingsBtn.addEventListener("click", () => loadBookings());

els.seatsInput.addEventListener("input", updateModalTotal);
els.closeModalBtn.addEventListener("click", closeBookingModal);
els.cancelModalBtn.addEventListener("click", closeBookingModal);

els.bookingForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideAlert(els.bookingError);
  if (!state.selectedItem) return;

  const passengerName = els.passengerNameInput.value.trim();
  const seats = Number(els.seatsInput.value);

  if (passengerName.length < 2) {
    showAlert(els.bookingError, "Passenger name must be at least 2 characters.");
    return;
  }
  if (!Number.isInteger(seats) || seats < 1 || seats > 10) {
    showAlert(els.bookingError, "Seats must be a whole number between 1 and 10.");
    return;
  }

  try {
    const created = await apiFetch("/api/bookings", {
      method: "POST",
      body: JSON.stringify({
        item_id: state.selectedItem.id,
        seats,
        passenger_name: passengerName,
      }),
    });
    closeBookingModal();
    showToast(`Booking ${created.booking_ref} confirmed for ${created.passenger_name}.`);
    await loadCatalog();
  } catch (err) {
    if (err.status === 401) {
      handleUnauthorized();
      return;
    }
    showAlert(els.bookingError, err.message);
  }
});

async function bootstrap() {
  if (!state.token) {
    switchView("login");
    return;
  }
  try {
    const me = await apiFetch("/api/auth/me");
    state.user = me;
    localStorage.setItem(STORAGE_USER_KEY, JSON.stringify(me));
    switchView("catalog");
    await loadCatalog();
  } catch {
    setSession(null, null);
    switchView("login");
  }
}

bootstrap();
