// Pure RFC-style single byte range helper. Caller authorizes file/size first.
export function byteRange(header, size) {
  if (!Number.isSafeInteger(size) || size < 0) throw new Error('INVALID_SIZE');
  if (header == null) return { status: 200, start: 0, endExclusive: size };
  const match = /^bytes=(\d*)-(\d*)$/.exec(header);
  const fail = { status: 416, contentRange: `bytes */${size}` };
  if (!match || size === 0 || (!match[1] && !match[2])) return fail;
  const parse = s => s ? Number(s) : null;
  const a = parse(match[1]), b = parse(match[2]);
  if ([a,b].some(n => n !== null && (!Number.isSafeInteger(n) || n < 0))) return fail;
  if (a === null && b === 0) return fail;
  const start = a === null ? Math.max(0,size-b) : a;
  const end = a === null || b === null ? size-1 : Math.min(size-1,b);
  if (start >= size || start > end) return fail;
  return {status:206,start,endExclusive:end+1,contentRange:`bytes ${start}-${end}/${size}`};
}
