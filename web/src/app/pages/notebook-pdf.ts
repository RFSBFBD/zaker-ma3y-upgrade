/**
 * PDF export, raster path.
 *
 * Why raster: Arabic text has to be shaped (contextual forms, ligatures, bidi ordering). The browser already does
 * that correctly for what is on screen, so a page is captured as pixels instead of re-implementing a shaper on the
 * server. The cost is that the text in the PDF is not selectable and cannot be searched. The vector path needs a
 * shaping pipeline plus a font licence, which is a decision for the product owner, not something to slip in at
 * night: see docs/NOTEBOOK_EDITOR.md ("PDF export").
 *
 * Nothing here adds a dependency. The PDF is written by hand: a catalog, a page tree, and one JPEG XObject per page
 * (`/Filter /DCTDecode`), which every reader understands.
 */

/** The SVG properties that the board's stylesheet sets, inlined so the picture survives being detached from the page. */
const INLINE = [
  'fill', 'fill-opacity', 'fill-rule', 'stroke', 'stroke-width', 'stroke-opacity', 'stroke-dasharray',
  'stroke-linecap', 'stroke-linejoin', 'opacity', 'font-family', 'font-size', 'font-weight', 'font-style',
  'letter-spacing', 'text-anchor', 'dominant-baseline', 'visibility', 'display',
  // direction and unicode-bidi are deliberately NOT inlined: the board sets them as presentation attributes on
  // each <text>, and an inline CSS value would override the attribute and lay the line out on the wrong side.
];

export interface PageShot { bytes: Uint8Array; w: number; h: number }

/** Copy the rendered styles onto the clone, so a detached SVG looks like the one on screen. */
function inlineStyles(source: Element, clone: Element) {
  const a = source.querySelectorAll('*');
  const b = clone.querySelectorAll('*');
  const roots: Array<[Element, Element]> = [[source, clone]];
  for (let i = 0; i < a.length; i++) roots.push([a[i], b[i]]);
  for (const [src, dst] of roots) {
    if (!dst || !(dst instanceof SVGElement)) continue;
    const cs = getComputedStyle(src);
    const style = INLINE.map(p => `${p}:${cs.getPropertyValue(p)}`).join(';');
    dst.setAttribute('style', style);
  }
}

/** One page of the board, as JPEG bytes plus the pixel size. */
export async function shootSvg(svg: SVGSVGElement, scale = 2): Promise<PageShot> {
  const box = svg.viewBox.baseVal;
  const w = Math.max(1, Math.round((box?.width || svg.clientWidth || 1000) * scale));
  const h = Math.max(1, Math.round((box?.height || svg.clientHeight || 1414) * scale));

  const clone = svg.cloneNode(true) as SVGSVGElement;
  clone.querySelectorAll('.nbx-sel, [data-handle], .no-print').forEach(n => n.remove());
  inlineStyles(svg, clone);
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  clone.setAttribute('width', String(w));
  clone.setAttribute('height', String(h));

  const text = new XMLSerializer().serializeToString(clone);
  const url = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(text);
  const img = new Image();
  img.decoding = 'sync';
  await new Promise<void>((resolve, reject) => {
    img.onload = () => resolve();
    img.onerror = () => reject(new Error('svg_render_failed'));
    img.src = url;
  });

  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('canvas_unavailable');
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, w, h);
  ctx.drawImage(img, 0, 0, w, h);

  const dataUrl = canvas.toDataURL('image/jpeg', 0.92);
  const b64 = dataUrl.slice(dataUrl.indexOf(',') + 1);
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return { bytes, w, h };
}

const enc = new TextEncoder();

function pad10(n: number): string { return String(n).padStart(10, '0'); }

/** Wrap page pictures into a PDF, one page per picture, A4 portrait unless the picture is wider than it is tall. */
export function pagesToPdf(pages: PageShot[]): Blob {
  const chunks: Uint8Array[] = [];
  let size = 0;
  const push = (part: Uint8Array | string) => {
    const b = typeof part === 'string' ? enc.encode(part) : part;
    chunks.push(b);
    size += b.length;
  };

  const offsets: number[] = [];       // byte offset of each object, index 1..n
  const obj = (n: number, body: string, stream?: Uint8Array) => {
    offsets[n] = size;
    push(`${n} 0 obj\n${body}\n`);
    if (stream) {
      push('stream\n');
      push(stream);
      push('\nendstream\n');
    }
    push('endobj\n');
  };

  push('%PDF-1.4\n%\u00e2\u00e3\u00cf\u00d3\n');

  const count = pages.length;
  const kids = pages.map((_, i) => `${3 + i * 3} 0 R`).join(' ');
  obj(1, '<< /Type /Catalog /Pages 2 0 R >>');
  obj(2, `<< /Type /Pages /Kids [${kids}] /Count ${count} >>`);

  pages.forEach((p, i) => {
    const pageNo = 3 + i * 3;
    const contentNo = pageNo + 1;
    const imageNo = pageNo + 2;

    // A4 portrait in points, unless the picture is landscape.
    const landscape = p.w > p.h;
    const pw = landscape ? 842 : 595;
    const ph = landscape ? 595 : 842;
    const m = 18;                                   // small margin, the page itself is already white
    const s = Math.min((pw - m * 2) / p.w, (ph - m * 2) / p.h);
    const dw = p.w * s;
    const dh = p.h * s;
    const dx = (pw - dw) / 2;
    const dy = (ph - dh) / 2;

    obj(pageNo, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pw} ${ph}] /Resources << /XObject << /Im0 ${imageNo} 0 R >> >> /Contents ${contentNo} 0 R >>`);

    const content = `q\n${dw.toFixed(2)} 0 0 ${dh.toFixed(2)} ${dx.toFixed(2)} ${dy.toFixed(2)} cm\n/Im0 Do\nQ\n`;
    const cbytes = enc.encode(content);
    obj(contentNo, `<< /Length ${cbytes.length} >>`, cbytes);

    obj(imageNo, `<< /Type /XObject /Subtype /Image /Width ${p.w} /Height ${p.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${p.bytes.length} >>`, p.bytes);
  });

  const xrefAt = size;
  const total = offsets.length;      // objects are 1..total-1
  let xref = `xref\n0 ${total}\n0000000000 65535 f \n`;
  for (let n = 1; n < total; n++) xref += `${pad10(offsets[n] ?? 0)} 00000 n \n`;
  push(xref);
  push(`trailer\n<< /Size ${total} /Root 1 0 R >>\nstartxref\n${xrefAt}\n%%EOF\n`);

  return new Blob(chunks as BlobPart[], { type: 'application/pdf' });
}
