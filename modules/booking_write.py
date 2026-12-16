"""Booking creation through a user-scoped Supabase client; no mail side effects."""
from datetime import date
from decimal import Decimal, InvalidOperation


def _same_backup_data(row, payload):
    # Placement/lock may already have changed in Calendar. Resending a backup
    # must neither move the row back to Temporary nor unlock it.
    for key, expected in payload.items():
        if key in {"room_number", "movable", "booking_date"}:
            continue
        if key == "breakfast_discount_exempt" and key not in row and expected is False:
            # Older schemas have the normal breakfast-discount behaviour.
            continue
        actual = row.get(key)
        if isinstance(expected, bool):
            normalized = str(actual).strip().lower()
            if normalized not in ({"true", "t", "yes", "y", "ja", "1"} if expected else
                                   {"false", "f", "no", "n", "nej", "0"}):
                return False
        elif key in {"booking_number", "season", "numb_rooms", "numb_guests", "rabat", "pris"}:
            try:
                left, right = Decimal(str(actual)), Decimal(str(expected))
                if key == "pris":
                    left, right = left.quantize(Decimal("0.01")), right.quantize(Decimal("0.01"))
                if left != right:
                    return False
            except InvalidOperation:
                return False
        elif str(actual if actual is not None else "").strip() != str(expected if expected is not None else "").strip():
            return False
    return True


def create_booking(client, payload, *, reuse_existing=False):
    """Create and read back; backup retries may reuse one matching booking.

    Reuse never updates data. A number with different details or several rows
    requires the editor, so a resend cannot silently change an existing stay.
    """
    payload = dict(payload)
    number = int(payload['booking_number'])
    season = int(payload['season'])
    if number <= 0 or not str(payload.get('navn') or '').strip():
        raise ValueError('Udfyld bookingnummer og navn.')
    if date.fromisoformat(payload['checkout_date']) <= date.fromisoformat(payload['checkin_date']):
        raise ValueError('Checkout skal være efter checkin.')
    payload.update(booking_number=number, season=season)
    existing = (client.table('hk_dtb').select('*' if reuse_existing else 'id').eq('season', season)
                .eq('booking_number', number).limit(2 if reuse_existing else 1).execute().data or [])
    if existing:
        if reuse_existing and len(existing) == 1 and existing[0].get('id') is not None and _same_backup_data(existing[0], payload):
            return existing[0]['id']
        raise ValueError('Bookingnummeret findes allerede med andre oplysninger eller flere værelser. '
                         'Brug Rediger booking eller Kalender. Ingen ny booking er oprettet.')
    try:
        rows = client.table('hk_dtb').insert(payload).execute().data or []
    except Exception as error:
        # PGRST204 rejects the request before INSERT. Only this known optional
        # field can be omitted, and only when its default false was requested.
        # Never retry uncertain connection errors or silently drop a true flag.
        missing_breakfast = (str(getattr(error, 'code', '')) == 'PGRST204'
                             and 'breakfast_discount_exempt' in str(error)
                             and 'hk_dtb' in str(error))
        if not missing_breakfast or 'breakfast_discount_exempt' not in payload:
            raise
        if payload['breakfast_discount_exempt'] is not False:
            raise ValueError('Databasen mangler feltet til morgenmad uden rabat. '
                             'Kør SQL-opdateringen 20261216_booking_breakfast_column.sql '
                             'før denne booking gemmes. Rabatvalget er ikke ændret.') from error
        payload.pop('breakfast_discount_exempt')
        rows = client.table('hk_dtb').insert(payload).execute().data or []
    if len(rows) != 1 or rows[0].get('id') is None:
        raise ValueError('Oprettelsen kunne ikke bekræftes. Kontrollér oversigten før nyt forsøg.')
    row_id = rows[0]['id']
    verified = client.table('hk_dtb').select('id,booking_number,season,navn').eq('id', row_id).execute().data or []
    if (len(verified) != 1 or verified[0].get('booking_number') != number
            or verified[0].get('season') != season or verified[0].get('navn') != payload['navn']):
        raise ValueError('Bookingen kunne ikke genlæses. Kontrollér oversigten før nyt forsøg.')
    return row_id
