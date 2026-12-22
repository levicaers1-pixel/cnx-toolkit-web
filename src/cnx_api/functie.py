"""De device function van bestaande toestellen in new Central wijzigen. Eerst een plan (leest enkel), dan uitvoeren.

  GET  /network-monitoring/v1/device-inventory                       toestellen met hun huidige device function
  GET  /network-config/v1alpha1/config-assignments?scope-id=..       profielen per scope en device function
  POST /network-config/v1alpha1/persona-assignment/{device-function} {"device-function", "device-id": [serial of stack-ID]}, 50 per keer
  GET  /network-monitoring/v1/switches                               de stack-ID van een stack

Een stack gaat als "device-id-list-v2": [{"deployment-type": "DEPLOYMENT_TYPE_STACK", "device-id-v2": stack-ID}].

Een switch die al een device function heeft, kan geen andere krijgen: Central antwoordt "Device function cannot be
changed for SWITCH." (bevestigd, december 2026) en HPE schrijft hetzelfde. Eerst moet de switch in GreenLake los van
Central en opnieuw toegewezen worden; dan heeft ze geen functie meer. Het plan zet zulke switches apart (manueel), met
wat enkel voor de oude functie is ingesteld. Voor gateways en APs die al een functie hebben, is het niet bevestigd.
"""
import time

from . import alias_api as cx
from . import configapi, monitor
from .apafwerking import _melding
from .glponboard import FUNCTIES, _functie
from .monitor import ApiFout, Invoer
from .taal import _

MON = "/network-monitoring/v1"
CFG = "/network-config/v1alpha1"
SOORT = {"SWITCH": "SWITCH", "GATEWAY": "GATEWAY", "ACCESS_POINT": "AP"}
MAX_TOESTELLEN = 200
PER_KEER = 50                    # maxItems van device-id
NAKIJKEN = 5                     # zo vaak de inventaris teruglezen: Central werkt ze met vertraging bij
PAUZE = 5
slaap = time.sleep               # vervangbaar in de tests
# Lokale profielen die het toestel het eerst mist: hostname, beheer, VLAN's, IP's en poorten
LOKAAL = {"system-info", "mgmt-interfaces", "vlan-interfaces", "local-management", "aliases", "layer2-vlan", "sw-port-profiles",
          "interface-profiles"}


def _code(tekst):
    f = _functie(tekst)
    return f if f in FUNCTIES else ""


def _inventaris():
    """Een rij per toestel of stack. De inventaris kent enkel serienummers; persona-assignment verwacht voor een stack
    de stack-ID ("Device info not found for serial/stack ID" bij het serienummer van een lid). Die staat in de
    monitoring, bij de conductor."""
    inv = [d for d in monitor.alles_next(MON + "/device-inventory", {"limit": 1000})["items"]
           if isinstance(d, dict) and d.get("serialNumber") and str(d.get("deviceType") or "").upper() in SOORT]
    try:
        mon = {str(m["serialNumber"]): m for m in monitor.lijst("switches")["items"] if isinstance(m, dict) and m.get("serialNumber")}
    except ApiFout:
        mon = {}
    stack_van, is_stack, per_scope = {}, set(), {}
    for d in inv:
        serial, m = str(d["serialNumber"]), mon.get(str(d["serialNumber"]), {})
        sid = str(m.get("stackId") or d.get("stackId") or "")
        for k in ("serial:" + serial, "scope:" + str(d.get("scopeId") or "")):
            if k == "scope:":
                continue
            if sid:
                stack_van.setdefault(k, sid)
            if sid or "stack" in (str(m.get("deployment") or "").lower(), str(d.get("deployment") or "").lower()):
                is_stack.add(k)
    for d in sorted(inv, key=lambda d: str(d["serialNumber"]) not in mon):      # de conductor eerst: die bepaalt naam en functie
        serial, ruw, scope = str(d["serialNumber"]), str(d.get("deviceFunction") or ""), str(d.get("scopeId") or "")
        sleutels = ("serial:" + serial, "scope:" + scope)
        sid = next((stack_van[k] for k in sleutels if k in stack_van), "")
        x = per_scope.setdefault("stack:" + sid if sid else sleutels[1] if scope else sleutels[0], {
            "serial": serial, "leden": [], "naam": str(d.get("deviceName") or serial), "soort": SOORT[str(d["deviceType"]).upper()],
            "model": str(d.get("model") or ""), "site": str(d.get("siteName") or ""), "groep": str(d.get("deviceGroupName") or ""),
            "scope": scope, "functie": _code(ruw), "functie_ruw": "" if ruw == "-" else ruw,
            "status": str(d.get("status") or ""), "stack": any(k in is_stack for k in sleutels), "stack_id": sid})
        x["leden"].append(serial)
        x["stack"] = x["stack"] or len(x["leden"]) > 1
    return sorted(per_scope.values(), key=lambda x: x["naam"].lower())


def _op_serial(lijst):
    return {s: x for x in lijst for s in x["leden"]}


def toestellen():
    return {"items": _inventaris()}


def _toewijzingen(scope_id, cache):
    """{(profieltype, instantie, device function)} op precies deze scope."""
    if scope_id not in cache:
        lst = (configapi._haal_of_leeg(f"{CFG}/config-assignments", {"scope-id": scope_id}) or {}).get("config-assignment") or []
        cache[scope_id] = {(str(x.get("profile-type") or ""), str(x.get("profile-instance") or ""), str(x.get("device-function") or "ALL"))
                           for x in lst if isinstance(x, dict) and x.get("scope-id") in (None, "", scope_id)}
    return cache[scope_id]


def _gevolgen(d, nieuw, per_type, toe_cache, obj_cache):
    """Wat er voor dit toestel enkel op de oude functie staat: (toewijzingen, lokale objecten, niet gelezen)."""
    site = per_type.get("Site", {}).get(d["site"])
    keten = [("Toestel", {"id": d["scope"], "naam": d["naam"]}), ("Device group", per_type.get("Device group", {}).get(d["groep"])), ("Site", site),
             ("Site collection", per_type.get("Site collection", {}).get((site or {}).get("collectie") or "")),
             ("Global", next(iter(per_type.get("Global", {}).values()), None))]
    alle, fouten = [], []
    for soort, s in keten:
        if s and s.get("id"):
            try:
                alle += [(typ, inst, df, soort) for typ, inst, df in _toewijzingen(s["id"], toe_cache)]
            except ApiFout as e:
                fouten.append(f"config-assignments {soort}: {e.status} {e.melding}"[:200])
    ook = {(typ, inst) for typ, inst, df, _s in alle if df in (nieuw, "ALL")}
    weg = sorted({(typ, inst, soort) for typ, inst, df, soort in alle if df == d["functie"] and (typ, inst) not in ook})
    lokaal = []
    for naam, pad, lijst, sleutel, _enkel in configapi.PROFIELEN:
        if pad in LOKAAL and d["scope"]:
            o = configapi._objecten(pad, lijst, sleutel, d["scope"], d["functie"], obj_cache, naam)
            if "__fout__" in o:
                fouten.append(f"{naam}: {o['__fout__']}"[:200])
            else:
                lokaal += [{"profiel": naam, "object": k} for k in o]
    return [{"type": a, "instantie": b, "scope": c} for a, b, c in weg], lokaal, fouten


def plan(items, voortgang=lambda *a: None):
    """items: [{serial, functie}] met de nieuwe device function per toestel. Leest enkel."""
    gevraagd = {}
    for x in items if isinstance(items, list) else []:
        if isinstance(x, dict) and x.get("serial"):
            gevraagd[monitor.serial(x["serial"])] = str(x.get("functie") or "")
    if not gevraagd:
        raise Invoer(_("Kies eerst een of meer toestellen."))
    if len(gevraagd) > MAX_TOESTELLEN:
        raise Invoer(_("Kies hoogstens {n} toestellen per plan.", n=MAX_TOESTELLEN))
    voortgang(0, len(gevraagd) + 1, _("toestellen en scopes lezen"))
    inv = _op_serial(_inventaris())
    per_type = {}
    for s in configapi.scopes():
        per_type.setdefault(s["type"], {})[s["naam"]] = s
    acties, manueel, geweigerd, gelijk, toe_cache, obj_cache = [], [], [], 0, {}, {}
    for i, (serial, nieuw) in enumerate(gevraagd.items(), 1):
        d = inv.get(serial)
        if d is None:
            geweigerd.append(_("{serial} staat niet in de inventaris van Central", serial=serial))
            continue
        voortgang(i, len(gevraagd) + 1, d["naam"])
        if FUNCTIES.get(nieuw) != d["soort"]:
            geweigerd.append(_("{naam}: device function {f} past niet bij soort {s}", naam=d["naam"], f=nieuw or "-", s=d["soort"]))
        elif d["functie_ruw"].upper().startswith(("AOSS", "AOS-S")):
            geweigerd.append(_("{naam}: AOS-S-switches ({f}) worden niet ondersteund", naam=d["naam"], f=d["functie_ruw"]))
        elif d["functie"] == nieuw:
            gelijk += 1
        elif d["stack"] and not d["stack_id"]:
            geweigerd.append(_("{naam}: dit is een stack, maar Central geeft geen stack-ID", naam=d["naam"]))
        else:
            weg, lokaal, fouten = _gevolgen(d, nieuw, per_type, toe_cache, obj_cache) if d["functie"] else ([], [], [])
            vast = d["soort"] == "SWITCH" and d["functie_ruw"]        # Central weigert dit altijd
            (manueel if vast else acties).append(dict(d, nieuw=nieuw, weg=weg, lokaal=lokaal, fouten=fouten))
    voortgang(1, 1, _("klaar"))
    return {"acties": acties, "manueel": manueel, "geweigerd": geweigerd, "gelijk": gelijk}


def _post(f, body):
    """(gelukt, geweigerd, tekst). Geweigerd: Central gaf 400 of 404, dus een andere vorm proberen kan geen kwaad."""
    try:
        r = cx.api("POST", f"{CFG}/persona-assignment/{f}", None, dict({"device-function": f}, **body))
    except Exception as e:  # noqa: BLE001  (geen antwoord: het teruglezen toont wat Central deed)
        return False, False, _("geen antwoord van Central ({fout})", fout=type(e).__name__)
    if r.status_code < 300:
        return True, False, "ok"
    return False, r.status_code in (400, 404), _("fout {code}: {melding}", code=r.status_code, melding=_melding(r))


def _stack_toewijzen(f, stack_id):
    """Een stack gaat met haar stack-ID in device-id-list-v2: in device-id kent Central ze niet (bevestigd)."""
    return _post(f, {"device-id-list-v2": [{"deployment-type": "DEPLOYMENT_TYPE_STACK", "device-id-v2": stack_id}]})[2]


def uitvoeren(acties, voortgang=lambda *a: None):
    """Wijst de nieuwe functie toe en leest daarna de inventaris terug. Losse toestellen gaan per 50; weigert Central zo
    een groep, dan een voor een, zodat een onbekend toestel de andere niet tegenhoudt. Stacks gaan apart."""
    totaal, gedaan = len(acties) + 1, 0
    uit = [dict(a, resultaat="") for a in acties]
    per = {}
    for a in uit:
        if not a.get("stack"):
            per.setdefault(a["nieuw"], []).append(a)
    for f, lijst in per.items():
        for i in range(0, len(lijst), PER_KEER):
            deel = lijst[i:i + PER_KEER]
            voortgang(gedaan, totaal, _("device function {f} toewijzen", f=f))
            _gelukt, geweigerd, t = _post(f, {"device-id": [a["serial"] for a in deel]})
            for a in deel:
                a["resultaat"] = _post(f, {"device-id": [a["serial"]]})[2] if geweigerd and len(deel) > 1 else t
            gedaan += len(deel)
    for a in uit:
        if a.get("stack"):
            voortgang(gedaan, totaal, _("device function {f} toewijzen", f=a["nieuw"]))
            a["resultaat"] = _stack_toewijzen(a["nieuw"], a["stack_id"])
            gedaan += 1
    for poging in range(NAKIJKEN):
        voortgang(gedaan, totaal, _("nakijken in Central"))
        try:
            nu = _op_serial(_inventaris())
        except Exception:  # noqa: BLE001  (de wijziging is al verstuurd: het resultaat mag niet verloren gaan)
            nu = None
        if nu is not None:
            for a in uit:
                a["nu"] = (nu.get(a["serial"]) or {}).get("functie") or ""
            if all(a["nu"] == a["nieuw"] for a in uit if a["resultaat"] == "ok"):
                break
        if poging < NAKIJKEN - 1:
            slaap(PAUZE)
    for a in uit:
        if "nu" not in a:
            a["nu"] = ""
            if a["resultaat"] == "ok":
                a["resultaat"] = _("Central meldde ok, terugzien lukte niet")
        elif a["resultaat"] == "ok" and a["nu"] != a["nieuw"]:
            a["resultaat"] = _("Central meldde ok, maar toont nog {nu}", nu=a["nu"] or "-")
    voortgang(totaal, totaal, _("klaar"))
    return uit
