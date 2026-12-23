"""Synthetic guards for the offline USB-update audit; no firmware needed."""
import tempfile
import unittest
from pathlib import Path

from epl9_usb_update_audit import HANDLER_OPS, MODE_UPDATE_OPS, local_output


class UsbUpdateAuditGuards(unittest.TestCase):
    def test_registration_op_table_is_well_formed(self):
        all_ops = {o for ops in MODE_UPDATE_OPS.values() for o in ops}
        self.assertTrue(all_ops <= {f'0x{k:04x}' for k in HANDLER_OPS})
        self.assertEqual(sorted(MODE_UPDATE_OPS), list(range(9)))

    def test_mtp_mode_has_no_update_ops(self):
        self.assertEqual(MODE_UPDATE_OPS[4], [])

    def test_storage_and_pcm_modes_share_update_ops(self):
        self.assertEqual(MODE_UPDATE_OPS[0], MODE_UPDATE_OPS[5])
        self.assertEqual(MODE_UPDATE_OPS[0], MODE_UPDATE_OPS[6])
        self.assertIn('0x9121', MODE_UPDATE_OPS[0])
        self.assertIn('0x9123', MODE_UPDATE_OPS[0])

    def test_output_directory_must_be_new_and_under_local(self):
        with tempfile.TemporaryDirectory() as t:
            outside = Path(t) / 'out'
            with self.assertRaises(ValueError):
                local_output(outside)


if __name__ == '__main__':
    unittest.main()
