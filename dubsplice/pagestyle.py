"""Gemeinsames Aussehen der Berichte (Bericht, Schnittbericht): Farben, Schrift, Kopf, Zeitmarken. Hell und dunkel wie im Browser."""

BASE = """
:root{color-scheme:light dark;--page:#f3f4f5;--sheet:#fff;--line:#d9dcdf;--ink:#0a0a0a;--soft:#5b6167;--track:#1b1d1f;--sig:#ffc400;--mid:#9aa1a8;--band:#e3e5e8}
@media(prefers-color-scheme:dark){:root{--page:#161718;--sheet:#1f2123;--line:#34383b;--ink:#f2f3f4;--soft:#a4aab0;--track:#d5d8db;--mid:#6b7278;--band:#2b2e31}}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 "Avenir Next","Segoe UI Variable Text","Segoe UI","Noto Sans",sans-serif}
main{max-width:76rem;margin:0 auto;padding:2.5rem 1.5rem 5rem}h1,h2,h3,.num{font-family:"DIN Alternate",Bahnschrift,"Avenir Next","Segoe UI",sans-serif;font-weight:700;margin:0}
h1{font-size:2.1rem;line-height:1.15;text-wrap:balance}h1 span{color:var(--soft);font-weight:400}p{margin:0}.soft,small{color:var(--soft)}
.lead{font-size:1.2rem;line-height:1.45;max-width:46rem;margin:.8rem 0 0}.files{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:.25rem 1.25rem;margin:1.5rem 0 0;padding-top:1rem;border-top:1px solid var(--line)}.files dt{font-weight:600}.files dd{margin:0;overflow-wrap:anywhere}.files dd:nth-of-type(even){font-variant-numeric:tabular-nums;text-align:right}
.ticks{position:relative;height:1.4rem;font-size:.8125rem;color:var(--soft);font-variant-numeric:tabular-nums}.ticks span{position:absolute;padding-left:.3rem;border-left:1px solid var(--line);white-space:nowrap}
.key{display:flex;flex-wrap:wrap;gap:.3rem 1.5rem;font-size:.875rem;color:var(--soft);margin-top:.6rem}.key span::before{content:"";display:inline-block;width:1rem;height:.7rem;margin-right:.45rem;background:var(--c)}
:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
"""
