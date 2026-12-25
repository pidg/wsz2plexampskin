#!/usr/bin/env python3
"""wsz2plexampskin - convert a Winamp Classic skin (.wsz/.zip) to a Plexamp/Caldera Music .plexampskin

Source: https://github.com/pidg/wsz2plexampskin/

Usage:

python3 wsz2plexamp.py skin.wsz [-o output_file.plexampskin] [--name "My Skin"]
    [--author "My name"] [--base base-2.91.wsz] [--folder]

--base      specifies a complete skin the skin can borrow missing sheets from. If you're
            unsure, use the stock Winamp 2.91 base skin.

--folder    creates the skin in an unzipped folder instead.

This script requires Python 3.8+ and Pillow. 

Based on the Caldera Music skin docs: https://caldera.homes/music/skins/docs

Created using Claude Opus 5.6 (High) with some light human editing.
"""
import argparse, io, json, os, re, struct, sys, unicodedata, zipfile
from PIL import Image

# ------------------------------------------------------------------ reading the .wsz

def read_bmp(data):
    """Since many old skins have sloppy run-length data, try Pillow first, then a forgiving RLE8 reader"""
    try:
        im = Image.open(io.BytesIO(data)); im.load()
        return im.convert("RGB")
    except Exception:
        pass
    off = struct.unpack_from("<I", data, 10)[0]
    hdr, w, h, _, bpp, comp = struct.unpack_from("<IiiHHI", data, 14)
    if bpp != 8:
        raise ValueError("unsupported bitmap (%d bits)" % bpp)
    used = struct.unpack_from("<I", data, 46)[0] or 256
    pal = [(0, 0, 0)] * 256
    for i in range(min(used, 256)):
        b, g, r = data[14 + hdr + i * 4: 14 + hdr + i * 4 + 3]
        pal[i] = (r, g, b)
    flip, h = h > 0, abs(h)
    px = bytearray(w * h)
    if comp == 1:
        x = y = 0; p = off
        while p + 1 < len(data) and y < h:
            n, v = data[p], data[p + 1]; p += 2
            if n:
                for _ in range(n):
                    if x < w: px[y * w + x] = v
                    x += 1
            elif v == 0: x, y = 0, y + 1
            elif v == 1: break
            elif v == 2:
                x += data[p]; y += data[p + 1]; p += 2
            else:
                for c in data[p:p + v]:
                    if x < w: px[y * w + x] = c
                    x += 1
                p += v + (v & 1)
    else:
        stride = (w + 3) & ~3
        for y in range(h):
            row = data[off + y * stride: off + y * stride + w]
            px[y * w: y * w + len(row)] = row
    im = Image.new("RGB", (w, h))
    im.putdata([pal[c] for c in px])
    return im.transpose(Image.FLIP_TOP_BOTTOM) if flip else im


class Skin:
    def __init__(self, path, base=None):
        self.base, self.files, self.borrowed, self.cache = base, {}, [], {}
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if not i.is_dir() and i.file_size < 32 << 20:
                    self.files.setdefault(os.path.basename(i.filename.replace("\\", "/")).lower(), z.read(i))

    def has(self, n): return n in self.files

    def own(self, name):
        """Use the skin's own sheet, or None if it's missing or unreadable."""
        if name not in self.cache:
            self.cache[name] = None
            if name + ".bmp" in self.files:
                try:
                    self.cache[name] = read_bmp(self.files[name + ".bmp"]).convert("RGBA")
                except Exception as e:
                    print("  ! %s.bmp unreadable (%s)" % (name, e), file=sys.stderr)
        return self.cache[name]

    def sheet(self, name, *alts):
        for n in (name,) + alts:
            if self.own(n): return self.own(n)
        if self.base:
            self.borrowed.append(name + ".bmp")
            return self.base.sheet(name, *alts)
        sys.exit("%s.bmp is missing: pass a complete skin with --base" % name)

    def text(self, name):
        if name in self.files: return self.files[name].decode("latin-1")
        return self.base.text(name) if self.base else ""

# ------------------------------------------------------------------ pictures

# Where each character sits in TEXT.BMP i.e. (column, row) of a 5x6 cell
FONT = {chr(65 + i): (i, 0) for i in range(26)}
FONT.update({'"': (26, 0), "@": (27, 0), " ": (30, 0)})
FONT.update({str(i): (i, 1) for i in range(10)})
FONT.update({c: (10 + i, 1) for i, c in enumerate("\u2026.:()-'!_+\\/[]^&%,=$#")})
FONT.update({"\u00c5": (0, 2), "\u00d6": (1, 2), "\u00c4": (2, 2), "?": (3, 2), "*": (4, 2)})
FONT.update({"{": (22, 1), "<": (22, 1), "}": (23, 1), ">": (23, 1), "|": (17, 1), ";": (12, 1), "`": (16, 1), "~": (15, 1)})
ODD = {"\u00df": "S", "\u00d8": "O", "\u00f8": "O", "\u00c6": "A", "\u00e6": "A", "\u0152": "O", "\u0153": "O",
       "\u0141": "L", "\u0142": "L", "\u0110": "D", "\u0111": "D", "\u00d0": "D", "\u00f0": "D", "\u0131": "I",
       "\u00de": "P", "\u00fe": "P", "\u00b4": "'", "\u00ab": "<", "\u00bb": ">", "\u00b7": ".", "\u00a0": " ",
       "\u00d7": "*", "\u0085": "\u2026"}

def font_atlas(text):
    """32 x 12 cells, one per code point 0-383, to find glyphs directly from the code."""
    out = Image.new("RGBA", (160, 72))
    for cp in range(384):
        ch = ODD.get(chr(cp), chr(cp))
        cell = FONT.get(ch) or FONT.get(ch.upper()) or FONT.get(unicodedata.normalize("NFKD", ch)[0].upper())
        if cell is None: cell = FONT[" "] if cp < 32 else FONT["?"]
        x, y = cell
        out.paste(text.crop((x * 5, y * 6, x * 5 + 5, y * 6 + 6)), (cp % 32 * 5, cp // 32 * 6))
    return out

SHEETS = [("cbuttons", 136, 36), ("shufrep", 92, 85), ("numbers", 117, 13), ("playpaus", 42, 9),
          ("monoster", 58, 24), ("posbar", 307, 10), ("volume", 68, 433)]

def sprite_atlas(sk):
    """Each sheet, one beneath the other, cropped or padded to fit the standard size."""
    out = Image.new("RGBA", (312, sum(h + 1 for _, _, h in SHEETS)))
    at, y = {}, 0
    for name, w, h in SHEETS:
        # NUMS_EX.BMP has its own minus symbol, preferred over the one in NUMBERS.BMP, unless it can't be read
        ex = name == "numbers" and (sk.own("nums_ex") or (not sk.own("numbers") and sk.base and sk.base.own("nums_ex")))
        im = (ex.crop((0, 0, 108, 13)) if ex else sk.sheet(name)).crop((0, 0, w, h))
        if name == "numbers" and not ex:
            # If there's no minus sign, create a blank digit with the 2's middle bar
            blank = im.crop((90, 0, 99, 13)); blank.paste(im.crop((20, 6, 25, 7)), (2, 6))
            im.paste(blank, (99, 0))
        out.paste(im, (0, y)); at[name] = y; y += h + 1
    return out, at

def main_plate(sk, atlas, at):
    """Main window with static UI."""
    m = sk.sheet("main").crop((0, 0, 275, 116))
    tb = sk.sheet("titlebar")
    # Pad undersized sheets with transparent pixels
    def lay(im, at): m.alpha_composite(im, at)
    lay(tb.crop((27, 0, 302, 14)), (0, 0))
    for sx, dx in ((0, 6), (9, 244), (18, 264)): lay(tb.crop((sx, 0, sx + 9, 9)), (dx, 3))
    lay(tb.crop((0, 18, 9, 27)), (254, 3))
    lay(tb.crop((304, 0, 312, 43)), (10, 22))
    def put(sheet, x, y, w, h, dx, dy):
        lay(atlas.crop((x, at[sheet] + y, x + w, at[sheet] + y + h)), (dx, dy))
    for i, w in enumerate((23, 23, 23, 23, 22)): put("cbuttons", i * 23, 0, w, 18, 16 + i * 23, 88)
    put("cbuttons", 114, 0, 22, 16, 136, 89)
    put("shufrep", 28, 0, 47, 15, 164, 89); put("shufrep", 0, 0, 28, 15, 210, 89)
    put("shufrep", 0, 61, 23, 12, 219, 58); put("shufrep", 23, 61, 23, 12, 242, 58)
    put("monoster", 29, 12, 27, 12, 212, 41); put("monoster", 0, 12, 29, 12, 239, 41)
    # Draw a static centered balance slider (since Plexamp doesn't have balance)
    bal = sk.sheet("balance", "volume")
    lay(bal.crop((9, 0, 47, 13)), (177, 57))
    if bal.height > 422: lay(bal.crop((15, 422, 29, 433)), (189, 58))
    return m

def compose_frame(top, sides, bottom):
    """top = (corner, tile, title, corner), sides = (left, right), bottom = (left, tile, right)."""
    rows, w = (top, sides, bottom), 0
    for r in rows: w = max(w, sum(i.width for i in r))
    out = Image.new("RGBA", (w, sum(max(i.height for i in r) for r in rows)))
    y = 0
    for r in rows:
        x = 0
        for i in r: out.paste(i, (x, y)); x += i.width
        y += max(i.height for i in r)
    g = {"fl": top[0].width, "fc": top[2].width, "fr": top[3].width, "ft": top[0].height,
         "sl": sides[0].width, "sr": sides[1].width,
         "bl": bottom[0].width, "br": bottom[2].width, "fb": bottom[0].height}
    return out, g

def list_frame(sk):
    p = sk.sheet("pledit")
    c = lambda x, y, w, h: p.crop((x, y, x + w, y + h))
    img, g = compose_frame((c(0, 0, 25, 20), c(127, 0, 25, 20), c(26, 0, 100, 20), c(153, 0, 25, 20)),
                           (c(0, 42, 12, 29), c(31, 42, 20, 29)),
                           (c(0, 72, 125, 38), c(179, 0, 25, 38), c(126, 72, 150, 38)))
    # Scroll handle kept in the corner of the picture
    img.paste(c(52, 53, 8, 18), (40, 20))
    return img, g

def right_edge(p):
    """How wide the playlist's right border is, without its scroll bar. This is 8 pixels, unless the side tile
    and the corner above it both use a wider one."""
    def width(x0, x1, ys):
        inner, w = [p.getpixel((x0, y)) for y in ys], 0
        while x1 - w > x0 and all(sum(abs(a - b) for a, b in zip(p.getpixel((x1 - w, y)), i)) > 48 for y, i in zip(ys, inner)): w += 1
        return w
    side, corner = width(31, 50, range(42, 71)), width(153, 177, [19])
    return side if side == corner and 8 < side <= 14 else 8

def cover_frame(sk, title=" ALBUM ART "):
    g = sk.own("gen")
    if g and g.height < 95: g = None  # too short for all the letters
    if not g and sk.base and not sk.own("pledit"): g = sk.sheet("gen")
    if g:
        c = lambda x, y, w, h: g.crop((x, y, x + w, y + h))
        # GEN.BMP letters (A-Z in a row, with a line of background between)
        bg, x, letters = g.getpixel((0, 90)), 0, []
        while len(letters) < 26 and x < g.width:
            while x < g.width and g.getpixel((x, 90)) == bg: x += 1
            s = x
            while x < g.width and g.getpixel((x, 90)) != bg: x += 1
            if x > s: letters.append(c(s, 88, x - s, 7))
        words = [letters[ord(ch) - 65] if ch != " " and len(letters) == 26 else None for ch in title]
        w = sum(i.width if i else 5 for i in words)
        t = Image.new("RGBA", (50 + w, 20))
        t.paste(c(26, 0, 25, 20), (0, 0))
        for x in range(0, w, 25): t.paste(c(52, 0, min(25, w - x), 20), (25 + x, 0))
        t.paste(c(78, 0, 25, 20), (25 + w, 0))
        x = 25
        for i in words:
            if i: t.paste(i, (x, 4))
            x += i.width if i else 5
        return compose_frame((c(0, 0, 25, 20), c(104, 0, 25, 20), t, c(130, 0, 25, 20)),
                             (c(127, 42, 11, 29), c(139, 42, 8, 29)),
                             (c(0, 42, 125, 14), c(127, 72, 25, 14), c(0, 57, 125, 14)))
    # Playlist top and the equaliser-free bottom of its tile (since older skins have no generic window)
    p = sk.sheet("pledit")
    c = lambda x, y, w, h: p.crop((x, y, x + w, y + h))
    foot = lambda x, w: c(x, 72 + 24, w, 14)
    e = right_edge(p)
    return compose_frame((c(0, 0, 25, 20), c(127, 0, 25, 20), c(127, 0, 25, 20), c(153, 0, 25, 20)),
                         (c(0, 42, 11, 29), c(51 - e, 42, e, 29)), (foot(0, 12), c(179, 24, 25, 14), foot(276 - e, e)))

# Define Winamp display colours, since many skins have a trunacated VISCOLOR.TXT or none at all.
VISCOLOR = [(0, 0, 0), (24, 33, 41), (239, 49, 16), (206, 41, 16), (214, 90, 0), (214, 102, 0), (214, 115, 0), (198, 123, 8),
            (222, 165, 24), (214, 181, 33), (189, 222, 41), (148, 222, 33), (41, 206, 16), (50, 190, 16), (57, 181, 16),
            (49, 156, 8), (41, 148, 0), (24, 132, 8), (255, 255, 255), (214, 214, 222), (181, 189, 189), (160, 170, 175),
            (148, 156, 165), (150, 150, 150)]

def vis_colours(sk):
    rows = re.findall(r"^[ \t]*(\d+)[ \t,]+(\d+)[ \t,]+(\d+)", sk.text("viscolor.txt"), re.M)
    cols = [tuple(min(int(v), 255) for v in r) for r in rows[:24]]
    cols += VISCOLOR[len(cols):]
    im = Image.new("RGBA", (24, 1))
    im.putdata([c + (255,) for c in cols])
    return im

def list_colours(sk):
    found = dict((k.lower(), v) for k, v in re.findall(r"^\s*(\w+)\s*=\s*#?([0-9a-fA-F]{6})", sk.text("pledit.txt"), re.M))
    d = {"normal": "00FF00", "current": "FFFFFF", "normalbg": "000000", "selectedbg": "0000C6"}
    return {k: "#" + found.get(k, v).lower() for k, v in d.items()}

# ------------------------------------------------------------------ shaders

# For every shader, ask "what colour is skin pixel i?" in cell().
# crisp() converts that into hard-edged pixels at any scale
CRISP = """
float4 crisp(float2 q, float s) {
  float2 edge = floor(q + 0.5);
  float2 b = edge + clamp((q - edge) * s, -0.5, 0.5) - 0.5;
  float2 i = floor(b);
  float2 f = b - i;
  float4 t = cell(i) * (1.0 - f.x) + cell(i + float2(1.0, 0.0)) * f.x;
  float4 u = cell(i + float2(0.0, 1.0)) * (1.0 - f.x) + cell(i + float2(1.0, 1.0)) * f.x;
  return t * (1.0 - f.y) + u * f.y;
}
"""

SHADERS = {
"sprite": """// Fill the node with one rectangle of the sheet
uniform shader sheet;
uniform float2 resolution;
uniform float pixelRatio;
uniform float sx; uniform float sy; uniform float sw; uniform float sh;
float4 cell(float2 i) {
  float2 k = clamp(i, float2(0.0), float2(sw - 1.0, sh - 1.0));
  return float4(sheet.eval(float2(sx, sy) + k + 0.5));
}""" + CRISP + """half4 main(float2 p) {
  return half4(crisp(p / resolution * float2(sw, sh), resolution.x * pixelRatio / sw));
}""",

"slider": """// Slider track and thumb `at` skin pixels along it.
uniform shader sheet;
uniform float2 resolution;
uniform float pixelRatio;
uniform float sx; uniform float sy; uniform float sw; uniform float sh;
uniform float tx; uniform float ty; uniform float tw; uniform float th;
uniform float top; uniform float at; uniform float shown;
float4 cell(float2 i) {
  float2 k = clamp(i, float2(0.0), float2(sw - 1.0, sh - 1.0));
  float4 c = float4(sheet.eval(float2(sx, sy) + k + 0.5));
  float2 t = k - float2(at, top);
  if (shown > 0.5 && t.x >= 0.0 && t.x < tw && t.y >= 0.0 && t.y < th) {
    float4 thumb = float4(sheet.eval(float2(tx, ty) + t + 0.5));
    if (thumb.a > 0.5) { c = thumb; }  // some old sheets have no thumb
  }
  return c;
}""" + CRISP + """half4 main(float2 p) {
  return half4(crisp(p / resolution * float2(sw, sh), resolution.x * pixelRatio / sw));
}""",

"bitmapText": """// Text in 5 x 6 chars. `cells` = char codes, `count` = length it wraps at (0=none).
uniform shader sheet;
uniform shader cells;
uniform float2 resolution;
uniform float pixelRatio;
uniform float cols; uniform float count; uniform float shift;
float4 cell(float2 i) {
  if (i.x < 0.0 || i.x >= cols * 5.0) { return float4(0.0); }
  float x = i.x + shift;
  if (count > 0.5) { x = x - floor(x / (count * 5.0)) * count * 5.0; }
  float k = floor(x / 5.0);
  float code = floor(float(cells.eval(float2(k + 0.5, 0.5)).r) + 0.5);
  float line = floor(code / 32.0);
  float2 g = float2((code - line * 32.0) * 5.0 + x - k * 5.0, line * 6.0 + clamp(i.y, 0.0, 5.0));
  return float4(sheet.eval(g + 0.5));
}""" + CRISP + """half4 main(float2 p) {
  return half4(crisp(p / resolution * float2(cols * 5.0, 6.0), resolution.x * pixelRatio / (cols * 5.0)));
}""",

"analyser": """// Winamp default 76 x 16 in the skin's viscolor.txt. bars (0), oscilloscope (1) or just dots (2).
uniform shader sheet;
uniform shader barData;
uniform shader capData;
uniform shader traceData;
uniform float2 resolution;
uniform float pixelRatio;
uniform float mode;
float4 ink(float n) { return float4(sheet.eval(float2(n + 0.5, 0.5))); }
float4 cell(float2 i) {
  float x = clamp(i.x, 0.0, 75.0);
  float y = clamp(i.y, 0.0, 15.0);
  bool dots = x - floor(x / 2.0) * 2.0 < 0.5 && y - floor(y / 2.0) * 2.0 > 0.5;
  float4 c = ink(dots ? 1.0 : 0.0);
  if (mode < 0.5) {
    float b = floor(x / 4.0);
    if (x - b * 4.0 < 2.5) {
      float level = float(barData.eval(float2(b + 0.5, 0.5)).r);
      float peak = float(capData.eval(float2(b + 0.5, 0.5)).r);
      if (16.0 - y <= level + 0.1) { c = ink(2.0 + y); }
      if (peak > 0.5 && abs(16.0 - y - peak) < 0.5) { c = ink(23.0); }
    }
  } else if (mode < 1.5) {
    float a = float(traceData.eval(float2(x + 0.5, 0.5)).r);
    float b = float(traceData.eval(float2(max(x - 1.0, 0.0) + 0.5, 0.5)).r);
    if (abs(y - a) < 0.5 || (y > min(a, b) - 0.5 && y < max(a, b) - 0.5)) {
      c = ink(18.0 + min(floor(abs(y - 7.5) / 1.6), 4.0));
    }
  }
  return c;
}""" + CRISP + """half4 main(float2 p) {
  return half4(crisp(p / resolution * float2(76.0, 16.0), resolution.x * pixelRatio / 76.0));
}""",

"frame": """// A window of any size. Doesn't enlarge. Windows under 275 pixels get shrunk. 
// `handle` (0-1) = scroll handle placement (<0 for no handle)
uniform shader sheet;
uniform float2 resolution;
uniform float pixelRatio;
uniform float fl; uniform float fc; uniform float fr; uniform float ft;
uniform float sl; uniform float sr;
uniform float bl; uniform float br; uniform float fb;
uniform float handle;
float tile(float v, float n) { return v - floor(v / n) * n; }
float2 size() {
  float k = min(1.0, resolution.x / 275.0);
  return floor(resolution / k + 0.5);
}
float4 cell(float2 i) {
  float2 s = size();
  float x = clamp(i.x, 0.0, s.x - 1.0);
  float y = clamp(i.y, 0.0, s.y - 1.0);
  float back = s.x - x;
  float2 g = float2(0.0);
  if (y < ft) {
    float t0 = floor((s.x - fc) / 2.0);
    if (x < fl) { g = float2(x, y); }
    else if (back <= fr) { g = float2(fl + 25.0 + fc + fr - back, y); }
    else if (x >= t0 && x < t0 + fc) { g = float2(fl + 25.0 + x - t0, y); }
    else if (x < t0) { g = float2(fl + tile(x - fl, 25.0), y); }
    else { g = float2(fl + tile(x - t0 - fc, 25.0), y); }
  } else if (y >= s.y - fb) {
    float v = ft + 29.0 + y - (s.y - fb);
    if (back <= br) { g = float2(bl + 25.0 + br - back, v); }
    else if (x < bl) { g = float2(x, v); }
    else { g = float2(bl + tile(x - bl, 25.0), v); }
  } else {
    float v = ft + tile(y - ft, 29.0);
    if (x < sl) { g = float2(x, v); }
    else if (back <= sr) {
      g = float2(sl + sr - back, v);
      float2 h = float2(x - (s.x - 15.0), y - ft - floor(handle * (s.y - ft - fb - 18.0) + 0.5));
      if (handle >= 0.0 && h.x >= 0.0 && h.x < 8.0 && h.y >= 0.0 && h.y < 18.0) { g = float2(40.0, ft) + h; }
    }
    else { return float4(0.0, 0.0, 0.0, 1.0); }
  }
  return float4(sheet.eval(g + 0.5));
}""" + CRISP + """half4 main(float2 p) {
  float2 s = size();
  return half4(crisp(p / resolution * s, resolution.x * pixelRatio / s.x));
}""",
}

# ------------------------------------------------------------------ the program

def write_words(arr, s, start=0):
    return " ".join("%s[%d] = %d.0;" % (arr, start + i, ord(c)) for i, c in enumerate(s))

PROGRAM = """// Plexamp has no single action for Winamp's behaviours around clock, marquee, 
// bitrate and freq boxes, analyser and keys. Text is kept as char codes drawn by bitmapText shader.
state float visMode;     // 0 bars, 1 oscilloscope, 2 off (tap the display)
state float showRemain;  // 1: the clock counts down (tap the clock)
state bool halted, booted, wide;
state float haltedAt, hitPlay, hitStop, volMsg, sref, mqTime, mqLen;
state float sb[19], sk[19], sv[19], bars[19], caps[19], trace[76];
state float mq[190], msg[31], kb[3], kh[2], mini[6], foot[18];
out float mqShift, showMsg, d0, d1, d2, d3, minus, stateX, queueAtRow;

int idiv(int a, int b) { return a / b; }
float digit(int v, int d) { return float(idiv(v, d) - idiv(v, d * 10) * 10); }
// Character position in the font image. Convert typographic marks to plain ones or -1 for unavailable chars.
float glyph(int c) {
  return c == 8216 || c == 8217 ? 39.0 : c == 8220 || c == 8221 ? 34.0 : c >= 8208 && c <= 8213 ? 45.0
    : c == 8230 ? 133.0 : c > 383 ? -1.0 : float(c);
}

void main() {
  // 1. Marquee: "3. ARTIST - TITLE (m:ss)", with a "***" separator added when it's too long for the box.
  bool a1 = skin.changed(track.artist);
  bool a2 = skin.changed(track.title);
  bool a3 = skin.changed(floor(duration));
  bool a4 = skin.changed(float(queuePosition));
  int total = int(duration);
  if (a1 || a2 || a3 || a4 || !booted) {
    int len = 0;
    wide = false;
    if (queuePosition > 0) {
      if (queuePosition >= 1000) { mq[len] = 48.0 + digit(queuePosition, 1000); len++; }
      if (queuePosition >= 100) { mq[len] = 48.0 + digit(queuePosition, 100); len++; }
      if (queuePosition >= 10) { mq[len] = 48.0 + digit(queuePosition, 10); len++; }
      mq[len] = 48.0 + digit(queuePosition, 1); len++;
      mq[len] = 46.0; len++;
      mq[len] = 32.0; len++;
    }
    for (int i = 0; i < 64; i++) {
      if (i >= track.artist.length) break;
      float g = glyph(track.artist.code(i));
      if (g < 0.0) { wide = true; }
      mq[len] = max(g, 32.0); len++;
    }
    if (track.artist.length > 0) {
      mq[len] = 32.0; len++; mq[len] = 45.0; len++; mq[len] = 32.0; len++;
    }
    for (int i = 0; i < 90; i++) {
      if (i >= track.title.length) break;
      float g = glyph(track.title.code(i));
      if (g < 0.0) { wide = true; }
      mq[len] = max(g, 32.0); len++;
    }
    if (total > 0) {
      int m = idiv(total, 60);
      mq[len] = 32.0; len++; mq[len] = 40.0; len++;
      if (m >= 100) { mq[len] = 48.0 + digit(m, 100); len++; }
      if (m >= 10) { mq[len] = 48.0 + digit(m, 10); len++; }
      mq[len] = 48.0 + digit(m, 1); len++;
      mq[len] = 58.0; len++;
      mq[len] = 48.0 + digit(total - m * 60, 10); len++;
      mq[len] = 48.0 + digit(total - m * 60, 1); len++;
      mq[len] = 41.0; len++;
    }
    if (len > 31) {
      for (int i = 0; i < 7; i++) { mq[len] = i >= 2 && i <= 4 ? 42.0 : 32.0; len++; }
      mqLen = float(len);
    } else {
      for (int i = 0; i < 31; i++) { if (i >= len) { mq[i] = 32.0; } }
      mqLen = 0.0;
    }
    mqTime = 0.0;
  }
  mqTime = mqTime + dt;
  mqShift = mqLen > 0.0 ? mod(floor(max(mqTime - 1.5, 0.0) / 0.2), mqLen) * 5.0 : 0.0;

  // 2. What the Marquee shows when the slider moves.
  bool volMoved = skin.changed(volume);
  volMsg = volMoved && booted ? 1.2 : max(volMsg - realDt, 0.0);
  showMsg = scrubbing > 0.5 || volMsg > 0.0 ? 1.0 : 0.0;
  if (showMsg > 0.5) {
    for (int i = 0; i < 31; i++) { msg[i] = 32.0; }
    int pct = int((scrubbing > 0.5 ? progress : volume) * 100.0 + 0.5);
    int len = 8;
    if (scrubbing > 0.5) {
      @SEEK@
      int s = int(position);
      int m = idiv(s, 60);
      len = 9;
      if (m >= 100) { msg[len] = 48.0 + digit(m, 100); len++; }
      if (m >= 10) { msg[len] = 48.0 + digit(m, 10); len++; }
      msg[len] = 48.0 + digit(m, 1); len++;
      msg[len] = 58.0; len++;
      msg[len] = 48.0 + digit(s - m * 60, 10); len++;
      msg[len] = 48.0 + digit(s - m * 60, 1); len++;
      msg[len] = 32.0; len++;
    } else {
      @VOLUME@
    }
    if (pct >= 100) { msg[len] = 49.0; len++; }
    if (pct >= 10) { msg[len] = 48.0 + digit(pct, 10); len++; }
    msg[len] = 48.0 + digit(pct, 1); len++;
    msg[len] = 37.0; len++;
  }

  // 3. Clock - blank when stopped / blink when paused.
  if (playing && realTime - haltedAt > 1.0) { halted = false; }
  bool blank = halted || (!playing && !buffering && scrubbing < 0.5 && fract(realTime * 0.5) >= 0.5);
  bool down = showRemain > 0.5 && duration > 0.0;
  int secs = int(max(down ? duration - position : position, 0.0));
  int mins = idiv(secs, 60);
  secs = secs - mins * 60;
  d0 = blank ? 10.0 : digit(mins, 10);
  d1 = blank ? 10.0 : digit(mins, 1);
  d2 = blank ? 10.0 : digit(secs, 10);
  d3 = blank ? 10.0 : digit(secs, 1);
  minus = down && !blank ? 1.0 : 0.0;
  stateX = halted ? 18.0 : playing || buffering ? 0.0 : 9.0;
  mini[0] = down ? 45.0 : 32.0;
  mini[1] = 48.0 + digit(mins, 10);
  mini[2] = 48.0 + digit(mins, 1);
  mini[3] = 58.0;
  mini[4] = 48.0 + digit(secs, 10);
  mini[5] = 48.0 + digit(secs, 1);

  // 4. Frequency kHz
  int br = int(bitrate + 0.5);
  bool big = br > 999;
  int bv = big ? min(idiv(br, 100), 99) : br;
  kb[0] = big ? (bv > 9 ? 48.0 + digit(bv, 10) : 32.0) : (bv > 99 ? 48.0 + digit(bv, 100) : 32.0);
  kb[1] = big ? 48.0 + digit(bv, 1) : (bv > 9 ? 48.0 + digit(bv, 10) : 32.0);
  kb[2] = big ? 72.0 : (bv > 0 ? 48.0 + digit(bv, 1) : 32.0);
  int kz = int(sampleRate / 1000.0);
  kh[0] = kz > 99 ? 48.0 + digit(min(kz, 999), 100) : (kz > 9 ? 48.0 + digit(kz, 10) : 32.0);
  kh[1] = kz > 99 ? 72.0 : (kz > 0 ? 48.0 + digit(kz, 1) : 32.0);

  // 5. Playlist box ("TRACK 5/23").
  for (int i = 0; i < 18; i++) { foot[i] = 32.0; }
  if (queueLength > 0) {
    @TRACK@
    int len = 6;
    if (queuePosition >= 1000) { foot[len] = 48.0 + digit(queuePosition, 1000); len++; }
    if (queuePosition >= 100) { foot[len] = 48.0 + digit(queuePosition, 100); len++; }
    if (queuePosition >= 10) { foot[len] = 48.0 + digit(queuePosition, 10); len++; }
    foot[len] = 48.0 + digit(queuePosition, 1); len++;
    foot[len] = 47.0; len++;
    if (queueLength >= 1000) { foot[len] = 48.0 + digit(queueLength, 1000); len++; }
    if (queueLength >= 100) { foot[len] = 48.0 + digit(queueLength, 100); len++; }
    if (queueLength >= 10) { foot[len] = 48.0 + digit(queueLength, 10); len++; }
    foot[len] = 48.0 + digit(queueLength, 1); len++;
  }
  queueAtRow = queueLength > 1 ? clamp(float(queuePosition - 1) / float(queueLength - 1), 0.0, 1.0) : 0.0;

  // 6. Analyser. 19 bars / 16 steps with peak/fall animation in whole steps.
  sref = max(max(sref * 0.996, peakmax), 0.05);
  for (int b = 0; b < 19; b++) {
    int lo = int(float(b) * 3.3);
    float v = max(spectrum[lo], max(spectrum[lo + 1], spectrum[lo + 2])) / sref;
    float want = playing ? clamp((v - 0.12) / 0.88, 0.0, 1.0) : 0.0;
    sb[b] = max(want, sb[b] - realDt * 2.2);
    sv[b] = sk[b] > sb[b] ? sv[b] + realDt * 2.4 : 0.0;
    sk[b] = max(sk[b] - realDt * sv[b], sb[b]);
    bars[b] = floor(sb[b] * 16.0 + 0.5);
    caps[b] = floor(sk[b] * 16.0 + 0.5);
  }
  if (visMode > 0.5 && visMode < 1.5) {
    for (int i = 0; i < 76; i++) {
      float w = playing ? (waveL[i * 7] + waveR[i * 7]) * 0.5 : 0.0;
      trace[i] = floor(clamp(7.5 - 7.5 * w, 0.0, 15.0) + 0.5);
    }
  }

  // 7. Play and Stop keys continue showing pressed for a moment after a tap.
  hitPlay = max(hitPlay - realDt, 0.0);
  hitStop = max(hitStop - realDt, 0.0);
  booted = true;
}

void onTap(Tap t) {
  // Play while playing starts the track again, and Stop resets it (like in Winamp)
  if (t.node == nodes.keyPlay || t.node == nodes.miniPlay) {
    hitPlay = 0.15;
    if (playing) { skin.seek(0.0); } else { skin.play(); }
    halted = false;
  }
  if (t.node == nodes.keyStop || t.node == nodes.miniStop) {
    hitStop = 0.15;
    skin.pause();
    skin.seek(0.0);
    halted = true;
    haltedAt = realTime;
  }
}
"""

def program():
    p = PROGRAM
    p = p.replace("@SEEK@", write_words("msg", "SEEK TO: "))
    p = p.replace("@VOLUME@", write_words("msg", "VOLUME: "))
    return p.replace("@TRACK@", write_words("foot", "TRACK "))

# ------------------------------------------------------------------ the tree

FILL = {"position": "absolute", "left": 0, "right": 0, "top": 0, "bottom": 0}
CLEAR = "#00000000"

# Space around the album art: at each side (a share of the window's width), and above and below (in skin pixels)
ART_SIDE, ART_PAD = 15, 12

def pct(v): return "%s%%" % round(v, 4)

class Pane:
    """Places things on a window in a way that lets it shrink to fit."""
    def __init__(self, w, h): self.w, self.h = w, h
    def at(self, x, y, w, h):
        return {"position": "absolute", "left": pct(100 * x / self.w), "top": pct(100 * y / self.h),
                "width": pct(100 * w / self.w), "height": pct(100 * h / self.h)}

def num(v): return v if isinstance(v, str) else round(float(v), 3)

def build_tree(sk, at, gl, gc, col, dark, body, name, author):
    SPR = {"sheet": "pictures/sprites.png"}
    TXT = {"sheet": "pictures/font.png"}
    main = Pane(275, 116)

    def sprite(style, sheet, x, y, w, h, **kw):
        """x and y may be expressions as they're within the named sheet."""
        sy = at[sheet] + y if not isinstance(y, str) else "=%d.0 + (%s)" % (at[sheet], y[1:])
        return dict({"type": "shader", "shader": "sprite", "images": SPR, "style": style,
                     "uniforms": {"sx": num(x), "sy": num(sy), "sw": num(w), "sh": num(h)}}, **kw)

    def words(style, arr, cols, count=0, shift=0, **kw):
        return dict({"type": "shader", "shader": "bitmapText", "images": TXT, "data": {"cells": arr}, "style": style,
                     "uniforms": {"cols": num(cols), "count": num(count), "shift": num(shift)}}, **kw)

    def key(pane, x, y, w, h, action, label, face=None, grow=(0, 0), **kw):
        """A real button over a key already drawn on the plate. `face` = (sheet, up x, up y, down x, down y).
        Pressed state is drawn only while it's held. `grow` adds touch room above and below."""
        up, dn = grow
        H = h + up + dn
        n = dict({"type": "button", "action": action, "label": label, "style": pane.at(x, y - up, w, H)}, **kw)
        if face:
            sheet, dx, dy = face
            n["children"] = [sprite({"position": "absolute", "left": 0, "right": 0, "top": pct(100 * up / H),
                                     "height": pct(100 * h / H)}, sheet, dx, dy, w, h, opacity="=pressed ? 1.0 : 0.0")]
            if kw.get("keepPlace"):
                # A key's face is part of the plate. Keys that don't work ('Shuffle' in some queues, or 'Next'
                # when you're on the last track) would show nothing, so show them washed out instead
                n["children"].append({"type": "box", "fill": body, "opacity": "=disabled ? 0.65 : 0.0", "style": {
                    "position": "absolute", "left": 0, "right": 0, "top": pct(100 * up / H), "height": pct(100 * h / H)}})
        return n

    def tap(pane, x, y, w, h, name, label, sheet=None, dx=0, dy=0, hit="", grow=(0, 0)):
        up, dn = grow
        H = h + up + dn
        n = {"type": "box", "as": name, "role": "button", "label": label, "cursor": "pointer",
             "style": pane.at(x, y - up, w, H)}
        if sheet:
            n["children"] = [sprite({"position": "absolute", "left": 0, "right": 0, "top": pct(100 * up / H),
                                     "height": pct(100 * h / H)}, sheet, dx, dy, w, h,
                                    opacity="=%s > 0.0 ? 1.0 : 0.0" % hit)]
        return n

    vis = lambda style, **kw: dict({"type": "button", "action": "cycle:visMode=3", "label": "Visualisation", "style": style,
        "children": [{"type": "shader", "shader": "analyser", "style": FILL, "images": {"sheet": "pictures/viscolor.png"},
                      "data": {"barData": "bars", "capData": "caps", "traceData": "trace"}, "uniforms": {"mode": "=visMode"}}]}, **kw)

    g2 = (3, 7)  # touch room round the transport keys
    main_window = {"type": "box", "style": {"width": "100%", "aspectRatio": round(275 / 116, 5), "flexShrink": 0}, "children": [
        {"type": "shader", "shader": "sprite", "images": {"sheet": "pictures/main.png"}, "style": FILL,
         "uniforms": {"sx": 0, "sy": 0, "sw": 275, "sh": 116}},
        # display
        sprite(main.at(24, 28, 3, 9), "playpaus", "=buffering ? 39.0 : 36.0", 0, 3, 9, opacity="=playing || buffering ? 1.0 : 0.0"),
        sprite(main.at(26, 28, 9, 9), "playpaus", "=stateX", 0, 9, 9),
        sprite(main.at(36, 26, 9, 13), "numbers", 99, 0, 9, 13, opacity="=minus"),
        *[sprite(main.at(x, 26, 9, 13), "numbers", "=d%d * 9.0" % i, 0, 9, 13) for i, x in enumerate((48, 60, 78, 90))],
        {"type": "button", "action": "flip:showRemain", "label": "Time elapsed or remaining", "style": main.at(36, 24, 65, 17)},
        vis(main.at(24, 43, 76, 16)),
        #  marquee in the skin character set
        words(main.at(111, 27, 154, 6), "mq", 30.8, "=mqLen", "=mqShift", opacity="=wide || showMsg > 0.5 ? 0.0 : 1.0"),
        words(main.at(111, 27, 154, 6), "msg", 30.8, opacity="=showMsg"),
        {"type": "text", "text": "{artist} - {title}", "size": 7, "lineHeight": 9, "lines": 1, "scroll": "loop", "action": "menu",
         "color": col["normal"], "when": "=wide", "opacity": "=1.0 - showMsg", "style": main.at(111, 25.5, 154, 9)},
        words(main.at(111, 43, 15, 6), "kb", 3), words(main.at(156, 43, 10, 6), "kh", 2),
        sprite(main.at(212, 41, 27, 12), "monoster", 29, "=channels == 1 ? 0.0 : 12.0", 27, 12),
        sprite(main.at(239, 41, 29, 12), "monoster", 0, "=channels >= 2 ? 0.0 : 12.0", 29, 12),
        # volume and position. use the skin's sliders with a clear Plexamp control over each
        {"type": "shader", "shader": "slider", "images": SPR, "style": main.at(107, 57, 68, 13), "uniforms": {
            "sx": 0, "sy": "=%d.0 + floor(volume * 27.0 + 0.5) * 15.0" % at["volume"], "sw": 68, "sh": 13,
            "tx": "=volMsg > 1.0 ? 0.0 : 15.0", "ty": at["volume"] + 422, "tw": 14, "th": 11, "top": 1,
            "at": "=floor(volume * 51.0 + 0.5)", "shown": 1}},
        {"type": "volume", "color": CLEAR, "track": CLEAR, "when": "!tv", "cursor": "pointer", "style": main.at(107, 55, 68, 17)},
        {"type": "shader", "shader": "slider", "images": SPR, "style": main.at(16, 72, 248, 10), "uniforms": {
            "sx": 0, "sy": at["posbar"], "sw": 248, "sh": 10,
            "tx": "=scrubbing > 0.5 ? 278.0 : 248.0", "ty": at["posbar"], "tw": 29, "th": 10, "top": 0,
            "at": "=floor(progress * 219.0 + 0.5)", "shown": "=duration > 0.0 && !halted ? 1.0 : 0.0"}},
        {"type": "seek", "color": CLEAR, "track": CLEAR, "cursor": "pointer", "style": main.at(23, 71, 234, 13)},
        # lit lamps on toggles
        sprite(main.at(164, 89, 47, 15), "shufrep", 28, 30, 47, 15, opacity="=shuffled ? 1.0 : 0.0"),
        sprite(main.at(210, 89, 28, 15), "shufrep", 0, 30, 28, 15, opacity="=repeat > 0 ? 1.0 : 0.0"),
        sprite(main.at(219, 58, 23, 12), "shufrep", 0, 73, 23, 12, opacity="=eq ? 1.0 : 0.0"),
        sprite(main.at(242, 58, 23, 12), "shufrep", 23, 73, 23, 12, opacity="=queueAt > 0 ? 1.0 : 0.0"),
        # keys
        key(main, 16, 88, 23, 18, "prev", "Previous", ("cbuttons", 0, 18), g2, keepPlace=True),
        tap(main, 39, 88, 23, 18, "keyPlay", "Play", "cbuttons", 23, 18, "hitPlay", g2),
        key(main, 62, 88, 23, 18, "toggle", "Pause", ("cbuttons", 46, 18), g2, keepPlace=True),
        tap(main, 85, 88, 23, 18, "keyStop", "Stop", "cbuttons", 69, 18, "hitStop", g2),
        key(main, 108, 88, 22, 18, "next", "Next", ("cbuttons", 92, 18), g2, keepPlace=True),
        key(main, 136, 89, 22, 16, "cast", "Play on", ("cbuttons", 114, 16), g2, when="!tv"),
        key(main, 164, 89, 46, 15, "shuffle", "Shuffle", ("shufrep", 28, "=shuffled ? 45.0 : 15.0"), g2, keepPlace=True),
        key(main, 210, 89, 28, 15, "repeat", "Repeat", ("shufrep", 0, "=repeat > 0 ? 45.0 : 15.0"), g2, keepPlace=True),
        key(main, 219, 58, 23, 12, "eq", "Equaliser", ("shufrep", 46, "=eq ? 73.0 : 61.0")),
        key(main, 242, 58, 23, 12, "queue", "Play queue", ("shufrep", 69, 61), when="=queueAt == 0 && !tv"),
        key(main, 247, 87, 22, 23, "dj", "Guest DJ"),
        key(main, 1, 0, 24, 15, "menu", "Menu"),
        key(main, 240, 0, 35, 15, "close", "Close player", when="!tv"),
        key(main, 9, 22, 10, 10, "menu", "Options", when="!tv"),
        key(main, 9, 40, 10, 8, "showAlbum", "Go to album", when="!tv"),
        key(main, 9, 56, 10, 10, "cycle:visMode=3", "Visualisation mode", when="!tv"),
    ]}

    # ---- cover window
    def line(field, colour, size, lh):
        return {"type": "text", "text": field, "size": size, "lineHeight": lh, "lines": 1, "scroll": "bounce", "color": colour,
                "links": {"chip": col["selectedbg"], "radius": 0}, "style": {"alignSelf": "stretch"}}
    def star(i):
        full = 2 * i
        ic = lambda name, colour, show: {"type": "icon", "icon": name, "color": colour, "opacity": show,
                                         "style": {"position": "absolute", "left": 2, "top": 3, "width": 9, "height": 9}}
        return {"type": "button", "action": "rate:%d" % full, "label": "Rate %d" % i, "style": {"width": 13, "height": 15},
                "children": [ic("star-full", col["normal"], 0.25),
                             ic("star-half", col["normal"], "=rating == %d ? 1.0 : 0.0" % (full - 1)),
                             ic("star-full", col["normal"], "=rating >= %d ? 1.0 : 0.0" % full)]}
    heart = {"type": "button", "action": "rate", "label": "Love", "when": "love", "style": {"width": 18, "height": 15},
             "children": [{"type": "path", "viewBox": [24, 24], "fill": "=rating == 10 ? %s : skin.alpha(%s, 0.25)" % (col["normal"], col["normal"]),
                           "d": "M12 21.4L10.6 20.1C5.4 15.4 2 12.3 2 8.5C2 5.4 4.4 3 7.5 3C9.2 3 10.9 3.8 12 5.1C13.1 3.8 14.8 3 16.5 3C19.6 3 22 5.4 22 8.5C22 12.3 18.6 15.4 13.4 20.1L12 21.4Z",
                           "style": {"position": "absolute", "left": 3, "top": 2, "width": 11, "height": 11}}]}
    rate = {"type": "box", "style": {"flexDirection": "row", "height": 15, "marginLeft": -2},
            "children": [heart] + [{"type": "box", "when": "stars", "style": {"flexDirection": "row"}, "children": [star(i) for i in range(1, 6)]}]}
    title = line("{title}", col["current"], 11, 15)
    names = [line("{artist}", col["normal"], 9.5, 13), line("{albumYear}", col["normal"], 9.5, 13)]
    art = lambda side: {"type": "art", "fit": "contain", "style": {"position": "absolute", "left": side, "right": side,
                                                                   "top": ART_PAD, "bottom": ART_PAD}}
    # Upright? cover over the big display over the names. Squarer? hide the display. Wider than tall? show them side by side.
    tall = {"type": "box", "when": "=height > 1.15 * width", "style": {"flex": 1, "gap": 5}, "children": [
        {"type": "box", "style": {"flex": 1, "minHeight": 0}, "children": [art("%s%%" % ART_SIDE)]},
        vis({"width": "100%", "aspectRatio": 4.75, "flexShrink": 0}, when="=height > 1.62 * width"),
        {"type": "box", "style": {"flexDirection": "row", "paddingHorizontal": 4, "flexShrink": 0}, "children": [
            {"type": "box", "style": {"flex": 1, "minWidth": 0}, "children": [title] + names},
            {"type": "box", "style": {"flexShrink": 0, "marginLeft": 8}, "children": [rate]}]},
    ]}
    flat = {"type": "box", "when": "=height <= 1.15 * width", "style": {"flex": 1, "flexDirection": "row", "gap": 8}, "children": [
        {"type": "box", "style": {"height": "100%", "aspectRatio": 1, "maxWidth": "58%", "flexShrink": 0}, "children": [art(ART_PAD)]},
        {"type": "box", "style": {"flex": 1, "minWidth": 0, "justifyContent": "center"}, "children": [title] + names + [
            {"type": "box", "style": {"marginTop": 3}, "children": [rate]}]},
    ]}
    cover_window = {"type": "box", "style": {"flex": 1, "minHeight": 0}, "children": [
        {"type": "shader", "shader": "frame", "images": {"sheet": "pictures/cover.png"}, "style": FILL,
         "uniforms": dict({k: num(v) for k, v in gc.items()}, handle=-1)},
        {"type": "box", "fill": col["normalbg"], "clip": True, "style": {"flex": 1, "minHeight": 0, "marginLeft": gc["sl"],
         "marginRight": gc["sr"], "marginTop": gc["ft"], "marginBottom": gc["fb"], "paddingVertical": 4}, "children": [tall, flat]},
    ]}

    # ---- the playlist
    def rows(start, when):
        def label(text, w):
            return {"type": "text", "text": text, "when": w, "size": 9.5, "lines": 1, "color": col["normal"],
                    "current": {"color": col["current"]}, "style": {"flex": 1, "minWidth": 0}}
        return {"type": "repeat", "of": "queue", "from": start, "when": when, "item": {
            "type": "button", "action": "play", "style": {"flexDirection": "row", "alignItems": "center", "height": 16, "paddingHorizontal": 4, "gap": 6},
            "children": [
                {"type": "box", "fill": col["selectedbg"], "opacity": "=item.current ? 1.0 : item.hovered ? 0.5 : 0.0", "style": FILL},
                label("{=queuePosition + item.rel}. {item.artist} - {item.title}", "=queuePosition > 0"),
                label("{item.artist} - {item.title}", "=queuePosition == 0"),
                {"type": "text", "text": "{item.duration}", "size": 9.5, "lines": 1, "align": "right", "color": col["normal"],
                 "current": {"color": col["current"]}, "style": {"flexShrink": 0}}]}}

    fp = Pane(275, 38)
    foot = lambda side, kids: {"type": "box", "style": {"position": "absolute", side: 0, "bottom": 0, "width": "100%", "maxWidth": 275,
                                                        "aspectRatio": round(275 / 38, 5)}, "children": kids}
    g3 = (2, 4)
    foot_left = foot("left", [
        key(fp, 11, 8, 25, 18, "dj", "Add: Guest DJ", when="!tv"),
        key(fp, 40, 8, 25, 18, "menu", "Track menu", when="!tv"),
        key(fp, 69, 8, 25, 18, "showAlbum", "Go to album", when="!tv"),
        key(fp, 98, 8, 25, 18, "menu", "Menu", when="!tv")])
    foot_right = foot("right", [
        words(fp.at(132, 10, 90, 6), "foot", 18), words(fp.at(191, 23, 30, 6), "mini", 6),
        key(fp, 131, 22, 9, 9, "prev", "Previous", None, g3, when="!tv"),
        dict(tap(fp, 140, 22, 9, 9, "miniPlay", "Play", grow=g3), when="!tv"),
        key(fp, 149, 22, 10, 9, "toggle", "Pause", None, g3, when="!tv"),
        dict(tap(fp, 159, 22, 9, 9, "miniStop", "Stop", grow=g3), when="!tv"),
        key(fp, 168, 22, 9, 9, "next", "Next", None, g3, when="!tv"),
        key(fp, 177, 22, 10, 9, "cast", "Play on", None, g3, when="!tv"),
        key(fp, 229, 8, 25, 18, "menu", "Player menu", when="!tv")])
    list_window = {"type": "box", "style": {"width": "100%", "maxWidth": 275, "alignSelf": "center"},
                   "styleBeside": {"flex": 1, "maxWidth": 100000}, "children": [
        {"type": "shader", "shader": "frame", "images": {"sheet": "pictures/playlist.png"}, "style": FILL,
         "uniforms": dict({k: num(v) for k, v in gl.items()}, handle="=queueAtRow")},
        {"type": "box", "fill": col["normalbg"], "style": {"marginLeft": gl["sl"], "marginRight": gl["sr"], "marginTop": gl["ft"],
         "marginBottom": gl["fb"], "minHeight": 116}, "styleBeside": {"flex": 1, "minHeight": 0}, "children": [
            {"type": "box", "scrolls": True, "follow": "current", "followAlign": "nearest", "style": {"paddingVertical": 2},
             "styleBeside": {"flex": 1}, "children": [rows("start", "=queueAt > 0"), rows(-3, "=queueAt == 0")]}]},
        foot_left, foot_right,
    ]}

    return {
        "format": 0, "name": name, "author": author,
        "program": program(), "shaders": SHADERS,
        # 1 skin pixel = 1 point of a 275-point-wide player. Grow the whole thing from that.
        "scale": {"reference": 275, "max": 8, "below": 150, "min": 0.75},
        "queueAt": "=width > 1.2 * height ? right : below", "queueWidth": "50%",
        "settings": [{"key": "backdrop", "type": "enum", "label": "Behind the windows", "default": 0,
                      "options": [{"value": 0, "label": "Skin colour"}, {"value": 1, "label": "Blurred cover"}]}],
        "root": {"type": "box", "fill": dark, "bleed": True, "safe": "both", "style": {"flex": 1}, "children": [
            {"type": "art", "when": "=backdrop > 0.5", "blur": 24, "opacity": 0.5, "bleed": True,
             "style": {"position": "absolute", "left": -30, "right": -30, "top": -30, "bottom": -30}},
            {"type": "box", "style": {"flex": 1, "width": "100%", "maxWidth": 275, "alignSelf": "center"},
             "children": [main_window, cover_window]}]},
        "landscape": "root",
        "below": {"type": "box", "style": {"paddingTop": 6, "paddingBottom": 24}, "styleBeside": {"flex": 1, "paddingTop": 0, "paddingBottom": 0}, "children": [
            {"type": "box", "when": "=queueAt == 0", "fill": dark, "bleed": True, "style": FILL},
            list_window]},
    }

# ------------------------------------------------------------------ putting it together

def convert(src, out, name=None, author=None, base=None, folder=False):
    sk = Skin(src, Skin(base) if base else None)
    name = name or os.path.splitext(os.path.basename(src))[0]
    atlas, at = sprite_atlas(sk)
    plate = main_plate(sk, atlas, at)
    listf, gl = list_frame(sk)
    coverf, gc = cover_frame(sk)
    r, g, b = plate.convert("RGB").crop((60, 100, 250, 112)).resize((1, 1), Image.BOX).getpixel((0, 0))
    dark = "#%02x%02x%02x" % tuple(int(v * 0.4) for v in (r, g, b))
    # Window colour based on its middle value (so keys' outlines don't tint it)
    body = "#%02x%02x%02x" % tuple(sorted(c)[len(c) // 2] for c in zip(*(plate.convert("RGB").getpixel((x, y)) for y in range(84, 112) for x in range(16, 260))))
    pics = {"main": plate, "sprites": atlas, "font": font_atlas(sk.sheet("text")), "playlist": listf, "cover": coverf,
            "viscolor": vis_colours(sk)}
    tree = build_tree(sk, at, gl, gc, list_colours(sk), dark, body, name, author or {"name": "Unknown"})
    files = {"skin.json": json.dumps(tree, indent=1, ensure_ascii=False).encode()}
    for n, im in pics.items():
        buf = io.BytesIO(); im.save(buf, "PNG"); files["pictures/%s.png" % n] = buf.getvalue()
    buf = io.BytesIO(); plate.resize((1100, 464), Image.NEAREST).save(buf, "PNG"); files["preview.png"] = buf.getvalue()
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items(): z.writestr(n, d)
    if folder:
        root = os.path.splitext(out)[0]
        if root == out: root += "-folder"
        for n, d in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, n)) or ".", exist_ok=True)
            with open(os.path.join(root, n), "wb") as f: f.write(d)
    if sk.borrowed: print("  borrowed from the base skin:", ", ".join(sorted(set(sk.borrowed))))
    print("wrote %s (%d KB)" % (out, os.path.getsize(out) // 1024))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("skin"); ap.add_argument("-o", "--out"); ap.add_argument("--name"); ap.add_argument("--author")
    ap.add_argument("--base"); ap.add_argument("--folder", action="store_true")
    a = ap.parse_args()
    try:
        convert(a.skin, a.out or os.path.splitext(os.path.basename(a.skin))[0] + ".plexampskin", a.name,
                {"name": a.author, "role": "original skin"} if a.author else None, a.base, a.folder)
    except zipfile.BadZipFile:
        sys.exit("%s isn't a zip file, so it can't be read as a skin" % " or ".join(p for p in (a.skin, a.base) if p and not zipfile.is_zipfile(p)))
    except OSError as e:
        sys.exit(str(e))
