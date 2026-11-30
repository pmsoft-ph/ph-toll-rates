"""Builds toll_rates.json from a copy of the TRB toll-rate pages.

    python3 tools/build.py source/trb_YYYY-MM-DD.txt

The source file is the TRB tables as published (one block per page, cells
separated by "|", blank = no fee). When TRB changes a rate: save a new
source copy, bump VERSION, update the page's effective date in NETWORKS,
run this, check the diff and the warnings it prints, then commit.
"""
import json
import re
import sys

# Bump on every published change. The app only takes a file whose version
# is higher than the one it has.
VERSION = 5

TRB = 'https://trb.gov.ph/index.php/toll-rates/'

# One entry per TRB page. provider = which RFID sticker the plazas read.
NETWORKS = {
    'nlex-toll-rate': dict(id='nlex-sctex', name='NLEX-SCTEX', provider='easytrip', effective='2026-01-20', kind='matrix'),
    'slex-toll-rate': dict(id='skyway-slex-mcx', name='Skyway-SLEX-MCX', provider='autosweep', effective='2026-07-01', kind='matrix'),
    'metro-manila-skyway-stage-3': dict(id='skyway-3', name='Skyway Stage 3', provider='autosweep', effective='2021-07-01', kind='directional'),
    'nlex-slex-connector-road-toll-rate': dict(id='nlex-slex-connector', name='NLEX-SLEX Connector', provider='easytrip', effective='2024-10-15', kind='flat'),
    'naiax-expressway': dict(id='naiax', name='NAIAX', provider='autosweep', effective=None, kind='flat'),
    'star-tollway-toll-rate': dict(id='star', name='STAR Tollway', provider='autosweep', effective='2026-07-01', kind='matrix'),
    'tplex-toll-rate': dict(id='tplex', name='TPLEX', provider='autosweep', effective=None, kind='matrix'),
    'cavitex-toll-rate': dict(id='cavitex', name='CAVITEX', provider='easytrip', effective='2026-10-28', kind='matrix'),
    'calax': dict(id='calax', name='CALAX', provider='easytrip', effective='2026-08-09', kind='matrix'),
}

# TRB's column codes and spelling variants -> one plaza name per network.
NAMES = {
    'nlex-sctex': {
        'BWK': 'Balintawak', 'MIN': 'Mindanao Avenue', 'KAR': 'Karuhatan', 'VAL': 'Valenzuela',
        'MEY': 'Meycauayan', 'MAR': 'Marilao', 'CDV': 'Ciudad de Victoria', 'BOC': 'Bocaue',
        'TAM': 'Tambubong', 'BAL': 'Balagtas', 'STR': 'Sta. Rita', 'PUL': 'Pulilan',
        'SNM': 'San Simon', 'SNF': 'San Fernando', 'MXC': 'Mexico', 'ANG': 'Angeles', 'DAU': 'Dau',
        'TIPO/SFEX': 'Tipo/SFEX', 'DIN': 'Dinalupihan', 'FLOR': 'Floridablanca', 'PORAC': 'Porac',
        'CLARK S': 'Clark South', 'MAB': 'Mabalacat (Mabiga)', 'CLARK N': 'Clark North',
        'DOLORES': 'Dolores', 'N.CLARK C': 'Bamban (New Clark City)', 'CONC': 'Concepcion',
        'S. MIGUEL': 'San Miguel', 'TARLAC': 'Tarlac',
    },
    'skyway-slex-mcx': {
        'SKY': 'Skyway', 'MAG': 'Magallanes', 'C-5': 'C-5', 'BIC': 'Bicutan', 'SUC': 'Sucat',
        'ALA': 'Alabang', 'FIL': 'Filinvest', 'MCX': "Muntinlupa-Cavite X'way",
        'SUS HTS': 'Susana Heights', 'SNP': 'San Pedro', 'SWOODS': 'Southwoods', 'CAR': 'Carmona',
        'MAM': 'Mamplasan', 'STR': 'Sta. Rosa', 'ABI': 'ABI/Greenfield', 'CAB': 'Cabuyao',
        'SIL': 'Silangan', 'CAL': 'Calamba', 'STOMAS': 'Sto. Tomas',
    },
    'skyway-3': {
        'Quezon Ave.': 'Quezon Avenue', 'E.Rodriguez': 'E. Rodriguez',
        'Balintawak-A.Bonifacio': 'A.Bonifacio-Balintawak',
    },
    'tplex': {'Pozorrubbio': 'Pozorrubio'},
    # Greenfield is the Mamplasan interchange with SLEX; drivers know it by
    # both names.
    'calax': {'Sta-Rosa-Tagaytay': 'Sta. Rosa-Tagaytay', 'Greenfield': 'Greenfield/Mamplasan'},
    # TRB labels the Sucat plaza two ways in the same table (row vs column);
    # the fees match cell for cell, so it is one plaza. Named the way
    # drivers (and the plaza signs) call them.
    'cavitex': {
        'Sucat Road /Dr. A Santos Avenue': 'Parañaque/Sucat',
        'C5 Road Extension/C.P. Garcia': 'Parañaque/Sucat',
        'Zapote': 'Bacoor/Zapote',
    },
}

NOTES = {
    'nlex-sctex': [
        'One integrated matrix: a trip within NLEX and SCTEX pays once.',
        'Balintawak to Marilao is an open system: one flat fee whichever of those plazas you use.',
        'Tabang and Sta. Ines appear only as rows in the TRB table (no column of their own).',
        'TRB lists a fee from Tipo/SFEX to Tipo/SFEX (P47 class 1); kept as published.',
    ],
    'skyway-slex-mcx': ['One integrated matrix covering Skyway Stages 1-2, SLEX and MCX.'],
    'skyway-3': [
        'Fees differ by direction; only the published direction is listed.',
        'TRB table is dated 2021-07-01; check it is still current.',
        'Southbound Balintawak to Quezon Avenue is blank for classes 2 and 3 but P129 for class 1, as published.',
    ],
    'tplex': [
        'Class 3 Moncada to La Paz is P396 as published; the class 1 fee (P99) suggests about P297, so it may be a TRB typo.',
    ],
    'cavitex': [
        'Includes the CAVITEX-C5 Link (Merville, Taguig).',
        'Parañaque/Sucat is the C5 Road Extension/C.P. Garcia plaza (Sucat Road/Dr. A. Santos Ave).',
        'Trips to or from Kawit include the R-1 Extension increase of 28 Oct 2026 (P15/P31/P46 by class), which TRB\'s table (09 May 2026) does not show yet.',
    ],
}

# Road order where TRB's table doesn't give it (its CAVITEX columns jump
# between the C5 Link and the main line).
ORDER = {
    'cavitex': ['Kawit', 'Bacoor/Zapote', 'Parañaque/Sucat', 'Roxas Blvd.', 'Merville', 'Taguig'],
}

# Changes TRB has approved that its rate page doesn't show yet. Each adds
# a fixed amount per class to every trip to or from one plaza. Drop an
# entry once the TRB table itself includes it.
ADJUSTMENTS = [
    # CAVITEX R-1 Extension (Zapote-Kawit), final tranche, effective
    # 28 Oct 2026: class 1 P88 -> P103, class 2 P176 -> P207, class 3
    # P264 -> P310. Every Kawit trip crosses that section.
    dict(network='cavitex', plaza='Kawit', add={'1': 15, '2': 31, '3': 46}),
]


# Where one network's plaza leads straight onto another's, so a trip can
# carry on without leaving the expressways. Each pair is (network id,
# plaza) on both sides and works both ways. Only connections we are sure
# of are listed: a wrong one would add a fee the driver never pays.
LINKS = [
    (('skyway-slex-mcx', 'Skyway'), ('skyway-3', 'Buendia')),
    (('skyway-3', 'NLEX'), ('nlex-sctex', 'Balintawak')),
    (('skyway-slex-mcx', 'Sto. Tomas'), ('star', 'Sto. Tomas')),
    (('nlex-sctex', 'Tarlac'), ('tplex', 'La Paz')),
    (('calax', 'Greenfield/Mamplasan'), ('skyway-slex-mcx', 'Mamplasan')),
]


def num(cell):
    cell = cell.replace('P', '').replace(',', '').strip()
    try:
        v = float(cell)
    except ValueError:
        return None
    return int(v) if v == int(v) else v


def tables_of(block):
    out = []
    for t in re.findall(r'\[TABLE\]\n(.*?)\n\[/TABLE\]', block, re.S):
        out.append([line.split('|') for line in t.split('\n')])
    return out


def road_order(tables, name, seen):
    """Plazas in the order they sit along the road, for pick lists.

    TRB's column headers run along the road but leave out plazas that only
    appear as rows (e.g. NLEX's Tabang and Sta. Ines, or the last plaza of
    a lower-triangle table). Each of those goes right after the row above
    it; anything else (another table's extra plaza) goes at the end.
    """
    first = tables[0]
    order = []
    for c in first[0][1:]:
        if name(c) not in order:
            order.append(name(c))
    prev = None
    for r in first[1:]:
        p = name(r[0])
        if p not in order:
            order.insert(order.index(prev) + 1 if prev in order else 0, p)
        prev = p
    return order + [p for p in seen if p not in order]


def build(source_path):
    text = open(source_path, encoding='utf-8').read()
    blocks = {}
    for block in text.split('##### ')[1:]:
        key = block.split('\n', 1)[0].strip()
        blocks[key] = block
    networks, warnings = [], []
    for page, meta in NETWORKS.items():
        if page not in blocks:
            warnings.append(f'{page}: missing from source')
            continue
        tables = tables_of(blocks[page])
        names = NAMES.get(meta['id'], {})
        name = lambda s: names.get(s.strip(), s.strip())
        net = dict(meta, source=TRB + page)
        if meta['kind'] == 'flat':
            if meta['id'] == 'naiax':
                rows = tables[0][1:]
                net['options'] = [{'name': r[0], 'fees': {str(c): num(r[c]) for c in (1, 2, 3)}} for r in rows]
            else:
                net['options'] = [{'name': 'Any trip', 'fees': {r[0].split()[-1]: num(r[1]) for r in tables[0]}}]
        else:
            fees, plazas = {}, []
            per_class = 2 if meta['kind'] == 'directional' else 1
            for i, t in enumerate(tables):
                cls = str(i // per_class + 1)
                cols = [name(c) for c in t[0]]
                for r in t[1:]:
                    a = name(r[0])
                    for j, cell in enumerate(r[1:], 1):
                        v = num(cell)
                        if v is None or j >= len(cols):
                            continue
                        b = cols[j]
                        for p in (a, b):
                            if p not in plazas:
                                plazas.append(p)
                        pairs = [(a, b)] if meta['kind'] == 'directional' else [(a, b), (b, a)]
                        for x, y in pairs:
                            old = fees.setdefault(cls, {}).setdefault(x, {}).get(y)
                            if old is not None and old != v:
                                warnings.append(f'{meta["id"]} class {cls}: {x} -> {y} is both {old} and {v}')
                            fees[cls][x][y] = v
            for adj in ADJUSTMENTS:
                if adj['network'] != meta['id']:
                    continue
                if adj['plaza'] not in plazas:
                    warnings.append(f'adjustment: {adj["plaza"]} is not a plaza of {meta["id"]}')
                for cls, add in adj['add'].items():
                    for x, byExit in fees.get(cls, {}).items():
                        for y in byExit:
                            if adj['plaza'] in (x, y):
                                byExit[y] += add
            net['plazas'] = road_order(tables, name, plazas)
            if meta['id'] in ORDER:
                if sorted(ORDER[meta['id']]) != sorted(net['plazas']):
                    warnings.append(f'{meta["id"]}: ORDER does not list its plazas')
                else:
                    net['plazas'] = ORDER[meta['id']]
            net['fees'] = fees
        if meta['id'] in NOTES:
            net['notes'] = NOTES[meta['id']]
        networks.append(net)
    doc = {
        'version': VERSION,
        'source': TRB,
        'sourceCopy': source_path.split('/')[-1],
        'currency': 'PHP',
        'vatInclusive': True,
        'classes': {
            '1': 'Cars, jeepneys, pick-ups, vans; 2 axles, up to 7 ft',
            '2': 'Buses, 2-axle trucks over 7 ft, light vehicles with more than 2 axles',
            '3': 'Trucks with 3 or more axles over 7 ft',
        },
        'howFeesAdd': 'Look up entry and exit within one network. A trip across networks pays each network for its own part.',
        'networks': networks,
        'links': [],
    }
    plazas = {n['id']: set(n.get('plazas', [])) for n in networks}
    for a, b in LINKS:
        for net, plaza in (a, b):
            if plaza not in plazas.get(net, ()):
                warnings.append(f'link: {plaza} is not a plaza of {net}')
        doc['links'].append([{'network': a[0], 'plaza': a[1]}, {'network': b[0], 'plaza': b[1]}])
    return doc, warnings


if __name__ == '__main__':
    doc, warnings = build(sys.argv[1])
    with open('toll_rates.json', 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    for w in warnings:
        print('WARNING', w)
    print(f'version {doc["version"]}: ' + ', '.join(f'{n["name"]} ({len(n.get("plazas", n.get("options", [])))})' for n in doc['networks']))
