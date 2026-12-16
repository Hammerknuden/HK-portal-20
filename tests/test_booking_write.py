import unittest
from unittest.mock import Mock
from modules.booking_write import create_booking

class CreateBookingTests(unittest.TestCase):
    def test_create_and_duplicate_and_failed_readback(self):
        payload=dict(booking_number='302',season=2026,navn='BB',checkin_date='2026-10-02',checkout_date='2026-10-06')
        row=dict(payload,id=221,booking_number=302)
        for results,expected in [([[],[row],[row]],221), ([[row]],None), ([[],[row],[]],None)]:
            client=Mock(); q=client.table.return_value
            for method in ('select','eq','limit','insert'): getattr(q,method).return_value=q
            q.execute.side_effect=[Mock(data=r) for r in results]
            if expected:
                self.assertEqual(create_booking(client,payload),expected)
            else:
                with self.assertRaises(ValueError): create_booking(client,payload)
            if len(results)==1: q.insert.assert_not_called()
    def test_bad_dates_do_not_write(self):
        client=Mock()
        with self.assertRaises(ValueError):
            create_booking(client,dict(booking_number=302,season=2026,navn='BB',checkin_date='2026-10-06',checkout_date='2026-10-02'))
        client.table.assert_not_called()

    def test_backup_retry_reuses_booking_without_second_insert(self):
        payload=dict(booking_number='302',season=2027,navn='Anne',room_number=7,movable=True,
                     enkelt=False,pris=3600.0,checkin_date='2027-06-01',checkout_date='2027-06-05')
        row=dict(payload,id=221,booking_number=302,enkelt='false',pris='3600.00')
        client=Mock(); q=client.table.return_value
        for method in ('select','eq','limit','insert'): getattr(q,method).return_value=q
        q.execute.side_effect=[Mock(data=[]),Mock(data=[row]),Mock(data=[row]),Mock(data=[row])]
        self.assertEqual(create_booking(client,payload,reuse_existing=True),221)
        self.assertEqual(create_booking(client,payload,reuse_existing=True),221)
        q.insert.assert_called_once()
        q.update.assert_not_called()

    def test_backup_retry_does_not_move_or_unlock_an_assigned_booking(self):
        payload=dict(booking_number='302',season=2027,navn='Anne',room_number=7,movable=True,
                     checkin_date='2027-06-01',checkout_date='2027-06-05')
        row=dict(payload,id=221,booking_number=302,room_number=2,movable=False)
        client=Mock(); q=client.table.return_value
        for method in ('select','eq','limit'): getattr(q,method).return_value=q
        q.execute.return_value=Mock(data=[row])
        self.assertEqual(create_booking(client,payload,reuse_existing=True),221)
        q.insert.assert_not_called()
        q.update.assert_not_called()

    def test_backup_rejects_reused_number_with_different_data_or_multiple_rows(self):
        payload=dict(booking_number='302',season=2027,navn='Anne',pris=3600.0,
                     checkin_date='2027-06-01',checkout_date='2027-06-05')
        row=dict(payload,id=221,booking_number=302)
        for existing in ([dict(row,navn='Other')],[dict(row,pris=4000)],[row,dict(row,id=222)]):
            client=Mock(); q=client.table.return_value
            for method in ('select','eq','limit'): getattr(q,method).return_value=q
            q.execute.return_value=Mock(data=existing)
            with self.assertRaisesRegex(ValueError,'findes allerede'):
                create_booking(client,payload,reuse_existing=True)
            q.insert.assert_not_called()

    def test_retry_after_unconfirmed_readback_does_not_duplicate(self):
        payload=dict(booking_number='302',season=2027,navn='Anne',
                     checkin_date='2027-06-01',checkout_date='2027-06-05')
        row=dict(payload,id=221,booking_number=302)
        client=Mock(); q=client.table.return_value
        for method in ('select','eq','limit','insert'): getattr(q,method).return_value=q
        q.execute.side_effect=[Mock(data=[]),Mock(data=[row]),Mock(data=[]),Mock(data=[row])]
        with self.assertRaisesRegex(ValueError,'genlæses'):
            create_booking(client,payload,reuse_existing=True)
        self.assertEqual(create_booking(client,payload,reuse_existing=True),221)
        q.insert.assert_called_once()
