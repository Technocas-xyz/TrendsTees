// Cute sticker-style icons (our own drawings) for the category bar, the Shop menu and the Shop All page.
// Every icon is a small 40x40 drawing with a dark outline and the PrintSteez colors (purple, lilac, orange, amber, pink).
// StickerIcon picks the drawing from a category slug (exact slug first, then a keyword inside the slug).

const O='#1E1B3A';                  // outline
const P='#7C3AED',L='#C4B5FD',OR='#F97316',AM='#FBBF24',PK='#F472B6',W='#FFFFFF',G='#34D399',BR='#92400E',CR='#FEF3C7';
const line={stroke:O,strokeWidth:1.8,strokeLinejoin:'round' as const,strokeLinecap:'round' as const};

type Draw=()=>React.ReactNode;
const D:Record<string,Draw>={
  // Movies: popcorn bucket
  popcorn:()=><>
    <circle cx="14" cy="13" r="4.2" fill={CR} {...line}/><circle cx="20" cy="10.5" r="4.6" fill={CR} {...line}/><circle cx="26" cy="13" r="4.2" fill={CR} {...line}/>
    <path d="M10 15h20l-2.6 19a2 2 0 0 1-2 1.7H14.6a2 2 0 0 1-2-1.7z" fill={W} {...line}/>
    <path d="M15.2 15.5l1 19.6M24.8 15.5l-1 19.6" stroke={OR} strokeWidth="3.4"/><path d="M10 15h20l-2.6 19a2 2 0 0 1-2 1.7H14.6a2 2 0 0 1-2-1.7z" fill="none" {...line}/>
  </>,
  // Television: retro TV with a smile
  tv:()=><>
    <path d="M15 9l5 4.5L25 8" fill="none" {...line}/>
    <rect x="6" y="13" width="28" height="20" rx="5" fill={P} {...line}/>
    <rect x="9.5" y="16.5" width="16" height="13" rx="3" fill={L} {...line}/>
    <circle cx="14.5" cy="22" r="1.1" fill={O}/><circle cx="20.5" cy="22" r="1.1" fill={O}/><path d="M15.5 25.2q2 1.8 4 0" fill="none" {...line} strokeWidth={1.4}/>
    <circle cx="30" cy="19" r="1.6" fill={AM} {...line} strokeWidth={1.2}/><circle cx="30" cy="25" r="1.6" fill={OR} {...line} strokeWidth={1.2}/>
  </>,
  // Food: burger and a drink
  food:()=><>
    <path d="M27 12l1.5-6 3 .6" fill="none" {...line}/>
    <path d="M24 13h10l-1.6 21h-6.8z" fill={PK} {...line}/><path d="M24.6 19h8.8" {...line}/>
    <path d="M4 22a10 7.5 0 0 1 20 0z" fill={AM} {...line}/>
    <circle cx="10" cy="18" r=".7" fill={CR}/><circle cx="14" cy="16.6" r=".7" fill={CR}/><circle cx="18" cy="18.2" r=".7" fill={CR}/>
    <path d="M3.5 24.5q2.5-2.5 5 0t5 0 5 0 5 0" fill={G} {...line}/>
    <rect x="4" y="25.5" width="20" height="4" rx="2" fill={BR} {...line}/>
    <path d="M4 31h20a0 0 0 0 1 0 0v.5a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3z" fill={AM} {...line}/>
  </>,
  // Animals: cat face
  cat:()=><>
    <path d="M8 17l1-10 7 5M32 17l-1-10-7 5" fill={OR} {...line}/>
    <ellipse cx="20" cy="22" rx="13" ry="11" fill={OR} {...line}/>
    <ellipse cx="15" cy="21" rx="1.6" ry="2.2" fill={O}/><ellipse cx="25" cy="21" rx="1.6" ry="2.2" fill={O}/>
    <path d="M18.6 25.2h2.8l-1.4 1.6z" fill={PK} {...line} strokeWidth={1.2}/><path d="M17 28q3 2 6 0" fill="none" {...line} strokeWidth={1.4}/>
    <path d="M5 24l6 .5M5 27.5l6-1M35 24l-6 .5M35 27.5l-6-1" {...line} strokeWidth={1.2}/>
  </>,
  // Music: boombox
  music:()=><>
    <path d="M12 13V9h16v4" fill="none" {...line}/>
    <rect x="4" y="13" width="32" height="19" rx="4" fill={P} {...line}/>
    <circle cx="12" cy="23" r="5" fill={L} {...line}/><circle cx="12" cy="23" r="1.8" fill={O}/>
    <circle cx="28" cy="23" r="5" fill={L} {...line}/><circle cx="28" cy="23" r="1.8" fill={O}/>
    <rect x="17.5" y="16" width="5" height="3" rx="1" fill={AM} {...line} strokeWidth={1.2}/>
    <path d="M34 7v6M34 7l3 1.5" stroke={OR} strokeWidth="1.8" strokeLinecap="round"/><circle cx="32.8" cy="13" r="1.6" fill={OR}/>
  </>,
  // Gaming: controller
  game:()=><>
    <path d="M12 13h16a8 8 0 0 1 7.7 6l1.6 7.4a4 4 0 0 1-6.8 3.6L27 26H13l-3.5 4a4 4 0 0 1-6.8-3.6L4.3 19A8 8 0 0 1 12 13z" fill={P} {...line}/>
    <path d="M12 17.5v6M9 20.5h6" stroke={W} strokeWidth="2.4" strokeLinecap="round"/>
    <circle cx="27" cy="18.5" r="1.8" fill={AM}/><circle cx="30.5" cy="22" r="1.8" fill={OR}/><circle cx="23.5" cy="22" r="1.8" fill={PK}/>
  </>,
  // Sports: basketball
  ball:()=><>
    <circle cx="20" cy="20" r="14" fill={OR} {...line}/>
    <path d="M6 20h28M20 6v28M10 10q6 10 0 20M30 10q-6 10 0 20" fill="none" {...line} strokeWidth={1.5}/>
  </>,
  // Vintage / Retro: cassette
  cassette:()=><>
    <rect x="4" y="9" width="32" height="22" rx="3" fill={AM} {...line}/>
    <rect x="8" y="13" width="24" height="9" rx="2" fill={CR} {...line}/>
    <circle cx="14" cy="17.5" r="2.4" fill={W} {...line} strokeWidth={1.4}/><circle cx="26" cy="17.5" r="2.4" fill={W} {...line} strokeWidth={1.4}/>
    <path d="M11 31l2.5-5h13l2.5 5" fill={OR} {...line}/>
  </>,
  // Funny: laughing face
  laugh:()=><>
    <circle cx="20" cy="20" r="14" fill={AM} {...line}/>
    <path d="M12 16.5l3.5 1.5-3.5 1.5M28 16.5l-3.5 1.5 3.5 1.5" fill="none" {...line}/>
    <path d="M11.5 23h17a8.5 8.5 0 0 1-17 0z" fill={O}/><path d="M15 28.5q5-3 10 0" fill={PK}/>
    <path d="M7.5 19q-2 3 0 5M32.5 19q2 3 0 5" stroke="#60A5FA" strokeWidth="2" fill="none" strokeLinecap="round"/>
  </>,
  // Self care: smiling heart
  heart:()=><>
    <path d="M20 34L7 21a7.5 7.5 0 0 1 13-7.5A7.5 7.5 0 0 1 33 21z" fill={PK} {...line}/>
    <circle cx="16" cy="20" r="1.2" fill={O}/><circle cx="24" cy="20" r="1.2" fill={O}/><path d="M17.5 23.5q2.5 2 5 0" fill="none" {...line} strokeWidth={1.4}/>
    <path d="M31 6v5M28.5 8.5h5" stroke={AM} strokeWidth="2" strokeLinecap="round"/>
  </>,
  // Women empowerment: female symbol with a heart
  venus:()=><>
    <circle cx="20" cy="15" r="9.5" fill={P} {...line}/><circle cx="20" cy="15" r="4.6" fill={L} {...line}/>
    <path d="M18 24.5h4V28h4v4h-4v3.5h-4V32h-4v-4h4z" fill={P} {...line}/>
    <path d="M20 17.5l-2.3-2.3a1.3 1.3 0 0 1 2.3-1.3 1.3 1.3 0 0 1 2.3 1.3z" fill={PK}/>
  </>,
  // Astrology / Zodiac: moon and star
  moon:()=><>
    <path d="M24 6A14 14 0 1 0 34 26 11 11 0 0 1 24 6z" fill={AM} {...line}/>
    <circle cx="15" cy="20" r="1.1" fill={O}/><path d="M13.5 24q2 1.5 4 0" fill="none" {...line} strokeWidth={1.3}/>
    <path d="M30 8l1.2 2.6 2.8.4-2 2 .5 2.8-2.5-1.3-2.5 1.3.5-2.8-2-2 2.8-.4z" fill={L} {...line} strokeWidth={1.2}/>
  </>,
  // Education & Science: flask with bubbles
  flask:()=><>
    <path d="M16 6h8M17 6v9L8.5 30a3 3 0 0 0 2.6 4.5h17.8a3 3 0 0 0 2.6-4.5L23 15V6" fill={W} {...line}/>
    <path d="M12 24h16l3.4 6.2a2 2 0 0 1-1.8 3H10.4a2 2 0 0 1-1.8-3z" fill={P}/>
    <path d="M17 6v9L8.5 30a3 3 0 0 0 2.6 4.5h17.8a3 3 0 0 0 2.6-4.5L23 15V6" fill="none" {...line}/>
    <circle cx="16" cy="28" r="1.5" fill={L}/><circle cx="22" cy="30" r="1.1" fill={L}/><circle cx="29" cy="11" r="2" fill={OR} {...line} strokeWidth={1.2}/>
  </>,
  // Pi Day: pie slice
  pi:()=><>
    <path d="M6 30L20 8l14 22z" fill={AM} {...line}/><path d="M6 30h28v3a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2z" fill={BR} {...line}/>
    <path d="M14.5 19.5h11M17 19.5v8M23 19.5v6.5q0 1.5 1.5 1.5" fill="none" stroke={O} strokeWidth="2" strokeLinecap="round"/>
  </>,
  // Awareness: ribbon
  ribbon:()=><>
    <path d="M20 22l-7 13-4-3 7-12M20 22l7 13 4-3-7-12" fill={P} {...line}/>
    <path d="M20 23c-5-6-7-9.5-7-12.5a7 7 0 0 1 14 0c0 3-2 6.5-7 12.5z" fill={L} {...line}/>
    <path d="M20 17.5c-2.2-2.8-3-4.6-3-6.2a3 3 0 0 1 6 0c0 1.6-.8 3.4-3 6.2z" fill={W} {...line} strokeWidth={1.3}/>
  </>,
  // Anime: rice ball
  onigiri:()=><>
    <path d="M20 5c4 0 15 17 15 23a6 6 0 0 1-6 6H11a6 6 0 0 1-6-6C5 22 16 5 20 5z" fill={W} {...line}/>
    <rect x="13" y="24" width="14" height="10" rx="1.5" fill={P} {...line}/>
    <circle cx="16" cy="19" r="1.2" fill={O}/><circle cx="24" cy="19" r="1.2" fill={O}/><path d="M18.5 21.5q1.5 1.2 3 0" fill="none" {...line} strokeWidth={1.3}/>
    <ellipse cx="13.5" cy="21" rx="1.6" ry="1" fill={PK}/><ellipse cx="26.5" cy="21" rx="1.6" ry="1" fill={PK}/>
  </>,
  // Fantasy: wizard hat
  wizard:()=><>
    <path d="M20 4l9 25H11z" fill={P} {...line}/><path d="M20 4q6 2 8 8" fill="none" {...line} strokeWidth={1.4}/>
    <ellipse cx="20" cy="30" rx="16" ry="4.5" fill={L} {...line}/>
    <path d="M18 14l1 2 2 .3-1.5 1.4.4 2.1-1.9-1-1.9 1 .4-2.1-1.5-1.4 2-.3z" fill={AM}/><circle cx="23" cy="22" r="1.2" fill={AM}/>
  </>,
  // Sci-Fi: UFO
  ufo:()=><>
    <path d="M14 26l-4 9h20l-4-9" fill={AM} opacity=".55"/>
    <path d="M13 17a7 7 0 0 1 14 0" fill="#A5F3FC" {...line}/>
    <ellipse cx="20" cy="21" rx="15" ry="5.5" fill={P} {...line}/>
    <circle cx="12" cy="21.5" r="1.4" fill={AM}/><circle cx="20" cy="23" r="1.4" fill={OR}/><circle cx="28" cy="21.5" r="1.4" fill={AM}/>
  </>,
  // Hobbies: paint palette
  palette:()=><>
    <path d="M20 5a15 15 0 0 0 0 30c2 0 3-1.3 3-2.8 0-1.8-1.6-2.3-1.6-4 0-1.5 1.2-2.6 2.8-2.6H27a8 8 0 0 0 8-8C35 10.5 28.3 5 20 5z" fill={CR} {...line}/>
    <circle cx="12" cy="17" r="2.6" fill={P} {...line} strokeWidth={1.2}/><circle cx="17" cy="11" r="2.6" fill={OR} {...line} strokeWidth={1.2}/>
    <circle cx="25" cy="11" r="2.6" fill={PK} {...line} strokeWidth={1.2}/><circle cx="12.5" cy="25" r="2.6" fill={G} {...line} strokeWidth={1.2}/>
  </>,
  // Nature: mountain and sun
  mountain:()=><>
    <circle cx="29" cy="11" r="4.5" fill={AM} {...line}/>
    <path d="M3 33L15 13l7 11 4-6 11 15z" fill={P} {...line}/><path d="M11.4 19l3.6-6 3.6 6-1.8 1.4-1.8-1.4-1.8 1.4z" fill={W} {...line} strokeWidth={1.3}/>
  </>,
  // Default and T-Shirts
  tee:()=><>
    <path d="M14 6l-9 5 3.5 7 3.5-1.6V34h16V16.4l3.5 1.6 3.5-7-9-5c-.8 2.2-3.2 3.6-6 3.6S14.8 8.2 14 6z" fill={P} {...line}/>
    <path d="M15.5 21l2 4 4.5-6" fill="none" stroke={AM} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/>
  </>,
  hoodie:()=><>
    <path d="M14 7q6-5 12 0l9 6-3 9-3-1.4V35H11V20.6L8 22l-3-9z" fill={OR} {...line}/>
    <path d="M14 7q6 9 12 0" fill="#FDBA74" {...line}/><path d="M18.5 12v5M21.5 12v5" {...line} strokeWidth={1.3}/>
    <path d="M14 26h12v5H14z" fill="#FDBA74" {...line} strokeWidth={1.4}/>
  </>,
  tank:()=><>
    <path d="M13 5h3q1.5 7 4 7t4-7h3v6q0 4 4 6v18H9V17q4-2 4-6z" fill={PK} {...line}/>
    <path d="M17 24l3 3 3-3" fill="none" stroke={W} strokeWidth="2" strokeLinecap="round"/>
  </>,
  sweatshirt:()=><>
    <path d="M14 7l-8 5-2 19 5 1 2-13v15h18V19l2 13 5-1-2-19-8-5q-6 4-12 0z" fill={L} {...line}/>
    <path d="M11 34h18" {...line}/><path d="M14 7q6 4 12 0" fill="none" stroke={P} strokeWidth="2.2"/>
  </>,
  pants:()=><>
    <path d="M10 5h20l2 29h-8l-4-17-4 17H8z" fill={P} {...line}/>
    <path d="M10 9h20" {...line}/><path d="M8.3 30h7.4M24.3 30h7.4" stroke={L} strokeWidth="2.4"/>
  </>,
};

const BY_SLUG:Record<string,string>={movies:'popcorn','movies-tv':'popcorn',film:'popcorn',popcorn:'popcorn',television:'tv',tv:'tv',food:'food','food-drink':'food',animals:'cat',pets:'cat',music:'music',gaming:'game',games:'game',sports:'ball',fitness:'ball',vintage:'cassette',retro:'cassette',funny:'laugh',humor:'laugh','humor-sarcasm':'laugh','self-care':'heart','women-empowerment':'venus',astrology:'moon',zodiac:'moon','education-science':'flask','pi-day':'pi',awareness:'ribbon',anime:'onigiri',fantasy:'wizard','sci-fi':'ufo',scifi:'ufo',space:'ufo',hobbies:'palette',art:'palette',nature:'mountain',outdoors:'mountain',
  tshirt:'tee',tshirts:'tee',hoodie:'hoodie',longsleeve:'tee',long_sleeve:'tee',tanktop:'tank',tank_top:'tank',sweatshirt:'sweatshirt',sweatpants:'pants'};
const KEYWORDS:[string,string][]=[['popcorn','popcorn'],['movie','popcorn'],['film','popcorn'],['tv','tv'],['telev','tv'],['food','food'],['drink','food'],['animal','cat'],['pet','cat'],['cat','cat'],['music','music'],['game','game'],['sport','ball'],['vintage','cassette'],['retro','cassette'],['fun','laugh'],['humor','laugh'],['mood','laugh'],['self','heart'],['care','heart'],['love','heart'],['women','venus'],['girl','venus'],['astro','moon'],['zodiac','moon'],['pi','pi'],['math','pi'],['educ','flask'],['science','flask'],['aware','ribbon'],['anime','onigiri'],['fantasy','wizard'],['myth','wizard'],['sci','ufo'],['space','ufo'],['hobb','palette'],['art','palette'],['nature','mountain'],['outdoor','mountain']];

export function StickerIcon({slug,size=34,className}:{slug:string;size?:number;className?:string}){
  const s=slug.toLowerCase();
  const key=BY_SLUG[s]||KEYWORDS.find(([k])=>s.includes(k))?.[1]||'tee';
  return <svg width={size} height={size} viewBox="0 0 40 40" className={'ps-sticker '+(className||'')} aria-hidden="true">{D[key]()}</svg>;
}
