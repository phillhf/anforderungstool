"""Kleiner Test-Shop für Punchout (OCI und cXML) – nur zum Ausprobieren, kein echter Shop.

  python werkzeuge/testshop.py [PORT]        (Standard 8490)

Im Anforderungstool einen Katalog „Punchout-Shop“ anlegen:
  OCI:   Adresse http://localhost:8490/oci          Benutzer/Passwort beliebig
  cXML:  Adresse http://localhost:8490/cxml/setup   Identitäten und Shared Secret beliebig
Dann in einer neuen Anforderung den Katalog wählen und „Zum Shop“ klicken.
"""

from __future__ import annotations

import html
import re
import secrets
import sys
from urllib.parse import parse_qsl

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

ARTIKEL = [
    ("BS-100", "Bürostuhl ergonomisch, schwarz", 289.00, "ST"),
    ("TL-20", "Tischleuchte LED", 49.90, "ST"),
    ("KP-500", "Kopierpapier A4, 500 Blatt", 4.79, "PAK"),
    ("HD-1L", "Händedesinfektion 1 Liter", 7.35, "FL"),
    ("MO-24", "Monitor 24 Zoll", 159.00, "ST"),
]
SITZUNGEN: dict[str, str] = {}  # cXML: Sitzung → BrowserFormPost-Adresse

app = FastAPI(title="Test-Shop")


def _seite(rueckgabe: str, art: str, extra: str = "") -> HTMLResponse:
    zeilen = "".join(f"""<tr><td>{html.escape(n)}</td><td>{html.escape(nr)}</td><td style="text-align:right">{p:.2f} €</td>
        <td><input type="number" min="0" value="0" data-nr="{nr}" data-name="{html.escape(n)}" data-preis="{p}" data-einheit="{e}"></td></tr>"""
                     for nr, n, p, e in ARTIKEL)
    return HTMLResponse(f"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Test-Shop</title>
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:30px auto;padding:0 16px}}
table{{border-collapse:collapse;width:100%}}td,th{{padding:6px;border-bottom:1px solid #ddd;text-align:left}}input{{width:70px}}
button{{margin-top:16px;padding:10px 18px;background:#b45309;color:#fff;border:0;border-radius:6px;font-size:1rem;cursor:pointer}}
.band{{background:#b45309;color:#fff;padding:8px 12px;border-radius:6px}}</style></head><body>
<p class="band">Test-Shop ({art}) – nur zum Ausprobieren</p><h1>Sortiment</h1>
<table><tr><th>Artikel</th><th>Art.-Nr.</th><th>Preis</th><th>Menge</th></tr>{zeilen}</table>
<form id="f" method="post" action="{html.escape(rueckgabe)}"></form>
<button id="los">Warenkorb ins Anforderungstool übertragen</button>
<script>
const art = "{art}";
document.getElementById("los").onclick = () => {{
  const f = document.getElementById("f");
  const feld = (n, v) => {{ const i = document.createElement("input"); i.type = "hidden"; i.name = n; i.value = v; f.append(i); }};
  const gewaehlt = [...document.querySelectorAll("input[data-nr]")].filter((i) => Number(i.value) > 0);
  if (art === "OCI") {{
    gewaehlt.forEach((i, n) => {{
      const k = n + 1;
      feld(`NEW_ITEM-DESCRIPTION[${{k}}]`, i.dataset.name); feld(`NEW_ITEM-QUANTITY[${{k}}]`, i.value);
      feld(`NEW_ITEM-UNIT[${{k}}]`, i.dataset.einheit); feld(`NEW_ITEM-PRICE[${{k}}]`, i.dataset.preis);
      feld(`NEW_ITEM-PRICEUNIT[${{k}}]`, "1"); feld(`NEW_ITEM-CURRENCY[${{k}}]`, "EUR"); feld(`NEW_ITEM-VENDORMAT[${{k}}]`, i.dataset.nr);
    }});
  }} else {{
    const items = gewaehlt.map((i, n) => `<ItemIn quantity="${{i.value}}" lineNumber="${{n + 1}}"><ItemID><SupplierPartID>${{i.dataset.nr}}</SupplierPartID></ItemID>
      <ItemDetail><UnitPrice><Money currency="EUR">${{i.dataset.preis}}</Money></UnitPrice><Description xml:lang="de">${{i.dataset.name}}</Description>
      <UnitOfMeasure>${{i.dataset.einheit}}</UnitOfMeasure></ItemDetail></ItemIn>`).join("");
    feld("cxml-urlencoded", `<?xml version="1.0"?><cXML><Message><PunchOutOrderMessage><BuyerCookie>{extra}</BuyerCookie>${{items}}</PunchOutOrderMessage></Message></cXML>`);
  }}
  f.submit();
}};
</script></body></html>""")


async def _felder(request: Request) -> dict[str, str]:
    felder = dict(parse_qsl(request.url.query))
    felder.update(parse_qsl((await request.body()).decode("utf-8", "replace")))
    return felder


@app.api_route("/oci", methods=["GET", "POST"])
async def oci(request: Request):
    f = await _felder(request)
    if not f.get("HOOK_URL"):
        return HTMLResponse("HOOK_URL fehlt", status_code=400)
    return _seite(f["HOOK_URL"], "OCI")


@app.post("/cxml/setup")
async def cxml_setup(request: Request):
    xml = (await request.body()).decode("utf-8", "replace")
    m = re.search(r"<BrowserFormPost>\s*<URL>(.*?)</URL>", xml, re.S)
    cookie = re.search(r"<BuyerCookie>(.*?)</BuyerCookie>", xml, re.S)
    if not m:
        return Response('<cXML><Response><Status code="400" text="BrowserFormPost fehlt"/></Response></cXML>', media_type="text/xml")
    sid = secrets.token_hex(8)
    SITZUNGEN[sid] = (html.unescape(m.group(1).strip()), cookie.group(1) if cookie else "")
    basis = str(request.base_url).rstrip("/")
    return Response(f"""<?xml version="1.0"?><cXML><Response><Status code="200" text="OK"/>
<PunchOutSetupResponse><StartPage><URL>{basis}/cxml/shop/{sid}</URL></StartPage></PunchOutSetupResponse></Response></cXML>""",
                    media_type="text/xml")


@app.get("/cxml/shop/{sid}")
def cxml_shop(sid: str):
    if sid not in SITZUNGEN:
        return HTMLResponse("Sitzung unbekannt", status_code=404)
    ziel, cookie = SITZUNGEN.pop(sid)
    return _seite(ziel, "cXML", html.escape(cookie))


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8490)
