# Bookingmail med Supabase-login

Booking-siden viser nu mailknapperne også ved Supabase-login.
- Den separate Opret booking-knap er fjernet igen.
- Send booking mail bruger de eksisterende DK/UK/DE-skabeloner.
- send data fil danner Excel-filen, gemmer og genlæser bookingen i Supabase
  på Temporary (room_number=7) og sender derefter backupmailen.
- Hvis SMTP fejler, bevares bookingen. Et nyt forsøg genbruger én booking med
  samme oplysninger uden en ny INSERT og uden at ændre værelse eller lås.
- Findes nummeret med andre oplysninger eller flere værelser, stoppes forløbet
  før mailen. Brug Rediger booking eller Kalender til ændringer.

Mailkodeord er kodeordet til den eksisterende bookingmailkonto, ikke brugerens
Supabase-adgangskode og ikke nødvendigvis noreply-kontoen til nulstilling.
Feltet er nu maskeret. SMTP-konfiguration og afsender er ikke ændret.
Ingen mail er sendt af agenten. Fejl vises uden SMTP-detaljer eller hemmeligheder.
Ved ukendt leveringsstatus skal modtagelsen kontrolleres før genafsendelse.

Deploy portal_pages/1_Booking.py, modules/booking_write.py og denne vejledning.
Ingen SQL eller nye Secrets kræves. Test først uden Send mail direkte til gæst,
så bookingmailen kun går til den eksisterende administratormailadresse.
Kontrollér oprettelse i Kalender/Temporary, mail og datafil samt at
et nyt tryk på mailknappen ikke giver en ny bookingrække. Ryd testbooking som admin.

Lokale tests bruger mock-mail og mock-database; de dækker gemning før mail,
SMTP-fejl med bevaret booking, genafsendelse uden ny INSERT, låste/tildelte
bookinger og afvisning af samme nummer med ændrede oplysninger.
Live SMTP/modtagelse mangler brugerens test.
