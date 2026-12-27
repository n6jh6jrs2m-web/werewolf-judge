/**
 * Zero-dependency ISO/IEC 18004 QR Code Generator (Byte mode, ECC Level M, Versions 1-8).
 * Produces crisp inline SVG suitable for offline LAN room joining.
 */

// Version specifications for Error Correction Level M (1..8)
// Format: [version, totalDataCw, ecCwPerBlock, [[numBlocks, dataCwPerBlock], ...], alignmentCenters]
const VERSION_SPECS = [
  null,
  [1,  16, 10, [[1, 16]], []],
  [2,  28, 16, [[1, 28]], [6, 18]],
  [3,  44, 26, [[1, 44]], [6, 22]],
  [4,  64, 18, [[2, 32]], [6, 26]],
  [5,  86, 24, [[2, 43]], [6, 30]],
  [6, 108, 16, [[4, 27]], [6, 34]],
  [7, 124, 18, [[4, 31]], [6, 22, 38]],
  [8, 154, 22, [[2, 38], [2, 39]], [6, 24, 42]],
];

// ECC Level M format indicator bits (ISO/IEC 18004 Table 25)
const ECC_M_FORMAT_BITS = 0b00;

// GF(256) with primitive polynomial 0x11D (x^8 + x^4 + x^3 + x^2 + 1)
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(function initGaloisField() {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11D;
  }
  for (let i = 255; i < 512; i++) {
    GF_EXP[i] = GF_EXP[i - 255];
  }
})();

function gfMul(a, b) {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(degree) {
  let poly = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array(poly.length + 1).fill(0);
    const root = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], root);
    }
    poly = next;
  }
  return poly;
}

function rsComputeEcc(dataBytes, ecLen) {
  const gen = rsGeneratorPoly(ecLen);
  const res = new Uint8Array(ecLen);
  for (let i = 0; i < dataBytes.length; i++) {
    const factor = dataBytes[i] ^ res[0];
    for (let j = 0; j < ecLen - 1; j++) {
      res[j] = res[j + 1] ^ gfMul(gen[j + 1], factor);
    }
    res[ecLen - 1] = gfMul(gen[ecLen], factor);
  }
  return res;
}

function encodeUtf8(str) {
  if (typeof TextEncoder !== 'undefined') {
    return new TextEncoder().encode(str);
  }
  const bytes = [];
  for (let i = 0; i < str.length; i++) {
    let code = str.charCodeAt(i);
    if (code < 0x80) {
      bytes.push(code);
    } else if (code < 0x800) {
      bytes.push(0xC0 | (code >> 6), 0x80 | (code & 0x3F));
    } else if (code < 0xD800 || code >= 0xE000) {
      bytes.push(0xE0 | (code >> 12), 0x80 | ((code >> 6) & 0x3F), 0x80 | (code & 0x3F));
    } else {
      i++;
      code = 0x10000 + (((code & 0x3FF) << 10) | (str.charCodeAt(i) & 0x3FF));
      bytes.push(
        0xF0 | (code >> 18),
        0x80 | ((code >> 12) & 0x3F),
        0x80 | ((code >> 6) & 0x3F),
        0x80 | (code & 0x3F)
      );
    }
  }
  return new Uint8Array(bytes);
}

function pickVersion(byteLength) {
  // Byte mode header = 4 mode bits + 8 char count bits (Versions 1-9) = 12 bits
  for (let v = 1; v <= 8; v++) {
    const totalDataBits = VERSION_SPECS[v][1] * 8;
    if (12 + byteLength * 8 <= totalDataBits) {
      return v;
    }
  }
  throw new Error(`QR payload too long (${byteLength} bytes; max 152 bytes for Version 8-M)`);
}

function buildCodewords(bytes, spec) {
  const [, totalDataCw, ecCwPerBlock, blockGroups] = spec;
  const bits = [];
  const pushBits = (val, len) => {
    for (let i = len - 1; i >= 0; i--) {
      bits.push((val >>> i) & 1);
    }
  };

  // Mode indicator: Byte mode (0100)
  pushBits(0b0100, 4);
  // Character count (8 bits for versions 1-9)
  pushBits(bytes.length, 8);
  // Data bytes
  for (let i = 0; i < bytes.length; i++) {
    pushBits(bytes[i], 8);
  }
  // Terminator (up to 4 zero bits)
  const totalDataBits = totalDataCw * 8;
  const terminatorLen = Math.min(4, totalDataBits - bits.length);
  pushBits(0, terminatorLen);
  // Pad to byte boundary
  while (bits.length % 8 !== 0) bits.push(0);

  // Convert bits to data codewords
  const dataCw = [];
  for (let i = 0; i < bits.length; i += 8) {
    let b = 0;
    for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
    dataCw.push(b);
  }
  // Pad codewords alternating 0xEC, 0x11
  let padToggle = 0;
  while (dataCw.length < totalDataCw) {
    dataCw.push(padToggle === 0 ? 0xEC : 0x11);
    padToggle ^= 1;
  }

  // Split into RS blocks and compute EC codewords
  const dataBlocks = [];
  const ecBlocks = [];
  let offset = 0;
  for (const [count, len] of blockGroups) {
    for (let i = 0; i < count; i++) {
      const slice = dataCw.slice(offset, offset + len);
      offset += len;
      dataBlocks.push(slice);
      ecBlocks.push(rsComputeEcc(slice, ecCwPerBlock));
    }
  }

  // Interleave data blocks, then EC blocks
  const result = [];
  const maxDataLen = Math.max(...dataBlocks.map((b) => b.length));
  for (let i = 0; i < maxDataLen; i++) {
    for (const blk of dataBlocks) {
      if (i < blk.length) result.push(blk[i]);
    }
  }
  for (let i = 0; i < ecCwPerBlock; i++) {
    for (const blk of ecBlocks) {
      result.push(blk[i]);
    }
  }
  return result;
}

function bchFormatBits(maskId) {
  const data = (ECC_M_FORMAT_BITS << 3) | maskId;
  let rem = data << 10;
  const gen = 0x537;
  for (let i = 14; i >= 10; i--) {
    if ((rem >>> i) & 1) {
      rem ^= gen << (i - 10);
    }
  }
  return ((data << 10) | rem) ^ 0x5412;
}

function bchVersionBits(version) {
  let rem = version << 12;
  const gen = 0x1F25;
  for (let i = 17; i >= 12; i--) {
    if ((rem >>> i) & 1) {
      rem ^= gen << (i - 12);
    }
  }
  return (version << 12) | rem;
}

function createEmptyGrid(size) {
  return Array.from({ length: size }, () => new Int8Array(size).fill(-1));
}

function cloneGrid(grid) {
  return grid.map((row) => Int8Array.from(row));
}

function placeFinder(grid, isFunc, top, left, size) {
  for (let r = -1; r <= 7; r++) {
    for (let c = -1; c <= 7; c++) {
      const rr = top + r;
      const cc = left + c;
      if (rr < 0 || cc < 0 || rr >= size || cc >= size) continue;
      let dark = 0;
      if (r >= 0 && r <= 6 && c >= 0 && c <= 6) {
        const onOuter = r === 0 || r === 6 || c === 0 || c === 6;
        const inCore = r >= 2 && r <= 4 && c >= 2 && c <= 4;
        dark = onOuter || inCore ? 1 : 0;
      }
      grid[rr][cc] = dark;
      isFunc[rr][cc] = 1;
    }
  }
}

function placeAlignment(grid, isFunc, centerR, centerC) {
  for (let r = -2; r <= 2; r++) {
    for (let c = -2; c <= 2; c++) {
      const dark = Math.max(Math.abs(r), Math.abs(c)) !== 1 ? 1 : 0;
      grid[centerR + r][centerC + c] = dark;
      isFunc[centerR + r][centerC + c] = 1;
    }
  }
}

function reserveFormatAndVersion(grid, isFunc, version, size) {
  // Timing patterns
  for (let i = 8; i < size - 8; i++) {
    const bit = i % 2 === 0 ? 1 : 0;
    grid[6][i] = bit;
    isFunc[6][i] = 1;
    grid[i][6] = bit;
    isFunc[i][6] = 1;
  }

  // Dark module (ISO/IEC 18004 Section 7.9)
  grid[4 * version + 9][8] = 1;
  isFunc[4 * version + 9][8] = 1;

  // Reserve format info cells
  for (let i = 0; i <= 8; i++) {
    if (i !== 6) {
      isFunc[8][i] = 1;
      isFunc[i][8] = 1;
    }
  }
  for (let i = 0; i < 8; i++) {
    isFunc[8][size - 1 - i] = 1;
    isFunc[size - 1 - i][8] = 1;
  }

  // Version information (versions >= 7)
  if (version >= 7) {
    const vBits = bchVersionBits(version);
    for (let i = 0; i < 18; i++) {
      const bit = (vBits >>> i) & 1;
      const a = Math.floor(i / 3);
      const b = size - 11 + (i % 3);
      grid[a][b] = bit;
      isFunc[a][b] = 1;
      grid[b][a] = bit;
      isFunc[b][a] = 1;
    }
  }
}

function drawFormatBits(grid, maskId, size) {
  const fmt = bchFormatBits(maskId);
  // First copy: around top-left finder
  for (let i = 0; i <= 5; i++) grid[8][i] = (fmt >>> i) & 1;
  grid[8][7] = (fmt >>> 6) & 1;
  grid[8][8] = (fmt >>> 7) & 1;
  grid[7][8] = (fmt >>> 8) & 1;
  for (let i = 9; i < 15; i++) grid[14 - i][8] = (fmt >>> i) & 1;

  // Second copy: bottom-left & top-right
  for (let i = 0; i < 8; i++) grid[8][size - 1 - i] = (fmt >>> i) & 1;
  for (let i = 8; i < 15; i++) grid[size - 15 + i][8] = (fmt >>> i) & 1;
  // Reinforce dark module
  grid[size - 8][8] = 1;
}

function placeDataBits(grid, isFunc, codewords, size) {
  const totalBits = codewords.length * 8;
  let bitIdx = 0;
  let up = true;

  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5; // Skip vertical timing column
    for (let step = 0; step < size; step++) {
      const r = up ? size - 1 - step : step;
      for (let j = 0; j < 2; j++) {
        const c = right - j;
        if (isFunc[r][c]) continue;
        let bit = 0;
        if (bitIdx < totalBits) {
          bit = (codewords[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1;
          bitIdx++;
        }
        grid[r][c] = bit;
      }
    }
    up = !up;
  }
}

function maskCondition(maskId, r, c) {
  switch (maskId) {
    case 0: return (r + c) % 2 === 0;
    case 1: return r % 2 === 0;
    case 2: return c % 3 === 0;
    case 3: return (r + c) % 3 === 0;
    case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    case 7: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
    default: return false;
  }
}

function computePenalty(grid, size) {
  let penalty = 0;

  // Rule 1: runs of 5+ same color in rows and columns
  const scoreLine = (getter) => {
    let runColor = getter(0);
    let runLen = 1;
    for (let i = 1; i < size; i++) {
      const val = getter(i);
      if (val === runColor) {
        runLen++;
      } else {
        if (runLen >= 5) penalty += 3 + (runLen - 5);
        runColor = val;
        runLen = 1;
      }
    }
    if (runLen >= 5) penalty += 3 + (runLen - 5);
  };

  for (let i = 0; i < size; i++) {
    scoreLine((j) => grid[i][j]);
    scoreLine((j) => grid[j][i]);
  }

  // Rule 2: 2x2 blocks of same color
  for (let r = 0; r < size - 1; r++) {
    for (let c = 0; c < size - 1; c++) {
      const v = grid[r][c];
      if (v === grid[r][c + 1] && v === grid[r + 1][c] && v === grid[r + 1][c + 1]) {
        penalty += 3;
      }
    }
  }

  // Rule 3: finder-like patterns (1:1:3:1:1 with 4 light modules on either side)
  const patA = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0];
  const patB = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1];
  const matchPat = (getter, start, pat) => {
    for (let k = 0; k < 11; k++) {
      if (getter(start + k) !== pat[k]) return false;
    }
    return true;
  };
  for (let i = 0; i < size; i++) {
    for (let j = 0; j <= size - 11; j++) {
      if (matchPat((x) => grid[i][x], j, patA) || matchPat((x) => grid[i][x], j, patB)) {
        penalty += 40;
      }
      if (matchPat((x) => grid[x][i], j, patA) || matchPat((x) => grid[x][i], j, patB)) {
        penalty += 40;
      }
    }
  }

  // Rule 4: dark module balance
  let dark = 0;
  const total = size * size;
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      if (grid[r][c] === 1) dark++;
    }
  }
  const pct = (dark * 100) / total;
  const k = Math.floor(Math.abs(pct - 50) / 5);
  penalty += k * 10;

  return penalty;
}

/**
 * Generate a QR code boolean matrix (true = dark module) for the given text.
 * Byte mode, ECC Level M, Versions 1-8.
 * @param {string} text Payload string (e.g. LAN room URL)
 * @returns {boolean[][]} Square matrix of size (17 + 4 * version)
 */
export function generateQrMatrix(text) {
  const bytes = encodeUtf8(String(text));
  const version = pickVersion(bytes.length);
  const spec = VERSION_SPECS[version];
  const size = 17 + 4 * version;

  const baseGrid = createEmptyGrid(size);
  const isFunc = createEmptyGrid(size).map((row) => row.fill(0));

  // Finder patterns & separators
  placeFinder(baseGrid, isFunc, 0, 0, size);
  placeFinder(baseGrid, isFunc, 0, size - 7, size);
  placeFinder(baseGrid, isFunc, size - 7, 0, size);

  // Alignment patterns (skip corners overlapping finder patterns)
  const centers = spec[4];
  for (let i = 0; i < centers.length; i++) {
    for (let j = 0; j < centers.length; j++) {
      const isTL = i === 0 && j === 0;
      const isTR = i === 0 && j === centers.length - 1;
      const isBL = i === centers.length - 1 && j === 0;
      if (isTL || isTR || isBL) continue;
      placeAlignment(baseGrid, isFunc, centers[i], centers[j]);
    }
  }

  // Timing, dark module, format/version reservation
  reserveFormatAndVersion(baseGrid, isFunc, version, size);

  // Data + EC codewords
  const codewords = buildCodewords(bytes, spec);
  placeDataBits(baseGrid, isFunc, codewords, size);

  // Pick optimal mask (0..7)
  let bestMask = 0;
  let bestPenalty = Infinity;
  let bestGrid = null;

  for (let m = 0; m < 8; m++) {
    const candidate = cloneGrid(baseGrid);
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (!isFunc[r][c] && maskCondition(m, r, c)) {
          candidate[r][c] ^= 1;
        }
      }
    }
    drawFormatBits(candidate, m, size);
    const p = computePenalty(candidate, size);
    if (p < bestPenalty) {
      bestPenalty = p;
      bestMask = m;
      bestGrid = candidate;
    }
  }

  void bestMask;
  return bestGrid.map((row) => Array.from(row, (v) => v === 1));
}

/**
 * Render an offline crisp SVG QR code.
 * @param {string} text Payload URL or string
 * @param {object} [options]
 * @param {number} [options.margin=4] Quiet zone in modules
 * @param {number} [options.size=220] Display width/height in px
 * @param {string} [options.dark='#0F172A'] Dark module fill
 * @param {string} [options.light='#FFFFFF'] Quiet zone / background fill
 * @returns {string} SVG markup string
 */
export function renderQrSvg(text, options = {}) {
  const margin = Number.isInteger(options.margin) ? options.margin : 4;
  const displaySize = Number.isFinite(options.size) ? options.size : 220;
  const dark = options.dark || '#0F172A';
  const light = options.light || '#FFFFFF';

  const matrix = generateQrMatrix(text);
  const count = matrix.length;
  const viewSize = count + margin * 2;

  let pathData = '';
  for (let r = 0; r < count; r++) {
    let runStart = -1;
    for (let c = 0; c <= count; c++) {
      const isDark = c < count && matrix[r][c];
      if (isDark && runStart === -1) {
        runStart = c;
      } else if (!isDark && runStart !== -1) {
        const len = c - runStart;
        pathData += `M${runStart + margin},${r + margin}h${len}v1h-${len}z`;
        runStart = -1;
      }
    }
  }

  const label = String(text).replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${viewSize} ${viewSize}" ` +
    `width="${displaySize}" height="${displaySize}" shape-rendering="crispEdges" ` +
    `role="img" aria-label="QR Code: ${label}">` +
    `<rect width="${viewSize}" height="${viewSize}" fill="${light}"/>` +
    `<path d="${pathData}" fill="${dark}"/>` +
    `</svg>`
  );
}
