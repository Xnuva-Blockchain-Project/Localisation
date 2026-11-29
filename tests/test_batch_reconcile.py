import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from batch_reconcile import run


class BatchTests(unittest.TestCase):
    def test_batch_and_blocked_catalogue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            native = root / "native"
            common = root / "common"
            native.mkdir()
            common.mkdir()
            template = root / "template.ts"
            template.write_text('<TS language="en"><context><name>Wallet</name><message><source>Send</source></message></context></TS>')
            valid = native / "bitcoin_es.ts"
            valid.write_text('<TS language="es"><context><name>Wallet</name><message><source>Send</source><translation>Enviar</translation></message></context></TS>')
            (native / "bitcoin_fr.ts").write_text("<broken")
            before = valid.read_bytes()
            report = run(native, common, template, root / "review", {})
            self.assertEqual([r["status"] for r in report["catalogues"]], ["REVIEW", "BLOCKED"])
            self.assertEqual(valid.read_bytes(), before)
            self.assertTrue((root / "review" / valid.name).is_file())
            self.assertFalse((root / "review" / "bitcoin_fr.ts").exists())
            self.assertEqual(json.loads((root / "review" / "inventory.json").read_text()), report)
            with self.assertRaises(FileExistsError):
                run(native, common, template, root / "review", {})


if __name__ == "__main__":
    unittest.main()
