#!/usr/bin/env python3
"""CNX Toolkit in je browser: switches onboarden (importbestand voor new Central) en overrides controleren.

  cnx web                    start op http://127.0.0.1:8766 en opent de browser
  cnx web --poort 9000       andere poort (standaard 8766, of $env:CNX_WEB_POORT)
  cnx web --geen-browser     de browser niet zelf openen
  cnx web --map <map>        waar importbestanden en logboeken komen (standaard cnx-web in de huidige map)

De webapp draait enkel op deze computer (127.0.0.1). Overrides wissen gebeurt pas na een plan dat je eerst ziet.
Aanmelden: met CNX_BASE_URL, CNX_CLIENT_ID en CNX_CLIENT_SECRET, of in het scherm zelf
(de gegevens blijven enkel in het geheugen van dit programma).
"""
import argparse, base64, datetime, hmac, html, http.cookies, json, os, re, secrets, shutil, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, quote, urlparse

from . import __version__, resource
from . import alias_api as cx
from . import taal
from .taal import _
from . import aliassen
from . import aos8
from . import migratieplan
from . import configapi
from . import monitor
from . import snapshot
from . import apafwerking
from . import functie
from . import glponboard
from . import iapconfig

POORT = int(os.environ.get("CNX_WEB_POORT", "8766"))
MAX_BODY = 50 * 1024 * 1024
TOKEN = secrets.token_urlsafe(16)    # lokale app: het token (CSRF) van de pagina; in servermodus een per sessie
WERKMAP = os.path.join(os.getcwd(), "cnx-web")
OPSLAG = True               # False (--zonder-opslag, servermodus): niets op schijf; bestanden en logboeken gaan naar de browser


class Fout(Exception):
    pass


def veilige_naam(naam):
    naam = re.sub(r"[^A-Za-z0-9._ -]+", "_", os.path.basename(str(naam or "").replace("\\", "/"))).strip(" .")
    return naam or "bestand"


# ---------------------------------------------------------------- Switches onboarden: importbestand voor Central

ONBOARD_MAX_RIJEN = 5000


def onboard_bestand(groep, rijen, tijd=None):
    """Onboarding: rijen (zoals toestellen_uit_groep ze geeft, eventueel aangepast) naar het importbestand voor Central.
    Geen klantconfig nodig: VLAN, profiel en device function staan per switch. De browser krijgt de inhoud; met opslag
    komt er ook een kopie in cnx-web/onboarding."""
    if not isinstance(rijen, list) or not rijen:
        raise Fout(_("kies minstens een switch"))
    if len(rijen) > 5000:
        raise Fout(_("te veel switches"))
    schoon = []
    for i, r in enumerate(rijen, start=2):
        if not isinstance(r, dict):
            raise Fout(_("ongeldige rij"))
        x = {}
        for k in aliassen.TOESTEL_KOLOMMEN:
            w = r.get(k, "")
            w = "" if w is None else str(w)
            w = re.sub(r"\s+", "", w) if k in ("sys_vlan_ip", "beheer_vlan", "serial") else w.strip()
            if k == "opmerking":              # enkel uitleg, komt niet in het bestand: nooit een reden om te weigeren
                x[k] = re.sub(r"\s+", " ", w)[:1000]
                continue
            if len(w) > 200 or any(c in w for c in (chr(13), chr(10))):
                raise Fout(_("ongeldige waarde in {veld}", veld=k))
            x[k] = w
        x["_regel"] = i
        schoon.append(x)
    cfg = json.load(open(resource("klantconfig.json"), encoding="utf-8"))
    vlans = [x["beheer_vlan"] for x in schoon if x["beheer_vlan"].isdigit()]
    cfg["klant"] = "onboarding"
    cfg["velden"]["sys_vlan_ip"]["standaard_vlan"] = int(max(set(vlans), key=vlans.count)) if vlans else 1
    cfg["velden"]["hostname"]["instance"] = ""            # per switch het eigen System-info-profiel
    b = aliassen.controleer(schoon, cfg, None)
    bevindingen = [{"ernst": e, "regel": rg, "serial": sr, "veld": vd, "bevinding": bv} for e, rg, sr, vd, bv in b.lijst]
    if b.fouten:
        return {"fouten": len(b.fouten), "bevindingen": bevindingen, "bestanden": []}
    if not any(x["beheer_vlan"] for x in schoon if x.get("sys_vlan_ip")) and any(x.get("sys_vlan_ip") for x in schoon):
        bevindingen.append({"ernst": "LET OP", "regel": "", "serial": "", "veld": "beheer_vlan",
                            "bevinding": _("geen beheer-VLAN gevonden: alias sys_vlan_ipv4_{vlan}", vlan=cfg["velden"]["sys_vlan_ip"]["standaard_vlan"])})
    stacks = [x for x in schoon if aliassen.is_stack(x)]
    per_switch = [aliassen.rijen_voor_toestel(x, cfg) for x in schoon if not aliassen.is_stack(x)]
    per_switch = [r for r in per_switch if r]
    if not per_switch:
        return {"fouten": 0, "bevindingen": bevindingen, "bestanden": [], "melding": _("niets om op te laden: geen IP en geen hostname")}
    delen, huidig, n = [], [], 0
    for r in per_switch:                     # een switch nooit over twee bestanden verdelen
        if huidig and n + len(r) > ONBOARD_MAX_RIJEN:
            delen.append(huidig)
            huidig, n = [], 0
        huidig += r
        n += len(r)
    delen.append(huidig)
    map_ = os.path.join(WERKMAP, "onboarding")
    if OPSLAG:
        os.makedirs(map_, exist_ok=True)
    moment = datetime.datetime.fromisoformat(tijd) if tijd else datetime.datetime.now()
    stam = f"{veilige_naam(groep or 'switches').replace(' ', '_')}-{moment:%Y%m%d-%H%M%S}"
    bestanden = []
    for i, deel in enumerate(delen, 1):
        naam = stam + (f"-deel{i}" if len(delen) > 1 else "") + ".csv"
        inhoud = aliassen.bulk_tekst(deel)
        rel = None
        if OPSLAG:
            # veilige_naam laat geen mappen of '..' toe; toch nakijken dat het pad in de werkmap blijft
            basis = os.path.realpath(map_)
            pad = os.path.realpath(os.path.join(basis, naam))
            if not pad.startswith(basis + os.sep):
                raise Fout(_("ongeldige naam"))
            with open(pad, "w", newline="", encoding="utf-8") as f:
                f.write(inhoud)
            rel = os.path.relpath(pad, WERKMAP).replace(os.sep, "/")
        bestanden.append({"naam": naam, "pad": rel, "inhoud": inhoud,
                          "rijen": len(deel), "switches": len({tuple(r[4]) for r in deel})})
    return {"fouten": 0, "bevindingen": bevindingen, "bestanden": bestanden, "stacks": [x["hostname"] or x["serial"] for x in stacks]}


# ---------------------------------------------------------------- klantconfig

def klantconfig_pad():
    """Dezelfde klantconfig.json die 'cnx alias' gebruikt (map waar cnx draait)."""
    return os.path.join(os.getcwd(), "klantconfig.json")


def _lees_json(pad):
    with open(pad, encoding="utf-8") as f:
        return json.load(f)


def klantconfig_info():
    pad = klantconfig_pad()
    bestaat = os.path.isfile(pad)
    try:
        cfg = _lees_json(pad if bestaat else resource("klantconfig.json"))
        if not isinstance(cfg, dict):
            raise ValueError("geen JSON-object")
    except (OSError, ValueError) as e:
        return {"pad": pad, "bestaat": bestaat, "config": _lees_json(resource("klantconfig.json")), "problemen": [],
                "leesfout": _("klantconfig.json is niet te lezen ({fout}). Opslaan maakt een nieuwe; de oude blijft als .bak.", fout=e)}
    return {"pad": pad, "bestaat": bestaat, "config": cfg,
            "problemen": [{"veld": v, "tekst": t, "soort": s} for v, t, s in aliassen.controleer_config(cfg)]}


def klantconfig_opslaan(nieuw):
    """Neemt enkel de gekende velden over en bewaart de rest van het bestand (zoals _uitleg) zoals het was."""
    pad = klantconfig_pad()
    try:
        basis = _lees_json(pad) if os.path.isfile(pad) else _lees_json(resource("klantconfig.json"))
        if not isinstance(basis, dict):
            raise ValueError
    except (OSError, ValueError):
        basis = _lees_json(resource("klantconfig.json"))

    def deel(d, k):
        if not isinstance(d.get(k), dict):
            d[k] = {}
        return d[k]

    def tekst(x):
        return str(x if x is not None else "").strip()

    nv = nieuw.get("velden") if isinstance(nieuw.get("velden"), dict) else {}
    nk = lambda k: nv.get(k) if isinstance(nv.get(k), dict) else {}  # noqa: E731
    basis["klant"] = tekst(nieuw.get("klant"))
    basis["hostname_regex"] = tekst(nieuw.get("hostname_regex")) or aliassen.STANDAARD_REGEX
    basis["modified"] = "Yes"
    velden = deel(basis, "velden")
    deel(velden, "hostname")["instance"] = tekst(nk("hostname").get("instance"))
    sv = deel(velden, "sys_vlan_ip")
    sv["alias_patroon"] = tekst(nk("sys_vlan_ip").get("alias_patroon")) or "sys_vlan_ipv4_{vlan}"
    vlan = tekst(nk("sys_vlan_ip").get("standaard_vlan"))
    sv["standaard_vlan"] = int(vlan) if vlan.isdigit() else vlan
    deel(velden, "mgmt_ip")["instance"] = tekst(nk("mgmt_ip").get("instance"))
    fouten = [f"{v}: {t}" for v, t, s in aliassen.controleer_config(basis) if s == "fout"]
    if fouten:
        raise Fout(_("Niet opgeslagen.") + " " + " ".join(fouten))
    if os.path.isfile(pad):
        shutil.copyfile(pad, pad + ".bak")
    os.makedirs(os.path.dirname(pad), exist_ok=True)
    with open(pad, "w", encoding="utf-8") as f:
        json.dump(basis, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return klantconfig_info()


def klantconfig_voorstel(w):
    """Waarden voorstellen uit een opgeladen bulk-download. Schrijft niets weg."""
    if not (isinstance(w, dict) and "inhoud" in w):
        raise Fout(_("kies een bulk-download"))
    try:
        inhoud = base64.b64decode(w["inhoud"], validate=True)
    except (ValueError, TypeError):
        raise Fout(_("bestand niet te lezen"))
    os.makedirs(WERKMAP, exist_ok=True)
    tmp = os.path.join(WERKMAP, f".voorstel-{threading.get_ident()}.csv")
    try:
        with open(tmp, "wb") as f:
            f.write(inhoud)
        return aliassen.voorstel_uit_bulk(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


# ---------------------------------------------------------------- webserver

def pagina(naam):
    with open(resource(naam), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- sessies

class Sessie:
    """Wat bij een gebruiker hoort: de verbinding met Central, een eigen CSRF-token en de lopende ophalingen en
    wisplannen."""

    def __init__(self, verbinding):
        self.id = secrets.token_urlsafe(24)
        self.csrf = secrets.token_urlsafe(24)
        self.verbinding = verbinding
        self.ophalingen = {}
        self.wisplannen = {}
        self.applannen = {}
        self.functieplannen = {}
        self.glp = cx.Verbinding(glponboard.GLP)   # aparte aanmelding bij GreenLake
        self.glpplannen = {}
        self.laatst = time.time()
        self.pilot_ok = False                 # servermodus met pilotcode: pas na de juiste code iets te zien

    def wis(self):
        self.verbinding.wis()
        self.ophalingen.clear()
        self.wisplannen.clear()
        self.applannen.clear()
        self.functieplannen.clear()
        self.glp.wis()
        self.glpplannen.clear()


SERVER = False              # servermodus (--server): achter een reverse proxy, voor meerdere gebruikers
PER_SESSIE = False          # True: elke browser een eigen verbinding met Central. False: een gebruiker op deze pc
TOEGELATEN_HOSTS = set()    # servermodus: hostnamen (zonder poort) die in de Host-kop mogen staan; "*" = alles
CENTRAL_DOMEINEN = [d.strip().lower().lstrip(".") for d in os.environ.get("CNX_CENTRAL_DOMEINEN", "arubanetworks.com").split(",") if d.strip()]
SESSIE_DUUR = 30 * 60       # seconden zonder activiteit, daarna zijn sessie en secret weg
SESSIE_DUUR_ANONIEM = 10 * 60   # sessie die (nog) niet bij Central aangemeld is
NIEUW_PER_MINUUT = 20       # servermodus: nieuwe sessies per bezoeker per minuut (tegen bots die alle sessies opeisen)
PILOTCODE = os.environ.get("CNX_PILOTCODE", "")   # servermodus: toegangscode tijdens een pilot; leeg = open voor iedereen
PILOT_POGINGEN = 10         # foute codes per bezoeker per kwartier
PILOT_GLOBAAL = 60          # foute codes per minuut voor de hele server, wie ze ook stuurt (tegen raden met veel adressen)
VERTROUW_PROXY = os.environ.get("CNX_PROXY") == "1"   # X-Forwarded-For enkel geloven achter een proxy die hem zelf zet
MAX_BODY_AOS8 = 8 * 1024 * 1024    # servermodus: AP-migratie (inventaris, plan); een echte inventaris is ongeveer 1 MB
ZWAAR = threading.BoundedSemaphore(2)   # hoogstens zoveel zware verwerkingen (AP-migratie) tegelijk op de server
MAX_SESSIES = 500
MAX_BODY_SERVER = 20 * 1024 * 1024
WEGGOOI_GRENS = 64 * 1024 * 1024   # te grote body tot hier lezen en weggooien; daarboven de verbinding sluiten
MAX_TAKEN = 3               # lopende ophalingen per sessie
COOKIE = "cnx_sessie"
LOKAAL = Sessie(cx.verbinding())      # de standaardverbinding, ook die van de commandolijn
LOKAAL.csrf = TOKEN
SESSIES = {}
_SESSIE_SLOT = threading.Lock()


_NIEUW = {}                 # bezoeker -> tijdstippen van nieuwe sessies (enkel in het geheugen, nooit gelogd)
_PILOT_FOUT = {}            # bezoeker -> tijdstippen van foute pilotcodes (idem)
_PILOT_ALLE = []            # tijdstippen van alle foute pilotcodes, de laatste minuut


def _opruimen(nu):
    """Sessies zonder activiteit sinds SESSIE_DUUR (niet aangemeld: SESSIE_DUUR_ANONIEM): verbinding (token en secret)
    en taken wissen. Onder _SESSIE_SLOT."""
    for sid in [k for k, v in SESSIES.items()
                if nu - v.laatst > (SESSIE_DUUR if v.verbinding.aangemeld or v.glp.aangemeld else SESSIE_DUUR_ANONIEM)]:
        SESSIES.pop(sid).wis()
    for k in [k for k, t in _NIEUW.items() if not t or nu - t[-1] > 60]:
        _NIEUW.pop(k, None)
    for k in [k for k, t in _PILOT_FOUT.items() if not t or nu - t[-1] > 900]:
        _PILOT_FOUT.pop(k, None)


def pilot_nodig():
    return SERVER and bool(PILOTCODE)


def pilot_controle(bezoeker, code):
    """Geeft "ok", "fout" of "geblokkeerd" (te veel foute codes het laatste kwartier). Vergelijkt in vaste tijd."""
    nu = time.time()
    with _SESSIE_SLOT:
        _opruimen(nu)
        fouten = [x for x in _PILOT_FOUT.get(bezoeker, []) if nu - x < 900]
        _PILOT_ALLE[:] = [x for x in _PILOT_ALLE if nu - x < 60]
        if len(fouten) >= PILOT_POGINGEN or len(_PILOT_ALLE) >= PILOT_GLOBAAL:
            _PILOT_FOUT[bezoeker] = fouten
            return "geblokkeerd"
        if hmac.compare_digest(str(code or "")[:200].encode(), PILOTCODE.encode()):
            _PILOT_FOUT.pop(bezoeker, None)
            return "ok"
        _PILOT_FOUT[bezoeker] = fouten + [nu]
        _PILOT_ALLE.append(nu)
        return "fout"


def pilot_pagina(csrf, melding=""):
    """De toegangspagina tijdens de pilot. Geen gegevens van Central, geen scripts."""
    m = f'<p class="fout" role="alert">{html.escape(melding)}</p>' if melding else ""
    return f"""<!DOCTYPE html><html lang="{taal.huidig()}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CNX Toolkit</title><style>
:root{{--paper:#f6f5f1;--panel:#fff;--ink:#1f1d1a;--muted:#6b675f;--line:#e2dfd7;--accent:#5b3fd6;--bad:#b3261e}}
@media (prefers-color-scheme:dark){{:root{{--paper:#171614;--panel:#211f1c;--ink:#eeeae2;--muted:#a39e93;--line:#38352f;--accent:#a593ff;--bad:#ff8a80}}}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--paper);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;padding:16px;box-sizing:border-box}}
main{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:28px;max-width:420px;width:100%;box-sizing:border-box}}
h1{{font-size:20px;margin:0 0 6px}}p{{margin:0 0 16px;color:var(--muted)}}label{{display:block;font-weight:600;margin-bottom:6px}}
input{{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid var(--line);border-radius:9px;background:var(--paper);color:var(--ink);font:inherit}}
button{{margin-top:14px;padding:10px 18px;border:0;border-radius:9px;background:var(--accent);color:#fff;font:inherit;font-weight:600;cursor:pointer}}
.fout{{color:var(--bad);font-weight:600}}small{{display:block;margin-top:18px;color:var(--muted);font-size:12px}}
</style></head><body><main><h1>CNX Toolkit</h1><p>{html.escape(_("Deze toolkit is in een besloten pilot. Geef de pilotcode die je kreeg."))}</p>{m}
<form method="post" action="/pilot"><input type="hidden" name="t" value="{html.escape(csrf)}"><label for="code">{html.escape(_("Pilotcode"))}</label>
<input id="code" name="code" type="password" autocomplete="off" required autofocus maxlength="200"><button type="submit">{html.escape(_("Verder"))}</button></form>
<small>{html.escape(_("Gratis open-source toolkit, niet gemaakt of ondersteund door HPE. De server bewaart niets."))}
<a href="/privacy">{html.escape(_("Privacy"))}</a></small></main></body></html>"""


def _te_veel_nieuw(bezoeker, nu):
    """True als deze bezoeker de laatste minuut al NIEUW_PER_MINUUT sessies kreeg. Onder _SESSIE_SLOT."""
    if not bezoeker:
        return False
    t = [x for x in _NIEUW.get(bezoeker, []) if nu - x < 60]
    if len(t) >= NIEUW_PER_MINUUT:
        _NIEUW[bezoeker] = t
        return True
    _NIEUW[bezoeker] = t + [nu]
    return False


def sessie_van(cookie, mag_maken=False, bezoeker=None):
    """Zoekt de sessie bij de cookie van de browser. Geeft (sessie of None, id van een nieuwe sessie of None).
    Een nieuwe sessie komt er enkel bij het openen van de pagina (mag_maken), niet bij elke losse aanvraag.
    Geeft (None, "vol") als er al MAX_SESSIES zijn of deze bezoeker te veel nieuwe sessies vraagt."""
    if not PER_SESSIE:
        return LOKAAL, None
    sid = None
    try:
        c = http.cookies.SimpleCookie(cookie or "")
        sid = c[COOKIE].value if COOKIE in c else None
    except http.cookies.CookieError:
        pass
    nu = time.time()
    with _SESSIE_SLOT:
        _opruimen(nu)
        sessie = SESSIES.get(sid) if sid else None
        if sessie is not None:
            sessie.laatst = nu
            return sessie, None
        if not mag_maken:
            return None, None
        if len(SESSIES) >= MAX_SESSIES or _te_veel_nieuw(bezoeker, nu):
            return None, "vol"
        sessie = Sessie(cx.Verbinding())
        SESSIES[sessie.id] = sessie
        return sessie, sessie.id


def _cookie(kop, naam):
    """De waarde van een cookie uit de Cookie-kop, of None."""
    try:
        c = http.cookies.SimpleCookie(kop or "")
        return c[naam].value if naam in c else None
    except http.cookies.CookieError:
        return None


def web_en():
    """De Engelse teksten van de webpagina, veilig om in een <script> te zetten."""
    return json.dumps(json.load(open(resource("en-web.json"), encoding="utf-8")), ensure_ascii=True).replace("</", "<\\/")


def nieuwe_sessie_id(sessie):
    """Na aanmelden een nieuw sessie-id (tegen session fixation). Geeft het nieuwe id."""
    with _SESSIE_SLOT:
        SESSIES.pop(sessie.id, None)
        sessie.id = secrets.token_urlsafe(24)
        SESSIES[sessie.id] = sessie
    return sessie.id


def voettekst():
    return ('<footer style="padding:6px 16px;font-size:12px;color:var(--muted);border-top:1px solid var(--line);background:var(--panel)">'
            + html.escape(_("Gratis open-source toolkit, niet gemaakt of ondersteund door HPE. De server bewaart niets: je Central-gegevens "
                            "staan enkel in het geheugen van je sessie en verdwijnen bij afmelden of na 30 minuten. Gebruik op eigen "
                            "risico, test eerst met een proefrun."))
            + ' <a href="https://github.com/levicaers1-pixel/cnx-toolkit-web" target="_blank" rel="noopener">'
            + html.escape(_("Broncode")) + '</a> · <a href="/privacy" target="_blank" rel="noopener">'
            + html.escape(_("Privacy")) + "</a></footer>")


def central_url_ok(base):
    """Servermodus: enkel https naar een domein van Central, zodat niemand de server naar een intern adres laat praten."""
    try:
        u = urlparse(str(base or "").strip())
        host = (u.hostname or "").lower()
        poort = u.port
    except ValueError:
        return False
    if u.scheme != "https" or not host or u.username or u.password or poort not in (None, 443):
        return False
    return any(host == d or host.endswith("." + d) for d in CENTRAL_DOMEINEN)


class Handler(BaseHTTPRequestHandler):
    timeout = 60                              # seconden stilte op een verbinding, daarna dicht (tegen trage verbindingen)

    def log_message(self, *a):
        pass                                  # lokaal geen log per aanvraag; servermodus: log_request

    def parse_request(self):
        """Na het lezen van de kop: de sessie van deze browser zoeken en haar verbinding gebruiken voor de aanvraag."""
        self._start = time.monotonic()
        if not super().parse_request():
            return False
        pad = urlparse(self.path).path
        self.sessie, self._nieuwe_sessie = sessie_van(self.headers.get("Cookie"), mag_maken=self.command == "GET" and pad == "/",
                                                      bezoeker=self._bezoeker())
        if self._nieuwe_sessie == "vol":
            self._nieuwe_sessie = None
            self._vol = True
        # Zonder sessie een lege verbinding, nooit de standaardverbinding of die van een vorige aanvraag op dezelfde draad.
        cx._HUIDIG.set(self.sessie.verbinding if self.sessie else cx.Verbinding())
        taal.zet(taal.kies(_cookie(self.headers.get("Cookie"), "cnx_taal"), self.headers.get("Accept-Language")))
        return True

    def _bezoeker(self):
        """Wie de aanvraag stuurt, enkel om sessies en pilotcodes te begrenzen. Achter een vertrouwde proxy (CNX_PROXY=1,
        bv. Azure Container Apps) het laatste adres in X-Forwarded-For: dat zet de proxy zelf, de rest kan de bezoeker
        verzinnen. Zonder proxy het adres van de verbinding: dan is de hele kop verzinbaar."""
        if SERVER and VERTROUW_PROXY:
            fwd = [x.strip() for x in (self.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
            if fwd:
                return fwd[-1]
        return self.client_address[0] if self.client_address else None

    def end_headers(self):
        if getattr(self, "_nieuwe_sessie", None):
            self.send_header("Set-Cookie", f"{COOKIE}={self._nieuwe_sessie}; Path=/; HttpOnly; SameSite=Strict" + ("; Secure" if SERVER else ""))
            self._nieuwe_sessie = None
        if SERVER:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        super().end_headers()

    def log_request(self, code="-", size="-"):
        """Servermodus: een regel per aanvraag, met methode, pad zonder parameters, status en duur. Nooit IP-adressen,
        parameters (serials, groepen, het token) of inhoud."""
        if SERVER:
            ms = int((time.monotonic() - getattr(self, "_start", time.monotonic())) * 1000)
            sys.stderr.write(f"{self.log_date_time_string()} {self.command} {urlparse(self.path).path} {code} {ms}ms\n")

    def _json(self, data, code=200):
        b = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _host_ok(self):
        """Lokaal enkel 127.0.0.1 of localhost (tegen DNS-rebinding); in servermodus de toegelaten hostnamen."""
        host = self.headers.get("Host", "")
        if SERVER:
            naam = host.rsplit(":", 1)[0] if not host.endswith("]") else host
            return "*" in TOEGELATEN_HOSTS or naam.strip("[]").lower() in TOEGELATEN_HOSTS
        poort = self.server.server_address[1]
        return host in (f"127.0.0.1:{poort}", f"localhost:{poort}")

    def _ok(self, q):
        """Het CSRF-token van de pagina, als kop X-Token of parameter t. In servermodus het token van deze sessie."""
        verwacht = self.sessie.csrf if self.sessie else None
        gegeven = self.headers.get("X-Token") or (q.get("t", [""])[0] if q else "")
        return bool(verwacht and gegeven) and hmac.compare_digest(str(gegeven), str(verwacht))

    def _voor_alles(self, pad):
        """Gezondheidscheck, Host-kop en sessie. Geeft True als de aanvraag al beantwoord is."""
        if pad == "/gezond":
            self._json({"ok": True})
            return True
        if pad == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return True
        if not self._host_ok():
            self._json({"fout": _("geen toegang")}, 403)
            return True
        if getattr(self, "_vol", False):
            self._json({"fout": _("Te veel gebruikers tegelijk. Probeer later opnieuw.")}, 503)
            return True
        if self.sessie is None and pad not in ("/", "/hulp", "/privacy"):
            self._json({"fout": _("Je sessie is verlopen. Herlaad de pagina.")}, 401)
            return True
        if pilot_nodig() and self.sessie is not None and not self.sessie.pilot_ok and pad not in ("/", "/pilot", "/privacy"):
            self._json({"fout": _("Geef eerst de pilotcode: herlaad de pagina.")}, 401)
            return True
        return False

    def _naar(self, pad):
        self.send_response(303)
        self.send_header("Location", pad)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _pilot(self, ruw):
        """POST /pilot: het formulier van de toegangspagina (CSRF-token van de sessie + code)."""
        if not pilot_nodig() or self.sessie is None:
            return self._naar("/")
        velden = parse_qs(ruw.decode("utf-8", "replace"), max_num_fields=5)
        t, code = velden.get("t", [""])[0], velden.get("code", [""])[0]
        if not hmac.compare_digest(t.encode(), self.sessie.csrf.encode()):
            return self._naar("/")
        uitslag = pilot_controle(self._bezoeker(), code)
        if uitslag == "ok":
            self.sessie.pilot_ok = True
            self._nieuwe_sessie = nieuwe_sessie_id(self.sessie)
            return self._naar("/")
        melding = (_("Te veel foute pogingen. Probeer het binnen een kwartier opnieuw.") if uitslag == "geblokkeerd"
                   else _("Die code klopt niet."))
        return self._html(pilot_pagina(self.sessie.csrf, melding), 429 if uitslag == "geblokkeerd" else 403)

    def do_HEAD(self):
        """Voor gezondheidschecks die HEAD gebruiken: enkel /gezond, zonder inhoud."""
        ok = urlparse(self.path).path == "/gezond"
        self.send_response(200 if ok else 405)
        if not ok:
            self.send_header("Allow", "GET, POST")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _status(self):
        v = cx.verbinding()
        return {"aangemeld": v.aangemeld, "base": v.base, "env": bool(os.environ.get("CNX_CLIENT_ID")) and not SERVER,
                "glp": self.sessie.glp.aangemeld, "glp_gedeeld": self.sessie.glp.aangemeld and bool(getattr(self.sessie.glp, "gedeeld", False))}

    def _aanmelden(self, body):
        base = str(body.get("base") or "")
        if SERVER and not central_url_ok(base):
            return {"ok": False, "melding": _("Geef de API-URL van new Central, bv. https://de1.api.central.arubanetworks.com. Een ander domein moet de beheerder eerst toelaten (CNX_CENTRAL_DOMEINEN).")}
        cid, secret = str(body.get("id") or ""), str(body.get("secret") or "")
        try:
            url = glponboard.token_url(body.get("workspace"))
        except monitor.Invoer as e:
            return {"ok": False, "melding": e.melding}
        ok, msg = cx.aanmelden(base, cid, secret, url)
        if ok and url:
            # Een API-client van het GreenLake-platform: kijk na dat Central het token aanvaardt, en meld met dezelfde
            # client ook aan bij GreenLake (een eigen token voor de GreenLake-API).
            r = cx.api("GET", "/network-monitoring/v1/devices", {"limit": 1})
            if r.status_code == 401:
                melding = monitor._melding(r)
                cx.verbinding().wis()
                return {"ok": False, "melding": _("Token gekregen via de workspace, maar Central weigert het ({status}: {melding}). Kijk de base URL en de workspace-ID na.",
                                                  status=r.status_code, melding=melding)}
            ok_glp, reden = glponboard.aanmelden_met_workspace(self.sessie.glp, cid, secret, body.get("workspace"))
            msg = _("aangemeld bij Central en GreenLake") if ok_glp else _("aangemeld bij Central; bij GreenLake niet: {reden}", reden=reden)
        if ok and PER_SESSIE:
            self._nieuwe_sessie = nieuwe_sessie_id(self.sessie)
        return {"ok": ok, "melding": msg}

    def _html(self, tekst, code=200):
        """Een HTML-pagina met een Content-Security-Policy: enkel scripts met de nonce van deze aanvraag, geen
        bronnen van buiten, geen inbedding door andere sites."""
        nonce = secrets.token_urlsafe(16)
        b = tekst.replace("<script>", f'<script nonce="{nonce}">').encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         f"default-src 'self'; script-src 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                         "connect-src 'self'; frame-src 'self'; frame-ancestors 'self'; form-action 'self'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(b)

    def _klok(self):
        """De lokale tijd van de browser (kop X-Tijd, 2026-11-26T14:31:07), of None. De server draait in UTC, de
        gebruiker niet: zo tonen het inlezen, het rapport en het plan de tijd van de gebruiker."""
        v = str(self.headers.get("X-Tijd") or "")
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", v):
            return None
        try:
            datetime.datetime.fromisoformat(v)
        except ValueError:
            return None
        return v

    def _onverwacht(self, e):
        """Een onverwachte fout: lokaal met de details, in servermodus enkel een algemene melding (het type in de log)."""
        if SERVER:
            sys.stderr.write(f"onverwachte fout: {type(e).__name__}\n")
            return _("Onverwachte fout in de toolkit. Probeer het opnieuw of meld het.")
        return f"{type(e).__name__}: {e}"

    def _bestand(self, data, naam, soort="application/octet-stream"):
        self.send_response(200)
        self.send_header("Content-Type", soort)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(naam)}")
        self.end_headers()
        self.wfile.write(data)

    def _monitor(self, doe):
        """Aanvraag naar Central voor de tabbladen Switches en Overzicht: aanmelden nodig, fouten als JSON."""
        if "Authorization" not in cx.S.headers:
            return self._json({"fout": _("Eerst aanmelden bij new Central (rechtsboven).")}, 401)
        try:
            return self._json(doe())
        except monitor.ApiFout as e:
            tekst = e.melding if e.status == 400 and isinstance(e, monitor.Invoer) else _("Central gaf {status}: {melding}", status=e.status, melding=e.melding)
            return self._json({"fout": tekst, "status": e.status}, 400 if isinstance(e, monitor.Invoer) else 502)
        except Exception as e:  # noqa: BLE001
            return self._json({"fout": self._onverwacht(e)}, 500)

    def do_GET(self):
        """Elke onverwachte fout als JSON beantwoorden: anders breekt de verbinding af en toont de hosting ervoor
        (Azure) een HTML-foutpagina, die de browser niet als JSON kan lezen."""
        try:
            self._do_get()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"onverwachte fout in {self.command} {urlparse(self.path).path}: {type(e).__name__}\n")
            try:
                self._json({"fout": self._onverwacht(e)}, 500)
            except Exception:  # noqa: BLE001  (het antwoord was al begonnen of de verbinding is weg)
                self.close_connection = True

    def _do_get(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if self._voor_alles(u.path):
            return
        if u.path == "/pilot":                  # herladen na een foute code: terug naar de codepagina
            return self._naar("/")
        if u.path == "/" and pilot_nodig() and not self.sessie.pilot_ok:
            return self._html(pilot_pagina(self.sessie.csrf))
        if u.path == "/":
            tekst = (pagina("web.html").replace("__TOKEN__", self.sessie.csrf).replace("__VERSIE__", __version__)
                    .replace("__OPSLAG__", "true" if OPSLAG else "false").replace("__EN__", web_en())
                    .replace('<html lang="nl">', f'<html lang="{taal.huidig()}">', 1))
            if SERVER:
                tekst = tekst.replace('<main id="panes"></main>', '<main id="panes"></main>' + voettekst(), 1)
            return self._html(tekst)
        if u.path == "/privacy":
            return self._html(pagina("PRIVACY-en.html" if taal.huidig() == "en" else "PRIVACY-nl.html"))
        if u.path == "/hulp":
            return self._html(pagina("MANUAL.html" if taal.huidig() == "en" else "LEESMIJ.html"))
        if not self._ok(q):
            return self._json({"fout": _("geen toegang")}, 403)
        if u.path == "/api/status":
            return self._json(self._status())
        if not u.path.startswith("/api/web/"):
            return self._json({"fout": _("onbekend")}, 404)
        if u.path.startswith(("/api/web/sw/", "/api/web/ov/", "/api/web/functie/")):
            arg = lambda k, d="": q.get(k, [d])[0]  # noqa: E731
            if u.path == "/api/web/sw/overrides-lijst":
                return self._monitor(configapi.override_switches)
            if u.path == "/api/web/sw/afwijkingen":
                return self._monitor(lambda: configapi.afwijkingen(arg("serial"), arg("functie", "ACCESS_SWITCH")))
            if u.path == "/api/web/ov/groepswitches":
                return self._monitor(lambda: configapi.toestellen_uit_groep(arg("groep"), arg("prefix", "24"), arg("vlan", "")))
            if u.path == "/api/web/functie/toestellen":
                return self._monitor(functie.toestellen)
            if u.path == "/api/web/ov/keuzes":
                return self._monitor(configapi.keuzes)
            if u.path == "/api/web/ov/ophaling":
                o = self.sessie.ophalingen.get(arg("id"))
                return self._json(o.info() if o else {"fout": _("niet gevonden")}, 200 if o else 404)
            return self._json({"fout": _("onbekend")}, 404)
        if not OPSLAG and u.path in ("/api/web/klantconfig", "/api/web/klantconfig/bestand"):
            return self._json({"fout": _("niet beschikbaar zonder opslag")}, 404)
        if u.path in ("/api/web/klantconfig", "/api/web/klantconfig/bestand"):
            if u.path == "/api/web/klantconfig":
                return self._json(klantconfig_info())
            if not os.path.isfile(klantconfig_pad()):
                return self._json({"fout": _("nog geen klantconfig.json opgeslagen")}, 404)
            with open(klantconfig_pad(), "rb") as f:
                return self._bestand(f.read(), "klantconfig.json", "application/json")
        return self._json({"fout": _("onbekend")}, 404)

    def _glp(self, pad, body):
        """GreenLake Onboarding: aparte aanmelding bij GreenLake, toestellenlijst inlezen, keuzes. Bewaart niets."""
        try:
            if pad == "/api/web/glp/lees":
                return self._json(glponboard.lees(body.get("bestand"), body.get("tekst")))
            if pad == "/api/web/glp/aanmelden":
                ok, msg = glponboard.aanmelden(self.sessie.glp, body.get("id"), body.get("secret"), body.get("workspace"))
                if ok and PER_SESSIE:
                    self._nieuwe_sessie = nieuwe_sessie_id(self.sessie)
                return self._json({"ok": ok, "melding": msg})
            if pad == "/api/web/glp/central":
                return self._json({"ok": glponboard.gebruik_central(self.sessie.glp, self.sessie.verbinding)})
            if pad == "/api/web/glp/afmelden":
                self.sessie.glp.wis()
                self.sessie.glpplannen.clear()
                return self._json({"ok": True})
            if pad == "/api/web/glp/keuzes":
                if not self.sessie.glp.aangemeld:
                    return self._json({"fout": _("Eerst aanmelden bij GreenLake.")}, 401)
                return self._json(glponboard.keuzes(self.sessie.glp))
        except monitor.ApiFout as e:
            tekst = e.melding if isinstance(e, monitor.Invoer) else _("GreenLake gaf {status}: {melding}", status=e.status, melding=e.melding)
            return self._json({"fout": tekst}, 400 if isinstance(e, monitor.Invoer) else 502)
        except Exception as e:  # noqa: BLE001
            return self._json({"fout": self._onverwacht(e)}, 500)
        return self._json({"fout": _("onbekend")}, 404)

    def _aos8(self, pad, body):
        """AP-migratie: inventaris lezen, plan en rapport maken. De browser stuurt alles mee; de server bewaart niets."""
        if pad == "/api/web/aos8/gereedheid":
            try:
                return self._json(aos8.analyseer(body.get("bestanden"), body.get("klant", ""), self._klok()))   # de browser bewaart het
            except aos8.Fout as e:
                return self._json({"fout": str(e)}, 400)
            except (ET.ParseError, KeyError, ValueError, AttributeError) as e:
                return self._json({"fout": _("bestand niet te lezen ({fout})", fout=f"{type(e).__name__}: {e}")}, 400)
        if pad in ("/api/web/aos8/plan", "/api/web/aos8/rapport"):
            # De inventaris en de voortgang komen van de browser; de server bewaart niets.
            try:
                res = migratieplan.inventaris_uit(body.get("inventaris"))
                if pad.endswith("rapport"):
                    return self._json({"rapport": aos8.rapport_html(res)})
                plan = migratieplan.maak_plan(res, body.get("clusters"), self._klok())
                plan["html"] = migratieplan.plan_html(plan, migratieplan.voortgang_uit(body.get("voortgang")))
                return self._json(plan)
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                return self._json({"fout": str(e) or _("ongeldige inventaris")}, 400)
        return self._json({"fout": _("onbekend")}, 404)

    def do_POST(self):
        """Elke onverwachte fout als JSON beantwoorden: anders breekt de verbinding af en toont de hosting ervoor
        (Azure) een HTML-foutpagina, die de browser niet als JSON kan lezen."""
        try:
            self._do_post()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"onverwachte fout in {self.command} {urlparse(self.path).path}: {type(e).__name__}\n")
            try:
                self._json({"fout": self._onverwacht(e)}, 500)
            except Exception:  # noqa: BLE001  (het antwoord was al begonnen of de verbinding is weg)
                self.close_connection = True

    def _do_post(self):
        u = urlparse(self.path)
        # Eerst de body lezen (binnen de grens), ook als de aanvraag straks geweigerd wordt: anders breekt de
        # verbinding af voor de browser het antwoord leest.
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        grens = (MAX_BODY_AOS8 if u.path.startswith("/api/web/aos8/") else MAX_BODY_SERVER) if SERVER else MAX_BODY
        if n < 0:
            self.close_connection = True
            return self._json({"fout": _("ongeldige aanvraag")}, 400)
        if n > grens:
            if n <= WEGGOOI_GRENS:                # lezen en weggooien, zodat de browser de melding netjes krijgt
                rest = n
                while rest > 0:
                    blok = self.rfile.read(min(rest, 1 << 20))
                    if not blok:
                        break
                    rest -= len(blok)
            else:
                self.close_connection = True
            if not self._voor_alles(u.path):
                self._json({"fout": _("bestanden te groot (maximum {mb} MB per taak)", mb=grens // (1024 * 1024))}, 413)
            return
        ruw = self.rfile.read(n) if n else b""
        if self._voor_alles(u.path):
            return
        if u.path == "/pilot":
            return self._pilot(ruw)
        if not self._ok({}):
            return self._json({"fout": _("geen toegang")}, 403)
        try:
            body = json.loads(ruw or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json({"fout": _("ongeldige aanvraag")}, 400)
        if u.path == "/api/aanmelden":
            return self._json(self._aanmelden(body))
        if not u.path.startswith("/api/web/"):
            return self._json({"fout": _("onbekend")}, 404)
        if u.path == "/api/web/onboard/bestand":
            try:
                return self._json(onboard_bestand(body.get("groep"), body.get("rijen"), self._klok()))
            except Fout as e:
                return self._json({"fout": str(e)}, 400)
        if u.path.startswith("/api/web/aos8/"):
            if not ZWAAR.acquire(timeout=15):
                return self._json({"fout": _("De server is even druk met andere inventarissen. Probeer het zo opnieuw.")}, 503)
            try:
                return self._aos8(u.path, body)
            finally:
                ZWAAR.release()
        if u.path == "/api/web/ov/ophaal":
            opties = body.get("opties") if isinstance(body.get("opties"), dict) else {}
            opties = dict(opties, tijd=self._klok())
            return self._monitor(lambda: {"id": start_ophaling(self.sessie, body.get("soort", ""), opties).id})
        if u.path.startswith("/api/web/glp/"):
            return self._glp(u.path, body)
        if u.path == "/api/web/iap/vertaal":
            try:
                res = iapconfig.vertaal(body.get("tekst"), self._klok(), body.get("soort") or "vc")      # de browser houdt het resultaat; de server niets
                res["rapport"] = iapconfig.rapport_html(res)
                res["stappenplan"] = iapconfig.stappenplan_html(res)
                return self._json(res)
            except iapconfig.Fout as e:
                return self._json({"fout": str(e)}, 400)
        if u.path == "/api/web/snapshot/vergelijk":
            try:
                return self._json(snapshot.vergelijk(body.get("voor"), body.get("na")))   # de browser bewaart de snapshots
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                return self._json({"fout": str(e) or _("ongeldige snapshot")}, 400)
        if not OPSLAG and u.path.startswith("/api/web/klantconfig"):
            return self._json({"fout": _("niet beschikbaar zonder opslag")}, 404)
        if u.path in ("/api/web/klantconfig", "/api/web/klantconfig/voorstel"):
            try:
                if u.path.endswith("voorstel"):
                    return self._json({"voorstel": klantconfig_voorstel(body.get("bestand"))})
                return self._json(klantconfig_opslaan(body.get("config") or {}))
            except Fout as e:
                return self._json({"fout": str(e)}, 400)
            except (OSError, ValueError) as e:
                return self._json({"fout": f"{type(e).__name__}: {e}"}, 500)
        if u.path == "/api/web/afmelden":
            self.sessie.wis()                    # token, secret, cache, ophalingen en wisplannen
            return self._json({"ok": True})
        return self._json({"fout": _("onbekend")}, 404)


# ---------------------------------------------------------------- switches: logboek van de acties


# ---------------------------------------------------------------- ophalingen: lang lezen uit Central, met voortgang


def logboek(naam, regels):
    """Wat er in Central gewijzigd is, in cnx-web/<naam>-<tijd>.json. Zonder opslag niets (None): de browser biedt het
    logboek dan als download aan."""
    if not OPSLAG:
        return None
    os.makedirs(WERKMAP, exist_ok=True)
    pad = os.path.join(WERKMAP, f"{naam}-{datetime.datetime.now():%Y%m%d-%H%M%S}.json")
    with open(pad, "w", encoding="utf-8") as f:
        json.dump([dict(r, versie=__version__, tijd=datetime.datetime.now().isoformat(timespec="seconds")) for r in regels],
                  f, indent=2, ensure_ascii=False)
    return pad


class Ophaling:
    def __init__(self, soort):
        self.id = f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{soort}-{secrets.token_hex(4)}"
        self.soort, self.status, self.gedaan, self.totaal, self.stap = soort, "bezig", 0, 0, "starten"
        self.resultaat, self.fout = None, None

    def voortgang(self, gedaan, totaal, stap):
        self.gedaan, self.totaal, self.stap = gedaan, totaal, stap

    def info(self):
        return {"id": self.id, "soort": self.soort, "status": self.status, "gedaan": self.gedaan, "totaal": self.totaal,
                "stap": self.stap, "fout": self.fout, "resultaat": self.resultaat if self.status == "klaar" else None}


def start_ophaling(sessie, soort, opties):
    """Start een lange taak op de achtergrond, met de verbinding van deze sessie. Enkel deze sessie ziet ze."""
    if soort == "wisplan":
        def doe(v):
            plan = configapi.wis_plan(opties.get("items"), opties.get("device_function") or "ACCESS_SWITCH", v)
            pid = f"wis-{datetime.datetime.now():%Y%m%d%H%M%S}-{secrets.token_hex(4)}"
            sessie.wisplannen[pid] = (plan["acties"], plan["device_function"])
            return dict(plan, id=pid)
    elif soort == "wissen":
        gevonden = sessie.wisplannen.pop(str(opties.get("plan") or ""), None)
        if gevonden is None:
            raise monitor.Invoer(_("Dit plan is verlopen of al uitgevoerd. Maak een nieuw plan."))
        acties, df = gevonden

        def doe(v):
            res = configapi.wis_uitvoeren(acties, df, v)
            pad = logboek("overrides-wissen-log", res)
            return {"resultaten": res, "logboek": os.path.relpath(pad, WERKMAP).replace(os.sep, "/") if pad else None,
                    "versie": __version__}
    elif soort == "snapshot":
        doe = lambda v: snapshot.maak(opties.get("site") or "", opties.get("tijd"), v)  # noqa: E731
    elif soort == "applan":
        def doe(v):
            plan = apafwerking.plan(opties.get("aps"), opties.get("koppeling"), bool(opties.get("hernoemen", True)), v)
            pid = f"ap-{datetime.datetime.now():%Y%m%d%H%M%S}-{secrets.token_hex(4)}"
            if plan["acties"]:
                sessie.applannen.clear()          # een plan tegelijk per sessie
                sessie.applannen[pid] = plan["acties"]
            return dict(plan, id=pid)
    elif soort == "apuitvoeren":
        acties = sessie.applannen.pop(str(opties.get("plan") or ""), None)
        if acties is None:
            raise monitor.Invoer(_("Dit plan is verlopen of al uitgevoerd. Maak een nieuw plan."))

        def doe(v):
            res = apafwerking.uitvoeren(acties, v)
            pad = logboek("ap-afwerking-log", res)
            return {"resultaten": res, "logboek": os.path.relpath(pad, WERKMAP).replace(os.sep, "/") if pad else None,
                    "versie": __version__}
    elif soort == "functieplan":
        def doe(v):
            plan = functie.plan(opties.get("items"), v)
            pid = f"fn-{datetime.datetime.now():%Y%m%d%H%M%S}-{secrets.token_hex(4)}"
            sessie.functieplannen.clear()         # een plan tegelijk per sessie
            if plan["acties"]:
                sessie.functieplannen[pid] = plan["acties"]
            return dict(plan, id=pid)
    elif soort == "functieuitvoeren":
        acties = sessie.functieplannen.pop(str(opties.get("plan") or ""), None)
        if acties is None:
            raise monitor.Invoer(_("Dit plan is verlopen of al uitgevoerd. Maak een nieuw plan."))

        def doe(v):
            res = functie.uitvoeren(acties, v)
            pad = logboek("device-function-log", res)
            return {"resultaten": res, "logboek": os.path.relpath(pad, WERKMAP).replace(os.sep, "/") if pad else None,
                    "versie": __version__}
    elif soort == "glpplan":
        if not sessie.glp.aangemeld:
            raise monitor.Invoer(_("Eerst aanmelden bij GreenLake."))

        def doe(v):
            plan = glponboard.plan(sessie.glp, opties.get("rijen"), opties.get("keuze"), sessie.verbinding.aangemeld, v)
            pid = f"glp-{datetime.datetime.now():%Y%m%d%H%M%S}-{secrets.token_hex(4)}"
            if plan["acties"]:
                sessie.glpplannen.clear()
                sessie.glpplannen[pid] = plan["acties"]
            return dict(plan, id=pid)
    elif soort == "glpuitvoeren":
        acties = sessie.glpplannen.get(str(opties.get("plan") or ""))
        proef = opties.get("proef") is not False
        if acties is None:
            raise monitor.Invoer(_("Dit plan is verlopen of al uitgevoerd. Maak een nieuw plan."))
        if not proef:
            sessie.glpplannen.pop(str(opties.get("plan")), None)     # echt uitvoeren: maar een keer

        def doe(v):
            res = glponboard.uitvoeren(sessie.glp, acties, proef, v)
            pad = None if proef else logboek("greenlake-onboarding-log", res)
            return {"resultaten": res, "proef": proef, "logboek": os.path.relpath(pad, WERKMAP).replace(os.sep, "/") if pad else None,
                    "versie": __version__}
    elif soort == "afwijkingen":
        serials = [str(x) for x in (opties.get("serials") or []) if isinstance(x, (str, int))][:2000] or None
        doe = lambda v: configapi.afwijkingen_scan(serials, opties.get("device_function") or "ACCESS_SWITCH", v)  # noqa: E731
    else:
        raise monitor.Invoer(_("onbekende ophaling"))
    if sum(x.status == "bezig" for x in sessie.ophalingen.values()) >= MAX_TAKEN:
        raise monitor.Invoer(_("Er lopen al {n} taken. Wacht tot er een klaar is.", n=MAX_TAKEN))
    klaar = [k for k, x in sessie.ophalingen.items() if x.status != "bezig"]
    for k in klaar[:max(0, len(sessie.ophalingen) - 20)]:      # oude resultaten niet eindeloos bijhouden
        sessie.ophalingen.pop(k, None)
    o = Ophaling(soort)
    sessie.ophalingen[o.id] = o

    gekozen = taal.huidig()

    def draai_ophaling():
        taal.zet(gekozen)                       # meldingen van de taak in de taal van wie ze startte
        try:
            with cx.gebruik(sessie.verbinding):
                o.resultaat = doe(o.voortgang)
            o.status = "klaar"
        except monitor.ApiFout as e:
            o.fout, o.status = (e.melding if isinstance(e, monitor.Invoer) else _("Central gaf {status}: {melding}", status=e.status, melding=e.melding)), "fout"
        except Exception as e:  # noqa: BLE001
            o.fout, o.status = ((_("Onverwachte fout in de toolkit. Probeer het opnieuw of meld het.")
                                 if SERVER else f"{type(e).__name__}: {e}"), "fout")
            if SERVER:
                sys.stderr.write(f"onverwachte fout in een ophaling: {type(e).__name__}\n")

    threading.Thread(target=draai_ophaling, daemon=True).start()
    return o


def maak_server(poort, adres="127.0.0.1"):
    """Probeert de poort en de negen volgende, voor als er al iets draait (in servermodus enkel de gevraagde poort)."""
    laatste = None
    for p in ([poort] if poort == 0 or SERVER else range(poort, poort + 10)):
        try:
            return ThreadingHTTPServer((adres, p), Handler)
        except OSError as e:
            laatste = e
    raise SystemExit(f"Geen vrije poort gevonden vanaf {poort}: {laatste}")


def main():
    global WERKMAP
    p = argparse.ArgumentParser(prog="cnx web", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--poort", type=int, default=POORT)
    p.add_argument("--geen-browser", action="store_true", help="de browser niet zelf openen")
    p.add_argument("--map", default=WERKMAP, help="map voor importbestanden en logboeken")
    p.add_argument("--zonder-opslag", action="store_true",
                   help="niets op schijf: importbestanden en logboeken enkel als download in de browser")
    p.add_argument("--server", action="store_true",
                   help="servermodus achter een reverse proxy: per gebruiker een sessie, niets op schijf, geen browser")
    p.add_argument("--adres", default=None, help="servermodus: adres om op te luisteren (standaard 0.0.0.0)")
    p.add_argument("--host-naam", action="append", default=[],
                   help="servermodus: hostnaam waarop de app bereikbaar is (meermaals; of CNX_HOSTS, komma's). '*' = elke")
    a = p.parse_args()
    global OPSLAG, SERVER, PER_SESSIE
    OPSLAG = not a.zonder_opslag
    if a.server:
        SERVER, PER_SESSIE, OPSLAG = True, True, False
        TOEGELATEN_HOSTS.update(h.strip().lower() for h in a.host_naam + os.environ.get("CNX_HOSTS", "").split(",") if h.strip())
        if not TOEGELATEN_HOSTS:
            raise SystemExit("Servermodus: geef de hostnaam van de app met --host-naam (of CNX_HOSTS), bv. cnx.voorbeeld.be.")
        if os.environ.get("CNX_CLIENT_ID") or os.environ.get("CNX_CLIENT_SECRET"):
            print("Let op: CNX_CLIENT_ID/CNX_CLIENT_SECRET worden in servermodus niet gebruikt; elke gebruiker meldt zelf aan.")
        poort = a.poort if a.poort != POORT else int(os.environ.get("PORT", "8080"))
        srv = maak_server(poort, a.adres or "0.0.0.0")
        print(f"CNX Toolkit {__version__} servermodus op {srv.server_address[0]}:{srv.server_address[1]}, "
              f"hosts: {', '.join(sorted(TOEGELATEN_HOSTS))}. Er wordt niets op schijf bewaard.")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\nGestopt.")
        finally:
            srv.server_close()
        return
    WERKMAP = os.path.abspath(a.map)
    if OPSLAG:
        os.makedirs(WERKMAP, exist_ok=True)
    if os.environ.get("CNX_CLIENT_ID") and os.environ.get("CNX_CLIENT_SECRET") and os.environ.get("CNX_BASE_URL"):
        ok, msg = cx.aanmelden(os.environ["CNX_BASE_URL"], os.environ["CNX_CLIENT_ID"], os.environ["CNX_CLIENT_SECRET"])
        print(msg)
    srv = maak_server(a.poort)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"CNX Toolkit {__version__} draait op {url}  (Ctrl+C of dit venster sluiten om te stoppen)")
    print(f"Importbestanden en logboeken: {WERKMAP}" if OPSLAG else "Zonder opslag: er wordt niets op schijf bewaard.")
    if not a.geen_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
