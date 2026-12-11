// Store-wide settings used by the Header, Home page and Footer. Change a value here and it updates everywhere.
export const STORE_NAME = 'PrintSteez';
export const COPYRIGHT_YEAR = 2026;

// Orders at or above this subtotal ship free. The backend has its own rule (SHIPPING_METHODS in main.py): keep both in sync.
export const FREE_SHIPPING_THRESHOLD = 75;
export const FREE_SHIPPING_LABEL = '$' + FREE_SHIPPING_THRESHOLD;

// Card logos in the footer. Keep false until a real payment gateway exists (checkout is demo-only).
export const SHOW_PAYMENT_ICONS = false;

// Promo banner (top bar). The promo system is not built yet, so it stays hidden.
export const SHOW_PROMO_BANNER = false;
export const PROMO_CODE = 'STEEZ10';
export const PROMO_TEXT = 'for 10% Off Your First Order';

// Curated collections, each at /collections/<slug>. The banner is public/collections/<slug>.webp (its title and
// "Shop Collection" button are drawn in the image). Which designs belong to it:
//   terms    = designs whose title or one of its tags contains ANY of these words (max 10)
//   category = designs in this interest (and its niches)
// With both set, a design must match both. Add a collection here and it appears on the home page, in the
// header "Collections" menu and at its own URL.
// banner_url / show_on_home come from the API (admin > Collections); the list below is only the fallback when the API is down.
export type Collection = {slug:string; name:string; alt:string; description:string; terms?:string[]; category?:string; banner_url?:string|null; show_on_home?:boolean};
export const COLLECTIONS:Collection[] = [
  {slug:'nature', name:'Nature Collection', alt:'Nature Collection: wilderness-inspired graphic tees. Shop Collection',
   description:'Forests, mountains and wild animals: original nature graphic tees, designed in-house.',
   terms:['nature','forest','mountain','animal']},
  // Anime titles rarely say "anime", so this collection uses the Anime interest instead of words
  {slug:'anime', name:'Anime Collection', alt:'Anime Collection: iconic styles for anime fans. Shop Collection',
   description:'Iconic styles for anime fans, designed in-house by the PrintSteez team.',
   category:'anime'},
  {slug:'retro', name:'Retro Collection', alt:'Retro Collection: vintage vibes, modern tees. Shop Collection',
   description:'Vintage vibes on modern tees: retro, 80s and 90s classics.',
   terms:['retro','vintage','80s','90s','classic']},
];
// Banner: uploaded in admin, else the built-in public/collections/<slug>.webp (only for the 3 starter collections), else none.
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
export const collectionImage = (c:Collection):string|null => c.banner_url ? API_BASE + c.banner_url : (['nature','anime','retro'].includes(c.slug) ? '/collections/' + c.slug + '.webp' : null);
export const collectionHref = (c:Collection) => '/collections/' + c.slug;
export const findCollection = (slug:string) => COLLECTIONS.find(c => c.slug === slug.toLowerCase()) || null;

// Product types: URL value (/designs?product_type=...) -> label and the API product_type. A type appears in
// menus and links only while it has at least one active product (GET /products).
export const PRODUCT_TYPES:{slug:string; label:string; api:string}[] = [
  {slug:'tshirt', label:'T-Shirts', api:'tshirt'},
  {slug:'hoodie', label:'Hoodies', api:'hoodie'},
  {slug:'longsleeve', label:'Long Sleeves', api:'long_sleeve'},
  {slug:'sweatshirt', label:'Sweatshirts', api:'sweatshirt'},
  {slug:'tanktop', label:'Tank Tops', api:'tank_top'},
  {slug:'sweatpants', label:'Sweatpants', api:'sweatpants'},
];
export const productTypeHref = (slug:string) => '/designs?product_type=' + slug;

// Social profiles. An icon is shown only when its URL is filled in (https only); links open in a new tab.
export const SOCIAL_LINKS:{instagram:string; tiktok:string; youtube:string; x:string; facebook:string} = {
  instagram: '',
  tiktok: '',
  youtube: '',
  x: '',
  facebook: '',
};

// Shipping and returns facts used on the help pages (keep in line with the backend SHIPPING_METHODS)
export const SHIPS_TO = 'the United States';
export const RETURN_DAYS = 30;
// Printing time before an order ships (products.production_days_min/max in the database: 2-4 tees, 3-5 hoodies)
export const PRODUCTION_TIME = '2–5 business days';

// "Estimated delivery" box on the design page: from today, this many business days (Mon-Fri) at the earliest and latest.
// Covers printing plus standard shipping.
export const DELIVERY_BUSINESS_DAYS = {min:5, max:8};

// Size guide on the design page. Empty = no measurements shown (only fit notes and the available sizes).
// Fill in with the real measurements of your blank shirts, in inches, e.g. {size:'M', chest:20, length:29}.
export const SIZE_CHART:{size:string; chest:number; length:number}[] = [];

// Sizes customers can see and choose, in display order. Each product only shows the sizes it has
// (T-Shirt S-5XL, Tank Top XS-5XL, Hoodie / Sweatshirt / Sweatpants S-3XL).
export const SIZES = ['XS','S','M','L','XL','2XL','3XL','4XL','5XL'];
export const HIDDEN_SIZES:string[] = [];
export const isHiddenSize = (code:string|null|undefined) => !!code && HIDDEN_SIZES.includes(code.trim().toUpperCase());

// ---- Mockups: everything about the blank shirt photos lives here ----
// area: where the design is printed, in % of the mockup. top = from the top edge, width = print width at 100% scale.
// A design's own placement (admin > design > Placement) scales the width (50-120%) and moves it up/down.
// Where the artwork sits on each mockup photo (public/mockups/<file>-white.webp, 648x780, garment centered).
//   center = middle of the print area, % from the top     cx = middle, % from the left
//   width  = artwork width at 100% scale, % of the photo width
// The artwork grows and shrinks around the center, so it always stays in the middle of the chest.
export const MOCKUP_AREAS:Record<string,{file:string; center:number; cx:number; width:number}> = {
  tshirt: {file:'tee', center:41, cx:50, width:40},
  tshirt_vneck: {file:'vneck', center:47, cx:50, width:48},   // V-Neck style
  // Women fit photos (narrower body, so the artwork is a smaller share of the photo)
  tshirt_women: {file:'tee-women', center:42, cx:50, width:32},
  tshirt_vneck_women: {file:'vneck-women', center:47, cx:50, width:44},
  hoodie: {file:'hoodie', center:46, cx:50, width:36},  // chest: a little below the hood, above the pocket
  sweatshirt: {file:'sweatshirt', center:44, cx:50, width:42},  // placeholder drawing until a real photo is added
  long_sleeve: {file:'longsleeve', center:40, cx:50, width:36},
  long_sleeve_women: {file:'longsleeve-women', center:41, cx:50, width:31},
  tank_top: {file:'tank', center:46, cx:50, width:42},
  sweatpants: {file:'sweatpants', center:30, cx:64, width:18},  // left leg (right side of the photo)
};
// Mockup key for a product: the V-Neck style has its own photo
export function mockupKey(productType?:string|null, styleName?:string|null):string {
  return productType==='tshirt'&&styleName==='V-Neck'?'tshirt_vneck':productType||'tshirt';
}
export const MOCKUP_COLORS = [
  {name:'Black', hex:'#171717'}, {name:'White', hex:'#FFFFFF'}, {name:'Navy', hex:'#1F2A44'},
  {name:'Heather Grey', hex:'#9EA3A8'}, {name:'Red', hex:'#C8102E'},
];
// Real mockup photos in public/mockups, named <file>-<color>.webp (color lower case, spaces as "-").
// Every other color is the <file>-white.webp photo tinted with the color. To use a real photo for a color, drop it in
// public/mockups and add its name here, e.g. 'hoodie-black'.
export const REAL_MOCKUPS:string[] = [];
