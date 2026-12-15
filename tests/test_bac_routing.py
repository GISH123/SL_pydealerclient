"""Offline JK regression. No production XML, login, camera or model weights."""
import importlib.util
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import tensorflow as tf

from model_class_mapping import MAPPING_NUMERIC_FOLDER_LEXICOGRAPHIC

KEY = 'J20_BAC_HORIZONTAL_MODEL'


class Routing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v, self.h = [str(Path(tmp.name) / x) for x in ('v', 'h')]
        for path in (self.v, self.h):
            os.mkdir(path)
        self.cfg = SimpleNamespace(
            dnn_model=self.v, gametype='BAC', onelabel=1, videoheight=48, videowidth=80,
            model_class_mapping_mode=MAPPING_NUMERIC_FOLDER_LEXICOGRAPHIC,
            scoremap={i: .90 for i in range(53)})
        self.active = SimpleNamespace(gmtype='BAC')
        stubs = dict(config=SimpleNamespace(cfg=self.cfg), pylogger=Mock(),
                     datamanager=SimpleNamespace(DataMgrInstance=lambda: self.active),
                     prepare_data=SimpleNamespace(load_and_preprocess_image=Mock(
                         side_effect=AssertionError('expected JK preprocessing'))))
        env = patch.dict(os.environ, {KEY: self.h})
        env.start()
        self.addCleanup(env.stop)
        # Restore only our stubs. Resetting all of sys.modules can reload
        # native OpenCV bindings between tests and break cv2.typing.
        for name, stub in stubs.items():
            if name in sys.modules:
                self.addCleanup(sys.modules.__setitem__, name, sys.modules[name])
            else:
                self.addCleanup(sys.modules.pop, name, None)
            sys.modules[name] = stub
        # cardinfo imports the temporary logger when first loaded here.
        if 'cardinfo' not in sys.modules:
            self.addCleanup(sys.modules.pop, 'cardinfo', None)
        spec = importlib.util.spec_from_file_location(
            'offline_detector', Path(__file__).resolve().parents[1] / 'detector.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.Detector = module.Detector
        self.image = np.random.default_rng(42).integers(256, size=(48, 80, 3), dtype=np.uint8)
        self.base = Mock(return_value=tf.one_hot([1], 54))
        self.horizontal = Mock(return_value=tf.one_hot([2], 54))
        self.loader = Mock(side_effect={self.v: self.base, self.h: self.horizontal}.__getitem__)

    def build(self):
        with patch.object(tf.saved_model, 'load', self.loader):
            return self.Detector()

    def predict(self, detector, index):
        result = detector.do_predict_one_label_jk_preprocess(self.image, 'round', index, False, 7)
        self.assertEqual(len(result), 5)
        return tuple((r.init, getattr(r, 'classid', None), float(getattr(r, 'score', 0)),
                      getattr(r, 'box', None)) for r in result[:2]) + result[2:]

    def test_mixed_and_parallel(self):
        d = self.build()
        d.warmup()
        self.assertEqual([c.args[0] for c in self.loader.call_args_list], [self.v, self.h])
        self.assertEqual((self.base.call_count, self.horizontal.call_count), (2, 2))
        indices = [5, 2, 6, 3, 4, 1, np.int64(5), None, 0, 7, '6', 5.0, -1]
        expected = [10, 1, 10, 1, 1, 1, 10] + [1] * 6
        for i, cls in zip(indices, expected):
            self.base.reset_mock()
            self.horizontal.reset_mock()
            self.assertEqual(self.predict(d, i)[-1], cls)
            self.assertEqual((self.base.call_count, self.horizontal.call_count),
                             (0, 1) if cls == 10 else (1, 0))
        self.base.reset_mock()
        self.horizontal.reset_mock()
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda i: self.predict(d, i)[-1], indices * 4))
        self.assertEqual(results, expected * 4)
        self.assertEqual((self.base.call_count, self.horizontal.call_count), (40, 12))
        np.testing.assert_array_equal(self.base.call_args.args[0], self.horizontal.call_args.args[0])
        for game in ('DT', 'lattest', ''):
            self.active.gmtype = game
            self.assertEqual(self.predict(d, 6)[-1], 1)
        self.assertEqual(self.horizontal.call_count, 12)

    def test_disabled_or_other_game(self):
        for game, label, path in [('BAC', 1, ''), ('BAC', 0, self.h),
                                  ('DT', 1, self.h), ('lattest', 1, self.h)]:
            self.cfg.gametype, self.cfg.onelabel = game, label
            os.environ[KEY] = path
            self.loader.reset_mock()
            d = self.build()
            self.loader.assert_called_once_with(self.v)
            self.assertEqual(self.predict(d, 5)[-1], 1)
        self.horizontal.assert_not_called()

    def test_startup_failure(self):
        for bad in [tf.zeros([1, 53]), tf.fill([1, 54], float('nan')), tf.zeros([2, 54])]:
            self.horizontal.return_value = bad
            with self.assertRaises(ValueError):
                self.build()
        self.horizontal.side_effect = RuntimeError('forward failed')
        with self.assertRaises(RuntimeError):
            self.build()
        self.loader.side_effect = [self.base, OSError('load failed')]
        with self.assertRaises(OSError):
            self.build()
        os.environ[KEY] = self.v
        with patch.object(tf.saved_model, 'load', return_value=self.base):
            with self.assertRaises(ValueError):
                self.Detector()

    def test_no_retry(self):
        d = self.build()
        self.horizontal.return_value = tf.one_hot([53], 54)
        self.assertEqual(self.predict(d, 6)[-1], 99)
        self.horizontal.side_effect = RuntimeError('failed')
        with self.assertRaises(RuntimeError):
            self.predict(d, 5)
        self.assertEqual((self.base.call_count, self.horizontal.call_count), (2, 4))

    def test_saved_models(self):
        class Probe(tf.Module):
            def __init__(self, idx):
                super().__init__()
                self.idx = idx
                self.calls = tf.Variable(0, trainable=False)

            @tf.function
            def __call__(self, image, training=False):
                self.calls.assign_add(1)
                score = 0.91 + tf.reduce_mean(image) * 0.08
                return tf.one_hot([self.idx], 54) * score

        for path, idx in ((self.v, 1), (self.h, 2)):
            module = Probe(idx)
            module.__call__.get_concrete_function(
                tf.TensorSpec([1, 299, 299, 3], tf.float32), training=False)
            tf.saved_model.save(module, path)

        d = self.Detector()
        self.assertTrue(d._warmed_up)
        d.warmup()
        del os.environ[KEY]
        v = self.Detector()
        self.cfg.dnn_model = self.h
        h = self.Detector()
        for i in (6, 1, 3, 5, 2, 4):
            actual = self.predict(d, i)
            self.assertEqual(actual, self.predict(h if i >= 5 else v, i))
            self.assertEqual(actual[-1], 10 if i >= 5 else 1)
        self.assertEqual(int(d.model.calls.numpy()), 2 + 4)
        self.assertEqual(int(d._horizontal_model.calls.numpy()), 2 + 2)
