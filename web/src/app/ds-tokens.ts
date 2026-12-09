/**
 * توكنز المحتوى لـ«ذاكر معي»: ألوان الماركر والقلم، الورقة، الاستيكرز.
 *
 * القاعدة اللي المطوّر بيمشي عليها: مفيش لون أو مقاس بيتكتب في المكوّن.
 * كل حاجة من هنا أو من `ds.css`. الألوان دي بتخص محتوى الطالب (اللي بيرسمه)،
 * فمش بتتغيّر مع باليتة الواجهة (ورد/ليل) — الورقة نفسها عمرها ما بتقلب غامق.
 */

export type Hex = `#${string}`;

/** ١٢ لون ماركر. كلها مقروءة على الورق (٤.٥:١ أو أكتر)، وبتفرّق عن بعضها في daltonism. */
export const MARKERS = [
  { id: 'ink',     name: 'أسود',   hex: '#1B1B1F' },
  { id: 'grey',    name: 'رمادي',  hex: '#5A6068' },
  { id: 'red',     name: 'أحمر',   hex: '#C0392B' },
  { id: 'orange',  name: 'برتقالي', hex: '#A9530F' },
  { id: 'amber',   name: 'أصفر',   hex: '#7E5F08' },
  { id: 'green',   name: 'أخضر',   hex: '#2E7D4F' },
  { id: 'blue',    name: 'أزرق',   hex: '#1F5FA8' },
  { id: 'teal',    name: 'تركواز', hex: '#0F6F7C' },
  { id: 'violet',  name: 'بنفسجي', hex: '#6B3FA0' },
  { id: 'pink',    name: 'وردي',   hex: '#B23A6B' },
  { id: 'brown',   name: 'بني',    hex: '#7A5230' },
  { id: 'white',   name: 'ممحاة',  hex: '#FFFDF8' },
] as const;

/** أقلام: ٦ بس، عشان الطالب يختار بسرعة. */
export const PENS = [
  { id: 'ink',    name: 'حبر',    hex: '#1B1B1F' },
  { id: 'blue',   name: 'أزرق',   hex: '#1F5FA8' },
  { id: 'red',    name: 'أحمر',   hex: '#C0392B' },
  { id: 'green',  name: 'أخضر',   hex: '#2E7D4F' },
  { id: 'violet', name: 'بنفسجي', hex: '#6B3FA0' },
  { id: 'pencil', name: 'رصاص',   hex: '#6B6560' },
] as const;

/** الهايلايتر لونين بس، وشفافية ثابتة — أخف من إنه يغطّي الكلام. */
export const HIGHLIGHTERS = [
  { id: 'yellow', name: 'أصفر', hex: '#F5D64E', alpha: 0.35 },
  { id: 'green',  name: 'أخضر', hex: '#A8E05F', alpha: 0.32 },
  { id: 'pink',   name: 'وردي', hex: '#F7A6C4', alpha: 0.34 },
] as const;

/** سُمك الماركر والهايلايتر (px على الورق) */
export const MARKER_WIDTHS = [2, 4, 8, 16] as const;
/** سُمك القلم */
export const PEN_WIDTHS = [1, 2, 3, 5] as const;

/** الورقة: نفس الشكل في كل الأوضاع */
export const PAPER = {
  base: '#FFFDF8',
  ink: '#1B1B1F',
  rule: '#E8E0D4',
  margin: '#E9A9A2',
  /** ارتفاع السطر — أي نص على الورقة بيقعد على نفس المسطرة */
  ruleHeight: 28,
  radius: 12,
  shadow: '0 14px 34px -22px rgba(24,18,14,.55)',
} as const;

/** أحجام الاستيكرز — أربع بس، والحد الأقصى على الموبايل ٩٦ */
export const STICKER_SIZES = { sm: 44, md: 64, lg: 96, xl: 128 } as const;

/**
 * لون كل كلية: بياخد من لون الهوية نفسه (مفيش لون جديد بيخترعه المطوّر)،
 * والاستيكر بيبقى ورق بلون الكلية كحدّ وشريط، مش خلفية كاملة.
 */
export const FACULTY_ACCENTS = {
  'human-medicine': { ar: 'الطب البشري',  accent: '#8E3A5D' },
  'dentistry':      { ar: 'طب الأسنان',   accent: '#1F5FA8' },
  'pharmacy':       { ar: 'الصيدلة',      accent: '#2E7D4F' },
  'nursing':        { ar: 'التمريض',      accent: '#0F6F7C' },
  'physiotherapy':  { ar: 'العلاج الطبيعي', accent: '#6B3FA0' },
  'veterinary':     { ar: 'الطب البيطري', accent: '#7A5230' },
  'agriculture':    { ar: 'الزراعة',      accent: '#7E5F08' },
  'other':          { ar: 'كلية تانية',   accent: '#5A6068' },
} as const;

export type MarkerId = (typeof MARKERS)[number]['id'];
export type PenId = (typeof PENS)[number]['id'];
export type FacultyId = keyof typeof FACULTY_ACCENTS;

export const markerHex = (id: MarkerId): Hex => (MARKERS.find(m => m.id === id)?.hex ?? '#1B1B1F') as Hex;
export const penHex = (id: PenId): Hex => (PENS.find(p => p.id === id)?.hex ?? '#1B1B1F') as Hex;
