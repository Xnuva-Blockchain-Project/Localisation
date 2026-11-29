import sys
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from reconcile_catalogue import reconcile, index, tokens, signature


def catalogue(messages, language="es"):
    return ET.fromstring(
        f'<TS version="2.1" language="{language}"><context>'
        f'<name>Wallet</name>{messages}</context></TS>'
    )


def message(source, translation="", attrs=""):
    return f'<message {attrs}><source>{source}</source>{translation}</message>'


class ReconciliationTests(unittest.TestCase):
    def test_native_and_shared_review(self):
        a = message("Send %1", "<translation>Enviar %1</translation>")
        b = message("Receive", "<translation>Recibir</translation>")
        template = catalogue(a + b, "en")
        output, counts = reconcile(template, catalogue(a), catalogue(b))
        entries = list(index(output).values())
        self.assertEqual(entries[0].find("translation").text, "Enviar %1")
        self.assertEqual(entries[1].find("translation").get("type"), "unfinished")
        self.assertEqual(counts, {"native": 1, "shared_review": 1})

    def test_placeholder_mismatch_and_changed_brand(self):
        template = catalogue(message("Send %1") + message("Duprezo Core"), "en")
        native = catalogue(message("Send %1", "<translation>Enviar</translation>")
                           + message("Bitcoin Core", "<translation>Bitcoin Core</translation>"))
        output, counts = reconcile(template, native)
        self.assertEqual(counts["fallback"], 2)
        self.assertTrue(all(m.find("translation").get("type") == "unfinished"
                            for m in index(output).values()))

    def test_unfinished_native_not_overridden(self):
        template = catalogue(message("Send"), "en")
        native = catalogue(message("Send", '<translation type="unfinished"/>'))
        common = catalogue(message("Send", "<translation>Enviar</translation>"))
        _, counts = reconcile(template, native, common)
        self.assertEqual(counts["fallback"], 1)

    def test_plural_count(self):
        m = message("%n blocks", "<translation><numerusform>%n bloque</numerusform>"
                    "<numerusform>%n bloques</numerusform></translation>", 'numerus="yes"')
        template = catalogue(m, "en")
        native = catalogue(m)
        self.assertEqual(reconcile(template, native, plural_count=2)[1]["native"], 1)
        self.assertEqual(reconcile(template, native, plural_count=3)[1]["fallback"], 1)
        self.assertEqual(reconcile(template, native)[1]["fallback"], 1)

    def test_duplicates_and_language(self):
        m = message("Send")
        with self.assertRaises(ValueError):
            index(catalogue(m + m))
        with self.assertRaises(ValueError):
            reconcile(catalogue(m, "en"), catalogue(m), catalogue(m, "fr"))

    def test_determinism_and_no_mutation(self):
        template = catalogue(message("Send"), "en")
        native = catalogue(message("Send", "<translation>Enviar</translation>"))
        before = ET.tostring(native)
        self.assertEqual(ET.tostring(reconcile(template, native)[0]),
                         ET.tostring(reconcile(template, native)[0]))
        self.assertEqual(ET.tostring(native), before)

    def test_printf_order(self):
        self.assertNotEqual(signature("%s %d"), signature("%d %s"))
        self.assertEqual(signature("%1 %2"), signature("%2 %1"))
        template = catalogue(message("%s %d"), "en")
        native = catalogue(message("%s %d", "<translation>%d %s</translation>"))
        self.assertEqual(reconcile(template, native)[1]["fallback"], 1)

    def test_english_template_and_malformed_identity(self):
        with self.assertRaises(ValueError):
            reconcile(catalogue(message("Send"), "fr"), catalogue(message("Send")))
        with self.assertRaises(ValueError):
            index(catalogue(message("Send", attrs='numerus="invalid"')))
        with self.assertRaises(ValueError):
            index(catalogue(message("Send", "<translation>A</translation><translation>B</translation>")))

    def test_placeholder_multiplicity(self):
        self.assertNotEqual(tokens("%1 %1"), tokens("%1"))
        self.assertEqual(tokens("%1 %2"), tokens("%2 %1"))


if __name__ == "__main__":
    unittest.main()
