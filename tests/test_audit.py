import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from it_aic_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Italian AIC code', 'Italian AIC number', 'Italy AIC', 'Italy AIC number', 'it.aic', 'AIC drug code', 'codice AIC'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate AIC', 'We check drug code'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Italian AIC code\n```\n~~~\ncheck it.aic\n~~~')), (False, False))

    def test_evidence(self):
        for func in ('validate', 'is_valid', 'validate_base10', 'validate_base32'):
            for source in (f'import stdnum.it.aic\nstdnum.it.aic.{func}(x)', f'import stdnum.it.aic as c\nc.{func}(x)', f'from stdnum.it import aic as c\nc.{func}(x)', f'from stdnum.it.aic import {func} as v\nv(x)'):
                self.assertTrue(evidence(source), source)
        for source in ('validate_it_aic(x)', 'is_valid_italian_aic_code(x)', 'check_italy_aic_number(x)', 'verify_codice_aic(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.it.aic import validate as v\nv = other\nv(x)', 'from stdnum.it import aic as c\nc = other\nc.validate(x)', 'validate_it_aic = other\nvalidate_it_aic(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for func in ('compact', 'calc_check_digit', 'to_base32', 'from_base32'):
            self.assertFalse(evidence(f'from stdnum.it import aic\naic.{func}(x)'))
        for module in ('stdnum.it.codicefiscale', 'stdnum.it.iva', 'stdnum.is_.vsk', 'stdnum.luhn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_it_aic\nvalidate_it_aic(x)', f'from {package} import {name} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Italian AIC code.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.it.aic import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'it_aic_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-it-aic-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Italian AIC code.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.it.aic import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-it-aic-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Italian AIC code.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'it_aic_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'it_aic_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.it import aic
        for name in ('compact', 'validate', 'is_valid', 'validate_base10', 'validate_base32', 'calc_check_digit', 'to_base32', 'from_base32'):
            self.assertTrue(callable(getattr(aic, name)))
        for name in ('format', 'checksum', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert', 'to_vat'):
            self.assertFalse(hasattr(aic, name), name)

    def test_compact(self):
        from stdnum.it import aic
        for value, expected in ((' 000 307 052 ', '000307052'), ('009cvd', '009CVD'), ('', ''), ('IT000307052', 'IT000307052'), ('０００３０７０５２', '000307052'), ('1-2.3_+4', '1-2.3_+4'), ('\t1\t2\n', '1\t2')):
            self.assertEqual(aic.compact(value), expected)

    def test_valid_and_errors(self):
        from stdnum.it import aic
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidComponent, InvalidChecksum
        for value, expected in (('000307052', '000307052'), ('009CVD', '000307052'), ('009cvd', '000307052'), ('000000000', '000000000')):
            self.assertEqual(aic.validate(value), expected)
            self.assertTrue(aic.is_valid(value))
        for error, values in ((InvalidLength, ('', ' ', '12345', '1234567', '00030705', '0003070520', 'ZZZZZZ', '009-CVD')), (InvalidFormat, ('00030705A', '009CVA', '009CVE', '009CVI', '009CVO')), (InvalidComponent, ('100307052',)), (InvalidChecksum, ('000307053', '000000001', '009CVU', '000001'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        aic.validate(value)
                    self.assertFalse(aic.is_valid(value))

    def test_helpers(self):
        from stdnum.it import aic
        from stdnum.exceptions import InvalidFormat
        for value, expected in (('00030705', '2'), ('000307052', '2'), ('', '0'), ('1', '1')):
            self.assertEqual(aic.calc_check_digit(value), expected)
        with self.assertRaises(ValueError):
            aic.calc_check_digit('a')
        for value, expected in (('000307052', '009CVD'), ('0', '000000')):
            self.assertEqual(aic.to_base32(value), expected)
        for value in ('009CVD', ''):
            with self.assertRaises(InvalidFormat):
                aic.to_base32(value)
        for value, expected in (('009CVD', '000307052'), ('', '000000000'), ('ZZZZZZ', '1073741823')):
            self.assertEqual(aic.from_base32(value), expected)
        with self.assertRaises(InvalidFormat):
            aic.from_base32('A')
