"""Exercise the actual XML loader with synthetic configuration and no TensorFlow."""
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import build_dual
import j20_dual


class XmlRouting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name).resolve()
        build_dual.fixture(self.app)
        self.xml = self.app / "offline_check/models/videolist.xml"
        for name in ("saved_model", "saved_model_horizontal"):
            root = self.app / "models" / name
            (root / "variables").mkdir(parents=True)
            for part in ("saved_model.pb", "variables/variables.index",
                         "variables/variables.data-00000-of-00001"):
                (root / part).touch()

    def read(self, attr=None):
        if attr is not None:
            text = self.xml.read_text(encoding="utf8")
            self.xml.write_text(text.replace('model_horizontal="./models/saved_model_horizontal"', attr),
                                encoding="utf8")
        cwd = Path.cwd()
        try:
            os.chdir(self.app / "offline_check")
            with patch.dict(sys.modules, pylogger=Mock()), patch.object(j20_dual, "TEST", True), \
                    patch.object(j20_dual, "APP", self.app):
                cfg = runpy.run_path(str(build_dual.ROOT / "config.py"))["cfg"]
                j20_dual.configure(cfg)
                return cfg
        finally:
            os.chdir(cwd)

    def test_dual(self):
        cfg = self.read()
        self.assertEqual(Path(cfg.dnn_model), self.app / "models/saved_model")
        self.assertEqual(Path(cfg.dnn_model_horizontal), self.app / "models/saved_model_horizontal")

    def test_legacy(self):
        with patch.dict(os.environ, J20_BAC_HORIZONTAL_MODEL="unused"):
            self.assertEqual(self.read("").dnn_model_horizontal, "")

    def test_empty(self):
        with self.assertRaisesRegex(ValueError, "Empty model_horizontal"):
            self.read('model_horizontal=" "')

    def test_missing(self):
        with self.assertRaisesRegex(RuntimeError, "Missing model"):
            self.read('model_horizontal="missing"')

    def test_same(self):
        with self.assertRaisesRegex(RuntimeError, "different"):
            self.read('model_horizontal="./models/saved_model"')

    def test_custom(self):
        (self.app / "models/saved_model_horizontal").rename(self.app / "custom")
        self.assertEqual(Path(self.read('model_horizontal="custom"').dnn_model_horizontal),
                         self.app / "custom")
