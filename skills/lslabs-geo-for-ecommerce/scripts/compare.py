"""Compare buyer questions against exact blocks of product evidence. Never score recommendation odds."""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

from gpk.text import numeric_expressions


def checked(value):
    if not isinstance(value,str) or not value.strip() or len(value)>8000 or any(
            not c.isprintable() and unicodedata.category(c)!='Zs' for c in value):
        raise ValueError('Expected one nonempty line of text')
    return value.strip()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def snapshot(path):
    raw = path.read_bytes()
    snap = json.loads(raw)
    if snap['diagnostics']['verdict']!='ok':
        raise ValueError('Insufficient page. Use a documented excerpt or omit this rival.')
    lines = [b['text'] for b in snap['blocks'] if b.get('zone') not in ('chrome','navigation','footer')]
    return {'source':snap['final_url'], 'method':snap['method'], 'date':snap['fetched_at'][:10], 'sha256':digest(raw),
            'lines':[s for s in lines if s.strip()]}


def source(entry, base):
    if entry is None:
        return None
    sku = checked(entry['sku'])
    if 'snapshot' in entry:
        record = snapshot(base/entry['snapshot'])
        if entry['sha256']!=record['sha256']:
            raise ValueError('Snapshot changed. Re-read the source before reusing evidence.')
        record['origin'] = 'file · not a live fetch' if record['method']=='file' else 'snapshot'
    else:
        lines = entry['lines']
        if not isinstance(lines,list) or not lines:
            raise ValueError('Provide source lines or use null for the missing competitor')
        record = {'source':checked(entry['source']), 'date':checked(entry['date']),
                  'lines':[checked(s) for s in lines], 'origin':'supplied excerpt'}
        record['sha256'] = digest(json.dumps(record,ensure_ascii=False).encode())
    date.fromisoformat(record['date'])
    record['sku'] = sku
    return record


def anchors(question, side, ref):
    if ref is None:
        return 'unknown', []
    quotes = question.get(side,[])
    if not isinstance(quotes,list):
        raise ValueError('Provide an array of exact evidence lines')
    evidence = []
    for phrase in quotes:
        quote = checked(phrase)
        if quote not in ref['lines']:
            raise ValueError(f'{side}: full line not found for {question["ask"]}')
        evidence.append({'line':ref['lines'].index(quote)+1,'text':quote})
    flag = question.get(side+'_review')
    if flag:
        checked(flag)
        return 'review', evidence
    return ('supported' if evidence else 'missing'),evidence


def compare_kind(own, rival):
    if rival is None:
        return 'single product'
    def identity(s):
        return re.sub(r'[\s._-]','',unicodedata.normalize("NFKC",s).casefold())
    if identity(own['sku'])==identity(rival['sku']):
        return 'same model · compare sellers only'
    if own['source']==rival['source']:
        return 'same source · check variant'
    return 'different models · evidence coverage only'


def build(spec, base):
    own = source(spec['own'],base)
    rival = source(spec.get('rival'),base)
    if own is None:
        raise ValueError('Own evidence is required')
    questions = spec['questions']
    if not isinstance(questions,list) or not 2 <= len(questions) <= 40:
        raise ValueError('Use 2–40 distinct buyer questions')
    matrix, seen = [], set()
    for q in questions:
        ask = checked(q['ask'])
        if ask.casefold() in seen:
            raise ValueError('Duplicate question')
        seen.add(ask.casefold())
        left, lrefs = anchors(q,'own',own)
        right, rrefs = anchors(q,'rival',rival)
        matrix.append({'ask':ask,'own':left,'rival':right,'own_lines':lrefs,'rival_lines':rrefs,
                       'own_review':q.get('own_review'),'rival_review':q.get('rival_review') if rival else None})
    held = {line['text'] for r in matrix if r['own']=='review' for line in r['own_lines']}
    copy = list(dict.fromkeys(line['text'] for r in matrix if r['own']=='supported'
                              for line in r['own_lines'] if line['text'] not in held))
    sources = [{k:v for k,v in s.items() if k!='lines'} for s in (own,rival) if s]
    return {'scope':compare_kind(own,rival),'sources':sources,'matrix':matrix,'cause':None,
            'review_first':[r['ask'] for r in matrix if r['own']=='review'],
            'verify_next':[r['ask'] for r in matrix if r['own']=='missing' and r['rival']=='supported'],
            'copy':'\n'.join(copy),'counts':{k:sum(r['own']==k for r in matrix)
                                            for k in ('supported','missing','review')}}


def drift(data, path):
    def measures(text):
        return {(n.value,n.unit):n.raw for n in numeric_expressions(text)
                if n.kind in {'quantity','count','shorthand'}}

    raw = path.read_bytes()
    copy = raw.decode('utf-8-sig')
    source = measures(data['copy'])
    claims = measures(copy)
    added = [raw_text for key,raw_text in claims.items() if key not in source]
    missing = [raw_text for key,raw_text in source.items() if key not in claims]
    return {'draft_sha256':digest(raw),'unmatched':added,'omitted':missing,
            'scope':'Measured values and units only. Check negations, scope and swapped conditions separately.'}


def save(data, folder):
    folder.mkdir()
    (folder/'matrix.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (folder/'source-copy.txt').write_text(data['copy']+'\n',encoding='utf8')
    summary = data['counts']
    card = f"""# Product-page evidence review

{len(data['matrix'])} buyer questions · {summary['supported']} with linked source lines · {summary['missing']} gaps · {summary['review']} held for review.

Coverage on selected questions only. Evidence assignments need editorial review.
No AI recommendation rate or cause was measured.

GEO for Ecommerce · [LS-Labs](https://lslabs.tw/)
"""
    (folder/'share.md').write_text(card,encoding='utf8')


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument('input')
    parser.add_argument('--draft',type=Path)
    parser.add_argument('--inspect',action='store_true')
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    try:
        path = Path(args.input)
        if args.inspect:
            if args.draft or args.out:
                parser.error('Inspect is separate from draft verification')
            result = snapshot(path)
        else:
            data = sys.stdin.buffer.read() if args.input=='-' else path.read_bytes()
            result = build(json.loads(data),path.parent)
            if args.draft:
                result['draft_check'] = drift(result,args.draft)
            if args.out:
                save(result,args.out)
        sys.stdout.write(json.dumps(result,ensure_ascii=False)+'\n')
        if result.get('draft_check',{}).get('unmatched'):
            raise SystemExit(1)
    except (KeyError,TypeError,ValueError,OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
