# PH toll rates

Philippine expressway toll fees from the Toll Regulatory Board's published
matrices, as one JSON file for apps to download.

- **Data:** [`toll_rates.json`](toll_rates.json)
- **Source:** <https://trb.gov.ph/index.php/toll-rates/>, VAT inclusive.
  The copy each version was built from is in [`source/`](source).
- Where TRB publishes nothing, a few fees come from
  [Toll PH](https://toll.ph) and are noted in each network's `notes`: the
  NLEX Harbor Link, and Skyway Stage 3 entries and exits added after TRB's
  2021 table. `tools/build.py` lists every fee that isn't TRB's as printed
  (`CORRECTIONS`, `FROM_REVERSE`, `FROM_TOLL_PH`, `TOLL_PH_NETWORKS`).
- Not affiliated with the TRB or any toll operator. Check the TRB pages
  before relying on a fee.

## Format

```jsonc
{
  "version": 1,                 // goes up on every change
  "networks": [
    {
      "id": "nlex-sctex",
      "provider": "easytrip",   // or "autosweep"
      "effective": "2026-01-20",// null when TRB gives none
      "kind": "matrix",         // "matrix" | "directional" | "flat"
      "plazas": ["Mindanao Avenue", "Balintawak", ...],
      "roads": { "Balintawak": "NLEX", "Tarlac": "SCTEX" }, // optional
      "fees": { "1": { "Balintawak": { "Sta. Ines": 440, ... } } },
      "notes": ["..."]
    }
  ]
}
```

- `roads`: which road each plaza is on, for tables that cover several
  (NLEX-SCTEX, Skyway-SLEX-MCX). Missing = the network's own name.
- `matrix`: same fee both ways; `fees[class][entry][exit]`.
- `directional`: only the listed direction has a fee (Skyway Stage 3,
  NAIAX).
- `flat`: `options[].fees[class]`, no entry/exit. None at the moment: TRB
  prices NAIAX and the NLEX-SLEX Connector this way, but `PLAZA_TRIPS` in
  `tools/build.py` matches each plaza-to-plaza trip to one of TRB's fees
  (plazas as Toll PH lists them), so they come out as `directional` and
  `matrix`. Their TRB `options` are kept in the file for reference.
- New kinds or vehicle classes: the RFID PH app skips a network whose
  `kind` it doesn't know, and fees for a class it doesn't know, and still
  uses the rest of the file. Anything else malformed makes it keep the copy
  it already has.
- **Across networks the fees add up:** a trip from SLEX onto STAR pays the
  SLEX part and the STAR part.
- `links`: pairs of `{network, plaza}` where one network leads straight onto
  another (e.g. SLEX Sto. Tomas and STAR Sto. Tomas), both ways. Apps use them
  to route a trip across networks. Only connections we're sure of are listed
  (`LINKS` in `tools/build.py`).

## Updating

1. Save the TRB tables as `source/trb_YYYY-MM-DD.txt` (same layout as the
   existing copy).
2. In `tools/build.py`, bump `VERSION` and set the changed page's
   `effective` date.
3. If TRB approved a change its page doesn't show yet, add it to
   `ADJUSTMENTS` (and remove it once the table catches up).
4. `python3 tools/build.py source/trb_YYYY-MM-DD.txt`, read any warnings,
   check the diff, commit and push.
