// Official Bulgarian transliteration for file names (same rule as the backend's names.transliterate).
const TR: Record<string, string> = {
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p',
  р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'h', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'sht', ъ: 'a', ь: 'y', ю: 'yu', я: 'ya',
};

export function transliterate(text: string): string {
  const low = text.toLocaleLowerCase('bg').replace(/ия(?![а-я])/g, 'ia');
  return Array.from(low).map((ch) => TR[ch] ?? ch).join('');
}

export function filePart(text: string): string {
  return transliterate(text).replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

/** sportatlas_<what>_<v>[_vs_<b>].<ext> */
export function fileName(what: string[], v: string, ext: 'csv' | 'png', b?: string): string {
  return ['sportatlas', ...what.filter(Boolean), v].join('_') + (b ? '_vs_' + b : '') + '.' + ext;
}
