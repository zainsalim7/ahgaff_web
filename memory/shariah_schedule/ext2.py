import fitz, hashlib, json, collections, re
d = fitz.open('/tmp/sched.pdf')
GL = json.load(open('/tmp/glyphs.json'))
GT = {0: '', 1: '/', 2: '(', 3: '3', 4: '6', 5: '2', 6: '5', 7: ')', 8: '1', 9: '7', 10: '8', 11: '9', 12: '3', 13: '6', 14: '2', 15: '5', 16: '4', 17: '1', 18: '4', 19: ')', 20: '—',
      21: '12', 22: '11', 23: '10', 24: '15', 25: '16', 26: '13', 27: '14', 28: '302', 29: '307', 30: '301', 31: '305', 32: '303', 33: '306', 34: '102', 35: '107', 36: '101',
      37: '105', 38: '106', 39: '103', 40: '304', 41: '104', 42: 'شيخ'}
cache = {}
def tok(im):
    if im not in cache:
        sm = fitz.Pixmap(d, im[1]) if im[1] else fitz.Pixmap(d, im[0])
        k = hashlib.md5(sm.samples).hexdigest()[:10]
        cache[im] = ('g', GT[GL[k]['n']]) if k in GL else ('b', k)
    return cache[im]
COLS = [(625, 748), (503, 625), (380, 503), (257, 380), (135, 257), (12, 135)]
pages = []; bases = {}
for pi, p in enumerate(d):
    parts = []
    names = {im[7]: (im[0], im[1]) for im in p.get_images(full=True)}
    src = p.read_contents().decode('latin1')
    for m in re.finditer(r'([\d.]+) [\d.-]+ [\d.-]+ (-?[\d.]+) ([\d.-]+) ([\d.-]+) cm\s*/(\w+) Do', src):
        w, hh, e, f_, nm = float(m[1]), abs(float(m[2])), float(m[3]), float(m[4]), m[5]
        class R: pass
        r = R(); r.x0, r.x1, r.y0, r.y1 = e * .75, (e + w) * .75, (f_ - hh) * .75, f_ * .75
        if r.y0 > 108 and r.x1 < 750:
            t = tok(names[nm]); parts.append((round(r.y0), round(r.x0), round(r.x1), round(r.y1), t))
            if t[0] == 'b' and t[1] not in bases: bases[t[1]] = {'ex': (pi, round(r.x0), round(r.y0), round(r.x1), round(r.y1)), 'off': (round(r.y0) - 110) % 76, 'n': 0}
            if t[0] == 'b': bases[t[1]]['n'] += 1
    lines = []
    for y0, x0, x1, y1, t in sorted(parts, key=lambda t: (t[0], t[1])):
        for l in lines:
            if l['y0'] == y0 and x0 <= l['x1'] + 3:
                l['x1'] = max(l['x1'], x1); l['p'].append((x0, t)); break
        else:
            lines.append({'y0': y0, 'x0': x0, 'x1': x1, 'y1': y1, 'p': [(x0, t)]})
    for l in lines:
        cx = (l['x0'] + l['x1']) / 2
        l['day'] = (l['y0'] - 110) // 76; l['off'] = (l['y0'] - 110) % 76
        l['col'] = min(range(6), key=lambda i: abs(cx - (COLS[i][0] + COLS[i][1]) / 2))
    pages.append(lines)
json.dump(pages, open('/tmp/lines2.json', 'w'), ensure_ascii=False); json.dump(bases, open('/tmp/bases.json', 'w'))
print(sum(len(x) for x in pages), len(bases), collections.Counter('c' if b['off'] < 12 else 'r' if b['off'] > 50 else 'm' for b in bases.values()))
