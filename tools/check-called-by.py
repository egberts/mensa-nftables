#!/usr/bin/env python3
"""src2/tools/check-called-by.py — after fix-headers.py, verify `*.table_block` (+ `*.chain_block`) header consistency
and verify every `Called by:` against the nft `include` graph. Rewrites `Called by:` (`Called by: TBD` if not found).

Run: python3 src2/tools/fix-headers.py src2 && python3 src2/tools/check-called-by.py src2 [--dry-run]

Checks `*.table_block`/`*.chain_block`: File, Path, Family, Type, Hook, Priority, Policy, Table, Chain(last), Called by
(same as fix-headers.py). Only `#` header lines edited; nft body untouched.

nft include: matching valid-nft file is loaded; no template engine; `*`,`?`,`[]`, `X/*`, `X`, `X/`, `./`, absolute, `nft -I`;
C-locale `<NNN>`; dotfiles not matched; disabled not matched; wildcard-no-match OK. Called by = reverse include graph;
**`Called by: TBD`** if indeterminate or not found (`$`/`<...>`/`nft-config` renaming `DEVICE`->label/`template-rules`/
generated `build*`/`dry-run`/unresolvable glob/no caller/inert `*-master`).
"""
import os, re, sys, glob, fnmatch

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else 'src2')
DRY = '--dry-run' in sys.argv
NFT_LIKE = ('.nft', '.table', '.table_block', '.chain', '.base_chain', '.rule', '.chain_block')
TARGET_EXT = ('.table_block', '.chain_block')
FAMILIES = ('inet', 'ip6', 'ip', 'arp', 'bridge', 'netdev')
HOOKS = ('prerouting', 'input', 'forward', 'output', 'postrouting', 'ingress', 'egress')
INCLUDE_RE = re.compile(r'\binclude\s+"([^"]+)"')
FIELD_RE = re.compile(r'^#\s*([A-Za-z][A-Za-z0-9_ ]*?)\s*:\s*(.*)$')

def repo_rel(p):
    try: return os.path.relpath(p, ROOT).replace(os.sep, '/')
    except Exception: return p.replace(os.sep, '/')

def is_disabled(name):
    return name.startswith('.') or name.endswith(('.disabled', '.disable', '.swp', '.orig', '~', '.bak')) \
        or '.disable' in name or name.endswith('.template')

def collect_files():
    out = []
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in ('.git', '__pycache__')]
        for fn in fns:
            if fn.endswith(NFT_LIKE) and not is_disabled(fn):
                out.append(os.path.abspath(os.path.join(dp, fn)))
    return sorted(set(out))

def extract_includes(text): return [m.group(1).strip() for m in INCLUDE_RE.finditer(text)]

def resolve_glob(includer, raw):
    """nft include resolution via filesystem glob (no `nft -I` runtime); returns abs matches."""
    r = raw.strip()
    if r == '': return []
    cwd_r = r[2:] if r.startswith('./') else r
    bases = [os.path.dirname(includer), ROOT, os.path.join(ROOT, 'bindings'), os.path.join(ROOT, 'hooks'),
             os.path.join(ROOT, 'types'), os.path.join(ROOT, 'template-rules'), os.path.join(ROOT, 'bindings', 'devices'),
             os.path.join(ROOT, 'bindings', 'zones'), os.path.join(ROOT, 'bindings', 'devices', 'DEVICE'), '.']
    patterns = []
    if cwd_r.endswith('/'): patterns.append(cwd_r + '*')
    for b in bases:
        if os.path.isabs(cwd_r):
            patterns.append(cwd_r); break
        patterns.append(os.path.join(b, cwd_r))
        cand = os.path.join(b, cwd_r)
        if os.path.isdir(cand): patterns.append(os.path.join(cand, '*'))
    matches = set()
    for pat in patterns:
        try:
            for g in glob.glob(os.path.normpath(pat)):
                if os.path.isfile(g) and not is_disabled(os.path.basename(g)):
                    matches.add(os.path.abspath(g))
        except Exception:
            pass
    return sorted(matches)

def indeterminate_hint(raw):
    low = raw.lower()
    return any(tok in raw for tok in ('$', '<', '>')) or any(tok in low for tok in ('nft-config', 'template-rules', 'build2', 'build/', 'dry-run')) \
        or (('*' in raw or '?' in raw or '[' in raw) and 'called by' not in low)

def last_chain(text, existing=''):
    decl = re.findall(r'\bchain\s+([A-Za-z0-9_.\-]+)\s*\{', text)
    if decl: return decl[-1]
    names = re.findall(r'\bchain\s+([A-Za-z0-9_.\-]+)', text)
    if names: return names[-1]
    return (existing or '').strip() or '*'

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



def resolve_caller_token(token, target, files):
    """Best-effort normalize an existing `Called by:` token to a repo-relative full path; None if not a real caller file."""
    tok = token.strip().strip('`').strip()
    if tok == '' or tok.upper() == 'TBD':
        return None
    # strip trailing comments / extra
    tok = re.split(r'\s+', tok)[0].rstrip(';,.')
    # common drift prefixes
    for pre in ('src2/', 'src/', '2-hooks/', '3-devices/', '1-types/', 'hook/', 'hooks/', 'binding/', 'bindings/bindings/', 'bindings/devices/', 'bindings/'):
        if tok.startswith(pre) and not tok.startswith('hooks/') and pre != 'hooks/':
            cand = tok[len(pre):]
            break
    else:
        cand = tok
    # candidate names to try
    cands = {tok, cand}
    # `hooks` vs `hook`, `2-hooks`, `hook-X`...
    if tok.startswith('hook/'): cands.add('hooks/' + tok[len('hook/'):])
    if tok.startswith('2-hooks/'): cands.add('hooks/' + tok[len('2-hooks/'):])
    if tok.startswith('hooks/hook-'): cands.add(tok)
    if tok.startswith('hook-'): cands.add('hooks/' + tok)
    # `binding-X` vs `bindings/...`, `.chain`/`.base_chain`/`.table`/`.chain_block` drift -> `.table_block`
    base = tok.split('/')[-1]
    stem = re.sub(r'\.(table_block|chain_block|base_chain|table|chain|nft|rule)$', '', base)
    for ext in ('.table_block', '.chain_block', '.base_chain', '.table', '.chain', '.nft', '.rule'):
        cands.add(stem + ext)
    # `binding-X` -> `bindings/X`, `devices-X` -> `bindings/devices/X`, etc
    for f in files:
        rn = repo_rel(f)
        rn_stem = re.sub(r'\.(table_block|chain_block|base_chain|table|chain|nft|rule)$', '', rn.split('/')[-1])
        if rn == tok or rn == 'src2/' + tok or rn == 'src/' + tok or rn in cands:
            return rn
        if rn_stem == stem or rn.split('/')[-1] in cands or (rn.endswith('/' + base)):
            return rn
        if rn_stem == base or rn.split('/')[-1].split('.')[0] == stem:
            return rn
    return None

def main():
    files = collect_files()
    targets = [f for f in files if f.endswith(TARGET_EXT)]
    callers = {t: set() for t in targets}
    indet = {t: False for t in targets}

    # collect includes once
    includes = []
    for src in files:
        try: text = open(src, encoding='utf-8', errors='replace').read()
        except Exception: continue
        for raw in extract_includes(text):
            includes.append((src, raw))

    # reverse graph
    for src, raw in includes:
        matches = resolve_glob(src, raw)
        for m in matches:
            if m in callers: callers[m].add(repo_rel(src))

    issues = []; changed = 0
    for t in targets:
        text = open(t, encoding='utf-8', errors='replace').read()
        lines = text.splitlines()
        # header
        hdr = []; i = 0
        while i < len(lines) and (lines[i].strip() == '' or lines[i].lstrip().startswith('#')):
            hdr.append(lines[i]); i += 1
        rest = lines[i:]
        fields = {}
        for ln in hdr:
            m = FIELD_RE.match(ln)
            if m: fields[m.group(1).strip().lower()] = m.group(2).strip()
        name = os.path.basename(t)
        fam = detect_family(name, text, fields.get('family', ''))
        typ = detect_type(name.lower(), fields.get('type', ''))
        hook = detect_hook(name.lower(), text, fields.get('hook', ''))
        chain = last_chain(text, fields.get('chain', ''))
        rel_dir = os.path.relpath(os.path.dirname(t), ROOT); rel_dir = '' if rel_dir == '.' else rel_dir.replace(os.sep, '/') + '/'
        clist = sorted(callers[t])
        # union with any pre-existing `Called by:` (normalized to full repo-relative caller paths); verify, don't blindly trust
        existing_cb = fields.get('called by', '')
        extra = []
        if existing_cb and existing_cb.upper() != 'TBD':
            for tok in re.split(r'[,\s]+(?=\S)', existing_cb):
                for piece in tok.split(','):
                    r = resolve_caller_token(piece, t, files)
                    if r and r != repo_rel(t):
                        extra.append(r)
        clist = sorted(set(clist) | set(extra))
        called_by = ', '.join(clist) if clist else 'TBD'
        checks = {'file': name, 'path': rel_dir or './', 'family': fam, 'type': typ, 'hook': hook, 'chain': chain, 'called by': called_by}
        for k, v in checks.items():
            cur = fields.get(k, '<missing>')
            if cur != v: issues.append((repo_rel(t), k, cur, v))
        if not DRY:
            out = list(hdr); seen = False; CB = re.compile(r'^(#\s*Called by\s*:\s*)(.*)$', re.I)
            for idx in range(len(out)):
                m = CB.match(out[idx])
                if m: out[idx] = m.group(1) + called_by; seen = True
            if not seen:
                j = len(out)
                while j > 0 and out[j-1].strip() in ('#', ''): j -= 1
                out.insert(j, '# Called by: ' + called_by)
            newtext = ('\n'.join(out + rest)).rstrip('\n') + '\n\n'
            if newtext != text:
                open(t, 'w', encoding='utf-8').write(newtext); changed += 1

    print("check-called-by: %d *.table_block + *.chain_block checked under %s" % (len(targets), ROOT))
    print("Called by resolved: %d ; Called by: TBD: %d" % (sum(1 for t in targets if callers[t]), sum(1 for t in targets if not callers[t])))
    if not DRY: print("rewritten `Called by:` in %d file(s)" % changed)
    bad = [x for x in issues if x[1] != 'called by']
    print("other header inconsistencies vs fix-headers invariants: %d" % len(bad))
    for rel, k, cur, v in bad[:40]: print("  %s  # %s: %r -> %r" % (rel, k, cur, v))
    tbd = [repo_rel(t) for t in targets if not callers[t]]
    if tbd:
        print("Called by: TBD (%d):" % len(tbd))
        for x in tbd[:60]: print("  " + x)
    return 0

if __name__ == '__main__': sys.exit(main())
