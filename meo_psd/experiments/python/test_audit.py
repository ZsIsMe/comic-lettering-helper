import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from audit_psd import inspect_page


class AuditTests(unittest.TestCase):
    def test_preservation_and_missing_text(self):
        with TemporaryDirectory(prefix='meopy-test-') as folder:
            source, output = (Path(folder) / n for n in ('source.psd', 'output.psd'))
            psd = PSDImage.new('RGB', (32, 32))
            PixelLayer.frompil(Image.new('RGB', (32, 32), 'white'), psd, name='background')
            psd.save(source)
            psd.save(output)
            self.assertTrue(inspect_page(output, [], source)['structural_ok'])
            missing = inspect_page(output, [{'text': '缺字'}], source)
            self.assertFalse(missing['structural_ok'])
            self.assertEqual(missing['missing_text'], {'缺字': 1})
            changed = PSDImage.open(output)
            changed[0].name = 'renamed background'
            changed.save(output)
            self.assertFalse(inspect_page(output, [], source)['source_layers_preserved'])


if __name__ == '__main__':
    unittest.main()
