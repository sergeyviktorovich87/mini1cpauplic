"""Ordinary static delivery checks for isolated reviewed-calculation UI."""
from django.test import SimpleTestCase,Client
class ReconciliationUiAssets(SimpleTestCase):
    def test_assets_and_order(self):
        c=Client()
        r=c.get('/')
        self.assertEqual(r.status_code,200)
        html=b''.join(r.streaming_content).decode()
        self.assertLess(html.index('/reconciliation-ui.js'),html.index('/bank-ui.js'))
        self.assertIn('/reconciliation-ui.css',html)
        for route in ('/reconciliation-ui.js','/reconciliation-ui.css'):
            x=c.get(route); self.assertEqual(x.status_code,200); self.assertEqual(x.headers['Cache-Control'],'private, no-store');self.assertTrue(b''.join(x.streaming_content))
