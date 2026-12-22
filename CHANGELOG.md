# Changelog

Versienummers volgen MAJOR.MINOR.PATCH.

## 0.5.8 (2026-12-22)

- **Device function**: een switch of stack die al een functie heeft, kan geen andere krijgen. Central weigert dat (*Device
  function cannot be changed for SWITCH*). Het plan stuurt zulke switches niet meer op, maar toont de stappen via
  GreenLake en wat enkel voor de oude functie is ingesteld.
- Een stack zonder functie krijgt er een met haar stack-ID, in de vorm die Central herkent (`device-id-list-v2`).

## 0.5.7 (2026-12-22)

- **Device function** werkt nu ook voor een VSF-stack. De toolkit stuurt de stack-ID in plaats van de serienummers van
  de leden, die Central weigerde met *Device info not found for serial/stack ID*.
- Weigert Central een groep toestellen, dan probeert de toolkit ze een voor een: een onbekend toestel houdt de andere
  niet meer tegen.

## 0.5.6 (2026-12-22)

- Nieuw tabblad **Device function**: wijzig via de API de device function van switches, gateways en access points die al
  in new Central staan. Het plan toont welke profielen en lokale objecten enkel voor de oude functie zijn ingesteld; na
  het uitvoeren leest de toolkit terug en kan je een plan maken om terug te zetten. Nog niet getest op een echte Central.

## 0.5.5 (2026-12-17)

- Geen *SyntaxError: Unexpected token '<'* meer. Krijgt de browser een HTML-foutpagina van de hosting (bv. Azure terwijl
  de server opnieuw opstart, HTTP 502/503/504), dan probeert hij het na 3 seconden een keer opnieuw, en anders volgt
  een duidelijke melding met de HTTP-status. De server beantwoordt ook elke onverwachte fout als JSON (met het pad en
  het type in de log), in plaats van de verbinding af te breken.

## 0.5.4 (2026-12-10)

- Wireless-config: knop **Vertaal naar CNX-profielen** met een stappenplan per SSID voor new Central, volgens de VSG.
  Eerst de voorbereiding (een keer): ClearPass Network Device voor het AP-subnet, Named VLANs, AP Uplink,
  Authentication Servers en Server Groups. Daarna per SSID: rollen (met policy), MPSK, captive portal, het WLAN-profiel
  met alle velden, toewijzen (scope en Device Function) en testen. Af te vinken en te downloaden als HTML.

## 0.5.3 (2026-12-10)

- Lijsten springen niet meer naar boven: na een vinkje (of een andere klik) blijft de scrollbalk van de tabel op dezelfde
  hoogte. Geldt voor Onboarden, Overrides, GreenLake Onboarding, Voor/na-controle, AP-migratie en Wireless-config.

## 0.5.2 (2026-12-10)

- Wireless-config: de prompt van een controller wordt herkend zonder reguliere expressie. Een lange regel kon de
  vertaler zeer traag maken (CodeQL py/polynomial-redos in 0.5.1). Gebruik 0.5.2 in plaats van 0.5.1.

## 0.5.1 (2026-12-10)

- **Wireless-config** kent nu ook de configuratie van een AOS-8 controller (Mobility Controller of managed device). Kies
  bovenaan *Virtual controller* of *Controller*. Bij een controller volgt de vertaler de keten ap-group -> virtual-ap ->
  ssid-profile + aaa profile -> server-group -> RADIUS-server, met de rollen (en hun ACL's), externe captive portals,
  CoA, AP-groepen en radio. Aandachtspunten voor getunnelde SSID's (forward-mode tunnel), VLAN-pools, interne captive
  portals en rollen via server-group of derivation rules. Wie de verkeerde soort plakt, krijgt een melding.

## 0.5.0 (2026-12-09)

- Nieuw tabblad **Wireless-config**: de running-config van Instant APs (AOS 8, virtual controller) vertalen naar een
  voorstel voor new Central: WLAN's, Named VLANs, rollen, MPSK, RADIUS-servers, captive portals en radio, met
  aandachtspunten (o.a. het AP-subnet in ClearPass), de lijst van geheimen om opnieuw in te vullen en wat niet vertaald
  wordt. Rapport als HTML. Leest enkel; de geheimen komen nooit in het resultaat.
- Werkmap `docs/sjablonen/CNX-bulk-aliassen.xlsx` (en `build/maak_werkmap.py`): het bulk-importbestand voor beheer-IP
  en hostname per switch zonder de toolkit maken, met controle per rij.

## 0.4.4 (2026-12-01)

- De sessie verliep terwijl je in de pagina werkte zonder iets naar de server te sturen (bv. tien switches nakijken in
  Onboarden). Op Azure schaalt de container na een paar minuten zonder verkeer naar nul, en dan zijn de sessies weg.
  De pagina vraagt nu elke 2 minuten de status op, zolang je de laatste 30 minuten iets deed in de pagina.

## 0.4.3 (2026-12-01)

- Overrides controleren: profielen waarvan een switch er maar een heeft (lokaal beheer, switch-systeem, DNS, NTP, STP)
  worden vergeleken met het profiel op de scope erboven, ook als de naam verschilt. Zo staat bv.
  `sys-local-management-profile` uit de import niet meer als "alleen op deze switch", maar als overbodig of afwijkend
  tegenover het profiel op Global, en kan het gewist worden.

## 0.4.2 (2026-12-01)

- Overrides controleren: nieuwe lijst **Andere profielen op de switch** met elk profiel dat rechtstreeks aan de switch
  toegewezen is, van een type dat de vergelijking niet kent (zoals System Administration na de import uit Classic).
- Lokaal beheer (local-management) is een gewone override: vergeleken met wat de switch erft en te wissen. Staat het
  nergens hoger, dan wist de toolkit het niet (anders verliest de switch zijn beheertoegang).

## 0.4.1 (2026-11-26)

- Aanmelden met een API-client voor HPE GreenLake Platform: met de workspace-ID haalt de toolkit het token voor Central
  bij GreenLake (de oude manier gaf "401 Invalid access token") en meldt hij met dezelfde client ook aan bij de
  GreenLake-API. Een aanmelding voor alle tabbladen.

## 0.4.0 (2026-11-26)

- Nieuw tabblad **GreenLake Onboarding**: een lijst met toestellen (plakken, CSV of xlsx) in GreenLake zetten, aan
  new Central en een subscription toewijzen, en in Central aan een site, device group en device function. Aparte
  aanmelding met een GreenLake-API-client, of een aanmelding voor alles: met een API-client voor HPE GreenLake
  Platform rechtsboven gebruikt het tabblad die aanmelding ook voor GreenLake. Optioneel een workspace-ID voor de
  token-URL van GreenLake. Eerst een plan; standaard een proef (dry-run in GreenLake). Nog niet getest tegen een echte
  GreenLake.

## 0.3.0 (2026-11-26)

- Nieuw tabblad **Voor/na-controle**: een snapshot van het netwerk (status en firmware per toestel, status en buur per
  switchpoort, aantal clients per SSID en per AP) voor en na een change, en een vergelijking die toont wat offline of
  down ging, wat een andere buur kreeg en waar clients wegvielen. Leest enkel; de snapshots staan in de browser, met
  exporteren en laden.
- AP-migratie: **Na de migratie: APs afwerken in Central**. De APs uit de AOS-8-inventaris worden in Central gezocht
  op serienummer of MAC, hernoemd naar hun AOS-8-naam en per AP-groep aan een site en device group toegewezen. Eerst
  een plan, dan uitvoeren, met nakijken en een logboek.
- Tabellen: de filterknoppen (zoals Aandacht) worden ook vertaald.

## 0.2.3 (2026-11-26)

- AP-migratie: knop **Vergeten** wist de inventaris, de afgevinkte stappen en de gekozen clusters van een klant uit de
  browser (na bevestiging). Uitleg erbij voor een gedeelde pc.
- Tijden in de lokale tijd van de gebruiker: de browser stuurt zijn tijd mee (kop `X-Tijd`). Het inlezen van een
  inventaris, het AOS-10-rapport, het migratieplan en de naam van het importbestand toonden in servermodus de tijd van
  de server (UTC).

## 0.2.2 (2026-11-25)

- Handleiding, README en privacyverklaring verwijzen naar het publieke exemplaar op https://cnx.caersultancy.com.
- Azure-script: `-Domein cnx.voorbeeld.be` koppelt een eigen domein met een gratis certificaat. Zonder DNS-records toont
  het welke records je moet maken (met de waarden); gekoppelde domeinen blijven bij elke update toegelaten.

## 0.2.1 (2026-11-25)

- Privacyverklaring in het Nederlands en het Engels (`PRIVACY.nl.md`, `PRIVACY.md`), ook in de app op `/privacy`, met
  een link onderaan de pagina en op de pilotpagina. Bereikbaar zonder sessie of pilotcode.
- CodeQL staat aan (Python en GitHub Actions). De eerste scan vond twee meldingen, allebei opgelost: een extra
  controle dat het importbestand in de werkmap blijft (lokale app), en een robuustere regex in een test.

## 0.2.0 (2026-11-25)

- GitHub Actions op een vaste commit-SHA (met het versienummer erbij), het basisimage op een vaste digest, en
  `.github/dependabot.yml`: Dependabot stelt elke week updates voor (actions, basisimage, pip).
- Repository: private vulnerability reporting, kwetsbaarheidsmeldingen en Dependabot-beveiligingsupdates staan aan.
- De webapp in het Engels: een knop NL/EN rechtsboven (standaard de taal van de browser, onthouden in een cookie).
  Ook meldingen en bevindingen van de server, het AOS-10-rapport, het migratieplan, de pilotpagina en de handleiding
  komen in de gekozen taal. De commandolijn blijft Nederlands.
- Handleiding nagekeken en bijgewerkt: verwijzingen naar de weggehaalde commando's `cnx invoer` en `cnx overrides`
  eruit, de gehoste versie, pilotcode en taalkeuze erbij, dezelfde woorden als in het scherm (afwijkend, overbodig,
  alleen op deze switch), en links in de handleiding in de app werken. Nieuw: `MANUAL.md` (Engels).
- Aanmeldvenster: de uitleg klopt nu ook in servermodus (de gegevens blijven in het geheugen van de toolkit, voor deze
  sessie).

## 0.1.4 (2026-11-25)

Beveiliging, na een audit:

- AP-migratie: grenzen tegen kwaadaardige Excel-bestanden. Een bestand van minder dan 1 kB kon 110 MB geheugen en
  19 seconden rekentijd kosten (en met iets meer de container laten crashen). Nu: hoogstens 20 MB uitgepakt,
  500 onderdelen, 256 kolommen, 100.000 rijen en 1 miljoen cellen, bladen worden rij per rij gelezen, een DOCTYPE
  wordt geweigerd, hoogstens 10 bestanden per inlezing.
- Servermodus: hoogstens 2 AP-migraties tegelijk op de server, uploads voor AP-migratie tot 8 MB.
- Servermodus: `X-Forwarded-For` telt enkel met `CNX_PROXY=1` (achter een proxy die de kop zelf zet, zoals Azure
  Container Apps; het script zet dit). Anders telt het adres van de verbinding. Daarnaast hoogstens 60 foute
  pilotcodes per minuut voor de hele server.
- Time-out van 60 seconden op stille verbindingen.
- Koppen: `Strict-Transport-Security` in servermodus, en een `Content-Security-Policy` met een nonce per pagina.
- Servermodus: een onverwachte fout geeft een algemene melding in plaats van de Python-fout (het type staat in de log).

## 0.1.3 (2026-11-25)

- Pilotcode voor de servermodus: met `CNX_PILOTCODE` gezet krijgt een bezoeker eerst een pagina die om de code vraagt;
  zonder juiste code blijven de app en de API dicht. Hoogstens 10 foute codes per bezoeker per kwartier, nieuw
  sessie-id na de juiste code, de code komt nooit in de logs. Het Azure-script zet ze als geheim (`-Pilot`, de code
  wordt gevraagd en niet getoond) of haalt ze weg (`-GeenPilot`).
- Azure-script: standaardregio North Europe (West Europe nam geen nieuwe klanten aan).

## 0.1.2 (2026-11-25)

- Weg: `cnx overrides` (het oude aparte wisscherm voor VLAN's) en `cnx invoer` (de oude invulpagina). Overrides wissen
  gebeurt in de webapp (Overrides controleren), het uploadbestand maak je in Onboarden of met `cnx alias`.
- Het Azure-script slaat een bestaande resourcegroep over en geeft een tip als een regio geen nieuwe klanten aanneemt.

## 0.1.1 (2026-11-25)

- Servermodus klaar voor publiek gebruik zonder login: hoogstens 20 nieuwe sessies per bezoeker per minuut (zodat
  niemand alle sessies kan opeisen), sessies die niet bij Central aangemeld zijn verdwijnen na 10 minuten, en een
  vermelding onderaan de pagina (niet van HPE, niets bewaard, gebruik op eigen risico, link naar de broncode).
- `deploy/azure-containerapps.ps1` en handleiding `docs/AZURE.md`: de toolkit gratis op Azure Container Apps zetten.

## 0.1.0 (2026-11-24)

- Start van de webversie, gebaseerd op CNX Toolkit 1.25.2: Onboarden (switches en Mobility Gateways), Overrides
  controleren, AP-migratie (AOS-8 naar AOS-10: gereedheid en migratieplan per cluster).
- Open source onder de Apache License 2.0.
- Een eigen verbinding met Central per gebruiker (voorbereiding op de servermodus). Lopende ophalingen en
  wisplannen horen bij de gebruiker die ze startte. Lokaal (`cnx web`, de exe) werkt alles zoals voorheen.
- `cnx web --zonder-opslag`: niets op schijf. Importbestanden en het logboek van overrides wissen gaan als download
  naar de browser; het tabblad Instellingen verdwijnt.
- AP-migratie: de inventaris en de afgevinkte stappen staan in de browser, niet meer in `cnx-web/migratie`. Nieuw:
  **Exporteren** en **Migratiebestand laden...** om een plan door te geven of op een andere pc verder te werken.
- Overrides wissen: knop **Logboek downloaden**.
- `cnx web --server`: servermodus voor meerdere gebruikers achter een reverse proxy. Toegelaten hostnamen
  (`--host-naam` of `CNX_HOSTS`), een sessie en CSRF-token per browser, cookie HttpOnly/Secure/SameSite=Strict, nieuw
  sessie-id na aanmelden, sessie en secret weg na 30 minuten zonder activiteit, maximaal 500 sessies en 3 lopende
  taken per sessie, uploads tot 20 MB, logs zonder parameters of gegevens, veiligheidskoppen en `/gezond` voor de
  gezondheidscheck. Aanmelden enkel bij https-adressen op `arubanetworks.com` (`CNX_CENTRAL_DOMEINEN`).
- De webapp bedient de routes van de oude overrides-app (`/api/switches`, `/api/overrides`, `/api/wissen`) niet meer.
- Container-image (`Dockerfile`): servermodus, zonder root, werkt alleen-lezen. Bij elke tag op
  `ghcr.io/levicaers1-pixel/cnx-toolkit-web`.
