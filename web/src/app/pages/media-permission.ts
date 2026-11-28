export type MediaKind = 'mic' | 'camera';

/** Clear Arabic message for each way getUserMedia can fail. `denied` also tells the student how to allow it again. */
export function mediaErrorMessage(e: unknown, kind: MediaKind): string {
  const what = kind === 'mic' ? 'الميكروفون' : 'الكاميرا';
  const name = (e as { name?: string } | null)?.name ?? '';
  if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'PermissionDeniedError')
    return `إنت رفضت الوصول لل${kind === "mic" ? "ميكروفون" : "كاميرا"}. عشان تشتغل: دوس على أيقونة القفل جنب عنوان الموقع، اسمح بال${kind === "mic" ? "ميكروفون" : "كاميرا"}، وبعدين حاول تاني.`;
  if (name === 'NotFoundError' || name === 'OverconstrainedError' || name === 'DevicesNotFoundError')
    return `مش لاقيين ${what} على الجهاز ده.`;
  if (name === 'NotReadableError' || name === 'TrackStartError')
    return `${what} مشغول في تطبيق تاني. اقفله وحاول تاني.`;
  if (name === 'TypeError' || name === 'UnsupportedError')
    return `المتصفح ده مش بيدعم ${what} هنا. افتح الموقع من Chrome أو Safari وعلى رابط https.`;
  return `مقدرناش نفتح ${what}. حاول تاني.`;
}

/** Asks the browser for the device. The browser shows its own permission prompt the first time. Returns the stream or throws. */
export async function requestMedia(kind: MediaKind): Promise<MediaStream> {
  const md = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined;
  if (!md || !md.getUserMedia) { const e = new Error('unsupported'); e.name = 'UnsupportedError'; throw e; }
  return md.getUserMedia(kind === 'mic' ? { audio: true } : { video: { facingMode: 'environment' } });
}
