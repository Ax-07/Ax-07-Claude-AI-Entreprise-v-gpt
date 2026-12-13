import unittest
from array import array
import sys
from ai_studio.studio.waveform import peaks

class WaveformTest(unittest.TestCase):
    def test_stereo_min_max_and_tail(self):
        a=array("h",[1,-10,-2,20,3,-30,-4,40,5,-50])
        if sys.byteorder!="little":a.byteswap()
        self.assertEqual(peaks(a.tobytes(),2),[[-2,1,-10,20],[-4,5,-50,40]])
        self.assertEqual(len(peaks(a.tobytes(),8192)),5)
