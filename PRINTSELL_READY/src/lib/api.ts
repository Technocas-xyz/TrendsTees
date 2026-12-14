import type {Design} from '@/components/data';

// Base URL of the FastAPI backend (set NEXT_PUBLIC_API_URL to change it).
// Use the same host name as the site (localhost) so the backend's login cookie is sent with credentialed requests.
export const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export type ApiInterest = {category_id:number; category_name:string; category_slug:string; description:string|null; cover_url?:string|null; banner_url?:string|null; design_count?:number};
// cover_url: preview of the niche's newest design (null when it has none)
export type ApiNiche = {category_name:string; category_slug:string; count?:number; cover_url?:string|null};
export type ApiProduct = {product_id:number; product_name:string; product_type:string; style_name?:string|null; style_description?:string|null; starting_price:string|number|null; scale_percent?:number|null; offset_y?:number|null};
export type ApiDesign = {
  public_design_code:string; title:string; description?:string|null; preview_url:string|null;
  dark_preview_url?:string|null; scale_percent?:number|null; offset_y?:number|null; // dark shirt artwork + placement on the tee
  category_name:string|null; category_slug?:string|null;
  starting_price?:string|number|null; // list endpoint
  rating_avg?:string|number|null; rating_count?:number; // list endpoint: approved reviews only
  colors?:{color_name:string; color_hex:string|null}[]; // list endpoint: colors the design is available in
  products?:ApiProduct[]; // detail endpoint
  tags?:string[]; // detail endpoint
  art_tone?:'light'|'dark'|'mixed'|'all'; // which shirt colors suit the artwork (see suitsArt)
  art_color?:string|null; // average artwork color: the card picks a shirt color that stands out
  art_palette?:string|null; // JSON [["#rrggbb", share], ...]: the artwork's main colors (see shirtScores)
};

// Full image URL for a path like "/media/designs/x.jpg" (null if there is no image)
export function imageUrl(path?:string|null):string|null {
  return path ? API_URL + path : null;
}

// Small WEBP copy of an uploaded image (cards, design page): "/media/designs/own/x.png" -> /media-thumb/800/designs/own/x.png.
// The API makes it once and caches it. Print files and admin keep using the full image (imageUrl).
export function thumbUrl(path?:string|null, width:400|800|1200|2400 = 800):string|null {
  if (!path) return null;
  return path.startsWith('/media/') ? API_URL + '/media-thumb/' + width + '/' + path.slice(7) : API_URL + path;
}

// Error from the API; `status` is the HTTP status (0 when the API is unreachable)
export class ApiError extends Error {
  status:number;
  constructor(message:string, status:number) { super(message); this.status = status; }
}

// Request helper: throws an ApiError whose message is the API's {"detail"} text when there is one
// withCookies: send the backend's login cookie (needed for /me/... endpoints)
async function request<T>(method:string, path:string, body?:unknown, withCookies = false):Promise<T> {
  let res:Response;
  try {
    res = await fetch(API_URL + path, {
      method,
      cache: 'no-store',
      credentials: withCookies ? 'include' : undefined,
      // FormData (file uploads): no Content-Type header, the browser adds it with the multipart boundary
      headers: body === undefined || body instanceof FormData ? undefined : {'Content-Type': 'application/json'},
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('Cannot reach the store API at ' + API_URL + '. Is the backend running?', 0);
  }
  if (!res.ok) {
    let detail = '';
    try {
      const d = (await res.json()).detail;
      if (typeof d === 'string') detail = d;
      else if (Array.isArray(d)) { // 422 validation errors: "field: message"
        detail = d.map(x => {
          const field = Array.isArray(x.loc) ? String(x.loc[x.loc.length - 1]) : '';
          return (field && field !== 'body' ? field + ': ' : '') + x.msg;
        }).join('; ');
      }
    } catch {}
    throw new ApiError(detail || 'Store API error ' + res.status, res.status);
  }
  return res.json() as Promise<T>;
}

function get<T>(path:string) {
  return request<T>('GET', path);
}

// ---- Deals shown on the store: bulk / bundle discounts and promo codes marked "show on website" ----
export type ApiDeals = {
  rules:{rule_name:string; rule_type:'bulk'|'bundle'|string; min_total_quantity:number|null; product_types:string[]; discount_type:'percent'|'fixed_amount'; discount_value:string|number; ends_at:string|null}[];
  promos:{code:string; description:string|null; discount_type:'percent'|'fixed_amount'; discount_value:string|number; min_subtotal:string|number; ends_at:string|null}[];
};
export function getDeals() { return get<ApiDeals>('/deals'); }

export function getInterests() {
  return get<ApiInterest[]>('/interests');
}

// One interest plus its niches (niches can be an empty list)
export function getNiches(slug:string) {
  return get<{interest:ApiInterest; niches:ApiNiche[]}>('/interests/' + encodeURIComponent(slug) + '/niches');
}

// minOrders: only designs ordered at least this many times (used for Bestsellers)
// sizes / colors: designs available in ANY of these size codes / color names (sent comma separated)
export type DesignParams = {categorySlug?:string; search?:string; priceMin?:string; priceMax?:string; productType?:string; sort?:string; minOrders?:number; sizes?:string[]; colors?:string[]; terms?:string[]; collection?:string; featured?:boolean; tag?:string; onSale?:boolean; limit?:number; offset?:number};

// Query string for the filters shared by GET /designs and GET /designs/facets
function designFilterQuery({categorySlug, search, priceMin, priceMax, productType, minOrders, sizes, colors, terms, collection, featured, tag, onSale}:DesignParams) {
  const q = new URLSearchParams();
  if (minOrders) q.set('min_orders', String(minOrders));
  if (categorySlug) q.set('category_slug', categorySlug);
  if (search) q.set('search', search);
  if (priceMin) q.set('price_min', priceMin);
  if (priceMax) q.set('price_max', priceMax);
  if (productType) q.set('product_type', productType);
  if (sizes && sizes.length) q.set('sizes', sizes.join(','));
  if (colors && colors.length) q.set('colors', colors.join(','));
  if (terms && terms.length) q.set('terms', terms.join(','));
  if (collection) q.set('collection', collection);
  if (featured) q.set('featured', 'true');
  if (tag) q.set('tag', tag);
  if (onSale) q.set('on_sale', 'true');
  return q;
}

// One page of designs plus the total number of matches
export async function getDesignPage(params:DesignParams = {}) {
  const {sort, limit = 100, offset = 0} = params;
  const q = designFilterQuery(params);
  if (sort) q.set('sort', sort);
  q.set('limit', String(limit));
  q.set('offset', String(offset));
  return get<{items:ApiDesign[]; total:number}>('/designs?' + q.toString());
}

// GET /designs/facets: counts for the listing sidebar. Each facet ignores its own filter and applies the others.
// price.min / max are null when nothing matches.
export type ApiFacets = {
  niches:{category_id:number; category_name:string; category_slug:string; count:number}[];
  interests?:{category_id:number; category_name:string; category_slug:string; count:number}[]; // every interest, for the Category filter
  price:{min:string|number|null; max:string|number|null};
  sizes:{size_code:string; count:number}[];
  colors:{color_name:string; color_hex:string|null; count:number}[];
  total:number;
};
export function getDesignFacets(params:DesignParams = {}) {
  return get<ApiFacets>('/designs/facets?' + designFilterQuery(params).toString());
}

export async function getDesigns(params:DesignParams = {}) {
  return (await getDesignPage(params)).items;
}

export function getDesign(code:string) {
  return get<ApiDesign>('/designs/' + encodeURIComponent(code));
}

// in_stock: false when the variant has inventory rows and none left (print-on-demand variants are always in stock)
export type ApiVariant = {product_variant_id:number; sku:string; color_name:string; color_hex:string|null; size_code:string; size_name:string; customer_price:string|number; compare_at_price?:string|number|null; in_stock?:boolean};

export function getVariants(productId:number) {
  return get<{product:ApiProduct; variants:ApiVariant[]}>('/products/' + productId + '/variants');
}

export type ApiCartItem = {
  cart_item_id:number; public_design_code:string; title:string; product_name:string; product_type:string;
  product_variant_id:number; sku:string; color_name:string; color_hex:string|null; size_code:string;
  quantity:number; unit_price:string|number; line_total:string|number; preview_url:string|null;
  dark_preview_url?:string|null; scale_percent?:number|null; offset_y?:number|null;
};
export type ApiCart = {items:ApiCartItem[]; item_count:number; subtotal:string|number};

const CART_TOKEN_KEY = 'printsell-cart-token';
const emptyCart:ApiCart = {items:[], item_count:0, subtotal:0};

function savedToken() {
  try { return localStorage.getItem(CART_TOKEN_KEY); } catch { return null; }
}
function saveToken(token:string|null) {
  try { if (token) localStorage.setItem(CART_TOKEN_KEY, token); else localStorage.removeItem(CART_TOKEN_KEY); } catch {}
}

export async function createCart() {
  return (await request<{cart_token:string}>('POST', '/cart')).cart_token;
}

export function getCart(token:string) {
  return get<ApiCart>('/cart/' + encodeURIComponent(token));
}

export function addCartItem(token:string, body:{public_design_code:string; product_variant_id:number; quantity:number; fit?:'men'|'women'}) {
  return request<ApiCart>('POST', '/cart/' + encodeURIComponent(token) + '/items', body);
}

export function updateCartItem(token:string, id:number, quantity:number) {
  return request<ApiCart>('PATCH', '/cart/' + encodeURIComponent(token) + '/items/' + id, {quantity});
}

export function removeCartItem(token:string, id:number) {
  return request<ApiCart>('DELETE', '/cart/' + encodeURIComponent(token) + '/items/' + id);
}

// Saved cart token (null if there is none) and a way to forget it after an order is placed
export const getCartToken = savedToken;
export function clearCartToken() {
  saveToken(null);
}

// Token of a working cart: the saved one, or a new cart if there is none or the API no longer knows it
export async function ensureCart() {
  const token = savedToken();
  if (token) {
    try { await getCart(token); return token; }
    catch (e) { if (!(e instanceof ApiError && e.status === 404)) throw e; }
  }
  const fresh = await createCart();
  saveToken(fresh);
  return fresh;
}

// The current cart, or an empty one when there is no saved cart (does not create a cart)
export async function loadCart() {
  const token = savedToken();
  if (!token) return emptyCart;
  try { return await getCart(token); }
  catch (e) {
    if (e instanceof ApiError && e.status === 404) { saveToken(null); return emptyCart; }
    throw e;
  }
}

// ---- Checkout, orders (shapes checked against the backend, main.py) ----
// GET /shipping-methods. free_over: order subtotal above which shipping is free (null = never)
export type ApiShippingMethod = {code:string; name:string; price:number; min_days:number; max_days:number; free_over:number|null};

export function getShippingMethods() {
  return get<ApiShippingMethod[]>('/shipping-methods');
}

// GET /cart/{token}/quote: the server's order summary for the cart page (same rules as checkout, nothing saved, no address)
export type ApiCartQuote = ApiTotalsBase & {shipping_method_code:string; free_over:string|number|null; estimated_delivery_start:string|null; estimated_delivery_end:string|null; tax_mode?:string; payment_mode?:string};
type ApiTotalsBase = {subtotal:string|number; discount_total:string|number; discount_name:string|null; shipping_amount:string|number; tax_total:string|number; total:string|number; promo_code?:string|null; promo_message?:string|null};
// promoCode: optional; an invalid code makes the API answer 400 with the reason
// state: shipping state (name or code), only used for the tax line when TAX_MODE=flat
export function getCartQuote(token:string, shippingMethod = 'standard', promoCode = '', state = '') {
  return get<ApiCartQuote>('/cart/' + encodeURIComponent(token) + '/quote?shipping_method_code=' + encodeURIComponent(shippingMethod) + (promoCode ? '&promo_code=' + encodeURIComponent(promoCode) : '') + (state ? '&state=' + encodeURIComponent(state) : ''));
}

// Fields shown for an item on the payment and tracking pages (quote and order items both have them)
export type ApiLineItem = {preview_url?:string|null; title:string; product_name:string|null; color_name:string|null; size_code:string|null; quantity:number; line_total:string|number};
export type ApiQuoteItem = ApiLineItem & {
  public_design_code:string; sku:string; unit_price:string|number; preview_url:string|null; product_name:string;
};
export type ApiTotals = {
  subtotal:string|number; discount_total:string|number; discount_name:string|null;
  shipping_amount:string|number; tax_total:string|number; total:string|number;
  promo_code?:string|null; promo_message?:string|null;
};
// POST /checkout
export type ApiQuote = ApiTotals & {
  checkout_session_id:number; items:ApiQuoteItem[]; payment_mode?:string;
  estimated_delivery_start:string|null; estimated_delivery_end:string|null; quote_expires_at:string;
};
type ApiAddressBody = {full_name:string; phone:string; line_1:string; line_2?:string; city:string; state_region:string; postal_code:string; country_code:string};
export type ApiCheckoutBody = {
  cart_token:string; contact_email:string; shipping_method_code:string; promo_code?:string;
  shipping_address:ApiAddressBody; billing_address?:ApiAddressBody; // no billing_address = same as shipping
};

export function createCheckout(body:ApiCheckoutBody) {
  return request<ApiQuote>('POST', '/checkout', body, true); // cookie: the backend links a logged-in customer to the checkout
}

// POST /checkout/{id}/place-order. 400 = quote expired or already used, 409 = prices changed
export function placeOrder(checkoutSessionId:number, cartToken:string) {
  return request<{order_public_code:string; order_total:string|number; payment_url:string|null}>('POST', '/checkout/' + checkoutSessionId + '/place-order', {cart_token: cartToken}, true); // cookie: a logged-in customer's order shows up in My Orders
}

// GET /orders/track. Note the order totals use different names than the quote (item_subtotal, shipping_total, order_total)
export type ApiTrackedOrder = {
  order_public_code:string; placed_at:string; order_status:string; payment_status:string;
  item_subtotal:string|number; discount_total:string|number; discount_name:string|null;
  shipping_total:string|number; tax_total:string|number; order_total:string|number; can_pay?:boolean;
  shipping_address:{recipient_name:string; city:string; country_code:string}|null;
  carrier?:string|null; tracking_number?:string|null; tracking_url?:string|null; can_return?:boolean; return_status?:string|null;
  items:(ApiLineItem & {unit_price:string|number; preview_url:string|null; item_status:string; public_design_code?:string|null; order_item_id?:number})[];
  status_history:{status_code:string; status_message:string|null; changed_at:string}[];
};

// POST /orders/pay: new Stripe payment link for an unpaid order (after a failed or cancelled payment)
export function payOrder(code:string, email:string) {
  return request<{payment_url:string}>('POST', '/orders/pay', {code, email});
}
export function trackOrder(code:string, email:string) {
  return get<ApiTrackedOrder>('/orders/track?' + new URLSearchParams({code, email}).toString());
}
// ---- Logged-in customer's orders (need the backend login cookie) ----
export type ApiMyOrder = {order_public_code:string; placed_at:string; order_status:string; payment_status:string; order_total:string|number; item_count:number; preview_url:string|null};

// GET /me/orders (newest first)
export function getMyOrders() {
  return request<ApiMyOrder[]>('GET', '/me/orders', undefined, true);
}

// GET /me/orders/{code}: same shape as the tracking response
export function getMyOrder(code:string) {
  return request<ApiTrackedOrder>('GET', '/me/orders/' + encodeURIComponent(code), undefined, true);
}

// ---- Customer accounts (login cookie "tt_session" is set by the backend) ----
export type ApiUser = {user_id:number; full_name:string; email:string};

export function signupCustomer(body:{full_name:string; email:string; password:string}) {
  return request<ApiUser>('POST', '/auth/signup', body, true);
}

export function loginCustomer(body:{email:string; password:string}) {
  return request<ApiUser>('POST', '/auth/login', body, true);
}

export function logoutCustomer() {
  return request<{message:string}>('POST', '/auth/logout', undefined, true);
}

// The logged-in user (with roles and permissions), or null when logged out (401). Other errors (API down) are thrown.
export async function getMe() {
  try { return await request<ApiMe>('GET', '/auth/me', undefined, true); }
  catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e; }
}

// Attaches a guest cart to the logged-in customer (merges it with their older cart)
export function claimCart(token:string) {
  return request<ApiCart>('POST', '/cart/' + encodeURIComponent(token) + '/claim', undefined, true);
}

// ---- Shipping locations (no login needed) ----
export type ApiCountry = {code:string; name:string; phone_code:string};
export type ApiState = {state_id:number; state_code:string; state_name:string};
export type ApiCity = {city_id:number; city_name:string};

export function getCountries() {
  return get<ApiCountry[]>('/locations/countries');
}

export function getStates(countryCode:string) {
  return get<ApiState[]>('/locations/countries/' + encodeURIComponent(countryCode) + '/states');
}

// A state can have ~1900 cities
export function getCities(stateId:number|string) {
  return get<ApiCity[]>('/locations/states/' + encodeURIComponent(String(stateId)) + '/cities');
}

// ---- Admin panel (all calls send the login cookie; the backend checks the permissions) ----
export type ApiMe = ApiUser & {
  is_staff:boolean; is_super_admin:boolean; roles:{role_code:string; role_name:string}[]; permissions:string[];
};

export type ApiAdminStats = {
  orders_today:number; orders_total:number; revenue_total:string|number|null;
  orders_by_status:Record<string,number>; designs_published:number; customers_total:number;
  recent_orders:{order_public_code:string; placed_at:string; customer:string; order_total:string|number; order_status:string}[];
};
export type ApiDashStat = {value:string|number; change_pct:number|null};
export type ApiAdminDashboard = {
  days:number;
  stats:{revenue:ApiDashStat|null; orders:ApiDashStat; customers:ApiDashStat; designs:ApiDashStat&{new_in_period:number}};
  series:{day:string; revenue:string|number|null; orders:number; customers:number}[];
  orders_by_status:Record<string,number>;
  recent_orders:{order_public_code:string; placed_at:string; order_total:string|number; order_status:string; customer:string; title:string|null; preview_url:string|null; size_code:string|null; color_name:string|null; item_count:number}[];
  top_products:{design_id:number; title:string|null; preview_url:string|null; units:number; revenue:string|number|null}[];
  activity:{text:string; at:string; kind:string}[];
  inventory:{has_inventory:boolean; threshold:number; low_stock:{product_name:string; color_name:string|null; size_code:string|null; available:number}[]};
};
export function getAdminDashboard(days:number) {
  return request<ApiAdminDashboard>('GET', '/admin/dashboard?days=' + days, undefined, true);
}
export function getAdminStats() {
  return request<ApiAdminStats>('GET', '/admin/stats', undefined, true);
}

export type ApiAdminOrderRow = {
  order_public_code:string; placed_at:string; contact_email:string; customer_name:string|null;
  item_count:number; order_total:string|number; order_status:string; payment_status:string;
};
export function getAdminOrders({status, search, limit = 20, offset = 0}:{status?:string; search?:string; limit?:number; offset?:number} = {}) {
  const q = new URLSearchParams();
  if (status) q.set('status', status);
  if (search) q.set('search', search);
  q.set('limit', String(limit));
  q.set('offset', String(offset));
  return request<{items:ApiAdminOrderRow[]; total:number}>('GET', '/admin/orders?' + q.toString(), undefined, true);
}

export type ApiAdminOrder = {
  order_public_code:string; placed_at:string; order_status:string; payment_status:string;
  item_subtotal:string|number; discount_total:string|number; discount_name:string|null;
  shipping_total:string|number; tax_total:string|number; order_total:string|number;
  contact_email:string; customer:{user_id:number; full_name:string; email:string}|null;
  carrier?:string|null; tracking_number?:string|null; tracking_url?:string|null;
  shipping_address:{recipient_name:string; phone_number:string; line_1:string; line_2:string|null; city:string; state_region:string; postal_code:string; country_code:string}|null;
  billing_address?:{recipient_name:string; phone_number:string; line_1:string; line_2:string|null; city:string; state_region:string; postal_code:string; country_code:string}|null;
  items:{title:string; preview_url:string|null; product_name:string|null; color_name:string|null; size_code:string|null; quantity:number; unit_price:string|number; line_total:string|number; item_status:string}[];
  payments:{payment_public_code:string; action_type:string; provider_code:string; provider_reference:string|null; currency_code:string; amount:string|number; payment_status:string; reason:string|null; processed_at:string|null}[];
  status_history:{status_code:string; status_message:string|null; is_customer_visible:boolean; changed_at:string; changed_by_name:string|null}[];
};
export function getAdminOrder(code:string) {
  return request<ApiAdminOrder>('GET', '/admin/orders/' + encodeURIComponent(code), undefined, true);
}
export function changeOrderStatus(code:string, body:{new_status:string; message?:string; customer_visible:boolean; carrier?:string; tracking_number?:string}) {
  return request<ApiAdminOrder>('POST', '/admin/orders/' + encodeURIComponent(code) + '/status', body, true);
}
export function markOrderPaid(code:string) {
  return request<ApiAdminOrder>('POST', '/admin/orders/' + encodeURIComponent(code) + '/mark-paid', undefined, true);
}

// amount empty = refund everything that is left
export function refundOrder(code:string, body:{amount?:number; reason?:string}) {
  return request<ApiAdminOrder>('POST', '/admin/orders/' + encodeURIComponent(code) + '/refund', body, true);
}
export type ApiAdminUser = {
  user_id:number; full_name:string; email:string; account_status:string; last_login_at:string|null;
  roles:{role_code:string; role_name:string}[];
};
export function getAdminUsers(search = '') {
  return request<ApiAdminUser[]>('GET', '/admin/users' + (search ? '?search=' + encodeURIComponent(search) : ''), undefined, true);
}
export function createAdminUser(body:{full_name:string; email:string; password:string; roles:string[]}) {
  return request<ApiAdminUser>('POST', '/admin/users', body, true);
}
export function setUserRoles(userId:number, roles:string[]) {
  return request<ApiAdminUser>('PUT', '/admin/users/' + userId + '/roles', {roles}, true);
}
export function setUserDisabled(userId:number, disabled:boolean) {
  return request<ApiAdminUser>('POST', '/admin/users/' + userId + (disabled ? '/disable' : '/enable'), undefined, true);
}

export type ApiAdminRole = {
  role_code:string; role_name:string; description:string|null; is_system:boolean; is_staff:boolean;
  permissions:string[]; user_count:number;
};
export type ApiPermissionModule = {module:string; permissions:{permission_code:string; action:string; label:string}[]};
export function getAdminRoles() {
  return request<ApiAdminRole[]>('GET', '/admin/roles', undefined, true);
}
export function getAdminPermissions() {
  return request<ApiPermissionModule[]>('GET', '/admin/permissions', undefined, true);
}
export function createRole(body:{role_code:string; role_name:string; description:string; permissions:string[]}) {
  return request<ApiAdminRole>('POST', '/admin/roles', body, true);
}
export function updateRole(code:string, body:{role_name:string; description:string; permissions:string[]}) {
  return request<ApiAdminRole>('PUT', '/admin/roles/' + encodeURIComponent(code), body, true);
}
export function deleteRole(code:string) {
  return request<{message:string}>('DELETE', '/admin/roles/' + encodeURIComponent(code), undefined, true);
}

export type ApiCountrySetting = {code:string; name:string; phone_code:string; is_shipping_enabled:boolean; display_order:number; states_count:number};
export function getCountrySettings() {
  return request<ApiCountrySetting[]>('GET', '/admin/settings/countries', undefined, true);
}
export function setCountryShipping(code:string, enabled:boolean) {
  return request<ApiCountrySetting>('PUT', '/admin/settings/countries/' + encodeURIComponent(code), {is_shipping_enabled: enabled}, true);
}

// ---- Admin: designs ----
export type ApiAdminCategory = {
  category_id:number; name:string; slug:string; status:string;
  niches:{category_id:number; name:string; slug:string; status:string}[];
};
export function getAdminCategories() {
  return request<ApiAdminCategory[]>('GET', '/admin/categories', undefined, true);
}

// Active products (public endpoint), used for the product checkboxes of a new design
export function getActiveProducts() {
  return get<{product_id:number; product_name:string; product_type:string}[]>('/products');
}

export type ApiAdminDesignRow = {
  public_design_code:string; title:string; preview_url:string|null; category_name:string|null;
  design_status:string; source_platform:string; enabled_products:number; times_ordered:number;
  created_at:string; first_published_at:string|null;
};
export function getAdminDesigns({status, categoryId, search, source, limit = 24, offset = 0}:{status?:string; categoryId?:string; search?:string; source?:string; limit?:number; offset?:number} = {}) {
  const q = new URLSearchParams();
  if (status) q.set('status', status);
  if (categoryId) q.set('category_id', categoryId);
  if (search) q.set('search', search);
  if (source) q.set('source', source);
  q.set('limit', String(limit));
  q.set('offset', String(offset));
  return request<{items:ApiAdminDesignRow[]; total:number}>('GET', '/admin/designs?' + q.toString(), undefined, true);
}

export type ApiAdminDesign = {
  public_design_code:string; title:string; description:string|null; design_status:string;
  source_platform:string; source_reference:string|null; background_type:string|null;
  first_published_at:string|null; last_published_at:string|null; created_at:string; updated_at:string;
  preview_url:string|null; artwork_url:string|null; dark_artwork_url:string|null;
  art_tone?:string|null; art_tone_override?:string|null; // measured artwork tone and the admin's choice
  image:{mime_type:string|null; file_size_bytes:number|null; original_name:string|null};
  uploaded_by:string|null;
  category:{category_id:number|null; name:string|null; parent:{category_id:number; name:string}|null};
  tags:string[];
  products:{product_id:number; product_name:string; product_type:string; is_enabled:boolean; scale_percent:number; offset_y:number; print_width_in?:string|number|null; print_height_in?:string|number|null}[];
  times_ordered:number;
};
export function getAdminDesign(code:string) {
  return request<ApiAdminDesign>('GET', '/admin/designs/' + encodeURIComponent(code), undefined, true);
}
// multipart: image, title, description, category_id, tags ("a,b"), product_ids ("1,2"), status (draft|published)
export function createDesign(form:FormData) {
  return request<ApiAdminDesign>('POST', '/admin/designs', form, true);
}
export function updateDesign(code:string, body:{title?:string; description?:string|null; category_id?:number; tags?:string[]; product_ids?:number[]}) {
  return request<ApiAdminDesign>('PATCH', '/admin/designs/' + encodeURIComponent(code), body, true);
}
export function replaceDesignImage(code:string, file:File, allowWarnings = false) {
  const form = new FormData();
  form.append('image', file);
  form.append('allow_warnings', allowWarnings ? 'true' : 'false');
  return request<ApiAdminDesign>('POST', '/admin/designs/' + encodeURIComponent(code) + '/image', form, true);
}
export function setDesignStatus(code:string, status:string) {
  return request<ApiAdminDesign>('POST', '/admin/designs/' + encodeURIComponent(code) + '/status', {status}, true);
}
export function bulkDesignStatus(codes:string[], status:string) {
  return request<{updated:number; skipped:{code:string; reason:string}[]}>('POST', '/admin/designs/bulk-status', {codes, status}, true);
}

// Converts an API design into the Design type the existing JSX uses.
// rating / reviews / colors are not in the database, so they are 0 (the UI hides them).
// Does a shirt color suit the artwork? White artwork disappears on white or light shirts, black artwork on black or navy.
// A design with its own dark-shirt artwork works on every color.
export function suitsArt(hex:string|null|undefined, tone?:string|null, hasDarkImage?:boolean):boolean {
  if (!hex || !tone || tone === 'mixed' || tone === 'all' || hasDarkImage) return true;
  const n = parseInt(hex.replace('#', ''), 16);
  if (Number.isNaN(n)) return true;
  const brightness = (0.299 * (n >> 16 & 255) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) / 255; // 0 black .. 1 white
  if (tone === 'light') return brightness < 0.55;
  if (tone === 'dark') return brightness > 0.3;   // black, navy, charcoal, maroon are too dark
  return true;
}

// ---- Which shirt colors an artwork looks good on ----
// The backend measures the artwork's main colors (art_palette). For each shirt color we add up the part of the
// artwork that stays visible on it (artwork colors far enough from the shirt color) and how much the
// brightness differs. Brown artwork on a Chocolate shirt: most of it disappears, so Chocolate is not offered.
type Palette=[string,number][];
function hexRgb(hex?:string|null):number[]|null{
  const n=parseInt((hex||'').replace('#',''),16);
  return hex&&!Number.isNaN(n)?[n>>16&255,n>>8&255,n&255]:null;
}
// Color difference 0 (same) .. ~1 (black vs white), weighted the way eyes see it ("redmean")
function colorDiff(a:number[],b:number[]){
  const r=(a[0]+b[0])/2,dr=a[0]-b[0],dg=a[1]-b[1],db=a[2]-b[2];
  return Math.sqrt((2+r/256)*dr*dr+4*dg*dg+(2+(255-r)/256)*db*db)/765;
}
const luma=(c:number[])=>(0.299*c[0]+0.587*c[1]+0.114*c[2])/255;
export function parsePalette(json?:string|null):Palette|null{
  try{const p=JSON.parse(json||'');return Array.isArray(p)&&p.length?p:null}catch{return null}
}
// Score per shirt color: share of the artwork that stays visible (0..1) + a little for brightness contrast
export function shirtScore(hex:string|null|undefined,palette:Palette):number{
  const shirt=hexRgb(hex);if(!shirt)return 0;
  let visible=0,contrast=0,total=0;
  for(const [h,w] of palette){const c=hexRgb(h);if(!c)continue;total+=w;
    if(colorDiff(c,shirt)>0.2)visible+=w;contrast+=w*Math.abs(luma(c)-luma(shirt))}
  return total?visible/total+0.3*contrast/total:0;
}
// Classic shirt colors win a tie: they are shown first when the artwork looks great on them too
const CLASSIC:Record<string,number>={Black:.25,White:.2,Navy:.18,'Sport Grey':.12,Grey:.12,Ash:.1,Natural:.12,Sand:.12,Charcoal:.1,Maroon:.08,'Royal Blue':.08,Red:.06,'Forest Green':.06};
// The shirt colors that suit the artwork, in the original order, and the same colors best first.
// A color is offered when at least 80% of the artwork stays visible on it; at least 5 colors are always offered.
export function suitableColors<T extends {name?:string;color_name?:string;hex:string|null}>(list:T[],palette:Palette|null,tone?:string|null,hasDarkImage?:boolean):{ok:T[];best:T[]}{
  if(!palette||hasDarkImage){const ok=list.filter(c=>suitsArt(c.hex,tone,hasDarkImage));return {ok,best:ok}}
  const scored=list.map(c=>({c,s:shirtScore(c.hex,palette)}));
  const keep=new Set([...scored].sort((x,y)=>y.s-x.s).filter((x,i)=>x.s>=0.8||i<5).map(x=>x.c));
  const rank=(x:{c:T;s:number})=>x.s+(x.s>=0.9?CLASSIC[x.c.name||x.c.color_name||'']||0:0);
  return {ok:list.filter(c=>keep.has(c)),best:scored.filter(x=>keep.has(x.c)).sort((x,y)=>rank(y)-rank(x)).map(x=>x.c)};
}

export function toDesign(a:ApiDesign):Design {
  const palette = parsePalette(a.art_palette);
  const fit = suitableColors((a.colors || []).map(c => ({name: c.color_name, hex: c.color_hex})), palette, a.art_tone, !!a.dark_preview_url);
  const prices = [a.starting_price, ...(a.products || []).map(p => p.starting_price)]
    .filter(x => x !== null && x !== undefined)
    .map(Number)
    .filter(n => n > 0);
  return {
    id: a.public_design_code,
    name: a.title,
    price: prices.length ? Math.min(...prices) : 0,
    rating: Number(a.rating_avg || 0),
    reviews: Number(a.rating_count || 0),
    category: a.category_name || '',
    colors: 0,
    image: thumbUrl(a.preview_url),
    darkImage: thumbUrl(a.dark_preview_url),
    scale: a.scale_percent === null || a.scale_percent === undefined ? null : Number(a.scale_percent),
    offset: a.offset_y === null || a.offset_y === undefined ? null : Number(a.offset_y),
    description: a.description || null,
    // only the shirt colors that suit the artwork
    swatches: fit.ok,
    bestSwatches: fit.best,
    palette,
    tone: a.art_tone,
    artColor: a.art_color,
  };
}

// ---- Promo code remembered for this cart (browser session) ----
const PROMO_KEY = 'printsteez-promo';
export function savedPromo():string { try { return sessionStorage.getItem(PROMO_KEY) || ''; } catch { return ''; } }
export function savePromo(code:string) { try { if (code) sessionStorage.setItem(PROMO_KEY, code); else sessionStorage.removeItem(PROMO_KEY); } catch {} }

// ---- Reviews ----
export type ApiReview = {review_id:number; name:string; rating:number; title:string|null; body:string|null; verified_purchase:boolean; created_at:string};
export type ApiReviewPage = {average:number; count:number; breakdown:Record<string,number>; items:ApiReview[]; limit:number; offset:number};
export function getReviews(code:string, limit = 5, offset = 0) {
  return get<ApiReviewPage>('/designs/' + encodeURIComponent(code) + '/reviews?limit=' + limit + '&offset=' + offset);
}
export function submitReview(code:string, body:{name:string; email:string; rating:number; title?:string; body?:string}) {
  return request<{status:string; verified_purchase:boolean}>('POST', '/designs/' + encodeURIComponent(code) + '/reviews', body, true);
}

// ---- Admin: promo codes, discount rules, reviews ----
export type ApiPromo = {
  promo_id:number; code:string; description:string|null; discount_type:'percent'|'fixed_amount'; discount_value:string|number;
  min_subtotal:string|number; starts_at:string; ends_at:string|null; max_uses:number|null; uses_count:number;
  max_uses_per_email:number|null; status:'active'|'paused'; created_at:string; show_on_site?:boolean;
};
export type ApiPromoBody = {
  code:string; description:string|null; discount_type:'percent'|'fixed_amount'; discount_value:number; min_subtotal:number;
  starts_at:string|null; ends_at:string|null; max_uses:number|null; max_uses_per_email:number|null; status:'active'|'paused'; show_on_site:boolean;
};
export function getPromoCodes() { return request<ApiPromo[]>('GET', '/admin/promo-codes', undefined, true); }
export function createPromoCode(body:ApiPromoBody) { return request<ApiPromo>('POST', '/admin/promo-codes', body, true); }
export function updatePromoCode(id:number, body:ApiPromoBody) { return request<ApiPromo>('PUT', '/admin/promo-codes/' + id, body, true); }
export type ApiDiscountRule = {
  discount_rule_id:number; rule_name:string; rule_type:'bundle'|'bulk'; min_total_quantity:number|null;
  required_product_types_json:string[]|null; discount_type:'percent'|'fixed_amount'; discount_value:string|number; rule_status:string;
};
export function getDiscountRules() { return request<ApiDiscountRule[]>('GET', '/admin/discount-rules', undefined, true); }
export function updateDiscountRule(id:number, body:{discount_value:number; rule_status:string}) {
  return request<ApiDiscountRule>('PUT', '/admin/discount-rules/' + id, body, true);
}
export type ApiAdminReview = {
  review_id:number; reviewer_name:string; reviewer_email:string; rating:number; title:string|null; body:string|null;
  status:'pending'|'approved'|'hidden'; verified_purchase:boolean; created_at:string; design_title:string; public_design_code:string;
};
export function getAdminReviews(status = '', limit = 20, offset = 0) {
  return request<{items:ApiAdminReview[]; counts:Record<string,number>; total:number}>('GET', '/admin/reviews?limit=' + limit + '&offset=' + offset + (status ? '&status=' + status : ''), undefined, true);
}
export function setReviewStatus(id:number, status:string) { return request<{review_id:number; status:string}>('POST', '/admin/reviews/' + id + '/status', {status}, true); }
export function deleteReview(id:number) { return request<{deleted:number}>('DELETE', '/admin/reviews/' + id, undefined, true); }

// ---- Password reset, profile, contact, newsletter, returns ----
export function forgotPassword(email:string) { return request<{message:string}>('POST', '/auth/forgot-password', {email}); }
export function resetPassword(token:string, password:string) { return request<{message:string}>('POST', '/auth/reset-password', {token, password}); }
export function updateProfile(full_name:string) { return request<{full_name:string; email:string}>('PUT', '/me/profile', {full_name}, true); }
export function changePassword(current_password:string, new_password:string) { return request<{message:string}>('POST', '/me/password', {current_password, new_password}, true); }
export function deleteAccount(password:string) { return request<{message:string}>('POST', '/me/delete', {password}, true); }
export function sendContact(body:{full_name:string; email:string; message:string}) { return request<{message:string}>('POST', '/contact', body); }
export function subscribeNewsletter(email:string) { return request<{message:string}>('POST', '/newsletter', {email}); }
export function unsubscribeNewsletter(token:string) { return request<{message:string}>('POST', '/newsletter/unsubscribe', {token}); }
// POST /orders/returns (multipart; the order number + email prove it is the customer's order)
export function createReturn(form:FormData) { return request<{return_id:number; status:string}>('POST', '/orders/returns', form); }
// ---- Admin: messages, newsletter, returns (permission support.manage) ----
export type ApiMessage = {message_id:number; full_name:string; email:string; message:string; status:string; created_at:string; replied_at:string|null};
export function getAdminMessages(status:string, limit:number, offset:number) {
  return request<{items:ApiMessage[]; total:number; counts:Record<string,number>}>('GET', '/admin/messages?' + new URLSearchParams({status, limit:String(limit), offset:String(offset)}).toString(), undefined, true);
}
export function setMessageStatus(id:number, status:'read'|'replied') { return request<{ok:boolean}>('POST', '/admin/messages/' + id + '/status', {status}, true); }
export type ApiSubscriber = {email:string; subscribed_at:string; unsubscribed_at:string|null; unsubscribe_url:string};
export function getAdminNewsletter(limit:number, offset:number) {
  return request<{items:ApiSubscriber[]; total:number}>('GET', '/admin/newsletter?' + new URLSearchParams({limit:String(limit), offset:String(offset)}).toString(), undefined, true);
}
export type ApiReturn = {return_id:number; order_public_code:string; contact_email:string; reason:string; details:string|null; items:{title:string; quantity:number}[]; photo_url:string|null; status:string; admin_note:string|null; created_at:string; decided_at:string|null};
export function getAdminReturns(status:string, limit:number, offset:number) {
  return request<{items:ApiReturn[]; total:number; counts:Record<string,number>}>('GET', '/admin/returns?' + new URLSearchParams({status, limit:String(limit), offset:String(offset)}).toString(), undefined, true);
}
export function decideReturn(id:number, decision:'approved'|'rejected', note:string) { return request<{ok:boolean}>('POST', '/admin/returns/' + id + '/decision', {decision, note: note || undefined}, true); }
// ---- Artwork check, dark shirt artwork, placement, fulfillment (admin) ----
export function checkArtwork(file:File) {
  const form = new FormData();
  form.append('image', file);
  return request<{warnings:string[]}>('POST', '/admin/designs/check-artwork', form, true);
}
export function uploadDarkImage(code:string, file:File) {
  const form = new FormData();
  form.append('image', file);
  return request<ApiAdminDesign>('POST', '/admin/designs/' + encodeURIComponent(code) + '/dark-image', form, true);
}
export function removeDarkImage(code:string) {
  return request<ApiAdminDesign>('DELETE', '/admin/designs/' + encodeURIComponent(code) + '/dark-image', undefined, true);
}
// Shirt colors for a design: null = automatic (from the artwork), 'light' / 'dark' / 'all'
export function setArtTone(code:string, override:string|null) {
  return request<{ok:boolean}>('PUT', '/admin/designs/' + encodeURIComponent(code) + '/art-tone', {override}, true);
}
export function setPlacement(code:string, productId:number, scale_percent:number, offset_y:number) {
  return request<ApiAdminDesign>('PUT', '/admin/designs/' + encodeURIComponent(code) + '/products/' + productId + '/placement', {scale_percent, offset_y}, true);
}
// Downloads / printable pages (opened in a new tab; the login cookie is sent with the request)
export const printFilesUrl = (code:string) => API_URL + '/admin/orders/' + encodeURIComponent(code) + '/print-files';
export const packingSlipUrl = (code:string) => API_URL + '/admin/orders/' + encodeURIComponent(code) + '/packing-slip';
export const bulkSlipsUrl = (codes:string[]) => API_URL + '/admin/fulfillment/packing-slips?codes=' + encodeURIComponent(codes.join(','));
export const bulkCsvUrl = (codes:string[]) => API_URL + '/admin/fulfillment/export.csv?codes=' + encodeURIComponent(codes.join(','));


// ---------------------------------------------------------------- Store settings + collections (admin controlled)
export type ApiSettings = {
  free_shipping_threshold?:number; standard_shipping_price?:number; express_shipping_enabled?:boolean; express_shipping_price?:number;
  standard_shipping_days?:{min:number;max:number}; express_shipping_days?:{min:number;max:number}; delivery_business_days?:{min:number;max:number};
  announcement_text?:string; support_email?:string; support_phone?:string; social_links?:Record<string,string>;
  shipping_methods?:ApiShippingMethod[];
  // admin > Content
  size_chart?:Record<string,{size:string;chest:number;length:number}[]>;
  hero_banner?:{image_url?:string;alt?:string;link?:string};
  about_text?:string;
  faq_items?:{q:string;a:string}[];
};
export type ApiCollection = {slug:string; name:string; description:string|null; alt:string; banner_url:string|null; show_on_home:boolean};
export function getSettings() { return get<ApiSettings>('/settings'); }
export function getCollections() { return get<ApiCollection[]>('/collections'); }

// ---------------------------------------------------------------- Admin catalog (admin_catalog.py)
const adm = <T,>(method:string, path:string, body?:unknown) => request<T>(method, path, body, true);
export type ApiStoreSetting = {key:string; value:unknown; description:string; type:string};
export const getStoreSettings = () => adm<ApiStoreSetting[]>('GET', '/admin/store-settings');
export const saveStoreSettings = (values:Record<string,unknown>) => adm<{saved:string[]}>('PUT', '/admin/store-settings', {values});

export type ApiCatalogCategory = {category_id:number; parent_category_id:number|null; category_name:string; category_slug:string; description:string|null;
  category_status:string; is_trending:boolean; display_order:number; banner_url:string|null; icon_url:string|null; published_designs:number; niches?:ApiCatalogCategory[]};
export type ApiCategoryBody = {name:string; slug?:string; parent_id?:number|null; description?:string; status:string; is_trending:boolean; display_order:number};
export const getCatalogCategories = () => adm<ApiCatalogCategory[]>('GET', '/admin/catalog/categories');
export const createCategory = (b:ApiCategoryBody) => adm<ApiCatalogCategory>('POST', '/admin/catalog/categories', b);
export const updateCategory = (id:number, b:ApiCategoryBody) => adm<ApiCatalogCategory>('PUT', '/admin/catalog/categories/' + id, b);
export function uploadCategoryImage(id:number, kind:'banner'|'icon', file:File) {
  const f = new FormData(); f.append('kind', kind); f.append('image', file);
  return adm<ApiCatalogCategory>('POST', '/admin/catalog/categories/' + id + '/image', f);
}
export const removeCategoryImage = (id:number, kind:'banner'|'icon') => adm<ApiCatalogCategory>('DELETE', '/admin/catalog/categories/' + id + '/image?kind=' + kind);

export type ApiAdminCollection = {collection_id:number; collection_name:string; collection_slug:string; description:string|null; banner_alt:string|null;
  match_terms:string[]; category_slug:string|null; collection_status:string; show_on_home:boolean; display_order:number; banner_url:string|null;
  picked_designs:number; published_designs:number|null};
export type ApiCollectionBody = {name:string; slug?:string; description?:string; banner_alt?:string; match_terms:string[]; category_slug?:string|null;
  status:string; show_on_home:boolean; display_order:number};
export type ApiPickedDesign = {public_design_code:string; title:string; design_status:string; preview_url:string|null};
export const getAdminCollections = () => adm<ApiAdminCollection[]>('GET', '/admin/catalog/collections');
export const createCollection = (b:ApiCollectionBody) => adm<ApiAdminCollection>('POST', '/admin/catalog/collections', b);
export const updateCollection = (id:number, b:ApiCollectionBody) => adm<ApiAdminCollection>('PUT', '/admin/catalog/collections/' + id, b);
export function uploadCollectionBanner(id:number, file:File) {
  const f = new FormData(); f.append('image', file);
  return adm<ApiAdminCollection>('POST', '/admin/catalog/collections/' + id + '/banner', f);
}
export const getCollectionPicks = (id:number) => adm<ApiPickedDesign[]>('GET', '/admin/catalog/collections/' + id + '/designs');
export const addCollectionPicks = (id:number, codes:string[]) => adm<{added:number}>('POST', '/admin/catalog/collections/' + id + '/designs', {codes});
export const removeCollectionPick = (id:number, code:string) => adm<{removed:number}>('DELETE', '/admin/catalog/collections/' + id + '/designs/' + encodeURIComponent(code));
export const getFeaturedDesigns = () => adm<ApiPickedDesign[]>('GET', '/admin/catalog/featured');
export const setFeatured = (code:string, featured:boolean) => adm<{is_featured:boolean}>('POST', '/admin/designs/' + encodeURIComponent(code) + '/featured', {featured});

export type ApiAdminVariant = {product_variant_id:number; sku:string; color_name:string|null; color_hex:string|null; size_code:string|null;
  customer_price:string|number; compare_at_price:string|number|null; variant_status:string; quantity_on_hand:number|null; quantity_reserved:number|null; reorder_level:number|null};
export type ApiAdminProduct = {product_id:number; product_code:string; product_type:string; product_name:string; description:string|null;
  material_details:string|null; care_instructions:string|null; product_status:string; production_days_min:number; production_days_max:number; variants:ApiAdminVariant[]};
export const getAdminProducts = () => adm<{products:ApiAdminProduct[]; low_stock_threshold:number}>('GET', '/admin/catalog/products');
export const updateProduct = (id:number, b:Omit<ApiAdminProduct,'product_id'|'product_code'|'product_type'|'variants'>) => adm<ApiAdminProduct>('PUT', '/admin/catalog/products/' + id, b);
export const setProductPricing = (id:number, base_price:number, surcharges:Record<string,number>, compare_at_base:number|null = null) => adm<ApiAdminProduct>('POST', '/admin/catalog/products/' + id + '/pricing', {base_price, surcharges, compare_at_base});
export const addProductColor = (id:number, b:{color_name:string; color_hex:string; sizes:string[]; price:number}) => adm<ApiAdminProduct>('POST', '/admin/catalog/products/' + id + '/colors', b);
export const updateVariant = (id:number, b:{customer_price?:number; compare_at_price?:number; clear_compare_at?:boolean; variant_status?:string}) => adm<{customer_price:number; compare_at_price:number|null; variant_status:string}>('PUT', '/admin/catalog/variants/' + id, b);
export const setVariantStock = (id:number, quantity_on_hand:number, reorder_level:number) => adm<unknown>('PUT', '/admin/catalog/variants/' + id + '/stock', {quantity_on_hand, reorder_level});
export const clearVariantStock = (id:number) => adm<unknown>('DELETE', '/admin/catalog/variants/' + id + '/stock');

export type ApiCustomer = {user_id:number; full_name:string; email:string; account_status:string; created_at:string; last_login_at:string|null;
  marketing_allowed:boolean; orders_count:number; total_spent:string|number; last_order_at:string|null};
export type ApiCustomerDetail = ApiCustomer & {
  orders:{order_public_code:string; placed_at:string; order_status:string; payment_status:string; order_total:string|number}[];
  addresses:{address_label:string; recipient_name:string; line_1:string; line_2:string|null; city:string; state_region:string; postal_code:string; country_code:string}[];
  reviews:{rating:number; title:string|null; status:string; created_at:string; design_title:string}[];
};
export const getCustomers = (search:string, offset:number, limit = 30) => adm<{items:ApiCustomer[]; total:number}>('GET', '/admin/customers?' + new URLSearchParams({search, offset:String(offset), limit:String(limit)}));
export const getCustomer = (id:number) => adm<ApiCustomerDetail>('GET', '/admin/customers/' + id);
export const setCustomerStatus = (id:number, disabled:boolean) => adm<{account_status:string}>('POST', '/admin/customers/' + id + '/status', {disabled});
export const reportCsvUrl = (kind:'orders'|'customers'|'designs') => API_URL + '/admin/reports/' + kind + '.csv';

export type ApiImportRow = {row:number; result:string; detail:string};
export function importDesigns(sheet:File, images:File[], opts:{dryRun:boolean; allowOpaque:boolean; createCategories:boolean}) {
  const f = new FormData();
  f.append('sheet', sheet); images.forEach(i => f.append('images', i));
  f.append('dry_run', String(opts.dryRun)); f.append('allow_opaque', String(opts.allowOpaque)); f.append('create_categories', String(opts.createCategories));
  return adm<{ok:boolean; dry_run?:boolean; imported:number; rows:ApiImportRow[]}>('POST', '/admin/designs/import', f);
}

// ---------------------------------------------------------------- Account: wishlist + address book (customer_extras.py)
const me = <T,>(method:string, path:string, body?:unknown) => request<T>(method, path, body, true);
export const getMyWishlist = () => me<{codes:string[]}>('GET', '/me/wishlist');
export const mergeMyWishlist = (codes:string[]) => me<{codes:string[]}>('POST', '/me/wishlist/merge', {codes});
export const addToMyWishlist = (code:string) => me<{codes:string[]}>('PUT', '/me/wishlist/' + encodeURIComponent(code));
export const removeFromMyWishlist = (code:string) => me<{codes:string[]}>('DELETE', '/me/wishlist/' + encodeURIComponent(code));

export type ApiAddress = {address_id:number; address_label:string; recipient_name:string; phone_number:string; line_1:string; line_2:string|null;
  city:string; state_region:string; postal_code:string; country_code:string; is_default_shipping:boolean};
export type ApiSavedAddressBody = Omit<ApiAddress,'address_id'>;
export const getMyAddresses = () => me<ApiAddress[]>('GET', '/me/addresses');
export const addMyAddress = (b:ApiSavedAddressBody) => me<ApiAddress[]>('POST', '/me/addresses', b);
export const updateMyAddress = (id:number, b:ApiSavedAddressBody) => me<ApiAddress[]>('PUT', '/me/addresses/' + id, b);
export const deleteMyAddress = (id:number) => me<ApiAddress[]>('DELETE', '/me/addresses/' + id);

// ---------------------------------------------------------------- /find directory
export type ApiDirectory = {
  interests:{name:string; slug:string; designs:number; niches:{name:string; slug:string; designs:number}[]}[];
  collections:{name:string; slug:string}[];
  tags:{tag:string; designs:number}[];
};
export const getDirectory = () => get<ApiDirectory>('/directory');

// ---------------------------------------------------------------- Admin > Content
export function uploadHeroImage(file:File) {
  const f = new FormData(); f.append('image', file);
  return request<{image_url:string}>('POST', '/admin/content/hero-image', f, true);
}
