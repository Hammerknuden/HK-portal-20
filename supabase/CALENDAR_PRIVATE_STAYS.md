# Private ophold i kalenderen

## Installation

Kør hele `migrations/20261213_calendar_private_stays.sql` i Supabase SQL Editor
som postgres, før appændringerne deployes. Den forudsætter de eksisterende
portalroller fra `enable_portal_roles.sql`. Installation opretter ingen bookinger
eller private ophold og ændrer ikke eksisterende bookingdata.

Hvis tabellen mangler eller ikke kan læses, stopper Kalender med en forklaring.
Den viser ikke en ufuldstændig belægning som ledig plads.

## Brug

På Booking-siden kan du vælge **pvt** i web-listen øverst under Ny booking.
Så åbnes den private formular med værelse 6 som standard. Bookingnummer,
prisberegning og gæstemails vises ikke i dette forløb.

Under kalenderen findes **Private ophold (pvt)**. Vælg **Nyt privat ophold**,
udfyld perioden og eventuelt navn og note. Værelse 6 er valgt som standard;
værelse 1–7 kan vælges. Tryk **Gem privat ophold**.

Opholdet vises gult med PVT. Hover og kort tryk viser navn, note, værelse og datoer.
Klik på markeringen vælger opholdet i den særskilte private redigering.
Et eksisterende ophold kan ændres eller slettes samme sted. Ændringer foretages
via formularen; private ophold flyttes ikke ved træk eller af optimering.

Tabellen `calendar_private_stays` indeholder ikke bookingnummer eller webfelt.
PVT er en kalenderbetegnelse. Private ophold indgår ikke i bookingoversigten,
statistik, morgenmad, afstemning, gæsteregistrering eller gæstemails.
De gemmes heller ikke i `hk_dtb` eller `historie_new`.

## Belægning og adgang

Perioder bruger samme ankomst/afrejse-regel som bookinger: afrejsedagen er ledig.
Blokeringen gælder også på tværs af sæsoner. Annullerede bookinger frigiver plads,
med samme gruppering efter bookingnummer og sæson som resten af portalen.

Database-triggere kontrollerer både private ophold og ændringer i `hk_dtb`.
De gælder også direkte bookingoprettelse, redigering, værelsesbytte og de eksisterende
kalender-/optimerings-RPC'er. Begge tabellers skrivehandlinger bruger samme tabel-lås;
konflikter afvises samlet. Kalenderens klient og optimeringssøgning kontrollerer
desuden private ophold, inden et forslag kan gemmes.

Eksisterende aktive portalbrugere kan læse og administrere private ophold via RLS.
Anonyme og deaktiverede brugere har ingen adgang. Formularen kontrollerer
`updated_at`, så en anden brugers nyere ændring ikke overskrives ubemærket.

Husk at medtage den nye tabel i projektets almindelige databasebackup.

## Kontrol efter installation

Opret et privat ophold på værelse 6 og kontrollér gul markering, hover, redigering
og sletning. Forsøg at oprette eller flytte en booking til samme værelse og periode;
databasen skal afvise overlap. Afprøv også det modsatte: et privat ophold oven i en
booking skal afvises. Ophold med afrejse på næste opholds ankomstdag er tilladt.

Python-tests dækker adapter, kalender, hoverdata, kladder, optimering, formularer,
adgangsfilter og genlæsning. SQL og PL/pgSQL er syntakskontrolleret. Kontrollen i
det konkrete Supabase-projekt kræver, at SQL-opdateringen er installeret.
