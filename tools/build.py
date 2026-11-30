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
VERSION = 12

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
        'ALA': 'Alabang', 'FIL': 'Filinvest', 'MCX': "Muntinlupa-Cavite Expressway",
        "Muntinlupa-Cavite X'way": 'Muntinlupa-Cavite Expressway',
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
        'Southbound Balintawak to Quezon Avenue is blank for classes 2 and 3 (P129 for class 1); those two take the northbound fee, P258/P387, as Toll PH does.',
        'Quirino and Plaza Azul/Nagtahan southbound to Buendia are not in TRB\'s table; they take the northbound fee, P105/P210/P315, as Toll PH does.',
        'Quirino northbound to Quezon Avenue, A.Bonifacio-Balintawak or NLEX is not in TRB\'s table; P264/P528/P792 is Toll PH\'s fee (the same as from Buendia).',
    ],
    'tplex': [
        'Class 3 Moncada to La Paz is P297 here; TRB publishes P396, which looks like a typo (class 3 is three times class 1, P99, on every other TPLEX trip).',
    ],
    'naiax': [
        'TRB gives only a Short Segment and a Full fee; which plaza-to-plaza trip is which follows Toll PH.',
    ],
    'nlex-slex-connector': [
        'TRB gives one fee for any trip; it applies between any two plazas.',
        'Reaches NLEX through the NLEX Harbor Link (C-3 Road/5th Ave.), whose fees TRB does not publish; see that network.',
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
    'skyway-slex-mcx': ['Skyway', 'Magallanes', 'C-5', 'Merville', 'Bicutan', 'Sucat', 'Alabang',
                        'Filinvest', "Muntinlupa-Cavite Expressway", 'Susana Heights', 'San Pedro',
                        'Southwoods', 'Carmona', 'Mamplasan', 'Sta. Rosa', 'ABI/Greenfield',
                        'Cabuyao', 'Silangan', 'Calamba', 'Sto. Tomas'],
    'cavitex': ['Kawit', 'Bacoor/Zapote', 'Parañaque/Sucat', 'Roxas Blvd.', 'Merville', 'Taguig'],
}

# TRB prices NAIAX and the NLEX-SLEX Connector by trip type only ("Short
# Segment"/"Full", or one fee for any trip), with no plazas. To let apps
# pick them as an entry or exit, each plaza-to-plaza trip below is matched
# to one of TRB's fees. The plazas and which trip is which come from
# Toll PH (toll.ph/matrix, Nov 2026); the peso amounts stay TRB's.
# (entry, exit, TRB option name, also the other way round)
PLAZA_TRIPS = {
    'naiax': dict(
        plazas=['Skyway-NAIAX Interchange', 'Andrews Ave./Terminal 3', 'Aurora Blvd. (Tramo)', 'NAIA Terminal 1', 'NAIA Terminal 2', 'NAIA Terminal 3', 'Entertainment City', 'Macapagal Blvd.', 'CAVITEX'],
        trips=[
            ('Skyway-NAIAX Interchange', 'Andrews Ave./Terminal 3', 'Short Segment', True),
            ('Skyway-NAIAX Interchange', 'NAIA Terminal 1', 'Full', True),
            ('Skyway-NAIAX Interchange', 'NAIA Terminal 2', 'Full', True),
            ('Skyway-NAIAX Interchange', 'Entertainment City', 'Full', True),
            ('Skyway-NAIAX Interchange', 'Macapagal Blvd.', 'Full', True),
            ('Skyway-NAIAX Interchange', 'CAVITEX', 'Full', True),
            ('Andrews Ave./Terminal 3', 'NAIA Terminal 1', 'Full', True),
            ('Andrews Ave./Terminal 3', 'NAIA Terminal 2', 'Full', True),
            ('Andrews Ave./Terminal 3', 'CAVITEX', 'Full', True),
            ('Andrews Ave./Terminal 3', 'Entertainment City', 'Full', True),
            ('Andrews Ave./Terminal 3', 'Macapagal Blvd.', 'Full', True),
            ('NAIA Terminal 1', 'Macapagal Blvd.', 'Short Segment', True),
            ('NAIA Terminal 1', 'Entertainment City', 'Short Segment', True),
            ('NAIA Terminal 1', 'CAVITEX', 'Short Segment', True),
            ('NAIA Terminal 2', 'Macapagal Blvd.', 'Short Segment', True),
            ('NAIA Terminal 2', 'Entertainment City', 'Short Segment', True),
            ('NAIA Terminal 2', 'CAVITEX', 'Short Segment', True),
            ('NAIA Terminal 1', 'NAIA Terminal 3', 'Full', False),
            ('NAIA Terminal 2', 'NAIA Terminal 3', 'Full', False),
            ('CAVITEX', 'NAIA Terminal 3', 'Full', False),
            ('Entertainment City', 'NAIA Terminal 3', 'Full', False),
            ('Macapagal Blvd.', 'NAIA Terminal 3', 'Full', False),
            ('Aurora Blvd. (Tramo)', 'NAIA Terminal 1', 'Full', False),
            ('Aurora Blvd. (Tramo)', 'CAVITEX', 'Full', False),
            ('Aurora Blvd. (Tramo)', 'Macapagal Blvd.', 'Full', False),
            ('Aurora Blvd. (Tramo)', 'NAIA Terminal 2', 'Full', False),
            ('Aurora Blvd. (Tramo)', 'Entertainment City', 'Full', False),
        ],
    ),
    'nlex-slex-connector': dict(
        plazas=['C-3 Road/5th Ave.', 'España', 'Magsaysay'],
        trips=[
            ('Magsaysay', 'España', 'Any trip', True),
            ('Magsaysay', 'C-3 Road/5th Ave.', 'Any trip', True),
            ('España', 'C-3 Road/5th Ave.', 'Any trip', True),
        ],
    ),
}

# Which road each plaza is on, where one TRB table covers several
# (apps show this instead of the table's combined name). Plazas not
# listed are on the network's own road.
ROADS = {
    'nlex-sctex': {
        'NLEX': ['Balintawak', 'Mindanao Avenue', 'Karuhatan', 'Valenzuela', 'Meycauayan',
                 'Marilao', 'Ciudad de Victoria', 'Bocaue', 'Tambubong', 'Balagtas', 'Tabang',
                 'Sta. Rita', 'Pulilan', 'San Simon', 'San Fernando', 'Mexico', 'Angeles', 'Dau',
                 'Sta. Ines'],
        'SCTEX': ['Tipo/SFEX', 'Dinalupihan', 'Floridablanca', 'Porac', 'Clark South',
                  'Mabalacat (Mabiga)', 'Clark North', 'Dolores', 'Bamban (New Clark City)',
                  'Concepcion', 'San Miguel', 'Tarlac'],
    },
    'skyway-slex-mcx': {
        'Skyway': ['Skyway'],
        'MCX': ["Muntinlupa-Cavite Expressway"],
        'SLEX': ['Magallanes', 'C-5', 'Merville', 'Bicutan', 'Sucat', 'Alabang', 'Filinvest',
                 'Susana Heights', 'San Pedro', 'Southwoods', 'Carmona', 'Mamplasan', 'Sta. Rosa',
                 'ABI/Greenfield', 'Cabuyao', 'Silangan', 'Calamba', 'Sto. Tomas'],
    },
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


# Trips TRB's directional table leaves out, priced as the same trip the
# other way, for the classes that have no fee. Only where every other
# priced pair on that page costs the same both ways. Drop an entry once
# TRB's table has the fees.
FROM_REVERSE = [
    # Skyway Stage 3 southbound Balintawak to Quezon Avenue: P129 for
    # class 1, blank for classes 2 and 3. Northbound is P129/P258/P387.
    dict(network='skyway-3', entry='A.Bonifacio-Balintawak', exit='Quezon Avenue'),
    # Skyway Stage 3 southbound entry at Quirino, opened after TRB's 2021
    # table (Toll PH added it on 21 Jul 2026, at the northbound fee):
    # Buendia to Quirino is P105/P210/P315.
    dict(network='skyway-3', entry='Quirino', exit='Buendia'),
    # Southbound entry at Plaza Azul/Nagtahan, likewise: Toll PH prices
    # Nagtahan to Buendia at the northbound fee, P105/P210/P315.
    dict(network='skyway-3', entry='Plaza Azul/Nagtahan', exit='Buendia'),
]


# Fees TRB's table doesn't have at all, taken from Toll PH (toll.ph,
# data of 8 Nov 2026). Each is skipped with a warning if TRB's table
# ever lists that trip, so TRB's own fee wins.
FROM_TOLL_PH = [
    # Skyway Stage 3 northbound entry at Quirino: the full Buendia fee,
    # as from Buendia itself.
    dict(network='skyway-3', entry='Quirino', exit='Quezon Avenue', fees={'1': 264, '2': 528, '3': 792}),
    dict(network='skyway-3', entry='Quirino', exit='A.Bonifacio-Balintawak', fees={'1': 264, '2': 528, '3': 792}),
    dict(network='skyway-3', entry='Quirino', exit='NLEX', fees={'1': 264, '2': 528, '3': 792}),
    # And a southbound exit at Quirino, at the same fee.
    dict(network='skyway-3', entry='Quezon Avenue', exit='Quirino', fees={'1': 264, '2': 528, '3': 792}),
    dict(network='skyway-3', entry='A.Bonifacio-Balintawak', exit='Quirino', fees={'1': 264, '2': 528, '3': 792}),
    dict(network='skyway-3', entry='NLEX', exit='Quirino', fees={'1': 264, '2': 528, '3': 792}),
]


# Networks TRB publishes no page for, taken whole from Toll PH (toll.ph,
# data of 8 Nov 2026), and placed after the network named in `after`.
# Each trip in `trips` is (plaza, plaza, {class: fee}) and works both ways.
_HARBOR = {'1': 79, '2': 199, '3': 238}
TOLL_PH_NETWORKS = [
    dict(
        after='nlex-slex-connector',
        meta=dict(id='nlex-harbor-link', name='NLEX Harbor Link', provider='easytrip', effective=None, kind='matrix'),
        source='https://toll.ph/matrix',
        plazas=['Karuhatan/Valenzuela', 'Harbor Link Interchange', 'C-3 Road/5th Ave.', 'Malabon/Dagat-Dagatan', 'R-10/Port of Manila'],
        trips=[
            ('Karuhatan/Valenzuela', 'C-3 Road/5th Ave.', _HARBOR),
            ('Karuhatan/Valenzuela', 'Malabon/Dagat-Dagatan', _HARBOR),
            ('Karuhatan/Valenzuela', 'R-10/Port of Manila', _HARBOR),
            # Toll PH has P0 for class 1 here, against P199/P238 for
            # classes 2 and 3 - the same as from Karuhatan/Valenzuela,
            # whose class 1 fee is P79.
            ('Harbor Link Interchange', 'C-3 Road/5th Ave.', _HARBOR),
            ('Harbor Link Interchange', 'R-10/Port of Manila', _HARBOR),
        ],
        notes=[
            'TRB publishes no Harbor Link page; plazas and fees are Toll PH\'s (toll.ph, 8 Nov 2026).',
            'Toll PH has P0 for class 1 from Harbor Link Interchange; P79 here, the same as from Karuhatan/Valenzuela (classes 2 and 3 match it too).',
            'Toll PH lists no fee from Harbor Link Interchange to Malabon/Dagat-Dagatan, nor between C-3, Malabon and R-10.',
        ],
    ),
]


# Fees TRB publishes that are plainly typos, each replaced with the fee
# its class pattern gives. `published` is what TRB shows: if TRB changes
# that cell, the build warns and the entry should be dropped.
CORRECTIONS = [
    # TPLEX class 3 is exactly three times class 1 on every other trip;
    # Moncada-La Paz is P99 for class 1, so P297, not P396.
    dict(network='tplex', cls='3', entry='Moncada', exit='La Paz', published=396, fee=297),
]


# Where one network's plaza leads straight onto another's, so a trip can
# carry on without leaving the expressways. Each pair is (network id,
# plaza) on both sides and works both ways. Only connections we are sure
# of are listed: a wrong one would add a fee the driver never pays.
LINKS = [
    (('skyway-slex-mcx', 'Skyway'), ('skyway-3', 'Buendia')),
    # The Harbor Link's two ends, as Toll PH links them.
    (('nlex-harbor-link', 'Harbor Link Interchange'), ('nlex-sctex', 'Karuhatan')),
    (('nlex-harbor-link', 'C-3 Road/5th Ave.'), ('nlex-slex-connector', 'C-3 Road/5th Ave.')),
    (('skyway-3', 'NLEX'), ('nlex-sctex', 'Balintawak')),
    (('skyway-slex-mcx', 'Sto. Tomas'), ('star', 'Sto. Tomas')),
    (('nlex-sctex', 'Tarlac'), ('tplex', 'La Paz')),
    (('calax', 'Greenfield/Mamplasan'), ('skyway-slex-mcx', 'Mamplasan')),
    # TRB's "Skyway" plaza charges the same as Toll PH's Skyway-NAIAX
    # Interchange, fee for fee.
    (('naiax', 'Skyway-NAIAX Interchange'), ('skyway-slex-mcx', 'Skyway')),
    (('naiax', 'CAVITEX'), ('cavitex', 'Roxas Blvd.')),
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
            for fix in CORRECTIONS:
                if fix['network'] != meta['id']:
                    continue
                pairs = [(fix['entry'], fix['exit'])]
                if meta['kind'] != 'directional':
                    pairs.append((fix['exit'], fix['entry']))
                for x, y in pairs:
                    row = fees.get(fix['cls'], {}).get(x, {})
                    if row.get(y) != fix['published']:
                        warnings.append(f'correction: TRB now has {row.get(y)} for {x} -> {y} class {fix["cls"]} on {meta["id"]}, not {fix["published"]}')
                        continue
                    row[y] = fix['fee']
            for gap in FROM_REVERSE:
                if gap['network'] != meta['id']:
                    continue
                filled = False
                for cls, byEntry in fees.items():
                    row = byEntry.setdefault(gap['entry'], {})
                    back = byEntry.get(gap['exit'], {}).get(gap['entry'])
                    if gap['exit'] not in row and back is not None:
                        row[gap['exit']] = back
                        filled = True
                if not filled:
                    warnings.append(f'from reverse: nothing to fill for {gap["entry"]} -> {gap["exit"]} on {meta["id"]}')
            for extra in FROM_TOLL_PH:
                if extra['network'] != meta['id']:
                    continue
                for p in (extra['entry'], extra['exit']):
                    if p not in plazas:
                        warnings.append(f'from Toll PH: {p} is not a plaza of {meta["id"]}')
                for cls, fee in extra['fees'].items():
                    row = fees.setdefault(cls, {}).setdefault(extra['entry'], {})
                    if extra['exit'] in row:
                        warnings.append(f'from Toll PH: TRB now has {extra["entry"]} -> {extra["exit"]} class {cls} ({row[extra["exit"]]}); drop the entry')
                        continue
                    row[extra['exit']] = fee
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
        if meta['id'] in PLAZA_TRIPS:
            spec = PLAZA_TRIPS[meta['id']]
            by_name = {o['name']: o['fees'] for o in net['options']}
            fees = {}
            for a, b, option, both in spec['trips']:
                if option not in by_name or a not in spec['plazas'] or b not in spec['plazas']:
                    warnings.append(f'{meta["id"]}: bad trip {a} -> {b} ({option})')
                    continue
                for cls, fee in by_name[option].items():
                    for x, y in [(a, b), (b, a)] if both else [(a, b)]:
                        fees.setdefault(cls, {}).setdefault(x, {})[y] = fee
            one_way = any(not both for *_, both in spec['trips'])
            net['kind'] = 'directional' if one_way else 'matrix'
            net['plazas'] = spec['plazas']
            net['fees'] = fees
        if meta['id'] in ROADS:
            roads = {p: road for road, ps in ROADS[meta['id']].items() for p in ps}
            for p in set(roads) ^ set(net['plazas']):
                warnings.append(f'{meta["id"]}: ROADS and plazas differ at {p}')
            net['roads'] = {p: roads[p] for p in net['plazas'] if p in roads}
        if meta['id'] in NOTES:
            net['notes'] = NOTES[meta['id']]
        networks.append(net)
    for extra in TOLL_PH_NETWORKS:
        net = dict(extra['meta'], source=extra['source'], plazas=list(extra['plazas']))
        fees = {}
        for a, b, by_class in extra['trips']:
            for p in (a, b):
                if p not in net['plazas']:
                    warnings.append(f'{net["id"]}: {p} is not one of its plazas')
            for cls, fee in by_class.items():
                fees.setdefault(cls, {}).setdefault(a, {})[b] = fee
                fees[cls].setdefault(b, {})[a] = fee
        net['fees'] = fees
        net['notes'] = extra['notes']
        at = next((i + 1 for i, n in enumerate(networks) if n['id'] == extra['after']), len(networks))
        networks.insert(at, net)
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
