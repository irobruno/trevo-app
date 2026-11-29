"""Atualiza data/lotofacil.json com os resultados oficiais da Lotofácil.

Fontes (na ordem): API pública loteriascaixa-api (todos os concursos de uma vez)
e, como reserva, a API do portal de loterias da Caixa (um concurso por vez).
Formato de cada sorteio: [concurso, "AAAA-MM-DD", "0102...25" (15 dezenas ordenadas),
ganhadores15, premio15, ganhadores14, premio14]
"""
import json, os, sys, time, urllib.request

PATH = os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'lotofacil.json')
UA = {'User-Agent': 'Mozilla/5.0 (trevo-app; +https://github.com/irobruno)', 'Accept': 'application/json'}


def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def iso(d):
    if not d:
        return None
    d = d.strip()[:10]
    if '/' in d:
        dd, mm, yy = d.split('/')
        return f'{yy}-{mm}-{dd}'
    return d


def faixa(lst, n, key_desc, key_w, key_v):
    for p in lst or []:
        desc = str(p.get(key_desc, ''))
        if desc.startswith(str(n)):
            return int(p.get(key_w) or 0), float(p.get(key_v) or 0)
    return None, None


def row(numero, data, dezenas, rateio, kd, kw, kv):
    nums = sorted(int(x) for x in dezenas)
    if len(nums) != 15:
        return None
    w15, p15 = faixa(rateio, 15, kd, kw, kv)
    w14, p14 = faixa(rateio, 14, kd, kw, kv)
    return [int(numero), iso(data), ''.join(f'{n:02d}' for n in nums), w15, p15, w14, p14]


def from_heroku():
    data = get('https://loteriascaixa-api.herokuapp.com/api/lotofacil', timeout=90)
    out, nxt = {}, None
    for c in data:
        r = row(c['concurso'], c.get('data'), c.get('dezenas') or [], c.get('premiacoes'),
                'descricao', 'ganhadores', 'valorPremio')
        if r:
            out[r[0]] = r
    last = max(data, key=lambda c: c['concurso'])
    nxt = {'concurso': last.get('proximoConcurso'), 'data': iso(last.get('dataProximoConcurso')),
           'estimativa': last.get('valorEstimadoProximoConcurso'), 'acumulou': last.get('acumulou')}
    return out, nxt


CAIXA = 'https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil'


def caixa_row(c):
    return row(c['numero'], c.get('dataApuracao'), c.get('listaDezenas') or c.get('dezenasSorteadasOrdemSorteio') or [],
               c.get('listaRateioPremio'), 'descricaoFaixa', 'numeroDeGanhadores', 'valorPremio')


def from_caixa(existing, limit=400):
    latest = get(CAIXA)
    out = {}
    r = caixa_row(latest)
    if r:
        out[r[0]] = r
    nxt = {'concurso': latest.get('numeroConcursoProximo'), 'data': iso(latest.get('dataProximoConcurso')),
           'estimativa': latest.get('valorEstimadoProximoConcurso'), 'acumulou': latest.get('acumulado')}
    top = latest['numero']
    # concursos que faltam ou estão sem data (preenche aos poucos)
    todo = [n for n in range(top - 1, 0, -1) if n not in existing or not existing[n][1]][:limit]
    for n in todo:
        try:
            r = caixa_row(get(f'{CAIXA}/{n}', timeout=20))
            if r:
                out[r[0]] = r
        except Exception as e:
            print('caixa', n, e)
        time.sleep(0.25)
    return out, nxt


def main():
    db = json.load(open(PATH))
    existing = {r[0]: r for r in db['draws']}
    before = json.dumps(db, sort_keys=True)
    new, nxt, src = None, None, None
    for name, fn in (('loteriascaixa-api', from_heroku), ('caixa', lambda: from_caixa(existing))):
        try:
            new, nxt = fn()
            src = name
            print(f'{name}: {len(new)} concursos')
            if new:
                break
        except Exception as e:
            print(f'{name} falhou: {e}')
    if not new:
        print('Nenhuma fonte respondeu.')
        sys.exit(0)
    for n, r in new.items():
        old = existing.get(n)
        if old and old[2] != r[2]:
            print(f'aviso: concurso {n} diferente na fonte, mantendo a fonte')
        existing[n] = r
    db['draws'] = [existing[k] for k in sorted(existing)]
    db['next'] = nxt
    db['source'] = src
    if json.dumps(db, sort_keys=True) != before:
        db['updated'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        json.dump(db, open(PATH, 'w'), separators=(',', ':'), ensure_ascii=False)
        print('atualizado:', db['draws'][-1][0])
    else:
        print('sem novidades')


if __name__ == '__main__':
    main()
