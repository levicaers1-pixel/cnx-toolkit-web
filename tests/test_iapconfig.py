"""Wireless-configuratie vertalen: running-config van een Instant AP (AOS 8) naar een voorstel voor new Central.
De testconfiguratie is verzonnen (geanonimiseerd), met de echte syntax van AOS 8.10."""
import json
import os

import pytest

from cnx_api import iapconfig
from test_web import server, vraag  # noqa: F401

TEKST = open(os.path.join(os.path.dirname(__file__), "data", "iap_running_config.txt"), encoding="utf-8").read()


@pytest.fixture(scope="module")
def r():
    return iapconfig.vertaal(TEKST, "2026-12-09T10:00:00")


def test_algemeen_en_koppen_van_de_sessie(r):
    a = r["algemeen"]
    assert (a["naam"], a["versie"], a["land"], a["aps"]) == ("VC-Demo", "8.10.0.0-8.10.0", "BE", 4)
    assert a["ntp"] == "0.be.pool.ntp.org"


def test_enkel_actieve_ssids_met_beveiliging_en_vlan(r):
    w = {x["essid"]: x for x in r["wlans"]}
    assert sorted(w) == ["Demo", "Demo_MW", "Demo_guest", "streaming"]
    assert w["Demo_guest"]["beveiliging"] == "Enhanced Open (OWE)" and w["Demo_guest"]["portal"] == "ClearPass Guest"
    assert w["Demo_guest"]["vlan"] == "Gasten (36)" and w["Demo_guest"]["servers"] == "CPGast"
    assert w["streaming"]["verborgen"] == "ja" and w["streaming"]["beveiliging"] == "WPA2-Personal (AES)"
    assert w["Demo_MW"]["banden"] == "5 GHz + 6 GHz" and w["Demo_MW"]["beveiliging"] == "WPA3-Personal (SAE)"
    assert w["Demo"]["beveiliging"] == "MPSK Local" and w["Demo"]["vlan"] == "Personeel (21)"     # vlan als nummer -> naam
    assert "bandbreedte per gebruiker 20000/5000 kbps" in w["Demo_guest"]["extra"]
    assert any("Demo_IoT" in n["wat"] for n in r["niet"])                                           # uitgeschakeld


def test_mpsk_rollen_en_vlan_zonder_naam(r):
    m = {x["wachtwoord"]: x for x in r["mpsk"]}
    assert m["Kassa"]["rol"] == "KASSA" and m["Kassa"]["vlan"] == "Kassa (12)" and m["MGMT"]["vlan"] == "100"
    assert {x["naam"] for x in r["rollen"]} >= {"Medewerker", "IoT", "KASSA", "MGMT", "Gast_test"}
    assert "Oud" not in {x["naam"] for x in r["rollen"]}                                           # niet gebruikt
    v = {x["id"]: x for x in r["vlans"]}
    assert v[100]["naam"] == "" and "rol MGMT" in v[100]["gebruikt"] and "rol KASSA" in v[12]["gebruikt"]
    assert any("VLAN 100" in x["tekst"] for x in r["let_op"])


def test_servers_portals_en_aandachtspunten(r):
    assert [s["naam"] for s in r["servers"]] == ["CPGast"]                     # enkel wat een actieve SSID gebruikt
    assert any("AS1_#guest#_" in n["wat"] for n in r["niet"]) and any("Demo_Clearpass" in n["wat"] for n in r["niet"])
    assert r["portals"][0]["url"] == "https://gast.voorbeeld.be/guest/freeinternet.php"
    teksten = " ".join(x["tekst"] for x in r["let_op"])
    assert "Network Device in ClearPass" in teksten and "VLAN AP 30" in teksten
    assert "mac-address equals" in teksten and "Rol Demo heeft eigen toegangsregels" in teksten and "via DNS" in teksten
    assert r["let_op"][0]["ernst"] == "bad"


def test_geheimen_alleen_als_lijst_nooit_de_waarden(r):
    soorten = sorted(g["soort"] for g in r["geheimen"])
    assert soorten.count("MPSK-wachtwoord") == 4 and soorten.count("PSK (wachtwoord)") == 2 and soorten.count("RADIUS-sleutel") == 1
    alles = json.dumps(r) + iapconfig.rapport_html(r)
    for geheim in ("1111111111", "4444444444", "8888888888", "9999999999", "0000000000000000000000", "********"):
        assert geheim not in alles


def test_niet_vertaald_met_reden(r):
    niet = {n["wat"]: n["reden"] for n in r["niet"]}
    assert "AirGroup" in niet["airgroup"] and "Passpoint" in niet["hotspot"] and "AP Uplink" in niet["wired-port-profile"]


def test_geen_iap_configuratie():
    with pytest.raises(iapconfig.Fout):
        iapconfig.vertaal("hostname switch1\ninterface 1/1/1\n no shutdown\n")


def test_via_de_server_en_in_het_engels(server):
    st, b = vraag(server + "/api/web/iap/vertaal", {"tekst": TEKST})
    r = json.loads(b)
    assert st == 200 and r["samen"]["ssids"] == 4 and r["rapport"].startswith("<!DOCTYPE html>")
    assert vraag(server + "/api/web/iap/vertaal", {"tekst": "niets"})[0] == 400
    from cnx_api import taal
    taal.zet("en")
    try:
        en = iapconfig.vertaal(TEKST)
        assert any("Network Device in ClearPass" in x["tekst"] and "virtual controller" in x["tekst"] for x in en["let_op"])
        assert "Secrets to enter again" in iapconfig.rapport_html(en)
    finally:
        taal.zet("nl")


# ---------------------------------------------------------------- controller (AOS 8 Mobility Controller / managed device)
MC = open(os.path.join(os.path.dirname(__file__), "data", "mc_running_config.txt"), encoding="utf-8").read()


@pytest.fixture(scope="module")
def m():
    return iapconfig.vertaal(MC, "2026-12-10T10:00:00", soort="controller")


def test_herkennen_en_verkeerde_keuze():
    assert iapconfig.herken(MC) == "controller" and iapconfig.herken(TEKST) == "vc"
    with pytest.raises(iapconfig.Fout, match="Controller"):
        iapconfig.vertaal(MC)
    with pytest.raises(iapconfig.Fout, match="Virtual controller"):
        iapconfig.vertaal(TEKST, soort="controller")


def test_controller_keten_vap_ssid_aaa_servers(m):
    a = m["algemeen"]
    assert (a["naam"], a["soort"], a["land"], a["apgroepen"]) == ("MC-Demo", "controller", "BE", 2)
    w = {x["essid"]: x for x in m["wlans"]}
    assert sorted(w) == ["Demo", "Demo_IoT", "Demo_guest"]                       # Demo_oud zit in geen AP-groep
    assert w["Demo"]["beveiliging"] == "WPA2-Enterprise (AES)" and w["Demo"]["vlan"] == "Personeel (21)"
    assert w["Demo"]["servers"] == "CPPM1, CPPM2" and w["Demo"]["rol"] == "medewerker (802.1X)"
    assert w["Demo_guest"]["beveiliging"] == "Open" and w["Demo_guest"]["portal"] == "CP-Gast" and w["Demo_guest"]["vlan"] == "Gasten (36)"
    assert w["Demo_IoT"]["banden"] == "2,4 GHz" and w["Demo_IoT"]["verborgen"] == "ja"
    s = {x["naam"]: x for x in m["servers"]}
    assert s["CPPM1"]["coa"] == "ja" and s["CPPM1"]["nas_id"] == "MC-Demo" and not s["CPPM2"]["coa"]
    assert m["portals"][0]["url"] == "https://cppm.demo.local/guest/gast.php"


def test_controller_rollen_groepen_en_aandachtspunten(m):
    r = {x["naam"]: x for x in m["rollen"]}
    assert r["medewerker"]["regels"] == "alles toegelaten" and r["medewerker"]["vlan"] == "Personeel (21)"
    assert r["gast"]["regels"].startswith("gast-internet: user alias intern any deny")
    assert {g["naam"]: g["ssids"] for g in m["apgroepen"]} == {"Kantoor": "Demo, Demo_guest, Demo_IoT", "Magazijn": "Demo"}
    teksten = " | ".join(x["tekst"] for x in m["let_op"])
    assert "SSID Demo wordt nu getunneld" in teksten and "Demo_IoT wordt nu getunneld" not in teksten
    assert "VLAN-pool (60,61)" in teksten and "RADIUS komt nu van de controller" in teksten and "(VLAN AP 50)" in teksten
    niet = {n["wat"]: n["reden"] for n in m["niet"]}
    assert "LMS-IP" in niet["ap system-profile"] and "geen enkele AP-groep" in niet["SSID Demo_oud (uitgeschakeld)"]
    assert "RADIUS-server Oud" in niet and "rol oud" in niet
    assert {g["naam"] for g in m["geheimen"]} == {"Demo_IoT", "CPPM1", "CPPM2"}
    assert "0a1b2c3d" not in json.dumps(m) and "AP-groepen" in iapconfig.rapport_html(m)


def test_controller_via_de_server(server):
    st, b = vraag(server + "/api/web/iap/vertaal", {"tekst": MC, "soort": "controller"})
    assert st == 200 and json.loads(b)["samen"]["ssids"] == 3
    assert vraag(server + "/api/web/iap/vertaal", {"tekst": MC})[0] == 400


def test_prompt_van_een_controller_zonder_trage_regex():
    assert iapconfig._prompt("(MC-Demo) [mynode] #show running-config") and iapconfig._prompt("(MC1) >")
    assert not iapconfig._prompt("(geen prompt) tekst") and not iapconfig._prompt("hostname x")
    import time
    t = time.time()
    iapconfig._blokken("(" + ")" + " " * 200_000 + "x")
    assert time.time() - t < 1


def test_stappenplan_voor_new_central(r, m):
    p = m["cnx"]
    voor = [s["titel"] for s in p["voor"]]
    assert voor[0].startswith("ClearPass") and "Named VLANs" in voor and "Authentication Server Group CPPM" in voor
    vlans = next(s for s in p["voor"] if s["titel"] == "Named VLANs")
    assert ["Personeel", "21"] in vlans["velden"]
    demo = next(x for x in p["ssids"] if x["essid"] == "Demo")
    titels = [s["titel"] for s in demo["stappen"]]
    assert titels == ["Rol medewerker", "WLAN Demo", "Toewijzen", "Testen"]
    wlan = dict(map(tuple, demo["stappen"][1]["velden"]))
    assert wlan["Beveiliging"] == "WPA2-Enterprise" and wlan["Authentication Server Group"] == "CPPM" and wlan["Standaardrol"] == "medewerker"
    assert any("Tunnel met gateways" in t for t in demo["stappen"][2]["tips"])
    iot = next(x for x in p["ssids"] if x["essid"] == "Demo_IoT")
    assert iot["stappen"][0]["titel"] == "Rol DEMO_IOT-DEFAULT"                  # geen rol in AOS 8: eigen standaardrol
    toewijzen = dict(map(tuple, iot["stappen"][-2]["velden"]))
    assert toewijzen["Scope"] == "Device Group(s) voor AP-groep Kantoor"           # Magazijn zendt Demo_IoT niet uit
    vc = {x["essid"]: x for x in r["cnx"]["ssids"]}
    assert "MPSK-wachtwoorden" in [s["titel"] for s in vc["Demo"]["stappen"]]
    assert any(s["titel"].startswith("Captive portal") for s in vc["Demo_guest"]["stappen"])
    h = iapconfig.stappenplan_html(m)
    assert h.startswith("<!DOCTYPE html>") and "Voorbereiding (een keer)" in h and "0a1b2c3d" not in h


def test_onverwachte_fout_geeft_json_en_geen_afgebroken_verbinding(server, monkeypatch):
    def stuk(*a, **k):
        raise RuntimeError("kapot")
    monkeypatch.setattr(iapconfig, "vertaal", stuk)
    st, b = vraag(server + "/api/web/iap/vertaal", {"tekst": "x"})
    assert st == 500 and "fout" in json.loads(b)
