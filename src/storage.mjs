const KEY = import.meta.env?.VITE_EXCEL_LAB === 'true'
  ? 'logistics-workspace:excel-lab:v1'
  : import.meta.env?.VITE_UX_PREVIEW === 'true'
    ? 'logistics-workspace:ux-preview:v1' : 'logistics-workspace:v1';
export const sessionChangeKey = 'logistics-workspace:session-change';
export const demo = import.meta.env?.VITE_DEMO === 'true';

export function localOrders() {
  const data = localStorage.getItem(KEY);
  if (!data) return [];
  const decoded = JSON.parse(data);
  if (decoded.version !== 1 || !Array.isArray(decoded.orders)) throw new Error('Неизвестный формат сохранённых заявок.');
  return decoded.orders;
}

const messages = {
  401: 'Проверьте почту и пароль или войдите снова.',
  403: 'Сеанс изменился. Обновите страницу и войдите снова.',
  409: 'Заявки изменились на другом устройстве. Обновите реестр, откройте заявку заново и повторите правку.',
  413: 'Превышен допустимый размер реестра.',
  422: 'Сервер отклонил формат данных.',
  425: 'Предыдущая отправка ожидает сверки. Проверьте, появилась ли строка в таблице.',
  429: 'Слишком много попыток входа. Попробуйте позже.',
  502: 'Результат отправки неизвестен. Проверьте, появилась ли строка в таблице.',
};

async function request(path, method = 'GET', data, csrf) {
  let response;
  try {
    response = await fetch('/api/' + path, {
      method, credentials: 'same-origin', cache: 'no-store',
      headers: {...(data === undefined ? {} : {'Content-Type': 'application/json'}),
        ...(csrf ? {'X-CSRF-Token': csrf} : {})},
      body: data === undefined ? undefined : JSON.stringify(data),
    });
  } catch {
    const error = new Error('Нет связи с сервером. Проверьте подключение и повторите действие.');
    error.network = true;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(messages[response.status] || 'Сервер временно недоступен.');
    error.status = response.status;
    throw error;
  }
  try {
    return await response.json();
  } catch {
    throw new Error('Сервер синхронизации недоступен.');
  }
}

let account;
let generation = 0;
let cookieChange;
let unconfirmedLogin = false;
let newest;
let revisions = new WeakMap();
const offlineStore = {
  list: async () => localOrders(),
  async save(orders) {
    localStorage.setItem(KEY, JSON.stringify({version: 1, orders}));
    return orders;
  },
  async updateEtrn(number, stamp, etrn) {
    const current = localOrders();
    const order = current.find(entry => entry.number === number);
    if (!order || order.updatedAt !== stamp) throw new Error('Заявка изменилась. Обновите реестр.');
    const saved = current.map(entry => entry.number === number
      ? {...entry, etrn, updatedAt: new Date().toISOString()} : entry);
    localStorage.setItem(KEY, JSON.stringify({version: 1, orders: saved}));
    return saved;
  },
};

async function inSession(send, accept) {
  const started = generation;
  try {
    const result = await send();
    if (started === generation) return accept(result);
  } catch (error) {
    if (started === generation) throw error;
  }
  throw new Error('Сеанс завершён.');
}

// The browser applies Set-Cookie before fetch resolves.
function changeCookie(send, accept) {
  const started = generation;
  const change = () => {
    if (started !== generation) throw new Error('Сеанс завершён.');
    return inSession(async () => {
      const response = await send();
      try {
        // Notify peers even if this page has since discarded the response.
        globalThis.localStorage?.setItem(sessionChangeKey, globalThis.crypto.randomUUID());
      } catch {
        // The next registry request still checks the cookie and CSRF token.
      }
      return response;
    }, accept);
  };
  const result = (cookieChange ?? Promise.resolve()).then(() => {
    const locks = globalThis.navigator?.locks;
    return locks ? locks.request(sessionChangeKey, change) : change();
  });
  const settled = () => {
    if (cookieChange === tail) cookieChange = undefined;
  };
  const tail = result.then(settled, settled);
  cookieChange = tail;
  return result;
}

function acceptSnapshot(snapshot) {
  revisions.set(snapshot.orders, snapshot.revision);
  if (!newest || snapshot.revision > newest.revision) newest = snapshot;
  return newest.orders;
}

export const auth = {
  sheetPreview(data) {
    if (!account || demo) return Promise.reject(new Error('Сеанс завершён.'));
    return inSession(() => request('sheet-preview', data ? 'POST' : 'GET', data, account.csrf), result => result);
  },
  async restore() {
    if (cookieChange || unconfirmedLogin) throw new Error('Сеанс завершён.');
    this.clear();
    return inSession(() => request('me'), result => account = result);
  },
  login(email, password, remember = false) {
    this.clear();
    return changeCookie(async () => {
      const previous = unconfirmedLogin;
      unconfirmedLogin = true;
      try {
        return await request('login', 'POST', {email, password, remember});
      } catch (error) {
        // An HTTP error from login does not set a session cookie.
        if (error.status) unconfirmedLogin = previous;
        throw error;
      }
    }, result => {
      unconfirmedLogin = false;
      return account = result;
    });
  },
  logout() {
    const csrf = account?.csrf;
    return changeCookie(() => request('logout', 'POST', undefined, csrf), () => this.clear());
  },
  changePassword(currentPassword, newPassword) {
    if (!account || demo) return Promise.reject(new Error('Сеанс завершён.'));
    const csrf = account.csrf;
    return changeCookie(
      () => request('password', 'POST', {currentPassword, newPassword}, csrf),
      () => this.clear(),
    );
  },
  clear() {
    generation++;
    account = undefined;
    newest = undefined;
    revisions = new WeakMap();
  },
};

async function savedViewsRequest(method, data) {
  if (!account || demo) throw new Error('Сеанс завершён.');
  const csrf = account.csrf;
  return inSession(async () => {
    try {
      return await request('saved-views', method, data, csrf);
    } catch (error) {
      if (error.status === 409) {
        error.message = 'Сохранённые виды изменились на другом устройстве. Обновите список видов и повторите действие.';
      }
      throw error;
    }
  }, result => result);
}

export const viewStore = {
  list() {
    return savedViewsRequest('GET');
  },
  save(views, revision) {
    return savedViewsRequest('PUT', {revision, views});
  },
};

export const store = demo ? offlineStore : {
  async list() {
    if (!account) throw new Error('Сеанс завершён.');
    return inSession(() => request('records', 'GET', undefined, account.csrf), acceptSnapshot);
  },
  async bulkEtrn(items, choice, preview = true) {
    if (!account) throw new Error('Сеанс завершён.');
    const latest = await this.list();
    const revision = revisions.get(latest);
    if (revision === undefined) throw new Error('Не удалось получить текущую версию реестра.');
    return inSession(() => request('etrn/bulk', 'POST',
      {items, choice, preview, revision}, account.csrf), result => result);
  },
  async updateEtrn(number, stamp, etrn) {
    if (!account) throw new Error('Сеанс завершён.');
    return inSession(
      () => request('etrn', 'PATCH', {number, updatedAt: stamp, etrn}, account.csrf),
      acceptSnapshot,
    );
  },
  async save(orders, base) {
    const revision = revisions.get(base);
    if (revision === undefined || !account) throw new Error('Обновите реестр перед сохранением.');
    return inSession(() => request('records', 'PUT', {revision, orders}, account.csrf), acceptSnapshot);
  },
};
