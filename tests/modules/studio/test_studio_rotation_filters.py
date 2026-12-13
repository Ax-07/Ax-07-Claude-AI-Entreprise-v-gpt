"""Qualify arbitrary FFmpeg rotation without changing the saved schema yet."""
import shutil
import subprocess
import unittest
from ai_studio.studio.rotation import rotation_filter, scaled_rotation_filter
from ai_studio.studio.models import StudioError

class RotationFiltersTest(unittest.TestCase):
    def test_contract(self):
        for a,s in ((0,""),(90,"transpose=clock,"),(180,"hflip,vflip,"),(270,"transpose=cclock,")):
            self.assertEqual(rotation_filter(a),s)
        for a in (1,15,45,135,359):
            f=rotation_filter(a)
            self.assertIn("format=rgba,rotate=",f)
            self.assertIn("c=black@0",f)
        for a in (-1,360,True,45.5,"45"):
            with self.assertRaises(StudioError):
                rotation_filter(a)

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg absent")
    def test_real_rotation_alpha_and_center(self):
        for a in (15,45,135,359):
            with self.subTest(angle=a):
                f=rotation_filter(a)+"scale=160:120:force_original_aspect_ratio=decrease:force_divisible_by=2,format=rgba,pad=160:120:(ow-iw)/2:(oh-ih)/2:color=black@0"
                raw=subprocess.check_output([shutil.which("ffmpeg"),"-nostdin","-v","error","-filter_threads","1","-f","lavfi","-i","color=red:s=100x60:r=25","-vf",f,"-frames:v","1","-threads","1","-pix_fmt","rgba","-f","rawvideo","-"],timeout=20)
                self.assertEqual(len(raw),160*120*4)
                center=raw[(60*160+80)*4:(60*160+80)*4+4]
                self.assertGreater(center[0],200)
                self.assertEqual(center[3],255)
                self.assertEqual(raw[3],0)

    def test_saved_effect_angles(self):
        from ai_studio.studio.effects import validate_effects
        for angle in (0,1,45,90,359):
            self.assertEqual(validate_effects({"rotation":angle},240000,"image")["rotation"],angle)
        for angle in (-1,360,True,45.5):
            with self.assertRaises(StudioError):
                validate_effects({"rotation":angle},240000,"image")

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg absent")
    def test_scale_independent_of_angle(self):
        import math
        for angle in (0,15,45,90,135,270,359):
            f=scaled_rotation_filter(160,120,angle).rstrip(",")
            # Count opaque pixels on a large transparent canvas: rotation may
            # alter edge sampling, but must not shrink the red rectangle.
            f+=",pad=320:320:(ow-iw)/2:(oh-ih)/2:color=black@0"
            raw=subprocess.check_output([shutil.which("ffmpeg"),"-nostdin","-v","error","-filter_threads","1","-f","lavfi","-i","color=red:s=100x60:r=25","-vf",f,"-frames:v","1","-threads","1","-pix_fmt","rgba","-f","rawvideo","-"],timeout=20)
            self.assertEqual(len(raw),320*320*4)
            opaque=sum(v>200 for v in raw[3::4])
            self.assertAlmostEqual(opaque,160*96,delta=800,msg=str(angle))
