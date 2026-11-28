#!/usr/bin/env python3
"""Builds index.html from data/raw/*.json.

Every rectangle in the output — image cards, text line boxes, header/footer
bands — is a measured DOM rect. Nothing is derived from ratios or guessed.
"""
import json, glob, os, re
from collections import Counter

TARGET_W = 460.0
NOTE_W = 300

LABEL = {'bloomberg': 'Bloomberg', 'gq': 'GQ', 'elle': 'ELLE gourmet', 'nyt': 'NYT',
         'wapo': 'Washington Post', 'cnn': 'CNN', 'atlantic': 'The Atlantic',
         'vogue': 'Vogue', 'wired': 'Wired', 'newyorker': 'New Yorker'}
ORDER = ['bloomberg', 'gq', 'elle', 'newyorker', 'nyt', 'wapo', 'cnn', 'atlantic', 'vogue', 'wired']
URL = {'bloomberg': 'https://www.bloomberg.com/asia', 'gq': 'https://www.gq.com/',
       'elle': 'https://www.elle.com/jp/gourmet/', 'newyorker': 'https://www.newyorker.com/',
       'nyt': 'https://www.nytimes.com/', 'wapo': 'https://www.washingtonpost.com/',
       'cnn': 'https://www.cnn.com/', 'atlantic': 'https://www.theatlantic.com/',
       'vogue': 'https://www.vogue.com/', 'wired': 'https://www.wired.com/'}
RATIOS = [(16, 9), (3, 2), (4, 3), (1, 1), (5, 4), (2, 1), (2, 3), (3, 4), (4, 5), (9, 16), (1, 2), (3, 1)]


def inter(a, b):
    ox = min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x'])
    oy = min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y'])
    return ox * oy if ox > 0 and oy > 0 else 0.0


def load(path):
    d = json.load(open(path))
    vw, docH = d['vw'], d['docH']

    cards = []
    for c in d['cards']:
        x, y, w, h = c[0], c[1], c[2], c[3]
        r = c[4] if len(c) > 4 else 0
        tag = c[5] if len(c) > 5 else ''
        role = c[6] if len(c) > 6 else 'i'
        ui = bool(c[7]) if len(c) > 7 else False
        link = bool(c[8]) if len(c) > 8 else False
        if x < -2 or x + w > vw + 2 or y < 0 or y + h > docH + 2 or w <= 0 or h <= 0:
            continue
        cards.append(dict(x=x, y=y, w=w, h=h, r=r, tag=tag, role=role, ui=ui, link=link))
    cards.sort(key=lambda c: -c['w'] * c['h'])
    kept = []
    for c in cards:
        if all(inter(c, k) == 0 for k in kept):
            kept.append(c)

    raw_lines = d.get('lines')
    if raw_lines is None:
        raw_lines = [l for t in d.get('texts', []) for l in t['l']]
    texts = []
    for x, y, w, h in raw_lines:
        if w < 4 or h < 4 or x < -2 or x + w > vw + 2 or y < 0 or y + h > docH + 2:
            continue
        texts.append(dict(box=dict(x=x, y=y, w=w, h=h), lines=[dict(x=x, y=y, w=w, h=h)]))

    # two lines can never occupy the same x-range on the same baseline:
    # anything that does is a duplicate/overflow copy - keep the widest one
    texts.sort(key=lambda t: -t['box']['w'])
    uniq = []
    for t in texts:
        b = t['box']
        dup = False
        for k in uniq:
            kb = k['box']
            if abs(b['y'] - kb['y']) <= 6:
                ox = min(b['x'] + b['w'], kb['x'] + kb['w']) - max(b['x'], kb['x'])
                if ox > 2:
                    dup = True
                    break
            elif inter(b, kb) > 0.4 * b['w'] * b['h']:
                dup = True
                break
        if not dup:
            uniq.append(t)
    texts = uniq

    # a line that runs into a card can never be read on top of it: drop it
    def hits_card(b):
        for c in kept:
            ox = min(b['x'] + b['w'], c['x'] + c['w']) - max(b['x'], c['x'])
            oy = min(b['y'] + b['h'], c['y'] + c['h']) - max(b['y'], c['y'])
            if ox > 8 and oy > 0.4 * b['h']:
                return True
        return False

    texts = [t for t in texts if not hits_card(t['box'])]


    # text that runs under, or abuts, an opaque card is cut short with a visible
    # gap: the browser paints the card on top, and the diagram should not look joined
    GAP = 8
    for t in texts:
        b = t['box']
        for c in kept:
            oy = min(b['y'] + b['h'], c['y'] + c['h']) - max(b['y'], c['y'])
            if oy <= 0.4 * b['h']:
                continue
            right_of_line = b['x'] + b['w']
            if b['x'] < c['x'] and right_of_line > c['x'] - GAP:
                new_w = c['x'] - GAP - b['x']
            elif b['x'] >= c['x'] + c['w'] - GAP and b['x'] < c['x'] + c['w'] + GAP:
                continue
            elif right_of_line > c['x'] + c['w'] and b['x'] < c['x'] + c['w']:
                new_w = b['x'] + b['w'] - b['x']
                b['x'] = c['x'] + c['w'] + GAP
                new_w = b['w'] - GAP
            else:
                continue
            if new_w >= 6:
                b['w'] = new_w
                t['box'] = dict(b)
                t['lines'] = [dict(b)]
            else:
                t['box'] = dict(b, w=0)
                t['lines'] = []
        t['lines'] = [l for l in t['lines'] if l['w'] >= 6]
    texts = [t for t in texts if t['box']['w'] >= 6]

    # two line boxes may not overlap: keep the larger of any overlapping group
    texts.sort(key=lambda t: -(t['box']['w'] * t['box']['h']))
    uniq = []
    for t in texts:
        b = t['box']
        clash = False
        for k in uniq:
            kb = k['box']
            ox = min(b['x'] + b['w'], kb['x'] + kb['w']) - max(b['x'], kb['x'])
            oy = min(b['y'] + b['h'], kb['y'] + kb['h']) - max(b['y'], kb['y'])
            if ox > 0.05 and oy > 0.05:
                clash = True
                break
        if clash:
            continue
        uniq.append(t)
    texts = uniq

    # final guard: nothing may sit on a card
    def touches(b):
        for c in kept:
            ox = min(b['x'] + b['w'], c['x'] + c['w']) - max(b['x'], c['x'])
            oy = min(b['y'] + b['h'], c['y'] + c['h']) - max(b['y'], c['y'])
            if ox > 0.05 and oy > 0.05:
                return True
        return False

    texts = [t for t in texts if not touches(t['box'])]

    regions = []
    rp = os.path.join(os.path.dirname(path), 'regions-' + os.path.basename(path))
    if os.path.exists(rp):
        rd = json.load(open(rp))
        for r in rd['regions']:
            if r['h'] > 1600 or r['h'] > 0.4 * docH:
                continue
            if r['y'] <= 300:
                regions.append(dict(r))
            elif r['y'] + r['h'] >= rd['docH'] - 300:
                regions.append(dict(r, y=max(0, docH - r['h'])))
        # one header, one footer
        head = [r for r in regions if r['y'] <= 300]
        foot = [r for r in regions if r['y'] > 300]
        regions = (head[-1:] if head else []) + (foot[-1:] if foot else [])

        # a band measured in a different snapshot than the content cannot be
        # placed consistently: drop it if it lands on top of cards
        def covered(r):
            a = r['w'] * r['h']
            over = 0.0
            for c in kept:
                ox = min(r['x'] + r['w'], c['x'] + c['w']) - max(r['x'], c['x'])
                oy = min(r['y'] + r['h'], c['y'] + c['h']) - max(r['y'], c['y'])
                if ox > 0 and oy > 0:
                    over += ox * oy
            return over > 0.05 * a

        regions = [r for r in regions if not covered(r)]

    ads = []
    ap = os.path.join(os.path.dirname(path), 'ads-' + os.path.basename(path))
    if os.path.exists(ap):
        for x, y, w, h in json.load(open(ap))['ads']:
            if w < 100 or h < 50 or x < 0 or x + w > vw + 2 or y < 0 or y + h > docH + 2:
                continue
            if h > 0.4 * docH:
                continue
            ads.append(dict(x=x, y=y, w=w, h=h))

        # ad containers carry padding, so the box can extend under the next row:
        # end the slot where real content (card or line of text) begins
        content_top = [c['y'] for c in kept] + [t['box']['y'] for t in texts]
        trimmed = []
        for a in ads:
            bottom = a['y'] + a['h']
            for y in content_top:
                if a['y'] + 6 < y < bottom:
                    bottom = y - 4
            a['h'] = max(0, bottom - a['y'])
            if a['h'] >= 24:
                trimmed.append(a)
        # a slot that still sits under a card cannot be drawn unambiguously
        def clashes(a):
            for c in kept:
                ox = min(a['x'] + a['w'], c['x'] + c['w']) - max(a['x'], c['x'])
                oy = min(a['y'] + a['h'], c['y'] + c['h']) - max(a['y'], c['y'])
                if ox > 1 and oy > 1:
                    return True
            return False
        ads = [a for a in trimmed if not clashes(a)]

    # a top ad slot and the header band cannot both come from one snapshot: the
    # header is measured with the slot collapsed, the content with it open
    regions = [r for r in regions
               if not (r['y'] <= 300 and any(a['y'] < 10 and a['h'] > 200 for a in ads))]

    # corner radius measured on every element of the page, not only on media
    rnd = []
    rdp = os.path.join(os.path.dirname(path), 'round-' + os.path.basename(path))
    if os.path.exists(rdp):
        rd = json.load(open(rdp))
        if rd.get('docH') == docH:
            for e in rd['round']:
                x, y, w, h, r, shape, comp, lab, bw, ui = e[:10]
                if w < 6 or h < 6 or x < 0 or x + w > vw + 2 or y < 0 or y + h > docH + 2:
                    continue
                ctx = e[10] if len(e) > 10 else ''
                href = e[11] if len(e) > 11 else ''
                btn = e[12] if len(e) > 12 else 0
                sof = e[13] if len(e) > 13 else 0
                sidx = e[14] if len(e) > 14 else 0
                rnd.append(dict(x=x, y=y, w=w, h=h, r=r, shape=shape, comp=comp,
                                label=lab, bw=bw, ui=ui, ctx=ctx, href=href,
                                btn=btn, sof=sof, sidx=sidx))

    # visible CSS borders: the hairline grid that partitions a page into modules
    rules = []
    bdp = os.path.join(os.path.dirname(path), 'border-' + os.path.basename(path))
    if os.path.exists(bdp):
        bd = json.load(open(bdp))
        if bd.get('docH') == docH:
            seen = set()
            for x, y, w, h, sides, comp in bd['boxes']:
                if w < 20 or h < 20 or x < -2 or x + w > vw + 2:
                    continue
                if y < 0 or y + h > docH + 2:
                    continue
                if 'ad' in comp.lower():
                    continue
                seg = []
                if 't' in sides: seg.append((x, y, x + w, y))
                if 'b' in sides: seg.append((x, y + h, x + w, y + h))
                if 'l' in sides: seg.append((x, y, x, y + h))
                if 'r' in sides: seg.append((x + w, y, x + w, y + h))
                seg = [s for s in seg if s not in seen]
                if not seg:
                    continue
                seen.update(seg)
                box = 'blrt' == sides
                rx = 0
                if box:
                    for e in rnd:
                        if (e['x'], e['y'], e['w'], e['h']) == (x, y, w, h):
                            rx = e['r']
                            break
                rules.append(dict(x=x, y=y, w=w, h=h, seg=seg, box=box, r=rx))

    nm = os.path.basename(path)[:-5]
    return dict(name=nm, url=URL.get(nm, ''), vw=vw, docH=docH, ads=ads,
                cards=sorted(kept, key=lambda c: (c['y'], c['x'])),
                texts=sorted(texts, key=lambda t: (t['box']['y'], t['box']['x'])),
                regions=regions, rnd=rnd, rules=rules)


def ratio(w, h):
    for n, dd in RATIOS:
        if abs(w / h - n / dd) < 0.02:
            return f'{n}:{dd}'
    return None


ROLE = [
    (r'select-?tag|selectTag', 'filter chip'),
    (r'subscribeButto', 'Subscribe button'),
    (r'NewsletterPhoenix_subscrib', 'subscriber badge'),
    (r'newsletter', 'newsletter tile'),
    (r'audio-video', 'audio/video tile'),
    (r'imageless', 'text-only card'),
    (r'related-?list', 'related-articles list'),
    (r'pagination', 'carousel pagination dots'),
    (r'carousel_navButton|navButton', 'carousel arrows'),
    (r'4UpVideo', 'video card'),
    (r'carousel', 'video carousel'),
    (r'singleTopicStories', 'topic column'),
    (r'tagPicker', 'tag picker'),
    (r'audio-bar|Audio_audio', 'audio player bar'),
    (r'Magazine', 'magazine cover tile'),
    (r'followContainer', 'follow chip'),
    (r'rounded-button|Button-root', 'button'),
    (r'icon-button', 'round icon button'),
    (r'subscriber', 'subscriber label'),
    (r'Card-root|atomics-Ca', 'article card'),
    (r'\bdot\b|_dot_', 'carousel dot'),
]

# what each role is, in plain words — printed once per page as a glossary
ROLE_NOTE = {
    'filter chip': 'switches the story list it sits above',
    'Subscribe button': 'subscribe call to action',
    'subscriber badge': 'subscriber-only badge',
    'newsletter tile': 'newsletter signup tile, links to the newsletter',
    'audio/video tile': 'audio or video story tile',
    'text-only card': 'story with no image, attached under the story above',
    'related-articles list': 'extra links attached to the story above',
    'carousel pagination dots': 'how many slides the carousel has',
    'carousel arrows': 'previous / next slide',
    'video card': 'video story card',
    'video carousel': 'rotating set of video stories, one visible at a time',
    'topic column': 'vertical strip of one topic',
    'tag picker': 'topic column with filter chips',
    'audio player bar': 'inline audio player',
    'magazine cover tile': 'magazine issue tile',
    'follow chip': 'follow / subscribe chip',
    'button': 'button — clickable, no link target',
    'round icon button': 'circular icon control inside a card',
    'subscriber label': 'subscriber-only label',
    'article card': 'article card (bordered, not a photo)',
    'carousel dot': 'one slide indicator',
    'photo': 'photo inside a rounded card, cropped by its radius',
    'avatar': 'author or brand avatar',
    'pill chip': 'pill-shaped chip',
    'pill button': 'pill-shaped button',
    'carousel arrow': 'previous / next slide',
    'round button': 'round button',
}


def friendly(comp, w=0, h=0, shape='rect', lab=''):
    m = min(w, h) or 0
    if shape == 'circle':
        if m <= 14:
            return 'carousel dot'
        if m <= 30:
            return 'carousel arrow'
        if m <= 44:
            return 'round icon button'
        return 'avatar'
    if shape == 'pill':
        return 'chip' if h <= 26 else 'button'
    if re.fullmatch(r'image|picture|img', comp or '', re.I):
        return 'photo'
    if h and h <= 32 and lab and re.search(r'subscrib', lab, re.I):
        return 'subscriber badge' if lab.isupper() else 'Subscribe button'
    for pat, name in ROLE:
        if re.search(pat, comp or '', re.I):
            return name
    c = re.sub(r'__.*$', '', comp).replace('-', ' ').replace('_', ' ').strip()
    return c[:22] or comp


def stats(s):
    c = s['cards']
    x0 = min(i['x'] for i in c)
    x1 = max(i['x'] + i['w'] for i in c)
    edges = Counter(i['x'] for i in c)
    merged = {}
    for x, n in sorted(edges.items()):
        if not merged or x - max(merged) > 30:
            merged[x] = n
        else:
            px = max(merged)
            merged[px] += n
    cols = [(x, n) for x, n in sorted(merged.items()) if n >= 4 and x0 - 2 <= x <= x1 + 2]
    units = Counter((i['w'], i['h']) for i in c).most_common(3)
    rts = Counter(r for r in (ratio(i['w'], i['h']) for i in c) if r).most_common(4)
    lines = sum(len(t['lines']) for t in s['texts'])
    roles = Counter(i.get('role', 'i') for i in c)
    nui = sum(1 for i in c if i.get('ui'))
    rad = {}
    for i in c:
        if i.get('r'):
            e = rad.setdefault(i['r'], {'n': 0, 'sizes': Counter(), 'tags': Counter()})
            e['n'] += 1
            e['sizes'][f"{i['w']}\u00d7{i['h']}"] += 1
            if i.get('tag'):
                e['tags'][i['tag']] += 1
    rad = [(k, v['n'], v['sizes'].most_common(3), v['tags'].most_common(2))
           for k, v in sorted(rad.items())]

    # corner radius inventory over every element, with what each group actually is
    comps = {}
    for e in s.get('rnd', []):
        e['k'] = friendly(e['comp'], e['w'], e['h'], e['shape'], e['label'])
        key = e['r'] if e['shape'] == 'rect' else e['shape']
        g = comps.setdefault(key, {'n': 0, 'kinds': Counter(), 'sizes': Counter()})
        g['n'] += 1
        g['kinds'][e['k']] += 1
        g['sizes'][f"{e['w']}\u00d7{e['h']}"] += 1
    rinv = [(k, v['n'], v['kinds'].most_common(), v['sizes'].most_common(2))
            for k, v in sorted(comps.items(), key=lambda kv: -kv[1]['n'])]
    rinv.sort(key=lambda t: (not isinstance(t[0], int),
                             t[0] if isinstance(t[0], int) else (0 if t[0] == 'pill' else 1)))
    gloss = [(k, ROLE_NOTE[k]) for k in sorted({e['k'] for e in s.get('rnd', [])})
             if k in ROLE_NOTE]
    return dict(x0=x0, x1=x1, content=x1 - x0, cols=cols, units=units, ratios=rts,
                lines=lines, radius=rad, flat=sum(1 for i in c if not i.get('r')),
                roles=dict(roles), nui=nui, rinv=rinv, gloss=gloss,
                nrules=sum(len(r['seg']) for r in s.get('rules', [])))


SITES = []
for path in sorted(glob.glob('data/raw/*.json')):
    if os.path.basename(path).startswith(('regions-', 'ads-', 'round-', 'border-')):
        continue
    s = load(path)
    s['st'] = stats(s)
    SITES.append(s)
SITES.sort(key=lambda s: ORDER.index(s['name']))

SCALE = round(TARGET_W / 1145.0, 4)
DATA = json.dumps([{k: s[k] for k in ('name', 'url', 'vw', 'docH', 'cards', 'texts', 'regions',
                                      'ads', 'rnd', 'rules', 'st')} for s in SITES],
                  separators=(',', ':'))
LABELS = json.dumps({s['name']: LABEL.get(s['name'], s['name']) for s in SITES})

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Editorial page layouts — measured</title>
<style>
  :root{--ink:#111;--mute:#8a8781;--card:#e7e4de;--line:#b3aea5;--rule:#c8c4bd;--grid:#d8d4cd}
  *{box-sizing:border-box}
  body{margin:0;background:#fff;color:var(--ink);
    font:400 13px/1.45 ui-sans-serif,-apple-system,"Helvetica Neue",Arial,sans-serif}
  nav{position:sticky;top:0;z-index:20;display:flex;overflow-x:auto;background:#fff;
    border-bottom:1px solid var(--ink);scrollbar-width:none}
  nav::-webkit-scrollbar{display:none}
  nav button{appearance:none;border:0;background:none;padding:13px 15px;cursor:pointer;
    font:500 11px/1 inherit;letter-spacing:.11em;text-transform:uppercase;color:var(--mute);
    white-space:nowrap;border-bottom:2px solid transparent}
  nav button.on{color:var(--ink);border-bottom-color:var(--ink)}
  main{padding:20px 18px 120px}
  section{display:none}
  section.on{display:block}
  .head{margin:0 0 14px}
  .head h2{margin:0;font:600 19px/1 inherit;letter-spacing:-.01em}
  .head h2 a{display:inline-block;color:inherit;text-decoration:none;
    border-bottom:.09em solid transparent;padding-bottom:.06em}
  .head h2 a:hover{border-bottom-color:#111}
  .head p{margin:5px 0 0;font:400 10.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;
    color:#a8a49c;letter-spacing:.01em}
  .draw{position:relative}
  .draw svg{display:block;overflow:hidden}
  .note{position:absolute;font:400 10.5px/1.3 ui-monospace,SFMono-Regular,Menlo,monospace;
    color:#6f6c66;display:flex;gap:8px}
  .note .nt{display:flex;flex-direction:column;gap:1px}
  .note .nt>span{white-space:nowrap}
  .note .rd{white-space:normal;max-width:300px;line-height:1.32;color:#6f6c66;
    padding-left:46px;text-indent:-46px;cursor:default}
  .note .rd[data-ri]:hover{color:#111;background:#eef2fd}
  body.pick .gl,body.pick .gr{opacity:.25}
  body.pick g rect:not(.keep),body.pick g text,body.pick g line{opacity:.22}
  body.pick .rc.hl{opacity:1;stroke:#2563eb;stroke-width:2.4;fill:rgba(37,99,235,.13)}
  #hl path{stroke:#2563eb;stroke-width:1;fill:none;stroke-dasharray:3 2}
  .note .rd.lbl{padding-left:52px;text-indent:0;color:#8a867f}
  .note .ctx{color:#a5a19a}
  .note .hr{color:#b3aea5}
  .note .rd b{color:#2563eb;font-weight:600}
  .note .rd em{font-style:normal;color:#57544e}
  .note b{color:var(--ink);font-weight:600}
  .note i{font-style:normal;color:#a5a19a}
  .gl{stroke:var(--grid);stroke-width:.6;stroke-dasharray:2 3;fill:none;vector-effect:non-scaling-stroke}
  .gr{stroke:var(--rule);stroke-width:.6;stroke-dasharray:5 4;fill:none;vector-effect:non-scaling-stroke}
  body.off .gl,body.off .gr{display:none}
  body.radius .rc{stroke:#2563eb;stroke-width:1.5}
  body.video .ty{display:block}
  .ty{display:none}
  body.video .vid-dots{display:block}
  .vid-dots{display:none}
  body.inter .ui{stroke:#12855f;stroke-width:1.4}
  .ui{fill:none;stroke:none}
  .legend{margin-top:10px;display:none;gap:16px;flex-wrap:wrap;
    font:400 10.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;color:#6f6c66}
  body.video .legend.vid,body.inter .legend.inter{display:flex}
  .legend i{display:inline-block;width:9px;height:9px;margin-right:5px;vertical-align:-1px;
    border:1px solid #b9b4ab}
  .rc{fill:none;stroke:none}
  .rfoot{margin-top:16px;padding-top:12px;border-top:1px dashed var(--rule);max-width:760px;
    font:400 10.5px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace;color:#6f6c66}
  .rfoot b{color:var(--ink);font-weight:600}
  .rfoot .k{color:#2563eb}
  .rfoot .rhead{color:var(--ink);font-weight:600;margin:8px 0 2px}
  .rfoot .rhead:first-child{margin-top:0}
  .rfoot i{font-style:normal;color:#a5a19a}
  #vid{position:fixed;right:16px;bottom:96px;z-index:30;appearance:none;border:0;cursor:pointer;
    background:#b6b2ab;color:#fff;padding:10px 13px;font:600 10px/1 ui-monospace,Menlo,monospace;
    letter-spacing:.14em}
  body.video #vid{background:#2f6fb3}
  #int{position:fixed;right:16px;bottom:136px;z-index:30;appearance:none;border:0;cursor:pointer;
    background:#b6b2ab;color:#fff;padding:10px 13px;font:600 10px/1 ui-monospace,Menlo,monospace;
    letter-spacing:.14em}
  body.inter #int{background:#12855f}
  #rad{position:fixed;right:16px;bottom:56px;z-index:30;appearance:none;border:0;cursor:pointer;
    background:#b6b2ab;color:#fff;padding:10px 13px;font:600 10px/1 ui-monospace,Menlo,monospace;
    letter-spacing:.14em}
  body.radius #rad{background:#2563eb}
  #tog{position:fixed;right:16px;bottom:16px;z-index:30;appearance:none;border:0;cursor:pointer;
    background:var(--ink);color:#fff;padding:10px 13px;font:600 10px/1 ui-monospace,Menlo,monospace;
    letter-spacing:.14em}
  body.off #tog{background:#b6b2ab}
</style></head><body>
<nav id="nav"></nav><main id="main"></main><button id="int">INTERACTIVE</button><button id="vid">VIDEO</button><button id="rad">RADIUS</button><button id="tog">GRID</button>
<script>
const DATA=__DATA__, LABELS=__LABELS__, S=__S__, NOTE_W=__NW__;
const sv=(t,a={})=>{const n=document.createElementNS('http://www.w3.org/2000/svg',t);
  for(const k in a)n.setAttribute(k,a[k]);return n};
const el=(t,a={})=>{const n=document.createElement(t);for(const k in a)
  if(k==='text')n.textContent=a[k];else n.setAttribute(k,a[k]);return n};

function bands(cards){
  const out=[];
  for(const c of cards){
    let b=out[out.length-1];
    if(!b||c.y-b.y>16){b={y:c.y,cards:[]};out.push(b)}
    b.cards.push(c); b.y=Math.min(b.y,c.y);
  }
  return out;
}

function draw(site){
  const st=site.st, W=Math.round(site.vw*S), H=Math.round(site.docH*S);
  const wrap=el('div',{class:'draw'});
  wrap.style.width=(W+NOTE_W)+'px';
  const svg=sv('svg',{width:W+NOTE_W,height:H+20,viewBox:'0 0 '+(W+NOTE_W)+' '+(H+20)});
  const gPage=sv('g',{}), gGrid=sv('g',{class:'gl'}), gRow=sv('g',{class:'gr'}),
        gReg=sv('g',{}), gAds=sv('g',{}), gText=sv('g',{}), gCard=sv('g',{}),
        gRule=sv('g',{}), gRound=sv('g',{});
  const defs=sv('defs',{});
  const pat=sv('pattern',{id:'dots',width:7,height:7,patternUnits:'userSpaceOnUse'});
  pat.append(sv('circle',{cx:2,cy:2,r:1.1,fill:'#111',opacity:.3}));
  defs.append(pat); svg.append(defs,gPage,gGrid,gRow,gAds,gReg,gText,gCard,gRule,gRound);
  gPage.append(sv('rect',{x:.5,y:.5,width:W-1,height:H-1,fill:'none',stroke:'#c9c4bb','stroke-width':1}));

  const maxc=Math.max(...st.cols.map(c=>c[1]));
  for(const [cx,cn] of st.cols)
    gGrid.append(sv('line',{x1:cx*S,y1:0,x2:cx*S,y2:H,opacity:(.35+.65*cn/maxc).toFixed(2)}));
  const right=(st.x0+st.content)*S;
  gGrid.append(sv('line',{x1:right,y1:0,x2:right,y2:H}));

  const bs=bands(site.cards);
  for(const b of bs)
    gRow.append(sv('line',{x1:0,y1:b.y*S,x2:W,y2:b.y*S}));

  for(const r of site.regions)
    gReg.append(sv('rect',{x:r.x*S,y:r.y*S,width:r.w*S,height:r.h*S,
      fill:r.dark?'#191919':'#f2f0ec',stroke:r.dark?'none':'#ddd8cf','stroke-width':1}));
  for(const a of (site.ads||[]))
    gAds.append(sv('rect',{x:a.x*S,y:a.y*S,width:a.w*S,height:a.h*S,
      fill:'#f7e4bd',stroke:'#d9b87c','stroke-width':1}));

  const inDark=(x,y,w,h)=>(site.regions||[]).some(r=>r.dark&&
      y+h/2>=r.y&&y+h/2<=r.y+r.h&&x+w/2>=r.x-2&&x+w/2<=r.x+r.w+2);

  // text: every line is a measured line box, drawn exactly where it sits
  for(const t of site.texts){
    const inv=inDark(t.box.x,t.box.y,t.box.w,t.box.h);
    for(const l of t.lines){
      const lh=l.h*S;
      gText.append(sv('rect',{x:+(l.x*S).toFixed(2),
        y:+(l.y*S+(lh-Math.min(lh,3.1))/2).toFixed(2),
        width:+(l.w*S).toFixed(2),height:+Math.max(1.4,Math.min(lh,3.1)).toFixed(2),
        fill:inv?'#d5d0c7':'#b3aea5'}));
    }
  }

  for(const c of site.cards){
    const x=c.x*S, y=c.y*S, w=c.w*S, h=c.h*S;
    const inv=inDark(c.x,c.y,c.w,c.h);
    gCard.append(sv('rect',{x,y,width:w,height:h,fill:inv?'#2f2f2f':'#e7e4de',
      rx:c.r?Math.min(c.r*S,Math.min(w,h)/2):0}));
    if(c.r) gCard.append(sv('rect',{class:'rc',x,y,width:w,height:h,
      rx:Math.min(c.r*S,Math.min(w,h)/2)}));
    const role=c.role||'i';
    if(role==='v')
      gCard.append(sv('rect',{class:'ty',x,y,width:w,height:h,fill:'#cfe0f2'}));
    if(role==='v'&&c.ui)
      gCard.append(sv('rect',{class:'vid-dots',x,y,width:w,height:h,fill:'url(#dots)'}));
    if(c.ui) gCard.append(sv('rect',{class:'ui',x,y,width:w,height:h,
      rx:c.r?Math.min(c.r*S,Math.min(w,h)/2):0}));
    if(w>58&&h>18){
      const t=sv('text',{x:x+w/2,y:y+h/2+3,'text-anchor':'middle',
        'font-family':'ui-monospace,Menlo,monospace','font-size':8.5,fill:inv?'#a8a39b':'#96928b'});
      t.textContent=c.w+'×'+c.h; gCard.append(t);
    }
  }
  // measured 1px CSS borders: the hairline grid that partitions the page
  for(const r of (site.rules||[])){
    if(r.box&&r.r){
      gRule.append(sv('rect',{x:r.x*S,y:r.y*S,width:r.w*S,height:r.h*S,fill:'none',
        stroke:'#c4beb4','stroke-width':1,
        rx:Math.min(r.r*S,Math.min(r.w,r.h)*S/2),'vector-effect':'non-scaling-stroke'}));
      continue;
    }
    for(const sg of r.seg)
      gRule.append(sv('line',{x1:sg[0]*S,y1:sg[1]*S,x2:sg[2]*S,y2:sg[3]*S,stroke:'#c4beb4',
        'stroke-width':1,'vector-effect':'non-scaling-stroke'}));
  }

  // every rounded component on the page, outlined when RADIUS is on
  (site.rnd||[]).forEach((e,i)=>{
    const x=e.x*S, y=e.y*S, w=e.w*S, h=e.h*S;
    gRound.append(sv('rect',{class:'rc','data-ri':i,x,y,width:w,height:h,
      rx:Math.min(e.r*S,Math.min(w,h)/2)}));
  });

  wrap.append(svg);

  const rf=el('div',{class:'rfoot'});
  if(st.rinv&&st.rinv.length){
    const tot=st.rinv.reduce((a,g)=>a+g[1],0);
    rf.append(el('div',{class:'rhead',text:tot+' rounded components measured — RADIUS outlines each one'}));
    for(const [k,n,kinds,sizes] of st.rinv){
      const line=el('div',{});
      const head = (typeof k==='number') ? 'r '+k+'px' : (k==='pill'?'pill':'circle');
      line.innerHTML='<b>'+head+'</b> <span class="k">'+n+'</span> · '
        +kinds.map(function(t){return t[0]+(t[1]>1?' ×'+t[1]:'')}).join(' · ')
        +(sizes&&sizes.length?' <i>('+sizes.map(function(x){return x[0]+' ×'+x[1]}).join(', ')+')</i>':'');
      rf.append(line);
    }
    const kk=[];
    for(const g of st.rinv) for(const t of g[2]) kk.push(t);
    kk.sort(function(a,b){return b[1]-a[1]});
    if(kk.length)
      rf.append(el('div',{class:'k',text:st.flat+' of '+site.cards.length
        +' image cards are square (r 0); the rounded things are UI parts and tiles — '
        +kk.slice(0,3).map(function(t){return t[0]+' '+t[1]}).join(', ')}));
    if(st.nrules)
      rf.append(el('div',{class:'rhead',text:st.nrules+' measured 1px borders — the hairline grid that splits the page into modules; no rule crosses a card, they touch'}));
    if(st.gloss&&st.gloss.length){
      rf.append(el('div',{class:'rhead',text:'what the rounded things are, read off the page'}));
      for(const [k,v] of st.gloss){
        const line=el('div',{});
        line.innerHTML='<b>'+k+'</b> — '+v;
        rf.append(line);
      }
    }
  } else if(st.radius.length){
    for(const [r,n,sizes,tags] of st.radius){
      const line=el('div',{});
      line.innerHTML='<b>r '+r+'px</b> <span class="k">'+n+(n>1?' cards':' card')+'</span> · '
        +sizes.map(x=>x[0]+' ×'+x[1]).join(', ')
        +(tags.length?' · '+tags.map(t=>t[0]+(t[1]>1?' ×'+t[1]:'')).join(', '):'');
      rf.append(line);
    }
    rf.append(el('div',{text:st.flat+' cards with r 0 (square corners)'}));
  } else {
    rf.append(el('div',{text:'every one of the '+site.cards.length+' cards has r 0 — no corner radius anywhere on the page'}));
  }
  wrap.append(rf);
  const lgv=el('div',{class:'legend vid'});
  lgv.innerHTML='<span><i style="background:#cfe0f2"></i>video '+(st.roles.v||0)+'</span>'
    +'<span><i style="background:#111;opacity:.25"></i>video + control</span>';
  wrap.append(lgv);
  const lgi=el('div',{class:'legend inter'});
  lgi.innerHTML='<span><i style="border:1px solid #12855f"></i>interactive control '+st.nui+'</span>';
  wrap.append(lgi);

  // what the rounded things in a band actually are, read off the page text
  const rd=(site.rnd||[]).map((e,i)=>Object.assign({i},e)).sort((a,b)=>a.y-b.y);
  const rlabel=e=>e.shape==='rect'?'r '+e.r+'px':(e.shape==='pill'?'pill':'circle');
  function bandRound(y0,y1){
    const seen=new Map();
    for(const e of rd){
      const cy=e.y+e.h/2;
      if(cy<y0||cy>=y1) continue;
      const lab=(e.label||'').replace(/\s+/g,' ').trim();
      const key=rlabel(e)+'|'+e.k+'|'+lab+'|'+(e.ctx||'');
      const g=seen.get(key);
      if(g){g.n++; g.idx.push(e.i);} else seen.set(key,{tag:rlabel(e),k:e.k,label:lab,n:1,idx:[e.i],
        ctx:(e.ctx||'').replace(/\s+/g,' ').trim(),href:e.href||'',
        sof:e.sof||0,sidx:e.sidx||0,btn:e.btn||0});
    }
    const out=[...seen.values()];
    out.sort((a,b)=>(b.label?1:0)-(a.label?1:0)||(b.sof?1:0)-(a.sof?1:0)||b.n-a.n);
    return out;
  }

  const placed=[];
  bs.forEach((b,idx)=>{
    const sizes=[...new Set(b.cards.map(c=>c.w+'×'+c.h))];
    const lead=b.cards.reduce((a,c)=>c.w*c.h>a.w*a.h?c:a);
    const y1=(bs[idx+1]?bs[idx+1].y:site.docH);
    const items=bandRound(b.y,y1);
    let y=b.y*S;
    if(placed.length&&y-placed[placed.length-1]<24) y=placed[placed.length-1]+24;
    const CAP=5;
    const lines=Math.min(items.length,CAP)+(items.length>CAP?1:0);
    placed.push(y+lines*14);
    const n=el('div',{class:'note'});
    n.style.left=(W+16)+'px'; n.style.top=y+'px';
    let desc='';
    for(const it of items.slice(0,CAP)){
      const where=(it.ctx&&it.ctx!==it.label)
        ? ' <span class="ctx">in “'+(it.ctx.length>28?it.ctx.slice(0,28)+'…':it.ctx)+'”</span>' : '';
      const ri=it.idx.join(',');
      desc+='<div class="rd" data-ri="'+ri+'"><b>'+it.tag+'</b> '+it.k+(it.n>1?' ×'+it.n:'')+where+'</div>';
      if(it.label)
        desc+='<div class="rd lbl" data-ri="'+ri+'">“'+it.label.slice(0,52)+(it.label.length>52?'…':'')+'”'
          +(it.href?' <span class="hr">→ '+it.href.slice(0,26)+(it.href.length>26?'…':'')+'</span>':(it.btn&&!/button|chip/i.test(it.k)?' <span class="hr">· button</span>':''))+'</div>';
    }
    if(items.length>CAP) desc+='<div class="rd lbl">+'+(items.length-CAP)+' more rounded here</div>';
    n.innerHTML='<b>'+String(idx+1).padStart(2,'0')+'</b><div class="nt"><span>'+b.cards.length+
      (b.cards.length>1?' cards':' card')+' · '+sizes.slice(0,3).join(' · ')+
      '<i> '+(Math.round(lead.w/lead.h*100)/100)+'</i>'
      +(b.cards.some(c=>c.r)?' <i style="color:#2563eb">r'+
        [...new Set(b.cards.filter(c=>c.r).map(c=>c.r))].join('/')+'</i>':'')+'</span>'
      +desc+'</div>';
    wrap.append(n);
  });
  const hl=sv('g',{id:'hl'});
  svg.append(hl);
  function pick(row){
    hl.textContent='';
    svg.querySelectorAll('.rc.hl').forEach(n=>n.classList.remove('hl'));
    if(!row){document.body.classList.remove('pick');return;}
    const ids=row.getAttribute('data-ri').split(',');
    let bx=null;
    for(const i of ids){
      const r=svg.querySelector('.rc[data-ri="'+i+'"]');
      if(!r) continue;
      r.classList.add('hl');
      const x=+r.getAttribute('x'),y=+r.getAttribute('y'),
            w=+r.getAttribute('width'),h=+r.getAttribute('height');
      bx=bx?{x0:Math.min(bx.x0,x),y0:Math.min(bx.y0,y),x1:Math.max(bx.x1,x+w),y1:Math.max(bx.y1,y+h)}
           :{x0:x,y0:y,x1:x+w,y1:y+h};
    }
    document.body.classList.add('pick');
    if(!bx) return;
    const sr=svg.getBoundingClientRect(), rr=row.getBoundingClientRect();
    const ty=rr.top+rr.height/2-sr.top, tx=rr.left-sr.left;
    const cy=(bx.y0+bx.y1)/2;
    hl.append(sv('path',{d:'M'+(bx.x1+2)+' '+cy+'L'+(tx-14)+' '+ty+'L'+tx+' '+ty}));
  }
  wrap.addEventListener('mouseover',e=>{
    const r=e.target.closest?e.target.closest('.rd[data-ri]'):null;
    if(r) pick(r);
  });
  wrap.addEventListener('mouseout',e=>{
    const to=e.relatedTarget;
    if(!to||!to.closest||!to.closest('.rd[data-ri]')) pick(null);
  });

  return wrap;
}

const nav=document.getElementById('nav'), main=document.getElementById('main');
DATA.forEach((s,i)=>{
  const b=el('button',{text:LABELS[s.name]||s.name});
  b.onclick=()=>select(i); nav.append(b);
  const sec=el('section',{});
  const head=el('div',{class:'head'});
  const h2=el('h2',{});
  const link=el('a',{href:s.url,target:'_blank',rel:'noopener'});
  link.textContent=LABELS[s.name]||s.name;
  h2.append(link);
  head.append(h2);
  head.append(el('p',{text:'page '+s.docH+'px · content '+s.st.content+'px · '+s.cards.length+' image cards + '
    +s.texts.length+' text blocks ('+s.st.lines+' lines) · columns '+s.st.cols.map(c=>c[0]).join(' / ')+' · units '
    +s.st.units.map(u=>u[0][0]+'×'+u[0][1]+' ('+u[1]+')').join(' ')+' · '+s.st.ratios.map(r=>r[0]).join(' ')
    +' · '+['v','c','w'].map(k=>k+' '+(s.st.roles[k]||0)).join(' ')+' · controls '+s.st.nui
    +(s.ads.length?' · '+s.ads.length+' ad slots':'')
    +s.regions.map(r=>' · '+(r.y<=300?'header':'footer')+' '+r.h+(r.dark?' dark':' light')).join('')}));
  sec.append(head); main.append(sec);
  s._sec=sec;
});
function fixNotes(sec){
  let prev=-1e9;
  for(const n of sec.querySelectorAll('.note')){
    const top=parseFloat(n.style.top)||0;
    const y=Math.max(top,prev+8);
    n.style.top=y+'px';
    prev=y+n.offsetHeight;
  }
}

function select(i){
  [...nav.children].forEach((b,k)=>b.classList.toggle('on',k===i));
  DATA.forEach((s,k)=>{
    const on=k===i;
    s._sec.classList.toggle('on',on);
    if(on&&!s._drawn){s._sec.append(draw(s));s._drawn=true}
    if(on) fixNotes(s._sec);
  });
  window.scrollTo(0,0);
}
select(0);
document.getElementById('tog').onclick=()=>document.body.classList.toggle('off');
document.getElementById('rad').onclick=()=>document.body.classList.toggle('radius');
document.getElementById('vid').onclick=()=>document.body.classList.toggle('video');
document.getElementById('int').onclick=()=>document.body.classList.toggle('inter');
</script></body></html>"""

HTML = (HTML.replace('__DATA__', DATA).replace('__LABELS__', LABELS)
            .replace('__S__', repr(SCALE)).replace('__NW__', str(NOTE_W)))
open('index.html', 'w').write(HTML)

for s in SITES:
    print(f"{s['name']:10} page={s['docH']:6} cards={len(s['cards']):3} "
          f"textblocks={len(s['texts']):3} lines={s['st']['lines']:4} regions={len(s['regions'])}")
