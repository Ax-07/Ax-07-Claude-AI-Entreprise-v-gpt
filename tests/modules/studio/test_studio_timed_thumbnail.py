import unittest
from ai_studio.studio.models import StudioError
from ai_studio.studio.thumbnail import thumbnail_tick

class TimedThumbnailTest(unittest.TestCase):
    def test_source_time_bounds_and_legacy_default(self):
        video={"kind":"video","duration_ticks":1000}
        self.assertEqual(thumbnail_tick(video,None),100)
        self.assertEqual(thumbnail_tick(video,0),0)
        self.assertEqual(thumbnail_tick(video,999),999)
        for value in (-1,1000,1.5,True):
            with self.assertRaises(StudioError):
                thumbnail_tick(video,value)
        image={"kind":"image","duration_ticks":0}
        self.assertEqual(thumbnail_tick(image,None),0)
        with self.assertRaises(StudioError):
            thumbnail_tick(image,0)
