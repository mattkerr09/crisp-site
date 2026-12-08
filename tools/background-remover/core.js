(function (root) {
  'use strict';
  const MASK_THRESHOLD = 0;
  const PERSON_MIN_COVERAGE = 0.02;
  const GUIDED_RADIUS = 4;
  const GUIDED_EPSILON = 0.0001;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  function cappedSize(width, height, maxPixels = 24000000, longSide = Infinity) {
    const scale = Math.min(1, Math.sqrt(maxPixels / (width * height)), longSide / Math.max(width, height));
    return {width: Math.max(1, Math.floor(width * scale)), height: Math.max(1, Math.floor(height * scale))};
  }
  function sample(data, width, height, x, y) {
    x = clamp(x, 0, width - 1); y = clamp(y, 0, height - 1);
    const x0 = Math.floor(x), y0 = Math.floor(y), x1 = Math.min(x0 + 1, width - 1), y1 = Math.min(y0 + 1, height - 1);
    const dx = x - x0, dy = y - y0;
    return (data[y0 * width + x0] * (1 - dx) + data[y0 * width + x1] * dx) * (1 - dy) +
      (data[y1 * width + x0] * (1 - dx) + data[y1 * width + x1] * dx) * dy;
  }
  function upsample(data, width, height, outWidth, outHeight) {
    const out = new Float32Array(outWidth * outHeight);
    for (let y = 0; y < outHeight; y++) for (let x = 0; x < outWidth; x++) {
      out[y * outWidth + x] = sample(data, width, height, (x + 0.5) * width / outWidth - 0.5, (y + 0.5) * height / outHeight - 0.5);
    }
    return out;
  }
  function coverage(logits) {
    let count = 0;
    for (const value of logits) if (value > MASK_THRESHOLD) count++;
    return count / logits.length;
  }
  function noPerson(logits) { return coverage(logits) < PERSON_MIN_COVERAGE; }
  function boxMean(src, width, height, radius) {
    const temp = new Float32Array(src.length), out = new Float32Array(src.length);
    for (let y = 0; y < height; y++) {
      let sum = 0;
      for (let x = 0; x <= Math.min(radius, width - 1); x++) sum += src[y * width + x];
      for (let x = 0; x < width; x++) {
        temp[y * width + x] = sum / (Math.min(width - 1, x + radius) - Math.max(0, x - radius) + 1);
        if (x - radius >= 0) sum -= src[y * width + x - radius];
        if (x + radius + 1 < width) sum += src[y * width + x + radius + 1];
      }
    }
    for (let x = 0; x < width; x++) {
      let sum = 0;
      for (let y = 0; y <= Math.min(radius, height - 1); y++) sum += temp[y * width + x];
      for (let y = 0; y < height; y++) {
        out[y * width + x] = sum / (Math.min(height - 1, y + radius) - Math.max(0, y - radius) + 1);
        if (y - radius >= 0) sum -= temp[(y - radius) * width + x];
        if (y + radius + 1 < height) sum += temp[(y + radius + 1) * width + x];
      }
    }
    return out;
  }
  function guidedFilter(guide, mask, width, height, radius = GUIDED_RADIUS, epsilon = GUIDED_EPSILON) {
    const meanI = boxMean(guide, width, height, radius), meanP = boxMean(mask, width, height, radius);
    const ii = new Float32Array(mask.length), ip = new Float32Array(mask.length);
    for (let i = 0; i < mask.length; i++) { ii[i] = guide[i] * guide[i]; ip[i] = guide[i] * mask[i]; }
    const corrI = boxMean(ii, width, height, radius), corrIP = boxMean(ip, width, height, radius);
    for (let i = 0; i < mask.length; i++) {
      ii[i] = (corrIP[i] - meanI[i] * meanP[i]) / (Math.max(0, corrI[i] - meanI[i] * meanI[i]) + epsilon);
      ip[i] = meanP[i] - ii[i] * meanI[i];
    }
    const meanA = boxMean(ii, width, height, radius), meanB = boxMean(ip, width, height, radius);
    for (let i = 0; i < mask.length; i++) meanA[i] = clamp(meanA[i] * guide[i] + meanB[i], 0, 1);
    return meanA;
  }
  function refine(pixels, width, height, logits, maskWidth, maskHeight, soften = 0) {
    const alpha = upsample(logits, maskWidth, maskHeight, width, height), guide = new Float32Array(alpha.length);
    for (let i = 0; i < alpha.length; i++) {
      alpha[i] = alpha[i] > MASK_THRESHOLD ? 1 : 0;
      guide[i] = (0.2126 * pixels[i * 4] + 0.7152 * pixels[i * 4 + 1] + 0.0722 * pixels[i * 4 + 2]) / 255;
    }
    let result = guidedFilter(guide, alpha, width, height);
    if (soften > 0) {
      const low = boxMean(result, width, height, Math.floor(soften));
      const high = boxMean(result, width, height, Math.ceil(soften));
      const fraction = soften % 1;
      for (let i = 0; i < result.length; i++) result[i] = low[i] * (1 - fraction) + high[i] * fraction;
    }
    const output = new Uint8ClampedArray(pixels);
    for (let i = 0; i < result.length; i++) output[i * 4 + 3] = Math.round(result[i] * pixels[i * 4 + 3]);
    return output;
  }
  function validateMessage(message) {
    if (!message || Object.keys(message).some(k => !['pixels', 'settings'].includes(k))) throw Error('Invalid photo message.');
    const s = message.settings;
    if (!s || !['photo', 'people', 'refine'].includes(s.action) || !Number.isSafeInteger(s.id) ||
        !Number.isFinite(s.soften) || s.soften < 0 || s.soften > 3 ||
        Object.keys(s).some(k => !['action', 'id', 'width', 'height', 'soften'].includes(k))) throw Error('Invalid photo settings.');
    if (s.action === 'photo') {
      if (!Number.isSafeInteger(s.width) || !Number.isSafeInteger(s.height) || s.width < 1 || s.height < 1 ||
          !(message.pixels instanceof Uint8ClampedArray) || s.width * s.height * 4 !== message.pixels.length ||
          s.width * s.height > 24000000) throw Error('Invalid photo pixels.');
    } else if ('pixels' in message) throw Error('Invalid photo pixels.');
    return message;
  }
  const api = {MASK_THRESHOLD, PERSON_MIN_COVERAGE, GUIDED_RADIUS, GUIDED_EPSILON, cappedSize, sample, upsample, coverage, noPerson, boxMean, guidedFilter, refine, validateMessage};
  if (typeof module !== 'undefined') module.exports = api;
  root.BGCore = api;
})(globalThis);
