import ast
from pathlib import Path
import unittest
from unittest.mock import Mock
from unittest.mock import patch
from datetime import date

class Stop(BaseException): pass

class BookingMailTests(unittest.TestCase):
    def data_flow(self, fail=False):
        tree=ast.parse(Path('portal_pages/1_Booking.py').read_text(encoding='utf-8'))
        # Execute the real page's data-mail branch, with all I/O mocked.
        candidates=[n for n in ast.walk(tree) if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='send_data']
        node=next(n for n in candidates if any(isinstance(x,ast.Call) and isinstance(x.func,ast.Name) and x.func.id=='add_data' for x in ast.walk(n)))
        env={n.id:Mock() for n in ast.walk(node) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
        env.update(str=str, send_data=True, is_restore_test=lambda:False, int=int, Exception=Exception)
        env.update(year='2027', booking_number='302', name='Anne', fam_name='Jensen',
                   checkin_date=date(2027,6,1), checkout_date=date(2027,6,5), now=date(2026,12,16),
                   confirmation_password='test-only', additional_mail=False,
                   num_rooms=1, num_guests=2, nationalitet='DK', web='web', ankomst='', seng='dobb',
                   rabat_a=0.1, procent=0.1, email_address='guest@example.test', telefon='12345678',
                   spouse='', single_room=False, BF='Y', formatted_pristotal='3600,00',
                   pristotal=3600.0, breakfast_rabat=False, known='N', comments='', to_addr_1='admin@example.test')
        env['st'].stop.side_effect=Stop
        saver=self.enterContext(patch('modules.booking_write.create_booking', return_value=221))
        env['save_mock']=saver
        if fail: env['send_data_email'].side_effect=RuntimeError('SMTP failure')
        code=compile(ast.Module(body=[node],type_ignores=[]),'booking-mail','exec')
        return env,code
    def test_data_mail_saves_before_sending_backup(self):
        env,code=self.data_flow()
        order=Mock()
        order.attach_mock(env['add_data'],'export')
        order.attach_mock(env['save_mock'],'save')
        order.attach_mock(env['send_data_email'],'mail')
        exec(code,env)
        self.assertEqual([call[0] for call in order.mock_calls], ['export','save','mail'])
        payload=env['save_mock'].call_args.args[1]
        self.assertEqual((payload['season'],payload['room_number'],payload['booking_number']), (2027,7,'302'))
        self.assertTrue(env['save_mock'].call_args.kwargs['reuse_existing'])
    def test_mail_failure_preserves_booking_and_retry_reuses_it(self):
        env,code=self.data_flow(fail=True)
        with self.assertRaises(Stop): exec(code,env)
        env['save_mock'].assert_called_once()
        self.assertIn('Bookingen er gemt',env['st'].error.call_args.args[0])
        env['send_data_email'].side_effect=None
        exec(code,env)
        self.assertEqual(env['save_mock'].call_count,2)
        self.assertTrue(env['save_mock'].call_args.kwargs['reuse_existing'])
    def test_database_failure_never_sends_backup(self):
        env,code=self.data_flow()
        env['save_mock'].side_effect=RuntimeError('permission denied')
        with self.assertRaises(Stop): exec(code,env)
        env['send_data_email'].assert_not_called()
        self.assertIn('permission denied',env['st'].error.call_args.args[0])
    def test_empty_mail_password_does_not_create_booking(self):
        env,code=self.data_flow()
        env['confirmation_password']=''
        with self.assertRaises(Stop): exec(code,env)
        env['save_mock'].assert_not_called()
        env['send_data_email'].assert_not_called()
    def test_export_failure_does_not_create_booking_or_send_backup(self):
        env,code=self.data_flow()
        env['add_data'].side_effect=RuntimeError('export failed')
        with self.assertRaises(Stop): exec(code,env)
        env['save_mock'].assert_not_called()
        env['send_data_email'].assert_not_called()

    def test_empty_number_blocks_confirmation_in_all_languages(self):
        tree=ast.parse(Path('portal_pages/1_Booking.py').read_text(encoding='utf-8'))
        parent=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign)
                    and any(isinstance(t,ast.Name) and t.id=='booking_submitted' for t in n.targets))
        body=next(value for n in ast.walk(tree) for _,value in ast.iter_fields(n) if isinstance(value,list) and parent in value)
        start=body.index(parent)+1
        end=next(i for i in range(start,len(body)) if isinstance(body[i],ast.Assign)
                 and any(isinstance(t,ast.Name) and t.id=='send_data' for t in body[i].targets))
        nodes=body[start:end]
        for number in ('', '   ', None):
            for language in ('DK','UK','DE'):
                env={n.id:Mock() for node in nodes for n in ast.walk(node) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
                env.update(str=str, Exception=Exception, booking_submitted=True, booking_number=number, Sprog=language)
                env['st'].stop.side_effect=Stop
                with self.assertRaises(Stop):
                    exec(compile(ast.Module(body=nodes,type_ignores=[]),'confirmation','exec'),env)
                for name in ('send_danish_confirmation_email','send_english_confirmation_email','send_german_confirmation_email'):
                    env[name].assert_not_called()
                env['st'].warning.assert_called_once()
    def test_empty_number_blocks_data_mail_and_export(self):
        for number in ('', '   ', None):
            env,code=self.data_flow()
            env['booking_number']=number
            with self.assertRaises(Stop): exec(code,env)
            env['add_data'].assert_not_called()
            env['send_data_email'].assert_not_called()
            env['supabase'].table.assert_not_called()
