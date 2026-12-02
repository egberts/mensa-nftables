#!/usr/bin/env python3
"""tools/fix-headers.py — normalize `#` header-comment order + `Title` + EOF for `.nft`-like files in `src/`/`build/`.

NOTE: src2 discontinued; back to `src/` + `build/`. `nft-config.sh` `cp -a src/. build/`; `nft -I src|build -c -f nftables.nft`.
nft body untouched; only `#` header lines + trailing whitespace/blank-line at EOF. `nft` includes by PATH; `nft` has NO template
engine; `nft define $VAR` value-only. `Called by:` verified separately by tools/check-called-by.py.

Canonical header order (leading `#` BLANK line first; `#` comment block; then nft body):

    #
    # File:
    # Path:
    # Title:
    # Family:
    # Type:
    # Hook:
    # Priority:
    # Policy:
    # Zone:
    # Device:          (if base chain declared)        [`.base_chain`, `hook ... device "..."`]
    # Zone:
    # Table:
    # Chain:
    # Called by:
    # Description:
    # ...free `#` lines...
    #

* `File:` basename ; `Path:` repo-relative directory + `/`.
* `Title:` consistent + short + PRIMARY FUNCTION + any 3-tuple/4-tuple `<FAMILY>/<TYPE>/<HOOK>` / `<FAMILY>/<TYPE>/<HOOK>/<PRIORITY>`
   (`inet/filter/input`, `ip/filter/input`, `inet/filter/output_filter`, `<FAMILY-TYPE-HOOK_PRIORITY>`; `<HOOK_PRIORITY>` may or may not carry priority).
* `Family:` inet|ip6|ip|arp|bridge|netdev ; `Type:` filter|nat|route ; `Hook:` prerouting|input|forward|output|postrouting|ingress|egress.
* `Priority: <integer> (<family-specific-priority-mnemonic> + <offset>)`. nft v1.1.x `mnemonic +/- offset`.
   filter=0,raw=-300,mangle=-150,dstnat=-100,security=50,srcnat=100,out=0 [ip/ip6/inet]; arp/netdev filter=0;
   bridge dstnat=-300,filter=-200,out=100,srcnat=300. `filter(0)`->`filter`. lower integer first.
* `Policy: accept|drop`. `Zone:`. `Device:` if base chain. `Table:` actual `<family>_<type>`.
* `Chain:` LAST chain usage in file. `Called by:` (tools/check-called-by.py; `Called by: TBD`). `Description:`.
* `<HOOK_PRIORITY>` token (src2 discontinued; renamed `<HOOK>`→`<HOOK_PRIORITY>` previously).

`.nft`-like = `.nft`,`.table`,`.table_block`,`.base_chain`,`.chain`,`.chain_block`,`.rule`,`.nftables`,`.conf`,`.snippet`,`.template`,`.disabled`,`.disable*`,`.chain_block`,... 
**ALL `.nft`-like files end with a SINGLE blank line at EOF** (`...last\n\n`; not no-newline, not multiple blank lines; `nft include`-safe).
"""
import os, re, sys

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith('-') else os.getcwd())
DEFAULT_ROOTS = ['src', 'build']
NFT_LIKE = ('.nft', '.table', '.table_block', '.chain', '.base_chain', '.rule', '.chain_block',
            '.nftables', '.conf', '.snippet', '.template', '.disabled', '.disable')
FAMILIES = ('inet', 'ip6', 'ip', 'arp', 'bridge', 'netdev')
HOOKS = ('prerouting', 'input', 'forward', 'output', 'postrouting', 'ingress', 'egress')

PRIO_DEFAULT = {'raw': -300, 'mangle': -150, 'dstnat': -100, 'filter': 0, 'security': 50, 'srcnat': 100, 'out': 0}
PRIO_DEFAULT_BRIDGE = {'dstnat': -300, 'filter': -200, 'out': 100, 'srcnat': 300, 'mangle': 0, 'raw': 0, 'security': 0}
def fam_defaults(fam): return PRIO_DEFAULT_BRIDGE if fam == 'bridge' else PRIO_DEFAULT

def detect_family(name, text, existing=''):
    low = name.lower()
    for f in FAMILIES:
        if re.search(r'(^|[-_./])%s([-_./]|$)' % re.escape(f), low): return f
    m = re.search(r'\btable\s+(inet|ip6|ip|arp|bridge|netdev)\s+', text)
    if m: return m.group(1)
    if 'netdev' in low: return 'netdev'
    e = (existing or '').strip(); return e if e in FAMILIES else '*'

def detect_type(low, existing=''):
    for t in ('nat', 'route', 'filter'):
        if t in low: return t
    e = (existing or '').strip(); return e if e in ('filter', 'nat', 'route') else (e or '*')

def detect_hook(low, text, existing=''):
    m = re.search(r'\bhook\s+(prerouting|input|forward|output|postrouting|ingress|egress)\b', text)
    if m: return m.group(1)
    for h in HOOKS:
        if re.search(r'(^|[-_./])%s([-_./]|$)' % h, low): return h
    e = (existing or '').strip(); return e if e in HOOKS else (e or '*')

def pick_mnemonic(integer, defaults):
    best = 'filter'; bestd = 1 << 30
    for name, base in defaults.items():
        d = abs(integer - base)
        if d < bestd: bestd = d; best = name
    if abs(integer) <= bestd: return 'filter'
    return best

def parse_priority(text, fam):
    m = re.search(r'\bhook\s+\w+[^;]*?\bpriority\s+([^;]+);', text)
    if not m: return None
    expr = m.group(1).strip(); defaults = fam_defaults(fam)
    mm = re.match(r'^(raw|mangle|dstnat|filter|security|srcnat|out)\s*([+-]\s*\d+)?$', expr)
    if mm:
        name = mm.group(1); off = int(mm.group(2).replace(' ', '')) if mm.group(2) else 0
        return (defaults.get(name, 0) + off, name, off)
    if re.match(r'^-?\d+$', expr):
        integer = int(expr); name = pick_mnemonic(integer, defaults); off = integer - defaults.get(name, 0)
        return (integer, name, off)
    return None

def fmt_priority(p):
    if p is None: return None
    integer, name, off = p
    if name is None: return str(integer)
    return '%d (%s %s %d)' % (integer, name, '+' if off >= 0 else '-', abs(off))

def last_chain(text, existing=''):
    decl = re.findall(r'\bchain\s+([A-Za-z0-9_.\-]+)\s*\{', text)
    if decl: return decl[-1]
    names = re.findall(r'\bchain\s+([A-Za-z0-9_.\-]+)', text)
    if names: return names[-1]
    return (existing or '').strip() or '*'

def detect_table(text, fam, existing):
    m = re.search(r'\btable\s+(?:inet|ip6|ip|arp|bridge|netdev)\s+([A-Za-z0-9_.\-]+)', text)
    if m: return m.group(1)
    e = (existing or '').strip()
    fixes = {'filter_inet':'inet_filter','filter_ip6':'ip6_filter','filter_ip':'ip_filter','filter_arp':'arp_filter',
             'filter_bridge':'bridge_filter','filter_netdev':'netdev_filter','nat_inet':'inet_nat','nat_ip':'ip_nat',
             'nat_ip6':'ip6_nat','route_inet':'inet_route','route_ip':'ip_route','route_ip6':'ip6_route'}
    if e in fixes: return fixes[e]
    if e and not e.startswith('*'): return e
    return '%s_filter' % fam if fam != '*' else '*'

def split_header(lines):
    i = 0; n = len(lines); hdr = []
    while i < n and (lines[i].strip() == '' or lines[i].lstrip().startswith('#')):
        hdr.append(lines[i]); i += 1
    return hdr, lines[i:]

FIELD_RE = re.compile(r'^#\s*([A-Za-z][A-Za-z0-9_ ]*?)\s*:\s*(.*)$')
ORDER = ['File', 'Path', 'Title', 'Family', 'Type', 'Hook', 'Priority', 'Policy', 'Zone', 'Device', 'Table', 'Chain', 'Called by', 'Description']

# ---- Title: consistent + short + primary function + any 3-tuple/4-tuple ----
def short_title(name, text, fam, typ, hook, prio, existing_title=''):
    base = re.sub(r'\.(nft|table|table_block|base_chain|chain|chain_block|rule|nftables|conf|snippet|template|disabled|disable\w*)$', '', name)
    base = base.replace('_', ' ').replace('-', ' ').strip()
    # short primary function keywords
    fn = None
    nl = name.lower()
    for k, v in [('binding-device', 'Device binding'), ('binding', 'Binding'), ('base-', 'Base chain'),
                 ('devices-', 'Register devices'), ('subzones-', 'Include subzones'), ('zones-', 'Include zones'),
                 ('zone-', 'Zone binding'), ('proto-', 'Protocol dispatch'), ('protocols-', 'Protocol dispatch'),
                 ('master', 'Master template'), ('dispatcher', 'Dispatcher'), ('100-basic', 'Basic rules'),
                 ('filter-', ''), ('nat-', ''), ('route-', '')]:
        if k in nl: fn = v or None; break
    tuple3 = '%s/%s/%s' % (fam, typ, hook) if fam != '*' and typ != '*' and hook != '*' else ''
    tuple4 = ''
    if tuple3 and prio and prio.strip() not in ('', '*'):
        mnem = re.search(r'\((raw|mangle|dstnat|filter|security|srcnat|out)\b', prio)
        intpart = prio.strip().split(' ')[0]
        tuple4 = '%s/%s' % (tuple3, mnem.group(1) if mnem else intpart)
    tup = tuple4 or tuple3
    if name.endswith('.base_chain'):
        title = 'Base chain ' + tup
    elif name.endswith('.table_block'):
        title = (fn or 'Table block') + (' ' + tup if tup else '')
    elif name.endswith('.chain_block'):
        title = (fn or 'Chain block') + (' ' + tup if tup else '')
    elif name.endswith('.chain'):
        title = (fn or 'Regular chain') + (' ' + tup if tup else '')
    elif name.endswith('.table'):
        title = (fn or 'Table') + (' %s/%s' % (fam, typ) if fam != '*' and typ != '*' else '')
    elif name.endswith('.rule'):
        title = (fn or 'Rule') + (' ' + tup if tup else '')
    elif name.endswith('.nft'):
        title = (fn or 'nft script') + (' ' + tup if tup else '')
    else:
        title = fn or base
    title = re.sub(r'\s+', ' ', title).strip()
    return title or base

def normalize_header(hdr, name, rel_dir, fam, typ, hook, prio, policy, zone, device, table, chain, called_by, existing_desc, text):
    fields = {}
    extra_desc = []
    for ln in hdr:
        if not ln.strip() or ln.strip() == '#': continue
        m = FIELD_RE.match(ln)
        if m and m.group(1).strip() not in (): 
            key = m.group(1).strip(); val = m.group(2).strip()
            if key.lower() in ('file','path','title','family','type','hook','priority','policy','zone','device','table','chain','called by','description'):
                fields[key.lower()] = val
            else:
                extra_desc.append(ln)   # `# Title`,`# Called`,`# Policy` drift etc preserved
        else:
            extra_desc.append(ln)
    title = short_title(name, text, fam, typ, hook, prio or '', fields.get('title',''))
    called = fields.get('called by', called_by or 'TBD')
    zone1 = fields.get('zone', zone or '*')
    vals = {
        'file': name, 'path': rel_dir or './', 'title': title, 'family': fam, 'type': typ, 'hook': hook,
        'priority': prio if prio is not None else fields.get('priority', '*'),
        'policy': policy or fields.get('policy', '*'), 'zone': zone1, 'device': device or fields.get('device',''),
        'table': table, 'chain': chain, 'called by': called, 'description': fields.get('description',''),
    }
    out = ['#']  # leading `#` blank line
    for key in ORDER:
        k = key.lower()
        if k == 'device' and not vals['device']:
            continue   # `Device:` only if base chain declared
        v = vals.get(k, '')
        out.append('# %s: %s' % (key, v))
    # free `#` description lines + preserved extras
    if vals['description']:
        out.append('# ' + vals['description'])
    out += extra_desc
    out.append('#')
    return out



def normalize_prio_str(v):
    v = v.strip()
    if v == '': return ''
    v = re.sub(r'\b(raw|mangle|dstnat|filter|security|srcnat|out)\s*\((-?\d+)\)', r'\1', v)
    v = v.replace('filter(0)','filter').replace('dstnat(-100)','dstnat').replace('mangle(-150)','mangle').replace('mangle(+150)','mangle').replace('security(50)','security').replace('srcnat(100)','srcnat').replace('raw(-300)','raw').replace('out(0)','out')
    v = re.sub(r'\(\s*(raw|mangle|dstnat|filter|security|srcnat|out)\s*([+-]\s*\d+)?\s*\)', lambda m: '(%s %s %s)' % (m.group(1), '-' if (m.group(2) or '').replace(' ','').startswith('-') else '+', abs(int((m.group(2) or '0').replace(' ','')))), v)
    v = re.sub(r'\b(raw|mangle|dstnat|filter|security|srcnat|out)-(\d+)', r'\1 - \2', v)
    v = re.sub(r'\bfilter\s*\(0\)', 'filter', v)
    v = re.sub(r'\b(raw|mangle|dstnat|filter|security|srcnat|out)\+(\d+)', r'\1 + \2', v)
    v = re.sub(r'\b(raw|mangle|dstnat|filter|security|srcnat|out)\s+\+\s+(\d+)', r'\1 + \2', v)
    v = re.sub(r'\b(raw|mangle|dstnat|filter|security|srcnat|out)\s+-\s+(\d+)', r'\1 - \2', v)
    return v

def fix_file(path, root):
    try:
        with open(path, encoding='utf-8', errors='replace') as f: text = f.read()
    except Exception: return False
    # EOF: single blank line; strip trailing ws
    body_text = text.rstrip() + '\n\n'
    lines = text.splitlines(); hdr, rest = split_header(lines); whole = text
    name = os.path.basename(path)
    rel_dir = os.path.relpath(os.path.dirname(path), root); repo_rel_dir = '' if rel_dir == '.' else rel_dir.replace(os.sep, '/') + '/'
    low = name.lower()
    existing = {}
    for ln in hdr:
        m = FIELD_RE.match(ln)
        if m: existing[m.group(1).strip().lower()] = m.group(2).strip()
    fam = detect_family(name, whole, existing.get('family',''))
    typ = detect_type(low, existing.get('type',''))
    hook = detect_hook(low, whole, existing.get('hook',''))
    table = detect_table(whole, fam, existing.get('table',''))
    chain = last_chain(whole, existing.get('chain',''))
    is_base = name.endswith('.base_chain') or re.search(r'\btype\s+\w+\s+hook\s+\w+\s+priority\b', whole)
    prio = None; policy = None; device = None
    if is_base:
        prio = fmt_priority(parse_priority(whole, fam))
        pm = re.search(r'\bpolicy\s+(accept|drop)\b', whole); policy = pm.group(1) if pm else (existing.get('policy') or '*')
        dm = re.search(r'\bhook\s+\w+[^;]*\bdevice\s+"([^"]+)"', whole); device = dm.group(1) if dm else None
    else:
        prio = normalize_prio_str(existing.get('priority') or '') or None
    # build new header
    new_hdr = normalize_header(hdr, name, repo_rel_dir, fam, typ, hook, prio, policy, existing.get('zone','*'),
                               device, table, chain, existing.get('called by','TBD'), '', whole)
    # reconstruct body from original rest; apply EOF single blank line
    new_body = '\n'.join(rest).rstrip()
    out = ('\n'.join(new_hdr) + '\n' + new_body).rstrip('\n') + '\n\n'
    if out != text:
        with open(path, 'w', encoding='utf-8') as f: f.write(out); return True
    return False

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    roots = args if args else [os.path.join(os.getcwd(), r) for r in DEFAULT_ROOTS]
    changed = 0; count = 0
    for root in roots:
        root = os.path.abspath(root)
        if not os.path.isdir(root): continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in ('.git', '__pycache__')]
            for fn in fns:
                if fn.endswith(NFT_LIKE) and not fn.startswith('.'):
                    count += 1
                    if fix_file(os.path.join(dp, fn), root): changed += 1
                elif fn.endswith(NFT_LIKE):
                    count += 1
                    if fix_file(os.path.join(dp, fn), root): changed += 1
    print('fix-headers: %d nft-like file(s), %d corrected' % (count, changed))

if __name__ == '__main__': main()
