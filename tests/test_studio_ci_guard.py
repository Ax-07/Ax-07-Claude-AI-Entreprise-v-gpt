"""Les skips des recettes FFmpeg ne doivent jamais rendre la CI verte."""
import unittest
from unittest.mock import patch, Mock
from outils.tableau import ci_studio_tests as ci


class StudioCIGuardTest(unittest.TestCase):
    def test_skip_policy(self):
        test=Mock()
        test.id.return_value="test_studio_render.RealRenderTest.test_real_render"
        for reason in ("FFmpeg/FFprobe absents","FFprobe absent","ffmpeg absent"):
            self.assertTrue(ci.forbidden_skip(test,reason))
        self.assertFalse(ci.forbidden_skip(test,"Job Object spécifique à Windows"))
        test.id.return_value="test_studio_arrangement_h2.H2Test.test_real_render"
        self.assertTrue(ci.forbidden_skip(test,"autre raison"))

    def test_tools_must_exist_and_execute(self):
        with patch.object(ci.video,"tools_status",return_value={"ffmpeg":None,"ffprobe":None}), \
             patch.object(ci.subprocess,"run") as run:
            self.assertFalse(ci.check_tools())
            run.assert_not_called()
        with patch.object(ci.video,"tools_status",return_value={"ffmpeg":"fake-ffmpeg","ffprobe":"fake-ffprobe"}), \
             patch.object(ci.subprocess,"run",side_effect=OSError("fictif")):
            self.assertFalse(ci.check_tools())
        with patch.object(ci.video,"tools_status",return_value={"ffmpeg":"fake-ffmpeg","ffprobe":"fake-ffprobe"}), \
             patch.object(ci.subprocess,"run") as run:
            self.assertTrue(ci.check_tools())
            self.assertEqual([x.args[0] for x in run.call_args_list],
                             [["fake-ffmpeg","-version"],["fake-ffprobe","-version"]])
